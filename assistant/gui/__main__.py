"""Arayüzü başlatır: python -m assistant.gui   (--tepside: pencereyi açmadan tepside başlar)"""
import sys

from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from assistant.core import Assistant
from assistant.gui.hotkey import GlobalHotkey, HotkeyError, display_hotkey
from assistant.gui.window import MainWindow
from assistant.llm import OllamaClient, load_config


def build_voice(voice_config):
    """🎤 için kayıtçı, Whisper ve ses; ilk tıklamada worker thread'inde bir kez çağrılır."""
    from assistant.voice.recorder import Recorder
    from assistant.voice.stt import Transcriber
    from assistant.voice.tts import make_speaker
    return Recorder.from_config(voice_config), Transcriber.from_config(voice_config), make_speaker(voice_config)


def run(argv=None):
    argv = sys.argv if argv is None else argv
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("TOMALP")
    config = load_config()
    gui_config = config.get("gui", {}) or {}
    use_tray = bool(gui_config.get("tray", True)) and QSystemTrayIcon.isSystemTrayAvailable()
    hotkey_text = (gui_config.get("hotkey") or "").strip()
    app.setQuitOnLastWindowClosed(not use_tray)

    hotkey = None
    if hotkey_text:
        try:
            hotkey = GlobalHotkey(hotkey_text)
        except HotkeyError as e:
            print(f"Kısayol kullanılamıyor: {e}", file=sys.stderr)
            hotkey_text = ""

    window = MainWindow(lambda approver: Assistant(OllamaClient(config["llm"]), approver),
                        model_name=config["llm"]["model"], voice_factory=lambda: build_voice(config.get("voice", {})),
                        tray=use_tray, hotkey_text=hotkey_text)
    if hotkey is not None:
        if hotkey.register():
            hotkey.pressed.connect(window.listen_from_anywhere)
        else:
            window.hotkey_hint.setText(f"{display_hotkey(hotkey_text)} başka bir programda kullanılıyor")
    if not (use_tray and "--tepside" in argv):
        window.show()
    code = app.exec()
    if hotkey is not None:
        hotkey.unregister()
    return code


if __name__ == "__main__":
    sys.exit(run())
