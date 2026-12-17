"""Webhook navbati (data/webhook_queue.json).

Dashboard (yozuvchi, Flask oqimi) va bot (o'quvchi, asyncio) bir jarayonda ishlaydi,
shuning uchun bitta qulf yetarli. Fayl har doim atomik (tmp + os.replace) yoziladi.
"""

import json
import logging
import os
import threading
import time
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

QUEUE_FILE = "data/webhook_queue.json"
_LOCK = threading.Lock()


def _read() -> List[Dict[str, Any]]:
    try:
        with open(QUEUE_FILE, "r", encoding="utf-8") as f:
            items = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        logger.warning("Webhook navbati o'qilmadi (bo'shatiladi): %s", exc)
        return []
    return [x for x in items if isinstance(x, dict)] if isinstance(items, list) else []


def _write(items: List[Dict[str, Any]]) -> None:
    folder = os.path.dirname(QUEUE_FILE)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = QUEUE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f)
    os.replace(tmp, QUEUE_FILE)


def push(item: Dict[str, Any], max_len: int = 100, now: Optional[float] = None) -> None:
    """Signalni navbat oxiriga qo'shadi (qabul qilingan vaqti bilan)."""
    entry = dict(item)
    entry["received_at"] = time.time() if now is None else now
    with _LOCK:
        items = _read()
        items.append(entry)
        _write(items[-max_len:])


def drain() -> List[Dict[str, Any]]:
    """Navbatni o'qiydi va bo'shatadi (bitta qulf ostida: yozuv yo'qolmaydi)."""
    with _LOCK:
        items = _read()
        if items:
            _write([])
        return items
