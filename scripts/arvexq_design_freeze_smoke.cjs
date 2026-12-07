// Visual freeze for the approved ARVEXQ layout while removing old calculation logic.
// Intentional layout changes require explicit user approval and an updated baseline.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const cp=require('node:child_process');
const root=path.resolve(__dirname,'..');
// A PR compares against its exact existing base, rather than silently accepting
// changes to the visual design or reverting subsequently approved main styles.
const baselineRef=process.env.ARVEXQ_LAYOUT_BASE_REF||'';
if(baselineRef)assert.match(baselineRef,/^[0-9a-f]{40}$/,'layout baseline must be an exact commit');
function baseText(name){return cp.execFileSync('git',['show',baselineRef+':'+name],{cwd:root,encoding:'utf8',maxBuffer:2000000})}
const MASK=(1n<<64n)-1n;
function fingerprint(text){
  let h=14695981039346656037n;
  for(let i=0;i<text.length;i++)h=((h^BigInt(text.charCodeAt(i)))*1099511628211n)&MASK;
  return h.toString(16).padStart(16,'0');
}
const styleBaseline={
  "arvexq/ui/static/styles.css": "dcd40f35a060fcbb",
  // Re-pinned 2026-12-06 (late night, label removal): the
  // user ordered every market / original word label off the
  // screen (repeated the same night); the original side of
  // the combined-marks table and the original toggle tab
  // gain the same pale amber ground as the card column so
  // the two sides read apart by position and colour only.
  // Re-pinned 2026-12-06 (late night): user correction —
  // the ミックス mark column (pale blue ground) is removed
  // and the combined marks become a by-mark list under the
  // card (pale blue box), each forecast's marks kept exactly
  // as dealt.  User correction: "そんなんもとめてない。市場
  // の印とオリジナルの印を合わせてってゆうとんねん", then
  // confirmed on a 中京11R sample ("そう").
  // Re-pinned 2026-12-06 (night): user-directed racecard
  // change — the card gains the ミックス mark column (pale
  // blue ground) beside 市場 / オリジナル.  User order:
  // "市場とオリジナルの印をまぜたやつだして".
  // Re-pinned 2026-12-06 (evening): user-directed racecard
  // changes — 人気 and オッズ merge into one stacked column
  // (odds on top, "N人気" below) and the freed width goes to a
  // larger horse name; tappable sort headings.  User orders:
  // "人気とオッズの2カラムを1カラムにまとめて上下2段",
  // "空いた幅で馬名をもっと大きく", "出走表を並び替えできる
  // ように".
  "arvexq/ui/static/styles/legacy_v118_v221.css": "f257fd1e4159db60",
  "arvexq/ui/static/styles/race_v222_plus.css": "d0f3c5933ba41ef0",
  // Re-pinned 2026-12-06: user-directed racecard change — the
  // card gains the オリジナル mark column (pale amber ground),
  // the 人気 and オッズ columns in place of 3着内率, the odds
  // value colours (single-digit red, three-digit blue), and the
  // 市場 / オリジナル toggle, context line, reason lines and
  // original ticket-plan box.  User orders: "印2つ出して",
  // "3着内率の場所はオッズと人気", "オッズは値で色分け".
  // Re-pinned 2026-11-16: user-directed netkeiba-form light colour
  // scheme (dark navy shells/rows -> light background, dark text,
  // dark-green headers) in the home/venue/race theme block.
  // Re-pinned 2026-11-17: user-directed pure-white ground (the cream
  // paper theme #f6f2e8/#f7f7f4 -> #ffffff, tan borders -> light gray)
  // on the main screens.
  // Re-pinned 2026-11-21: user-directed contrast repair (dark text on
  // the dark risk/upset badges and upset band restored to light ink;
  // pale bet-tab texts on the white card restored to dark ink; venue
  // row time column / mid-word wrap fix). Approved by the user's
  // 2026-11-21 bug report itself ("アプリバグってるぞ、クソ見にくい").
  // Re-pinned 2026-11-21 (round 2): the round-1 contrast block lost
  // the cascade inside venue rows / the race head (universal :not()
  // selectors outranked it); the same palette is repeated with
  // higher-specificity selectors. Production-verified need: PR #599
  // fixed the bets tab but badges/band stayed dark-on-dark.
  // Re-pinned 2026-11-21 (round 3): round-2 venue selectors never
  // matched (.smart-shell and .smart-venue-page are one element, not
  // ancestor/descendant); restated compounded on the same element.
  // Re-pinned 2026-11-21 (simple white redesign): the main screens
  // are rebuilt in the netkeiba race-page form at the user's explicit
  // direction ("ネット競馬みたいにしろって作りを" -> structure itself,
  // contents stay ARVEXQ's own). The appended block supersedes the
  // round 1-3 contrast fills for the elements it names: slim text tab
  // bar for the race tabs, white chips for the data-analysis tags,
  // plain-text horse names, a light upset band, light-tint risk/upset
  // badges, large white home venue tags, and the netkeiba-form
  // racecard table. The entry table markup change (entryTableSection,
  // not a frozen function) carries the column order.
  // Re-pinned 2026-11-21 (venue balance): home venue tags grouped
  // under 中央 / 地方 headings in an equal-width grid (user direction
  // 2026-11-21: "バランス悪い 中央と地方わけて").
  // Re-pinned 2026-11-21 (analysis sections): the simple-white form
  // extended to the データ分析 sections (head-to-head blocks, rates
  // names/figures, top-horse rows, pedigree table, diagnosis rows)
  // after the user's on-device review.
  // Re-pinned 2026-11-21 (full audit): screens/parts the redesign
  // missed (all-races picker, result-more fold, diagnosis AI mark,
  // odds table styles, source chips, entry table header).
  // Re-pinned 2026-11-21 (home overflow fix): min-width:0 guards on
  // the LIVE block (nk-live / circuit / weather / cards / card) so
  // the card row's min-content no longer inflates the home grid
  // column past the viewport — the weather strip and next-race
  // cards ran off the right edge in the user's 20:34 screenshot
  // bug report. Layout containment only; no colour/size/structure
  // change.
  "arvexq/ui/static/sports/unified-home.css": "2c4694d38cdbc7f5",
  "arvexq/ui/static/sports/all-races.css": "b19226ee0bf5f854",
  "arvexq/ui/static/sports/pull-refresh.css": "498df97b7b5627bb",
  "arvexq/ui/static/research/research_view.css": "702cfda2ceefabd8",
  // Re-pinned 2026-11-19: user-directed bet summary display
  // (grouped tickets, easier to read; PR #591).
  "arvexq/ui/static/betting/bet_ui.css": "43e9cec1b8c1e6a1"
};
for(const [name,expected] of Object.entries(styleBaseline)){
  const actual=fingerprint(fs.readFileSync(path.join(root,name),'utf8'));
  assert.equal(actual,baselineRef?fingerprint(baseText(name)):expected,'DO_NOT_CHANGE_ARVEXQ_CSS_LAYOUT: '+name);
}
const src=fs.readFileSync(path.join(root,'arvexq/ui/static/app.js'),'utf8');
function functionBody(name,text=src){
  const pattern=new RegExp('^  function '+name+'\\([^\\n]*\\) \\{[\\s\\S]*?^  \\}', 'gm');
  const matches=[...text.matchAll(pattern)];
  assert.equal(matches.length,1,'missing or duplicate layout function '+name);
  return matches[0][0];
}
const layoutBaseline={
  "renderJushoshikiTags": "6f44c0ca97865038",
  // Re-pinned 2026-12-04: user-directed points/amount display
  // (the WIN5 list closes with the published plan's total points
  // and purchase amount, the same total the X post carries).
  // User order: "全部の点数、金額だして".
  "renderWin5List": "85ddb7fd15892ccb",
  // Re-pinned 2026-12-03: user-directed triple-umantan bet display
  // (the selected exacta line is horse numbers only, "11-3" form,
  // instead of "11番 <name> → 3番 <name>"; the reason under it keeps
  // number + name). User order: "12-6とかの表示にして馬名いらん
  // わー、今のわかりにくい".
  // Re-pinned 2026-12-03 (layout): user-directed triple list
  // restructure — the list screen drops its "買い目" tag (separate
  // bets page) and carries the bets and reasons itself, grouped by
  // axis horse ("11-3.5.13" then its reasons, then "3-11" then its
  // reasons). User order: "ここに買い目まとめてその下に説明な"
  // and "買い目タグいらない".
  // Re-pinned 2026-12-04: user-directed points/amount display
  // (each axis group carries its pair count, and the list closes
  // with the total points and purchase amount). User order:
  // "全部の点数、金額だして".
  // Re-pinned 2026-12-07: user-directed triple list repair —
  // with plans the list no longer lines up the pool's horse
  // numbers dotted like WIN5; it shows the narrowed plan's
  // pairs grouped by axis horse ("3-6.2", "6-3"), then the
  // pool-only pairs dimmed on a 候補のみ line.  The no-plans
  // fallback (selected pairs grouped by axis, with reasons)
  // is unchanged.  User report: "ボックス買い？なんかウィン5
  // みたいになってるけど" on the screenshot, the pair-group
  // sample approved in chat, then "直して".
  "renderTripleList": "045ecc178d76cdd8",
  // Re-pinned 2026-12-07: the home's triple frame is judged
  // by the day's triple product file, not the scope
  // categories — the scope file tags only the publication
  // categories, so the triple legs carry no category and the
  // frame never rendered on a triple day (the user's device
  // showed no new home frames: "アプリもでてないよ").  On a
  // triple day the frame renders with its link row; the other
  // frames are unchanged.
  "renderVenues": "c1842c932e045122",
  // Re-pinned 2026-12-04: user-directed next-race highlight — the
  // venue race list colours the next race still to start (pale
  // amber row with a green 次のレース chip beside its post time),
  // picked on the JST clock from the pack's scheduled post time.
  // User order: "次のレースに色つけて".
  "renderRaceList": "8ae81999e5fd3205",
  // Re-pinned 2026-12-04: user-directed removal of the
  // odds-movement display — the "オッズ推移" chip is removed from
  // the racecard tag row and the odds-trend page (#/o/<raceId>)
  // is deleted with it. User order: "推移はいらない。消して".
  // The racecard table itself is unchanged.
  // Re-pinned 2026-12-06: user-directed racecard change — both
  // marks (市場 / オリジナル) always on the card, the 勝率
  // column follows the 市場 / オリジナル toggle (default 市場),
  // 人気 and オッズ replace the 3着内率 column, and on
  // オリジナル the pace/bias context, each horse's reasons
  // and the original ticket plan are shown.  Frame and horse
  // number rendering is unchanged.  User orders: "アプリの
  // 表示は市場のやつと…2つ出して", "見出し・ラベルは市場と
  // オリジナルで統一", "枠と馬番は現行のまま".
  // Re-pinned 2026-12-06 (evening): user-directed racecard
  // changes — 人気 and オッズ merge into one stacked column
  // (odds on top, "N人気" below) so the horse name runs larger;
  // the 馬番 / オッズ・人気 / 勝率 headings sort on a tap and
  // 馬番 restores the number order; the bets under the card
  // are the three kinds divided into sections with no
  // 市場 / オリジナル label on the bets (the user's final
  // correction of the day: divide them, drop those two tags,
  // keep the おすすめ name).  User orders: "人気とオッズの
  // 2カラムを1カラムにまとめて上下2段", "出走表を並び替え
  // できるように", "買い目は市場／オリジナル／おすすめに
  // 分けて出す。ただしタグは付けない".
  // Re-pinned 2026-12-06 (night): user-directed racecard
  // change — a third always-on mark column, ミックス (the
  // 市場 and オリジナル marks scored ◎=5 … ☆=1, added per
  // horse, top five totals dealt ◎○▲△☆ by the build as
  // detail.mixedMarks).  The toggle, sorting and the rest of
  // the card are unchanged.  User order: "市場とオリジナル
  // の印をまぜたやつだして".
  // Re-pinned 2026-12-06 (late night): user correction —
  // the scored ミックス column is removed from the card and
  // replaced by the combined-marks list under the card
  // (detail.combinedMarks: the two mark sets paired by mark,
  // each kept exactly as dealt; wider original marks such as
  // extra △, 注, 押さえ get their own rows).  The two mark
  // columns, the toggle, sorting and the rest of the card
  // are unchanged.  User correction: "そんなんもとめてない。
  // 市場の印とオリジナルの印を合わせてってゆうとんねん",
  // confirmed on a 中京11R sample ("そう").
  // Re-pinned 2026-12-06 (late night, label removal): the
  // market / original word labels come off the racecard
  // headings, the toggle tabs (both read the win-probability
  // caption; the original tab carries the amber class) and
  // the combined-marks table headings; the two mark columns
  // stay, told apart by position and the amber ground.  The
  // user had ordered the two names as headings earlier the
  // same day and reversed it the same night, repeatedly:
  // the tags are not gone, do it properly.
  // Re-pinned 2026-12-06 (late night, bets under the card
  // removed): the three bet sections (published plan /
  // original plan / おすすめ plan) no longer render under
  // the racecard on the race screen; the bets live on the
  // 買い目 page (#/b/<raceId>) only, which is unchanged.
  // The card and the combined-marks list are unchanged.
  // User order: "出走表の下の買い目いらんよ。消して".
  "renderRace": "3b6ff6b3f7166e9b"
};
const baseSource=baselineRef?baseText('arvexq/ui/static/app.js'):null;
for(const [name,expected] of Object.entries(layoutBaseline))
  assert.equal(fingerprint(functionBody(name)),baselineRef?fingerprint(functionBody(name,baseSource)):expected,'DO_NOT_CHANGE_ARVEXQ_UI_LAYOUT: '+name);
for(const legacy of ['savedRevisionOriginalHtml','savedRevisionDiagnosisPanel','savedRevisionHorseDetail','serverFrozenPrediction'])
  assert(!src.includes('function '+legacy+'('),'retired publication function resurrected: '+legacy);
assert(!src.includes('p.savedForecastRevision?'),'retired revision fallback resurrected');
console.log('ARVEXQ_DESIGN_UNCHANGED_AND_LEGACY_VIEWS_REMOVED_PASS');

