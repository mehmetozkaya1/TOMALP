"""Arayüzün renkleri ve stil sayfası (koyu tema). Bütün renkler buradan gelir."""

BG = "#0d0f14"          # pencere arka planı
SURFACE = "#161922"     # asistan baloncuğu, giriş kutusu
SURFACE_2 = "#1d2130"   # üzerine gelince / ikincil yüzey
BORDER = "#272c3b"
TEXT = "#e7e9f0"
DIM = "#8a90a3"
FAINT = "#5b6175"

ACCENT = "#00d7ff"              # CLI'deki camgöbeği
GRADIENT = ("#00d7ff", "#5f87ff", "#af5fff")   # TOMALP yazısı: camgöbeği → mavi → mor
USER_BUBBLE = "#2a3a6b"

KIND_COLORS = {
    "done": "#3fb950",
    "clarify": "#e3b341",
    "refuse": "#bc8cff",
    "error": "#f85149",
}
KIND_MARKS = {"done": "✓", "clarify": "?", "refuse": "✗", "error": "!"}

WARN = "#e3b341"

FONT_FAMILY = "Segoe UI"

STYLESHEET = f"""
QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: "{FONT_FAMILY}";
    font-size: 14px;
}}
QScrollArea, #chatArea {{ border: none; background: {BG}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {FAINT}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}

#header {{ background: {BG}; border-bottom: 1px solid {BORDER}; }}
#status {{ color: {DIM}; font-size: 12px; }}

#ghostButton {{
    background: transparent; color: {DIM}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 6px 12px; font-size: 12px;
}}
#ghostButton:hover {{ color: {TEXT}; border-color: {FAINT}; background: {SURFACE}; }}
#ghostButton:disabled {{ color: {FAINT}; border-color: {SURFACE_2}; }}

#composer {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px; }}
#composer[focused="true"] {{ border-color: {ACCENT}; }}
#input {{ background: transparent; border: none; padding: 10px 6px; font-size: 15px; selection-background-color: {USER_BUBBLE}; }}
#sendButton {{
    background: {ACCENT}; color: {BG}; border: none; border-radius: 10px;
    font-size: 17px; font-weight: 700; min-width: 38px; min-height: 38px;
}}
#sendButton:hover {{ background: #5fe4ff; }}
#sendButton:disabled {{ background: {SURFACE_2}; color: {FAINT}; }}
#micButton {{
    background: transparent; color: {DIM}; border: 1px solid {BORDER}; border-radius: 10px;
    font-size: 16px; min-width: 38px; min-height: 38px;
}}
#micButton:hover {{ color: {TEXT}; border-color: {ACCENT}; }}
#micButton:disabled {{ color: {FAINT}; border-color: {SURFACE_2}; }}
#micButton[recording="true"] {{ background: #f85149; color: white; border-color: #f85149; }}
#hint {{ color: {FAINT}; font-size: 11px; }}

#userBubble {{ background: {USER_BUBBLE}; border-radius: 14px; }}
#assistantBubble {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px; }}
#bubbleText {{ background: transparent; font-size: 14px; }}
#steps {{ background: transparent; color: {FAINT}; font-family: "Consolas"; font-size: 11px; }}
#meta {{ background: transparent; color: {FAINT}; font-size: 11px; }}
#typing {{ color: {DIM}; font-style: italic; background: transparent; }}
#info {{ color: {DIM}; font-size: 12px; background: transparent; }}

#approvalCard {{ background: #1f1a0e; border: 1px solid {WARN}; border-radius: 14px; }}
#approvalTitle {{ color: {WARN}; font-weight: 700; background: transparent; }}
#approvalBody {{ background: transparent; }}
#approvalPreview {{ background: transparent; color: #f2d58a; font-weight: 600; }}
#approveButton {{ background: {WARN}; color: #1a1406; border: none; border-radius: 8px; padding: 7px 16px; font-weight: 700; min-height: 20px; min-width: 70px; }}
#approveButton:hover {{ background: #f0c75e; }}
#rejectButton {{ background: transparent; color: {TEXT}; border: 1px solid {FAINT}; border-radius: 8px; padding: 7px 16px; min-height: 20px; min-width: 70px; }}
#rejectButton:hover {{ background: {SURFACE_2}; }}
#approveButton:disabled, #rejectButton:disabled {{ background: transparent; color: {FAINT}; border: 1px solid {SURFACE_2}; }}

#subtitle {{ color: {DIM}; font-size: 14px; background: transparent; }}
#suggestion {{
    background: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER};
    border-radius: 12px; padding: 10px 14px; text-align: left; font-size: 13px;
}}
#suggestion:hover {{ border-color: {ACCENT}; background: {SURFACE_2}; }}
"""
