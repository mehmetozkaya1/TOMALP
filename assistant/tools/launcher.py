"""Başlat menüsündeki herhangi bir uygulamayı adıyla açar (Steam, Spotify, Discord, Excel ...).

Uygulama listesi Windows'un kendi `Get-StartApps` komutundan alınır (masaüstü + Mağaza uygulamaları)
ve birkaç dakika önbellekte tutulur. Sistem araçları (kayıt defteri, komut istemi, kaldırıcılar ...)
güvenlik nedeniyle açılmaz.
"""
import json
import os
import subprocess
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from assistant.errors import SecurityError
from assistant.tools.registry import register_tool, RiskLevel
from assistant.tools.textmatch import match_score, normalize

CACHE_SEC = 600
MIN_SCORE = 0.6
SUGGESTIONS = 5
START_APPS_COMMAND = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"

# Adında bunlardan biri geçen uygulamalar açılmaz (karşılaştırma normalize edilmiş adla yapılır).
BLOCKED_WORDS = [
    "uninstall", "kaldir", "remove", "registry", "regedit", "kayit defteri",
    "powershell", "command prompt", "komut istemi", "terminal", "cmd",
    "disk management", "disk yonetimi", "disk temizleme", "disk cleanup", "format",
    "recovery", "kurtarma", "reset", "sifirla", "system configuration", "sistem yapilandirmasi",
    "computer management", "bilgisayar yonetimi", "group policy", "grup ilkesi",
    "services", "hizmetler", "task scheduler", "gorev zamanlayici", "local security", "yerel guvenlik",
    "odbc", "iscsi", "windows tools", "windows araclari", "administrative tools", "yonetimsel araclar",
]

# Konuşurken söylenen kısa / İngilizce adlar -> Başlat menüsündeki ad (normalize edilmiş anahtarlar)
ALIASES = {
    "vs code": "Visual Studio Code", "vscode": "Visual Studio Code", "visual studio kod": "Visual Studio Code",
    "settings": "Ayarlar", "store": "Microsoft Store", "magaza": "Microsoft Store",
    "photos": "Fotoğraflar", "fotograf": "Fotoğraflar", "clock": "Saat", "alarm": "Saat",
    "calendar": "Takvim", "teams": "Microsoft Teams", "mail": "Outlook", "e posta": "Outlook",
}

_cache = {"time": 0.0, "apps": []}


def _start_menu_dirs():
    dirs = []
    for env in ("ProgramData", "APPDATA"):
        base = os.environ.get(env)
        if base:
            dirs.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return dirs


def _scan_shortcuts():
    """Yedek yol: Get-StartApps çalışmazsa Başlat menüsü kısayollarını tara."""
    apps = []
    for folder in _start_menu_dirs():
        if not folder.exists():
            continue
        for path in list(folder.rglob("*.lnk")) + list(folder.rglob("*.url")):
            apps.append({"name": path.stem, "target": str(path)})
    return apps


def _query_start_apps():
    response = subprocess.run(
        ["powershell", "-NoProfile", "-Command", START_APPS_COMMAND],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
    )
    if response.returncode != 0 or not response.stdout.strip():
        raise OSError((response.stderr or "Get-StartApps boş döndü").strip())
    data = json.loads(response.stdout)
    if isinstance(data, dict):          # tek uygulama varsa liste yerine nesne gelir
        data = [data]
    return [{"name": item["Name"], "target": "shell:AppsFolder\\" + item["AppID"]}
            for item in data if item.get("Name") and item.get("AppID")]


def installed_apps(refresh=False):
    if not refresh and _cache["apps"] and time.time() - _cache["time"] < CACHE_SEC:
        return _cache["apps"]
    try:
        apps = _query_start_apps()
    except (OSError, ValueError, subprocess.TimeoutExpired):
        apps = _scan_shortcuts()
    _cache.update(time=time.time(), apps=apps)
    return apps


def is_blocked(name):
    # Sözcük olarak aranır: "format" yasak ama "Information" içindeki "format" değil.
    n = " " + " ".join(normalize(name).replace("(", " ").replace(")", " ").split()) + " "
    return any(f" {word} " in n for word in BLOCKED_WORDS)


def best_matches(query, apps):
    scored = [(match_score(query, app["name"]), app) for app in apps]
    scored.sort(key=lambda t: (-t[0], len(t[1]["name"])))
    return scored


class OpenAnyAppParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80, description=(
        "Açılacak uygulamanın adı, Başlat menüsünde göründüğü gibi; örneğin 'Steam', 'Spotify', 'Discord', "
        "'Excel', 'Visual Studio Code', 'Ayarlar', 'Fotoğraflar'. Türkçe Windows'ta yerleşik uygulamaların adı "
        "Türkçedir (Not Defteri, Hesap Makinesi, Saat). Sesten yanlış duyulmuş olabilir; en olası adı yaz."
    ))


def open_any_app(name):
    apps = installed_apps()
    ranked = best_matches(ALIASES.get(normalize(name), name), apps)
    if not ranked or ranked[0][0] < MIN_SCORE:
        close = [app["name"] for score, app in ranked[:SUGGESTIONS] if score > 0.3]
        hint = f" Benzer adlar: {', '.join(close)}." if close else ""
        raise ValueError(f"'{name}' adında yüklü bir uygulama bulunamadı.{hint}")
    score, app = ranked[0]
    if is_blocked(app["name"]):
        raise SecurityError(f"'{app['name']}' bir sistem aracı; güvenlik nedeniyle açılamaz.")
    os.startfile(app["target"])
    return {"app": app["name"], "started": True, "exact": score >= 0.95}


register_tool(
    name="open_any_app",
    description=(
        "Bilgisayarda yüklü olan ve Başlat menüsünde görünen herhangi bir uygulamayı adıyla açar: oyunlar, "
        "Steam, Spotify, Discord, Office programları, Mağaza uygulamaları vb. Ad tam bilinmese de en yakın "
        "uygulamayı bulur; 'app' açılan uygulamanın gerçek adını gösterir, kullanıcıya bu adı söyle. "
        "Bulamazsa benzer adları içeren bir hata verir. Komut istemi, PowerShell, kayıt defteri, kaldırıcılar "
        "gibi sistem araçları açılamaz. Not Defteri, Hesap Makinesi, Paint, Dosya Gezgini, Chrome, Edge ve Word "
        "için open_app'i kullan; dosya veya klasör açmak için open_file'ı kullan."
    ),
    func=open_any_app,
    risk_level=RiskLevel.SAFE,
    params=OpenAnyAppParams,
    summary=(
        "open_app listesinde olmayan, bilgisayarda yüklü herhangi bir uygulamayı adıyla açar (Steam, Spotify, "
        "Discord, Excel, oyunlar ...); bir şey aramak / arattırmak için değil (onun için web_search)."
    ),
)
