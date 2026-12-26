"""Sesli mod: Enter → dinle → yazıya çevir → Assistant.handle() → cevabı sesli oku.

Beyin ve güvenlik kapısı CLI/arayüzle AYNI (Assistant). Sadece girdi (mikrofon), çıktı (hoparlör)
ve onaylayıcı değişir. Sesli onayda yalnızca açık bir "evet"/"onaylıyorum" onay sayılır;
anlaşılmayan ya da başka her cevap HAYIR sayılır."""
import re
import time

from assistant import cli_ui as ui
from assistant.errors import LLMError, VoiceError

# Bunlardan biri tek başına söylenirse sesli moddan çıkılır ("Chrome'u kapat" çıkış sayılmaz).
EXIT_PHRASES = {"çık", "çıkış", "sesli moddan çık", "sesli modu kapat", "görüşürüz", "güle güle"}
YES_WORDS = {"evet", "onaylıyorum", "onayla", "onaylı"}
NO_WORDS = {"hayır", "iptal", "vazgeç", "vazgeçtim", "istemiyorum", "dur", "onaylamıyorum", "yapma", "değil"}
APPROVAL_LISTEN_SEC = 6        # onay cevabı için en fazla bu kadar konuşma beklenir
SPOKEN_PREVIEW_CHARS = 220     # uzun önizlemeler (dosya listeleri) sesli okunurken kısaltılır


def words(text):
    """Türkçe küçük harf, noktalama yok: 'Evet, onaylıyorum.' -> ['evet', 'onaylıyorum']"""
    text = (text or "").replace("İ", "i").replace("I", "ı").lower()
    return re.sub(r"[^\w\s]", " ", text).split()


def is_exit(text):
    return " ".join(words(text)) in EXIT_PHRASES


def is_yes(text):
    """Sadece açık bir onay: 'evet'/'onaylıyorum' geçmeli VE hiçbir olumsuz sözcük geçmemeli.
    ('evet, hayır', 'onaylamıyorum', duyulamayan cevap -> HAYIR)"""
    tokens = set(words(text))
    return bool(tokens & YES_WORDS) and not (tokens & NO_WORDS)


def spoken_preview(reason):
    """Önizlemenin sesli okunacak kısa hali: dosya listesi okunmasın, ':' öncesi yeter."""
    lines = reason.split("\n")
    preview = " ".join(lines[1:]).strip() or lines[0]
    # Önce yollar: "C:\Users\...\Downloads klasöründeki" → "Downloads klasöründeki".
    # (Önce yapılmalı; yoksa aşağıdaki kesme 'C:' deki iki noktadan keser.)
    preview = re.sub(r"[A-Za-z]:\\(?:[^\\\s]+\\)*([^\\\s]+)", r"\1", preview)
    if ": " in preview and len(preview) > SPOKEN_PREVIEW_CHARS:
        preview = preview.split(": ")[0]          # dosya listesi okunmasın
    return preview[:SPOKEN_PREVIEW_CHARS]


class VoiceSession:
    def __init__(self, recorder, transcriber, speaker, approval_recorder=None):
        self.recorder = recorder
        self.transcriber = transcriber
        self.speaker = speaker
        # Onay cevabı için daha kısa bekleyen ayrı bir kayıtçı (verilmezse aynısı kullanılır).
        self.approval_recorder = approval_recorder or recorder
        self.assistant = None

    def say(self, text):
        """Sesli okur; ses çıkmazsa sesli mod durmasın, uyarı ekranda kalsın."""
        try:
            self.speaker.speak(text)
        except VoiceError as e:
            ui.info(f"(Sesli okunamadı: {e})", style="yellow")

    def listen(self, recorder=None):
        """Konuşmayı kaydedip yazıya çevirir. Duyulan metni döndürür; hiçbir şey duyulmadıysa ""."""
        recorder = recorder or self.recorder
        with ui.listening() as status:
            def on_state(state):
                status.update(ui.Text(ui.LISTEN_STATES.get(state, state), style=ui.ACCENT))
            audio = recorder.record(on_state=on_state)
            if audio is None:
                return ""
            return self.transcriber.transcribe(audio)

    # ---- onaylayıcı (yürütücü riskli bir işlemde çağırır) ----
    def approve(self, tool_name, args, reason):
        was_thinking = ui.current_status is not None
        ui.stop_thinking()
        ui.show_approval(tool_name, args, reason)
        self.say(f"Onay gerekiyor. {spoken_preview(reason)}. Onaylıyor musun? Evet ya da hayır de.")
        try:
            answer = self.listen(self.approval_recorder)
        except VoiceError as e:
            ui.info(f"Cevap dinlenemedi: {e}", style="red")
            answer = ""
        approved = is_yes(answer)
        ui.approval_heard(answer, approved)
        self.say("Tamam, yapıyorum." if approved else "Tamam, iptal ettim.")
        if was_thinking:
            ui.start_thinking()
        return approved

    # ---- ana döngü ----
    def run(self, assistant):
        """Sesli konuşma döngüsü. 'çık' denince / q yazılınca / Ctrl+C ile döner."""
        self.assistant = assistant
        while True:
            try:
                typed = ui.wait_for_turn().strip()
            except (EOFError, KeyboardInterrupt):
                break
            if typed.lower() == "q":
                break
            if typed:                     # Enter yerine bir şey yazıldıysa onu komut say (ses yerine)
                text = typed
            else:
                try:
                    text = self.listen()
                except VoiceError as e:
                    ui.info(f"{e}", style="red")
                    continue
                except KeyboardInterrupt:
                    break
                if not text:
                    ui.info("Bir şey duyamadım. Tekrar Enter'a basıp konuşabilirsin.", style="yellow")
                    continue
                ui.heard(text)
            if is_exit(text):
                break

            start = time.perf_counter()
            ui.start_thinking()
            try:
                reply = assistant.handle(text)
            finally:
                ui.stop_thinking()
            ui.print_reply(reply, time.perf_counter() - start)
            self.say(reply.message)


def build_session(voice_config):
    """Kayıtçıyı, Whisper'ı ve sesi config'e göre hazırlar (Whisper yüklemesi birkaç saniye sürer)."""
    from assistant.voice.recorder import Recorder
    from assistant.voice.stt import Transcriber
    from assistant.voice.tts import make_speaker

    with ui.console.status(ui.Text("Ses modelleri yükleniyor...", style=ui.ACCENT), spinner="dots"):
        transcriber = Transcriber.from_config(voice_config)
        speaker = make_speaker(voice_config)
    recorder = Recorder.from_config(voice_config)
    approval_recorder = Recorder(voice_config.get("silence_sec", 0.8), max_sec=APPROVAL_LISTEN_SEC,
                                 no_speech_timeout_sec=APPROVAL_LISTEN_SEC)
    if transcriber.device != "cuda":
        ui.info(f"Not: Whisper ekran kartında açılamadı, işlemcide çalışıyor. "
                f"({getattr(transcriber, 'gpu_error', '')[:120]})", style="yellow")
    return VoiceSession(recorder, transcriber, speaker, approval_recorder)


TTS_ENGINES = ("piper", "windows")


def run_voice(assistant=None, tts_engine=None):
    """Sesli modu başlatır. tts_engine ("piper"/"windows") verilirse config'deki sesin yerine
    sadece bu oturum için o kullanılır.
    assistant verilirse (CLI'deki /ses) aynı asistan ve hafıza kullanılır; çıkınca yazılı moda dönülür.
    Verilmezse (tomalp --ses) her şey burada kurulur."""
    from assistant.core import Assistant
    from assistant.llm import OllamaClient, load_config

    config = load_config()
    standalone = assistant is None
    if standalone:
        ui.show_banner(config["llm"]["model"])
    try:
        voice_config = dict(config.get("voice", {}))
        if tts_engine:
            if tts_engine not in TTS_ENGINES:
                raise VoiceError(f"Bilinmeyen ses: {tts_engine!r} (seçenekler: {', '.join(TTS_ENGINES)})")
            voice_config["tts_engine"] = tts_engine
        session = build_session(voice_config)
    except VoiceError as e:
        ui.info(f"Sesli mod başlatılamadı: {e}", style="bold red")
        return

    if standalone:
        assistant = Assistant(OllamaClient(config["llm"]), session.approve)
        start = time.perf_counter()
        try:
            with ui.warming_up():
                assistant.warm_up()
        except LLMError as e:
            ui.warm_up_failed(e)
            return
        ui.ready(time.perf_counter() - start)
        old_approver = None
    else:
        old_approver, assistant.approver = assistant.approver, session.approve

    ui.voice_intro(session.transcriber.device, session.speaker.name)
    session.say("Sesli mod hazır.")
    try:
        session.run(assistant)
    finally:
        if old_approver is not None:
            assistant.approver = old_approver      # yazılı moda dönünce klavyeden onay
    if standalone:
        ui.goodbye()
    else:
        ui.info("Yazılı moda dönüldü.")
