class SecurityError(Exception):
    pass


class LLMError(Exception):
    """Modelle konuşurken çıkan hatalar: Ollama kapalı, zaman aşımı, model yok, bozuk cevap."""
    pass


class VoiceError(Exception):
    """Ses tarafındaki hatalar: mikrofon açılamadı, Whisper yüklenemedi."""
    pass
