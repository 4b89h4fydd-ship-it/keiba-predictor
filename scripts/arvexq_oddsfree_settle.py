#!/usr/bin/env python3
"""Settle odds-free training records into dataset.json (F1 fix).

The odds-free lanes (arvexq/prediction/oddsfree_nar.py /
oddsfree_jra.py) refit every morning on the settled records in
rewrite/data/oddsfree_<circuit>/dataset.json (plus, for NAR, the
research backfill). Until this script existed, NOTHING appended
settled records to dataset.json: the accumulation froze at
2026-11-29 (NAR) / 2026-11-29 (JRA) and every morning's refit ran
on the frozen pool (chain audit F1, 2026-12-06). This is the
missing settle half of the builders
(scripts/arvexq_oddsfree_<circuit>_build.py): the builders build
a date's pre-off records; this script attaches the confirmed
result (winner / top-3) from the date's packs and appends the
records the pool does not already hold.

Record source, per date and circuit — the production builder
over the committed inputs, exactly as the publish workflow
builds the day's serving records, with two training-data
corrections the serving build cannot make:

* Packs are merged per race: the collection lane's race-details
  pack wins over the static-API pack. The static packs truncate
  jockey / trainer names to three characters (e.g. 青海大 for
  青海大樹), which silently breaks the career-form name join;
  the race-details packs carry the full names (and the
  netkeibaRaceId the materials join needs on dates whose
  course-analysis-targets file lacks the circuit).
* For NAR, each built record's feat is then recomputed from a
  merged pack horse — past runs from the static pack (the
  race-details past runs carry no finishes, so rotation / venue
  cells cannot come from them) with jockey / trainer names from
  the race-details pack — so the career cells
  (jock_starts / jock_top3 / trainer_starts / trainer_wins) are
  computed against the full names, exactly as
  arvexq/prediction/career_form.py is meant to be fed.

A built record is appended only when the materials actually
joined (at least one runner carries an nk_best / press_all /
pace_start_pct signal): a record whose materials mapping was
lost (2026-11-30 NAR, whose targets file never carried the
circuit) is reported as unjoined and left out, rather than
entering the pool as an empty shell. A race whose pack result
is not yet confirmed (status 確定 with exactly one winner)
stays unsettled and is retried on the next run. Dates that have
packs but no collected materials at all (2026-12-01) cannot be
rebuilt and are reported as gaps. Appends are deduplicated by
race_id against dataset.json and, for NAR, the research
backfill (the lane merges the two, dataset winning), so
re-running is a no-op.

Every run that appends records or finds an anomaly (gap /
unjoined / unconfirmed) leaves a record in
rewrite/data/oddsfree_settle/runs/<run-date>.json. Quiet runs
write nothing.

Usage:
  python3 scripts/arvexq_oddsfree_settle.py [--date YYYY-MM-DD ...]
      [--dry-run]
"""
from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import sys
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CIRCUITS = ('nar', 'jra')
JOIN_PROBES = ('nk_best', 'press_all', 'pace_start_pct')


def _load(path):
    with open(path) as f:
        return json.load(f)


def _load_builder(circuit, root):
    path = os.path.join(root, 'scripts',
                        f'arvexq_oddsfree_{circuit}_build.py')
    spec = importlib.util.spec_from_file_location(
        f'settle_build_{circuit}', path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def pack_result(pack):
    """(winner, top3) from a pack's confirmed result, else None.

    Confirmed means result.status is 確定 with exactly one
    finisher at finish 1 (a dead heat leaves the winner
    ambiguous and the race unsettled). top3 is the sorted list
    of the top-3 finishers' horse numbers — the shape the
    existing dataset.json records carry."""
    det = pack.get('detail') or pack
    res = det.get('result') or {}
    if res.get('status') != '確定':
        return None
    finishers = res.get('finishers') or []
    winners = [f.get('horseNumber') for f in finishers
               if f.get('finish') == 1]
    if len(winners) != 1 or not isinstance(winners[0], int):
        return None
    top3 = sorted(f['horseNumber'] for f in finishers
                  if isinstance(f.get('finish'), int)
                  and f['finish'] <= 3
                  and isinstance(f.get('horseNumber'), int))
    if winners[0] not in top3:
        return None
    return winners[0], top3


def _is_jumps(pack):
    det = pack.get('detail') or pack
    return det.get('surface') == '障害' \
        or '障害' in (det.get('title') or '')


def _pack_index(root, circuit, date):
    """{race_id: {'api': path|None, 'rd': path|None}} for a date.

    JRA jumps races are dropped here, exactly as the JRA builder
    skips them: the lane never trains on them, so they must not
    sit in the unsettled report forever."""
    api_dir = os.path.join(root, 'arvexq', 'ui', 'static',
                           'api-static', 'race')
    rd_dir = os.path.join(root, 'rewrite', 'data', 'nk_forward',
                          date, 'race-details')
    index = {}
    for source, d in (('api', api_dir), ('rd', rd_dir)):
        for path in sorted(glob.glob(
                os.path.join(d, f'{circuit}-{date}-*.json'))):
            rid = os.path.basename(path)[:-5]
            index.setdefault(rid, {'api': None, 'rd': None})
            index[rid][source] = path
    if circuit == 'jra':
        for rid in list(index):
            for source in ('api', 'rd'):
                if index[rid][source]:
                    if _is_jumps(_load(index[rid][source])):
                        del index[rid]
                    break
    return index


def _merged_packs_dir(index, circuit, tmp):
    """A packs dir holding one pack per race for the builder.

    NAR: the race-details pack wins (full names, netkeibaRaceId);
    the static pack fills races the collection did not save.
    JRA: the static pack wins (its past runs carry finishes, so
    the rotation / venue feat survives); race-details fill."""
    order = ('rd', 'api') if circuit == 'nar' else ('api', 'rd')
    for rid, srcs in index.items():
        for source in order:
            if srcs[source]:
                os.symlink(srcs[source],
                           os.path.join(tmp, rid + '.json'))
                break
    return tmp


def _build_records(circuit, date, root, packs_dir):
    build = _load_builder(circuit, root)
    materials = os.path.join(root, 'rewrite', 'data', 'nk_forward',
                             date, circuit)
    if circuit == 'nar':
        nk_path = os.path.join(root, 'rewrite', 'data',
                               'nk_materials', f'{date}-nar.json')
        records, stats = build.build_records(
            date, materials, packs_dir, nk_materials=nk_path)
    else:
        nk_path = os.path.join(root, 'rewrite', 'data',
                               'nk_materials', f'{date}.json')
        nk = _load(nk_path) if os.path.exists(nk_path) else None
        records, stats = build.build_records(
            date, materials, packs_dir, nk_materials=nk)
    return build, records, stats


def _fix_nar_feat(build, records, index, root, date):
    """Recompute NAR feat from merged pack horses (see module
    docstring): past runs from the static pack, jockey / trainer
    names from the race-details pack. Without a career form the
    built feat stands (its career cells are simply absent)."""
    career = build._career_form()
    if career is None:
        return 0
    fixed = 0
    rdate = build._dparse(date)
    for record in records:
        rid = record['race_id']
        srcs = index.get(rid) or {}
        horses = {}
        for source in ('api', 'rd'):
            if srcs.get(source):
                det = _load(srcs[source])
                det = det.get('detail') or det
                for h in det.get('horses') or []:
                    if isinstance(h, dict) and h.get('horseNumber'):
                        horses.setdefault(h['horseNumber'], {})[
                            source] = h
        venue = rid.split('-')[4]
        for n in record['field']:
            pair = horses.get(n) or {}
            base = pair.get('api') or pair.get('rd')
            if base is None:
                continue
            merged = dict(base)
            rd_horse = pair.get('rd') or {}
            for key in ('jockey', 'trainer'):
                if rd_horse.get(key):
                    merged[key] = rd_horse[key]
            record['feat'][str(n)] = build._horse_feat(
                merged, rdate, venue, career, date)
            fixed += 1
    return fixed


def _joined(record):
    for n in record['field']:
        sig = record['signals'].get(str(n)) or {}
        if any(sig.get(k) is not None for k in JOIN_PROBES):
            return True
    return False


def _normalize(record, winner, top3):
    """The settled record in dataset.json's key order."""
    return {'date': record['date'], 'feat': record['feat'],
            'field': record['field'], 'race_id': record['race_id'],
            'segment': record['segment'],
            'signals': record['signals'], 'top3': top3,
            'winner': winner}


def _covered_ids(circuit, root):
    covered = set()
    if circuit == 'nar':
        bf_dir = os.path.join(root, 'rewrite', 'data', 'research',
                              'backfill', 'nar')
        for path in sorted(glob.glob(os.path.join(bf_dir, '*.json'))):
            try:
                for r in _load(path):
                    covered.add(r['race_id'])
            except (OSError, ValueError):
                continue
    return covered


def settle_circuit(circuit, dates, root, dry_run=False):
    """Settle one circuit over `dates`; returns the run report
    {date: outcome} and appends to dataset.json unless dry_run."""
    base = os.path.join(root, 'rewrite', 'data',
                        f'oddsfree_{circuit}')
    ds_path = os.path.join(base, 'dataset.json')
    dataset = _load(ds_path) if os.path.exists(ds_path) else []
    covered = _covered_ids(circuit, root)
    covered.update(r['race_id'] for r in dataset)
    report = {}
    appended = []
    for date in dates:
        index = _pack_index(root, circuit, date)
        materials = os.path.join(root, 'rewrite', 'data',
                                 'nk_forward', date, circuit)
        uncovered = [rid for rid in sorted(index)
                     if rid not in covered]
        if not index:
            continue
        if not uncovered:
            report[date] = {'status': 'already-settled'}
            continue
        if not os.path.isdir(materials):
            report[date] = {'status': 'gap-no-materials',
                            'races': uncovered}
            continue
        with tempfile.TemporaryDirectory() as tmp:
            packs_dir = _merged_packs_dir(index, circuit, tmp)
            build, records, stats = _build_records(
                circuit, date, root, packs_dir)
            if circuit == 'nar':
                _fix_nar_feat(build, records, index, root, date)
        outcome = {'status': 'settled', 'built': len(records),
                   'appended': [], 'no_result': [],
                   'unjoined': [], 'winner_not_in_field': []}
        built_ids = set()
        for record in records:
            rid = record['race_id']
            built_ids.add(rid)
            if rid in covered:
                continue
            srcs = index.get(rid) or {}
            result = None
            for source in ('api', 'rd'):
                if srcs.get(source):
                    result = pack_result(_load(srcs[source]))
                    if result is not None:
                        break
            if result is None:
                outcome['no_result'].append(rid)
                continue
            winner, top3 = result
            if winner not in record['field']:
                outcome['winner_not_in_field'].append(rid)
                continue
            if not _joined(record):
                outcome['unjoined'].append(rid)
                continue
            appended.append(_normalize(record, winner, top3))
            covered.add(rid)
            outcome['appended'].append(rid)
        for rid in uncovered:
            if rid not in built_ids and rid not in outcome['no_result']:
                outcome['no_result'].append(rid)
        outcome['appended'] = sorted(outcome['appended'])
        for key in ('no_result', 'unjoined', 'winner_not_in_field'):
            outcome[key] = sorted(outcome[key])
        report[date] = outcome
    if appended and not dry_run:
        dataset.extend(sorted(
            appended, key=lambda r: (r['date'], r['race_id'])))
        with open(ds_path, 'w') as f:
            f.write(json.dumps(dataset, ensure_ascii=False))
    return report, len(appended)


def candidate_dates(root, today):
    dates = set()
    fwd = os.path.join(root, 'rewrite', 'data', 'nk_forward')
    if os.path.isdir(fwd):
        dates.update(d for d in os.listdir(fwd)
                     if len(d) == 10 and d[4] == '-')
    api_dir = os.path.join(root, 'arvexq', 'ui', 'static',
                           'api-static', 'race')
    for path in glob.glob(os.path.join(api_dir, '*-*.json')):
        parts = os.path.basename(path)[:-5].split('-')
        if len(parts) >= 5:
            dates.add('-'.join(parts[1:4]))
    return sorted(d for d in dates if d < today)


def _dataset_max_date(circuit, root):
    path = os.path.join(root, 'rewrite', 'data',
                        f'oddsfree_{circuit}', 'dataset.json')
    if not os.path.exists(path):
        return '0000-00-00'
    return max((r.get('date', '') for r in _load(path)),
               default='0000-00-00')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', action='append',
                    help='settle only this date (repeatable); '
                         'default: every unsettled date from each '
                         'pool\'s newest settled date on, before today')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--root', default=ROOT)
    args = ap.parse_args()
    root = args.root
    today = datetime.now(ZoneInfo('Asia/Tokyo')).strftime('%Y-%m-%d')
    run = {'runDate': today, 'circuits': {}}
    anomalies = False
    for circuit in CIRCUITS:
        if args.date:
            dates = args.date
        else:
            # The settle lane owns the frontier from the pool's
            # newest settled date on (the frozen accumulation's
            # business before that is history, not a gap).
            floor = _dataset_max_date(circuit, root)
            dates = [d for d in candidate_dates(root, today)
                     if d >= floor]
        report, n_appended = settle_circuit(
            circuit, dates, root, dry_run=args.dry_run)
        run['circuits'][circuit] = report
        for outcome in report.values():
            if outcome.get('status') != 'already-settled' \
                    or outcome.get('no_result') \
                    or outcome.get('unjoined') \
                    or outcome.get('winner_not_in_field'):
                anomalies = True
        print(f'oddsfree-settle {circuit}: appended {n_appended} '
              f'records over {len(report)} dates')
    if anomalies and not args.dry_run:
        log_dir = os.path.join(root, 'rewrite', 'data',
                               'oddsfree_settle', 'runs')
        os.makedirs(log_dir, exist_ok=True)
        with open(os.path.join(log_dir, today + '.json'), 'w') as f:
            f.write(json.dumps(run, ensure_ascii=False, indent=1))
        print(f'oddsfree-settle: run log -> '
              f'rewrite/data/oddsfree_settle/runs/{today}.json')
    print(json.dumps(run, ensure_ascii=False))


if __name__ == '__main__':
    main()
