"""run_powershell testleri. Gerçek PowerShell çalışmaz; subprocess.run sahtedir."""
import subprocess

from assistant.executor import execute
from assistant.tools import shell
from assistant.tools.shell import run_powershell


def test_command_is_built_safely(fake_run):
    run_powershell("Get-Date")
    args, kwargs = fake_run.calls[0]
    assert args[:-1] == shell.CMD_BASE_LIST
    assert args[-1] == shell.ENCODING_PREFIX + "Get-Date"
    assert kwargs["shell"] is False
    assert kwargs["timeout"] == shell.TIMEOUT_SEC
    assert kwargs["encoding"] == "utf-8"


def test_output_and_exit_code(fake_run):
    fake_run.stdout = "  merhaba şğı\n"
    fake_run.stderr = ""
    fake_run.returncode = 0
    result = run_powershell("Get-Date")
    assert result.stdout == "merhaba şğı"
    assert result.exit_code == 0
    assert result.timed_out is False
    assert result.truncated is False
    assert result.duration_ms >= 0


def test_error_output_kept_separately(fake_run):
    fake_run.stderr = "hata oldu"
    fake_run.returncode = 1
    result = run_powershell("Get-Bozuk")
    assert result.stderr == "hata oldu"
    assert result.exit_code == 1


def test_long_output_is_truncated(fake_run):
    fake_run.stdout = "a" * (shell.MAX_OUTPUT_CHARS + 1000)
    result = run_powershell("x")
    assert result.truncated is True
    assert result.stdout.startswith("a" * shell.MAX_OUTPUT_CHARS)
    assert "çıktı kesildi" in result.stdout


def test_timeout(fake_run):
    fake_run.raises = subprocess.TimeoutExpired(cmd="powershell", timeout=30)
    result = run_powershell("Start-Sleep 100")
    assert result.timed_out is True
    assert result.exit_code is None


def test_powershell_missing(fake_run):
    fake_run.raises = FileNotFoundError()
    result = run_powershell("Get-Date")
    assert "bulunamadı" in result.stderr
    assert result.exit_code is None


def test_truncate_handles_none():
    assert shell._truncate(None) == ("", False)


def test_through_executor_needs_approval(fake_run, yes, no):
    assert execute("run_powershell", {"command": "Get-Date"}, no)["status"] == "rejected"
    assert fake_run.calls == []
    result = execute("run_powershell", {"command": "Get-Date"}, yes)
    assert result["status"] == "ok"
    assert result["result"]["exit_code"] == 0   # dataclass sözlüğe çevrilmiş olmalı
