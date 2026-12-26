"""Sistem araçları testleri. Ekran kilitlenmez, bilgisayar kapanmaz, Ayarlar açılmaz."""
from types import SimpleNamespace

import pytest

from assistant.executor import execute
from assistant.tools import system


# ---------- system_info ----------

def test_ram_info_real():
    """psutil'den SADECE okur."""
    data = execute("system_info", {"kind": "ram"})["result"]
    assert data["kind"] == "ram"
    assert data["total_gb"] > 0
    assert 0 <= data["percent"] <= 100


def test_disk_info_real():
    data = execute("system_info", {"kind": "disk"})["result"]
    assert data["drive"] == "C:\\"
    assert data["total_gb"] >= data["free_gb"] >= 0


def test_no_battery(monkeypatch):
    monkeypatch.setattr(system.psutil, "sensors_battery", lambda: None)
    assert execute("system_info", {"kind": "battery"})["result"] == {"kind": "battery", "has_battery": False}


@pytest.mark.parametrize("secsleft, minutes", [(3600, 60), (-1, None), (-2, None)])
def test_battery(monkeypatch, secsleft, minutes):
    fake = SimpleNamespace(percent=80, power_plugged=False, secsleft=secsleft)
    monkeypatch.setattr(system.psutil, "sensors_battery", lambda: fake)
    data = execute("system_info", {"kind": "battery"})["result"]
    assert data["has_battery"] is True
    assert data["percent"] == 80
    assert data["plugged_in"] is False
    assert data["minutes_left"] == minutes


def test_top_processes_sorted_and_limited(monkeypatch):
    mb = 1024 ** 2
    procs = [SimpleNamespace(info={"name": f"p{i}", "pid": i, "memory_info": SimpleNamespace(rss=i * mb)})
             for i in range(1, 9)]
    procs.append(SimpleNamespace(info={"name": "erisilemez", "pid": 99, "memory_info": None}))
    monkeypatch.setattr(system.psutil, "process_iter", lambda attrs: procs)
    data = execute("system_info", {"kind": "top_processes"})["result"]
    assert [p["name"] for p in data["processes"]] == ["p8", "p7", "p6", "p5", "p4"]
    assert data["processes"][0] == {"name": "p8", "pid": 8, "memory_mb": 8.0}


def test_top_processes_real():
    data = execute("system_info", {"kind": "top_processes"})["result"]
    assert 0 < len(data["processes"]) <= system.TOP_PROCESS_COUNT


@pytest.mark.parametrize("args", [{"kind": "cpu"}, {}, {"kind": "ram", "x": 1}])
def test_system_info_invalid(args):
    assert execute("system_info", args)["status"] == "error"


# ---------- open_settings ----------

@pytest.mark.parametrize("page", list(system.SETTINGS_PAGES))
def test_open_settings(startfile, page):
    result = execute("open_settings", {"page": page})
    assert result["result"] == {"page": page, "opened": True}
    assert startfile.calls == [(system.SETTINGS_PAGES[page],)]
    assert system.SETTINGS_PAGES[page].startswith("ms-settings:")


@pytest.mark.parametrize("args", [{"page": "regedit"}, {"page": "C:\\Windows"}, {}])
def test_open_settings_invalid(startfile, args):
    assert execute("open_settings", args)["status"] == "error"
    assert startfile.calls == []


# ---------- lock_pc ----------

def test_lock_pc(lock):
    result = execute("lock_pc", {})
    assert result["status"] == "ok"
    assert result["result"] == {"locked": True}
    assert len(lock.calls) == 1


def test_lock_pc_failure(lock):
    lock.result = 0
    result = execute("lock_pc", {})
    assert result["status"] == "error"
    assert "OSError" in result["error"]


def test_lock_pc_rejects_args(lock):
    assert execute("lock_pc", {"force": True})["status"] == "error"
    assert lock.calls == []


# ---------- shutdown ----------

def test_shutdown_default(fake_run, yes):
    result = execute("shutdown", {}, yes)
    assert result["status"] == "ok"
    assert result["result"] == {"action": "shutdown", "delay_seconds": 60, "scheduled": True}
    assert fake_run.commands == [["shutdown", "/s", "/t", "60"]]
    assert "60 saniye sonra kapatılacak" in yes.last_reason


def test_restart(fake_run, yes):
    execute("shutdown", {"action": "restart", "delay_seconds": 120}, yes)
    assert fake_run.commands == [["shutdown", "/r", "/t", "120"]]
    assert "120 saniye sonra yeniden başlatılacak" in yes.last_reason


@pytest.mark.parametrize("args", [
    {"delay_seconds": 0},
    {"delay_seconds": 29},
    {"delay_seconds": 3601},
    {"action": "logoff"},
    {"action": "shutdown", "force": True},
])
def test_shutdown_invalid_args(fake_run, yes, args):
    assert execute("shutdown", args, yes)["status"] == "error"
    assert not yes.asked
    assert fake_run.calls == []


@pytest.mark.parametrize("approver_name", ["no", None])
def test_shutdown_without_approval(fake_run, request, approver_name):
    approver = request.getfixturevalue(approver_name) if approver_name else None
    assert execute("shutdown", {}, approver)["status"] == "rejected"
    assert fake_run.calls == []


def test_shutdown_command_fails(fake_run, yes):
    fake_run.returncode = 1190
    fake_run.stdout = "Zaten zamanlanmış bir kapatma var."
    result = execute("shutdown", {}, yes)
    assert result["status"] == "error"
    assert "OSError" in result["error"]
    assert "Zaten zamanlanmış" in result["error"]


# ---------- cancel_shutdown ----------

def test_cancel_shutdown(fake_run):
    result = execute("cancel_shutdown", {})   # SAFE: onaylayıcı gerekmez
    assert result["status"] == "ok"
    assert result["result"]["cancelled"] is True
    assert fake_run.commands == [["shutdown", "/a"]]


def test_cancel_shutdown_nothing_scheduled(fake_run):
    fake_run.returncode = 1116
    result = execute("cancel_shutdown", {})
    assert result["status"] == "ok"
    assert result["result"]["cancelled"] is False


def test_cancel_shutdown_other_failure(fake_run):
    fake_run.returncode = 5
    assert execute("cancel_shutdown", {})["status"] == "error"


def test_system_info_overview_combines_ram_disk_battery():
    # "RAM ve pil durumu" gibi birden fazla bilgi tek çağrıda gelsin.
    data = execute("system_info", {"kind": "overview"})["result"]
    assert data["kind"] == "overview"
    assert data["ram"]["kind"] == "ram" and data["disk"]["kind"] == "disk" and data["battery"]["kind"] == "battery"


def test_system_info_os_reports_windows_version():
    data = execute("system_info", {"kind": "os"})["result"]
    assert data["kind"] == "os"
    assert data["windows"].startswith("Windows ")
    assert "Core" not in data["windows"]          # teknik ad değil, bilinen ad (Home ...)
    assert data["cpu_cores"] >= 1 and data["uptime_hours"] >= 0
