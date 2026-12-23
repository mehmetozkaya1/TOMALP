import json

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

        print(f"Durum: {result['status']}")
        print(f"Geçen Süre: {result['duration_ms']} ms")
        if result["error"]:
            print(f"Hata: {result['error']}")
        else:
            print("Sonuç:")
            print(json.dumps(result["result"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run_cli()