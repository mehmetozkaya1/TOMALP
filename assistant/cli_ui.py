"""CLI'nin görünümü: giriş ekranı, bekleme animasyonu, cevaplar, onay kutusu.
Sadece GÖRÜNÜM burada; akış (döngü, komutlar) main.py'de."""
import json
import sys

from rich.console import Console
from rich.json import JSON
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

# Terminal UTF-8 değilse (örneğin çıktı bir dosyaya yönlendirildiyse) blok karakterler hata vermesin.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

console = Console(highlight=False)

ACCENT = "#00d7ff"
BANNER = [
    "████████╗ ██████╗ ███╗   ███╗ █████╗ ██╗     ██████╗ ",
    "╚══██╔══╝██╔═══██╗████╗ ████║██╔══██╗██║     ██╔══██╗",
    "   ██║   ██║   ██║██╔████╔██║███████║██║     ██████╔╝",
    "   ██║   ██║   ██║██║╚██╔╝██║██╔══██║██║     ██╔═══╝ ",
    "   ██║   ╚██████╔╝██║ ╚═╝ ██║██║  ██║███████╗██║     ",
    "   ╚═╝    ╚═════╝ ╚═╝     ╚═╝╚═╝  ╚═╝╚══════╝╚═╝     ",
]
# Yukarıdan aşağı camgöbeğinden mora geçiş.
GRADIENT = ["#00d7ff", "#00afff", "#5f87ff", "#875fff", "#af5fff", "#d75fff"]

REPLY_STYLE = {
    # kind: (işaret, renk)
    "done": ("✓", "green"),
    "clarify": ("?", "yellow"),
    "refuse": ("✗", "magenta"),
    "error": ("!", "red"),
}

# Düşünürken dönen animasyon. Onay sorusu gelince durdurulması gerekiyor (yoksa soruyla karışır).
current_status = None


def show_banner(model_name):
    console.print()
    for line, color in zip(BANNER, GRADIENT):
        console.print(Text(line, style=f"bold {color}"))
    console.print()
    info = Text.assemble(
        ("  Masaüstü asistanı", "bold"),
        (" · ", "dim"), (model_name, ACCENT),
        (" · ", "dim"), ("/yardim", ACCENT),
        (" · ", "dim"), ("q", ACCENT), (" çıkış", "dim"),
    )
    console.print(info)
    console.print(Text("─" * 60, style="dim"))


def warming_up():
    return console.status(Text("Model yükleniyor... (ilk açılışta 30-40 sn sürebilir)", style=ACCENT),
                          spinner="dots", spinner_style=ACCENT)


def ready(seconds):
    console.print(Text.assemble(("✓ ", "bold green"), ("Hazır", "bold"), (f"  ({seconds:.1f} sn)", "dim")))


def warm_up_failed(error):
    console.print(Text.assemble(("✗ Model başlatılamadı: ", "bold red"), (str(error), "red")))
    console.print(Text("  Ollama çalışıyor mu? Başlat menüsünden Ollama'yı açıp tekrar dene.", style="dim"))


def ask_user():
    console.print()
    return console.input(f"[bold {ACCENT}]Sen[/] [dim]›[/] ")


def start_thinking():
    global current_status
    current_status = console.status(Text("Düşünüyor...", style="dim"), spinner="dots", spinner_style=ACCENT)
    current_status.start()


def stop_thinking():
    global current_status
    if current_status is not None:
        current_status.stop()
        current_status = None


def print_reply(reply, seconds=None):
    mark, color = REPLY_STYLE.get(reply.kind, ("•", "white"))
    # Text kullanıyoruz: mesajdaki '[' gibi karakterler renk kodu sanılmasın.
    console.print(Text.assemble((f"{mark} ", f"bold {color}"), ("TOMALP", f"bold {ACCENT}"),
                                (": ", "dim"), (reply.message, color if reply.kind != "done" else "")))
    if reply.steps and len(reply.steps) > 1:
        # Çok adımlı görev: her adımı numarasıyla göster.
        for number, step in enumerate(reply.steps, start=1):
            console.print(Text(f"  {number}. {step['tool']} · {json.dumps(step['args'], ensure_ascii=False)}",
                               style="dim"))
        if seconds is not None:
            console.print(Text(f"  {len(reply.steps)} adım · {seconds:.1f} sn", style="dim"))
    elif reply.tool is not None:
        meta = f"  {reply.tool} · {json.dumps(reply.args, ensure_ascii=False)}"
        if seconds is not None:
            meta += f" · {seconds:.1f} sn"
        console.print(Text(meta, style="dim"))
    # Asistan sonucu kendi cümlesiyle anlattıysa JSON gereksiz; sadece cümle kurulamadıysa ("Tamam.") göster.
    if (reply.kind == "done" and reply.message == "Tamam."
            and reply.result and reply.result.get("result") is not None):
        console.print(JSON(json.dumps(reply.result["result"], ensure_ascii=False)), soft_wrap=True)


def show_approval(tool_name, args, reason):
    """Onay kutusunu çizer (soru sormaz). Yazılı ve sesli mod ortak kullanır."""
    lines = reason.split("\n")
    # İlk satır genel risk açıklaması; önizleme (asıl önemli kısım) sonraki satırlarda.
    body = Text()
    body.append("Araç: ", style="dim")
    body.append(f"{tool_name}\n", style="bold")
    body.append("Argümanlar: ", style="dim")
    body.append(json.dumps(args, ensure_ascii=False) + "\n")
    preview = "\n".join(lines[1:]).strip()
    if preview:
        body.append("\n")
        body.append(preview, style="bold yellow")
    console.print(Panel(body, title="[bold yellow]⚠ Onay gerekiyor[/]", border_style="yellow",
                        expand=False, padding=(0, 1)))


def approval_box(tool_name, args, reason):
    """Onay sorusunu sarı bir kutu içinde gösterir; cevabı (True/False) döndürür."""
    was_thinking = current_status is not None
    stop_thinking()
    show_approval(tool_name, args, reason)
    answer = console.input("[bold yellow]Onaylıyor musun?[/] [dim](e/h)[/] ").strip().lower()
    if was_thinking:
        start_thinking()   # çok adımlı görevde sıradaki adım için beklerken animasyon dönsün
    return answer in ("e", "evet")


# ---------- sesli mod ----------

def voice_intro(stt_device, tts_engine):
    device = "ekran kartı" if stt_device == "cuda" else "işlemci"
    console.print(Text.assemble(("🎤 Sesli mod", f"bold {ACCENT}"), ("  ·  ", "dim"),
                                (f"Whisper: {device}", "dim"), ("  ·  ", "dim"), (f"ses: {tts_engine}", "dim")))
    info("  Enter'a bas ve konuş; susunca kayıt kendiliğinden biter. Çıkmak için 'çık' de ya da q yaz.")


def flush_keys():
    """Klavye arabelleğinde bekleyen tuşları atar. Dinlerken ya da cevap okunurken basılan
    bir Enter arabellekte kalırsa, sonraki tur onu yeni basış sanıp kendiliğinden başlıyordu."""
    try:
        import msvcrt
    except ImportError:      # Windows dışı
        return
    while msvcrt.kbhit():
        msvcrt.getwch()


def wait_for_turn():
    """Konuşma sırası: Enter = dinlemeye başla. Yazılan metni döndürür ('q' çıkış)."""
    flush_keys()
    console.print()
    return console.input(f"[bold {ACCENT}]🎤[/] [dim]Enter'a bas ve konuş (q: çık)[/] ")


def listening():
    """Kayıt sırasında dönen gösterge; durumu kayıt ilerledikçe güncellenir."""
    return console.status(Text("Dinliyorum...", style=ACCENT), spinner="point", spinner_style=ACCENT)


LISTEN_STATES = {
    "calibrating": "Ortam sesi ölçülüyor...",
    "waiting": "Dinliyorum... konuşabilirsin",
    "speaking": "Seni duyuyorum...",
    "done": "Yazıya çevriliyor...",
}


def heard(text):
    console.print(Text.assemble(("Sen ", f"bold {ACCENT}"), ("(sesli) ", "dim"), ("› ", "dim"), (text, "")))


def approval_heard(text, approved):
    mark, style = ("✓ Onaylandı", "bold green") if approved else ("✗ Onaylanmadı", "bold red")
    console.print(Text.assemble(("  Duyulan: ", "dim"), (repr(text) if text else "(hiçbir şey)", ""),
                                ("  →  ", "dim"), (mark, style)))


def info(message, style="dim"):
    console.print(Text(message, style=style))


def print_help(commands):
    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column(style=f"bold {ACCENT}")
    table.add_column()
    for name, description in commands.items():
        table.add_row(name, description)
    console.print(Panel(table, title="Komutlar", border_style="dim", expand=False))
    info("  Bunların dışında yazdığın her cümle asistana gider.")


def goodbye():
    console.print(Text("\nGörüşmek üzere!", style=f"bold {ACCENT}"))
