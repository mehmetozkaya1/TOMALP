"""Pano (kopyala / yapıştır metni) ve ekran görüntüsü.

İşletim sistemi çağrıları `api` nesnesinde; testler onu sahtesiyle değiştirir.
"""
import ctypes
import os
import time
from ctypes import wintypes
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from assistant.tools import files
from assistant.tools.registry import register_tool, RiskLevel

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
MAX_CLIPBOARD_CHARS = 6000          # modele gönderilecek en fazla karakter
SCREENSHOT_SUBFOLDER = "Screenshots"


class WindowsDesktop:
    """Gerçek Windows çağrıları. Testlerde kullanılmaz."""

    def _apis(self):
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        user32.GetClipboardData.restype = wintypes.HANDLE
        user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        user32.SetClipboardData.restype = wintypes.HANDLE
        user32.OpenClipboard.argtypes = [wintypes.HWND]
        kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
        return user32, kernel32

    def _open(self, user32):
        for _ in range(10):                # pano başka bir programda açıksa kısa süre bekle
            if user32.OpenClipboard(None):
                return
            time.sleep(0.05)
        raise OSError("Pano şu anda başka bir program tarafından kullanılıyor.")

    def get_clipboard(self):
        user32, kernel32 = self._apis()
        self._open(user32)
        try:
            handle = user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""
            pointer = kernel32.GlobalLock(handle)
            try:
                return ctypes.wstring_at(pointer) if pointer else ""
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()

    def set_clipboard(self, text):
        user32, kernel32 = self._apis()
        data = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(data)
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        pointer = kernel32.GlobalLock(handle)
        ctypes.memmove(pointer, data, size)
        kernel32.GlobalUnlock(handle)
        self._open(user32)
        try:
            user32.EmptyClipboard()
            if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                raise OSError("Metin panoya yazılamadı.")
        finally:
            user32.CloseClipboard()

    def screenshot(self, path):
        from PIL import ImageGrab
        image = ImageGrab.grab(all_screens=True)
        image.save(path)
        return image.size


api = WindowsDesktop()


class ClipboardParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["read", "write"] = Field(description=(
        "'read' panodaki (kopyalanmış) metni okur: 'kopyaladığım metni özetle / çevir / oku'. 'write' text'i "
        "panoya kopyalar: 'bunu panoya kopyala'."
    ))
    text: str = Field(default="", max_length=5000, description="Yalnızca write için: panoya yazılacak metin.")

    @model_validator(mode="after")
    def _check_text(self):
        if self.action == "write" and not self.text:
            raise ValueError("write için text gerekli.")
        return self


class ScreenshotParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    open_after: bool = Field(default=False, description="True ise ekran görüntüsü alındıktan sonra açılıp gösterilir.")


def clipboard(action, text=""):
    if action == "write":
        api.set_clipboard(text)
        return {"action": action, "copied_chars": len(text)}
    content = api.get_clipboard()
    result = {"action": action, "empty": content.strip() == "", "chars": len(content),
              "text": content[:MAX_CLIPBOARD_CHARS]}
    if len(content) > MAX_CLIPBOARD_CHARS:
        result["truncated"] = True
    return result


def take_screenshot(open_after=False):
    folder = files.get_known_folder("Pictures") / SCREENSHOT_SUBFOLDER
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"TOMALP_{datetime.now():%Y%m%d_%H%M%S}.png"
    width, height = api.screenshot(path)
    if open_after:
        os.startfile(path)
    return {"saved": True, "file": path.name, "folder": f"Pictures\\{SCREENSHOT_SUBFOLDER}",
            "width": width, "height": height}


register_tool(
    name="clipboard",
    description=(
        "Panoyu (kopyala-yapıştır) kullanır. action='read' kullanıcının kopyaladığı metni okur; sonuçtaki 'text' "
        "o metindir ve kullanıcı istediyse onu özetleyebilir, çevirebilir veya açıklayabilirsin. 'empty' true ise "
        "panoda metin yoktur. action='write' verilen metni panoya kopyalar. Resim veya dosya kopyalanmışsa okunamaz."
    ),
    func=clipboard,
    risk_level=RiskLevel.SAFE,
    params=ClipboardParams,
    summary="Panodaki kopyalanmış metni okur ('kopyaladığımı özetle') ya da bir metni panoya kopyalar.",
)

register_tool(
    name="take_screenshot",
    description=(
        "Bütün ekranların görüntüsünü alıp Resimler\\Screenshots klasörüne PNG olarak kaydeder. open_after=true "
        "ise görüntüyü açar. Ekranda ne olduğunu okuyamaz veya anlatamaz; sadece kaydeder."
    ),
    func=take_screenshot,
    risk_level=RiskLevel.SAFE,
    params=ScreenshotParams,
    summary="Ekran görüntüsü alıp Resimler\\Screenshots klasörüne kaydeder.",
)
