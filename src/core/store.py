import json
import threading
from pathlib import Path

_lock = threading.Lock()


def ensure_parent(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)


def append_jsonl(path, obj):
    ensure_parent(path)
    if hasattr(obj, "model_dump_json"):
        line = obj.model_dump_json()
    else:
        line = json.dumps(obj, ensure_ascii=False)
    with _lock:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")


def load_done_inputs(path):
    p = Path(path)
    if not p.exists():
        return set()
    return {x.strip() for x in p.read_text(encoding="utf-8").splitlines() if x.strip()}


def append_done(path, input_id):
    ensure_parent(path)
    with _lock:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(str(input_id) + "\n")
