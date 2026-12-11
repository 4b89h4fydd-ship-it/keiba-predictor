#!/usr/bin/env python3
"""Build one date's odds-free NAR race records (pre-off, no results).

Reads the date's saved netkeiba forward materials (speed-index /
newspaper / pace-forecast / nk-judgements / pro-index /
course-analysis-targets / horse-analysis, the flat layout written
by the collection lane under netkeiba-forward/<date>/) and the
date's race packs (field, per-horse past runs for the rotation /
venue features), and writes rewrite/data/oddsfree_nar/<date>.json
in the dataset schema the lane consumes
(arvexq/prediction/oddsfree_nar.py).

The horse-analysis judgements (each horse's data-analysis
総合評価 grade and per-section 判定 marks) and the newspaper
training-evaluation grade are carried as the numeric ha_overall /
ha_sections / grade signals, with the exact point maps the source
dataset extraction (forecast-rebuild2 extract_corpus.py) used, so
a date built by both paths carries identical signals. A race or
horse the collection did not cover stays None — never an
estimate.

Only NAR races are built. Nothing here reads results, payouts, odds
or popularity: the field is the packs' non-scratched roster, and a
race whose pack is missing simply gets no record (the lane then
falls back for that race and stamps the reason).

Newspaper fill rule: when a race exists in newspaper.json but a
runner has no entry (some collection nights save only marked
horses), the runner is unmarked, not missing — an empty-marks entry
is filled so press_all is 0, exactly as the training corpus
represents unmarked horses, and the fill count is reported in the
build stats (press_filled). A race absent from newspaper.json is a
genuine gap: no fill, and its press signals stay missing.

This is the pre-off half of oddsfree-model/work/build_dataset.py's
2026-11-29 extension, generalised to any date; the signal extraction
is byte-for-byte the same mapping, so a date built by both paths
carries identical signals.

Proven-debutant jockey form (2026-12-03): for a runner the date's
horse-analysis lists as AplFreqSum-absent AND whose pack shows no
past runs — the proven-debutant pair — the record also carries
jock_wr, the jockey's win rate over the system's own results
archive strictly before the race date
(arvexq/prediction/jockey_form.py). A missing archive leaves the
signal None, exactly like any other uncollected material.

Jockey / trainer career cells (2026-12-06): each record's feat now
also carries jock_starts / jock_top3 / trainer_starts /
trainer_wins — the rider's and trainer's cumulative totals over
the same results archive, strictly before the race date
(arvexq/prediction/career_form.py) — whenever the pack names the
rider / trainer and the archive has seen the name. The packs never
carried the totals themselves, so before this fix the cells were
permanently absent and the lane's jock_top3r / trainer_wr features
were missing for every runner. The research backfill's identical
gap was repaired by scripts/arvexq_backfill_feat_migrate.py.

Person names (2026-12-06): the committed static packs carry the
jockey / trainer names exactly as the NAR official CSV spells
them — truncated to three characters (青海大 for 青海大樹) —
because the fast snapshot behind the packs is built from that
CSV (verified against the official monthly horselist: every
name in it is three characters). The career / jockey-form
archives are keyed by the full names, so a truncated pack name
silently matched nobody and the cells (and jock_wr) stayed
absent for every runner whose name runs longer than three
characters. When the caller supplies --details-dir (the
collection lane's race-details packs, which carry the full
names from the netkeiba cards), each pack horse's jockey /
trainer is overlaid from the same race's details pack, matched
by horse number, before any name-keyed lookup runs. Everything
else about the horse — past runs included — still comes from
the static pack; only the two name fields move.

Keibabook materials (2026-12-11): when the date's kb_forward
collection exists (rewrite/data/kb_forward/<date>/training.json,
--kb-dir to override), each record also carries the keibabook
candidate signals kb_train_mark / kb_arrow / kb_danwa /
kb_press (arvexq/prediction/kb_materials.py), joined on the
app's own race ids. A date or race the collection did not
cover leaves them None. They are candidates — the lane keeps
them out of the model until a validation adopts them.

Usage:
  python3 scripts/arvexq_oddsfree_nar_build.py --date 2026-11-30 \
      --materials-dir <netkeiba-forward/2026-11-30> \
      --packs-dir <dir of nar-2026-11-30-*.json packs> \
      [--out rewrite/data/oddsfree_nar/2026-11-30.json]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from datetime import date as _date

MARK_POINTS = {'◎': 5, '○': 4, '▲': 3, '△': 2, '☆': 1}

#: Point maps for the horse-analysis / grade signals — the exact
#: maps the source dataset extraction (forecast-rebuild2
#: extract_corpus.py) applied to the nk-materials horse blocks, so
#: records built here carry the same numeric signals the models
#: were trained on.
GRADE_POINTS = {'S': 5, 'A': 4, 'B': 3, 'C': 2, 'D': 1, 'E': 0}
SECTION_POINTS = {'◎': 3, '○': 2, '△': 1, '×': 0, '-': 0}

_CHOKYO_GRADE_RE = re.compile(r'([ABCD])\s*$')


def _num(v):
    return float(v) if isinstance(v, (int, float)) \
        and not isinstance(v, bool) else None


def _press_signals(marks):
    if not isinstance(marks, dict):
        return None, None, None
    total, cp, ai = 0, None, None
    for tipster, mark in marks.items():
        pts = MARK_POINTS.get(mark, 0)
        total += pts
        if tipster == 'CP予想':
            cp = pts
        if tipster.startswith('AI予想'):
            ai = pts
    return total, cp, ai


def _press_marks(nws_horses, race_in_news, n):
    """(marks, filled) for one runner's newspaper entry.

    Some collection nights save only the horses that received at
    least one mark, so a runner of a collected race can have no
    entry at all. That runner is simply unmarked: the training
    corpus represents it as an entry with empty marks (press_all
    0), so fill an empty-marks entry and report the fill. When the
    race itself is absent from the newspaper file the gap is a
    genuine collection miss — no fill, the signals stay missing
    and the lane gate keeps failing that race."""
    entry = nws_horses.get(str(n))
    if entry is not None:
        return entry.get('marks'), False
    if race_in_news:
        return {}, True
    return None, False
def _press_grade(press):
    """The training-evaluation grade letter from a newspaper
    entry: an explicit "grade" the collection saved, else the
    trailing letter of the 調教評価 text ("好気配B" -> "B") the
    newspaper collection carries inside "chokyo". Verbatim the
    materials builder's extraction (arvexq_nk_materials_build.py
    _press_grade); None when the entry carries neither."""
    if not isinstance(press, dict):
        return None
    grade = press.get('grade')
    if isinstance(grade, str) and grade.strip() in ('A', 'B', 'C', 'D'):
        return grade.strip()
    chokyo = press.get('chokyo')
    if isinstance(chokyo, str):
        m = _CHOKYO_GRADE_RE.search(chokyo.strip())
        if m:
            return m.group(1)
    return None


def _horse_analysis_block(entry):
    """{"overall": grade|None, "sections": {section: mark}} from
    one horse's collected horse-analysis entry: the overall grade
    (総合評価) and each section's judgement (判定), verbatim —
    the materials builder's _horse_analysis_block. None when the
    entry carries no readable judgement at all."""
    if not isinstance(entry, dict):
        return None
    overall = entry.get('総合評価')
    if not isinstance(overall, str) or not overall:
        overall = None
    sections = {}
    for name, section in entry.items():
        if not isinstance(section, dict):
            continue
        mark = section.get('判定')
        if isinstance(mark, str) and mark:
            sections[name] = mark
    if overall is None and not sections:
        return None
    return {'overall': overall, 'sections': sections}


def _ha_signals(entry):
    """(ha_overall, ha_sections) numeric signals from one horse's
    raw horse-analysis entry, with the source extraction's point
    maps: the overall grade letter through GRADE_POINTS, the
    section marks summed through SECTION_POINTS (no sections ->
    None). (None, None) when the collection has no readable
    judgement for the horse."""
    block = _horse_analysis_block(entry)
    if block is None:
        return None, None
    overall = GRADE_POINTS.get(block['overall'])
    secs = block['sections']
    sections = sum(SECTION_POINTS.get(v, 0) for v in secs.values()) \
        if secs else None
    return overall, sections


def _pace_pcts(race_entry):
    """positions_groups -> per-horse percentile (rank / group size)."""
    out = {}
    groups = dict((race_entry or {}).get('positions_groups') or {})
    # Short races (名古屋 920m, 2026-12-09) have no 3rd/4th-corner
    # forecast on netkeiba, only the start: the nearest phase stands in,
    # so the race is not withheld for a corner it does not have.
    if not groups.get('c3'):
        groups['c3'] = groups.get('c4') or groups.get('start') or []
    if not groups.get('c4'):
        groups['c4'] = groups.get('c3') or []
    for phase, key in (('start', 'pace_start_pct'), ('c3', 'pace_c3_pct'),
                       ('c4', 'pace_c4_pct')):
        flat = []
        for g in groups.get(phase) or []:
            flat.extend(g)
        for i, n in enumerate(flat):
            pct = (i + 1) / max(len(flat), 1)
            out.setdefault(str(n), {})[key] = pct
    return out


def _dparse(s):
    y, m, d = s.split('-')
    return _date(int(y), int(m), int(d))


STYLE_ORD = {'逃げ': 4, '先行': 3, '差し': 2, '追込': 1}


def _rate(cell, min_starts):
    if not isinstance(cell, dict):
        return None
    starts = _num(cell.get('starts'))
    rate = _num(cell.get('winRate'))
    if starts is None or rate is None or starts < min_starts:
        return None
    return rate


def _nk_extra(h):
    """Signals from the date's nk materials (2026-12-02, user order
    "ネット競馬のデータは予想に使えるものは全て"). The four that the
    lane always declared but this builder left empty (best_time,
    siblings_wr, course_jockey, course_trainer) are filled, and new
    candidates are added (sire_course_wr, style_ord); the nightly
    research decides which ones the model keeps."""
    out = {'best_time': None, 'siblings_wr': None, 'course_jockey': None,
           'course_trainer': None, 'sire_course_wr': None,
           'style_ord': None}
    if not isinstance(h, dict):
        return out
    bt = h.get('bestTime') or {}
    sec, dist = _num(bt.get('seconds')), _num(bt.get('distance'))
    if sec and dist:
        # faster pace over the horse's best-time distance ranks higher
        out['best_time'] = -sec / dist * 1000.0
    ped = h.get('pedigree') or {}
    sib = ped.get('siblings') or {}
    cnt, wins = _num(sib.get('count')), _num(sib.get('wins'))
    if cnt and wins is not None:
        out['siblings_wr'] = wins / cnt
    out['sire_course_wr'] = _rate(ped.get('sireCourse'), 20)
    cp = h.get('coursePersons') or {}
    out['course_jockey'] = _rate(cp.get('jockey'), 10)
    out['course_trainer'] = _rate(cp.get('trainer'), 10)
    out['style_ord'] = STYLE_ORD.get(h.get('styleClass'))
    return out


def _past_runs(pack_horse, rdate):
    """The runner's observed pre-race starts, deduplicated by day."""
    runs = []
    seen = set()
    for src in ('allPastRuns', 'recentRaces'):
        for run in pack_horse.get(src) or []:
            if run.get('date') and run.get('finish'):
                key = (run['date'], run.get('track'),
                       run.get('raceNumber'), run.get('distance'))
                if key in seen:
                    continue
                seen.add(key)
                if _dparse(run['date']) < rdate:
                    runs.append(run)
    runs.sort(key=lambda x: x['date'])
    return runs


def _prev_fin(pack_horse, rdate):
    """Last start's finish as a field percentile, higher = better
    (1st = 0.0, last = -1.0). Added 2026-12-10 (owner question
    "前走掲示板、着差とか考慮してる？"): walk-forward 12/02-12/09,
    281 NAR races on dataset + backfill: log loss 1.7786 -> 1.7547,
    ◎ win 38.8% -> 40.9%, better on 7 of 8 days. The last-start
    margin and the board count over 3 starts added nothing on top."""
    runs = _past_runs(pack_horse, rdate)
    if not runs:
        return None
    last = runs[-1]
    fs = _num(last.get('fieldSize'))
    fin = last.get('finish')
    if not fs or fs <= 1 or not isinstance(fin, int):
        return None
    return -((fin - 1) / (fs - 1))


def _horse_feat(pack_horse, rdate, venue, career=None, day=None):
    runs = _past_runs(pack_horse, rdate)
    feat = {}
    if runs:
        feat['rot_days'] = (rdate - _dparse(runs[-1]['date'])).days
        v = [x for x in runs if x.get('track') == venue]
        if v:
            feat['venue_starts'] = len(v)
            feat['venue_wins'] = sum(1 for x in v if x['finish'] == 1)
            feat['venue_top3'] = sum(1 for x in v if x['finish'] <= 3)
            feat['venue_avgfinpct'] = sum(
                x['finish'] / (x.get('fieldSize') or 12)
                for x in v) / len(v)
    # jockey / trainer career cells (2026-12-06): the packs carry
    # the rider's and trainer's names but never their totals, so
    # these keys used to stay permanently absent and nar_feat_raw
    # read them as missing in training and serving alike. The
    # totals now come from the system's own results archive
    # (arvexq/prediction/career_form.py), strictly before the race
    # date — the walk-forward rule jock_wr already follows. A name
    # the archive has never seen, or a missing archive, leaves the
    # keys absent exactly as before.
    if career is not None and day is not None:
        starts, top3 = career.jockey_starts_top3(
            pack_horse.get('jockey'), day)
        if starts > 0:
            feat['jock_starts'] = starts
            feat['jock_top3'] = top3
        starts, wins = career.trainer_starts_wins(
            pack_horse.get('trainer'), day)
        if starts > 0:
            feat['trainer_starts'] = starts
            feat['trainer_wins'] = wins
    return feat


def _jockey_form():
    """The shared archive jockey form, or None when unavailable.

    Imported lazily with the repo root on sys.path (this script is
    also invoked by path from other lanes); any failure leaves the
    debutant signal unstamped rather than failing the build."""
    try:
        root = os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))
        if root not in sys.path:
            sys.path.insert(0, root)
        from arvexq.prediction.jockey_form import load
        return load()
    except Exception:
        return None

def _career_form():
    """The shared archive career form, or None when unavailable.

    Imported lazily with the repo root on sys.path, exactly like
    _jockey_form; any failure leaves the career cells unstamped
    rather than failing the build."""
    try:
        root = os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))
        if root not in sys.path:
            sys.path.insert(0, root)
        from arvexq.prediction.career_form import load
        return load()
    except Exception:
        return None


def _kb_module():
    """The keibabook materials reader, or None when unavailable.

    Imported lazily like _jockey_form (2026-12-11): any failure
    leaves the keibabook candidate signals unstamped rather
    than failing the build."""
    try:
        root = os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))
        if root not in sys.path:
            sys.path.insert(0, root)
        from arvexq.prediction import kb_materials
        return kb_materials
    except Exception:
        return None


def _load(path):
    with open(path) as f:
        return json.load(f)


def _details_names(details_dir, rid):
    """{horseNumber: (jockey, trainer)} from the race-details
    pack for one race, or {} when the collection saved none.

    The race-details packs are the collection lane's netkeiba
    cards and carry the full person names; a missing or malformed
    pack simply means no overlay for that race (the build falls
    back to the static pack's names, exactly as before)."""
    if not details_dir:
        return {}
    path = os.path.join(details_dir, rid + '.json')
    if not os.path.exists(path):
        return {}
    try:
        pack = _load(path)
    except (OSError, ValueError):
        return {}
    det = pack.get('detail') or pack
    out = {}
    for h in det.get('horses') or []:
        if isinstance(h, dict) and h.get('horseNumber'):
            out[h['horseNumber']] = (h.get('jockey'),
                                     h.get('trainer'))
    return out


def _overlay_names(horses, names):
    """Replace jockey / trainer on pack horses with the
    race-details spellings, in place. Returns how many horses
    actually changed. Only a non-empty details name replaces; a
    horse the details pack does not name keeps the pack
    spelling."""
    changed = 0
    for n, horse in horses.items():
        pair = names.get(n)
        if not pair:
            continue
        jockey, trainer = pair
        touched = False
        if jockey and jockey != horse.get('jockey'):
            horse['jockey'] = jockey
            touched = True
        if trainer and trainer != horse.get('trainer'):
            horse['trainer'] = trainer
            touched = True
        if touched:
            changed += 1
    return changed


def build_records(day, materials_dir, packs_dir, nk_materials=None,
                  details_dir=None, kb_dir=None):
    speed = _load(os.path.join(materials_dir, 'speed-index.json'))['races']
    news = _load(os.path.join(materials_dir, 'newspaper.json'))['races']
    pace = _load(os.path.join(materials_dir, 'pace-forecast.json'))['races']
    # nk-judgements / pro-index / course-analysis-targets /
    # horse-analysis are optional, exactly as in the JRA twin: a
    # date whose collection lacks one of those files degrades to
    # missing values for its signals — never to a crash and never
    # to an estimate. (The packs carry netkeibaRaceId themselves,
    # which is the fallback id source when no targets file exists.)
    judg_path = os.path.join(materials_dir, 'nk-judgements.json')
    judg = _load(judg_path)['races'] if os.path.exists(judg_path) \
        else {}
    pro_path = os.path.join(materials_dir, 'pro-index.json')
    pro = _load(pro_path) if os.path.exists(pro_path) else {}
    ha_path = os.path.join(materials_dir, 'horse-analysis.json')
    ha = _load(ha_path)['races'] if os.path.exists(ha_path) else {}
    # the collection lane writes the targets file at the date level
    # (nk_forward/<date>/), one above the per-circuit materials dir
    targets_path = os.path.join(materials_dir,
                                'course-analysis-targets.json')
    if not os.path.exists(targets_path):
        targets_path = os.path.join(os.path.dirname(
            os.path.normpath(materials_dir)), 'course-analysis-targets.json')
    rid2net = {}
    if os.path.exists(targets_path):
        targets = _load(targets_path)
        rid2net = {t['arvexq_race_id']: t['netkeiba_race_id']
                   for t in targets.get('targets') or []}
    nkm = {}
    nk_path = nk_materials or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'rewrite', 'data', 'nk_materials', f'{day}-nar.json')
    if os.path.exists(nk_path):
        nkm = (_load(nk_path) or {}).get('races') or {}
    records = []
    stats = {'packs': 0, 'kept': 0, 'press_filled': 0,
             'ha_horses': 0, 'grade_horses': 0, 'jockwr_horses': 0,
             'career_horses': 0, 'names_fixed': 0, 'kb_horses': 0}
    jockey_form = _jockey_form()
    career_form = _career_form()
    # Keibabook materials (2026-12-11): the date's kb_forward
    # collection, joined on the app's own race ids. A date the
    # collection did not reach leaves every kb_* signal None —
    # never an estimate. The signals are candidates: the lane
    # keeps them out of the model until a validation adopts
    # them (see arvexq/prediction/kb_materials.py).
    kb = _kb_module()
    kb_day = kb.load_kb_day(day, kb_dir) if kb is not None else {}
    pattern = os.path.join(packs_dir, f'nar-{day}-*.json')
    for path in sorted(glob.glob(pattern)):
        rid = os.path.basename(path)[:-5]
        pack = _load(path)
        det = pack.get('detail') or pack
        horses = {h['horseNumber']: h for h in det.get('horses') or []
                  if isinstance(h, dict) and h.get('horseNumber')
                  and not h.get('scratched')}
        if len(horses) < 3:
            continue
        stats['packs'] += 1
        # Person-name overlay (see module docstring): the static
        # pack's names are the official CSV's three-character
        # spellings; the race-details pack carries the full names
        # the career / jockey-form archives are keyed by.
        names = _details_names(details_dir, rid)
        if names:
            stats['names_fixed'] += _overlay_names(horses, names)
        field = sorted(horses)
        netid = rid2net.get(rid) or det.get('netkeibaRaceId')
        spd = (speed.get(netid) or {}).get('horses') or {}
        nws_race = news.get(netid)
        nws = (nws_race or {}).get('horses') or {}
        pce = pace.get(netid) or {}
        ppct = _pace_pcts(pce)
        extra = pce.get('horses_extra') or {}
        kbh = kb.kb_race_horses(kb_day, rid) if kb is not None \
            else {}
        jdg = (judg.get(netid) or {}).get('horses') or {}
        prx = pro.get(netid) or {}
        ana = (ha.get(netid) or {}).get('horses') or {}
        absent = (ha.get(netid) or {}).get('analysis_absent') or {}
        venue = rid.split('-')[4]
        rdate = _dparse(day)
        signals, feats = {}, {}
        for n in field:
            s = {}
            sh = spd.get(str(n)) or {}
            s['nk_best'] = _num(sh.get('nk_best'))
            s['nk_avg5'] = _num(sh.get('nk_avg5'))
            s['nk_dist'] = _num(sh.get('nk_dist'))
            s['nk_course'] = _num(sh.get('nk_course'))
            rec = [v for v in (sh.get('nk_recent5') or [])
                   if _num(v) is not None]
            s['nk_recent5'] = sum(rec) / len(rec) if rec else None
            marks, filled = _press_marks(
                nws, isinstance(nws_race, dict), n)
            if filled:
                stats['press_filled'] += 1
            pa, pc, pai = _press_signals(marks)
            s['press_all'] = pa
            s['press_cp'] = pc
            s['press_ai'] = pai
            pp = ppct.get(str(n)) or {}
            s['pace_start_pct'] = pp.get('pace_start_pct')
            s['pace_c3_pct'] = pp.get('pace_c3_pct')
            s['pace_c4_pct'] = pp.get('pace_c4_pct')
            s['pace_start'] = -pp['pace_start_pct'] \
                if pp.get('pace_start_pct') is not None else None
            s['pace_c4'] = -pp['pace_c4_pct'] \
                if pp.get('pace_c4_pct') is not None else None
            s['stretch'] = _num((extra.get(str(n)) or {}).get('stretch'))
            s['form_dev'] = _num((jdg.get(str(n)) or {}).get('nkFormDev'))
            s['maria'] = _num((prx.get('maria') or {}).get(str(n)))
            s['baba'] = _num((prx.get('baba') or {}).get(str(n)))
            s['ha_overall'], s['ha_sections'] = _ha_signals(
                ana.get(str(n)))
            s['grade'] = GRADE_POINTS.get(
                _press_grade(nws.get(str(n))))
            if s['ha_overall'] is not None \
                    or s['ha_sections'] is not None:
                stats['ha_horses'] += 1
            if s['grade'] is not None:
                stats['grade_horses'] += 1
            s.update(_nk_extra(
                ((nkm.get(rid) or {}).get('horses') or {}).get(str(n))))
            s['prev_fin'] = _prev_fin(horses.get(n) or {}, rdate)
            s['jock_wr'] = None
            if jockey_form is not None and str(n) in absent \
                    and not _past_runs(horses.get(n) or {}, rdate):
                rate = jockey_form.win_rate(
                    (horses.get(n) or {}).get('jockey'), day)
                if rate is not None:
                    s['jock_wr'] = rate
                    stats['jockwr_horses'] += 1
            ks = kb.kb_signals(kbh.get(n)) if kb is not None \
                else {}
            for key in ('kb_train_mark', 'kb_arrow', 'kb_danwa',
                        'kb_press'):
                s[key] = ks.get(key)
            if s['kb_train_mark'] is not None:
                stats['kb_horses'] += 1
            signals[str(n)] = s
            feats[str(n)] = _horse_feat(horses.get(n) or {}, rdate,
                                        venue, career_form, day)
            if 'jock_starts' in feats[str(n)] \
                    or 'trainer_starts' in feats[str(n)]:
                stats['career_horses'] += 1
        records.append({'race_id': rid, 'date': day, 'segment': 'nar',
                        'field': field, 'signals': signals,
                        'feat': feats})
        stats['kept'] += 1
    return records, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', required=True)
    ap.add_argument('--materials-dir', required=True)
    ap.add_argument('--packs-dir', required=True)
    ap.add_argument('--out')
    ap.add_argument('--nk-materials',
                    help='nk materials JSON (default: the date\'s committed file)')
    ap.add_argument('--details-dir',
                    help='race-details packs dir (full person names); '
                         'default: no name overlay')
    ap.add_argument('--kb-dir',
                    help='keibabook kb_forward root (default: '
                         'rewrite/data/kb_forward)')
    args = ap.parse_args()
    out = args.out or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'rewrite', 'data', 'oddsfree_nar', args.date + '.json')
    records, stats = build_records(args.date, args.materials_dir,
                                   args.packs_dir,
                                   nk_materials=args.nk_materials,
                                   details_dir=args.details_dir,
                                   kb_dir=args.kb_dir)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(records, open(out, 'w'), ensure_ascii=False)
    print(f"oddsfree-nar build {args.date}: {stats} -> {out}")


if __name__ == '__main__':
    main()
