"""Local configuration shared by the terminal, voice and standalone agents."""
from pathlib import Path

from dotenv import load_dotenv


ENV_FILE = Path(__file__).resolve().with_name(".env")


def load_config() -> None:
    """Keep process values, including deliberate empty overrides, and read keys literally."""
    load_dotenv(ENV_FILE, override=False, interpolate=False, encoding="utf-8-sig")
