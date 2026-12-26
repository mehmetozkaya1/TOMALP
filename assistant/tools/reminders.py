"""Hatırlatma ve zamanlayıcı: "10 dakika sonra hatırlat", "yarın 9'da alarm kur".

Her hatırlatma Windows Görev Zamanlayıcı'ya tek seferlik bir görev olarak eklenir (TOMALP klasörü altında).
Zamanı gelince Windows `python -m assistant.notify <id>` çalıştırır: ekranda bildirim çıkar ve istenirse
sesli okunur. Böylece TOMALP kapalıyken de hatırlatma gelir. Hatırlatma metinleri data/reminders.json'da durur.
"""
import json
import sys
import tempfile
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal
from xml.sax.saxutils import escape

import subprocess
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from assistant.tools.registry import register_tool, RiskLevel
from assistant.tools.textmatch import normalize

PROJECT_ROOT = Path(__file__).resolve().parents[2]
STORE_PATH = PROJECT_ROOT / "data" / "reminders.json"
TASK_FOLDER = "TOMALP"
MAX_MINUTES = 7 * 24 * 60
WEEKDAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


# ---------- kayıt dosyası ----------

def load_store():
    if not STORE_PATH.exists():
        return {}
    try:
        return json.loads(STORE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_store(store):
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STORE_PATH.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------- Görev Zamanlayıcı ----------

def task_name(reminder_id):
    return f"\\{TASK_FOLDER}\\Hatirlatma_{reminder_id}"


def python_for_tasks():
    """Konsol penceresi açmayan pythonw; yoksa normal python."""
    exe = Path(sys.executable)
    windowed = exe.with_name("pythonw.exe")
    return str(windowed if windowed.exists() else exe)


def task_xml(reminder_id, due):
    start = due.strftime("%Y-%m-%dT%H:%M:%S")
    end = (due + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S")
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>TOMALP hatırlatması</Description></RegistrationInfo>
  <Triggers>
    <TimeTrigger><StartBoundary>{start}</StartBoundary><EndBoundary>{end}</EndBoundary><Enabled>true</Enabled></TimeTrigger>
  </Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <StartWhenAvailable>true</StartWhenAvailable>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <DeleteExpiredTaskAfter>PT0S</DeleteExpiredTaskAfter>
    <ExecutionTimeLimit>PT10M</ExecutionTimeLimit>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(python_for_tasks())}</Command>
      <Arguments>-m assistant.notify {reminder_id}</Arguments>
      <WorkingDirectory>{escape(str(PROJECT_ROOT))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>"""


def _schtasks(args):
    response = subprocess.run(
        ["schtasks", *args], capture_output=True, text=True, encoding="oem", errors="replace", timeout=20,
    )
    return response.returncode, (response.stdout + response.stderr).strip()


def schedule_task(reminder_id, due):
    # Görev Zamanlayıcı XML'i UTF-16 bekler; tarih biçimi bölge ayarından bağımsızdır (schtasks /sd'nin aksine).
    with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-16") as f:
        f.write(task_xml(reminder_id, due))
        xml_path = f.name
    try:
        code, output = _schtasks(["/create", "/tn", task_name(reminder_id), "/xml", xml_path, "/f"])
    finally:
        Path(xml_path).unlink(missing_ok=True)
    if code != 0:
        raise OSError(f"Hatırlatma zamanlanamadı: {output}")


def delete_task(reminder_id):
    _schtasks(["/delete", "/tn", task_name(reminder_id), "/f"])   # görev yoksa da sorun değil


# ---------- zaman hesabı ----------

def describe_time(due, now=None):
    now = now or datetime.now()
    if due.date() == now.date():
        day = "bugün"
    elif due.date() == (now + timedelta(days=1)).date():
        day = "yarın"
    else:
        day = f"{due.day:02d}.{due.month:02d} {WEEKDAYS[due.weekday()]}"
    return f"{day} {due:%H:%M}"


def compute_due(in_minutes=None, at_time=None, day="today", now=None):
    """(zaman, not) döndürür. Bugün için verilen saat geçtiyse yarına kaydırır ve bunu notta söyler."""
    now = now or datetime.now()
    if in_minutes is not None:
        return (now + timedelta(minutes=in_minutes)).replace(microsecond=0), ""
    hour, minute = (int(x) for x in at_time.split(":"))
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if day == "tomorrow":
        return due + timedelta(days=1), ""
    if due <= now:
        return due + timedelta(days=1), "Bugün bu saat geçtiği için yarına kuruldu."
    return due, ""


# ---------- araç parametreleri ----------

class SetReminderParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=200, description=(
        "Hatırlatılacak şey, kısa ve kullanıcının söylediği gibi: 'toplantı', 'ilacını iç', 'fırını kapat'. "
        "Sadece zamanlayıcı istendiyse ('10 dakika sonra haber ver') 'Süre doldu' yaz."
    ))
    in_minutes: int | None = Field(default=None, ge=1, le=MAX_MINUTES, description=(
        "Kaç dakika sonra hatırlatılacak ('10 dakika sonra' = 10, 'yarım saat sonra' = 30, '2 saat sonra' = 120). "
        "Belirli bir saat söylendiyse bunu yazma, at_time kullan."
    ))
    at_time: str | None = Field(default=None, description=(
        "Belirli bir saat, 24 saat biçiminde 'SS:DD': 'saat 9'da' = '09:00', 'akşam 7'de' = '19:00', "
        "'öğlen' = '12:00'. Süre söylendiyse yazma."
    ))
    day: Literal["today", "tomorrow"] = Field(default="today", description=(
        "Yalnızca at_time ile: 'today' bugün, 'tomorrow' yarın. Bugün için saat geçmişse otomatik yarına kurulur."
    ))

    @field_validator("at_time")
    @classmethod
    def _check_time(cls, value):
        if value is None:
            return value
        try:
            parsed = datetime.strptime(value.strip(), "%H:%M")
        except ValueError:
            raise ValueError("at_time 'SS:DD' biçiminde olmalı, örneğin '09:00' veya '19:30'.")
        return parsed.strftime("%H:%M")

    @model_validator(mode="after")
    def _one_time(self):
        if (self.in_minutes is None) == (self.at_time is None):
            raise ValueError("in_minutes ya da at_time alanlarından tam olarak biri yazılmalı.")
        return self


class ListRemindersParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CancelReminderParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    which: str = Field(min_length=1, max_length=100, description=(
        "İptal edilecek hatırlatma: hatırlatmanın kimliği (id), metninden bir sözcük ('toplantı') ya da "
        "hepsi için 'all'."
    ))


# ---------- araç fonksiyonları ----------

def set_reminder(message, in_minutes=None, at_time=None, day="today"):
    due, note = compute_due(in_minutes, at_time, day)
    reminder_id = uuid.uuid4().hex[:6]
    schedule_task(reminder_id, due)
    store = load_store()
    store[reminder_id] = {"message": message.strip(), "due": due.isoformat(), "created": datetime.now().isoformat(timespec="seconds")}
    save_store(store)
    result = {"id": reminder_id, "message": message.strip(), "when": describe_time(due), "scheduled": True}
    if note:
        result["note"] = note
    return result


def _upcoming(store, now=None):
    now = now or datetime.now()
    items = []
    for reminder_id, item in store.items():
        due = datetime.fromisoformat(item["due"])
        if due >= now - timedelta(minutes=1):
            items.append((due, reminder_id, item))
    items.sort()
    return items


def list_reminders():
    store = load_store()
    upcoming = _upcoming(store)
    # Zamanı geçmiş (bilgisayar kapalıyken kaçmış) kayıtları temizle
    if len(upcoming) != len(store):
        save_store({rid: item for _, rid, item in upcoming})
    return {
        "count": len(upcoming),
        "reminders": [{"id": rid, "message": item["message"], "when": describe_time(due)} for due, rid, item in upcoming],
    }


def cancel_reminder(which):
    store = load_store()
    key = which.strip()
    if normalize(key) in ("all", "hepsi", "tumu"):
        targets = list(store)
    elif key in store:
        targets = [key]
    else:
        targets = [rid for rid, item in store.items() if normalize(key) in normalize(item["message"])]
    if not targets:
        names = ", ".join(f"{item['message']} ({rid})" for rid, item in store.items()) or "hiç hatırlatma yok"
        raise ValueError(f"'{which}' ile eşleşen bir hatırlatma bulunamadı. Kayıtlı olanlar: {names}")
    cancelled = []
    for rid in targets:
        delete_task(rid)
        cancelled.append(store.pop(rid)["message"])
    save_store(store)
    return {"cancelled": cancelled, "count": len(cancelled)}


register_tool(
    name="set_reminder",
    description=(
        "Hatırlatma, zamanlayıcı veya alarm kurar. Ya dakika cinsinden süre (in_minutes: '10 dakika sonra') ya da "
        "belirli bir saat (at_time: 'saat 9'da', day ile bugün/yarın) verilir; ikisi birden verilmez. Zamanı gelince "
        "ekranda bildirim çıkar ve sesli okunur; TOMALP kapalı olsa da çalışır. 'when' kurulan zamanı, 'note' varsa "
        "ek bilgiyi gösterir (örneğin saat geçtiği için yarına kurulduysa); kullanıcıya bunu söyle. En fazla 7 gün sonrası."
    ),
    func=set_reminder,
    risk_level=RiskLevel.SAFE,
    params=SetReminderParams,
    summary="Hatırlatma, zamanlayıcı veya alarm kurar ('10 dakika sonra hatırlat', 'yarın 9'da alarm kur').",
)

register_tool(
    name="list_reminders",
    description=(
        "Kurulu ve henüz zamanı gelmemiş hatırlatmaları listeler: kimliği (id), metni ve zamanı. "
        "Liste boşsa kurulu hatırlatma yoktur."
    ),
    func=list_reminders,
    risk_level=RiskLevel.SAFE,
    params=ListRemindersParams,
    summary="Kurulu hatırlatmaları ve alarmları listeler.",
)

register_tool(
    name="cancel_reminder",
    description=(
        "Kurulu bir hatırlatmayı iptal eder. which: hatırlatmanın kimliği, metninden bir sözcük ya da hepsi için "
        "'all'. Eşleşen yoksa hata verir ve kayıtlı hatırlatmaları söyler. Zamanlanmış bilgisayar kapatmasını "
        "iptal etmek için değil (onun için cancel_shutdown)."
    ),
    func=cancel_reminder,
    risk_level=RiskLevel.SAFE,
    params=CancelReminderParams,
    summary="Kurulu bir hatırlatmayı ya da alarmı iptal eder (bilgisayar kapatma iptali için değil).",
)
