from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
import psutil

from assistant.tools.registry import register_tool, RiskLevel

TOP_PROCESS_COUNT = 5

class SystemInfoParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["ram", "disk", "battery", "top_processes"] = Field(description=(
        "İstenen bilgi türü: 'ram' (bellek kullanımı), 'disk' (C: sürücüsünün doluluğu), "
        "'battery' (pil yüzdesi, şarjda olup olmadığı, kalan süre) veya 'top_processes' "
        "(en çok bellek kullanan 5 program)."
    ))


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
    return result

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
        "'Bilgisayar neden yavaş?', 'ne kadar şarjım kaldı?', 'diskte yer var mı?' gibi sorularda "
        "kullan; bu bilgiler için run_powershell kullanma. Bir soru birden fazla bilgi "
        "gerektiriyorsa (örneğin yavaşlık için hem 'ram' hem 'top_processes') aracı her tür için "
        "ayrı çağır."
    ),
    func=system_info,
    risk_level=RiskLevel.SAFE,
    params=SystemInfoParams,
)