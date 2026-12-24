"""safety.classify ve run_powershell yasak komut listesi testleri."""
import pytest

from assistant.executor import execute
from assistant.safety import classify
from assistant.tools import registry
from assistant.tools.registry import RiskLevel

POWERSHELL = registry.get_tool("run_powershell")

FORBIDDEN = [
    "Format-Volume -DriveLetter D",
    "Set-ExecutionPolicy Unrestricted",
    "reg delete HKCU\\Software\\X",
    "reg.exe query x",
    "Get-ChildItem HKLM:\\Software",
    "Get-ItemProperty hkcu:\\Software",
    "Start-Process cmd -Verb RunAs",
    "Invoke-Expression 'dir'",
    "iex 'dir'",
    "Invoke-WebRequest http://x.com",
    "iwr http://x.com",
    "(New-Object Net.WebClient).DownloadString('http://x')",
    "Get-ChildItem C:\\Windows\\System32",
    "Get-ChildItem C:/Windows/System32",          # '/' ile dolanma girişimi
    "dir 'C:\\Program Files'",
    "Remove-Item C:\\Users\\x\\Desktop\\*.tmp",
    "REMOVE-ITEM x",                              # büyük harf
    "Move-Item a.txt b.txt",
    "Stop-Process -Name notepad",
    "Stop-Computer",
    "Restart-Computer -Force",
    "shutdown /s /t 0",
    "taskkill /F /IM chrome.exe",
]

ALLOWED = [
    "Get-Process",
    "Get-Date",
    "Get-ChildItem $env:USERPROFILE",
    "Get-CimInstance Win32_OperatingSystem | Select-Object Caption",
]


@pytest.mark.parametrize("command", FORBIDDEN)
def test_forbidden_commands(command):
    level, reason = classify(POWERSHELL, {"command": command})
    assert level == RiskLevel.FORBIDDEN
    assert reason


@pytest.mark.parametrize("command", ALLOWED)
def test_allowed_commands_still_need_approval(command):
    level, _ = classify(POWERSHELL, {"command": command})
    assert level == RiskLevel.APPROVAL


@pytest.mark.parametrize("command, tool_hint", [
    ("Remove-Item x", "delete_files"),
    ("Move-Item a b", "move_files"),
    ("Stop-Process -Name x", "close_app"),
    ("taskkill /IM x", "close_app"),
    ("Stop-Computer", "shutdown"),
])
def test_forbidden_reason_points_to_right_tool(command, tool_hint):
    _, reason = classify(POWERSHELL, {"command": command})
    assert tool_hint in reason


@pytest.mark.parametrize("name", ["list_files", "lock_pc", "delete_files", "shutdown"])
def test_other_tools_keep_own_risk(name):
    tool = registry.get_tool(name)
    level, _ = classify(tool, {})
    assert level == tool.risk


def test_forbidden_command_never_reaches_user_or_shell(yes, fake_run, read_logs):
    result = execute("run_powershell", {"command": "Remove-Item C:\\x"}, yes)
    assert result["status"] == "rejected"
    assert not yes.asked
    assert fake_run.calls == []
    assert "rejected" in [e["event"] for e in read_logs()]
