from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
import os

from assistant.tools.registry import register_tool, RiskLevel

APPS = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "word": "winword.exe",
}

class OpenAppParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Literal["notepad", "calculator", "paint", "explorer", "chrome", "edge", "word"] = Field(
        description=(
            "Açılacak uygulama. Türkçe adları şu karşılıklara çevir: Not Defteri=notepad, "
            "Hesap Makinesi=calculator, Paint=paint, Dosya Gezgini=explorer, "
            "Chrome/Google Chrome=chrome, Edge/Microsoft Edge=edge, Word/Microsoft Word=word. "
            "Bu listede olmayan bir uygulama açılamaz."
        )
    )

def open_app(name):
    app_name = APPS.get(name)
    if app_name is None:
        raise ValueError(f"{name} uygulama listesinde yer almıyor. Uygulamalar: {', '.join(APPS.keys())}")
    os.startfile(app_name)
    return {
        "app": name,
        "started": True
    }

register_tool(
    name="open_app",
    description=(
        "Bilgisayarda izin verilen uygulamalardan birini açar: Not Defteri, Hesap Makinesi, Paint, "
        "Dosya Gezgini, Chrome, Edge veya Word. Uygulamayı başlatır ve kapanmasını beklemez. "
        "'started' uygulamanın başlatıldığını gösterir. Yalnızca bu listedeki uygulamalar "
        "açılabilir; listede olmayan bir uygulama istenirse kullanıcıya açılamayacağını söyle, "
        "run_powershell ile açmaya çalışma. Dosya açmak veya web sitesine gitmek için değil, "
        "yalnızca uygulamanın kendisini açmak için kullanılır."
    ),
    func=open_app,
    risk_level=RiskLevel.SAFE,
    params=OpenAppParams,
)