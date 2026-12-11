"""Keibabook materials for the odds-free lanes (2026-12-11).

Owner order 2026-12-11: the forecast base is the netkeiba
materials PLUS the keibabook materials, with the market blended
in. The keibabook collection lane (scripts/
keibabook_training_collect.py) saves, per date, to the private
repo only:

  rewrite/data/kb_forward/<YYYY-MM-DD>/training.json
  {"date", "races": {rid: {"kbId",
                            "horses": {num: {summary, arrow,
                                              semeKaisetsu, rows}},
                            "card": {num: {marks, tanpyo,
                                           danwaMark, danwa,
                                           cpuPage}}}}}

rid follows the app's own race ids, so the builders join on the
race id directly — no id translation. This module turns one
race's entry into the numeric candidate signals the lane
records carry:

  kb_train_mark  best training-table mark over the horse's
                 timed rows (◎5 ○4 ▲3 △2 ☆1 注1 ×0; the same
                 point map the collector uses for card marks)
  kb_arrow       the training table's condition arrow
                 (up 1 / flat 0 / down -1)
  kb_danwa       the 厩舎の話 mark, same point map (card)
  kb_press       summed reporter marks on the card
  kb_cpu_rating  the CPU page's numeric rating (中央 only)

A date or race the collection did not cover yields all-None —
never an estimate, exactly like every other uncollected
material. The signals are CANDIDATES: the lane modules list
them in their drop sets, so they are recorded and accumulated
with outcomes but never enter the fitted model until a
validation adopts them.
"""
from __future__ import annotations

import json
import os

_REPO_ROOT = os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DATA_DIR = os.path.join(_REPO_ROOT, 'rewrite', 'data',
                                'kb_forward')

#: Mark points — the collector's own map
#: (scripts/keibabook_training_collect.py _MARK), with × at 0
#: for the training table's evaluation column.
MARK_POINTS = {"◎": 5, "○": 4, "▲": 3, "△": 2, "☆": 1, "注": 1,
               "×": 0}

KB_SIGNALS = ('kb_train_mark', 'kb_arrow', 'kb_danwa', 'kb_press',
              'kb_cpu_rating')


def data_dir() -> str:
    return os.environ.get('ARVEXQ_KB_DIR') or DEFAULT_DATA_DIR


def load_kb_day(date: str, base: str | None = None) -> dict:
    """{race_id: entry} of the date's keibabook collection.

    {} when the date has no collection file (the collection did
    not run, or has not reached the date) — callers treat every
    signal as missing, exactly like an uncollected netkeiba
    material.
    """
    path = os.path.join(base or data_dir(), date, 'training.json')
    if not os.path.exists(path):
        return {}
    try:
        body = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return body.get('races') or {}


def _arrow_value(arrow) -> float | None:
    if not arrow:
        return None
    text = str(arrow)
    if any(c in text for c in ('↗', '↑', '⬆', '⤴')):
        return 1.0
    if any(c in text for c in ('↘', '↓', '⬇', '⤵')):
        return -1.0
    if any(c in text for c in ('→', '➡', '―', '－', '-')):
        return 0.0
    return None


def kb_signals(entry: dict | None) -> dict:
    """The candidate signals for one horse of one race.

    entry: the horse's training entry merged with its card
    entry — {"rows": [...], "arrow": ..., "card": {...}} as the
    builders assemble it (see kb_race_horses). Every value is a
    float or None.
    """
    out = {k: None for k in KB_SIGNALS}
    if not isinstance(entry, dict):
        return out
    marks = []
    for row in entry.get('rows') or []:
        if not isinstance(row, dict):
            continue
        point = MARK_POINTS.get(str(row.get('mark') or '').strip())
        if point is not None:
            marks.append(point)
    if marks:
        out['kb_train_mark'] = float(max(marks))
    out['kb_arrow'] = _arrow_value(entry.get('arrow'))
    card = entry.get('card') or {}
    if isinstance(card, dict):
        danwa = MARK_POINTS.get(str(card.get('danwaMark') or '').strip())
        if danwa is not None:
            out['kb_danwa'] = float(danwa)
        press = [MARK_POINTS.get(str(v).strip())
                 for v in (card.get('marks') or {}).values()]
        press = [p for p in press if p is not None]
        if press:
            out['kb_press'] = float(sum(press))
        cpu = card.get('cpuPage') or {}
        if isinstance(cpu, dict) and cpu.get('rating') is not None:
            try:
                out['kb_cpu_rating'] = float(cpu['rating'])
            except (TypeError, ValueError):
                pass
    return out


def kb_race_horses(day_races: dict, race_id: str) -> dict:
    """{horse_number: merged entry} for one race of a kb day.

    Merges the training entry and the card entry per horse into
    the shape kb_signals consumes. {} when the collection did
    not cover the race.
    """
    race = day_races.get(race_id) or {}
    horses = race.get('horses') or {}
    card = race.get('card') or {}
    out = {}
    for key in set(horses) | set(card):
        try:
            number = int(key)
        except (TypeError, ValueError):
            continue
        entry = dict(horses.get(key) or horses.get(str(number)) or {})
        entry['card'] = card.get(key) or card.get(str(number)) or {}
        out[number] = entry
    return out
