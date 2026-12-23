import json

from datetime import datetime
from pathlib import Path

BASE_PATH = Path(__file__).resolve().parent.parent
LOGS_PATH = BASE_PATH / "logs"

def log_event(event_type, **data):
    LOGS_PATH.mkdir(exist_ok=True)
    log_dict = {
        "timestamp": datetime.now().isoformat(),
        "event": event_type,
        "data": data
    }

    json_text = json.dumps(log_dict, ensure_ascii=False, default=str)
    filename = datetime.now().strftime("%Y-%m-%d") + ".jsonl"
    full_log_name = LOGS_PATH / filename
    with open(full_log_name, "a", encoding="utf-8") as f:
        f.write(json_text + "\n")