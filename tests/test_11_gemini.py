"""The real provider, tested against a pretend server. No key, no network."""

import json

import httpx
import pytest
from google import genai
from google.genai import types

from bidlens.ai import AIError, AIRequest, DailyLimitReached, MissingKey, get_provider
from bidlens.ai.gemini import GeminiProvider
from bidlens.reading.answers import FolderAnswer
from bidlens.settings import Settings, load_settings

REQUEST = AIRequest("extract", "Copy values.", "PAGE 1 hello", FolderAnswer)
GOOD = {
    "candidates": [{"content": {"parts": [{"text": '{"documents": []}'}]}}],
    "usageMetadata": {
        "promptTokenCount": 100,
        "candidatesTokenCount": 20,
        "thoughtsTokenCount": 5,
    },
}


def error(code, message="", **details):
    body = {"code": code, "message": message, "status": "ERR", "details": [details]}
    return httpx.Response(code, json={"error": body})


@pytest.fixture
def make(tmp_path):
    def build(*responses, model="test-model"):
        queue, sent, naps = list(responses), [], []

        def handler(request):
            sent.append(request)
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return (
                item
                if isinstance(item, httpx.Response)
                else httpx.Response(200, json=item)
            )

        http = httpx.Client(transport=httpx.MockTransport(handler))
        client = genai.Client(
            api_key="test-only", http_options=types.HttpOptions(httpx_client=http)
        )
        provider = GeminiProvider(
            Settings(gemini_model=model, requests_per_minute=1000),
            cache=tmp_path,
            client=client,
            sleep=naps.append,
        )
        return provider, sent, naps

    return build


def test_structured_answer_and_token_count(make):
    provider, sent, _ = make(GOOD)
    reply = provider.ask(REQUEST)
    assert reply.data == {"documents": []}
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (100, 25)
    config = json.loads(sent[0].content)["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert "documents" in json.dumps(config)


def test_the_same_question_is_answered_from_disk(make):
    provider, sent, _ = make(GOOD)
    first, second = provider.ask(REQUEST), provider.ask(REQUEST)
    assert len(sent) == 1
    assert second.from_cache and second.data == first.data
    assert second.usage == first.usage  # reports still show the true cost
    other, sent, _ = make(GOOD, model="another-model")
    assert not other.ask(REQUEST).from_cache


def test_temporary_errors_are_retried_and_googles_delay_is_respected(make):
    busy = error(429, "slow down", retryDelay="17s")
    provider, sent, naps = make(busy, error(503), httpx.ReadTimeout("slow"), GOOD)
    provider.ask(REQUEST)
    assert len(sent) == 4
    assert 18 in naps


def test_it_gives_up_in_the_end(make):
    provider, sent, _ = make(*[error(503)] * 9)
    with pytest.raises(AIError, match="error 503, tries: 5.*not rejected"):
        provider.ask(REQUEST)
    assert len(sent) == 5


def test_the_daily_limit_stops_at_once(make):
    limit = error(429, "quota", quotaId="GenerateRequestsPerDayPerProjectPerModel")
    provider, sent, _ = make(limit)
    with pytest.raises(DailyLimitReached, match="run the same command again"):
        provider.ask(REQUEST)
    assert len(sent) == 1


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (error(400, "API key not valid"), "rejected the Gemini key"),
        (error(404, "no such model"), "does not know this model"),
        (error(400, "bad schema"), "refused the request"),
        ({"candidates": []}, "cut off"),
    ],
)
def test_clear_messages(make, response, message):
    provider, _, _ = make(response)
    with pytest.raises(AIError, match=message):
        provider.ask(REQUEST)


def test_a_missing_key_gives_instructions_not_a_crash(tmp_path):
    with pytest.raises(MissingKey, match=".env"):
        get_provider(Settings(ai="gemini"), tmp_path)


def test_settings_come_from_env_and_never_show_the_key(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("BIDLENS_AI", raising=False)
    env = tmp_path / ".env"
    env.write_text("BIDLENS_AI=gemini\nGEMINI_API_KEY=abc-not-real\nGEMINI_MODEL=\n")
    settings = load_settings(env)
    assert settings.ai == "gemini"
    assert settings.gemini_model == "gemini-3.8-flash"  # blank means default
    assert settings.gemini_api_key.get_secret_value() == "abc-not-real"
    assert "abc-not-real" not in repr(settings) + settings.model_dump_json()
