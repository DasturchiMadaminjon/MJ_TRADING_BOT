"""Genetik optimizator taklifini xavfsiz qo'llash.

Optimizator sozlamani jim o'zgartirmaydi: sukut bo'yicha faqat taklif beradi.
Avto-qo'llash yoqilsa ham: yetarli tarix, kichik qadam va pastki chegara talab qilinadi.
"""

import os
from dataclasses import dataclass
from typing import Sequence

import yaml


@dataclass
class Decision:
    value: float
    applied: bool
    note: str


def decide_min_quality(
    current: float,
    suggested: float,
    history_len: int,
    autoapply: bool,
    min_history: int = 30,
    max_step: float = 3.0,
    floor: float = 60.0,
    ceiling: float = 95.0,
    min_change: float = 1.0,
) -> Decision:
    current, suggested = float(current), float(suggested)
    if not autoapply:
        return Decision(
            current,
            False,
            f"[GENETIC] Taklif: min_quality {suggested:.1f}% (hozir {current:.1f}%). "
            "Avto-qo'llash o'chiq (smc.genetic_autoapply).",
        )
    if history_len < min_history:
        return Decision(
            current,
            False,
            f"[GENETIC] Tarix kam ({history_len} < {min_history}): o'zgartirilmadi.",
        )
    if abs(suggested - current) <= min_change:
        return Decision(current, False, "[GENETIC] Farq kichik: o'zgartirilmadi.")
    step = max(-max_step, min(max_step, suggested - current))
    value = round(max(floor, min(ceiling, current + step)), 1)
    if value == current:
        return Decision(
            current, False, "[GENETIC] Chegaraga tiralgan: o'zgartirilmadi."
        )
    return Decision(
        value, True, f"[GENETIC] min_quality {current:.1f}% -> {value:.1f}%"
    )


def update_yaml_key(path: str, keys: Sequence[str], value) -> None:
    """YAML faylda faqat bitta kalitni yangilaydi (qolganlari saqlanadi), atomik."""
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    node = data
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    node[keys[-1]] = value
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            yaml.safe_dump(data, f, allow_unicode=True, default_flow_style=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
