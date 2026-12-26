import json
import os
import subprocess
import sys
import time
from pathlib import Path

from assistant import cli_ui as ui
from assistant.llm import OllamaClient, load_config
from assistant.errors import LLMError
from assistant.tools import registry
from assistant.executor import execute
from assistant.core import Assistant

# "/" ile başlayan satırlar modele gitmez, asistanın kendisi işler.
COMMANDS = {
    "/yardim": "Komutları listeler",
    "/yeni": "Yeni konuşma başlatır (asistan önceki konuşmayı unutur)",
    "/manuel": "Elle araç çağırma modu (araç adı + JSON); 'q' ile sohbete dönülür",
    "/ses": "Sesli moda geçer; '/ses windows' ya da '/ses piper' ile ses seçilir ('çık' deyince buraya dönülür)",
    "/arayuz": "Arayüzü açar",
    "/cik": "Çıkar ('q' de olur)",
}


def cli_approver(tool_name, args, reason):
    # Onay kutusunu cli_ui çiziyor; sadece 'e' / 'evet' onay sayılır.
    return ui.approval_box(tool_name, args, reason)


def print_result(result):
    print(f"Durum: {result['status']}")
    print(f"Geçen Süre: {result['duration_ms']} ms")
    if result["error"]:
        print(f"Hata: {result['error']}")
    else:
        print("Sonuç:")
        print(json.dumps(result["result"], ensure_ascii=False, indent=2))


def run_cli():
    while True:
        print()
        print(f"Araçlar: {', '.join(registry.TOOLS.keys())}")
        try:
            user_input = input("Seçmek istediğiniz araç adını giriniz (çıkmak için 'q'): ").strip().lower()
            if user_input == "q":
                break
            arguments = input("Argümanlar (JSON): ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if arguments == "":
            arguments_json = {}
        else:
            try:
                arguments_json = json.loads(arguments)
            except json.JSONDecodeError as e:
                print(f"Hata: Argümanlar geçerli bir JSON değil ({e}).")
                print('Örnek: {"folder": "Downloads", "pattern": "*.pdf"}')
                continue

        result = execute(tool_name=user_input, args=arguments_json, approver=cli_approver)
        print_result(result)


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def launch_gui():
    """Arayüzü AYRI bir süreçte açar; CLI çalışmaya devam eder.
    pythonw.exe konsol penceresi açmaz; yoksa normal python kullanılır."""
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pythonw if pythonw.exists() else sys.executable)
    env = dict(os.environ, PYTHONPATH=str(PROJECT_ROOT))
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([exe, "-m", "assistant.gui"], cwd=str(PROJECT_ROOT), env=env, creationflags=flags)


def run_command(command, assistant=None):
    """Bir '/' komutunu işler. Sohbete devam edilecekse True, çıkılacaksa False döndürür."""
    command, _, argument = command.strip().lower().partition(" ")
    argument = argument.strip()
    if command == "/cik":
        return False
    if command == "/yardim":
        ui.print_help(COMMANDS)
    elif command == "/yeni":
        if assistant is not None:
            assistant.reset()
        ui.info("Yeni konuşma başladı; önceki konuşma unutuldu.")
    elif command == "/manuel":
        run_cli()
        ui.info("Sohbet moduna dönüldü.")
    elif command == "/ses":
        from assistant.voice.voice_mode import run_voice   # ses kütüphaneleri sadece gerekince yüklensin
        run_voice(assistant, tts_engine=argument or None)
    elif command == "/arayuz":
        launch_gui()
        ui.info("Arayüz ayrı bir pencerede açılıyor; burada yazmaya devam edebilirsin.")
    else:
        ui.info(f"Bilinmeyen komut: {command}. Komutları görmek için /yardim yazın.", style="yellow")
    return True


def run_chat():
    config = load_config()["llm"]
    assistant = Assistant(OllamaClient(config), cli_approver)
    ui.show_banner(config["model"])

    start = time.perf_counter()
    try:
        with ui.warming_up():
            assistant.warm_up()
    except LLMError as e:
        ui.warm_up_failed(e)
        return
    ui.ready(time.perf_counter() - start)

    while True:
        try:
            user_text = ui.ask_user().strip()
        except (EOFError, KeyboardInterrupt):
            break
        if user_text.lower() == "q":
            break
        if user_text == "":
            continue
        if user_text.startswith("/"):
            if not run_command(user_text, assistant):
                break
            continue

        start = time.perf_counter()
        ui.start_thinking()
        try:
            reply = assistant.handle(user_text)
        finally:
            ui.stop_thinking()   # onay sorusu geldiyse zaten durdurulmuştu
        ui.print_reply(reply, time.perf_counter() - start)

    ui.goodbye()


def option_value(name):
    """'--tts windows' gibi bir seçeneğin değerini döndürür; yoksa None."""
    if name in sys.argv:
        index = sys.argv.index(name)
        if index + 1 < len(sys.argv):
            return sys.argv[index + 1]
    return None


if __name__ == "__main__":
    if "--manual" in sys.argv:
        run_cli()      # eski mod: araç adı + JSON
    elif "--ses" in sys.argv:
        from assistant.voice.voice_mode import run_voice
        run_voice(tts_engine=option_value("--tts"))
    elif "--arayuz" in sys.argv:
        from assistant.gui.__main__ import run as run_gui   # PySide6 sadece arayüz istenince yüklensin
        sys.exit(run_gui())
    else:
        run_chat()     # varsayılan: Türkçe cümle
