from dataclasses import dataclass
import json

from assistant.executor import execute
from assistant.brain import route, think, answer

# Kaç konuşmanın hatırlanacağı. Fazlası istemi uzatıp modeli yavaşlatır.
from assistant.errors import LLMError

MAX_HISTORY = 3

@dataclass
class Reply:
    kind: str # "done" (araç çalıştı), "clarify", "refuse" veya "error"
    message: str # kullanıcıya gösterilecek / sesle okunacak kısa metin
    tool: str | None = None
    args: dict | None = None
    result: dict | None = None  # execute'un döndürdüğü sözlük (ayrıntı için)


class Assistant:
    def __init__(self, client, approver):
        self.client = client
        self.approver = approver
        self.history = []

    def _remember(self, text, reply):
        # Sözlük olarak saklanır (metne çevirmek brain.history_text'in işi).
        assistant_text = reply.message
        if reply.tool is not None:
            args = json.dumps(reply.args or {}, ensure_ascii=False)
            assistant_text += f" [araç: {reply.tool}, değerler: {args}]"
        self.history.append({"user": text.strip(), "assistant": assistant_text})
        self.history = self.history[-MAX_HISTORY:]   # liste kısaysa olduğu gibi kalır

    def warm_up(self):
        # Modeli belleğe yükler ve sistem istemini önbelleğe alır. Hata olursa LLMError fırlatır.
        route(self.client, "Not defterini aç")

    def _reply(self, text, kind, message, details=None):
        """Cevabı oluşturur ve hafızaya ekler; handle'daki her çıkış buradan geçer."""
        reply = Reply(kind=kind, message=message, **(details or {}))
        self._remember(text, reply)
        return reply

    def handle(self, text) -> Reply:
        if text is None or text.strip() == "":
            # Boş girdi bir konuşma değil: hafızaya eklenmez.
            return Reply(kind="error", message="Boş bir istek gönderildi.")
        try:
            decision = think(self.client, text, self.history)
        except LLMError as e:
            return self._reply(text, "error", f"Model hatası: {e}")

        if decision.kind == "clarify" or decision.kind == "refuse":
            return self._reply(text, decision.kind, decision.message)

        response = execute(decision.tool, decision.args, approver=self.approver)
        details = {"tool": decision.tool, "args": decision.args, "result": response}
        if response["status"] == "ok":
            try:
                llm_answer = answer(self.client, text, decision.tool, response["result"], decision.args)
            except LLMError:
                llm_answer = "Tamam."
            return self._reply(text, "done", llm_answer, details)
        if response["status"] == "rejected":
            return self._reply(text, "error", f"İptal edildi: {response['error']}", details)
        return self._reply(text, "error", f"Yapılamadı: {response['error']}", details)

    def reset(self):
        """Konuşma hafızasını temizler (CLI'de /yeni)."""
        self.history = []