'use strict';
// Odds/popularity on the racecard under the 2026-12-06 shell
// (user-directed reversal of the 2026-11-28 entry-table shell).
//
// The 2026-11-28 contract (commit 827df37) kept odds and popularity
// off the card entirely, so no client-side rank could contradict the
// visible prices; the retired shell had recomputed popularity from
// live odds inside app.js (marketPopularity / racecardOddsHtml). On
// 2026-12-06 the user ordered the opposite layout for the entry
// table: each row carries both marks （市場 / オリジナル）, the
// horse name, 人気， オッズ and 勝率， and the 3着内率 column is
// replaced by the 人気 and オッズ columns ("3着内率の場所は
// オッズと人気").  Later the same day the user merged the two
// into one stacked column — odds on top, "N人気" below — so the
// horse name could run larger, and made the headings sortable;
// the shell below pins that form.  The consistency concern
// still holds in the new shell: the app renders the pack's own
// popularity and win odds verbatim (horses[] of the race detail)
// and never recomputes a rank client-side, so a visible rank can
// never contradict a visible price. The retired recomputation
// helpers stay retired. Consistency of the odds/popularity data
// itself is enforced at the source and covered by
// arvexq_official_odds_smoke.mjs, arvexq_live_odds_smoke.js and the
// Python test_odds_popularity_consistency suite. This smoke pins
// the shell side of the contract.
const assert=require('node:assert/strict'),fs=require('node:fs');
const src=fs.readFileSync('arvexq/ui/static/app.js','utf8');
for(const retired of ['function marketPopularity(','popularityText','function racecardOddsHtml(',
  'function smartVal('])
  assert(!src.includes(retired),'retired odds/popularity recomputation must stay removed: '+retired);
assert(src.includes("headTh('winprob', '勝率', 'winprob', false)"),'win probability column is shown');
assert(src.includes("headTh('oddspop', 'オッズ・人気', 'odds', true)"),'stacked odds/popularity column is shown');
assert(src.includes("String(row.popularity) + '人気'"),'popularity renders as N人気 under the odds');
assert(!src.includes("el('th', 'top3prob', '3着内率')"),
  'top-3 probability column retired from the entry table by user order 2026-12-06');
console.log('LIVE_ODDS_POPULARITY_SNAPSHOT_CONSISTENCY_PASS');
