import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # attest-dev


def _load_env():
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except Exception:
        pass


_load_env()

API_BASE = os.getenv("DEEPSEEK_API_BASE", "https://api.deepseek.com").rstrip("/")
API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
TEXT_MODEL = os.getenv("DEEPSEEK_TEXT_MODEL", "deepseek-chat")
VISION_MODEL = os.getenv("DEEPSEEK_VISION_MODEL", "deepseek-chat")
DEFAULT_WORKERS = int(os.getenv("EXTRACT_WORKERS", "16"))
MAX_TOKENS = int(os.getenv("EXTRACT_MAX_TOKENS", "4096"))
TIMEOUT = int(os.getenv("EXTRACT_TIMEOUT", "120"))
