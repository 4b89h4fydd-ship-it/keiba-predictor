// ARVEXQ research combo-odds capture (2026-12-04, extension).
//
// Research-only: quinella （馬連） and trifecta （三連単） odds snapshots,
// taken at the morning checkpoints (08:00 / 09:00 / 12:00 JST) and at
// the same pre-race bands as the win-odds capture (30/10/5/2 min).
// The idea, from a shared external study: money entering combination
// pools can move before it shows in the win odds, and a morning
// checkpoint can catch that. Every row also embeds the win odds and
// win popularity ranking at the same moment, so "backed in the combos
// relative to win popularity" can be recomputed later.
//
//   rewrite/data/research/combo_odds/<date>.jsonl
//   row: {version, race, date, circuit, track, raceNumber,
//         netkeibaRaceId, kind: "checkpoint"|"band",
//         label: "0800"|"0900"|"1200"|"manual"|30|10|5|2,
//         capturedAt, minsToOff, win, winPopularity,
//         umaren: {"1-2": odds, ...} | null,
//         sanrentan: {"1-2-3": odds, ...} | null,
//         sanrentanTotal, sanrentanStored, sanrentanMaxOdds}
//
// Volume control: quinella is stored in full (<=153 combos). Trifecta
// is trimmed to the liquid end — every combo with odds <= 300 plus at
// least the 150 shortest, hard cap 400 — and the row records how many
// combos existed in total, so the truncation is explicit, never silent.
//
// Sources: JRA via the netkeiba odds API (type 3 = quinella,
// type 7 = trifecta), the same host the verified live-odds fetcher
// uses. NAR via the official keiba.go.jp odds pages per bet type
// (page names in NAR_BET_PAGES, confirmed against the live site).
// Never used by the prediction engine.
import {readFile, appendFile, mkdir} from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {sourceOdds} from '../workers/live_odds.mjs';

const SANRENTAN_ODDS_CEILING = 300;
const SANRENTAN_MIN_KEEP = 150;
const SANRENTAN_HARD_CAP = 400;

export function trimSanrentan(all) {
  const entries = Object.entries(all).sort((a, b) => a[1] - b[1]);
  const kept = {};
  for (const [combo, odds] of entries) {
    if (Object.keys(kept).length >= SANRENTAN_HARD_CAP) break;
    if (odds <= SANRENTAN_ODDS_CEILING || Object.keys(kept).length < SANRENTAN_MIN_KEEP) {
      kept[combo] = odds;
    } else break;
  }
  const keptOdds = Object.values(kept);
  return {
    map: kept,
    total: entries.length,
    stored: keptOdds.length,
    maxOdds: keptOdds.length ? Math.max(...keptOdds) : null,
  };
}

function comboKey(raw, parts) {
  const seg = [];
  for (let i = 0; i < parts; i += 1) {
    seg.push(String(Number(raw.slice(i * 2, i * 2 + 2))));
  }
  return seg.join('-');
}

// Parse one netkeiba JRA odds API response body for combination keys
// of the given digit length (4 = quinella, 6 = trifecta). Defensive:
// scan every odds bucket, accept only well-formed numeric odds.
export function parseJraCombos(body, digits) {
  const out = {};
  const buckets = body && body.data && body.data.odds;
  if (!buckets || typeof buckets !== 'object') return out;
  for (const values of Object.values(buckets)) {
    if (!values || typeof values !== 'object') continue;
    for (const [key, value] of Object.entries(values)) {
      if (!new RegExp(`^\\d{${digits}}$`).test(key) || !Array.isArray(value)) continue;
      const odds = Number(value[0]);
      if (odds > 0) out[comboKey(key, digits / 2)] = odds;
    }
  }
  return out;
}

async function jraCombo(source, type, digits, fetcher) {
  const url = 'https://race.netkeiba.com/api/api_get_jra_odds.html?' + new URLSearchParams({
    pid: 'api_get_jra_odds', race_id: source.netkeibaRaceId, type: String(type),
    sort: 'odds', compress: '0', output: 'json', action: 'init'});
  const res = await fetcher(url, {headers: {'User-Agent': 'Mozilla/5.0',
    'Accept-Language': 'ja-JP', Referer: 'https://race.netkeiba.com/'},
    signal: AbortSignal.timeout(6000)});
  if (!res.ok) throw new Error(`combo api http ${res.status}`);
  return parseJraCombos(await res.json(), digits);
}

// NAR official (keiba.go.jp) bet-type pages under TodayRaceInfo, same
// query parameters as OddsTanFuku. Names confirmed against the live
// site; a name that stops resolving simply yields no data (null).
const NAR_BET_PAGES = {
  umaren: 'OddsUmaRen2',
  sanrentan: 'OddsSanrentan2',
};

const NAR_CODES = {'帯広ば': '03', '帯広': '03', '盛岡': '10', '水沢': '11', '浦和': '18',
  '船橋': '19', '大井': '20', '川崎': '21', '金沢': '22', '笠松': '23', '名古屋': '24',
  '園田': '27', '姫路': '28', '高知': '31', '佐賀': '32', '門別': '36'};

// Extract combination odds from a keiba.go.jp odds table page: rows
// whose text carries a combo (a-b or a-b-c) followed by a decimal
// odds. Deliberately strict — a row must contain the combo and an
// odds-looking number after it, or it is skipped.
export function parseNarCombos(html, parts) {
  const text = (s) => String(s).replace(/<[^>]*>/g, ' ')
    .replace(/&nbsp;|&#160;/g, ' ').replace(/\s+/g, ' ').trim();
  const out = {};
  const comboRe = parts === 2
    ? /(\d{1,2})\s*[-－]\s*(\d{1,2})/ : /(\d{1,2})\s*[-－]\s*(\d{1,2})\s*[-－]\s*(\d{1,2})/;
  for (const match of html.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)) {
    const rowText = text(match[1]);
    const cm = comboRe.exec(rowText);
    if (!cm) continue;
    const rest = rowText.slice(cm.index + cm[0].length);
    const om = /(\d{1,4}\.\d)/.exec(rest);
    if (!om) continue;
    const odds = Number(om[1]);
    if (!(odds > 0)) continue;
    const combo = cm.slice(1, parts + 1).map((n) => String(Number(n))).join('-');
    if (!(combo in out)) out[combo] = odds;
  }
  return out;
}

async function narCombo(source, page, parts, fetcher) {
  const code = NAR_CODES[source.track];
  if (!code || !page) return null;
  const params = new URLSearchParams({k_babaCode: code,
    k_raceDate: source.date.replaceAll('-', '/'), k_raceNo: String(source.raceNumber)});
  const res = await fetcher(`https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/${page}?${params}`,
    {headers: {'User-Agent': 'Mozilla/5.0', 'Accept-Language': 'ja-JP',
      Referer: 'https://www.keiba.go.jp/'}, signal: AbortSignal.timeout(6000)});
  if (!res.ok) return null;
  const combos = parseNarCombos(await res.text(), parts);
  return Object.keys(combos).length ? combos : null;
}

// Fetch the combination payload for one race. Returns null when no
// combination market is available from the source right now.
export async function captureCombo(source, fetcher = fetch) {
  if (source.circuit === '中央' && /^\d{12}$/.test(source.netkeibaRaceId || '')) {
    const umaren = await jraCombo(source, 3, 4, fetcher);
    let san = null;
    try {
      san = trimSanrentan(await jraCombo(source, 7, 6, fetcher));
    } catch { /* trifecta is the optional half */ }
    if (!Object.keys(umaren).length && !(san && san.stored)) return null;
    return {umaren: Object.keys(umaren).length ? umaren : null,
      sanrentan: san && san.stored ? san.map : null,
      sanrentanTotal: san ? san.total : null,
      sanrentanStored: san ? san.stored : null,
      sanrentanMaxOdds: san ? san.maxOdds : null};
  }
  if (source.circuit === '地方') {
    const umaren = await narCombo(source, NAR_BET_PAGES.umaren, 2, fetcher);
    let san = null;
    const sanAll = await narCombo(source, NAR_BET_PAGES.sanrentan, 3, fetcher);
    if (sanAll) san = trimSanrentan(sanAll);
    if (!umaren && !(san && san.stored)) return null;
    return {umaren,
      sanrentan: san && san.stored ? san.map : null,
      sanrentanTotal: san ? san.total : null,
      sanrentanStored: san ? san.stored : null,
      sanrentanMaxOdds: san ? san.maxOdds : null};
  }
  return null;
}

// ---- shared helpers (kept local so this module stands alone) ----
function jstNow() {
  return new Date(Date.now() + 9 * 3600 * 1000);
}

function isoJst(d) {
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())}` +
    `T${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}+09:00`;
}

async function readJsonOrNull(file) {
  try {
    const value = JSON.parse(await readFile(file, 'utf8'));
    return value && typeof value === 'object' ? value : null;
  } catch {
    return null;
  }
}

async function loadPostTimes(date, dayFile) {
  const url = `https://4b89h4fydd-ship-it.github.io/keiba-predictor/api-static/day/${date}.json`;
  let day = null;
  try {
    const res = await fetch(url, {signal: AbortSignal.timeout(8000)});
    if (res.ok) day = await res.json();
  } catch { /* fall through */ }
  if (!day && dayFile) day = await readJsonOrNull(dayFile);
  const post = new Map();
  if (day && Array.isArray(day.races)) {
    for (const r of day.races) {
      const t = r.scheduledStartTime || r.startTime;
      if (r.id && /^\d{2}:\d{2}$/.test(t || '')) post.set(r.id, t);
    }
  }
  return post;
}

async function alreadyCaptured(outFile, kind, label) {
  const done = new Set();
  try {
    const text = await readFile(outFile, 'utf8');
    for (const line of text.split('\n')) {
      if (!line.trim()) continue;
      try {
        const row = JSON.parse(line);
        if (row.kind === kind && String(row.label) === String(label)) done.add(row.race);
      } catch { /* ignore partial line */ }
    }
  } catch { /* no file yet */ }
  return done;
}

// Build one combo row for a race (win context fetched fresh), or null.
export async function comboRow(source, postTime, kind, label, fetcher = fetch) {
  const body = await sourceOdds(source, fetcher);
  const win = {}, winPopularity = {};
  for (const row of body.odds || []) {
    if (row.scratched || row.win_odds == null) continue;
    win[String(row.horse_no)] = row.win_odds;
    if (row.popularity != null) winPopularity[String(row.horse_no)] = row.popularity;
  }
  if (!Object.keys(win).length) return null;
  const combo = await captureCombo(source, fetcher);
  if (!combo) return null;
  const now = jstNow();
  let minsToOff = null;
  if (postTime) {
    const [hh, mm] = postTime.split(':').map(Number);
    const off = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(),
      now.getUTCDate(), hh - 9, mm));
    minsToOff = Math.round(((off - new Date()) / 60000) * 10) / 10;
  }
  return {
    version: 'arvexq-research-combo-odds-v1',
    race: source.id, date: source.date, circuit: source.circuit,
    track: source.track, raceNumber: source.raceNumber,
    netkeibaRaceId: source.netkeibaRaceId || null,
    kind, label, capturedAt: isoJst(jstNow()), minsToOff,
    win, winPopularity, ...combo,
  };
}

export async function runCheckpoint({manifestDir, outDir, date, label, dayFile, fetcher = fetch}) {
  const manifest = await readJsonOrNull(path.join(manifestDir, 'odds-sources', `${date}.json`));
  if (!manifest || !manifest.races) {
    console.log(`COMBO_SKIP no odds-sources manifest for ${date}`);
    return {captured: 0, skipped: true};
  }
  const post = await loadPostTimes(date, dayFile);
  await mkdir(outDir, {recursive: true});
  const outFile = path.join(outDir, `${date}.jsonl`);
  const done = await alreadyCaptured(outFile, 'checkpoint', label);
  let captured = 0, attempted = 0;
  for (const source of Object.values(manifest.races)) {
    if (!source || source.date !== date || done.has(source.id)) continue;
    const postTime = post.get(source.id) || null;
    if (postTime) {
      const now = jstNow();
      const [hh, mm] = postTime.split(':').map(Number);
      const off = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(),
        now.getUTCDate(), hh - 9, mm));
      if ((off - new Date()) / 60000 <= 0) continue; // already off
    }
    attempted += 1;
    try {
      const row = await comboRow(source, postTime, 'checkpoint', label, fetcher);
      if (row) {
        await appendFile(outFile, JSON.stringify(row) + '\n', 'utf8');
        captured += 1;
        console.log(`COMBO_CAPTURED race=${source.id} label=${label}`);
      }
    } catch (error) {
      console.log(`COMBO_FETCH_FAILED race=${source.id} ${error.message}`);
    }
  }
  console.log(`COMBO date=${date} label=${label} attempted=${attempted} captured=${captured}`);
  return {captured, attempted};
}

async function main(argv) {
  const args = {manifestDir: 'dist-live-relay', outDir: 'rewrite/data/research/combo_odds',
    date: jstNow().toISOString().slice(0, 10), label: 'manual', dayFile: null};
  for (let i = 2; i < argv.length; i += 1) {
    const key = argv[i];
    if (key === '--manifest-dir') args.manifestDir = argv[++i];
    else if (key === '--out-dir') args.outDir = argv[++i];
    else if (key === '--date') args.date = argv[++i];
    else if (key === '--label') args.label = argv[++i];
    else if (key === '--day-file') args.dayFile = argv[++i];
    else throw new Error(`unknown argument: ${key}`);
  }
  await runCheckpoint(args);
  return 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main(process.argv).then(
    (code) => { process.exitCode = code; },
    (error) => { console.error('COMBO_FAILED', error); process.exitCode = 1; },
  );
}
