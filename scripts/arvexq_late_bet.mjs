// ARVEXQ late bet (直前版) generator (2026-12-04, user order:
// "買い目は10分前にオッズの推移と照らし合わせたやつを出して").
//
// The morning plan (preRaceBet in the race pack) is fixed before the
// market opens and never changes.  This generator builds a second,
// "late" version of the same plan once the race's 10-minute band has
// been recorded, by checking the morning plan against the recorded
// odds movement (the same bands the app's オッズ推移 page shows):
//
//   1. A horse carrying the 買い badge (the app's definition, applied
//      to the points up to the 10-minute band: popularity up two or
//      more places, or win odds shortened by a quarter or more,
//      between the first recorded point and the 10-minute band) whose
//      mark is ▲ or lower — or which has no mark — is added as a
//      wide partner.  Additions are the ONLY change the late version
//      ever makes, and they are capped (MAX_ADDED_WIDE_POINTS).
//   2. If the axis (◎) has drifted badly by the 10-minute band, the
//      late version only warns "軸が売られています" — the plan
//      itself is NOT changed (no partner is removed, no axis is
//      swapped, no first-place-fixed structure is dropped).
//   3. If neither applies, the late version is the morning plan
//      unchanged, and says so.
//
// Why additions only (2026-12-04, user decision after Kasamatsu 5R):
// in that race the heavily drifted ▲7 finished 3rd while the firm ◎3
// and the badged ○8 both missed the frame — removal-type changes
// (dropping partners, cancelling structures) backfire exactly in
// that shape.  The late version is therefore a reference version
// (参考版): it may add, it may warn, it never takes away.  Whether
// the additions actually help is judged from the nightly ledger
// over several weeks, not assumed.
//
// The basis is the 10-minute band ONLY: points after it (5/2-minute
// bands) never enter the judgement, so the output is stable once
// generated and can be scored honestly against the morning plan.
// The drift threshold is +30%: the +50% guide figure was calibrated
// on first-to-final movement (e.g. Sonoda 1R on 2026-12-04, where ◎
// went 2.4 -> 3.8 by the 2-minute band, +58%), while this version is
// decided at the 10-minute band, where that same drift already read
// +33%.  The actual first/band odds and the percentage are recorded
// in every output file, so the choice stays auditable and the
// nightly ledger can re-judge it later.
//
// Outputs (display derivatives, like the odds timeline):
//   arvexq/ui/static/api-static/late-bet/<race_id>.json (+ index)
//   rewrite/data/research/late_bet/<date>.jsonl  (one row per race:
//   morning items + late items + changes, so the night scoring can
//   score BOTH plans)
// Nothing here feeds the prediction engine or the X/note posts; the
// app's bets page is the only display surface.
import {readFile, writeFile, mkdir, readdir, unlink} from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {pointFromBandRow, pointFromComboRow, mergePoints} from './arvexq_odds_timeline_static.mjs';

export const LATE_BET_VERSION = 'arvexq-late-bet-v2';
export const BASIS_BAND_LABEL = '発走10分前';
export const DRIFT_THRESHOLD_PCT = 30;
// Cap on added wide points, so the late version stays the same
// scale as the morning plan it derives from.  When more horses
// qualify than the cap allows, the strongest recorded movement
// (largest odds shortening, then largest popularity gain) wins.
export const MAX_ADDED_WIDE_POINTS = 3;
const LOW_MARKS = new Set(['▲', '△', '☆']);

function jstToday() {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Tokyo', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(new Date());
  let y = '', m = '', d = '';
  for (const p of parts) {
    if (p.type === 'year') y = p.value;
    if (p.type === 'month') m = p.value;
    if (p.type === 'day') d = p.value;
  }
  return `${y}-${m}-${d}`;
}

function shiftDate(date, days) {
  const t = new Date(`${date}T00:00:00+09:00`);
  t.setDate(t.getDate() + days);
  return t.toISOString().slice(0, 10);
}

function fmtOdds(x) {
  return (Math.round(x * 10) / 10).toFixed(1);
}

// The marks exactly as the app reads them (marksByNumber in app.js:
// unifiedForecast.marks / markSymbol), with predictionMarks as a
// fallback for packs that only carry that shape.
export function marksOf(detail) {
  const map = {};
  const uf = (detail && detail.unifiedForecast) || {};
  if (Array.isArray(uf.marks)) {
    for (const m of uf.marks) {
      if (m && m.horseNumber != null && m.markSymbol) map[Number(m.horseNumber)] = String(m.markSymbol);
    }
  }
  if (!Object.keys(map).length && Array.isArray(detail && detail.predictionMarks)) {
    for (const m of detail.predictionMarks) {
      if (m && m.horseNumber != null && m.mark) map[Number(m.horseNumber)] = String(m.mark);
    }
  }
  return map;
}

// The app's buy-badge rule (oddsTrendBuyReasons in app.js), applied
// to an arbitrary point list: seen = the horse's recorded win odds
// across the points, ranks from the first and last points.
export function buyBadge(seen, rankFirst, rankLast) {
  if (!seen || seen.length < 2) return null;
  const reasons = [];
  if (rankFirst != null && rankLast != null && rankFirst - rankLast >= 2) {
    reasons.push(`人気 ${rankFirst}→${rankLast}`);
  }
  const firstOdds = seen[0];
  const lastOdds = seen[seen.length - 1];
  if (firstOdds > 0 && lastOdds <= firstOdds * 0.75) {
    reasons.push(`オッズ ${fmtOdds(firstOdds)}→${fmtOdds(lastOdds)}`);
  }
  return reasons.length ? reasons : null;
}

function clone(x) {
  return JSON.parse(JSON.stringify(x));
}

// Build the late version for one race.  `points` are the race's
// merged timeline points (all bands); the judgement truncates them
// at the 10-minute band.  Returns null when the race has no fixed
// morning plan or no 10-minute band yet.
export function buildLateBet(detail, points) {
  const plan = (detail && detail.preRaceBet) || {};
  const morningItems = Array.isArray(plan.items) ? plan.items : [];
  if (!morningItems.length) return null;
  const marks = marksOf(detail);
  const axisEntry = Object.entries(marks).find(([, s]) => s === '◎');
  if (!axisEntry) return null;
  const axis = Number(axisEntry[0]);

  const bandIdx = (() => {
    let idx = -1;
    (points || []).forEach((p, i) => { if (p && p.label === BASIS_BAND_LABEL) idx = i; });
    return idx;
  })();
  if (bandIdx < 0) return null;
  const basis = points.slice(0, bandIdx + 1);
  const first = basis[0];
  const last = basis[basis.length - 1];
  const scratched = new Set((Array.isArray(last.scratched) ? last.scratched : []).map(Number));

  // Badges at the 10-minute band, with the strength of the recorded
  // movement kept alongside (the additions cap spends its points on
  // the strongest signals first).
  const badges = {};
  const horseNums = new Set([
    ...Object.keys(first.win || {}), ...Object.keys(last.win || {}),
  ].map(Number));
  for (const n of horseNums) {
    if (scratched.has(n)) continue;
    const key = String(n);
    const seen = basis.map((p) => Number((p.win || {})[key]))
      .filter((v) => Number.isFinite(v) && v > 0);
    const rankFirst = Number((first.popularity || {})[key]);
    const rankLast = Number((last.popularity || {})[key]);
    const rf = Number.isFinite(rankFirst) && rankFirst > 0 ? rankFirst : null;
    const rl = Number.isFinite(rankLast) && rankLast > 0 ? rankLast : null;
    const reasons = buyBadge(seen, rf, rl);
    if (reasons) {
      badges[key] = {
        mark: marks[n] || null,
        reasons,
        oddsRatio: seen.length >= 2 ? Math.round((seen[seen.length - 1] / seen[0]) * 1000) / 1000 : null,
        popularityGain: rf != null && rl != null ? rf - rl : 0,
      };
    }
  }

  // Axis drift, first recorded point -> 10-minute band.
  const axisFirst = Number((first.win || {})[String(axis)]);
  const axisLast = Number((last.win || {})[String(axis)]);
  let driftPct = null;
  if (Number.isFinite(axisFirst) && axisFirst > 0 && Number.isFinite(axisLast) && axisLast > 0) {
    driftPct = (axisLast - axisFirst) / axisFirst * 100;
  }
  const axisWarning = driftPct != null && driftPct >= DRIFT_THRESHOLD_PCT;

  const items = clone(morningItems);
  const changes = [];
  const warnings = [];

  // Rule 2: axis sold off -> warning only.  The plan is never
  // reduced: no partner removed, no structure dropped (see the
  // header note on Kasamatsu 5R, 2026-12-04).
  if (axisWarning) {
    warnings.push(`軸の◎${axis}番が直前に売られています（オッズ ${fmtOdds(axisFirst)}→${fmtOdds(axisLast)}、+${Math.round(driftPct)}%）。買い目は変えていません`);
  }

  // Rule 1 (the only change ever made): badged low-mark / unmarked
  // horses join the wide partners, capped at MAX_ADDED_WIDE_POINTS
  // added points, strongest recorded movement first.
  const addCandidates = Object.keys(badges).map(Number)
    .filter((n) => n !== axis && (badges[String(n)].mark == null || LOW_MARKS.has(badges[String(n)].mark)))
    .sort((a, b) => {
      const ba = badges[String(a)];
      const bb = badges[String(b)];
      const ra = ba.oddsRatio == null ? 1 : ba.oddsRatio;
      const rb = bb.oddsRatio == null ? 1 : bb.oddsRatio;
      if (ra !== rb) return ra - rb;
      if (ba.popularityGain !== bb.popularityGain) return bb.popularityGain - ba.popularityGain;
      return a - b;
    });
  if (addCandidates.length) {
    let wide = items.find((it) => it.kind === 'ワイド');
    const partners = new Set();
    if (wide) {
      for (const c of (Array.isArray(wide.combos) ? wide.combos : [])) {
        for (const n of c) if (Number(n) !== axis) partners.add(Number(n));
      }
    }
    const freshAll = addCandidates.filter((n) => !partners.has(n));
    const fresh = freshAll.slice(0, MAX_ADDED_WIDE_POINTS);
    const capped = freshAll.slice(MAX_ADDED_WIDE_POINTS);
    if (fresh.length) {
      if (!wide) {
        wide = {
          kind: 'ワイド',
          combos: [],
          points: 0,
          reason: '直前版で追加したワイド（発走10分前のオッズ推移で買われていた馬を相手に）',
        };
        const placeIdx = items.findIndex((it) => it.kind === '複勝');
        items.splice(placeIdx >= 0 ? placeIdx + 1 : 0, 0, wide);
      }
      for (const n of fresh) {
        wide.combos.push([axis, n]);
        const b = badges[String(n)];
        changes.push({
          type: 'add-wide-partner',
          horse: n,
          mark: b.mark,
          text: `ワイドの相手に${n}番${b.mark ? `（${b.mark}）` : '（無印）'}を追加 — 発走10分前にかけて買われています（${b.reasons.join('・')}）`,
        });
      }
      wide.combos.sort((a, b) => Number(a[1]) - Number(b[1]));
      wide.points = wide.combos.length;
      wide.addedPartners = [...fresh].sort((a, b) => a - b);
    }
    if (capped.length) {
      changes.push({
        type: 'add-cap-note',
        horses: capped,
        text: `追加は上限${MAX_ADDED_WIDE_POINTS}点までとしたため、${capped.map((n) => `${n}番`).join('・')}は追加していません（買いバッジは付いていました）`,
      });
    }
  }

  return {
    version: LATE_BET_VERSION,
    raceId: detail.id || plan.raceId || null,
    date: detail.date || null,
    track: detail.track || null,
    raceNumber: detail.raceNumber ?? null,
    postTime: detail.startTime || detail.scheduledStartTime || null,
    // Deterministic stamp (the band's capture time) so repeated runs
    // over the same data produce identical files.
    generatedAt: last.at,
    basis: {bandLabel: BASIS_BAND_LABEL, bandAt: last.at, firstAt: first.at},
    badges,
    axis: {
      horse: axis,
      firstOdds: Number.isFinite(axisFirst) ? axisFirst : null,
      bandOdds: Number.isFinite(axisLast) ? axisLast : null,
      driftPct: driftPct == null ? null : Math.round(driftPct * 10) / 10,
      driftThresholdPct: DRIFT_THRESHOLD_PCT,
      warning: axisWarning,
    },
    morning: {decision: plan.decision || null, items: morningItems},
    late: {
      items,
      changes,
      warnings,
      unchanged: changes.length === 0,
    },
  };
}

async function readJsonl(file) {
  try {
    const text = await readFile(file, 'utf8');
    const rows = [];
    for (const line of text.split('\n')) {
      const t = line.trim();
      if (!t) continue;
      try { rows.push(JSON.parse(t)); } catch { /* skip a torn line */ }
    }
    return rows;
  } catch {
    return [];
  }
}

async function writeIfChanged(file, text) {
  try {
    const old = await readFile(file, 'utf8');
    if (old === text) return false;
  } catch { /* absent: write */ }
  await writeFile(file, text);
  return true;
}

export async function runGeneration({researchDir, packsDir, outDir, ledgerDir, date}) {
  const bandsDir = path.join(researchDir, 'odds_bands');
  const comboDir = path.join(researchDir, 'combo_odds');
  const byRace = new Map();
  const addPoint = (row, point) => {
    if (!point) return;
    let slot = byRace.get(row.race);
    if (!slot) { slot = []; byRace.set(row.race, slot); }
    slot.push(point);
  };
  for (const row of await readJsonl(path.join(bandsDir, `${date}.jsonl`))) {
    addPoint(row, pointFromBandRow(row));
  }
  for (const row of await readJsonl(path.join(comboDir, `${date}.jsonl`))) {
    addPoint(row, pointFromComboRow(row));
  }
  await mkdir(outDir, {recursive: true});
  await mkdir(ledgerDir, {recursive: true});
  let generated = 0;
  let written = 0;
  const index = {version: LATE_BET_VERSION, date, races: {}};
  const ledgerRows = [];
  for (const raceId of [...byRace.keys()].sort()) {
    const points = mergePoints(byRace.get(raceId));
    let pack;
    try {
      pack = JSON.parse(await readFile(path.join(packsDir, `${raceId}.json`), 'utf8'));
    } catch { continue; }
    const detail = (pack && pack.detail) || {};
    if (detail.date && detail.date !== date) continue;
    const body = buildLateBet(detail, points);
    if (!body) continue;
    generated += 1;
    index.races[raceId] = body.basis.bandAt;
    if (await writeIfChanged(path.join(outDir, `${raceId}.json`), JSON.stringify(body, null, 1) + '\n')) {
      written += 1;
    }
    ledgerRows.push({
      raceId: body.raceId,
      date: body.date,
      track: body.track,
      raceNumber: body.raceNumber,
      postTime: body.postTime,
      basis: body.basis,
      badges: body.badges,
      axis: body.axis,
      morning: body.morning,
      late: body.late,
    });
  }
  // The day ledger is rewritten whole each run (one row per race
  // with a late version) so the night scoring always sees the same
  // record the app displayed.
  const ledgerText = ledgerRows.map((r) => JSON.stringify(r)).join('\n') + (ledgerRows.length ? '\n' : '');
  const ledgerChanged = await writeIfChanged(path.join(ledgerDir, `${date}.jsonl`), ledgerText);
  if (generated) {
    if (await writeIfChanged(path.join(outDir, 'index.json'), JSON.stringify(index, null, 1) + '\n')) {
      written += 1;
    }
  }
  // Prune late-bet files older than the retain window (same policy
  // as the odds timeline: 3 days).
  let pruned = 0;
  const cutoff = shiftDate(date, -2);
  for (const name of await readdir(outDir)) {
    const m = /-(\d{4}-\d{2}-\d{2})-/.exec(name);
    if (m && m[1] < cutoff && name.endsWith('.json')) {
      await unlink(path.join(outDir, name));
      pruned += 1;
    }
  }
  return {date, generated, written, ledgerChanged, pruned};
}

async function main() {
  const argv = process.argv.slice(2);
  const args = {
    researchDir: 'rewrite/data/research',
    packsDir: 'arvexq/ui/static/api-static/race',
    outDir: 'arvexq/ui/static/api-static/late-bet',
    ledgerDir: 'rewrite/data/research/late_bet',
    date: jstToday(),
  };
  for (let i = 0; i < argv.length; i += 1) {
    const key = argv[i];
    if (key === '--research-dir') args.researchDir = argv[++i];
    else if (key === '--packs-dir') args.packsDir = argv[++i];
    else if (key === '--out-dir') args.outDir = argv[++i];
    else if (key === '--ledger-dir') args.ledgerDir = argv[++i];
    else if (key === '--date') args.date = argv[++i];
    else throw new Error(`unknown argument: ${key}`);
  }
  const result = await runGeneration(args);
  console.log(`LATE_BET date=${result.date} generated=${result.generated} written=${result.written} ledgerChanged=${result.ledgerChanged} pruned=${result.pruned}`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => {
    console.error(error && error.stack ? error.stack : error);
    process.exit(1);
  });
}
