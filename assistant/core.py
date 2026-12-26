from dataclasses import dataclass
import json

from assistant.executor import execute
from assistant.brain import route, think, answer, next_step
from assistant.errors import LLMError

# Kaç konuşmanın hatırlanacağı. Fazlası istemi uzatıp modeli yavaşlatır.
MAX_HISTORY = 3
# Çok adımlı bir istekte en fazla kaç araç çalıştırılacağı (model döngüye girmesin diye sınır).
MAX_STEPS = 4


@dataclass
class Reply:
    kind: str # "done" (araç çalıştı), "clarify", "refuse" veya "error"
    message: str # kullanıcıya gösterilecek / sesle okunacak kısa metin
    tool: str | None = None    # çok adımlı görevde SON adımın aracı
    args: dict | None = None   # çok adımlı görevde SON adımın değerleri
    result: dict | None = None  # execute'un döndürdüğü sözlük (ayrıntı için)
    steps: list | None = None  # başarıyla yapılan adımlar: [{"tool", "args", "result"}, ...]


class Assistant:
    def __init__(self, client, approver):
        self.client = client
        self.approver = approver
        self.history = []

    def _remember(self, text, reply):
        assistant_text = reply.message
        if reply.steps and len(reply.steps) > 1:
            for step in reply.steps:
                args = json.dumps(step["args"] or {}, ensure_ascii=False)
                assistant_text += f" [araç: {step['tool']}, değerler: {args}]"
        elif reply.tool is not None:
            args = json.dumps(reply.args or {}, ensure_ascii=False)
            assistant_text += f" [araç: {reply.tool}, değerler: {args}]"
        self.history.append({"user": text.strip(), "assistant": assistant_text})
        self.history = self.history[-MAX_HISTORY:]

    def warm_up(self):
        # Modeli belleğe yükler ve sistem istemini önbelleğe alır. Hata olursa LLMError fırlatır.
        route(self.client, "Not defterini aç")

    def _reply(self, text, kind, message, details=None):
        reply = Reply(kind=kind, message=message, **(details or {}))
        self._remember(text, reply)
        return reply

    def handle(self, text) -> Reply:
        if text is None or text.strip() == "":
            return Reply(kind="error", message="Boş bir istek gönderildi.")
        try:
            decision = think(self.client, text, self.history)
        except LLMError as e:
            return self._reply(text, "error", f"Model hatası: {e}")

        if decision.kind == "clarify" or decision.kind == "refuse":
            return self._reply(text, decision.kind, decision.message)

        steps = []
        more = decision.more
        while True:
            response = execute(decision.tool, decision.args, approver=self.approver)
            details = {"tool": decision.tool, "args": decision.args, "result": response, "steps": steps}
            if response["status"] != "ok":
                return self._reply(text, "error", self._failure_message(response, steps), details)
            steps.append({"tool": decision.tool, "args": decision.args, "result": response["result"]})

            if not more or len(steps) >= MAX_STEPS:
                break
            try:
                decision = next_step(self.client, text, steps, self.history)
            except LLMError:
                break
            if decision.kind != "tool_call":
                break

        return self._reply(text, "done", self._summary(text, steps), details)

    def _summary(self, text, steps):
        """Yapılan adımları modelin kurduğu doğal bir cümleyle anlatır, olmazsa 'Tamam.'"""
        try:
            if len(steps) == 1:
                return answer(self.client, text, steps[0]["tool"], steps[0]["result"], steps[0]["args"])
            return answer(self.client, text, "çok adımlı görev", steps)
        except LLMError:
            return "Tamam."

    @staticmethod
    def _failure_message(response, steps):
        prefix = "İptal edildi" if response["status"] == "rejected" else "Yapılamadı"
        message = f"{prefix}: {response['error']}"
        if steps:
            done = ", ".join(step["tool"] for step in steps)
            message = f"İlk {len(steps)} adım yapıldı ({done}), sonraki adım: {message}"
        return message

    def reset(self):
        self.history = []
