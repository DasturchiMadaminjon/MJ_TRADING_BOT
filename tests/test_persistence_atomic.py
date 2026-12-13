"""utils/persistence.py: yozish buzilsa eski holat saqlanib qoladi (atomik yozuv)."""

import json
from unittest.mock import patch

from utils import persistence


def leftovers(folder):
    return [p.name for p in folder.iterdir() if p.name.endswith(".tmp")]


def test_failed_state_write_keeps_the_previous_state(tmp_path):
    state_file = str(tmp_path / "bot_state.json")
    with patch("utils.persistence.STATE_FILE", state_file):
        persistence.save_state({"balance": 1})
        with patch(
            "utils.persistence.json.dump", side_effect=RuntimeError("disk to'la")
        ):
            persistence.save_state({"balance": 2})
        assert persistence.load_state()["balance"] == 1
    assert leftovers(tmp_path) == []


def test_failed_extras_write_keeps_the_previous_extras(tmp_path):
    extras_file = str(tmp_path / "extras_state.json")
    with patch("utils.persistence.EXTRAS_FILE", extras_file), patch(
        "utils.persistence.os.makedirs"
    ):
        persistence.save_extras({"1": [("EUR/USD", 1.1, "up")]}, {"h": "t"}, {"7"})
        with patch(
            "utils.persistence.json.dump", side_effect=RuntimeError("disk to'la")
        ):
            persistence.save_extras({}, {}, set())
        data = json.loads(open(extras_file, encoding="utf-8").read())
    assert data["dedup_cache"] == {"h": "t"}
    assert leftovers(tmp_path) == []


def test_normal_write_still_round_trips(tmp_path):
    state_file = str(tmp_path / "sub" / "bot_state.json")
    with patch("utils.persistence.STATE_FILE", state_file):
        persistence.save_state(
            {"a": {"b": 1}, "when": __import__("datetime").datetime(2026, 1, 1)}
        )
        loaded = persistence.load_state()
    assert loaded["a"]["b"] == 1 and "2026" in loaded["when"]
