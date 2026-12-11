import io
import sys

from rich.console import Console
from rich.live import Live
from rich.markdown import Markdown

from core.config import CONSOLE_REFRESH_RATE

_STDIO_CONFIGURED = False


def configure_console_encoding() -> None:
    """Configure UTF-8 encoding for Windows console stdout/stdin streams."""
    global _STDIO_CONFIGURED
    if _STDIO_CONFIGURED:
        return
    _STDIO_CONFIGURED = True

    if sys.platform != "win32":
        return

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    try:
        sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")
    except Exception:
        pass


def format_as_blockquote(text: str) -> str:
    """Format multiline text as Markdown blockquote lines."""
    lines = text.split("\n")
    return "\n".join(f"> {line}" if line else ">" for line in lines)


class StreamRenderer:
    """Context manager for streaming Markdown and reasoning content via Rich Live."""

    def __init__(self, console: Console, refresh_rate: int):
        self._console = console
        self._refresh_rate = refresh_rate
        self._live: Live | None = None

    def __enter__(self) -> "StreamRenderer":
        self._console.print("\n[bold green]AI >[/bold green]")
        self._live = Live(
            Markdown(""),
            console=self._console,
            refresh_per_second=self._refresh_rate,
        )
        self._live.__enter__()
        return self

    def update(self, content: str, reasoning_content: str = "") -> None:
        if self._live is None:
            return

        if reasoning_content and content:
            rendered = f"*Thinking...*\n\n{format_as_blockquote(reasoning_content)}\n\n{content}"
        elif reasoning_content:
            rendered = f"*Thinking...*\n\n{format_as_blockquote(reasoning_content)}"
        else:
            rendered = content

        self._live.update(Markdown(rendered))

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._live is not None:
            self._live.__exit__(exc_type, exc_val, exc_tb)
            self._live = None

        if exc_type is None:
            self._console.print("\n")


class ConsoleUI:
    """Rich-based terminal user interface for XQ9-Agent."""

    def __init__(self, refresh_rate: int = CONSOLE_REFRESH_RATE, console: Console | None = None):
        configure_console_encoding()
        self.refresh_rate = refresh_rate
        self.console = console or Console()

    def show_startup_info(
        self,
        api_url: str | None,
        default_model: str | None,
        api_key: str | None,
    ) -> None:
        if api_url:
            print("API_URL =", repr(api_url))
        if default_model:
            print("DEFAULT_MODEL =", repr(default_model))
        if api_key:
            masked = f"{api_key[:10]}..." if len(api_key) > 10 else "***"
            print(f"API_KEY = {masked}")

    def prompt_user(self) -> str:
        return self.console.input("[bold cyan]You > [/bold cyan]")

    def input(self, prompt: str = "") -> str:
        return self.console.input(prompt)

    def print(self, *args, **kwargs) -> None:
        self.console.print(*args, **kwargs)

    def confirm(self, prompt: str) -> bool:
        response = self.console.input(prompt)
        return response.strip().lower() in ("y", "yes")

    def stream_response(self) -> StreamRenderer:
        return StreamRenderer(console=self.console, refresh_rate=self.refresh_rate)

    def show_detected_url(self, url: str) -> None:
        self.console.print(f"[dim]Detected URL: {url}[/dim]")

    def show_system_prompt_language(self, is_chinese_present: bool) -> None:
        self.console.print(
            "[yellow]Using zh_tw system prompt[/yellow]"
            if is_chinese_present
            else "[yellow]Using en_us system prompt[/yellow]"
        )

    def show_api_error(self, error: Exception) -> None:
        self.console.print(f"[red]LLM API call failed: {error}[/red]")

    def show_generation_interrupted(self) -> None:
        self.console.print("\n[yellow]Generation interrupted.[/yellow]")

    def show_bye(self) -> None:
        self.console.print("\n[yellow]Bye![/yellow]")

    def show_error(self, error: Exception | str) -> None:
        self.console.print(f"[red]Error:[/red] {error!s}")
