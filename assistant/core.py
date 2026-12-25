from dataclasses import dataclass

from assistant.executor import execute
from assistant.brain import route, think
from assistant.errors import LLMError


@dataclass
class Reply:
    kind: str                   # "done" (araç çalıştı), "clarify", "refuse" veya "error"
    message: str                # kullanıcıya gösterilecek / sesle okunacak kısa metin
    tool: str | None = None
    args: dict | None = None
    result: dict | None = None  # execute'un döndürdüğü sözlük (ayrıntı için)


class Assistant:
    """Bütün modların (CLI, arayüz, ses) ortak çekirdeği: metin -> karar -> güvenli çalıştırma -> cevap.
    Ekrana hiçbir şey YAZMAZ; ne gösterileceğine her mod kendisi karar verir."""

    def __init__(self, client, approver):
        self.client = client
        self.approver = approver

    def warm_up(self):
        # Modeli belleğe yükler ve sistem istemini önbelleğe alır. Hata olursa LLMError fırlatır.
        route(self.client, "Not defterini aç")

    def handle(self, text) -> Reply:
        if text is None or text.strip() == "":
            return Reply(kind="error", message="Boş bir istek gönderildi.")
        try:
            decision = think(self.client, text)
        except LLMError as e:
            return Reply(kind="error", message=f"Model hatası: {e}")

        if decision.kind == "clarify" or decision.kind == "refuse":
            return Reply(kind=decision.kind, message=decision.message)

        response = execute(decision.tool, decision.args, approver=self.approver)
        details = {"tool": decision.tool, "args": decision.args, "result": response}
        if response["status"] == "ok":
            return Reply(kind="done", message="Tamam.", **details)
        if response["status"] == "rejected":
            return Reply(kind="error", message=f"İptal edildi: {response['error']}", **details)
        return Reply(kind="error", message=f"Yapılamadı: {response['error']}", **details)
