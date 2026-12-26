from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from urllib.parse import quote_plus
import os
import subprocess
import time
import webbrowser
import psutil

from assistant.tools.registry import register_tool, RiskLevel

# Kapatılabilecek uygulamalar ve çalışırken görünen işlem adları.
# Dosya Gezgini (explorer) BİLEREK yok: kapatılırsa görev çubuğu ve masaüstü de kaybolur.
# Hesap Makinesi çalışırken işlem adı calc.exe değil CalculatorApp.exe olur.
CLOSABLE_APPS = {
    "notepad": "notepad.exe",
    "calculator": "CalculatorApp.exe",
    "paint": "mspaint.exe",
    "chrome": "chrome.exe",
    "edge": "msedge.exe",
    "word": "WINWORD.EXE",
}
CLOSE_WAIT_SEC = 3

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
            "Bu listede olmayan uygulamalar için open_any_app kullanılır."
        )
    )

class CloseAppParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Literal["notepad", "calculator", "paint", "chrome", "edge", "word"] = Field(
        description=(
            "Kapatılacak uygulama. Türkçe adları şu karşılıklara çevir: Not Defteri=notepad, "
            "Hesap Makinesi=calculator, Paint=paint, Chrome=chrome, Edge=edge, Word=word. "
            "Dosya Gezgini ve listede olmayan uygulamalar kapatılamaz."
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

def _running_count(process_name):
    count = 0
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() == process_name.lower():
            count += 1
    return count

def _closable_process(name):
    process_name = CLOSABLE_APPS.get(name)
    if process_name is None:
        raise ValueError(f"{name} kapatılabilecek uygulamalar listesinde yok. Uygulamalar: {', '.join(CLOSABLE_APPS.keys())}")
    if _running_count(process_name) == 0:
        raise ValueError(f"{name} şu anda çalışmıyor.")
    return process_name

def preview_close_app(name):
    process_name = _closable_process(name)
    return (
        f"{name} ({process_name}, {_running_count(process_name)} işlem) kapatılacak. "
        "Kaydedilmemiş değişiklik varsa uygulama kaydetmek isteyip istemediğini sorabilir."
    )

def close_app(name):
    process_name = _closable_process(name)
    # /F (zorla) YOK: Uygulamaya normal "kapan" isteği gönderilir, böylece kaydedilmemiş
    # işler için soru sorabilir. Zorla kapatmak veri kaybına yol açabilir.
    response = subprocess.run(
        ["taskkill", "/IM", process_name],
        capture_output=True, text=True, encoding="oem", errors="replace", timeout=15,
    )
    remaining = _running_count(process_name)
    waited = 0.0
    while remaining > 0 and waited < CLOSE_WAIT_SEC:
        time.sleep(0.5)
        waited += 0.5
        remaining = _running_count(process_name)
    return {
        "app": name,
        "closed": remaining == 0,
        "remaining": remaining,
        "message": (response.stdout + response.stderr).strip()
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
        "açılabilir; listede olmayan bir uygulama için open_any_app'i kullan, "
        "run_powershell ile açmaya çalışma. Dosya açmak veya web sitesine gitmek için değil, "
        "yalnızca uygulamanın kendisini açmak için kullanılır."
    ),
    func=open_app,
    risk_level=RiskLevel.SAFE,
    params=OpenAppParams,
    summary=(
        "İzin verilen uygulamalardan birini açar: Not Defteri, Hesap Makinesi, Paint, "
        "Dosya Gezgini, Chrome, Edge, Word; bunların dışındaki uygulamalar için open_any_app."
    )
)

register_tool(
    name="close_app",
    description=(
        "Çalışan bir uygulamayı kapatır: Not Defteri, Hesap Makinesi, Paint, Chrome, Edge veya Word. "
        "Uygulamaya normal kapanma isteği gönderir (zorla kapatmaz); kaydedilmemiş değişiklik "
        "varsa uygulama kullanıcıya kaydetmek isteyip istemediğini sorabilir. Her kullanımda "
        "kullanıcıdan onay istenir. 'closed' uygulamanın kapandığını gösterir; closed=false ise "
        "uygulama büyük ihtimalle kaydetme sorusu soruyordur, kullanıcıya bunu söyle. Uygulama "
        "çalışmıyorsa hata verir. Dosya Gezgini kapatılamaz. Uygulama kapatmak için run_powershell "
        "kullanma."
    ),
    func=close_app,
    risk_level=RiskLevel.APPROVAL,
    params=CloseAppParams,
    preview=preview_close_app,
    summary=(
        "Çalışan izinli bir uygulamayı kapatır: Not Defteri, Hesap Makinesi, Paint, Chrome, "
        "Edge, Word; Dosya Gezgini (Explorer) ve listede olmayan uygulamalar kapatılamaz, bunlar için refuse."
    )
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
    summary="Tarayıcıda Google araması açar; kullanıcı bir şeyi internette aramak veya araştırmak istediğinde kullan."
)