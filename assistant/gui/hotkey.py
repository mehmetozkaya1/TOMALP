"""Her yerden çalışan klavye kısayolu (varsayılan Ctrl+Alt+Boşluk).

Windows'un RegisterHotKey işlevini kullanır: tuşlara basıldığında Windows, gizli bir pencereye
WM_HOTKEY mesajı gönderir. Klavye dinlenmez, kaydedilmez; yalnızca bu tek tuş birleşimi bildirilir.
Kısayol başka bir program tarafından alınmışsa kayıt başarısız olur ve uygulama kısayolsuz çalışır.
"""
import ctypes
import ctypes.wintypes
import sys

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
MODIFIERS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN}
NAMED_KEYS = {"space": 0x20, "bosluk": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B,
              "home": 0x24, "end": 0x23, "insert": 0x2D, "pause": 0x13}
NAMED_KEYS.update({f"f{n}": 0x6F + n for n in range(1, 13)})
HOTKEY_ID = 0x7A11


class HotkeyError(ValueError):
    pass


def parse_hotkey(text):
    """'ctrl+alt+space' -> (modifiers, virtual_key). En az bir değiştirici tuş zorunludur
    (yalnız bir harfi her yerde yakalamak yazmayı bozardı)."""
    parts = [p.strip().lower() for p in (text or "").split("+") if p.strip()]
    if len(parts) < 2:
        raise HotkeyError(f"Kısayol en az bir değiştirici ve bir tuştan oluşmalı: {text!r}")
    *mods, key = parts
    modifiers = 0
    for mod in mods:
        if mod not in MODIFIERS:
            raise HotkeyError(f"Bilinmeyen değiştirici tuş: {mod!r} (ctrl, alt, shift, win olabilir)")
        modifiers |= MODIFIERS[mod]
    if key in NAMED_KEYS:
        vk = NAMED_KEYS[key]
    elif len(key) == 1 and key.isascii() and key.isalnum():
        vk = ord(key.upper())
    else:
        raise HotkeyError(f"Bilinmeyen tuş: {key!r}")
    return modifiers, vk


def display_hotkey(text):
    """'ctrl+alt+space' -> 'Ctrl + Alt + Boşluk' (arayüzde gösterilir)."""
    names = {"ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win",
             "space": "Boşluk", "bosluk": "Boşluk", "enter": "Enter", "esc": "Esc"}
    return " + ".join(names.get(p.strip().lower(), p.strip().upper()) for p in text.split("+"))


class GlobalHotkey(QWidget):
    """Hiç gösterilmeyen yardımcı pencere. register() başarılıysa her basışta `pressed` yayılır."""
    pressed = Signal()

    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.text = text
        self.modifiers, self.vk = parse_hotkey(text)
        self.registered = False

    def register(self):
        if sys.platform != "win32" or self.registered:
            return self.registered
        hwnd = int(self.winId())        # gösterilmeden de bir pencere tutamacı oluşur
        self.registered = bool(ctypes.windll.user32.RegisterHotKey(
            hwnd, HOTKEY_ID, self.modifiers | MOD_NOREPEAT, self.vk))
        return self.registered

    def unregister(self):
        if self.registered:
            ctypes.windll.user32.UnregisterHotKey(int(self.winId()), HOTKEY_ID)
            self.registered = False

    def nativeEvent(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            msg = ctypes.wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.pressed.emit()
                return True, 0
        return super().nativeEvent(event_type, message)
