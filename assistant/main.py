import json
import sys

from assistant.llm import OllamaClient, load_config
from assistant.errors import LLMError
from assistant.brain import route, think
from assistant.tools import registry
from assistant.executor import execute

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


def run_chat():
    client = OllamaClient(load_config()["llm"])
    print("Model yükleniyor (ilk seferde 30-40 sn sürebilir)...")
    try:
        route(client, "Not defterini aç")
    except LLMError as e:
        print(f"Model başlatılamadı: {e}")
        return
    print("Hazır. Çıkmak için 'q' yaz.")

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

        try:
            decision = think(client, user_text)
        except LLMError as e:
            print(f"Model hatası: {e}")
            continue

        if decision.kind == "clarify" or decision.kind == "refuse":
            print(f"Asistan: {decision.message}")
            continue

        print(f"Araç: {decision.tool}")
        print(f"Argümanlar: {decision.args}")
        result = execute(decision.tool, decision.args, approver=cli_approver)
        print_result(result)


if __name__ == "__main__":
    if "--manual" in sys.argv:
        run_cli() # eski mod: araç adı + JSON
    else:
        run_chat() # yeni mod: Türkçe cümle
