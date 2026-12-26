"""Hatırlatma zamanı gelince Windows Görev Zamanlayıcı tarafından çalıştırılır:

    pythonw -m assistant.notify <id>

Ekranda bildirim gösterir (kullanıcı kapatana kadar durur), ayarlarda açıksa sesli okur ve kaydı siler.
Elle denemek için:  python -m assistant.notify --test "Deneme hatırlatması"
"""
import sys
from xml.sax.saxutils import escape

from assistant.tools import reminders

# Kayıtlı bir uygulama kimliği olmadan Windows bildirim göstermez; PowerShell'in herkeste olan kimliği kullanılır.
# (Sistem tepsisi sürümünde TOMALP'ın kendi kimliği kaydedilecek.)
APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"


def toast_xml(message):
    return f"""<toast scenario="reminder">
  <visual><binding template="ToastGeneric">
    <text>TOMALP hatırlatması</text>
    <text>{escape(message)}</text>
  </binding></visual>
  <actions><action content="Tamam" arguments="dismiss" activationType="system"/></actions>
  <audio src="ms-winsoundevent:Notification.Reminder"/>
</toast>"""


def show_toast(message):
    from winrt.windows.data.xml.dom import XmlDocument
    from winrt.windows.ui.notifications import ToastNotification, ToastNotificationManager
    document = XmlDocument()
    document.load_xml(toast_xml(message))
    ToastNotificationManager.create_toast_notifier_with_id(APP_ID).show(ToastNotification(document))


def show_message_box(message):
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, message, "TOMALP hatırlatması", 0x40 | 0x40000)  # bilgi + en üstte


def speak(message):
    from assistant.llm import load_config
    from assistant.voice.tts import make_speaker
    config = load_config()
    if not config.get("reminders", {}).get("speak", True):
        return
    make_speaker(config.get("voice", {})).speak(f"Hatırlatma: {message}")


def notify(message):
    try:
        show_toast(message)
    except Exception:
        show_message_box(message)          # bildirim gösterilemezse en azından ileti kutusu
        return
    try:
        speak(message)
    except Exception:
        pass                               # ses yoksa bildirim yine de gösterildi


def main(argv):
    if len(argv) >= 2 and argv[0] == "--test":
        notify(" ".join(argv[1:]))
        return 0
    if not argv:
        print(__doc__)
        return 1
    store = reminders.load_store()
    item = store.pop(argv[0], None)
    if item is None:
        return 0                           # iptal edilmiş; sessizce çık
    reminders.save_store(store)
    notify(item["message"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
