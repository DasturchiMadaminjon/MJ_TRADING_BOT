"""core/genetic_optimizer.py natija nomlari va utils/optimizer_guard.py:
optimizator sozlamani jim o'zgartirmaydi."""

import pytest
import yaml

from core.genetic_optimizer import GeneticStrategyOptimizer
from utils import optimizer_guard as og


def fitness(history, min_q=70.0, tp=2.0):
    return GeneticStrategyOptimizer().fitness(
        {"min_quality": min_q, "tp_mult": tp}, history
    )


def test_result_labels_from_the_monitor_are_understood():
    history = [
        {"quality": 80, "result": "WIN (TP1)"},
        {"quality": 80, "result": "LOSS (SL)"},
    ]
    assert fitness(history) == pytest.approx(2.0 - 1.0)


@pytest.mark.parametrize("label", ["SKIP", "PENDING", "IGNORED (OLD)", "", None])
def test_unresolved_or_skipped_trades_are_not_counted_as_losses(label):
    assert fitness([{"quality": 90, "result": label}]) == 0.0


def test_missing_quality_is_ignored_instead_of_crashing():
    assert fitness([{"result": "WIN"}, {"quality": None, "result": "LOSS"}]) == 0.0


# ── optimizer_guard ───────────────────────────────────────────────────────────
def test_without_autoapply_it_only_suggests():
    d = og.decide_min_quality(75.0, 62.3, history_len=100, autoapply=False)
    assert d.value == 75.0 and d.applied is False and "62.3" in d.note


def test_autoapply_needs_enough_history():
    d = og.decide_min_quality(75.0, 70.0, history_len=10, autoapply=True)
    assert d.applied is False and d.value == 75.0


def test_autoapply_limits_the_step_and_keeps_a_floor():
    assert og.decide_min_quality(75.0, 50.0, 100, True).value == 72.0
    assert og.decide_min_quality(61.0, 40.0, 100, True).value == 60.0
    assert og.decide_min_quality(90.0, 99.0, 100, True).value == 93.0


def test_tiny_changes_are_ignored():
    d = og.decide_min_quality(75.0, 75.8, 100, True)
    assert d.applied is False and d.value == 75.0


def test_update_yaml_key_keeps_everything_else(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("smc:\n  min_quality: 75.0\n  swing_len: 5\ntimeframe: 1h\n")
    og.update_yaml_key(str(path), ("smc", "min_quality"), 72.0)
    data = yaml.safe_load(path.read_text())
    assert data == {"smc": {"min_quality": 72.0, "swing_len": 5}, "timeframe": "1h"}
    assert [p.name for p in tmp_path.iterdir()] == ["settings.yaml"]
