import os

from dotenv import load_dotenv

load_dotenv()

OPENAI_API_URL = os.getenv("OPENAI_API_URL")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY") if os.getenv("OPENAI_API_KEY") else "key_placeholder"
DEFAULT_MODEL = os.getenv("DEFAULT_MODEL") if os.getenv("DEFAULT_MODEL") else "model_placeholder"

CONSOLE_REFRESH_RATE = 100
