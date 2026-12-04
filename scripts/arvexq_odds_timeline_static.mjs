// ARVEXQ odds-timeline static generator (2026-12-04, user order:
// put the odds movement on the app's race screen).
//
// Display-side derivative of the research captures. Reads the
// research-only snapshots
//   rewrite/data/research/odds_bands/<date>.jsonl   (win odds at the
//     30/10/5/2-minute pre-race bands)
//   rewrite/data/research/combo_odds/<date>.jsonl   (morning
//     checkpoints 08:00/09:00/12:00 + the same bands; every row also
//     carries that moment's win odds and win popularity)
// and republishes them as one small time-series JSON per race:
//   arvexq/ui/static/api-static/odds-timeline/<race_id>.json
//   arvexq/ui/static/api-static/odds-timeline/index.json
// build_static.py copies the api-static tree wholesale into the Pages
// dist, so the app (arvexq/ui/static/app.js, #/o/<raceId>) reads these
// files with no server-side code.
//
// This is a display of recorded market prices only. The prediction
// engine never reads these files (oddsfree policy); the research
// JSONL remains the record of truth and keeps fields this derivative
// drops (place odds, quinella/trifecta maps).
//
// Point labels are honest about what a point is: a band point is
// labelled by its nominal band (the recorded minsToOff shows the
// actual distance), a checkpoint point by the JST clock time it was
// actually captured (a late "manual" checkpoint is never relabelled
// as the 09:00 slot).
import {readFile, writeFile, mkdir, readdir, unlink} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';

export const TIMELINE_VERSION = 'arvexq-odds-timeline-v1';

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

function hhmm(iso) {
  const m = /T(\d{2}:\d{2})/.exec(String(iso || ''));
  return m ? m[1] : '';
}

function numMap(raw) {
  if (!raw || typeof raw !== 'object') return {};
  const out = {};
  for (const [k, v] of Object.entries(raw)) {
    const n = Number(v);
    if (Number.isFinite(n) && n > 0) out[String(k)] = n;
  }
  return out;
}

export function pointFromBandRow(row) {
  if (!row || !row.race || !row.capturedAt) return null;
  const win = numMap(row.win);
  if (!Object.keys(win).length) return null;
  return {
    at: String(row.capturedAt),
    label: `発走${row.band}分前`,
    minsToOff: typeof row.minsToOff === 'number' ? row.minsToOff : null,
    win,
    popularity: numMap(row.popularity),
    scratched: Array.isArray(row.scratched) ? row.scratched.map(Number) : [],
  };
}

export function pointFromComboRow(row) {
  if (!row || !row.race || !row.capturedAt) return null;
  const win = numMap(row.win);
  if (!Object.keys(win).length) return null;
  const label = row.kind === 'checkpoint'
    ? `朝${hhmm(row.capturedAt)}`
    : `発走${row.label}分前`;
  return {
    at: String(row.capturedAt),
    label,
    minsToOff: typeof row.minsToOff === 'number' ? row.minsToOff : null,
    win,
    popularity: numMap(row.winPopularity),
    scratched: [],
  };
}

// Merge the points of one race: chronological, with near-identical
// duplicates (the same band captured by both capture jobs within two
// minutes) collapsed to the first point seen.
export function mergePoints(points) {
  const sorted = [...points].sort((a, b) => String(a.at).localeCompare(String(b.at)));
  const out = [];
  for (const p of sorted) {
    const prev = out[out.length - 1];
    if (prev && prev.label === p.label) {
      const dt = Math.abs(new Date(p.at).getTime() - new Date(prev.at).getTime());
      if (Number.isFinite(dt) && dt <= 120000) continue;
    }
    out.push(p);
  }
  return out;
}

export function buildTimeline(raceId, meta, points) {
  const merged = mergePoints(points);
  if (!merged.length) return null;
  return {
    version: TIMELINE_VERSION,
    raceId,
    date: meta.date || null,
    circuit: meta.circuit || null,
    track: meta.track || null,
    raceNumber: meta.raceNumber ?? null,
    postTime: meta.postTime || null,
    updatedAt: merged[merged.length - 1].at,
    points: merged,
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

async function writeIfChanged(file, body) {
  const text = JSON.stringify(body, null, 1) + '\n';
  try {
    const old = await readFile(file, 'utf8');
    if (old === text) return false;
  } catch { /* absent: write */ }
  await writeFile(file, text);
  return true;
}

async function listDates(dir) {
  try {
    const names = await readdir(dir);
    return names.filter((n) => /^\d{4}-\d{2}-\d{2}\.jsonl$/.test(n))
      .map((n) => n.slice(0, 10)).sort();
  } catch {
    return [];
  }
}

export async function runGeneration({researchDir, outDir, dates = null, retainDays = 3}) {
  const bandsDir = path.join(researchDir, 'odds_bands');
  const comboDir = path.join(researchDir, 'combo_odds');
  let wanted = dates;
  if (!wanted || !wanted.length) {
    const all = new Set([...(await listDates(bandsDir)), ...(await listDates(comboDir))]);
    const today = jstToday();
    const cutoff = shiftDate(today, -(retainDays - 1));
    wanted = [...all].filter((d) => d >= cutoff && d <= today).sort();
  }
  await mkdir(outDir, {recursive: true});
  const byRace = new Map();
  const addPoint = (row, point) => {
    if (!point) return;
    let slot = byRace.get(row.race);
    if (!slot) {
      slot = {
        meta: {
          date: row.date, circuit: row.circuit, track: row.track,
          raceNumber: row.raceNumber, postTime: row.postTime || null,
        },
        points: [],
      };
      byRace.set(row.race, slot);
    }
    if (!slot.meta.postTime && row.postTime) slot.meta.postTime = row.postTime;
    slot.points.push(point);
  };
  for (const date of wanted) {
    for (const row of await readJsonl(path.join(bandsDir, `${date}.jsonl`))) {
      addPoint(row, pointFromBandRow(row));
    }
    for (const row of await readJsonl(path.join(comboDir, `${date}.jsonl`))) {
      addPoint(row, pointFromComboRow(row));
    }
  }
  let written = 0, races = 0;
  const index = {version: TIMELINE_VERSION, generatedAt: new Date().toISOString(), races: {}};
  for (const [raceId, slot] of byRace) {
    const body = buildTimeline(raceId, slot.meta, slot.points);
    if (!body) continue;
    races += 1;
    index.races[raceId] = body.updatedAt;
    if (await writeIfChanged(path.join(outDir, `${raceId}.json`), body)) written += 1;
  }
  // Prune timeline files whose race date fell out of the window, so
  // the committed tree cannot grow without bound (same policy as the
  // live-odds static feed).
  let pruned = 0;
  if (wanted.length) {
    const cutoff = shiftDate([...wanted].sort().pop(), -(retainDays - 1));
    for (const name of await readdir(outDir)) {
      const m = /-(\d{4}-\d{2}-\d{2})-/.exec(name);
      if (m && m[1] < cutoff && name.endsWith('.json')) {
        await unlink(path.join(outDir, name));
        pruned += 1;
      }
    }
  }
  if (races) {
    if (await writeIfChanged(path.join(outDir, 'index.json'), index)) written += 1;
  }
  return {dates: wanted, races, written, pruned};
}

async function main() {
  const argv = process.argv.slice(2);
  const args = {researchDir: 'rewrite/data/research', outDir: 'arvexq/ui/static/api-static/odds-timeline', dates: [], retainDays: 3};
  for (let i = 0; i < argv.length; i += 1) {
    const key = argv[i];
    if (key === '--research-dir') args.researchDir = argv[++i];
    else if (key === '--out-dir') args.outDir = argv[++i];
    else if (key === '--date') args.dates.push(argv[++i]);
    else if (key === '--retain-days') args.retainDays = Number(argv[++i]) || 3;
    else throw new Error(`unknown argument: ${key}`);
  }
  const result = await runGeneration(args);
  console.log(`ODDS_TIMELINE dates=${result.dates.join(',') || '-'} races=${result.races} written=${result.written} pruned=${result.pruned}`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => {
    console.error(error && error.stack ? error.stack : error);
    process.exit(1);
  });
}
