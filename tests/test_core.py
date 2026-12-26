"""Ortak çekirdek (Assistant) ve CLI sohbet modu testleri. Gerçek model kullanılmaz."""
import pytest

import assistant.core as core_module
import assistant.main as main_module
from assistant.brain import Decision
from assistant.core import Assistant, Reply
from assistant.errors import LLMError


class FakeClient:
    """Sırayla cevap veren sahte LLM istemcisi: route cevabı, argüman cevabı, sonra doğal cevap.
    Sıradaki cevap bir hata nesnesiyse o çağrıda hata fırlatılır."""

    def __init__(self, *answers, error=None):
        self.answers = list(answers)
        self.error = error
        self.calls = 0
        self.sent = []

    def chat(self, messages, schema=None):
        self.calls += 1
        if self.error:
            raise self.error
        self.sent.append((messages, schema))
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer


# ---------- Assistant.handle (gerçek think + gerçek execute, yan etkiler conftest'te engelli) ----------

def test_handle_safe_tool_runs(startfile):
    client = FakeClient({"action": "open_app", "message": ""}, {"name": "notepad"}, "Not defterini açtım.")
    reply = Assistant(client, approver=None).handle("Not defterini aç")
    assert reply.kind == "done" and reply.message == "Not defterini açtım."
    assert reply.tool == "open_app" and reply.args == {"name": "notepad"}
    assert reply.result["status"] == "ok"
    assert startfile.calls == [("notepad.exe",)]


def test_handle_answer_gets_only_tool_result(startfile):
    # Modele yürütücünün tüm sözlüğü değil, sadece aracın sonucu ve kullanılan değerler gider.
    client = FakeClient({"action": "open_app", "message": ""}, {"name": "notepad"}, "Açtım.")
    Assistant(client, approver=None).handle("Not defterini aç")
    messages, schema = client.sent[2]
    text = messages[-1]["content"]
    assert schema is None
    assert '"started": true' in text and '"name": "notepad"' in text
    assert "duration_ms" not in text and "status" not in text


def test_handle_answer_failure_still_done(startfile):
    # Cümle kurulamazsa iş yine başarılı sayılır: araç zaten çalıştı.
    client = FakeClient({"action": "open_app", "message": ""}, {"name": "notepad"}, LLMError("zaman aşımı"))
    reply = Assistant(client, approver=None).handle("Not defterini aç")
    assert reply.kind == "done" and reply.message == "Tamam."
    assert startfile.calls == [("notepad.exe",)]


def test_handle_no_answer_call_when_not_done(fake_run, no):
    # Reddedilen / başarısız işlerde doğal cevap için model çağrılmaz.
    client = FakeClient({"action": "shutdown", "message": ""}, {"action": "shutdown", "delay_seconds": 60})
    Assistant(client, approver=no).handle("Bilgisayarı kapat")
    assert client.calls == 2


@pytest.mark.parametrize("kind", ["clarify", "refuse"])
def test_handle_clarify_refuse(kind):
    reply = Assistant(FakeClient({"action": kind, "message": "Neyi?"}), approver=None).handle("Onu sil")
    assert reply == Reply(kind=kind, message="Neyi?")


def test_handle_uses_given_approver(fake_run, no):
    client = FakeClient({"action": "shutdown", "message": ""}, {"action": "shutdown", "delay_seconds": 60})
    reply = Assistant(client, approver=no).handle("Bilgisayarı kapat")
    assert no.asked                                   # bu modun onaylayıcısı kullanıldı
    assert reply.kind == "error" and reply.message.startswith("İptal edildi:")
    assert fake_run.calls == []                       # kapatma komutu çalışmadı


def test_handle_approved(fake_run, yes):
    client = FakeClient({"action": "shutdown", "message": ""}, {"action": "shutdown", "delay_seconds": 60},
                        "Bilgisayar 1 dakika sonra kapanacak.")
    reply = Assistant(client, approver=yes).handle("Bilgisayarı kapat")
    assert reply.kind == "done"
    assert fake_run.commands == [["shutdown", "/s", "/t", "60"]]


def test_handle_tool_error(folders):
    client = FakeClient({"action": "list_files", "message": ""}, {"folder": "Desktop", "subfolder": "Yok"})
    reply = Assistant(client, approver=None).handle("Masaüstünde Yok klasöründe ne var")
    assert reply.kind == "error" and reply.message.startswith("Yapılamadı: FileNotFoundError")


def test_handle_model_error():
    reply = Assistant(FakeClient(error=LLMError("bağlanılamadı")), approver=None).handle("Not defterini aç")
    assert reply == Reply(kind="error", message="Model hatası: bağlanılamadı")


@pytest.mark.parametrize("text", [None, "", "   "])
def test_handle_empty_input_does_not_call_model(text):
    client = FakeClient()
    reply = Assistant(client, approver=None).handle(text)
    assert reply.kind == "error"
    assert client.calls == 0


def test_warm_up_raises_on_error():
    with pytest.raises(LLMError):
        Assistant(FakeClient(error=LLMError("kapalı")), approver=None).warm_up()


def test_core_does_not_print(capsys, startfile):
    client = FakeClient({"action": "open_app", "message": ""}, {"name": "notepad"}, "Açtım.")
    a = Assistant(client, approver=None)
    a.handle("Not defterini aç")
    assert capsys.readouterr().out == ""              # arayüz/ses modunda terminal yok


# ---------- CLI sohbet modu ----------

def feed_input(monkeypatch, answers):
    answers = iter(answers)

    def fake_input(prompt=""):
        answer = next(answers)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr("builtins.input", fake_input)


@pytest.fixture
def chat(monkeypatch):
    """run_chat'i gerçek model olmadan çalıştırır: OllamaClient ve Assistant.handle sahte."""
    state = {"replies": {}, "handled": [], "warm_error": None}
    monkeypatch.setattr(main_module, "OllamaClient", lambda cfg: object())

    def fake_warm_up(self):
        if state["warm_error"]:
            raise state["warm_error"]

    def fake_handle(self, text):
        state["handled"].append(text)
        return state["replies"][text]

    monkeypatch.setattr(core_module.Assistant, "warm_up", fake_warm_up)
    monkeypatch.setattr(core_module.Assistant, "handle", fake_handle)
    return state


def test_run_chat_session(monkeypatch, capsys, chat):
    chat["replies"] = {
        "Not defterini aç": Reply(kind="done", message="Tamam.", tool="open_app", args={"name": "notepad"},
                                  result={"status": "ok", "result": {"app": "notepad", "started": True}}),
        "Onu sil": Reply(kind="clarify", message="Hangi dosyayı?"),
        "Bozuk": Reply(kind="error", message="Model hatası: çöktü"),
    }
    feed_input(monkeypatch, ["Not defterini aç", "", "Onu sil", "Bozuk", "Q"])
    main_module.run_chat()
    out = capsys.readouterr().out
    assert chat["handled"] == ["Not defterini aç", "Onu sil", "Bozuk"]   # boş satır gönderilmedi
    assert "✓ TOMALP: Tamam." in out and '"started": true' in out
    assert "? TOMALP: Hangi dosyayı?" in out
    assert "! TOMALP: Model hatası: çöktü" in out
    assert "████████╗" in out                       # giriş ekranındaki TOMALP yazısı
    assert "✓ Hazır" in out                          # ısınma bitti mesajı
    assert "Görüşmek üzere!" in out


def test_commands_do_not_reach_model(monkeypatch, capsys, chat):
    feed_input(monkeypatch, ["/yardim", "/ses", "/arayuz", "/bilinmeyen", "/cik", "buraya gelinmemeli"])
    main_module.run_chat()
    out = capsys.readouterr().out
    assert chat["handled"] == []
    for name in main_module.COMMANDS:
        assert name in out                            # yardım bütün komutları listeler
    assert "Sesli mod henüz hazır değil." in out
    assert "Arayüz henüz hazır değil." in out
    assert "Bilinmeyen komut: /bilinmeyen" in out


def test_manual_command_returns_to_chat(monkeypatch, capsys, chat):
    chat["replies"] = {"Onu sil": Reply(kind="clarify", message="Hangi dosyayı?")}
    feed_input(monkeypatch, ["/manuel", "q", "Onu sil", "q"])   # manuelden çık, sohbete devam
    main_module.run_chat()
    out = capsys.readouterr().out
    assert "Sohbet moduna dönüldü." in out
    assert chat["handled"] == ["Onu sil"]


@pytest.mark.parametrize("stop", [EOFError(), KeyboardInterrupt()])
def test_run_chat_exits_cleanly(monkeypatch, chat, stop):
    feed_input(monkeypatch, [stop])
    main_module.run_chat()


def test_run_chat_model_unavailable(capsys, chat):
    chat["warm_error"] = LLMError("Ollama'ya bağlanılamadı")
    main_module.run_chat()          # input hiç istenmemeli, düzgünce bitmeli
    assert "Model başlatılamadı" in capsys.readouterr().out


# ---------- CLI görünümü (cli_ui) ----------

from assistant import cli_ui


def test_reply_with_brackets_is_not_treated_as_markup(capsys):
    # Dosya adlarında '[' olabilir; rich bunu renk kodu sanıp yutmamalı.
    cli_ui.print_reply(Reply(kind="error", message="Yapılamadı: [bold]rapor[1].pdf bulunamadı"))
    assert "[bold]rapor[1].pdf" in capsys.readouterr().out


def test_approval_box_shows_preview(monkeypatch, capsys):
    feed_input(monkeypatch, ["e"])
    ok = cli_ui.approval_box("delete_files", {"folder": "Downloads", "pattern": "*.tmp"},
                             "Aracın kendi risk seviyesi.\n2 dosya Geri Dönüşüm Kutusu'na gönderilecek: a.tmp, b.tmp")
    out = capsys.readouterr().out
    assert ok is True
    assert "Onay gerekiyor" in out
    assert "2 dosya Geri Dönüşüm Kutusu'na gönderilecek: a.tmp, b.tmp" in out
    assert "delete_files" in out


def test_approval_stops_thinking_spinner(monkeypatch):
    feed_input(monkeypatch, ["h"])
    cli_ui.start_thinking()
    assert cli_ui.current_status is not None
    assert cli_ui.approval_box("shutdown", {}, "x\nBilgisayar kapatılacak") is False
    assert cli_ui.current_status is None          # animasyon soruyla karışmasın diye durdu


# ---------- konuşma hafızası (Assistant.history) ----------

from assistant.core import MAX_HISTORY


def test_history_remembers_tool_and_args(startfile):
    a = Assistant(FakeClient({"action": "open_app", "message": ""}, {"name": "notepad"}, "Açtım."), approver=None)
    a.handle("Not defterini aç")
    assert a.history == [{"user": "Not defterini aç",
                          "assistant": 'Açtım. [araç: open_app, değerler: {"name": "notepad"}]'}]


def test_history_remembers_questions_and_is_sent_next_time():
    client = FakeClient({"action": "clarify", "message": "Hangi klasör?"}, {"action": "clarify", "message": "?"})
    a = Assistant(client, approver=None)
    a.handle("PDF'leri listele")
    assert a.history == [{"user": "PDF'leri listele", "assistant": "Hangi klasör?"}]
    a.handle("İndirilenler")
    system = client.sent[1][0][0]["content"]
    assert "Kullanıcı: PDF'leri listele" in system and "TOMALP: Hangi klasör?" in system


def test_history_keeps_only_last_turns():
    answers = [{"action": "refuse", "message": f"Hayır {i}"} for i in range(MAX_HISTORY + 2)]
    a = Assistant(FakeClient(*answers), approver=None)
    for i in range(MAX_HISTORY + 2):
        a.handle(f"istek {i}")
    assert len(a.history) == MAX_HISTORY
    assert a.history[-1]["user"] == f"istek {MAX_HISTORY + 1}"     # en yenisi sonda
    assert a.history[0]["user"] == "istek 2"                      # en eskiler atıldı


def test_history_skips_empty_and_records_errors():
    a = Assistant(FakeClient(error=LLMError("kapalı")), approver=None)
    a.handle("   ")
    assert a.history == []
    a.handle("Not defterini aç")
    assert a.history == [{"user": "Not defterini aç", "assistant": "Model hatası: kapalı"}]


def test_reset_clears_history():
    a = Assistant(FakeClient({"action": "refuse", "message": "Hayır"}), approver=None)
    a.handle("Şiir yaz")
    a.reset()
    assert a.history == []


def test_yeni_command_resets(chat, monkeypatch, capsys):
    resets = []
    monkeypatch.setattr(core_module.Assistant, "reset", lambda self: resets.append(True))
    feed_input(monkeypatch, ["/yeni", "q"])
    main_module.run_chat()
    assert resets == [True]
    assert "Yeni konuşma başladı" in capsys.readouterr().out
