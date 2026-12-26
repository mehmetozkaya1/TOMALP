"""Ad eşleştirme yardımcıları: Türkçe harflerden ve büyük/küçük harften bağımsız karşılaştırma."""
import difflib
import re

_TR = str.maketrans({
    "ç": "c", "Ç": "c", "ğ": "g", "Ğ": "g", "ı": "i", "I": "i", "İ": "i",
    "ö": "o", "Ö": "o", "ş": "s", "Ş": "s", "ü": "u", "Ü": "u",
})


def normalize(text):
    """'Not Defteri' -> 'not defteri', 'Şarkı.MP3' -> 'sarki.mp3'. Fazla boşluk ve noktalama sadeleşir."""
    text = (text or "").translate(_TR).lower()
    text = text.replace("\u0307", "")                 # 'i̇' içindeki birleşik nokta
    text = re.sub(r"[_\-]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def match_score(query, name):
    """0..1 arası benzerlik. Tam eşleşme 1, başında geçme 0.95, sözcük olarak geçme 0.9,
    içinde geçme 0.8; yoksa harf benzerliği (yanlış duyulan / yazılan adlar için)."""
    q, n = normalize(query), normalize(name)
    if not q or not n:
        return 0.0
    if q == n:
        return 1.0
    if n.startswith(q):
        return 0.95
    if q in n.split() or all(word in n.split() for word in q.split()):
        return 0.9
    if q in n:
        return 0.8
    return difflib.SequenceMatcher(None, q, n).ratio() * 0.85
