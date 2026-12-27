"""The AI interface, and the one setting that chooses who answers."""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

from bidlens.schemas import Strict
from bidlens.settings import Settings


class AIError(Exception):
    """The message is written for the person using BidLens."""


class MissingKey(AIError):
    pass


class DailyLimitReached(AIError):
    pass


class Usage(Strict):
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            calls=self.calls + other.calls,
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            seconds=round(self.seconds + other.seconds, 3),
        )


@dataclass(frozen=True)
class AIRequest:
    task: str
    instructions: str
    content: str
    schema: type[BaseModel]
    subject: str = ""  # identifies the input; only the fake provider uses it


@dataclass(frozen=True)
class AIReply:
    data: dict[str, Any]
    usage: Usage
    from_cache: bool = False


class AIProvider(Protocol):
    name: str
    model: str

    def ask(self, request: AIRequest) -> AIReply: ...
    def embed(self, texts: list[str]) -> list[list[float]]: ...


def fingerprint(texts: Iterable[str]) -> str:
    return hashlib.sha256("\x00".join(texts).encode()).hexdigest()


def get_provider(
    settings: Settings, world: Path, remember: bool = True, own: Path | None = None
) -> AIProvider:
    """remember=False keeps nothing on disk. Uploads need it: an answer holds values
    copied out of the uploaded file. own adds the bidder's sample to the fake AI."""
    if settings.ai == "fake":
        from .fake import FakeProvider

        more = own / "fake_answers.json" if own else None
        return FakeProvider.from_file(world / "fake_answers.json", more)
    if settings.ai == "gemini":
        from .gemini import CACHE, GeminiProvider

        return GeminiProvider(settings, cache=CACHE if remember else None)
    raise AIError(f'BIDLENS_AI is "{settings.ai}". It must be "fake" or "gemini".')
