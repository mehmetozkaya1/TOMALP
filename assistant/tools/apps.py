from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from urllib.parse import quote_plus
import os
import webbrowser

from assistant.tools.registry import register_tool, RiskLevel

SEARCH_URL = "https://www.google.com/search?q="
MAX_QUERY_CHARS = 200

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

class WebSearchParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(
        max_length=MAX_QUERY_CHARS,
        description=(
            "Aranacak metin, kullanıcının söylediği gibi; örneğin 'istanbul hava durumu' veya "
            "'C# dersleri'. Boş olamaz, en fazla 200 karakter. Web adresi değil, arama "
            "kelimeleri yaz."
        ),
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

def web_search(query):
    if query is None or query.strip() == "":
        raise ValueError("Aranacak metin boş olamaz!")
    url = SEARCH_URL + quote_plus(query.strip())
    webbrowser.open(url)
    return {
        "query": query,
        "url": url,
        "opened": True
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

register_tool(
    name="web_search",
    description=(
        "Varsayılan tarayıcıda Google araması açar ve sonuçları kullanıcıya gösterir. "
        "Sonuçları senin okumanı sağlamaz; sadece arama sayfasını açar. 'url' açılan adresi, "
        "'opened' tarayıcının açıldığını gösterir. Kullanıcı bir şeyi internette aramak, "
        "araştırmak veya 'Google'da bak' demek istediğinde kullan. Tarayıcıyı açmak için "
        "open_app'i, arama için bunu kullan; run_powershell ile tarayıcı açmaya çalışma."
    ),
    func=web_search,
    risk_level=RiskLevel.SAFE,
    params=WebSearchParams,
)