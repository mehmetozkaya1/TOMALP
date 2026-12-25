"""LLM istemcisi testleri. Gerçek Ollama'ya bağlanılmaz; requests.post sahtedir."""
import json

import pytest
import requests

from assistant.errors import LLMError
from assistant.llm import CONFIG_PATH, OllamaClient, load_config

CONFIG = {
    "base_url": "http://localhost:11434/",
    "model": "test-model",
    "temperature": 0,
    "num_ctx": 8192,
    "keep_alive": "30m",
    "timeout_sec": 120,
}
MESSAGES = [{"role": "user", "content": "Merhaba"}]
SCHEMA = {"type": "object", "properties": {"tool": {"type": "string"}}, "required": ["tool"]}


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload)

    def json(self):
        if self._payload is None:
            raise ValueError("JSON değil")
        return self._payload


@pytest.fixture
def post(monkeypatch):
    """Sahte requests.post. `post.response` döndürülecek cevap, `post.raises` fırlatılacak hata."""
    class FakePost:
        def __init__(self):
            self.calls = []
            self.response = FakeResponse(payload={"message": {"content": "Selam"}})
            self.raises = None

        def __call__(self, url, **kwargs):
            self.calls.append((url, kwargs))
            if self.raises is not None:
                raise self.raises
            return self.response

    fake = FakePost()
    monkeypatch.setattr(requests, "post", fake)
    return fake


def test_project_config_is_valid():
    llm = load_config(CONFIG_PATH)["llm"]
    OllamaClient(llm)  # gerekli bütün anahtarlar var mı?
    assert llm["temperature"] == 0


def test_request_body(post):
    assert OllamaClient(CONFIG).chat(MESSAGES) == "Selam"
    url, kwargs = post.calls[0]
    assert url == "http://localhost:11434/api/chat"     # sondaki '/' çift olmamalı
    assert kwargs["timeout"] == 120
    body = kwargs["json"]                               # form değil JSON olarak gönderilmeli
    assert body["model"] == "test-model"
    assert body["messages"] == MESSAGES
    assert body["stream"] is False
    assert body["think"] is False
    assert body["options"] == {"temperature": 0, "num_ctx": 8192}
    assert body["keep_alive"] == "30m"
    assert "format" not in body


def test_schema_returns_dict(post):
    post.response = FakeResponse(payload={"message": {"content": '{"tool": "open_app"}'}})
    assert OllamaClient(CONFIG).chat(MESSAGES, schema=SCHEMA) == {"tool": "open_app"}
    assert post.calls[0][1]["json"]["format"] == SCHEMA


@pytest.mark.parametrize("error, text", [
    (requests.ConnectionError(), "bağlanılamadı"),
    (requests.Timeout(), "cevap vermedi"),
])
def test_network_errors(post, error, text):
    post.raises = error
    with pytest.raises(LLMError, match=text):
        OllamaClient(CONFIG).chat(MESSAGES)


def test_ollama_error_message(post):
    post.response = FakeResponse(404, payload={"error": "model 'x' not found"})
    with pytest.raises(LLMError, match="404.*model 'x' not found"):
        OllamaClient(CONFIG).chat(MESSAGES)


def test_ollama_error_without_json(post):
    post.response = FakeResponse(500, payload=None, text="Internal Server Error")
    with pytest.raises(LLMError, match="500.*Internal Server Error"):
        OllamaClient(CONFIG).chat(MESSAGES)


@pytest.mark.parametrize("response", [
    FakeResponse(payload=None, text="<html>"),        # JSON değil
    FakeResponse(payload={"beklenmeyen": 1}),          # message alanı yok
])
def test_unexpected_response(post, response):
    post.response = response
    with pytest.raises(LLMError, match="beklenmeyen"):
        OllamaClient(CONFIG).chat(MESSAGES)


def test_invalid_json_with_schema(post):
    post.response = FakeResponse(payload={"message": {"content": '{"tool": "open_'}})
    with pytest.raises(LLMError, match="geçerli JSON"):
        OllamaClient(CONFIG).chat(MESSAGES, schema=SCHEMA)
