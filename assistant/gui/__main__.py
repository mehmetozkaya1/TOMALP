"""Arayüzü başlatır: python -m assistant.gui"""
import sys

from PySide6.QtWidgets import QApplication

from assistant.core import Assistant
from assistant.gui.window import MainWindow
from assistant.llm import OllamaClient, load_config


def run():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("TOMALP")
    config = load_config()["llm"]
    window = MainWindow(lambda approver: Assistant(OllamaClient(config), approver), model_name=config["model"])
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
