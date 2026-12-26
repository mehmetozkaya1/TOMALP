from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
import psutil
import os
import ctypes
import subprocess
import platform
import time
import socket

from assistant.tools.registry import register_tool, RiskLevel

TOP_PROCESS_COUNT = 5
SETTINGS_PAGES = {
    "home": "ms-settings:",
    "bluetooth": "ms-settings:bluetooth",
    "wifi": "ms-settings:network-wifi",
    "display": "ms-settings:display",
    "sound": "ms-settings:sound",
    "battery": "ms-settings:batterysaver",
    "notifications": "ms-settings:notifications",
    "background": "ms-settings:personalization-background",
    "apps": "ms-settings:appsfeatures",
    "update": "ms-settings:windowsupdate",
}

class SystemInfoParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["ram", "disk", "battery", "top_processes", "overview", "os"] = Field(description=(
        "İstenen bilgi türü: 'ram' (bellek kullanımı), 'disk' (C: sürücüsünün doluluğu), "
        "'battery' (pil yüzdesi, şarjda olup olmadığı, kalan süre), 'top_processes' "
        "(en çok bellek kullanan 5 program) veya 'overview' (RAM + disk + pil birlikte; "
        "birden fazla bilgi ya da genel durum sorulduğunda, örneğin 'RAM ve pil durumu') veya "
        "'os' (Windows sürümü, bilgisayar adı, işlemci, açık kalma süresi)."
    ))

class OpenSettingsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: Literal["home", "bluetooth", "wifi", "display", "sound", "battery", "notifications", "background", "apps", "update"] = Field(description=(
        "Açılacak Ayarlar sayfası: 'home' (Ayarlar ana sayfası), 'bluetooth' (Bluetooth ve "
        "cihazlar), 'wifi' (Wi-Fi / kablosuz ağ), 'display' (ekran, parlaklık, çözünürlük), "
        "'sound' (ses), 'battery' (pil ve güç tasarrufu), 'notifications' (bildirimler), "
        "'background' (masaüstü arka planı / duvar kağıdı), 'apps' (yüklü uygulamalar), "
        "'update' (Windows Update)."
    ))

class LockPcParams(BaseModel):
    # Bu aracın parametresi yok; yapay zeka {} göndermeli, başka bir şey gönderirse reddedilir.
    model_config = ConfigDict(extra="forbid")

class ShutdownParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["shutdown", "restart"] = Field(
        default="shutdown",
        description="'shutdown' bilgisayarı kapatır, 'restart' yeniden başlatır.",
    )
    delay_seconds: int = Field(
        default=60, ge=30, le=3600,
        description=(
            "Kaç saniye sonra yapılacağı; en az 30, en fazla 3600 (1 saat). Kullanıcının "
            "işlerini kaydedip gerekirse iptal edebilmesi için en az 30 saniye beklenir."
        ),
    )

class CancelShutdownParams(BaseModel):
    # Parametresi yok.
    model_config = ConfigDict(extra="forbid")

def _ram_info():
    info = psutil.virtual_memory()
    return {
        "kind": "ram",
        "total_gb": round(info.total / 1024 ** 3, 1),
        "used_gb": round(info.used / 1024 ** 3, 1),
        "available_gb": round(info.available / 1024 ** 3, 1),
        "percent": info.percent
    }


def _disk_info():
    info = psutil.disk_usage("C:\\")
    return {
        "kind": "disk",
        "drive": "C:\\",
        "total_gb": round(info.total / 1024 ** 3, 1),
        "used_gb": round(info.used / 1024 ** 3, 1),
        "free_gb": round(info.free / 1024 ** 3, 1),
        "percent": info.percent
    }


def _battery_info():
    info = psutil.sensors_battery()
    if info is None:
        return {
            "kind": "battery",
            "has_battery": False
        }
    
    return {
        "kind": "battery",
        "has_battery": True,
        "percent": info.percent,
        "plugged_in": info.power_plugged,
        "minutes_left": None if info.secsleft < 0 else round(info.secsleft / 60)
    }


EDITION_NAMES = {   # platform.win32_edition() teknik adları -> bilinen adlar
    "Core": "Home", "CoreSingleLanguage": "Home Single Language", "CoreN": "Home N",
    "Professional": "Pro", "ProfessionalN": "Pro N", "Enterprise": "Enterprise", "Education": "Education",
}


def _os_info():
    version = platform.version()                       # örn. 10.0.26100
    build = int(version.split(".")[-1]) if version.split(".")[-1].isdigit() else 0
    release = platform.release()
    if release == "10" and build >= 22000:             # Windows 11 de kendini '10' diye bildirir
        release = "11"
    edition = platform.win32_edition() or ""
    uptime_min = round((time.time() - psutil.boot_time()) / 60)
    return {
        "kind": "os",
        "windows": f"Windows {release} {EDITION_NAMES.get(edition, edition)}".strip(),
        "version": version,
        "computer_name": socket.gethostname(),
        "processor": platform.processor(),
        "cpu_cores": psutil.cpu_count(logical=True),
        "uptime_hours": round(uptime_min / 60, 1),
    }


def _top_processes():
    processes = []
    for p in psutil.process_iter(["name", "pid", "memory_info"]):
        info = p.info
        if info["memory_info"] is None:
            continue
        processes.append({
            "name": info["name"],
            "pid": info["pid"],
            "memory_mb": round(info["memory_info"].rss / 1024 ** 2, 1),
        })

    sorted_processes = sorted(processes, key=lambda x: x["memory_mb"], reverse=True)

    return {
        "kind": "top_processes",
        "processes": sorted_processes[:TOP_PROCESS_COUNT],
    }


def system_info(kind):
    result = None
    match kind:
        case "ram":
            result = _ram_info()
        case "disk":
            result = _disk_info()
        case "battery":
            result = _battery_info()
        case "top_processes":
            result = _top_processes()
        case "overview":
            # Tek soruda birden fazla bilgi ("RAM ve pil") istenince model aracı iki kez çağırmıyordu.
            result = {"kind": "overview", "ram": _ram_info(), "disk": _disk_info(), "battery": _battery_info()}
        case "os":
            result = _os_info()
    return result


def open_settings(page):
    setting_page = SETTINGS_PAGES.get(page)
    if setting_page is None:
        raise ValueError(f"{page} isimli bir ayar sayfası yok. Ayar sayfaları: {', '.join(SETTINGS_PAGES.keys())}")
    os.startfile(setting_page)
    return {
        "page": page,
        "opened": True
    }


def lock_pc():
    result = ctypes.windll.user32.LockWorkStation()
    if result == 0:
        raise OSError("Bilgisayar kilitlenemedi!")
    return {
        "locked": True
    }


SHUTDOWN_ACTIONS = {
    "shutdown": ("/s", "kapatılacak"),
    "restart": ("/r", "yeniden başlatılacak"),
}


def preview_shutdown(action="shutdown", delay_seconds=60):
    _, verb = SHUTDOWN_ACTIONS[action]
    return (
        f"Bilgisayar {delay_seconds} saniye sonra {verb}. Kaydedilmemiş işler kaybolabilir. "
        "Bu süre içinde 'kapatmayı iptal et' denerek vazgeçilebilir."
    )


def shutdown(action="shutdown", delay_seconds=60):
    flag, _ = SHUTDOWN_ACTIONS[action]
    response = subprocess.run(
        ["shutdown", flag, "/t", str(delay_seconds)],
        capture_output=True, text=True, encoding="oem", errors="replace", timeout=15,
    )
    if response.returncode != 0:
        raise OSError(f"Kapatma zamanlanamadı: {(response.stdout + response.stderr).strip()}")
    return {
        "action": action,
        "delay_seconds": delay_seconds,
        "scheduled": True
    }


def cancel_shutdown():
    response = subprocess.run(
        ["shutdown", "/a"],
        capture_output=True, text=True, encoding="oem", errors="replace", timeout=15,
    )
    if response.returncode == 1116:
        return {"cancelled": False, "message": "Zamanlanmış bir kapatma yoktu."}
    if response.returncode != 0:
        raise OSError(f"Kapatma iptal edilemedi: {(response.stdout + response.stderr).strip()}")
    return {"cancelled": True, "message": "Zamanlanmış kapatma iptal edildi."}

register_tool(
    "system_info",
    description=(
        "Bilgisayarın anlık durumunu okur, hiçbir şeyi değiştirmez. "
        "kind='ram': toplam, kullanılan ve boş bellek (GB) ile kullanım yüzdesi. "
        "kind='disk': C: sürücüsünün toplam, dolu ve boş alanı (GB) ile doluluk yüzdesi. "
        "kind='battery': pil yüzdesi, şarja takılı olup olmadığı ve kalan süre (dakika); "
        "has_battery=false ise bilgisayarda pil yoktur, minutes_left=null ise süre bilinmiyordur "
        "veya cihaz şarjdadır. "
        "kind='top_processes': en çok bellek kullanan 5 programın adı, numarası (pid) ve "
        "kullandığı bellek (MB). "
        "kind='overview': RAM, disk ve pil bilgisinin üçü birlikte. "
        "kind='os': Windows sürümü (örn. Windows 11 Home), sürüm numarası, bilgisayar adı, işlemci, "
        "çekirdek sayısı ve bilgisayarın kaç saattir açık olduğu. "
        "'Bilgisayar neden yavaş?', 'ne kadar şarjım kaldı?', 'diskte yer var mı?' gibi sorularda "
        "ve 'Windows sürümüm ne?', 'bilgisayarın adı ne?' gibi sorularda "
        "kullan; bu bilgiler için run_powershell kullanma. Bir soru RAM, disk ve pilden birden "
        "fazlasını istiyorsa ('RAM ve pil durumu', 'bilgisayarın genel durumu') kind='overview' kullan."
    ),
    func=system_info,
    risk_level=RiskLevel.SAFE,
    params=SystemInfoParams,
    summary=(
        "RAM, disk doluluğu, pil durumu, en çok bellek kullanan programlar ve Windows sürümü / bilgisayar "
        "adı gibi bilgileri okur; bilgisayarın durumu, yavaşlığı ya da sürümü sorulduğunda kullan."
    )
)

register_tool(
    name="open_settings",
    description=(
        "Windows Ayarlar uygulamasını istenen sayfada açar: Bluetooth, Wi-Fi, ekran, ses, pil, "
        "bildirimler, arka plan, uygulamalar veya Windows Update. Yalnızca sayfayı gösterir, "
        "hiçbir ayarı kendisi değiştirmez; değişikliği kullanıcı yapar. Wi-Fi / Bluetooth'u açıp "
        "kapatmak için set_radio'yu, parlaklığı değiştirmek için set_brightness'ı, sesi değiştirmek "
        "için media_control'ü kullan; bu aracı yalnızca kullanıcı ayar SAYFASINI görmek istediğinde "
        "('Bluetooth ayarlarını aç', 'ekran ayarlarına git') ya da bu araçların yapamadığı bir ayar için "
        "kullan. Ayarı run_powershell ile değiştirmeye çalışma. Listede olmayan bir sayfa istenirse en "
        "yakın sayfayı ya da 'home'u aç."
    ),
    func=open_settings,
    risk_level=RiskLevel.SAFE,
    params=OpenSettingsParams,
    summary=(
        "Windows Ayarlar'ı ilgili sayfada açar (Bluetooth, Wi-Fi, ekran, ses, pil, bildirimler, arka "
        "plan, uygulamalar, güncelleme); ayarı değiştirmez, kullanıcı 'ayarlarını aç' dediğinde kullan."
    )
)

register_tool(
    name="lock_pc",
    description=(
        "Bilgisayarı kilitler (Win+L ile aynı): kilit ekranına geçer. Açık programlar ve "
        "dosyalar olduğu gibi kalır, hiçbir veri kaybolmaz; kullanıcı şifresiyle geri döner. "
        "Parametre almaz, boş argüman ({}) gönder. Kullanıcı 'bilgisayarı kilitle', 'ekranı "
        "kilitle' gibi bir şey istediğinde kullan. Bilgisayarı kapatmak, yeniden başlatmak veya "
        "oturumu kapatmak için kullanılmaz."
    ),
    func=lock_pc,
    risk_level=RiskLevel.SAFE,
    params=LockPcParams,
    summary="Bilgisayarı kilitler (Win+L); kapatmak veya yeniden başlatmak için değil."
)

register_tool(
    name="shutdown",
    description=(
        "Bilgisayarı belirli bir süre sonra kapatır (action='shutdown') veya yeniden başlatır "
        "(action='restart'). Süre en az 30 saniye, varsayılan 60 saniyedir; bu sürede kullanıcı "
        "işlerini kaydedebilir veya cancel_shutdown ile iptal edebilir. Her kullanımda kullanıcıdan "
        "onay istenir. Bilgisayarı kilitlemek için değil (onun için lock_pc), kapatmak veya yeniden "
        "başlatmak için kullanılır. Kapatmak için run_powershell kullanma; PowerShell ile kapatma "
        "yasaktır."
    ),
    func=shutdown,
    risk_level=RiskLevel.APPROVAL,
    params=ShutdownParams,
    preview=preview_shutdown,
    summary="Bilgisayarı belirli bir süre sonra kapatır veya yeniden başlatır."
)

register_tool(
    name="cancel_shutdown",
    description=(
        "shutdown ile zamanlanmış bir kapatma veya yeniden başlatmayı iptal eder. Kullanıcı "
        "'kapatmayı iptal et', 'dur, kapatma', 'vazgeçtim' gibi bir şey derse hemen kullan. "
        "Parametre almaz, boş argüman ({}) gönder. Zamanlanmış kapatma yoksa cancelled=false döner; "
        "bu bir hata değildir."
    ),
    func=cancel_shutdown,
    risk_level=RiskLevel.SAFE,
    params=CancelShutdownParams,
    summary="Zamanlanmış kapatma veya yeniden başlatmayı iptal eder ('vazgeçtim', 'kapanmasın' gibi)."
)