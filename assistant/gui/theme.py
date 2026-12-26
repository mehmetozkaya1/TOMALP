"""Arayüzün renkleri, yazı tipleri ve stil sayfası. Bütün renkler buradan gelir.

Tasarım fikri: gece mavisi, sakin bir zemin; tek gösterişli parça canlı "çekirdek" (orb.py).
Kimlik renkleri (camgöbeği → mavi → mor) yoğun olarak yalnızca çekirdekte kullanılır.
"""

# ---- zemin ve yüzeyler (gece mavisi; saf siyah değil) ----
BG = "#0d1226"          # pencere zemini
PANEL = "#10162e"       # sol çekirdek paneli
SURFACE = "#161d3a"     # giriş kutusu
SURFACE_2 = "#1d2649"   # üzerine gelince / ikincil yüzey
BORDER = "#283259"
TEXT = "#e8ecff"
DIM = "#8f98c4"
FAINT = "#5a6391"

# ---- kimlik ----
ACCENT = "#00d7ff"
GRADIENT = ("#00d7ff", "#5f87ff", "#af5fff")      # camgöbeği → mavi → mor
USER_BUBBLE = "#26306a"

# ---- durum renkleri ----
MINT = "#4be3a6"
AMBER = "#f2b84b"
CORAL = "#ff6b6b"
VIOLET = "#af5fff"
WARN = AMBER

KIND_COLORS = {"done": MINT, "clarify": AMBER, "refuse": VIOLET, "error": CORAL}
KIND_MARKS = {"done": "✓", "clarify": "?", "refuse": "✗", "error": "!"}

# Çekirdeğin durumlara göre renkleri (3 renk: konik geçiş)
ORB_PALETTES = {
    "loading": ("#33406e", "#4a5a96", "#2b3563"),
    "idle": GRADIENT,
    "listening": ("#00d7ff", "#3fe0d0", "#5f87ff"),
    "hearing": ("#00e5ff", "#4be3a6", "#00d7ff"),
    "thinking": ("#7b61ff", "#af5fff", "#5f87ff"),
    "speaking": ("#5f87ff", "#00d7ff", "#af5fff"),
    "approval": ("#f2b84b", "#ff9f43", "#ffd580"),
    "error": ("#ff6b6b", "#ff8f70", "#c94b7a"),
}

# ---- yazı tipleri ----
# Windows 11'in kendi değişken yazı tipi; yoksa Segoe UI.
FONT_FAMILY = "Segoe UI Variable Text"
DISPLAY_FAMILY = "Segoe UI Variable Display"
FALLBACK_FAMILY = "Segoe UI"
CODE_FAMILY = "Cascadia Mono"
ICON_FAMILY = "Segoe Fluent Icons"

# Segoe Fluent Icons karakterleri
ICON_MIC = "\uE720"
ICON_SEND = "\uE724"
ICON_ADD = "\uE710"
ICON_STOP = "\uE71A"
ICON_COMPACT = "\uE8A7"

STYLESHEET = f"""
QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: "{FONT_FAMILY}", "{FALLBACK_FAMILY}";
    font-size: 14px;
}}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px 8px; }}
QScrollArea, #chatArea {{ border: none; background: {BG}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {FAINT}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}

/* ---------- üst çubuk ---------- */
#header {{ background: {BG}; border-bottom: 1px solid {BORDER}; }}
#status {{ color: {DIM}; font-size: 12px; background: transparent; }}
#ghostButton {{
    background: transparent; color: {DIM}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 6px 12px; font-size: 12px;
}}
#ghostButton:hover {{ color: {TEXT}; border-color: {FAINT}; background: {SURFACE}; }}
#ghostButton:disabled {{ color: {FAINT}; border-color: {SURFACE_2}; }}
#ghostButton:focus {{ border-color: {ACCENT}; }}

/* ---------- sol panel: çekirdek ---------- */
#corePanel {{ background: {PANEL}; border-right: 1px solid {BORDER}; }}
#corePanel QLabel {{ background: transparent; }}
#corePanel QWidget {{ background: transparent; }}
#coreState {{ font-family: "{DISPLAY_FAMILY}", "{FALLBACK_FAMILY}"; font-size: 22px; font-weight: 600; color: {TEXT}; }}
#coreDetail {{ color: {DIM}; font-size: 12px; }}
#hotkeyHint {{ color: {FAINT}; font-size: 11px; }}
#bigMic {{
    background: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 30px;
    font-family: "{ICON_FAMILY}"; font-size: 20px; min-width: 60px; min-height: 60px; max-width: 60px; max-height: 60px;
}}
#bigMic:hover {{ border-color: {ACCENT}; background: {SURFACE_2}; }}
#bigMic:focus {{ border-color: {ACCENT}; }}
#bigMic:disabled {{ color: {FAINT}; border-color: {SURFACE_2}; background: transparent; }}
#bigMic[recording="true"] {{ background: {ACCENT}; color: {BG}; border-color: {ACCENT}; }}
#vitalName {{ color: {DIM}; font-size: 12px; }}
#vitalValue {{ font-family: "{DISPLAY_FAMILY}", "{FALLBACK_FAMILY}"; font-size: 13px; font-weight: 600; color: {TEXT}; }}

/* ---------- giriş ---------- */
#composer {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px; }}
#composer[focused="true"] {{ border-color: {ACCENT}; }}
#input {{ background: transparent; border: none; padding: 10px 6px; font-size: 15px; selection-background-color: {USER_BUBBLE}; }}
#sendButton {{
    background: {ACCENT}; color: {BG}; border: none; border-radius: 10px;
    font-family: "{ICON_FAMILY}"; font-size: 15px; min-width: 38px; min-height: 38px;
}}
#sendButton:hover {{ background: #5fe4ff; }}
#sendButton:disabled {{ background: {SURFACE_2}; color: {FAINT}; }}
#micButton {{
    background: transparent; color: {DIM}; border: 1px solid {BORDER}; border-radius: 10px;
    font-family: "{ICON_FAMILY}"; font-size: 15px; min-width: 38px; min-height: 38px;
}}
#micButton:hover {{ color: {TEXT}; border-color: {ACCENT}; }}
#micButton:disabled {{ color: {FAINT}; border-color: {SURFACE_2}; }}
#micButton[recording="true"] {{ background: {ACCENT}; color: {BG}; border-color: {ACCENT}; }}
#hint {{ color: {FAINT}; font-size: 11px; background: transparent; }}

/* ---------- sohbet ---------- */
#userBubble {{ background: {USER_BUBBLE}; border-radius: 16px; border-bottom-right-radius: 4px; }}
#assistantBubble {{ background: transparent; border: none; }}
#bubbleText {{ background: transparent; font-size: 14px; }}
#steps {{ background: transparent; color: {FAINT}; font-family: "{CODE_FAMILY}", "Consolas"; font-size: 11px; }}
#meta {{ background: transparent; color: {FAINT}; font-size: 11px; }}
#typing {{ color: {DIM}; background: transparent; font-size: 13px; }}
#info {{ color: {DIM}; font-size: 12px; background: transparent; }}

#approvalCard {{ background: #241d10; border: 1px solid {AMBER}; border-radius: 14px; }}
#approvalTitle {{ color: {AMBER}; font-weight: 700; background: transparent; }}
#approvalBody {{ background: transparent; }}
#approvalPreview {{ background: transparent; color: #f7d999; font-weight: 600; }}
#approveButton {{ background: {AMBER}; color: #1a1406; border: none; border-radius: 8px; padding: 7px 16px; font-weight: 700; min-height: 20px; min-width: 70px; }}
#approveButton:hover {{ background: #f7c96a; }}
#rejectButton {{ background: transparent; color: {TEXT}; border: 1px solid {FAINT}; border-radius: 8px; padding: 7px 16px; min-height: 20px; min-width: 70px; }}
#rejectButton:hover {{ background: {SURFACE_2}; }}
#approveButton:disabled, #rejectButton:disabled {{ background: transparent; color: {FAINT}; border: 1px solid {SURFACE_2}; }}

/* ---------- boş sohbet ---------- */
#welcome {{ font-family: "{DISPLAY_FAMILY}", "{FALLBACK_FAMILY}"; font-size: 28px; font-weight: 600; background: transparent; }}
#subtitle {{ color: {DIM}; font-size: 14px; background: transparent; }}
#suggestion {{
    background: transparent; color: {TEXT}; border: none; border-left: 2px solid {BORDER};
    padding: 8px 14px; text-align: left; font-size: 14px;
}}
#suggestion:hover {{ border-left-color: {ACCENT}; background: {SURFACE}; }}
#suggestion:focus {{ border-left-color: {ACCENT}; }}

/* ---------- hızlı pencere ---------- */
#overlayText {{ background: transparent; color: {TEXT}; font-size: 15px; }}
#overlayDetail {{ background: transparent; color: {DIM}; font-size: 13px; }}
#overlayInput {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 10px; padding: 8px 10px; font-size: 14px; }}
#overlayInput:focus {{ border-color: {ACCENT}; }}
"""
