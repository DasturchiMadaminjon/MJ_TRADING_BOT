"""utils/webhook_queue.py: dashboard (yozuvchi oqim) va bot (o'quvchi) bitta qulf
ostida ishlaydi: yozuv yo'qolmaydi, fayl hech qachon yarim yozilgan bo'lmaydi."""

import json
import threading

import pytest

from utils import webhook_queue as wq


@pytest.fixture
def queue_file(tmp_path, monkeypatch):
    path = tmp_path / "data" / "webhook_queue.json"
    monkeypatch.setattr(wq, "QUEUE_FILE", str(path))
    return path


def test_push_then_drain_returns_items_in_order_and_clears(queue_file):
    wq.push({"n": 1})
    wq.push({"n": 2})
    assert [x["n"] for x in wq.drain()] == [1, 2]
    assert wq.drain() == []
    assert json.loads(queue_file.read_text()) == []


def test_push_adds_received_at_timestamp(queue_file):
    wq.push({"n": 1}, now=1234.5)
    assert wq.drain()[0]["received_at"] == 1234.5


def test_drain_when_file_missing_is_empty(queue_file):
    assert wq.drain() == []


def test_corrupt_queue_file_does_not_break_push_or_drain(queue_file):
    queue_file.parent.mkdir(parents=True)
    queue_file.write_text("{{{ not json")
    wq.push({"n": 1})
    assert [x["n"] for x in wq.drain()] == [1]


def test_queue_is_capped_and_drops_oldest(queue_file):
    for i in range(7):
        wq.push({"n": i}, max_len=5)
    assert [x["n"] for x in wq.drain()] == [2, 3, 4, 5, 6]


def test_concurrent_pushes_are_not_lost(queue_file):
    threads = [
        threading.Thread(target=wq.push, args=({"n": i},), kwargs={"max_len": 500})
        for i in range(60)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(x["n"] for x in wq.drain()) == list(range(60))


def test_no_temp_file_is_left_behind(queue_file):
    wq.push({"n": 1})
    wq.drain()
    leftovers = [p.name for p in queue_file.parent.iterdir()]
    assert leftovers == ["webhook_queue.json"]
