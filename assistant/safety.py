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
    # Bu işlerin kendi araçları var; PowerShell ile yapılırsa güvenlik önlemleri atlanır
    # (örneğin Remove-Item Geri Dönüşüm Kutusu'nu kullanmaz, dosyaları kalıcı siler).
    "remove-item": "PowerShell ile dosya silmek yasak; delete_files aracını kullan.",
    "move-item": "PowerShell ile dosya taşımak yasak; move_files aracını kullan.",
    "stop-process": "PowerShell ile uygulama kapatmak yasak; close_app aracını kullan.",
    "stop-computer": "PowerShell ile bilgisayarı kapatmak yasak; shutdown aracını kullan.",
    "restart-computer": "PowerShell ile yeniden başlatmak yasak; shutdown aracını kullan.",
    "shutdown": "PowerShell ile kapatma/yeniden başlatma yasak; shutdown aracını kullan.",
    "taskkill": "PowerShell ile uygulama kapatmak yasak; close_app aracını kullan.",
}


def classify(tool, args):
    if tool.risk_check is not None:
        level, reason = tool.risk_check(args)
        if not isinstance(level, RiskLevel):
            raise ValueError(f"{tool.name} aracının risk_check'i geçersiz bir seviye döndürdü: {level!r}")
        return level, reason
    if tool.name != "run_powershell":
        return tool.risk, "Aracın kendi risk seviyesi."

    command = args["command"].lower().replace("/", "\\")
    for cmd, reason in FORBIDDEN_COMMANDS.items():
        if cmd in command:
            return RiskLevel.FORBIDDEN, reason
    return tool.risk, "Aracın kendi risk seviyesi."