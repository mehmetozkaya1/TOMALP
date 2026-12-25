"""Registry (araç kaydı), executor (tek kapı) ve CLI testleri."""
import subprocess
from dataclasses import dataclass

import pytest
from pydantic import BaseModel, ConfigDict

from assistant.errors import SecurityError
from assistant.executor import execute
from assistant.main import cli_approver, run_cli
from assistant.tools import registry
from assistant.tools.registry import RiskLevel, Tool, register_tool

ALL_TOOLS = {
    "run_powershell", "list_files", "create_folder", "delete_files", "move_files",
    "open_app", "close_app", "web_search", "system_info", "open_settings",
    "lock_pc", "shutdown", "cancel_shutdown",
}
APPROVAL_TOOLS = {"run_powershell", "delete_files", "move_files", "close_app", "shutdown"}


# ---------- Test için sahte araçlar ----------

class NumParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    n: int


class Counter:
    """Sahte aracın fonksiyonu: kaç kez çalıştığını sayar."""

    def __init__(self, result=None, raises=None):
        self.calls = 0
        self.result = result
        self.raises = raises

    def __call__(self, **kwargs):
        self.calls += 1
        if self.raises is not None:
            raise self.raises
        return self.result if self.result is not None else kwargs


def add_fake_tool(monkeypatch, name, func, risk, preview=None):
    # monkeypatch.setitem: test bitince sahte araç katalogdan otomatik silinir.
    tool = Tool(name=name, description="test aracı", func=func, risk=risk, params=NumParams,
                summary="Test aracı.", preview=preview)
    monkeypatch.setitem(registry.TOOLS, name, tool)


# ---------- Koruma ----------

def test_guard_blocks_real_commands():
    """conftest'teki koruma çalışıyor mu? Gerçek komut çağrısı engellenmeli."""
    with pytest.raises(RuntimeError, match="GÜVENLİK"):
        subprocess.run(["shutdown", "/s"])


# ---------- Katalog ----------

def test_catalog_has_all_tools():
    assert set(registry.TOOLS) == ALL_TOOLS


def test_risky_tools_need_approval():
    approval = {name for name, tool in registry.TOOLS.items() if tool.risk == RiskLevel.APPROVAL}
    assert approval == APPROVAL_TOOLS


def test_risky_tools_with_preview():
    with_preview = {name for name, tool in registry.TOOLS.items() if tool.preview is not None}
    assert with_preview == {"delete_files", "move_files", "close_app", "shutdown"}


@pytest.mark.parametrize("name", sorted(ALL_TOOLS))
def test_tool_definition_is_complete(name):
    tool = registry.get_tool(name)
    assert tool.description.strip() != ""
    assert tool.summary.strip() != ""
    assert len(tool.summary) < len(tool.description)   # özet, uzun açıklamadan kısa olmalı
    assert tool.params.model_config.get("extra") == "forbid"
    schema = tool.params.model_json_schema()  # LLM'e verilecek şema üretilebilmeli
    for field_name, field in schema.get("properties", {}).items():
        assert field.get("description"), f"{name}.{field_name} alanının açıklaması yok"


def test_get_tool_unknown_returns_none():
    assert registry.get_tool("boyle_bir_arac_yok") is None


# ---------- register_tool kontrolleri ----------

def test_register_duplicate_name_rejected():
    with pytest.raises(ValueError, match="zaten mevcut"):
        register_tool(name="list_files", description="x", func=print, risk_level=RiskLevel.SAFE,
                      params=NumParams, summary="Listeler.")


@pytest.mark.parametrize("risk, params, summary, preview, message", [
    ("serbest", NumParams, "Özet.", None, "risk seviyesi"),       # RiskLevel değil
    (RiskLevel.SAFE, dict, "Özet.", None, "BaseModel"),           # pydantic modeli değil
    (RiskLevel.SAFE, NumParams(n=1), "Özet.", None, "BaseModel"), # sınıf değil, nesne
    (RiskLevel.SAFE, NumParams, "Özet.", "metin", "fonksiyon"),   # preview fonksiyon değil
    (RiskLevel.SAFE, NumParams, "", None, "özeti"),               # özet boş
    (RiskLevel.SAFE, NumParams, "   ", None, "özeti"),            # özet sadece boşluk
    (RiskLevel.SAFE, NumParams, None, None, "özeti"),             # özet yok
])
def test_register_invalid_definition_rejected(risk, params, summary, preview, message):
    # match: hatanın DOĞRU kontrolden geldiğinden emin olmak için mesaja bakıyoruz.
    with pytest.raises(ValueError, match=message):
        register_tool(name="gecersiz_test_araci", description="x", func=print, risk_level=risk,
                      params=params, summary=summary, preview=preview)
    assert "gecersiz_test_araci" not in registry.TOOLS


# ---------- execute: temel akış ----------

def test_unknown_tool_returns_error():
    result = execute("boyle_bir_arac_yok", {})
    assert result["status"] == "error"
    assert "list_files" in result["error"]  # mevcut araçları listelemeli


def test_result_has_standard_shape(monkeypatch):
    add_fake_tool(monkeypatch, "t_safe", Counter(), RiskLevel.SAFE)
    result = execute("t_safe", {"n": 1})
    assert set(result) == {"tool", "status", "result", "error", "duration_ms"}
    assert result["tool"] == "t_safe"
    assert isinstance(result["duration_ms"], int) and result["duration_ms"] >= 0


def test_safe_tool_runs_without_approver(monkeypatch):
    func = Counter()
    add_fake_tool(monkeypatch, "t_safe", func, RiskLevel.SAFE)
    result = execute("t_safe", {"n": 5})
    assert result["status"] == "ok"
    assert result["result"] == {"n": 5}
    assert func.calls == 1


@pytest.mark.parametrize("args", [{}, {"n": "abc"}, {"n": 1, "fazla": 2}])
def test_invalid_args_do_not_run_tool(monkeypatch, args):
    func = Counter()
    add_fake_tool(monkeypatch, "t_safe", func, RiskLevel.SAFE)
    result = execute("t_safe", args)
    assert result["status"] == "error"
    assert func.calls == 0


def test_args_are_converted_by_validation(monkeypatch):
    func = Counter()
    add_fake_tool(monkeypatch, "t_safe", func, RiskLevel.SAFE)
    assert execute("t_safe", {"n": "7"})["result"] == {"n": 7}


def test_dataclass_output_becomes_dict(monkeypatch):
    @dataclass
    class Out:
        a: int

    add_fake_tool(monkeypatch, "t_safe", Counter(result=Out(3)), RiskLevel.SAFE)
    assert execute("t_safe", {"n": 1})["result"] == {"a": 3}


def test_security_error_in_tool_is_rejected(monkeypatch):
    add_fake_tool(monkeypatch, "t_safe", Counter(raises=SecurityError("yasak yer")), RiskLevel.SAFE)
    result = execute("t_safe", {"n": 1})
    assert result["status"] == "rejected"
    assert result["error"] == "yasak yer"


def test_other_error_in_tool_is_error_with_type(monkeypatch):
    add_fake_tool(monkeypatch, "t_safe", Counter(raises=FileNotFoundError("yok")), RiskLevel.SAFE)
    result = execute("t_safe", {"n": 1})
    assert result["status"] == "error"
    assert result["error"] == "FileNotFoundError: yok"


# ---------- execute: onay ----------

def test_approval_tool_without_approver_is_rejected(monkeypatch):
    func = Counter()
    add_fake_tool(monkeypatch, "t_risky", func, RiskLevel.APPROVAL)
    result = execute("t_risky", {"n": 1})
    assert result["status"] == "rejected"
    assert func.calls == 0


def test_approval_tool_denied_is_rejected(monkeypatch, no):
    func = Counter()
    add_fake_tool(monkeypatch, "t_risky", func, RiskLevel.APPROVAL)
    assert execute("t_risky", {"n": 1}, no)["status"] == "rejected"
    assert no.asked
    assert func.calls == 0


@pytest.mark.parametrize("answer", ["evet", 1, "True", None])
def test_only_true_counts_as_approval(monkeypatch, answer):
    """Onaylayıcı tam olarak True döndürmedikçe araç çalışmamalı."""
    func = Counter()
    add_fake_tool(monkeypatch, "t_risky", func, RiskLevel.APPROVAL)
    assert execute("t_risky", {"n": 1}, lambda *a: answer)["status"] == "rejected"
    assert func.calls == 0


def test_approval_tool_approved_runs(monkeypatch, yes):
    func = Counter()
    add_fake_tool(monkeypatch, "t_risky", func, RiskLevel.APPROVAL)
    assert execute("t_risky", {"n": 1}, yes)["status"] == "ok"
    assert func.calls == 1
    tool_name, args, reason = yes.calls[0]
    assert tool_name == "t_risky" and args == {"n": 1}


def test_preview_text_is_shown_to_approver(monkeypatch, yes):
    add_fake_tool(monkeypatch, "t_risky", Counter(), RiskLevel.APPROVAL,
                  preview=lambda n: f"{n} şey yapılacak")
    execute("t_risky", {"n": 4}, yes)
    assert "4 şey yapılacak" in yes.last_reason


@pytest.mark.parametrize("error, status", [
    (SecurityError("izin yok"), "rejected"),
    (ValueError("çalışmıyor"), "error"),
])
def test_preview_error_stops_before_asking(monkeypatch, yes, error, status):
    def bad_preview(n):
        raise error

    func = Counter()
    add_fake_tool(monkeypatch, "t_risky", func, RiskLevel.APPROVAL, preview=bad_preview)
    result = execute("t_risky", {"n": 1}, yes)
    assert result["status"] == status
    assert not yes.asked     # kullanıcıya boşuna soru sorulmamalı
    assert func.calls == 0


# ---------- Loglama ----------

def test_every_call_is_logged(monkeypatch, read_logs):
    add_fake_tool(monkeypatch, "t_safe", Counter(), RiskLevel.SAFE)
    execute("t_safe", {"n": 1})
    execute("boyle_bir_arac_yok", {})
    calls = [e for e in read_logs() if e["event"] == "tool_call"]
    assert [c["data"]["tool"] for c in calls] == ["t_safe", "boyle_bir_arac_yok"]
    assert calls[0]["data"]["status"] == "ok"
    assert {"timestamp", "event", "data"} <= set(calls[0])


def test_approval_and_rejection_are_logged(monkeypatch, read_logs, yes, no):
    add_fake_tool(monkeypatch, "t_risky", Counter(), RiskLevel.APPROVAL)
    execute("t_risky", {"n": 1}, yes)
    execute("t_risky", {"n": 2}, no)
    events = [e["event"] for e in read_logs()]
    assert events == ["approval", "tool_call", "rejected", "tool_call"]


# ---------- CLI ----------

def feed_input(monkeypatch, answers):
    answers = iter(answers)

    def fake_input(prompt=""):
        answer = next(answers)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr("builtins.input", fake_input)


@pytest.mark.parametrize("answer, expected", [
    ("e", True), ("Evet ", True), ("EVET", True),
    ("h", False), ("", False), ("tamam", False),
])
def test_cli_approver(monkeypatch, answer, expected):
    feed_input(monkeypatch, [answer])
    assert cli_approver("delete_files", {}, "neden") is expected


def test_run_cli_session(monkeypatch, capsys):
    feed_input(monkeypatch, ["Boyle_Arac_Yok", "", "list_files", "{bozuk", "q"])
    run_cli()
    out = capsys.readouterr().out
    assert "Durum: error" in out
    assert "geçerli bir JSON değil" in out


@pytest.mark.parametrize("stop", [EOFError(), KeyboardInterrupt()])
def test_run_cli_exits_cleanly(monkeypatch, stop):
    feed_input(monkeypatch, [stop])
    run_cli()  # hata fırlatmadan bitmeli


# ---------- Sohbet modu (run_chat) ----------

import assistant.main as main_module
from assistant.brain import Decision
from assistant.errors import LLMError


@pytest.fixture
def chat(monkeypatch):
    """run_chat'i gerçek model olmadan çalıştırır: OllamaClient, route ve think sahte."""
    state = {"decisions": {}, "executed": []}
    monkeypatch.setattr(main_module, "OllamaClient", lambda cfg: object())
    monkeypatch.setattr(main_module, "route", lambda client, text: {"action": "open_app", "message": ""})

    def fake_think(client, text):
        d = state["decisions"][text]
        if isinstance(d, Exception):
            raise d
        return d

    def fake_execute(tool, args, approver=None):
        state["executed"].append((tool, args))
        return {"tool": tool, "status": "ok", "result": {"ok": True}, "error": None, "duration_ms": 1}

    monkeypatch.setattr(main_module, "think", fake_think)
    monkeypatch.setattr(main_module, "execute", fake_execute)
    return state


def test_run_chat_session(monkeypatch, capsys, chat):
    chat["decisions"] = {
        "Not defterini aç": Decision(kind="tool_call", tool="open_app", args={"name": "notepad"}),
        "Onu sil": Decision(kind="clarify", message="Hangi dosyayı?"),
        "Şiir yaz": Decision(kind="refuse", message="Şiir yazamam."),
        "Bozuk": LLMError("model çöktü"),
    }
    feed_input(monkeypatch, ["Not defterini aç", "", "Onu sil", "Şiir yaz", "Bozuk", "Q"])
    main_module.run_chat()
    out = capsys.readouterr().out
    assert chat["executed"] == [("open_app", {"name": "notepad"})]   # sadece araç kararı çalıştırıldı
    assert "Asistan: Hangi dosyayı?" in out
    assert "Asistan: Şiir yazamam." in out
    assert "Model hatası: model çöktü" in out                      # hata programı çökertmedi
    assert "Durum: ok" in out


@pytest.mark.parametrize("stop", [EOFError(), KeyboardInterrupt()])
def test_run_chat_exits_cleanly(monkeypatch, chat, stop):
    feed_input(monkeypatch, [stop])
    main_module.run_chat()


def test_run_chat_model_unavailable(monkeypatch, capsys, chat):
    def broken_route(client, text):
        raise LLMError("Ollama'ya bağlanılamadı")
    monkeypatch.setattr(main_module, "route", broken_route)
    main_module.run_chat()          # input hiç istenmemeli, düzgünce bitmeli
    assert "Model başlatılamadı" in capsys.readouterr().out
