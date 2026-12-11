import re

from jinja2 import Environment, FileSystemLoader, select_autoescape

from core.commands import CommandHandler, CommandResult
from core.config import CONSOLE_REFRESH_RATE, DEFAULT_MODEL, OPENAI_API_KEY, OPENAI_API_URL
from core.logs import get_log_manager
from core.openai_loop import OpenAIClientLoop
from core.text_utils import has_chinese
from core.ui import ConsoleUI
from tools import TOOLS
from tools.handler import ToolHandler
from tools.manage_memories import get_memory_manager


class App:
    """Main XQ9-Agent application coordinator."""

    def __init__(
        self,
        ui: ConsoleUI | None = None,
        llm_loop: OpenAIClientLoop | None = None,
    ):
        self.ui = ui or ConsoleUI(refresh_rate=CONSOLE_REFRESH_RATE)
        self.llm_loop = llm_loop or OpenAIClientLoop(
            ui=self.ui,
            api_url=OPENAI_API_URL,
            api_key=OPENAI_API_KEY,
        )

        self.current_model = DEFAULT_MODEL

        self.last_search_results = []
        self.last_search_query = ""

        self.use_system_prompt = True
        self.use_tools = True

        self.tool_handler = ToolHandler(self)
        self.command_handler = CommandHandler(self)

        self.jinja_env = Environment(
            loader=FileSystemLoader("prompts"),
            autoescape=select_autoescape(),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self.system_template = self.jinja_env.get_template("system_prompt.j2")
        self.system_message_pending = False

        self.messages = []

        self.log_manager = get_log_manager()
        self.memory_manager = get_memory_manager()

    @property
    def console(self):
        return self.ui.console

    def _extract_url_from_input(self, text: str) -> str | None:
        pattern = (
            r'(?:https?://|www\.)[^\s\'"]+|[\w-]+\.(?:com|org|net|tw|jp|io|dev|ai|app)[^\s\'"]*'
        )
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            url = match.group(0)
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            return url
        return None

    def get_system_prompt(self, is_chinese_present: bool) -> str:
        return self.system_template.render(
            lang="zh_tw" if is_chinese_present else "en_us",
            use_tools=self.use_tools,
        ).strip()

    def update_system_prompt(self, is_chinese_present: bool) -> None:
        system_prompt = self.get_system_prompt(is_chinese_present)

        if self.messages and self.messages[0]["role"] == "system":
            self.messages[0] = {"role": "system", "content": system_prompt}
        else:
            self.messages.insert(0, {"role": "system", "content": system_prompt})

        self.system_message_pending = False

    def is_system_prompt_existing(self) -> bool:
        return bool(self.messages and self.messages[0]["role"] == "system")

    def _prepare_system_prompt(self, user_input: str) -> None:
        if not self.use_system_prompt:
            return

        is_chinese_present = has_chinese(user_input)
        if not self.messages or self.system_message_pending:
            self.update_system_prompt(is_chinese_present)
            self.ui.show_system_prompt_language(is_chinese_present)

    def main(self) -> None:
        while True:
            try:
                user_input = self.ui.prompt_user()

                if user_input.lower().startswith("/"):
                    result = self.command_handler.execute(user_input)
                    if result == CommandResult.BREAK:
                        break
                    if result == CommandResult.CONTINUE:
                        continue

                self.tool_handler.reset_turn_counters()

                extracted_url = self._extract_url_from_input(user_input)
                if extracted_url:
                    self.tool_handler.add_url_to_search_results(extracted_url)
                    self.ui.show_detected_url(extracted_url)

                self._prepare_system_prompt(user_input)

                self.messages.append({"role": "user", "content": user_input})

                self.llm_loop.run_turn(
                    model=self.current_model,
                    messages=self.messages,
                    tools=TOOLS if self.use_tools else None,
                    tool_executor=self.tool_handler.execute,
                )

            except KeyboardInterrupt:
                self.ui.show_bye()
                break
            except Exception as e:
                self.ui.show_error(e)


if __name__ == "__main__":
    ui = ConsoleUI(refresh_rate=CONSOLE_REFRESH_RATE)
    ui.show_startup_info(OPENAI_API_URL, DEFAULT_MODEL, OPENAI_API_KEY)
    app = App(ui=ui)
    app.main()
