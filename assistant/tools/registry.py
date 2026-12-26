from enum import Enum
from dataclasses import dataclass
from typing import Callable
from pydantic import BaseModel

TOOLS = {}

class RiskLevel(Enum):
    SAFE = "serbest"
    APPROVAL = "onaylı"
    FORBIDDEN = "yasak"

@dataclass
class Tool:
    name: str
    description: str
    func: Callable
    risk: RiskLevel
    params: type[BaseModel]
    summary: str
    preview: Callable | None = None
    # İsteğe bağlı: risk değerlere göre değişiyorsa (örn. Wi-Fi açmak serbest, kapatmak onaylı)
    # risk_check(args) -> (RiskLevel, gerekçe) döndürür.
    risk_check: Callable | None = None

def register_tool(name, description, func, risk_level, params, summary: str, preview=None, risk_check=None):
    if name in TOOLS:
        raise ValueError(f"{name} aracı zaten mevcut.")
    if not isinstance(risk_level, RiskLevel):
        raise ValueError(f"{risk_level} geçerli bir risk seviyesi değil!")
    if not (isinstance(params, type) and issubclass(params, BaseModel)):
        raise ValueError("params bir pydantic BaseModel sınıfı olmalı!")
    if preview is not None and not callable(preview):
        raise ValueError("preview bir fonksiyon olmalı!")
    if not isinstance(summary, str) or summary.strip() == "":
        raise ValueError("Araç özeti boş olamaz!")
    if risk_check is not None and not callable(risk_check):
        raise ValueError("risk_check bir fonksiyon olmalı!")
    new_tool = Tool(name, description, func, risk_level, params, summary, preview, risk_check)
    TOOLS[name] = new_tool


def get_tool(name) -> Tool | None:
    return TOOLS.get(name)