import json
import sys

from assistant.llm import OllamaClient, load_config
from assistant.errors import LLMError
from assistant.tools import registry
from assistant.executor import execute
from assistant.core import Assistant

# "/" ile başlayan satırlar modele gitmez, asistanın kendisi işler.
COMMANDS = {
    "/yardim": "Komutları listeler",
    "/manuel": "Elle araç çağırma modu (araç adı + JSON); 'q' ile sohbete dönülür",
    "/ses": "Sesli modu başlatır",
    "/arayuz": "Arayüzü açar",
    "/cik": "Çıkar ('q' de olur)",
}

def cli_approver(tool_name, args, reason):
    print(f"Araç Adı: {tool_name}")
    print(f"Argümanlar: {args}")
    print(f"Neden: {reason}")

    user_input = input("Onaylıyor musun? (e/h): ")
    user_input = user_input.strip().lower()

    if user_input == "e" or user_input == "evet":
        return True
    return False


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


def print_reply(reply):
    print(f"Asistan: {reply.message}")
    if reply.kind == "done":
        print(f"(Araç: {reply.tool}, argümanlar: {reply.args})")
        print(json.dumps(reply.result["result"], ensure_ascii=False, indent=2))


def print_help():
    print("Komutlar:")
    for name, description in COMMANDS.items():
        print(f"  {name:9} {description}")
    print("Bunların dışında yazdığın her cümle asistana gider.")


def run_command(command):
    """Bir '/' komutunu işler. Sohbete devam edilecekse True, çıkılacaksa False döndürür."""
    command = command.strip().lower()
    if command == "/cik":
        return False
    if command == "/yardim":
        print_help()
    elif command == "/manuel":
        run_cli()
        print("Sohbet moduna dönüldü.")
    elif command == "/ses":
        print("Sesli mod henüz hazır değil.")
    elif command == "/arayuz":
        print("Arayüz henüz hazır değil.")
    else:
        print(f"Bilinmeyen komut: {command}. Komutları görmek için /yardim yazın.")
    return True


def run_chat():
    client = OllamaClient(load_config()["llm"])
    assistant = Assistant(client, cli_approver)
    print("Model yükleniyor (ilk seferde 30-40 sn sürebilir)...")
    try:
        assistant.warm_up()
    except LLMError as e:
        print(f"Model başlatılamadı: {e}")
        return
    print("Hazır. Komutlar için /yardim, çıkmak için q yaz.")

    while True:
        print()
        try:
            user_text = input("Sen: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if user_text.lower() == "q":
            break
        if user_text == "":
            continue
        if user_text.startswith("/"):
            if not run_command(user_text):
                break
            continue

        print_reply(assistant.handle(user_text))


if __name__ == "__main__":
    if "--manual" in sys.argv:
        run_cli() # eski mod: araç adı + JSON
    elif "--ses" in sys.argv:
        print("Sesli mod henüz hazır değil.")
    elif "--arayuz" in sys.argv:
        print("Arayüz henüz hazır değil.")
    else:
        run_chat() # varsayılan: Türkçe cümle
