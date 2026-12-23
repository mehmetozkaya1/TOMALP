from assistant.tools.registry import RiskLevel

FORBIDDEN_COMMANDS = {
    "format-": "Disk biçimlendirme yasak.",
    "set-executionpolicy": "PowerShell güvenlik politikasını değiştirmek yasak.",
    "reg ": "Kayıt defteri değişiklikleri yasak.",
    "reg.exe": "Kayıt defteri değişiklikleri yasak.",
    "hklm:": "Kayıt defterine erişim yasak.",
    "hkcu:": "Kayıt defterine erişim yasak.",
    "-verb runas": "Yönetici yetkisi istemek yasak.",
    "invoke-expression": "Metni komut olarak çalıştırmak yasak.",
    "iex ": "Metni komut olarak çalıştırmak yasak.",
    "invoke-webrequest": "İnternetten indirmek yasak.",
    "iwr ": "İnternetten indirmek yasak.",
    "downloadstring": "İnternetten indirmek yasak.",
    "c:\\windows": "Sistem klasörü yasak.",
    "c:\\program files": "Sistem klasörü yasak.",
}


def classify(tool, args):
    if tool.name != "run_powershell":
        return tool.risk, "Aracın kendi risk seviyesi."

    command = args["command"].lower().replace("/", "\\")
    for cmd, reason in FORBIDDEN_COMMANDS.items():
        if cmd in command:
            return RiskLevel.FORBIDDEN, reason
    return tool.risk, "Aracın kendi risk seviyesi."