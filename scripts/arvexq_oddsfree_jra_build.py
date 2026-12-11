#!/usr/bin/env python3
"""Build one date's odds-free JRA race records (pre-off, no results).

Reads the date's saved netkeiba forward materials (speed-index /
newspaper / pace-forecast / nk-judgements / pro-index /
course-analysis-targets / horse-analysis, the flat layout written
by the collection lane under netkeiba-forward/<date>/jra/), the
date's nk-materials file (scripts/arvexq_nk_materials_build.py
output — the source of the course person win rates,
coursePersons.jockey/trainer.winRate, recovered 2026-11-29 by the
normalised name join) and the date's race packs (field, per-horse
past runs), and writes rewrite/data/oddsfree_jra/<date>.json in
the dataset schema the lane consumes
(arvexq/prediction/oddsfree_jra.py).

The horse-analysis judgements (each horse's data-analysis
総合評価 grade and per-section 判定 marks) and the newspaper
training-evaluation grade are carried as the numeric ha_overall /
ha_sections / grade signals, with the exact point maps the source
dataset extraction (forecast-rebuild2 extract_corpus.py) used, so
a date built by both paths carries identical signals. A race or
horse the collection did not cover stays None — never an
estimate.

Only JRA flat races are built: jumps races (surface 障害) are
skipped, as they are excluded from issuance. Nothing here reads
results, payouts, odds or popularity: the field is the packs'
non-scratched roster, and a race whose pack is missing simply gets
no record (the lane then falls back for that race and stamps the
reason).

Newspaper fill rule (same as the NAR builder): when a race exists
in newspaper.json but a runner has no entry, the runner is
unmarked, not missing — an empty-marks entry is filled so
press_all is 0, exactly as the training corpus represents
unmarked horses, and the fill count is reported in the build stats
(press_filled). A race absent from newspaper.json is a genuine
gap: no fill, and its press signals stay missing.

The signal extraction is the same mapping as
oddsfree-model/work/build_dataset.py (and the NAR twin of this
script), so a date built by both paths carries identical signals;
the only JRA difference is that course_jockey / course_trainer are
filled from the nk-materials coursePersons blocks instead of being
left missing.

Keibabook materials (2026-12-11): when the date's kb_forward
collection exists (rewrite/data/kb_forward/<date>/training.json,
--kb-dir to override), each record also carries the keibabook
candidate signals kb_train_mark / kb_arrow / kb_danwa /
kb_press / kb_cpu_rating (arvexq/prediction/kb_materials.py),
joined on the app's own race ids. A date or race the collection
did not cover leaves them None. They are candidates — the lane
keeps them out of the model until a validation adopts them.

Usage:
  python3 scripts/arvexq_oddsfree_jra_build.py --date 2026-11-30 \
      --materials-dir <netkeiba-forward/2026-11-30/jra> \
      --packs-dir <dir of jra-2026-11-30-*.json packs> \
      [--nk-materials rewrite/data/nk_materials/2026-11-30.json] \
      [--out rewrite/data/oddsfree_jra/2026-11-30.json]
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


def _horse_feat(pack_horse, rdate, venue):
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
    return feat


def _load(path):
    with open(path) as f:
        return json.load(f)


def _persons(nk_materials, rid, n):
    """(course_jockey, course_trainer) win rates for one runner from
    the date's nk-materials file, or (None, None) when the file or
    the horse's coursePersons block is absent."""
    if not nk_materials:
        return None, None
    race = (nk_materials.get('races') or {}).get(rid) or {}
    horse = (race.get('horses') or {}).get(str(n)) or {}
    block = horse.get('coursePersons') or {}
    jockey = (block.get('jockey') or {}).get('winRate')
    trainer = (block.get('trainer') or {}).get('winRate')
    return _num(jockey), _num(trainer)


def _kb_module():
    """The keibabook materials reader, or None when unavailable.

    Imported lazily with the repo root on sys.path (2026-12-11):
    any failure leaves the keibabook candidate signals
    unstamped rather than failing the build."""
    try:
        root = os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))
        if root not in sys.path:
            sys.path.insert(0, root)
        from arvexq.prediction import kb_materials
        return kb_materials
    except Exception:
        return None


def build_records(day, materials_dir, packs_dir, nk_materials=None,
                  kb_dir=None):
    speed = _load(os.path.join(materials_dir, 'speed-index.json'))['races']
    news = _load(os.path.join(materials_dir, 'newspaper.json'))['races']
    pace = _load(os.path.join(materials_dir, 'pace-forecast.json'))['races']
    # nk-judgements / pro-index feed only signals the JRA model
    # drops (form_dev, maria) or that are structurally absent for
    # JRA (baba), so a date whose collection lacks those files
    # degrades to missing values for them — never to a crash and
    # never to an estimate. The gate axes (newspaper, pace) come
    # from files that stay required below.
    judg_path = os.path.join(materials_dir, 'nk-judgements.json')
    judg = _load(judg_path)['races'] if os.path.exists(judg_path) \
        else {}
    pro_path = os.path.join(materials_dir, 'pro-index.json')
    pro = _load(pro_path) if os.path.exists(pro_path) else {}
    # horse-analysis is optional in the same way: a date whose
    # collection lacks the file degrades to missing ha signals —
    # never to a crash and never to an estimate.
    ha_path = os.path.join(materials_dir, 'horse-analysis.json')
    ha = _load(ha_path)['races'] if os.path.exists(ha_path) else {}
    # The arvexq->netkeiba race-id map is a convenience: packs
    # carry netkeibaRaceId themselves, which is the fallback for
    # every race (and the only source on dates whose collection
    # has no course-analysis-targets file).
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
    records = []
    stats = {'packs': 0, 'kept': 0, 'jumps_skipped': 0,
             'press_filled': 0, 'ha_horses': 0,
             'grade_horses': 0, 'kb_horses': 0}
    # Keibabook materials (2026-12-11): the date's kb_forward
    # collection, joined on the app's own race ids. A date the
    # collection did not reach leaves every kb_* signal None.
    # The signals are candidates: the lane keeps them out of
    # the model until a validation adopts them (see
    # arvexq/prediction/kb_materials.py).
    kb = _kb_module()
    kb_day = kb.load_kb_day(day, kb_dir) if kb is not None else {}
    pattern = os.path.join(packs_dir, f'jra-{day}-*.json')
    for path in sorted(glob.glob(pattern)):
        rid = os.path.basename(path)[:-5]
        pack = _load(path)
        det = pack.get('detail') or pack
        if det.get('surface') == '障害' \
                or '障害' in (det.get('title') or ''):
            stats['jumps_skipped'] += 1
            continue
        horses = {h['horseNumber']: h for h in det.get('horses') or []
                  if isinstance(h, dict) and h.get('horseNumber')
                  and not h.get('scratched')}
        if len(horses) < 3:
            continue
        stats['packs'] += 1
        field = sorted(horses)
        netid = rid2net.get(rid) or det.get('netkeibaRaceId')
        spd = (speed.get(netid) or {}).get('horses') or {}
        nws_race = news.get(netid)
        nws = (nws_race or {}).get('horses') or {}
        pce = pace.get(netid) or {}
        ppct = _pace_pcts(pce)
        extra = pce.get('horses_extra') or {}
        jdg = (judg.get(netid) or {}).get('horses') or {}
        kbh = kb.kb_race_horses(kb_day, rid) if kb is not None \
            else {}
        prx = pro.get(netid) or {}
        ana = (ha.get(netid) or {}).get('horses') or {}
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
            s['course_jockey'], s['course_trainer'] = _persons(
                nk_materials, rid, n)
            s['ha_overall'], s['ha_sections'] = _ha_signals(
                ana.get(str(n)))
            s['grade'] = GRADE_POINTS.get(
                _press_grade(nws.get(str(n))))
            if s['ha_overall'] is not None \
                    or s['ha_sections'] is not None:
                stats['ha_horses'] += 1
            if s['grade'] is not None:
                stats['grade_horses'] += 1
            for k in ('best_time', 'siblings_wr'):
                s[k] = None
            ks = kb.kb_signals(kbh.get(n)) if kb is not None \
                else {}
            for key in ('kb_train_mark', 'kb_arrow', 'kb_danwa',
                        'kb_press', 'kb_cpu_rating'):
                s[key] = ks.get(key)
            if s['kb_train_mark'] is not None:
                stats['kb_horses'] += 1
            signals[str(n)] = s
            feats[str(n)] = _horse_feat(horses.get(n) or {}, rdate, venue)
        records.append({'race_id': rid, 'date': day, 'segment': 'jra',
                        'field': field, 'signals': signals,
                        'feat': feats})
        stats['kept'] += 1
    return records, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', required=True)
    ap.add_argument('--materials-dir', required=True)
    ap.add_argument('--packs-dir', required=True)
    ap.add_argument('--nk-materials',
                    help='nk-materials file for the date (course '
                         'persons source); default: the repo path '
                         'rewrite/data/nk_materials/<date>.json when '
                         'it exists')
    ap.add_argument('--kb-dir',
                    help='keibabook kb_forward root (default: '
                         'rewrite/data/kb_forward)')
    ap.add_argument('--out')
    args = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    nk_path = args.nk_materials or os.path.join(
        root, 'rewrite', 'data', 'nk_materials', args.date + '.json')
    nk_materials = _load(nk_path) if os.path.exists(nk_path) else None
    out = args.out or os.path.join(
        root, 'rewrite', 'data', 'oddsfree_jra', args.date + '.json')
    records, stats = build_records(args.date, args.materials_dir,
                                   args.packs_dir, nk_materials,
                                   kb_dir=args.kb_dir)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(records, open(out, 'w'), ensure_ascii=False)
    print(f"oddsfree-jra build {args.date}: {stats} "
          f"persons={'yes' if nk_materials else 'MISSING'} -> {out}")


if __name__ == '__main__':
    main()
