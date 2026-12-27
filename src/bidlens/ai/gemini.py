"""The real AI provider: Google Gemini.

Free-tier content may be used to improve Google's products, so only synthetic data
may be sent.
"""

import hashlib
import json
import re
import time
from collections.abc import Callable
from pathlib import Path

import httpx
from google import genai
from google.genai import errors, types

from bidlens.settings import Settings

from .provider import (
    AIError,
    AIReply,
    AIRequest,
    DailyLimitReached,
    MissingKey,
    Usage,
)

CACHE = Path(".cache/bidlens-ai")
_RETRY_CODES = {429, 500, 502, 503, 504}
_ATTEMPTS = 5


class GeminiProvider:
    name = "gemini"

    def __init__(
        self,
        settings: Settings,
        cache: Path | None = CACHE,
        client: genai.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        attempts: int = _ATTEMPTS,
    ):
        key = settings.gemini_api_key.get_secret_value()
        if not key and client is None:
            raise MissingKey(
                "No Gemini key found. Open the .env file and paste your key after "
                "GEMINI_API_KEY= (get one at https://aistudio.google.com/apikey)."
            )
        self.model = settings.gemini_model
        self._thinking = types.ThinkingConfig(thinking_level=settings.gemini_thinking)
        self._embedding_model = settings.gemini_embedding_model
        self._gap = 60 / settings.requests_per_minute
        self._last_call = float("-inf")
        self._cache = cache
        self._sleep = sleep
        self._attempts = attempts
        self._client = client or genai.Client(
            api_key=key,
            http_options=types.HttpOptions(timeout=settings.timeout_s * 1000),
        )

    def ask(self, request: AIRequest) -> AIReply:
        schema = request.schema.model_json_schema()
        thinking = self._thinking.model_dump_json(exclude_none=True)
        parts = [self.model, thinking, request.instructions, request.content]
        path = self._cache_path(*parts, json.dumps(schema, sort_keys=True))
        if path and path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            return AIReply(saved["data"], Usage(**saved["usage"]), from_cache=True)

        config = types.GenerateContentConfig(
            system_instruction=request.instructions,
            temperature=0,
            thinking_config=self._thinking,
            response_mime_type="application/json",
            response_json_schema=schema,
        )
        started = time.monotonic()
        response = self._call(
            lambda: self._client.models.generate_content(
                model=self.model, contents=request.content, config=config
            )
        )
        seconds = round(time.monotonic() - started, 2)
        try:
            data = json.loads(response.text or "")
        except json.JSONDecodeError as error:
            raise AIError("Gemini's answer was cut off or was not JSON.") from error
        meta = response.usage_metadata
        usage = Usage(
            calls=1,
            input_tokens=(meta and meta.prompt_token_count) or 0,
            output_tokens=((meta and meta.candidates_token_count) or 0)
            + ((meta and meta.thoughts_token_count) or 0),
            seconds=seconds,
        )
        self._save(path, {"data": data, "usage": usage.model_dump()})
        return AIReply(data, usage)

    def embed(self, texts: list[str]) -> list[list[float]]:
        path = self._cache_path(self._embedding_model, *texts)
        if path and path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        contents = [types.Content(parts=[types.Part(text=text)]) for text in texts]
        response = self._call(
            lambda: self._client.models.embed_content(
                model=self._embedding_model, contents=contents
            )
        )
        vectors = [item.values or [] for item in response.embeddings or []]
        if len(vectors) != len(texts):
            raise AIError("Gemini returned the wrong number of embeddings.")
        self._save(path, vectors)
        return vectors

    # --- Limits, retries and cache ---

    def _call[T](self, send: Callable[[], T]) -> T:
        problem = ""
        for attempt in range(self._attempts):
            self._wait_for_turn()
            try:
                return send()
            except errors.APIError as error:
                if error.code not in _RETRY_CODES:
                    raise AIError(_explain(error)) from None
                if "perday" in str(error.details).lower():
                    saved = " Finished answers are saved: run the same command again."
                    raise DailyLimitReached(
                        "The free Gemini limit for today is used up. It resets at "
                        f"midnight US Pacific time.{saved if self._cache else ''}"
                    ) from None
                problem = f"error {error.code}"
                delay = _asked_delay(error) or 2.0**attempt * 2
            except httpx.TransportError as error:
                problem = f"network problem ({type(error).__name__})"
                delay = 2.0**attempt * 2
            if attempt < self._attempts - 1:
                self._sleep(delay)
        raise AIError(
            f"Gemini did not answer ({problem}, tries: {self._attempts}). The key was "
            f"not rejected. {self.model} may be busy or over its per-minute limit, so "
            "try again later."
        )

    def _wait_for_turn(self) -> None:
        wait = self._last_call + self._gap - time.monotonic()
        if wait > 0:
            self._sleep(wait)
        self._last_call = time.monotonic()

    def _cache_path(self, *parts: str) -> Path | None:
        if self._cache is None:
            return None
        key = hashlib.sha256("\x00".join(parts).encode()).hexdigest()
        return self._cache / f"{key}.json"

    @staticmethod
    def _save(path: Path | None, value) -> None:
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(value), encoding="utf-8")
        temporary.replace(path)  # a crash can't leave half a file behind


def _asked_delay(error: errors.APIError) -> float | None:
    """Google often says how long to wait, as "retryDelay": "17s"."""
    match = re.search(r"retryDelay\W+(\d+(?:\.\d+)?)s", str(error.details))
    return min(float(match[1]) + 1, 90) if match else None


def _explain(error: errors.APIError) -> str:
    if error.code in (401, 403) or "api key" in (error.message or "").lower():
        return "Google rejected the Gemini key. Check GEMINI_API_KEY in .env."
    if error.code == 404:
        return "Gemini does not know this model name. Check GEMINI_MODEL in .env."
    return f"Gemini refused the request (error {error.code}, {error.status})."
