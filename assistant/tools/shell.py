import subprocess
from dataclasses import dataclass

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


def _truncate(text):
    if text is None:
        text = ""
    if len(text) > MAX_OUTPUT_CHARS:
        return text[:MAX_OUTPUT_CHARS] + f"... [çıktı kesildi, toplam {len(text)} karakter.]", True
    return text, False

def run_powershell(command: str) -> ShellResult:
    full_command = ENCODING_PREFIX + command
    complete_command = CMD_BASE_LIST + [full_command]
    try:
        response = subprocess.run(complete_command, shell=False, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        return ShellResult("", f"Komut {TIMEOUT_SEC} saniye içerisinde işlenemedi!", None, timed_out=True, truncated=False)
    except FileNotFoundError:
        return ShellResult("", "Powershell bulunamadı!", None, timed_out=False, truncated=False)

    stdout, stdout_truncation = _truncate(response.stdout)
    stderr, stderr_truncation = _truncate(response.stderr)
    return ShellResult(stdout, stderr, response.returncode, timed_out=False, truncated= stdout_truncation or stderr_truncation)

if __name__ == "__main__":
    response = run_powershell("Get-Date")
    print(response.stdout)
