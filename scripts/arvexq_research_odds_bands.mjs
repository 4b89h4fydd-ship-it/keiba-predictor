// ARVEXQ research odds-band capture (2026-12-04).
//
// Research-only data collection: for every race (JRA + NAR), capture the
// win odds / popularity (and place odds where obtainable) once per
// pre-race band — 30, 10, 5 and 2 minutes before the off — and append
// the snapshot to rewrite/data/research/odds_bands/<date>.jsonl.
//
// This feed is NEVER used by the prediction engine (oddsfree policy);
// it exists so that, months from now, the "does late odds movement add
// anything on top of the odds themselves" question can be tested on
// data recorded from today forward. It cannot be backfilled.
//
// Band windows (minutes to off, one capture per race per band, first
// poll inside the window wins):
//   band 30: 20 < m <= 35    band 10: 7 < m <= 13
//   band  5: 3.5 < m <= 7    band  2: 0 < m <= 3.5
// The recorded minsToOff is the actual value at capture time, so later
// analysis can see how close to the nominal band each capture was.
//
// Odds come from the same verified fetchers the live-odds relay uses
// (workers/live_odds.mjs `sourceOdds`: NAR official keiba.go.jp
// TanFuku page, JRA netkeiba odds API). Post times come from the
// published day pack (GitHub Pages), refreshed on every poll, with the
// checked-out copy as fallback.
//
//   node scripts/arvexq_research_odds_bands.mjs --date 2026-12-04 \
//     --manifest-dir dist-live-relay [--out-dir rewrite/data/research/odds_bands] \
//     [--day-file arvexq/ui/static/api-static/day/2026-12-04.json]
//
// One invocation = one poll. The workflow loop calls it every ~2 min
// and commits periodically. Already-captured (race, band) pairs are
// read back from the day's JSONL, so restarts and job handovers never
// double-capture a band.
import {readFile, writeFile, appendFile, mkdir} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {sourceOdds} from '../workers/live_odds.mjs';

export const BANDS = [
  {band: 30, lo: 20, hi: 35},
  {band: 10, lo: 7, hi: 13},
  {band: 5, lo: 3.5, hi: 7},
  {band: 2, lo: 0, hi: 3.5},
];

export function bandFor(minsToOff) {
  for (const b of BANDS) {
    if (minsToOff > b.lo && minsToOff <= b.hi) return b.band;
  }
  return null;
}

async function readJsonOrNull(file) {
  try {
    const value = JSON.parse(await readFile(file, 'utf8'));
    return value && typeof value === 'object' ? value : null;
  } catch {
    return null;
  }
}

async function capturedPairs(outFile) {
  const done = new Set();
  try {
    const text = await readFile(outFile, 'utf8');
    for (const line of text.split('\n')) {
      if (!line.trim()) continue;
      try {
        const row = JSON.parse(line);
        if (row.race && row.band) done.add(`${row.race}|${row.band}`);
      } catch { /* partial last line: ignore */ }
    }
  } catch { /* file absent: nothing captured yet */ }
  return done;
}

async function loadPostTimes(date, dayFile) {
  const url = `https://4b89h4fydd-ship-it.github.io/keiba-predictor/api-static/day/${date}.json`;
  let day = null;
  try {
    const res = await fetch(url, {signal: AbortSignal.timeout(8000)});
    if (res.ok) day = await res.json();
  } catch { /* fall through to the checked-out copy */ }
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

// Best-effort place (複勝) odds. Returns {horseNo: [min, max]} or null.
// JRA: the same netkeiba odds API response carries place odds under
// data.odds['2']. NAR: the TanFuku page shows the place range as
// "x.x - y.y" in the horse's row. Any doubt -> null (never invented).
async function placeOdds(source, fetcher = fetch) {
  try {
    if (source.circuit === '中央' && /^\d{12}$/.test(source.netkeibaRaceId || '')) {
      const url = 'https://race.netkeiba.com/api/api_get_jra_odds.html?' + new URLSearchParams({
        pid: 'api_get_jra_odds', race_id: source.netkeibaRaceId, type: '1',
        sort: 'odds', compress: '0', output: 'json', action: 'init'});
      const res = await fetcher(url, {headers: {'User-Agent': 'Mozilla/5.0',
        'Accept-Language': 'ja-JP', Referer: 'https://race.netkeiba.com/'},
        signal: AbortSignal.timeout(4500)});
      if (!res.ok) return null;
      const body = await res.json();
      const values = body && body.data && body.data.odds && body.data.odds['2'];
      if (!values || typeof values !== 'object') return null;
      const out = {};
      for (const [key, value] of Object.entries(values)) {
        if (!Array.isArray(value)) continue;
        const lo = Number(value[0]), hi = Number(value[1]);
        if (lo > 0 && hi >= lo) out[key] = [lo, hi];
      }
      return Object.keys(out).length ? out : null;
    }
    if (source.circuit === '地方') {
      const codes = {'帯広ば': '03', '帯広': '03', '盛岡': '10', '水沢': '11', '浦和': '18',
        '船橋': '19', '大井': '20', '川崎': '21', '金沢': '22', '笠松': '23', '名古屋': '24',
        '園田': '27', '姫路': '28', '高知': '31', '佐賀': '32', '門別': '36'};
      const code = codes[source.track];
      if (!code) return null;
      const params = new URLSearchParams({k_babaCode: code,
        k_raceDate: source.date.replaceAll('-', '/'), k_raceNo: String(source.raceNumber)});
      const res = await fetcher('https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/OddsTanFuku?' + params,
        {headers: {'User-Agent': 'Mozilla/5.0', 'Accept-Language': 'ja-JP',
          Referer: 'https://www.keiba.go.jp/'}, signal: AbortSignal.timeout(4500)});
      if (!res.ok) return null;
      const html = await res.text();
      const text = (s) => String(s).replace(/<[^>]*>/g, ' ')
        .replace(/&nbsp;|&#160;/g, ' ').replace(/\s+/g, ' ').trim();
      const names = new Map(source.horses.map((h) => [h.horseNumber, h.name.replace(/\s+/g, '')]));
      const out = {};
      for (const match of html.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)) {
        const cells = [...match[1].matchAll(/<t[dh]\b[^>]*>([\s\S]*?)<\/t[dh]>/gi)]
          .map((m) => text(m[1]));
        if (cells.length < 4 || !/^\d{1,2}$/.test(cells[1] || '')) continue;
        const no = Number(cells[1]);
        if (!names.has(no) || names.get(no) !== (cells[2] || '').replace(/\s+/g, '')) continue;
        const range = /(\d+\.\d)\s*[-−―]\s*(\d+\.\d)/.exec(match[1].replace(/<[^>]*>/g, ' '));
        if (range) {
          const lo = Number(range[1]), hi = Number(range[2]);
          if (lo > 0 && hi >= lo) out[String(no)] = [lo, hi];
        }
      }
      return Object.keys(out).length ? out : null;
    }
  } catch { /* best effort only */ }
  return null;
}

function jstNow() {
  return new Date(Date.now() + 9 * 3600 * 1000);
}

function isoJst(d) {
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())}` +
    `T${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}+09:00`;
}

export async function poll({manifestDir, outDir, date, dayFile, fetcher = fetch}) {
  const manifest = await readJsonOrNull(path.join(manifestDir, 'odds-sources', `${date}.json`));
  if (!manifest || !manifest.races) {
    console.log(`ODDS_BANDS_SKIP no odds-sources manifest for ${date}`);
    return {captured: 0, skipped: true};
  }
  const post = await loadPostTimes(date, dayFile);
  if (!post.size) {
    console.log(`ODDS_BANDS_SKIP no post times for ${date}`);
    return {captured: 0, skipped: true};
  }
  await mkdir(outDir, {recursive: true});
  const outFile = path.join(outDir, `${date}.jsonl`);
  const done = await capturedPairs(outFile);
  const now = jstNow();
  let captured = 0, due = 0;
  for (const source of Object.values(manifest.races)) {
    if (!source || source.date !== date || !post.has(source.id)) continue;
    const [hh, mm] = post.get(source.id).split(':').map(Number);
    const off = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), hh - 9, mm));
    const mins = (off - new Date()) / 60000;
    const band = bandFor(mins);
    if (band === null) continue;
    if (done.has(`${source.id}|${band}`)) continue;
    due += 1;
    let body;
    try {
      body = await sourceOdds(source, fetcher);
    } catch (error) {
      console.log(`ODDS_BANDS_FETCH_FAILED race=${source.id} band=${band} ${error.message}`);
      continue;
    }
    const win = {}, popularity = {}, scratched = [];
    for (const row of body.odds || []) {
      if (row.scratched || row.win_odds == null) {
        if (row.scratched) scratched.push(row.horse_no);
        continue;
      }
      win[String(row.horse_no)] = row.win_odds;
      if (row.popularity != null) popularity[String(row.horse_no)] = row.popularity;
    }
    if (!Object.keys(win).length) continue;
    const place = await placeOdds(source, fetcher);
    const record = {
      version: 'arvexq-research-odds-band-v1',
      race: source.id, date, circuit: source.circuit, track: source.track,
      raceNumber: source.raceNumber,
      netkeibaRaceId: source.netkeibaRaceId || null,
      band, targetMins: band, minsToOff: Math.round(mins * 10) / 10,
      postTime: post.get(source.id), capturedAt: isoJst(jstNow()),
      source: body.oddsSource || '', sourcePublishedAt: body.sourcePublishedAt || '',
      win, popularity, place, scratched,
    };
    await appendFile(outFile, JSON.stringify(record) + '\n', 'utf8');
    done.add(`${source.id}|${band}`);
    captured += 1;
    console.log(`ODDS_BANDS_CAPTURED race=${source.id} band=${band} minsToOff=${record.minsToOff}`);
    // Extension: combination odds （馬連・三連単） at the same band.
    // Fully isolated — a combo failure never affects the band capture.
    try {
      const {comboRow} = await import('./arvexq_research_combo_odds.mjs');
      const crow = await comboRow(source, post.get(source.id), 'band', band, fetcher);
      if (crow) {
        const comboDir = path.join(path.dirname(outDir), 'combo_odds');
        await mkdir(comboDir, {recursive: true});
        await appendFile(path.join(comboDir, `${date}.jsonl`),
          JSON.stringify(crow) + '\n', 'utf8');
        console.log(`COMBO_BAND_CAPTURED race=${source.id} band=${band}`);
      }
    } catch (error) {
      console.log(`COMBO_BAND_FAILED race=${source.id} band=${band} ${error.message}`);
    }
  }
  console.log(`ODDS_BANDS date=${date} due=${due} captured=${captured}`);
  return {captured, due};
}

async function main(argv) {
  const args = {manifestDir: 'dist-live-relay', outDir: 'rewrite/data/research/odds_bands',
    date: jstNow().toISOString().slice(0, 10), dayFile: null};
  for (let i = 2; i < argv.length; i += 1) {
    const key = argv[i];
    if (key === '--manifest-dir') args.manifestDir = argv[++i];
    else if (key === '--out-dir') args.outDir = argv[++i];
    else if (key === '--date') args.date = argv[++i];
    else if (key === '--day-file') args.dayFile = argv[++i];
    else throw new Error(`unknown argument: ${key}`);
  }
  if (!args.dayFile) {
    const local = `arvexq/ui/static/api-static/day/${args.date}.json`;
    if (existsSync(local)) args.dayFile = local;
  }
  await poll(args);
  return 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main(process.argv).then(
    (code) => { process.exitCode = code; },
    (error) => { console.error('ODDS_BANDS_FAILED', error); process.exitCode = 1; },
  );
}
