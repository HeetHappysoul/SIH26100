"""Fixed answers for the sample data. No key, no network.

The answers are made from the answer key, so a score from this provider only shows
that the plumbing works. It is never an accuracy figure.
"""

import json
import re
import zlib
from collections.abc import Callable
from pathlib import Path

from .provider import AIError, AIReply, AIRequest, Usage

type Script = Callable[[dict], dict]


class FakeProvider:
    name = "fake"
    model = "fixed-answers"

    def __init__(
        self,
        answers: dict[str, dict[str, dict]],
        scripts: dict[str, Script] | None = None,
    ):
        self._answers = answers
        self._scripts = scripts or {}

    @classmethod
    def from_file(cls, path: Path, more: Path | None = None) -> "FakeProvider":
        if not path.exists():
            raise AIError('No sample data yet. Run "python -m bidlens build-world".')
        from .scripts import SCRIPTS

        answers = json.loads(path.read_text(encoding="utf-8"))
        if more:
            for task, extra in json.loads(more.read_text(encoding="utf-8")).items():
                answers[task] |= extra
        return cls(answers, SCRIPTS)

    def ask(self, request: AIRequest) -> AIReply:
        if request.task in self._scripts:
            data = self._scripts[request.task](json.loads(request.content))
        else:
            data = self._answers.get(request.task, {}).get(request.subject)
        if data is None:
            raise AIError(
                "The fake AI only knows the sample data. To read other documents, set "
                "BIDLENS_AI=gemini and add a key."
            )
        return AIReply(data=data, usage=Usage(calls=1))

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Counts words into 64 buckets. It has no idea of meaning."""
        vectors = []
        for text in texts:
            vector = [0.0] * 64
            for word in re.findall(r"[a-z]+", text.lower()):
                vector[zlib.crc32(word.encode()) % 64] += 1.0
            vectors.append(vector)
        return vectors
