import json
from pathlib import Path

import requests
import yaml

from assistant.errors import LLMError

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"


def load_config(path=CONFIG_PATH):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


class OllamaClient:
    def __init__(self, config):
        self.base_url = config["base_url"].rstrip("/")
        self.model = config["model"]
        self.temperature = config["temperature"]
        self.num_ctx = config["num_ctx"]
        self.keep_alive = config["keep_alive"]
        self.timeout = config["timeout_sec"]

    def chat(self, messages, schema=None):
        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {
                "temperature": self.temperature,
                "num_ctx": self.num_ctx
            },
            "keep_alive": self.keep_alive
        }
        if schema is not None:
            body["format"] = schema

        try:
            response = requests.post(self.base_url + "/api/chat", json=body, timeout=self.timeout)
        except requests.ConnectionError:
            raise LLMError(f"Ollama'ya bağlanılamadı ({self.base_url}). Ollama çalışıyor mu?")
        except requests.Timeout:
            raise LLMError(f"Model {self.timeout} saniye içinde cevap vermedi.")

        if response.status_code != 200:
            try:
                reason = response.json().get("error", response.text)
            except ValueError:
                reason = response.text
            raise LLMError(f"Ollama hata döndürdü ({response.status_code}): {reason}")

        try:
            content = response.json()["message"]["content"]
        except (ValueError, KeyError, TypeError):
            raise LLMError(f"Ollama'dan beklenmeyen cevap geldi: {response.text[:200]}")

        if schema is None:
            return content

        try:
            return json.loads(content)
        except json.JSONDecodeError:
            raise LLMError(f"Model geçerli JSON üretmedi: {content[:200]}")


if __name__ == "__main__":
    client = OllamaClient(load_config()["llm"])

    print("Model yükleniyor ve ilk istek gönderiliyor...")
    print("Cevap:", client.chat([{"role": "user", "content": "Merhaba, kendini bir cümleyle tanıt."}]))

    schema = {
        "type": "object",
        "properties": {"tool": {"type": "string", "enum": ["open_app", "lock_pc"]}},
        "required": ["tool"],
    }
    print("Şemalı cevap:", client.chat([{"role": "user", "content": "Not defterini aç"}], schema=schema))
