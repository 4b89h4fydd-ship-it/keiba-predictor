#!/usr/bin/env python3
"""One-off migration: stamp feat into the odds-free NAR research
backfill from the results archive (2026-12-06).

Why: the backfill (rewrite/data/research/backfill/nar/*.json,
4,165 records) is half of the lane's training pool, but every
record's feat was empty — the rotation / venue / jockey / trainer
features (oddsfree_nar.nar_feat_raw) were missing for the whole
backfill while the accumulated dataset.json records carried them,
so the model could barely learn from that material (train/serve
skew). The day-record builder has always written rot / venue from
the packs for new records, and since 2026-12-06 it also writes the
jockey / trainer career cells from this same archive
(arvexq/prediction/career_form.py); this script repairs the
historical records to match.

Semantics (walk-forward, identical to the builder / career_form):
  * a race's feat is computed from archive races dated strictly
    before the race date (day granularity — same-day results are
    never used);
  * rot_days / venue_starts / venue_wins / venue_top3 /
    venue_avgfinpct from the horse's own archive history (venue =
    the race's track; avgfinpct divides by the finisher count);
  * jock_starts / jock_top3 and trainer_starts / trainer_wins are
    the rider's / trainer's cumulative totals; trainer series are
    keyed by the bare name (the archive spells trainers with an
    affiliation prefix, "大井 小野寺晋");
  * horse identity inside the archive is by name — two different
    horses sharing a name share a history (the known caveat, same
    as jockey_form's debut detection);
  * ban'ei rows (unresolved venue codes, no track) never enter the
    state, and runners with no recorded finish contribute nothing.

Runners the archive cannot cover keep their (empty) feat: races
whose date has no archive file at all (2026-08-02..08-13 — the
archive simply has no files for those twelve days) and runners
with no recorded finish (scratched / excluded). The run reports
exactly how many of each.

Usage:
  python3 scripts/arvexq_backfill_feat_migrate.py [--dry-run]
      [--archive-dir rewrite/data/research/results]
      [--backfill-dir rewrite/data/research/backfill/nar]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
from datetime import date

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _parse(s):
    y, m, d = s.split('-')
    return date(int(y), int(m), int(d))


def _bare_trainer(name):
    parts = str(name or '').split()
    return parts[-1] if parts else None


def reconstruct(archive_dir):
    """{(race_id, horse_number): feat} built walk-forward."""
    last_date = {}          # horse name -> date
    venue = {}              # horse name -> track -> [n, wins, top3, sum]
    jock = {}               # jockey -> [starts, top3]
    trainer = {}            # bare trainer name -> [starts, wins]
    out = {}
    for path in sorted(glob.glob(os.path.join(archive_dir, '*.json'))):
        with open(path, encoding='utf-8') as fh:
            day = json.load(fh)
        d = _parse(day['date'])
        races = [(rid, race) for rid, race in day['races'].items()
                 if not rid.startswith('ban') and 'code' not in rid
                 and race.get('track')]
        for rid, race in races:
            track = race.get('track')
            fins = [f for f in race['finishers']
                    if f.get('finish', 0) >= 1]
            for f in fins:
                name = f['name']
                feat = {}
                if name in last_date:
                    feat['rot_days'] = (d - last_date[name]).days
                v = venue.get(name, {}).get(track)
                if v:
                    feat['venue_starts'] = v[0]
                    feat['venue_wins'] = v[1]
                    feat['venue_top3'] = v[2]
                    feat['venue_avgfinpct'] = v[3] / v[0]
                j = jock.get(f.get('jockey')) if f.get('jockey') \
                    else None
                if j and j[0] > 0:
                    feat['jock_starts'] = j[0]
                    feat['jock_top3'] = j[1]
                t = trainer.get(_bare_trainer(f.get('trainer')))
                if t and t[0] > 0:
                    feat['trainer_starts'] = t[0]
                    feat['trainer_wins'] = t[1]
                out[(rid, f['horseNumber'])] = feat
        for rid, race in races:
            track = race.get('track')
            fins = [f for f in race['finishers']
                    if f.get('finish', 0) >= 1]
            fsize = len(fins) or 12
            for f in fins:
                name = f['name']
                last_date[name] = d
                vv = venue.setdefault(name, {}).setdefault(
                    track, [0, 0, 0, 0.0])
                vv[0] += 1
                vv[1] += 1 if f['finish'] == 1 else 0
                vv[2] += 1 if f['finish'] <= 3 else 0
                vv[3] += f['finish'] / fsize
                if f.get('jockey'):
                    j = jock.setdefault(f['jockey'], [0, 0])
                    j[0] += 1
                    j[1] += 1 if f['finish'] <= 3 else 0
                bt = _bare_trainer(f.get('trainer'))
                if bt:
                    t = trainer.setdefault(bt, [0, 0])
                    t[0] += 1
                    t[1] += 1 if f['finish'] == 1 else 0
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--archive-dir', default=os.path.join(
        _REPO_ROOT, 'rewrite', 'data', 'research', 'results'))
    ap.add_argument('--backfill-dir', default=os.path.join(
        _REPO_ROOT, 'rewrite', 'data', 'research', 'backfill', 'nar'))
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    recon = reconstruct(args.archive_dir)
    stats = {'files': 0, 'records': 0, 'horses': 0, 'filled': 0,
             'recon_empty': 0, 'no_recon_row': 0}
    for path in sorted(glob.glob(os.path.join(args.backfill_dir,
                                              '*.json'))):
        with open(path, encoding='utf-8') as fh:
            records = json.load(fh)
        stats['files'] += 1
        for r in records:
            stats['records'] += 1
            feat = r.get('feat') or {}
            for n in r['field']:
                stats['horses'] += 1
                f = recon.get((r['race_id'], n))
                if f is None:
                    stats['no_recon_row'] += 1
                elif f:
                    feat[str(n)] = f
                    stats['filled'] += 1
                else:
                    stats['recon_empty'] += 1
            r['feat'] = feat
        if not args.dry_run:
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(records, fh, ensure_ascii=False)
    print('backfill feat migration:', stats,
          '(dry-run)' if args.dry_run else '')


if __name__ == '__main__':
    main()
