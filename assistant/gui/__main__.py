"""Arayüzü başlatır: python -m assistant.gui"""
import sys

from PySide6.QtWidgets import QApplication

from assistant.core import Assistant
from assistant.gui.window import MainWindow
from assistant.llm import OllamaClient, load_config


def build_voice(voice_config):
    """🎤 için kayıtçı, Whisper ve ses; ilk tıklamada worker thread'inde bir kez çağrılır."""
    from assistant.voice.recorder import Recorder
    from assistant.voice.stt import Transcriber
    from assistant.voice.tts import make_speaker
    return Recorder.from_config(voice_config), Transcriber.from_config(voice_config), make_speaker(voice_config)


def run():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("TOMALP")
    config = load_config()
    window = MainWindow(lambda approver: Assistant(OllamaClient(config["llm"]), approver),
                        model_name=config["llm"]["model"], voice_factory=lambda: build_voice(config.get("voice", {})))
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
