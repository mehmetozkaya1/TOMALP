"""Uygulama araçları testleri. Hiçbir uygulama gerçekten açılmaz/kapanmaz, tarayıcı açılmaz."""
import time
from types import SimpleNamespace

import pytest

from assistant.executor import execute
from assistant.tools import apps


# ---------- open_app ----------

@pytest.mark.parametrize("name", list(apps.APPS))
def test_open_app(startfile, name):
    result = execute("open_app", {"name": name})
    assert result["status"] == "ok"
    assert result["result"] == {"app": name, "started": True}
    assert startfile.calls == [(apps.APPS[name],)]


@pytest.mark.parametrize("args", [{"name": "cmd"}, {"name": "regedit"}, {}, {"name": "notepad", "x": 1}])
def test_open_app_invalid(startfile, args):
    assert execute("open_app", args)["status"] == "error"
    assert startfile.calls == []


def test_open_app_direct_unknown_name():
    with pytest.raises(ValueError):
        apps.open_app("cmd")


# ---------- web_search ----------

def test_web_search_url_encoding(browser):
    result = execute("web_search", {"query": "  C# dersleri & örnek  "})
    assert result["status"] == "ok"
    url = result["result"]["url"]
    assert url == apps.SEARCH_URL + "C%23+dersleri+%26+%C3%B6rnek"
    assert browser.calls == [(url,)]


@pytest.mark.parametrize("query", ["", "   "])
def test_web_search_empty(browser, query):
    assert execute("web_search", {"query": query})["status"] == "error"
    assert browser.calls == []


def test_web_search_too_long(browser):
    assert execute("web_search", {"query": "a" * (apps.MAX_QUERY_CHARS + 1)})["status"] == "error"
    assert browser.calls == []


# ---------- close_app ----------

@pytest.fixture
def running(monkeypatch):
    """Sahte işlem sayacı. `running.counts` sırayla döndürülecek sayılar; sonuncusu tekrar eder."""
    state = SimpleNamespace(counts=[1])

    def fake_count(process_name):
        if len(state.counts) > 1:
            return state.counts.pop(0)
        return state.counts[0]

    monkeypatch.setattr(apps, "_running_count", fake_count)
    monkeypatch.setattr(time, "sleep", lambda s: None)   # bekleme döngüsü testi yavaşlatmasın
    return state


def test_close_app_approved(running, fake_run, yes):
    # preview: 1, _closable_process: 1 (iki kez) , taskkill sonrası: 0
    running.counts = [1, 1, 1, 0]
    result = execute("close_app", {"name": "notepad"}, yes)
    assert result["status"] == "ok"
    assert result["result"]["closed"] is True
    assert result["result"]["remaining"] == 0
    assert fake_run.commands == [["taskkill", "/IM", "notepad.exe"]]
    assert "notepad (notepad.exe, 1 işlem) kapatılacak" in yes.last_reason


def test_close_app_never_forces(running, fake_run, yes):
    running.counts = [1, 1, 1, 0]
    execute("close_app", {"name": "chrome"}, yes)
    assert "/F" not in fake_run.commands[0]


def test_close_app_still_open_after_wait(running, fake_run, yes):
    running.counts = [1]       # hiç kapanmıyor (örneğin "kaydet?" sorusu açık)
    result = execute("close_app", {"name": "word"}, yes)
    assert result["status"] == "ok"
    assert result["result"]["closed"] is False
    assert result["result"]["remaining"] == 1


def test_close_app_not_running_does_not_ask(running, fake_run, yes):
    running.counts = [0]
    result = execute("close_app", {"name": "paint"}, yes)
    assert result["status"] == "error"
    assert "çalışmıyor" in result["error"]
    assert not yes.asked
    assert fake_run.calls == []


def test_close_app_denied(running, fake_run, no):
    assert execute("close_app", {"name": "notepad"}, no)["status"] == "rejected"
    assert fake_run.calls == []


@pytest.mark.parametrize("name", ["explorer", "svchost", "winlogon"])
def test_close_app_not_allowed(running, fake_run, yes, name):
    assert execute("close_app", {"name": name}, yes)["status"] == "error"
    assert not yes.asked
    assert fake_run.calls == []


def test_running_count_ignores_case(monkeypatch):
    procs = [SimpleNamespace(info={"name": n}) for n in ["Notepad.EXE", "notepad.exe", "chrome.exe", None]]
    monkeypatch.setattr(apps.psutil, "process_iter", lambda attrs: procs)
    assert apps._running_count("notepad.exe") == 2
    assert apps._running_count("mspaint.exe") == 0
