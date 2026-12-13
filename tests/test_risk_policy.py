"""Kitob: bitta savdoga 1% (kamdan-kam 1.5%), maksimum 2%."""

import pytest

from utils.risk_policy import apply_risk_policy, risk_policy


def cfg(risk_perc=None, cap=None):
    out = {"trend": {}}
    if risk_perc is not None:
        out["trend"]["risk_perc"] = risk_perc
    if cap is not None:
        out["risk"] = {"max_risk_pct": cap}
    return out


class TestRiskPolicy:
    def test_one_percent_is_silent(self):
        assert risk_policy(cfg(1.0)) == (1.0, [])

    def test_between_one_and_two_gets_an_info_note(self):
        eff, notes = risk_policy(cfg(1.5))
        assert eff == 1.5 and len(notes) == 1 and "1%" in notes[0]

    def test_two_percent_is_the_book_maximum_and_noted(self):
        eff, notes = risk_policy(cfg(2.0))
        assert eff == 2.0 and notes and "1%" in notes[0]

    def test_above_two_percent_warns_but_is_not_changed_without_a_cap(self):
        eff, notes = risk_policy(cfg(3.0))
        assert eff == 3.0
        assert any("2%" in n and "maksimum" in n for n in notes)

    def test_explicit_cap_clamps(self):
        eff, notes = risk_policy(cfg(3.0, cap=2.0))
        assert eff == 2.0
        assert any("cheklandi" in n for n in notes)

    def test_cap_above_value_changes_nothing(self):
        assert risk_policy(cfg(1.0, cap=2.0))[0] == 1.0

    @pytest.mark.parametrize("bad", ["ko'p", None, -1, 0, float("nan")])
    def test_garbage_value_falls_back_to_default_two(self, bad):
        eff, _ = risk_policy({"trend": {"risk_perc": bad}})
        assert eff == 2.0

    def test_missing_sections_use_the_default(self):
        assert risk_policy({})[0] == 2.0

    @pytest.mark.parametrize("bad_cap", ["x", 0, -3, None])
    def test_garbage_cap_is_ignored(self, bad_cap):
        assert (
            risk_policy(
                {"trend": {"risk_perc": 3.0}, "risk": {"max_risk_pct": bad_cap}}
            )[0]
            == 3.0
        )


class TestApply:
    def test_apply_writes_the_clamped_value_into_the_config(self):
        c = cfg(3.0, cap=2.0)
        notes = apply_risk_policy(c)
        assert c["trend"]["risk_perc"] == 2.0 and notes

    def test_apply_leaves_unclamped_value_alone(self):
        c = cfg(1.5)
        apply_risk_policy(c)
        assert c["trend"]["risk_perc"] == 1.5

    def test_apply_does_not_invent_a_trend_section_value_when_missing(self):
        c = {}
        apply_risk_policy(c)
        assert c == {}
