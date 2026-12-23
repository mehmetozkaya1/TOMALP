import time
import subprocess
from dataclasses import dataclass
from pydantic import BaseModel, Field, ConfigDict

from assistant.logger import log_event
from assistant.tools.registry import register_tool, RiskLevel

CMD_BASE_LIST = ["powershell", "-NoProfile", "-NonInteractive", "-Command"]
ENCODING_PREFIX = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8;"
TIMEOUT_SEC = 30
MAX_OUTPUT_CHARS = 2000

@dataclass
class ShellResult:
    stdout: str
    stderr: str
    exit_code: int | None
    timed_out: bool
    truncated: bool
    duration_ms: int = 0

def _calculate_duration(start_time, end_time):
    return round((end_time - start_time) * 1000)


def _truncate(text):
    if text is None:
        text = ""
    text = text.strip()
    if len(text) > MAX_OUTPUT_CHARS:
        return text[:MAX_OUTPUT_CHARS] + f"... [çıktı kesildi, toplam {len(text)} karakter.]", True
    return text, False

class RunPowershellParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    command: str = Field(description="Çalıştırılacak powershell komutu.")

def run_powershell(command: str) -> ShellResult:
    start_time = time.perf_counter()
    full_command = ENCODING_PREFIX + command
    complete_command = CMD_BASE_LIST + [full_command]
    try:
        response = subprocess.run(complete_command, shell=False, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        result = ShellResult("", f"Komut {TIMEOUT_SEC} saniye içerisinde işlenemedi!", None, timed_out=True, truncated=False)
    except FileNotFoundError:
        result = ShellResult("", "Powershell bulunamadı!", None, timed_out=False, truncated=False)
    else:
        stdout, stdout_truncation = _truncate(response.stdout)
        stderr, stderr_truncation = _truncate(response.stderr)
        result = ShellResult(stdout, stderr, response.returncode, timed_out=False, truncated= stdout_truncation or stderr_truncation)

    end_time = time.perf_counter()
    time_passed_ms = _calculate_duration(start_time, end_time)
    result.duration_ms = time_passed_ms
    log_event("tool_call", tool="run_powershell", command=command, stdout=result.stdout, stderr=result.stderr, exit_code=result.exit_code, timed_out=result.timed_out, truncated=result.truncated, duration_ms=result.duration_ms)
    return result


register_tool(
    name="run_powershell",
    description="Powershell komutlarını çalıştırır. Yalnızca diğer araçlardan hiçbiri isteği karşılamıyorsa kullan. Her kullanımda kullanıcıdan onay istenir.",
    func=run_powershell,
    risk_level=RiskLevel.APPROVAL,
    params=RunPowershellParams
)