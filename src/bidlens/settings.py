"""Settings from the environment or a local .env file."""

import os
from pathlib import Path

from dotenv import dotenv_values
from pydantic import BaseModel, Field, SecretStr


class Settings(BaseModel):
    ai: str = "fake"
    gemini_api_key: SecretStr = SecretStr("")  # never printed, even in errors
    gemini_model: str = "gemini-3.6-flash"
    # Copying text needs little reasoning. Low is faster and leaves fewer gaps.
    gemini_thinking: str = "low"
    gemini_embedding_model: str = "gemini-embedding-2"
    requests_per_minute: int = Field(default=5, ge=1)
    uploads: str = "on"
    timeout_s: int = Field(default=120, ge=1)


_NAMES = {
    "ai": "BIDLENS_AI",
    "gemini_api_key": "GEMINI_API_KEY",
    "gemini_model": "GEMINI_MODEL",
    "gemini_thinking": "GEMINI_THINKING",
    "gemini_embedding_model": "GEMINI_EMBEDDING_MODEL",
    "uploads": "BIDLENS_UPLOADS",
    "requests_per_minute": "GEMINI_REQUESTS_PER_MINUTE",
}


def load_settings(env_file: Path = Path(".env")) -> Settings:
    """Real environment variables win over the file. Blank values are ignored."""
    values = {**dotenv_values(env_file), **os.environ}
    found = {field: (values.get(name) or "").strip() for field, name in _NAMES.items()}
    return Settings(**{field: value for field, value in found.items() if value})
