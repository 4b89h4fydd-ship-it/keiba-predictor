/* ARVEXQ minimal UI.
   Home -> racecard table.  The home screen lists the day's
   target races in category frames — 厳選 / 重賞 / 高知ファイナル,
   plus WIN5 and トリプル馬単 frames on the days those products
   run — taken from the day's scope file (the publication scope,
   2026-12-07 owner decision: the app follows the same shape as
   the posts; the all-race venue list is gone).  A 買い目
   tag on the racecard / WIN5 list opens a separate bets page
   (added 2026-12-01).  The triple list carries no tag: its bets
   and reasons sit on the list itself, grouped by axis horse
   (2026-12-03, user order).
   The racecard follows the netkeiba entry-table layout with the
   ARVEXQ mark in the position of netkeiba's check column:
   number (coloured by frame, netkeiba waku colours) / mark
   (unifiedForecast.marks, by horse number) / name (one line, with
   sex+age, jockey and carried weight in a small grey sub-line) /
   win probability / top-3 probability (unifiedForecast.diagnosis,
   by horse number, shown as percentages).
   Fixed column widths and one uniform row height for every row.
   Under the race title sits a previous / next nav that walks the
   same venue's races for the day in race-number order (the ends
   of the card get no link on that side).
   Data sources are unchanged: api-static/day/<date>.json and
   api-static/race/<raceId>.json ({detail, summary} wrapper).
   The WIN5 / triple-umantan frames on the home screen lead to a
   per-product race list fed by api-static/win5/<date>.json and
   api-static/triple-umantan/<date>.json (built by
   scripts/arvexq_build_jushoshiki.py from the same packs).
   The WIN5 list shows the races plus, under each race, the
   whole candidate pool the published plans were narrowed
   from: the main-line plan's horses merged with the horses
   only the high-payout plan carries, ordered by market rank —
   the order of likely winners (2026-12-05, user order
   "来そうな順").  A horse the narrowed plan itself buys reads
   normally; a pool-only horse is dimmed.  The triple list
   instead shows the pairs themselves (2026-12-07, user order:
   the pool's dotted horse numbers read like WIN5 and hid the
   pairs) — the narrowed plan's pairs grouped by axis horse,
   with the pool-only pairs dimmed on a 候補のみ line.  The
   bets pages (#/win5/bets, #/triple/bets) show the narrowed
   plan only.  A WIN5 file
   without plans falls back to the older forecast-based merge
   (the race's "honsen" top runner merged with the curated
   "selected" runners), and a triple file without plans falls
   back to grouping the per-race "selected" pairs by axis horse.
   On the WIN5 list, a runner that carries a forecast mark shows
   it beside its name (the data file's "mark", from the race
   pack's predictionMarks); the triple list shows no marks.
   Picking a race in the list opens the normal racecard above
   via #/r/<raceId>.
   A missing data file simply means the product is not on sale
   that day.
   The 信号馬 frame (2026-12-15, owner decision) is fed by
   api-static/signals/<date>.json (scripts/arvexq_signals_build.py):
   horses from two validated signals in the 10-20x win band, shown
   under one name with a role badge — red 単 (win only) or blue
   単・紐 (win and place).  The home chip and frame render only
   on days that have signal horses.  On the venue race list, a
   signal horse that is already inside the race's 買い目 is not
   listed again: its number in the plan is drawn as the badge
   itself.  Signals never appear in the note / X posts. */
(function () {
  'use strict';

  function arvexqBasePath() {
    var b = String(window.ARVEXQ_BASE_PATH || '/');
    if (b.charAt(0) !== '/') b = '/' + b;
    if (b.charAt(b.length - 1) !== '/') b = b + '/';
    return b;
  }
  function staticDayUrl(date) {
    return arvexqBasePath() + 'api-static/day/' + encodeURIComponent(String(date || '')) + '.json';
  }
  function staticRaceUrl(id) {
    return arvexqBasePath() + 'api-static/race/' + encodeURIComponent(String(id || '')) + '.json';
  }
  function staticWin5Url(date) {
    return arvexqBasePath() + 'api-static/win5/' + encodeURIComponent(String(date || '')) + '.json';
  }
  function staticLiveOddsUrl(id) {
    return arvexqBasePath() + 'api-static/live-odds/' + encodeURIComponent(String(id || '')) + '.json';
  }
  /* Live odds on the race card (2026-12-10, owner: "つぎ" after
     the half-and-half 勝率 went live).  The race pack's odds change
     only when the realtime sync runs, and GitHub drops most of its
     scheduled runs (12/09: 船橋10R odds stamped 13:15 and 18:29
     only), while the odds-history job republishes the official
     odds every 15-20 minutes under api-static/live-odds/.  When
     that file is newer than the pack's stamp, its win odds,
     popularity and scratches replace the pack's, so the 勝率 and
     狙い follow them.  Returns the time shown, or null. */
  function packOddsTime(detail) {
    var t = String(detail.oddsUpdatedAt || '');
    if (/^\d{1,2}:\d{2}/.test(t) && detail.date) {
      var d = new Date(String(detail.date) + 'T' + (t.length === 5 ? t + ':00' : t) + '+09:00');
      return isNaN(d.getTime()) ? null : d;
    }
    var iso = new Date(t);
    return isNaN(iso.getTime()) ? null : iso;
  }
  function overlayLiveOdds(detail, live) {
    if (!live || !live.ok || String(live.race_id || '') !== String(detail.id || '')) return null;
    if (detail.result && detail.result.status === '確定') return null;
    /* 売れてる (2026-12-10): horses under 10x whose odds fell 18% or
       more against about 15 minutes before the off, marked by the
       odds-history job within 12 minutes of the off. */
    detail.steam = (live.steam && live.steam.horses) || null;
    var liveAt = new Date(String(live.oddsUpdatedAt || ''));
    if (isNaN(liveAt.getTime())) return null;
    var packAt = packOddsTime(detail);
    if (packAt && packAt.getTime() >= liveAt.getTime()) return null;
    var byNo = {};
    (Array.isArray(live.odds) ? live.odds : []).forEach(function (o) {
      if (o && o.horse_no != null) byNo[Number(o.horse_no)] = o;
    });
    var used = 0;
    (detail.horses || []).forEach(function (h) {
      var o = h && byNo[Number(h.horseNumber)];
      if (!o) return;
      if (o.scratched) { h.scratched = true; used++; return; }
      var w = Number(o.win_odds);
      if (isFinite(w) && w > 0) { h.winOdds = w; used++; }
      var pop = Number(o.popularity);
      if (isFinite(pop) && pop >= 1) h.popularity = pop;
      var plo = Number(o.place_odds_min), phi = Number(o.place_odds_max);
      if (isFinite(plo) && plo > 0) { h.placeOddsMin = plo; h.placeOddsMax = isFinite(phi) ? phi : plo; }
    });
    /* ワイド odds (arvexq_wide_odds.py, within 45 min of the off) */
    if (Array.isArray(live.wide) && live.wide.length) detail.wideOdds = live.wide;
    /* 除外・取消 (2026-12-11, owner order after the 船橋 accident):
       the official feed lists only horses still running, so a
       runner with no row in a newer feed is out — the same rule
       the plan builder's overlay applies.  The feed does not say
       which of 取消 / 除外 it was; the card's chip reads
       除外・取消.  Only when the feed actually spoke for this
       race (used > 0) does an absent row convict. */
    if (used) {
      (detail.horses || []).forEach(function (h) {
        if (h && !byNo[Number(h.horseNumber)]) { h.scratched = true; used++; }
      });
    }
    if (!used) return null;
    detail.oddsUpdatedAt = liveAt.toISOString();
    return liveAt;
  }
  function oddsTimeLabel(detail) {
    var d = packOddsTime(detail);
    if (!d) return '';
    var j = new Date(d.getTime() + 9 * 3600 * 1000);
    var hh = j.getUTCHours(), mm = j.getUTCMinutes();
    return 'オッズ ' + hh + ':' + (mm < 10 ? '0' : '') + mm + '時点';
  }

  function staticTripleUrl(date) {
    return arvexqBasePath() + 'api-static/triple-umantan/' + encodeURIComponent(String(date || '')) + '.json';
  }
  function staticScopeUrl(date) {
    return arvexqBasePath() + 'api-static/original-scope/' + encodeURIComponent(String(date || '')) + '.json';
  }
  function staticSignalsUrl(date) {
    return arvexqBasePath() + 'api-static/signals/' + encodeURIComponent(String(date || '')) + '.json';
  }

  function todayJst() {
    var parts = new Intl.DateTimeFormat('en-US', {
      timeZone: 'Asia/Tokyo', year: 'numeric', month: '2-digit', day: '2-digit'
    }).formatToParts(new Date());
    var y = '', m = '', d = '';
    parts.forEach(function (p) {
      if (p.type === 'year') y = p.value;
      if (p.type === 'month') m = p.value;
      if (p.type === 'day') d = p.value;
    });
    return y + '-' + m + '-' + d;
  }

  function fetchJson(url) {
    return fetch(url, { cache: 'no-store' }).then(function (res) {
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return res.json();
    });
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = String(text);
    return node;
  }

  /* Standard frame assignment when the pack carries no frame for a horse:
     8 frames; horses take frames in number order, and when the field is
     larger than 8 the outermost frames take the extra horses. The input
     is the horse's rank in number order (not the number itself), so
     fields with skipped numbers still map onto frames 1..8. */
  function frameFor(rank, field) {
    if (!rank || !field) return '';
    if (field <= 8) return rank;
    var q = Math.floor(field / 8), r = field % 8, acc = 0, i, count;
    for (i = 1; i <= 8; i++) {
      count = i > 8 - r ? q + 1 : q;
      acc += count;
      if (rank <= acc) return i;
    }
    return 8;
  }

  /* Per-horse detail for the name sub-line, keyed by horse name:
     sex+age, jockey and carried weight, plus the popularity and
     win odds the racecard's 人気 / オッズ columns read.  These live
     on horses[] in
     both circuits (raceCardView.sexAge is blank in the packs and
     raceCardView itself is empty for NAR), so horses[] is the single
     source; items that are absent stay absent. */
  function horseDetailByName(detail) {
    var map = {};
    (Array.isArray(detail.horses) ? detail.horses : []).forEach(function (h) {
      if (!h || !h.name) return;
      var sexAge = '';
      if (h.sex) sexAge += String(h.sex);
      if (h.age != null && h.age !== '') sexAge += String(h.age);
      var cw = Number(h.carriedWeight);
      var pop = Number(h.popularity);
      var wo = Number(h.winOdds);
      map[String(h.name)] = {
        sexAge: sexAge,
        jockey: h.jockey ? String(h.jockey) : '',
        carriedWeight: isFinite(cw) && cw > 0 ? cw.toFixed(1) : '',
        popularity: isFinite(pop) && pop >= 1 ? pop : null,
        winOdds: isFinite(wo) && wo > 0 ? wo : null
      };
    });
    return map;
  }

  function raceRows(detail) {
    var horses = Array.isArray(detail.horses) ? detail.horses : [];
    var frameByName = {};
    horses.forEach(function (h) {
      if (h && h.name && Number(h.frameNumber) >= 1) frameByName[String(h.name)] = Number(h.frameNumber);
    });
    var rcv = Array.isArray(detail.raceCardView) ? detail.raceCardView : [];
    var rows = [];
    if (rcv.length) {
      rcv.forEach(function (r) {
        if (r) rows.push({ number: Number(r.number), name: String(r.name || ''), frame: frameByName[String(r.name || '')] || 0 });
      });
    } else {
      horses.forEach(function (h) {
        if (h) rows.push({ number: Number(h.horseNumber), name: String(h.name || ''), frame: Number(h.frameNumber) || 0 });
      });
    }
    rows = rows.filter(function (r) { return r.number >= 1; });
    rows.sort(function (a, b) { return a.number - b.number; });
    var field = rows.length;
    rows.forEach(function (row, idx) {
      if (!(row.frame >= 1)) row.frame = frameFor(idx + 1, field);
    });
    var details = horseDetailByName(detail);
    rows.forEach(function (row) {
      var d = details[row.name] || { sexAge: '', jockey: '', carriedWeight: '', popularity: null, winOdds: null };
      row.sexAge = d.sexAge;
      row.jockey = d.jockey;
      row.carriedWeight = d.carriedWeight;
      row.popularity = d.popularity;
      row.winOdds = d.winOdds;
    });
    var probs = probabilitiesByNumber(detail);
    rows.forEach(function (row) {
      var p = probs[row.number];
      row.winProb = p ? p.win : null;
      row.top3Prob = p ? p.top3 : null;
    });
    return rows;
  }

  /* Win / top-3 probabilities per horse number, from the forecast
     diagnosis. Values are fractions (0..1) and are shown as
     percentages. Horses with no diagnosis entry (or a race with no
     forecast at all) stay blank -- never filled in. */
  function probabilitiesByNumber(detail) {
    var uf = detail.unifiedForecast || {};
    var map = {};
    (Array.isArray(uf.diagnosis) ? uf.diagnosis : []).forEach(function (d) {
      if (!d || d.horseNumber == null) return;
      var w = d.winProbability, t = d.top3Probability;
      map[Number(d.horseNumber)] = {
        win: (typeof w === 'number' && isFinite(w)) ? w : null,
        top3: (typeof t === 'number' && isFinite(t)) ? t : null
      };
    });
    return map;
  }

  function formatProb(p) {
    return p != null ? (p * 100).toFixed(1) + '%' : '';
  }

  function marksByNumber(detail) {
    var uf = detail.unifiedForecast || {};
    var map = {};
    (Array.isArray(uf.marks) ? uf.marks : []).forEach(function (m) {
      if (m && m.horseNumber != null && m.markSymbol) map[Number(m.horseNumber)] = String(m.markSymbol);
    });
    return map;
  }

  /* Original (four-pillar) view per horse number: the second
     forecast block the build attaches beside the issued one
     (detail.fourPillar).  The racecard shows both marks at all
     times — market (the issued forecast) and original (this
     block) — and the 勝率 column follows the market / original
     toggle.  Races whose pack carries no block stay blank in the
     original column and get no toggle. */
  function fourPillarByNumber(detail) {
    var fp = detail.fourPillar || {};
    var map = {};
    (Array.isArray(fp.horses) ? fp.horses : []).forEach(function (h) {
      if (h && h.horseNumber != null) map[Number(h.horseNumber)] = h;
    });
    return map;
  }

  /* Display of the original's win probability.  A display-only
     power calibration (owner-approved 2026-12-13: NAR p^0.7,
     renormalised) applied here until 2026-12-15, when the owner
     replaced the original's probability itself with the average
     of the market probability and the model's own — the same
     probability the marks are dealt from.  The printed number
     is now that blended probability as-is, so the transform is
     retired (both gammas 1.0) and the 勝率 shown always equals
     the probability behind the marks.  The transform applied
     ONLY where the original's own probability is printed as a
     number: the racecard 勝率 fallback when no blend is
     available, and the 全頭診断 page. */
  var DISPLAY_CALIB_GAMMA_NAR = 1.0;
  var DISPLAY_CALIB_GAMMA_JRA = 1.0;
  function displayProbByNumber(detail) {
    var fp = (detail && detail.fourPillar) || {};
    var horses = Array.isArray(fp.horses) ? fp.horses : [];
    var map = {};
    if (!horses.length) return map;
    var c = String((detail && detail.circuit) || '');
    var gamma = (c === '中央' || c === 'JRA') ? DISPLAY_CALIB_GAMMA_JRA
      : (c === '地方' || c === 'NAR') ? DISPLAY_CALIB_GAMMA_NAR : 1.0;
    var weights = {}, total = 0;
    horses.forEach(function (h) {
      if (!h || h.horseNumber == null) return;
      if (typeof h.probability !== 'number') return;
      var w = gamma === 1.0 ? h.probability
        : Math.pow(Math.max(h.probability, 0), gamma);
      weights[Number(h.horseNumber)] = w;
      total += w;
    });
    if (!(total > 0)) return map;
    Object.keys(weights).forEach(function (k) {
      map[k] = gamma === 1.0 ? weights[k] : weights[k] / total;
    });
    return map;
  }

  /* Combined marks (ミックス): the market and original marks
     laid side by side, each kept exactly as its forecast dealt
     it — never scored, never added, never re-ranked (detail.
     combinedMarks, built by the pack; a scored blend was shown
     here first and the user rejected it the same night, 2026-
     12-06).  Rendered as a list under the card: one row per
     mark, pairing the market horse(s) with the original
     horse(s).  The two side headings carry no text label:
     the user ordered every market / original word label off
     the screen (2026-12-06, repeated the same night); the
     sides read apart by position and by the amber ground on
     the original side, the same convention as the card.  The list is mark-agnostic — wider original
     marks (extra △, 注, 押さえ) show as their own rows.
     Races whose pack carries no fourPillar block carry no
     combined marks and show nothing here. */
  function combinedMarksBox(detail) {
    var cm = detail.combinedMarks || {};
    var groups = Array.isArray(cm.byMark) ? cm.byMark : [];
    if (!groups.length) return null;
    var names = {};
    (Array.isArray(detail.horses) ? detail.horses : []).forEach(function (h) {
      if (h && h.horseNumber != null) names[Number(h.horseNumber)] = String(h.name || '');
    });
    var label = function (no) {
      return String(no) + (names[no] ? ' ' + names[no] : '');
    };
    var box = el('div', 'combined-marks');
    box.appendChild(el('div', 'combined-head', 'ミックス'));
    var table = el('table', 'combined-table');
    var thead = el('thead');
    var htr = el('tr');
    htr.appendChild(el('th', 'combined-mark', '印'));
    htr.appendChild(el('th', 'combined-side', ''));
    htr.appendChild(el('th', 'combined-side combined-original', ''));
    thead.appendChild(htr);
    table.appendChild(thead);
    var tbody = el('tbody');
    groups.forEach(function (g) {
      if (!g || !g.mark) return;
      var tr = el('tr');
      tr.appendChild(el('td', 'combined-mark', String(g.mark)));
      tr.appendChild(el('td', 'combined-side',
        (Array.isArray(g.market) ? g.market : []).map(label).join('・')));
      tr.appendChild(el('td', 'combined-side combined-original',
        (Array.isArray(g.original) ? g.original : []).map(label).join('・')));
      tbody.appendChild(tr);
    });
    if (!tbody.childNodes.length) return null;
    table.appendChild(tbody);
    box.appendChild(table);
    return box;
  }

  var FP_STEP_LABELS = { ability: '能力', pace: '展開', bias: '馬場', jockey: '騎手', comment: '陣営', fine: '微調整' };

  /* Win-odds colouring, the racing-paper / netkeiba convention:
     single-digit odds (the well-backed horses) in red so they stand
     out, three-digit odds in blue, everything between in the plain
     ink.  Applied to the text colour only; the cell keeps the
     racecard's ground. */
  /* Half-and-half 勝率 (owner order 2026-12-10: "とりあえず半々で
     混ぜて", "アプリに出していいよ"): the original's win probability
     and the market's (1 / win odds) mixed 50:50 on the log scale,
     re-normalised over the runners — P ∝ sqrt(p_original / odds).
     Walk-forward on 2026-12-07..09 (NAR, 143 races) this was closer
     to the actual win rates than either side alone (log loss lower
     than the odds alone on all three days).  It follows the live
     odds, so it moves with them.  Returns null when any runner
     lacks odds or an original probability.  (The 狙い rule that
     used to read this mix — mixed 勝率 × odds ≥ 1 at under 10x
     odds — was retired on 2026-12-16: the 買い / 狙い displays
     now follow the day's 厳選 pick, see loadSeisenPick.) */
  var BLEND_MARKS = ['◎', '○', '▲', '△', '☆'];
  /* 中央 mix by time to the off (owner, 2026-12-11: "はい").  Checked on
     past 中央 races the same day: against the 8-10 a.m. odds the
     original added information (87 races: ◎ 33.3% vs the morning
     favourite 27.6%; best mix odds × original^0.3-0.5), but against
     the closing odds it added none (698 races: any share of the
     original made the log loss worse).  So 中央 is P ∝ (1/odds) ·
     p_original^w with w = 0.4 two hours or more before the off,
     falling in a straight line to 0 at the off (the marks then follow
     the market).  地方 keeps the half-and-half mix. */
  var JRA_MORNING_WEIGHT = 0.4;
  var JRA_FADE_MINUTES = 120;
  function minutesToOff(detail) {
    var t = String((detail && (detail.startTime || detail.scheduledStartTime)) || '');
    if (!/^\d{1,2}:\d{2}$/.test(t) || !detail.date) return null;
    var off = new Date(String(detail.date) + 'T' + (t.length === 4 ? '0' + t : t) + ':00+09:00');
    return isNaN(off.getTime()) ? null : (off.getTime() - Date.now()) / 60000;
  }
  function originalWeight(detail) {
    var c = String((detail && detail.circuit) || '');
    if (c !== '中央' && c !== 'JRA') return null;  // 地方: half and half
    var m = minutesToOff(detail);
    if (m == null) return JRA_MORNING_WEIGHT;
    return JRA_MORNING_WEIGHT * Math.max(0, Math.min(1, m / JRA_FADE_MINUTES));
  }
  function blendedByNumber(rows, fpByNo, detail) {
    var scores = {}, total = 0, ok = true;
    var w = originalWeight(detail);
    rows.forEach(function (row) {
      var fp = fpByNo[row.number];
      var p = fp && typeof fp.probability === 'number' ? fp.probability : null;
      var o = typeof row.winOdds === 'number' ? row.winOdds : parseFloat(row.winOdds);
      if (!(p > 0) || !(o > 1)) { ok = false; return; }
      scores[row.number] = w == null ? Math.sqrt(p / o) : Math.pow(p, w) / o;
    });
    if (!ok || !rows.length) return null;
    Object.keys(scores).forEach(function (k) { total += scores[k]; });
    var out = {};
    rows.forEach(function (row) {
      var o = typeof row.winOdds === 'number' ? row.winOdds : parseFloat(row.winOdds);
      var b = scores[row.number] / total;
      out[row.number] = { prob: b, mark: '' };
    });
    /* Marks follow the mixed 勝率 too (owner, 2026-12-10: "半々のやつ
       反映してよ"): ◎○▲△☆ by its order, the same five marks the
       original hands out by its own probability. */
    Object.keys(out).sort(function (a, b) { return out[b].prob - out[a].prob; })
      .slice(0, BLEND_MARKS.length)
      .forEach(function (k, i) { out[k].mark = BLEND_MARKS[i]; });
    return out;
  }

  function oddsClass(odds) {
    if (odds == null) return 'odds';
    if (odds < 10) return 'odds odds-low';
    if (odds >= 100) return 'odds odds-high';
    return 'odds';
  }

  function formatOdds(odds) {
    return odds != null ? odds.toFixed(1) : '';
  }

  var app = document.getElementById('app');
  var dayCache = null; // {date, races}
  var scopeCache = null; // {date, body}
  var tripleCache = null; // {date, body|null}
  var signalsCache = null; // {date, body|null}
  var raceCache = {};  // id -> detail

  function loadDay() {
    var date = todayJst();
    if (dayCache && dayCache.date === date) return Promise.resolve(dayCache);
    return fetchJson(staticDayUrl(date)).then(function (body) {
      if (!body || !Array.isArray(body.races)) throw new Error('static day pack invalid');
      dayCache = { date: date, races: body.races };
      return dayCache;
    });
  }

  /* The day's publication scope (api-static/original-scope/
     <date>.json — the same file the posting lane reads, produced
     by the 08:40 original job).  Resolves to null when the file
     does not exist yet or cannot be read; the home then falls
     back to the venue list, so the app never opens blank. */
  function loadScope() {
    var date = todayJst();
    if (scopeCache && scopeCache.date === date) return Promise.resolve(scopeCache.body);
    return fetchJson(staticScopeUrl(date)).then(function (body) {
      if (!body || typeof body !== 'object' || !body.races) return null;
      scopeCache = { date: date, body: body };
      return body;
    }).catch(function () { return null; });
  }

  /* The day's 厳選 pick for one race (2026-12-16, owner order:
     the 買い / 狙い displays follow the 厳選 standard).  The
     scope file's seisen block carries the pick ({horseNumber,
     horseName, category, plan}); a race without one gets no
     買い anywhere in the app. */
  function seisenPickOf(scope, id) {
    var e = scope && scope.races && scope.races[String(id || '')];
    if (!e || !e.seisen || !(Number(e.seisen.horseNumber) > 0)) return null;
    return e.seisen;
  }
  function loadSeisenPick(id) {
    return loadScope().then(function (scope) { return seisenPickOf(scope, id); });
  }
  /* The race's ◎ as a place bet (owner order 2026-12-16:
     "複勝をだして" — "全てのレース"): every race shows the
     ◎'s 複勝 wherever the app shows bets (the racecard's
     買い目 line and the bets page), whether the race is a
     厳選 pick or not.  The ◎ is the one the card itself
     shows: the original's when the pack carries a fourPillar
     block, the issued marks otherwise.  A scratched ◎, and a
     高知 "消し" ◎, show nothing.  A plan that already
     carries a 複勝 is left as-is — the place bet is never
     shown twice (see seisenHasPlace). */
  function honmeiPlace(detail) {
    var names = {}, scratched = {};
    (detail.horses || []).forEach(function (h) {
      if (!h) return;
      names[Number(h.horseNumber)] = String(h.name || '');
      if (h.scratched) scratched[Number(h.horseNumber)] = true;
    });
    var fp = fourPillarByNumber(detail);
    var num = null;
    Object.keys(fp).forEach(function (k) {
      if (fp[k] && fp[k].mark === '◎') num = Number(k);
    });
    if (num == null) {
      var marks = marksByNumber(detail);
      Object.keys(marks).forEach(function (k) {
        if (marks[k] === '◎') num = Number(k);
      });
    }
    if (num == null || scratched[num] || isKeshi(detail, num)) return null;
    return { number: num, name: names[num] || '' };
  }
  function seisenHasPlace(pick) {
    return (Array.isArray(pick && pick.plan) ? pick.plan : [])
      .some(function (p) { return String((p && p.kind) || '') === '複勝'; });
  }

  /* A 厳選 pick's plan as text lines: "単勝 5番". */
  function seisenPlanText(pick) {
    var lines = [];
    (Array.isArray(pick.plan) ? pick.plan : []).forEach(function (p) {
      var combos = (Array.isArray(p.combos) ? p.combos : []).map(function (c) {
        return (Array.isArray(c) ? c : [c]).map(String).join('-') + '番';
      });
      if (combos.length) lines.push(String(p.kind || '') + ' ' + combos.join('・'));
    });
    return lines;
  }

  /* The day's triple-umantan product file, or null when the
     product is not on sale today (a missing file is a normal
     state).  The home's triple frame is judged by this file's
     existence, not by the scope categories (2026-12-07: the
     scope file tags only the publication categories, so the
     triple legs carry no category and the frame never
     rendered). */
  function loadTriple() {
    var date = todayJst();
    if (tripleCache && tripleCache.date === date) return Promise.resolve(tripleCache.body);
    return fetchJson(staticTripleUrl(date)).then(function (body) {
      var ok = body && typeof body === 'object' && Array.isArray(body.races) ? body : null;
      tripleCache = { date: date, body: ok };
      return ok;
    }).catch(function () {
      tripleCache = { date: date, body: null };
      return null;
    });
  }

  /* The day's 信号馬 file (api-static/signals/<date>.json, built
     by scripts/arvexq_signals_build.py from two validated signals:
     a lone front-runner, and front-running types on a day whose
     early races swung sharply front-favouring).  Only horses in
     the validated 10-20x win band are listed, each with a role:
     "win" (単勝向き) or "winPlace" (単勝・紐向き).  A missing
     file simply means no signal horses today.  The card-based
     entries are there from the morning; the bias-shift entries
     join once the venue's early races are settled. */
  function loadSignals() {
    var date = todayJst();
    if (signalsCache && signalsCache.date === date) return Promise.resolve(signalsCache.body);
    return fetchJson(staticSignalsUrl(date)).then(function (body) {
      var ok = body && typeof body === 'object' && body.races ? body : null;
      signalsCache = { date: date, body: ok };
      return ok;
    }).catch(function () {
      signalsCache = { date: date, body: null };
      return null;
    });
  }
  function signalEntries(signals, id) {
    var rows = signals && signals.races && signals.races[String(id || '')];
    return Array.isArray(rows) ? rows : [];
  }
  /* Append the race's signal badges (full form) to a list row.
     Used on rows that carry no 買い目 of their own; the venue
     race list instead goes through fillAimChip, which keeps a
     signal horse inside the plan from being shown twice. */
  function fillSignalBadges(container, id) {
    loadSignals().then(function (signals) {
      signalEntries(signals, id).forEach(function (e) {
        container.appendChild(signalBadge(e));
      });
    }).catch(function () { /* no signals file: nothing to add */ });
  }
  /* One glanceable badge per signal horse: purple 単 for
     win-only, magenta 単・紐 for win-and-place.  (Owner,
     2026-12-15: the first colours — red and blue — read as the
     買い chip and the 売れてる chip sitting next to them, so
     the badge family moved to purple / magenta, which no other
     list chip uses.)  Inline styles follow the next-race chip
     precedent, so styles.css stays untouched. */
  /* The 期待値馬 explanation (owner, 2026-12-15): wherever the
     frame appears, one short line says what the mark means —
     the mark is for a horse with positive expected value; 単 is
     win-oriented, 単・紐 is for both win and place (紐). */
  var SIGNAL_NOTE_TEXT = '期待値馬は、期待値のある馬に出る印です。「単」は単勝向き、「単・紐」は単勝と紐の両方向きです。';
  function signalNote() {
    var p = el('p', 'signal-note', SIGNAL_NOTE_TEXT);
    p.style.fontSize = '12px';
    p.style.color = '#555';
    p.style.margin = '4px 0 8px';
    p.style.lineHeight = '1.5';
    return p;
  }
  function signalBadge(entry, compact) {
    var both = entry && entry.role === 'winPlace';
    var label = both ? '単・紐' : '単';
    var b = el('span', null, compact ? String(entry.number) + ' ' + label
      : '期待値 ' + String(entry.number) + '番 ' + label);
    b.style.display = 'inline-block';
    b.style.background = both ? '#c2185b' : '#7b1fa2';
    b.style.color = '#ffffff';
    b.style.fontWeight = '700';
    b.style.fontSize = '11px';
    b.style.borderRadius = '10px';
    b.style.padding = '1px 8px';
    b.style.marginLeft = compact ? '2px' : '6px';
    if (compact) b.style.marginRight = '2px';
    return b;
  }

  function renderMessage(text) {
    app.textContent = '';
    app.appendChild(el('p', 'message', text));
  }

  /* Jushoshiki (multi-race win): home tags -> per-product race
     list -> the normal racecard (#/r/<raceId>).  The target races
     are fixed by the data files (built from the published JRA /
     NAR designations); the client never guesses them.  Under each
     race the WIN5 list shows the whole candidate pool the
     published plans were narrowed from (2026-12-05, user order —
     see win5PlanRunners): the main-line plan's horses merged
     with the horses only the high-payout plan carries, in
     market-rank order; a horse the narrowed plan itself buys
     reads normally, a pool-only horse is dimmed.  The triple
     list shows the plans' pairs instead (2026-12-07, user
     order — see triplePlanPairs): the narrowed plan's pairs
     grouped by axis horse, pool-only pairs dimmed.
     A WIN5 file without plans falls back to
     the forecast's own runners: the data file's "selected"
     runners (horses the review judged able to win although their
     win probability is low, each with its reason) merged with
     each race's top win-probability runner (the data file's
     "honsen").  A triple file without plans falls back to
     grouping the per-race "selected" pairs by axis horse.  On the WIN5 list, a runner that
     carries a forecast mark (the data file's "mark") shows it
     beside its name; the triple list shows no marks.
     A data file that does not exist means the product is not on
     sale today, which is a normal state, not an error. */
  function renderJushoshikiTags() {
    var nav = el('nav', 'jushoshiki-tags');
    var win5 = el('a', 'jushoshiki-chip jushoshiki-chip-win5', 'WIN5');
    win5.href = '#/win5';
    nav.appendChild(win5);
    var triple = el('a', 'jushoshiki-chip jushoshiki-chip-triple', 'トリプル馬単');
    triple.href = '#/triple';
    nav.appendChild(triple);
    app.appendChild(nav);
  }

  /* Circuit colour class: central (JRA) and local (NAR) get
     distinct hues on the home screen (section band and venue
     rows) so the two circuits read apart at a glance.  WIN5 is
     a central product and triple-umantan a local one, so the
     home tags above carry the same circuit colours. */
  function circuitClass(circuit) {
    if (circuit === '中央') return 'circuit-jra';
    if (circuit === '地方') return 'circuit-nar';
    return '';
  }

  /* The race line of a jushoshiki list item; it links to the
     normal racecard.  The selected runners sit under it, inside
     the same list item. */
  function jushoshikiRaceLink(race) {
    var a = el('a');
    a.href = '#/r/' + encodeURIComponent(String(race.raceId || ''));
    a.appendChild(el('span', 'pick-main',
      String(race.track || '') + ' ' + String(race.raceNumber) + 'R ' + String(race.title || '')));
    a.appendChild(el('span', 'pick-sub', String(race.startTime || '')));
    return a;
  }

  function jushoshikiSelBox(mainNode, reason, extraClass) {
    var box = el('div', 'jushoshiki-sel' + (extraClass ? ' ' + extraClass : ''));
    box.appendChild(mainNode);
    if (reason) box.appendChild(el('div', 'jushoshiki-reason', String(reason)));
    return box;
  }

  function jushoshikiSelected(mainText, reason) {
    return jushoshikiSelBox(el('div', 'pick-main', mainText), reason);
  }

  /* A WIN5 runner line: "N番 ", then the runner's forecast mark
     as its own span (only when the data file gives the runner
     one; the span carries the racecard mark column's bold
     treatment), then the name and any suffix.  A runner without
     a mark gets no span and no placeholder. */
  function jushoshikiRunnerMain(number, name, mark, suffix) {
    var main = el('div', 'pick-main');
    main.appendChild(el('span', null, String(number) + '番 '));
    if (mark) main.appendChild(el('span', 'jushoshiki-mark', String(mark)));
    main.appendChild(el('span', null, String(name || '') + (suffix || '')));
    return main;
  }

  function jushoshikiShell(title) {
    app.textContent = '';
    var back = el('a', 'back', '← 一覧');
    back.href = '#/';
    app.appendChild(back);
    app.appendChild(el('h2', 'race-title', title));
  }

  /* The top runner of a WIN5 race: the runner with the highest
     win probability.  The data file carries it as "honsen", a
     copy of the candidate pool's top entry; a file without it
     falls back to that same top entry, so the list never shows
     a figure the forecast did not produce. */
  function win5Honsen(race) {
    var h = race && race.honsen;
    if (h && h.number != null && h.name) {
      return { number: h.number, name: String(h.name), winProbability: h.winProbability,
               mark: h.mark ? String(h.mark) : '' };
    }
    var best = null;
    (race && Array.isArray(race.candidates) ? race.candidates : []).forEach(function (c) {
      if (!c || c.number == null || typeof c.winProbability !== 'number') return;
      if (!best || c.winProbability > best.winProbability ||
          (c.winProbability === best.winProbability && Number(c.number) < Number(best.number))) {
        best = { number: c.number, name: String(c.name || ''), winProbability: c.winProbability,
                 mark: c.mark ? String(c.mark) : '' };
      }
    });
    return best;
  }

  /* The runners listed under one WIN5 race in a file that
     carries no published plan (the fallback; when a plan is
     present win5PlanRunners below supplies the rows instead):
     the race's top runner (win5Honsen) merged with the curated "selected"
     runners into a single list ordered by win probability
     (highest first; ties by horse number).  A runner that is
     both the top runner and a curated pick appears once, with
     the curated pick's reason.  Every row shows its win
     probability; a runner whose probability is unknown sorts
     last and shows no figure.  There is no separate main-line
     section: the top runner is simply the first row. */
  function win5Runners(race) {
    var byNumber = {};
    var rows = [];
    function add(row) {
      var key = String(row.number);
      if (byNumber[key]) return byNumber[key];
      byNumber[key] = row;
      rows.push(row);
      return row;
    }
    (race && Array.isArray(race.selected) ? race.selected : []).forEach(function (s) {
      if (!s || s.number == null) return;
      add({
        number: s.number,
        name: String(s.name || ''),
        mark: s.mark ? String(s.mark) : '',
        winProbability: typeof s.winProb === 'number' ? s.winProb
          : (typeof s.winProbability === 'number' ? s.winProbability : null),
        reason: s.reason ? String(s.reason) : null
      });
    });
    var h = win5Honsen(race);
    if (h) {
      var row = add({
        number: h.number,
        name: h.name,
        mark: h.mark,
        winProbability: typeof h.winProbability === 'number' ? h.winProbability : null,
        reason: null
      });
      if (!row.name) row.name = h.name;
      if (!row.mark && h.mark) row.mark = h.mark;
      if (row.winProbability == null && typeof h.winProbability === 'number') {
        row.winProbability = h.winProbability;
      }
    }
    rows.sort(function (a, b) {
      var pa = a.winProbability == null ? -1 : a.winProbability;
      var pb = b.winProbability == null ? -1 : b.winProbability;
      if (pb !== pa) return pb - pa;
      return Number(a.number) - Number(b.number);
    });
    return rows;
  }

  /* The runners listed under one WIN5 race when the file
     carries the published plans: the whole candidate pool the
     plans were narrowed from — the main-line plan's picks merged
     with the picks only the high-payout plan carries (2026-12-05,
     user order "アプリは絞る前のやつ出してよ、全部入れたやつ").
     The rows are ordered by market rank (the picks' "rank",
     falling back to "marketProbability") — the order of likely
     winners (same-day user order "来そうな順"), not by plan
     order.  A row the narrowed (main-line) plan itself buys
     carries poolOnly=false and reads normally; a pool-only row
     carries poolOnly=true and the caller dims it.  The narrowed
     plan alone is what the bets page (#/win5/bets) shows.
     Returns null when the file carries no usable plan, so the
     caller falls back to win5Runners. */
  function win5PlanRunners(race, body) {
    var plans = body && body.plans ? body.plans : null;
    var honsen = plans && plans.honsen && Array.isArray(plans.honsen.legs) ? plans.honsen
      : (body && body.plan && Array.isArray(body.plan.legs) ? body.plan : null);
    if (!honsen) return null;
    function legOf(plan) {
      if (!plan || !Array.isArray(plan.legs)) return null;
      for (var i = 0; i < plan.legs.length; i++) {
        if (String(plan.legs[i].raceId) === String(race.raceId)) return plan.legs[i];
      }
      return null;
    }
    var hLeg = legOf(honsen);
    if (!hLeg) return null;
    var hpLeg = plans && plans.highPayout ? legOf(plans.highPayout) : null;
    var rows = [];
    var byNumber = {};
    function add(pk, poolOnly) {
      if (!pk || pk.number == null) return;
      var key = String(pk.number);
      if (byNumber[key]) {
        if (!poolOnly) byNumber[key].poolOnly = false;
        return;
      }
      var row = {
        number: pk.number,
        name: String(pk.name || ''),
        mark: pk.mark ? String(pk.mark) : '',
        winProbability: typeof pk.winProbability === 'number' ? pk.winProbability : null,
        marketProbability: typeof pk.marketProbability === 'number' ? pk.marketProbability : null,
        rank: typeof pk.rank === 'number' ? pk.rank : null,
        reason: pk.reason ? String(pk.reason) : null,
        poolOnly: !!poolOnly,
        seq: rows.length
      };
      byNumber[key] = row;
      rows.push(row);
    }
    (Array.isArray(hLeg.picks) ? hLeg.picks : []).forEach(function (pk) { add(pk, false); });
    if (hpLeg) {
      (Array.isArray(hpLeg.picks) ? hpLeg.picks : []).forEach(function (pk) { add(pk, true); });
    }
    rows.sort(function (a, b) {
      var ra = a.rank == null ? Infinity : a.rank;
      var rb = b.rank == null ? Infinity : b.rank;
      if (ra !== rb) return ra - rb;
      var ma = a.marketProbability == null ? -1 : a.marketProbability;
      var mb = b.marketProbability == null ? -1 : b.marketProbability;
      if (mb !== ma) return mb - ma;
      return a.seq - b.seq;
    });
    return rows;
  }

  function renderWin5List() {
    fetchJson(staticWin5Url(todayJst())).then(function (body) {
      var races = body && Array.isArray(body.races) ? body.races : [];
      if (races.length !== 5) {
        jushoshikiShell('WIN5');
        app.appendChild(el('p', 'jushoshiki-none', 'WIN5：本日対象なし'));
        return;
      }
      jushoshikiShell('WIN5');
      app.appendChild(betTag('#/win5/bets'));
      var list = el('ul', 'pick-list');
      races.forEach(function (race) {
        var li = el('li');
        li.appendChild(jushoshikiRaceLink(race));
        var rows = win5PlanRunners(race, body) || win5Runners(race);
        rows.forEach(function (r) {
          /* the big % is the estimate the plan is ordered by
             (original and odds mixed, as the app's 勝率); the
             original's own % stays in the reason (owner 2026-12-12) */
          var pct = formatProb(r.marketProbability != null ? r.marketProbability : r.winProbability);
          li.appendChild(jushoshikiSelBox(
            jushoshikiRunnerMain(r.number, r.name, r.mark,
              pct ? ' ' + pct : ''), r.reason,
            r.poolOnly ? 'jushoshiki-sel-high' : null));
        });
        list.appendChild(li);
      });
      app.appendChild(list);
      /* The list closes with the published plan's total points
         and purchase amount (2026-12-04, user order "全部の点数、
         金額だして") — the same total the X post and the bets
         screen carry.  A file without a plan shows no total. */
      var plan = body && body.plan;
      if (plan && plan.points) {
        app.appendChild(el('p', 'bets-sum',
          '合計 ' + plan.points + '点（' + (plan.points * 100).toLocaleString('ja-JP') + '円）'));
      }
    }).catch(function () {
      jushoshikiShell('WIN5');
      app.appendChild(el('p', 'jushoshiki-none', 'WIN5：本日対象なし'));
    });
  }

  /* The pairs listed under one triple-umantan race when the
     file carries the published plans (2026-12-07, user order:
     the list used to line up the pool's horse numbers dotted,
     exactly like the WIN5 list, so the pairs being bought were
     invisible — "ボックス買い？なんかウィン5みたいになってる
     けど", then the pair-group sample was approved in chat and
     the fix ordered).  The narrowed (main-line) plan's pairs
     are grouped by their axis (first) horse, one line per axis
     in the plan's priority order — "3-6.2" is axis 3 with
     seconds 6 and 2 — the same grouping the bets page and the
     X post use.  The pairs only the wider pool carries (the
     main-line ∪ high-payout union minus the main-line plan)
     follow on one dimmed line, "候補のみ：2-3、3-13", in the
     high-payout plan's order.  Returns null when the file
     carries no usable plan, so the caller falls back to the
     per-race "selected" pair grouping. */
  /* The posted triple plan is the original one (オリジナル×オッズ,
     2026-12-08); the market-only honsen is the fallback. */
  function triplePostedPlan(plans) {
    if (!plans) return null;
    if (plans.original && Array.isArray(plans.original.legs)) return plans.original;
    if (plans.honsen && Array.isArray(plans.honsen.legs)) return plans.honsen;
    return null;
  }

  function triplePlanPairs(race, body) {
    var plans = body && body.plans ? body.plans : null;
    var honsen = triplePostedPlan(plans);
    if (!honsen) return null;
    function legOf(plan) {
      if (!plan || !Array.isArray(plan.legs)) return null;
      for (var i = 0; i < plan.legs.length; i++) {
        if (String(plan.legs[i].raceId) === String(race.raceId)) return plan.legs[i];
      }
      return null;
    }
    var hLeg = legOf(honsen);
    if (!hLeg || !Array.isArray(hLeg.pairs)) return null;
    var inPlan = {};
    hLeg.pairs.forEach(function (pr) {
      if (pr) inPlan[String(pr.firstNumber) + '-' + String(pr.secondNumber)] = true;
    });
    var groups = [], byAxis = {};
    hLeg.pairs.forEach(function (pr) {
      if (!pr) return;
      var a = Number(pr.firstNumber);
      if (!byAxis[a]) { byAxis[a] = { axis: a, seconds: [] }; groups.push(byAxis[a]); }
      byAxis[a].seconds.push(Number(pr.secondNumber));
    });
    var poolOnly = [];
    var hpLeg = legOf(plans.highPayout);
    if (hpLeg && Array.isArray(hpLeg.pairs)) {
      hpLeg.pairs.forEach(function (pr) {
        if (!pr) return;
        var key = String(pr.firstNumber) + '-' + String(pr.secondNumber);
        if (!inPlan[key]) poolOnly.push([Number(pr.firstNumber), Number(pr.secondNumber)]);
      });
    }
    return { groups: groups, poolOnly: poolOnly };
  }

  /* 除外・取消 on the triple screens (2026-12-11, owner order):
     the plan file freezes once its formal post is due, so a
     horse excluded after that stays in the printed pairs; the
     screens still have to say the horse is out.  The official
     odds feed lists only horses still running — a candidate
     with no row in the newest feed, or a row flagged scratched,
     is out (the same rule the plan builder applies).  A feed
     no newer than the plan's own odds stamp judges only its
     flagged rows.  Display only: the plan is never changed
     here.  Resolves to {raceId: {number: name}}. */
  function tripleScratchMap(body) {
    var races = body && Array.isArray(body.races) ? body.races : [];
    var out = {};
    return Promise.all(races.map(function (race) {
      var id = String(race.raceId || '');
      var cand = {};
      (Array.isArray(race.candidates) ? race.candidates : []).forEach(function (c) {
        if (c) cand[Number(c.number)] = String(c.name || '');
      });
      if (!Object.keys(cand).length) return Promise.resolve();
      return fetchJson(staticLiveOddsUrl(id)).then(function (live) {
        if (!live || !live.ok || String(live.race_id || '') !== id) return;
        var rows = Array.isArray(live.odds) ? live.odds : [];
        var seen = {};
        rows.forEach(function (o) {
          if (o && o.horse_no != null) seen[Number(o.horse_no)] = o;
        });
        if (!Object.keys(seen).length) return;
        var liveAt = new Date(String(live.oddsUpdatedAt || ''));
        var planAt = null;
        var stamp = String(race.oddsUpdatedAt || '');
        if (/^\d{1,2}:\d{2}/.test(stamp) && body.date) {
          var pd = new Date(String(body.date) + 'T'
            + (stamp.length === 5 ? stamp + ':00' : stamp) + '+09:00');
          if (!isNaN(pd.getTime())) planAt = pd;
        }
        var judgeMissing = !(planAt && !isNaN(liveAt.getTime())
          && liveAt.getTime() <= planAt.getTime());
        var m = {};
        Object.keys(cand).forEach(function (k) {
          var o = seen[k];
          if (o ? o.scratched : judgeMissing) m[k] = cand[k];
        });
        if (Object.keys(m).length) out[id] = m;
      }, function () {});
    })).then(function () { return out; });
  }

  function renderTripleList() {
    fetchJson(staticTripleUrl(todayJst())).then(function (body) {
      var races = body && Array.isArray(body.races) ? body.races : [];
      if (races.length !== 3 || !body.venue) {
        jushoshikiShell('トリプル馬単');
        app.appendChild(el('p', 'jushoshiki-none', 'トリプル馬単：本日は対象開催なし'));
        return;
      }
      jushoshikiShell('トリプル馬単（' + String(body.venue) + '）');
      /* The plan follows the latest odds until its formal post
         (2026-12-10); say which odds it was built from. */
      /* トリプル馬単 carryover (2026-12-10): the 南関東 official
         page's amount for this venue, saved by the triple jobs.  A
         carried-over pool is added to what the takeout leaves, so
         the bet pays more on average that day. */
      var coBox = el('p', 'triple-carryover');
      app.appendChild(coBox);
      fetchJson(arvexqBasePath() + 'api-static/triple-carryover/' + encodeURIComponent(todayJst()) + '.json')
        .then(function (co) {
          var y = co && co.venues ? co.venues[String(body.venue)] : undefined;
          if (typeof y !== 'number') { coBox.remove(); return; }
          if (y > 0) {
            coBox.textContent = 'キャリーオーバー発生中：' + Math.floor(y / 10000).toLocaleString('ja-JP') + '万円（いつもより払戻が増える日）';
            coBox.className = 'triple-carryover on';
          } else {
            coBox.textContent = 'キャリーオーバー：なし';
          }
        }, function () { coBox.remove(); });
      var tStamp = String((races[0] && races[0].oddsUpdatedAt) || '');
      if (/^\d{1,2}:\d{2}/.test(tStamp)) {
        app.appendChild(el('p', 'odds-time', 'オッズ ' + tStamp.slice(0, 5) + '時点で組んだ買い目'));
      }
      /* When the file carries the published plans, each race
         below shows the pairs themselves (see triplePlanPairs):
         the narrowed plan's pairs grouped by axis horse, then
         the pool-only pairs dimmed on a 候補のみ line.  Files
         without plans fall back to grouping the per-race
         "selected" pairs by axis horse, as before. */
      var tPlans = body && body.plans ? body.plans : null;
      var tHonsen = tPlans && tPlans.honsen && Array.isArray(tPlans.honsen.legs)
        ? tPlans.honsen : null;
      var planPairsById = {};
      if (tHonsen) {
        tHonsen.legs.forEach(function (leg) {
          planPairsById[String(leg.raceId)] = Array.isArray(leg.pairs) ? leg.pairs : [];
        });
      }
      function pairsOf(race) {
        var p = planPairsById[String(race.raceId)];
        return p || (Array.isArray(race.selected) ? race.selected : []);
      }
      var list = el('ul', 'pick-list');
      var tripleItems = [];
      races.forEach(function (race) {
        var li = el('li');
        li.appendChild(jushoshikiRaceLink(race));
        var shown = {};
        tripleItems.push({ race: race, li: li, shown: shown });
        var planView = triplePlanPairs(race, body);
        if (planView) {
          /* The narrowed plan's pairs, one axis group per line
             ("3-6.2", then "6-3"), then the pairs only the
             wider pool carries on one dimmed line.  No reasons
             here: the pair lines are the list, as on the X
             post's final form. */
          planView.groups.forEach(function (g) {
            shown[g.axis] = true;
            g.seconds.forEach(function (s) { shown[s] = true; });
            li.appendChild(jushoshikiSelected(
              g.axis + '-' + g.seconds.join('.'), null));
          });
          if (planView.poolOnly.length) {
            planView.poolOnly.forEach(function (pr) {
              shown[pr[0]] = true;
              shown[pr[1]] = true;
            });
            li.appendChild(jushoshikiSelBox(
              el('div', 'pick-main', '候補のみ：' + planView.poolOnly.map(function (pr) {
                return pr[0] + '-' + pr[1];
              }).join('、')),
              null, 'jushoshiki-sel-high'));
          }
        } else {
          /* The bets and their reasons live on this list screen,
             grouped by axis horse (2026-12-03, user order: no
             separate bets-page tag, and one pair per line was hard
             to read).  The grouping is the published plan's own,
             the same grouping the X post and the bets screen use:
             pairs sharing a first horse become one line,
             "axis-second.second.second" (11-3.5.13), a reversed
             pair forms its own group, and group / opponent order
             keeps the plan's priority order.  A group's reason is
             its pairs' reasons joined, so every figure and ground
             stays in the plan's own words; the bet lines themselves
             are horse numbers only, and the reasons keep number +
             name. */
          var groups = [], byAxis = {};
          pairsOf(race).forEach(function (s) {
            var a = Number(s.firstNumber);
            if (!byAxis[a]) { byAxis[a] = { axis: a, seconds: [], reasons: [] }; groups.push(byAxis[a]); }
            byAxis[a].seconds.push(Number(s.secondNumber));
            if (s.reason) byAxis[a].reasons.push(String(s.reason));
          });
          groups.forEach(function (g) {
            shown[g.axis] = true;
            g.seconds.forEach(function (s) { shown[s] = true; });
            li.appendChild(jushoshikiSelected(
              g.axis + '-' + g.seconds.join('.') + '（' + g.seconds.length + '点）',
              g.reasons.length ? g.reasons.join('') : null));
          });
        }
        list.appendChild(li);
      });
      app.appendChild(list);
      /* 除外・取消 note under any race whose printed pairs name
         a horse the newest official odds say is out (the plan
         file itself is frozen after its formal post — see
         tripleScratchMap). */
      tripleScratchMap(body).then(function (map) {
        tripleItems.forEach(function (it) {
          var m = map[String(it.race.raceId || '')];
          if (!m) return;
          var names = [];
          Object.keys(it.shown).forEach(function (k) {
            if (m[k]) names.push(k + '番 ' + m[k]);
          });
          if (names.length) {
            it.li.appendChild(el('p', 'triple-scratch',
              '除外・取消：' + names.join('、')));
          }
        });
      });
      /* Every group carries its pair count, and the list closes
         with the total points and purchase amount (2026-12-04,
         user order "全部の点数、金額だして") — the same total the
         X post and the bets screen carry.  When the file carries
         the main-line plan, the total is the plan's own points
         and amount (its unit price is not always 100 yen);
         otherwise it is counted from the per-race pairs at
         100 yen a point, as before. */
      if (tHonsen && tHonsen.points) {
        var tUnit = Number(tHonsen.unitYen) || 100;
        var tAmount = Number(tHonsen.amount) || tHonsen.points * tUnit;
        app.appendChild(el('p', 'bets-sum',
          '合計 ' + tHonsen.points + '点（' + tAmount.toLocaleString('ja-JP') + '円）'));
      } else {
        var totalPoints = races.reduce(function (n, r) {
          return n * Math.max(1, pairsOf(r).length);
        }, 1);
        app.appendChild(el('p', 'bets-sum',
          '合計 ' + totalPoints + '点（' + (totalPoints * 100).toLocaleString('ja-JP') + '円）'));
      }
    }).catch(function () {
      jushoshikiShell('トリプル馬単');
      app.appendChild(el('p', 'jushoshiki-none', 'トリプル馬単：本日は対象開催なし'));
    });
  }

  /* Home (2026-12-07, owner decision — the app follows the
     publication shape): the day's target races in category
     frames.  厳選 / 重賞 / 高知ファイナル frames always render
     and read 本日該当レースなし on a day with no race in them;
     the WIN5 / トリプル馬単 frames render only on days the
     product has target races, with a link row into the product
     list (candidate pool / bets).  A race shows under every
     frame whose category it carries.  Out-of-scope races are
     not listed anywhere.  The triple frame is the exception
     (2026-12-07): the scope file tags only the publication
     categories, so a triple day's legs carry no category at
     all and a category test would hide the frame on every
     triple day — the frame renders whenever the day's triple
     product file is on sale (three races and a venue), with
     the link row into the product list.  Fail-soft: while the
     day's scope file does not exist yet (the 08:40 original
     job commits it) or cannot be read, the home falls back to
     the venue list (renderVenueList), so the app never opens
     blank. */
  /* Home (owner order 2026-12-08: "トリプル馬単、ウィン5は上にタグ
     厳選、重賞もタグでわけて"): a row of tags on top — 厳選, 重賞,
     高知ファイナル (on a Kochi day), WIN5 and トリプル馬単 (when on
     sale) — each opening its own list, then the day's 開催場一覧. */
  var PICK_FRAMES = [
    { key: 'seisen', title: '厳選' },
    { key: 'graded', title: '重賞' },
    { key: 'kochiFinal', title: '高知ファイナル' }
  ];
  function scopeRows(day, scope, key) {
    var rows = day.races.filter(function (r) {
      var e = ((scope || {}).races || {})[String(r.id || '')];
      return e && Array.isArray(e.categories) && e.categories.indexOf(key) !== -1;
    });
    rows.sort(function (x, y) { return String(x.startTime || '').localeCompare(String(y.startTime || '')); });
    return rows;
  }
  function renderVenues() {
    var win5 = fetchJson(staticWin5Url(todayJst())).catch(function () { return null; });
    Promise.all([loadDay(), loadScope(), loadTriple(), win5, loadSignals()]).then(function (pair) {
      var day = pair[0], scope = pair[1], triple = pair[2], w5 = pair[3], signals = pair[4];
      var tripleOnSale = !!(triple && triple.venue
        && Array.isArray(triple.races) && triple.races.length === 3);
      var win5Day = !!(w5 && Array.isArray(w5.races) && w5.races.length);
      app.textContent = '';
      app.appendChild(el('h1', 'app-title', 'ARVEXQ'));
      var nav = el('nav', 'home-tags');
      PICK_FRAMES.forEach(function (f) {
        var n = scope ? scopeRows(day, scope, f.key).length : 0;
        if (f.key === 'kochiFinal' && !n) return;
        var a = el('a', 'home-chip', f.title + (scope ? '（' + n + '）' : ''));
        a.href = '#/p/' + f.key;
        nav.appendChild(a);
      });
      if (win5Day) {
        var w = el('a', 'home-chip home-chip-win5', 'WIN5');
        w.href = '#/win5';
        nav.appendChild(w);
      }
      if (tripleOnSale) {
        var t = el('a', 'home-chip home-chip-triple', 'トリプル馬単');
        t.href = '#/triple';
        nav.appendChild(t);
      }
      /* 信号馬 frame: only on days that actually have signal
         horses (owner, 2026-12-15); the count is horses, and the
         list itself shows each horse's role badge. */
      var signalCount = 0;
      if (signals && signals.races) {
        Object.keys(signals.races).forEach(function (k) {
          signalCount += (signals.races[k] || []).length;
        });
      }
      if (signalCount) {
        var s = el('a', 'home-chip home-chip-signal', '期待値馬（' + signalCount + '）');
        s.href = '#/signals';
        nav.appendChild(s);
      }
      app.appendChild(nav);
      if (signalCount) app.appendChild(signalNote());
      app.appendChild(el('h2', 'section-title', '開催場一覧'));
      appendVenueSections(day);
      if (!day.races.length) renderMessage('本日のレース情報がありません');
    }).catch(function () {
      renderMessage('本日のレース情報がありません');
    });
  }

  /* One pick category's list (#/p/<key>). */
  function renderPickList(key) {
    var frame = PICK_FRAMES.filter(function (f) { return f.key === key; })[0];
    if (!frame) { renderVenues(); return; }
    Promise.all([loadDay(), loadScope()]).then(function (pair) {
      var day = pair[0], scope = pair[1];
      app.textContent = '';
      var back = el('a', 'back', '← ホーム');
      back.href = '#/';
      app.appendChild(back);
      app.appendChild(el('h2', 'race-title', frame.title));
      var rows = scope ? scopeRows(day, scope, key) : [];
      if (!rows.length) {
        app.appendChild(el('p', 'jushoshiki-none', scope ? '本日該当レースなし' : 'まだ選定前です（毎朝8時すぎに決まります）'));
        return;
      }
      var list = el('ul', 'pick-list');
      rows.forEach(function (r) {
        var a = el('a');
        a.href = '#/r/' + encodeURIComponent(String(r.id || ''));
        a.appendChild(el('span', 'pick-main',
          String(r.track || '') + ' ' + String(r.raceNumber) + 'R ' + String(r.title || '')));
        a.appendChild(el('span', 'pick-sub', String(r.startTime || '')));
        fillSignalBadges(a, r.id);
        var li = el('li');
        li.appendChild(a);
        list.appendChild(li);
      });
      app.appendChild(list);
    }).catch(function () { renderMessage('本日のレース情報がありません'); });
  }

  /* The day's 信号馬 list (#/signals): every signal horse, by
     post time, with its role badge and current win odds.  Reached
     from the home chip, which renders only when the day has
     signal horses at all. */
  function renderSignalList() {
    Promise.all([loadDay(), loadSignals()]).then(function (pair) {
      var day = pair[0], signals = pair[1];
      app.textContent = '';
      var back = el('a', 'back', '← ホーム');
      back.href = '#/';
      app.appendChild(back);
      app.appendChild(el('h2', 'race-title', '期待値馬'));
      app.appendChild(signalNote());
      var byId = {};
      (day.races || []).forEach(function (r) { byId[String(r.id || '')] = r; });
      var rows = [];
      if (signals && signals.races) {
        Object.keys(signals.races).forEach(function (id) {
          (signals.races[id] || []).forEach(function (e) {
            rows.push({ race: byId[id] || { id: id }, entry: e });
          });
        });
      }
      rows.sort(function (x, y) {
        return String(x.race.startTime || '').localeCompare(String(y.race.startTime || ''));
      });
      if (!rows.length) {
        app.appendChild(el('p', 'jushoshiki-none', '本日該当なし'));
        return;
      }
      var list = el('ul', 'pick-list');
      rows.forEach(function (row) {
        var r = row.race, e = row.entry;
        var a = el('a');
        a.href = '#/r/' + encodeURIComponent(String(r.id || ''));
        a.appendChild(el('span', 'pick-main',
          String(r.track || '') + ' ' + String(r.raceNumber) + 'R ' + String(r.title || '')));
        var sub = el('span', 'pick-sub', String(r.startTime || ''));
        a.appendChild(sub);
        a.appendChild(signalBadge(e));
        a.appendChild(el('span', 'pick-main',
          ' ' + String(e.number) + '番 ' + String(e.name || '') +
          (e.winOdds ? '（単勝' + String(e.winOdds) + '倍）' : '')));
        var li = el('li');
        li.appendChild(a);
        list.appendChild(li);
      });
      app.appendChild(list);
    }).catch(function () { renderMessage('レース情報がありません'); });
  }

  /* Every venue of the day, grouped by circuit (中央 first). */
  function appendVenueSections(day) {
    var circuits = [];
    day.races.forEach(function (r) {
      var c = String(r.circuit || '');
      if (circuits.indexOf(c) === -1) circuits.push(c);
    });
    circuits.sort(function (a, b) {
      var order = { '中央': 0, '地方': 1 };
      var oa = order[a] != null ? order[a] : 2;
      var ob = order[b] != null ? order[b] : 2;
      return oa - ob;
    });
    circuits.forEach(function (circuit) {
      var cc = circuitClass(circuit);
      app.appendChild(el('h3', 'section-title' + (cc ? ' ' + cc : ''), circuit));
      var list = el('ul', 'pick-list venue-list' + (cc ? ' ' + cc : ''));
      var seen = [];
      day.races.forEach(function (r) {
        if (String(r.circuit || '') !== circuit) return;
        var track = String(r.track || '');
        if (seen.indexOf(track) !== -1) return;
        seen.push(track);
        var n = day.races.filter(function (x) {
          return String(x.circuit || '') === circuit && String(x.track || '') === track;
        }).length;
        var a = el('a');
        a.href = '#/v/' + encodeURIComponent(circuit) + '/' + encodeURIComponent(track);
        a.appendChild(el('span', 'pick-main', track));
        a.appendChild(el('span', 'pick-sub', n + 'レース'));
        var li = el('li');
        li.appendChild(a);
        list.appendChild(li);
      });
      app.appendChild(list);
    });
  }

  /* The pre-scope home: every venue of the day, by circuit.
     Kept only as the fail-soft fallback for the hours before
     the day's scope file exists (see renderVenues). */
  function renderVenueList(day) {
    {
      app.textContent = '';
      app.appendChild(el('h1', 'app-title', 'ARVEXQ'));
      renderJushoshikiTags();
      var circuits = [];
      day.races.forEach(function (r) {
        var c = String(r.circuit || '');
        if (circuits.indexOf(c) === -1) circuits.push(c);
      });
      circuits.sort(function (a, b) {
        var order = { '中央': 0, '地方': 1 };
        var oa = order[a] != null ? order[a] : 2;
        var ob = order[b] != null ? order[b] : 2;
        return oa - ob;
      });
      circuits.forEach(function (circuit) {
        var cc = circuitClass(circuit);
        app.appendChild(el('h2', 'section-title' + (cc ? ' ' + cc : ''), circuit));
        var list = el('ul', 'pick-list venue-list' + (cc ? ' ' + cc : ''));
        var seen = [];
        day.races.forEach(function (r) {
          if (String(r.circuit || '') !== circuit) return;
          var track = String(r.track || '');
          if (seen.indexOf(track) !== -1) return;
          seen.push(track);
          var a = el('a');
          a.href = '#/v/' + encodeURIComponent(circuit) + '/' + encodeURIComponent(track);
          a.appendChild(el('span', 'pick-main', track));
          var li = el('li');
          li.appendChild(a);
          list.appendChild(li);
        });
        app.appendChild(list);
      });
      if (!day.races.length) renderMessage('本日のレース情報がありません');
    }
  }

  /* 買い / 見送り on the venue race list: see fillAimChip. */
  /* 高知の「消し」(2026-12-11, owner "はい"): runners whose rider
     ran down their last Kochi start in the official post-race comment
     (scripts/arvexq_kochi_flags.py).  detail.kochiFlags = {number:
     {flag, reason}}; such a runner is never 狙い. */
  var kochiFlagCache = {};
  function loadKochiFlags(id) {
    var m = /^nar-(\d{4}-\d{2}-\d{2})-高知-/.exec(String(id || ''));
    if (!m) return Promise.resolve(null);
    if (!kochiFlagCache[m[1]]) {
      kochiFlagCache[m[1]] = fetchJson(arvexqBasePath() + 'api-static/kochi-flags/' + m[1] + '.json')
        .then(function (b) { return (b && b.races) || {}; }, function () { return {}; });
    }
    return kochiFlagCache[m[1]].then(function (races) { return races[id] || null; });
  }
  /* 2026-12-12 fix: betPlan used isKeshi but it was never shipped, so
     every race card threw and showed "レース情報がありません". */
  function isKeshi(detail, num) {
    var f = detail && detail.kochiFlags && detail.kochiFlags[String(num)];
    return !!(f && (f.flag === '消し' || !f.flag));
  }
  function loadRaceWithLiveOdds(id) {
    return fetchJson(staticRaceUrl(id)).then(function (body) {
      var detail = (body && body.detail) || {};
      return fetchJson(staticLiveOddsUrl(id)).then(function (live) {
        overlayLiveOdds(detail, live);
        return detail;
      }, function () { return detail; });
    }).then(function (detail) {
      return loadKochiFlags(id).then(function (f) {
        if (f) detail.kochiFlags = f;
        return detail;
      }, function () { return detail; });
    });
  }
  /* 買い / 見送り on the venue race list (owner, 2026-12-16:
     "厳選みたいにだせよ").  The chip follows the day's 厳選
     pick: a race the scope file carries a seisen pick for shows
     "買い N番" with the pick's number; every other unsettled
     race shows "見送り", and a settled race without a pick shows
     nothing.  Until today the chip read the 狙い rule (mixed
     勝率 × odds ≥ 1 at under 10x odds, the same rule as the
     racecard's 狙い chip and the bets page); measured on
     2026-12-07..16 (447 settled races), the races that flag
     marked returned worse on every bet type than the races
     without it, so the rule is retired everywhere.  期待値馬
     badges keep their own rule (the signals file): a signal
     horse that is the 厳選 pick is drawn as the badge itself
     inside the chip, so it is not listed twice; the other
     signal horses sit beside the chip. */
  function fillAimChip(chip, id) {
    Promise.all([loadRaceWithLiveOdds(id), loadSeisenPick(id)]).then(function (pair) {
      var detail = pair[0], pick = pair[1];
      var settled = detail.result && detail.result.status === '確定';
      if (!pick && settled) { chip.remove(); return null; }
      return loadSignals().then(function (signals) {
        var entries = signalEntries(signals, id);
        var byNumber = {};
        entries.forEach(function (e) { byNumber[Number(e.number)] = e; });
        var inPlan = {};
        function numNode(n) {
          var e = byNumber[Number(n)];
          if (!e) return document.createTextNode(String(n));
          inPlan[Number(n)] = true;
          return signalBadge({ number: n, role: e.role }, true);
        }
        chip.textContent = '';
        if (!pick) {
          chip.textContent = '見送り';
          chip.className = 'aim-list-chip none';
        } else {
          chip.appendChild(document.createTextNode('買い '));
          chip.appendChild(numNode(Number(pick.horseNumber)));
          chip.appendChild(document.createTextNode('番'));
          chip.className = 'aim-list-chip';
        }
        entries.forEach(function (e) {
          if (inPlan[Number(e.number)] || !chip.parentNode) return;
          chip.parentNode.appendChild(signalBadge(e));
        });
        return detail;
      });
    }).then(function (detail) {
      if (!detail) return;
      var sk = detail.steam ? Object.keys(detail.steam).map(Number).sort(function (a, b) { return a - b; }) : [];
      if (sk.length) {
        var sc = el('span', 'aim-list-chip steam', '売れてる ' + sk.join('・') + '番');
        chip.parentNode && chip.parentNode.insertBefore(sc, chip.nextSibling);
      }
      var kk = detail.kochiFlags ? Object.keys(detail.kochiFlags).map(Number).sort(function (a, b) { return a - b; }) : [];
      if (kk.length) {
        var kc = el('span', 'aim-list-chip keshi', '消し ' + kk.join('・') + '番');
        chip.parentNode && chip.parentNode.insertBefore(kc, chip.nextSibling);
      }
    }).catch(function () { chip.remove(); });
  }
  function renderRaceList(circuit, track) {
    loadDay().then(function (day) {
      var races = day.races.filter(function (r) {
        return String(r.circuit || '') === circuit && String(r.track || '') === track;
      });
      races.sort(function (a, b) { return Number(a.raceNumber) - Number(b.raceNumber); });
      /* Next race at this venue (2026-12-04, user order "次の
         レースに色つけて"): the earliest race whose post time is
         still ahead of now.  Now is read on the JST clock (the
         same Asia/Tokyo basis as todayJst and the packs), so the
         device timezone cannot skew the pick.  The row gets a pale
         amber ground and a green 次のレース chip beside its post
         time, so the venue's next start reads at a glance.  Once
         every race has started there is no next race and nothing
         is coloured.  Inline styles follow the odds-trend page's
         precedent, so styles.css stays untouched. */
      var nowParts = new Intl.DateTimeFormat('en-US', {
        timeZone: 'Asia/Tokyo', hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
      }).formatToParts(new Date());
      var nowH = 0, nowM = 0;
      nowParts.forEach(function (p) {
        if (p.type === 'hour') nowH = Number(p.value);
        if (p.type === 'minute') nowM = Number(p.value);
      });
      var nowMin = nowH * 60 + nowM;
      var nextRace = null, nextMin = Infinity;
      races.forEach(function (r) {
        var m = /^(\d{1,2}):(\d{2})/.exec(String(r.scheduledStartTime || r.startTime || ''));
        if (!m) return;
        var mins = Number(m[1]) * 60 + Number(m[2]);
        if (mins > nowMin && mins < nextMin) { nextMin = mins; nextRace = r; }
      });
      app.textContent = '';
      var back = el('a', 'back', '← 一覧');
      back.href = '#/';
      app.appendChild(back);
      app.appendChild(el('h2', 'race-title', track));
      var list = el('ul', 'pick-list');
      races.forEach(function (r) {
        var a = el('a');
        a.href = '#/r/' + encodeURIComponent(String(r.id || ''));
        a.appendChild(el('span', 'pick-main', String(r.raceNumber) + 'R ' + String(r.title || '')));
        var sub = el('span', 'pick-sub');
        if (r === nextRace) {
          a.style.background = '#fff3cd';
          var chip = el('span', null, '次のレース');
          chip.style.display = 'inline-block';
          chip.style.background = '#2e7d32';
          chip.style.color = '#ffffff';
          chip.style.fontWeight = '700';
          chip.style.fontSize = '11px';
          chip.style.borderRadius = '10px';
          chip.style.padding = '1px 8px';
          chip.style.marginRight = '6px';
          sub.appendChild(chip);
        }
        sub.appendChild(document.createTextNode(String(r.startTime || '')));
        var aimChip = el('span', 'aim-list-chip pending', '…');
        sub.appendChild(aimChip);
        fillAimChip(aimChip, r.id);
        a.appendChild(sub);
        var li = el('li');
        li.appendChild(a);
        list.appendChild(li);
      });
      app.appendChild(list);
      if (!races.length) renderMessage('レース情報がありません');
    }).catch(function () {
      renderMessage('レース情報がありません');
    });
  }

  /* Previous / next race within the same venue on the same day,
     in the venue race list's order (race number ascending); venues
     are never crossed. The nav slots are rendered with the race and
     filled from the day pack: at the ends of the venue's card the
     slot on that side stays empty, so the other side keeps its
     place. Links use the normal hash routing (#/r/<id>), so moving
     between races never reloads the page. */
  function fillRaceNav(nav, detail, currentId) {
    loadDay().then(function (day) {
      if (!app.contains(nav)) return;
      var races = day.races.filter(function (r) {
        return String(r.circuit || '') === String(detail.circuit || '') &&
          String(r.track || '') === String(detail.track || '');
      });
      races.sort(function (a, b) { return Number(a.raceNumber) - Number(b.raceNumber); });
      var idx = -1;
      races.forEach(function (r, i) {
        if (idx === -1 && String(r.id || '') === String(currentId)) idx = i;
      });
      if (idx === -1) {
        races.forEach(function (r, i) {
          if (idx === -1 && Number(r.raceNumber) === Number(detail.raceNumber)) idx = i;
        });
      }
      if (idx === -1) return;
      if (idx > 0) {
        var prev = el('a', 'race-nav-link', '← 前のレース');
        prev.href = '#/r/' + encodeURIComponent(String(races[idx - 1].id || ''));
        nav.children[0].appendChild(prev);
      }
      if (idx < races.length - 1) {
        var next = el('a', 'race-nav-link', '次のレース →');
        next.href = '#/r/' + encodeURIComponent(String(races[idx + 1].id || ''));
        nav.children[1].appendChild(next);
      }
    }).catch(function () { /* no day pack: the nav stays empty */ });
  }


  /* おすすめ買い目 (2026-12-01): the pack's fixed plan (preRaceBet)
     on the race's bets page — the same plan the X post carries,
     shown exactly as published (2026-12-04, user order). Each
     kind's combinations are grouped by their
     axis horse (2026-12-03, user order: the regular bets get the
     triple-umantan grouping), one group per row with the kind's
     reason — the publisher's own text, the verified return, not a
     promise — under each group. Single-horse kinds show the mark
     and name. Results stay off this page (2026-12-03, user order):
     no hit flags and no payout amounts, only the plan itself and
     what it costs. */
  /* The buying structure of one ordered kind's combination set
     (2026-12-03, user spec): when the set is exactly one structure
     it is written as a single line — one dotted segment per
     finishing position joined by hyphens for a formation
     ("4-1.2.7-1.2.7.3"), the fixed horse and its partners for a
     first-place lock and for a multi ("4-1.2.7"), the two told
     apart only by the label after the kind name. A segment that
     covers the whole field reads 全. Returns { label, text }, or
     null when the set matches no structure exactly; the caller
     then uses the axis-group layout and shows no label. */
  function betStructure(kind, combos, field) {
    if (kind !== '馬単' && kind !== '3連単') return null;
    var parsed = combos.map(function (c) { return c.map(Number); });
    if (parsed.length < 2) return null;
    var len = parsed[0].length;
    if (len < 2 || len > 3) return null;
    if (parsed.some(function (c) { return c.length !== len; })) return null;
    var key = function (c) { return c.join(','); };
    var have = {};
    parsed.forEach(function (c) { have[key(c)] = true; });
    function matches(gen) {
      if (gen.length !== parsed.length) return false;
      for (var i = 0; i < gen.length; i++) if (!have[key(gen[i])]) return false;
      return true;
    }
    function build(allowed) {
      var out = [];
      (function rec(pos, cur, used) {
        if (pos === len) { out.push(cur.slice()); return; }
        allowed(pos).forEach(function (n) {
          if (used[n]) return;
          used[n] = true; cur.push(n);
          rec(pos + 1, cur, used);
          cur.pop(); used[n] = false;
        });
      })(0, [], {});
      return out;
    }
    var sets = [], all = [], allMark = {};
    for (var i = 0; i < len; i++) {
      var seen = [], mark = {};
      parsed.forEach(function (c) { if (!mark[c[i]]) { mark[c[i]] = true; seen.push(c[i]); } });
      sets.push(seen);
    }
    parsed.forEach(function (c) {
      c.forEach(function (n) { if (!allMark[n]) { allMark[n] = true; all.push(n); } });
    });
    function seg(set) {
      if (field && set.length >= field) return '全';
      return set.slice().sort(function (x, y) { return x - y; }).join('.');
    }
    // multi: one axis horse that shows up in more than one
    // position, the partners filling the rest in every order
    for (var a = 0; a < all.length; a++) {
      var axis = all[a];
      var partners = all.filter(function (n) { return n !== axis; });
      if (!parsed.every(function (c) { return c.indexOf(axis) >= 0; })) continue;
      var posSeen = {};
      parsed.forEach(function (c) { posSeen[c.indexOf(axis)] = true; });
      if (Object.keys(posSeen).length < 2) continue;
      var genMulti = build(function () {
        var cand = [axis];
        partners.forEach(function (n) { cand.push(n); });
        return cand;
      }).filter(function (c) { return c.indexOf(axis) >= 0; });
      if (matches(genMulti)) return { label: 'マルチ', text: axis + '-' + seg(partners) };
    }
    // first-place lock: one horse fixed in front, the partners
    // behind it in every order
    if (sets[0].length === 1) {
      var head = sets[0][0];
      var rest = all.filter(function (n) { return n !== head; });
      var genLock = build(function (pos) { return pos === 0 ? [head] : rest; });
      if (matches(genLock)) return { label: '1着固定', text: head + '-' + seg(rest) };
    }
    // formation: the full product of the per-position candidate
    // sets, a horse never twice in one combination
    var genForm = build(function (pos) { return sets[pos]; });
    if (matches(genForm)) return { label: 'フォーメーション', text: sets.map(seg).join('-') };
    return null;
  }

  /* Group one kind's combinations by their axis horse (2026-12-03,
     user order).  Ordered kinds group by the first horse, and a
     reversed combination forms its own group ("11-3.5.13", then
     "3-11").  Unordered kinds group by the horse the combinations
     share most — the plan's axis — with every combination shown
     axis-first.  Three-horse kinds group by the first horse, one
     line per second horse ("4-1-2.7").  Single-horse combinations
     keep their mark + number + name line and always form a group
     of their own.  Returns [{ lines: [{ text, combos }] }]; the
     combinations themselves — and so the points and the money —
     are untouched, only the layout changes. */
  function betGroups(kind, combos, marks, names) {
    var ordered = kind === '馬単' || kind === '3連単';
    var parsed = combos.map(function (c) { return c.map(Number); });
    if (parsed.some(function (nums) { return nums.length > 3; })) {
      return parsed.map(function (nums) {
        return { lines: [{ text: nums.join('-'), combos: [nums] }] };
      });
    }
    var axis = null;
    if (!ordered && parsed.length && parsed[0].length > 1) {
      var freq = {};
      parsed.forEach(function (nums) { nums.forEach(function (n) { freq[n] = (freq[n] || 0) + 1; }); });
      axis = parsed[0][0];
      Object.keys(freq).forEach(function (n) { if (freq[n] > freq[axis]) axis = Number(n); });
    }
    var groups = [], byKey = {};
    function slot(key, head) {
      if (!byKey[key]) {
        byKey[key] = { head: head, partners: [], pairCombos: [], subs: [], subByKey: {}, singles: [] };
        groups.push(byKey[key]);
      }
      return byKey[key];
    }
    parsed.forEach(function (nums) {
      if (nums.length === 1) {
        slot('s' + nums[0], nums[0]).singles.push({
          text: (marks[nums[0]] || '') + nums[0] + ' ' + (names[nums[0]] || ''), combos: [nums]
        });
        return;
      }
      if (!ordered && axis != null && nums[0] !== axis && nums.indexOf(axis) >= 0)
        nums = [axis].concat(nums.filter(function (n) { return n !== axis; }));
      var group = slot('h' + nums[0], nums[0]);
      if (nums.length === 2) {
        if (group.partners.indexOf(nums[1]) < 0) group.partners.push(nums[1]);
        group.pairCombos.push(nums);
      } else {
        var key = String(nums[1]);
        if (!group.subByKey[key]) {
          group.subByKey[key] = { second: nums[1], thirds: [], combos: [] };
          group.subs.push(group.subByKey[key]);
        }
        var sub = group.subByKey[key];
        if (sub.thirds.indexOf(nums[2]) < 0) sub.thirds.push(nums[2]);
        sub.combos.push(nums);
      }
    });
    return groups.map(function (g) {
      var lines = g.singles.slice();
      if (g.partners.length) lines.push({ text: g.head + '-' + g.partners.join('.'), combos: g.pairCombos });
      g.subs.forEach(function (sub) {
        lines.push({
          text: g.head + '-' + sub.second + '-' + sub.thirds.join('.'),
          combos: sub.combos
        });
      });
      return { lines: lines };
    });
  }

  function renderBets(detail) {
    /* The publisher's fixed plan only (2026-12-04, user order):
       the items of preRaceBet, exactly as published — the same
       plan the X post carries. The app never rebuilds a plan of
       its own on this page; a race with no fixed plan gets no
       bets box (the page then says so, honestly). */
    var plan = detail.preRaceBet || {};
    var bets = Array.isArray(plan.items) ? plan.items : [];
    if (!bets.length) return null;
    var marks = marksByNumber(detail);
    var names = {};
    (detail.horses || []).forEach(function (h) { if (h) names[Number(h.horseNumber)] = String(h.name || ''); });
    var box = el('section', 'bets');
    box.appendChild(el('h3', 'bets-title', 'おすすめ買い目'));
    var list = el('ul', 'bets-list');
    var total = 0;
    function noteRow(b) {
      if (!b.reason) return;
      var note = el('li', 'bets-group-note');
      note.appendChild(el('p', 'bets-note', b.reason));
      list.appendChild(note);
    }
    bets.forEach(function (b) {
      var combos = Array.isArray(b.combos) ? b.combos : [];
      if (!combos.length) return;
      total += combos.length * 100;
      /* Every kind and axis group carries its points and purchase
         amount (2026-12-04, user order "全部の点数、金額だして");
         the total line below already had both.  Purchase money
         only — no payout or hit display on this screen. */
      var st = betStructure(b.kind, combos, (detail.horses || []).length);
      if (st) {
        var sli = el('li', 'bets-row');
        sli.appendChild(el('span', 'bets-kind', b.kind + '（' + st.label + '）'));
        var scells = el('span', 'bets-combos');
        scells.appendChild(el('span', 'bets-combo',
          st.text + '（' + combos.length + '点・' + (combos.length * 100).toLocaleString('ja-JP') + '円）'));
        sli.appendChild(scells);
        list.appendChild(sli);
        noteRow(b);
        return;
      }
      betGroups(b.kind, combos, marks, names).forEach(function (g, gi) {
        var li = el('li', 'bets-row');
        li.appendChild(el('span', 'bets-kind', gi === 0 ? b.kind : ''));
        var cells = el('span', 'bets-combos');
        g.lines.forEach(function (ln) {
          cells.appendChild(el('span', 'bets-combo',
            ln.text + '（' + ln.combos.length + '点・' + (ln.combos.length * 100).toLocaleString('ja-JP') + '円）'));
        });
        li.appendChild(cells);
        list.appendChild(li);
        noteRow(b);
      });
    });
    box.appendChild(list);
    var sum = '合計 ' + (total / 100) + '点（100円ずつで' + total.toLocaleString('ja-JP') + '円）';
    box.appendChild(el('p', 'bets-sum', sum));
    return box;
  }

  /* A fourPillar-style ticket plan as a titled box: the plan
     type, its combinations in the axis-group form, and the
     builder's note.  The label is empty for the original plan
     and 'おすすめ' for the pooled plan — the bets carry no
     market / original label (user order, 2026-12-06). */
  function ticketPlanBox(plan, label) {
    if (!plan || !plan.type) return null;
    var planBox = el('div', 'fp-plan');
    planBox.appendChild(el('div', 'fp-plan-title',
      (label ? label + 'の買い目：' : '買い目：') + String(plan.type || '')));
    var comboText = '';
    if (plan.legs && plan.legs.length) {
      /* 2026-12-09: 本線（◎の複勝）＋穴（3連複1点） */
      plan.legs.forEach(function (leg) {
        var line = (leg.label ? '【' + leg.label + '】' : '') + leg.kind + ' ' +
          (leg.combos || []).map(function (c) { return c.join('-'); }).join('、') +
          '（' + (leg.combos || []).length + '点）';
        planBox.appendChild(el('div', 'fp-plan-body', line));
      });
    } else if (plan.type === '3連複流し' && plan.axis && plan.partners) {
      comboText = '軸 ' + plan.axis.join('') + ' → 相手 ' + plan.partners.join('・') + '（' + (plan.combos || []).length + '点）';
    } else if ((plan.type === '馬連' || plan.type === 'ワイド') && plan.axis) {
      comboText = plan.axis.join(' - ') + '（1点）';
    } else if (plan.type === '馬連流し' && plan.axis && plan.partners) {
      comboText = '軸 ' + plan.axis.join('') + ' → 相手 ' + plan.partners.join('・') + '（' + (plan.combos || []).length + '点）';
    } else if (plan.type === '複勝' && plan.axis) {
      comboText = plan.axis.join('') + '（1点）';
    } else if (plan.type === '3連複ボックス' && plan.partners) {
      comboText = plan.partners.join('・') + '（' + (plan.combos || []).length + '点）';
    }
    if (comboText) planBox.appendChild(el('div', 'fp-plan-body', comboText));
    if (plan.note) planBox.appendChild(el('div', 'fp-plan-note', String(plan.note)));
    return planBox;
  }

  /* The bets display (2026-12-06, user orders, final form): the
     bets are divided into the three kinds — the published
     market plan (preRaceBet), the original plan (fourPillar
     step 7) and the おすすめ plan (pooled from both forecasts'
     marks, detail.recommended) — shown as three sections in
     that order.  No market / original label is attached to a
     bet section (the user's own correction: divide them, but
     those two tags are not wanted); the おすすめ name is used
     as-is.  A section appears only when the pack carries that
     plan, and the app never builds a plan itself. */
  /* 2026-12-12 (owner: "買い目タグ復活しといて"): the race bets page is
     back — 単勝・複勝・ワイド by the rule, and 3連複 / 3連単 built from
     the marks as a small "夢枠". */
  var RACE_BETS = true;

  function betsSections(detail) {
    if (!RACE_BETS) return null;
    var wrap = el('div', 'bet-sections');
    var any = false;
    /* Original only (owner order 2026-12-08): a race with an
       original plan shows that plan alone. */
    if (detail.fourPillar && detail.fourPillar.ticketPlan) {
      var only = ticketPlanBox(detail.fourPillar.ticketPlan, '');
      if (only) { wrap.appendChild(only); return wrap; }
    }
    var market = renderBets(detail);
    if (market) { wrap.appendChild(market); any = true; }
    if (detail.fourPillar && detail.fourPillar.ticketPlan) {
      var ob = ticketPlanBox(detail.fourPillar.ticketPlan, '');
      if (ob) { wrap.appendChild(ob); any = true; }
    }
    if (detail.recommended && detail.recommended.ticketPlan) {
      var rb = ticketPlanBox(detail.recommended.ticketPlan, 'おすすめ');
      if (rb) { wrap.appendChild(rb); any = true; }
    }
    return any ? wrap : null;
  }

  /* 買い目タグ (2026-12-01, user spec): the racecard and the WIN5
     list each carry one "買い目" tag that opens a separate bets
     page (#/b/<raceId>, #/win5/bets).  The triple-umantan list
     dropped its tag on 2026-12-03 (user order): its bets and
     reasons are on the list screen itself, grouped by axis. */
  function betTag(href) {
    var nav = el('nav', 'bet-tags');
    var a = el('a', 'bet-chip', '買い目');
    a.href = href;
    nav.appendChild(a);
    return nav;
  }

  function betShell(backHref, backText, title) {
    app.textContent = '';
    var back = el('a', 'back', backText);
    back.href = backHref;
    app.appendChild(back);
    app.appendChild(el('h2', 'race-title', title));
  }


  function renderRaceBets(id) {
    var done = function (detail) {
      betShell('#/r/' + encodeURIComponent(String(id)), '← 出走表',
        String(detail.track || '') + ' ' + String(detail.raceNumber) + 'R ' + String(detail.title || '') + '　買い目');
      var slot = el('div');
      app.appendChild(slot);
      /* The bets page shows the three kinds divided into
         sections （market / original / おすすめ, 2026-12-06;
         no forecast-name labels on the bets themselves).
         (2026-12-04: the late version was removed at the user's
         order — "推移はいらない。消して".) */
      var box = raceBetsBox(detail);
      if (box) {
        slot.appendChild(box);
      } else {
        slot.appendChild(el('p', 'message', 'このレースの買い目はまだありません（印かオッズがそろっていません）'));
      }
    };
    Promise.all([loadRaceWithLiveOdds(id), loadSeisenPick(id), loadSignals()]).then(function (pair) {
      var detail = pair[0];
      raceCache[id] = detail;
      if (pair[1]) detail.seisenPick = pair[1];
      /* 買い目 gate (owner, 2026-12-20): the bets beyond the ◎'s
         複勝 are put forward only on races with an 期待値馬. */
      detail.hasSignals = signalEntries(pair[2], id).length > 0;
      done(detail);
    }).catch(function () { renderMessage('レース情報がありません'); });
  }

  function comb(n, k) {
    var r = 1;
    for (var i = 0; i < k; i++) r = r * (n - i) / (i + 1);
    return Math.round(r);
  }
  /* 買い目ページ: the ◎'s 複勝 (every race), the 厳選 pick
     and the 3連 dream slot. */
  function raceBetsBox(detail) {
    var rows = raceRows(detail), fp = fourPillarByNumber(detail);
    var blend = blendedByNumber(rows, fp, detail);
    var wrap = el('div', 'bets-page');
    /* 複勝 (owner order 2026-12-16: "複勝をだして" —
       "全てのレース"): the ◎'s place bet heads the page for
       every race, 厳選 or not, unless the 厳選 plan below
       already carries a 複勝.  It reads the marks alone, so
       it shows even when the blend (and with it the 3連
       section) cannot be built. */
    var hp = honmeiPlace(detail);
    if (hp && !(detail.seisenPick && seisenHasPlace(detail.seisenPick))) {
      var secP = el('section', 'bets-sec');
      secP.appendChild(el('h3', 'bets-h', '複勝'));
      secP.appendChild(el('p', 'bets-line',
        '複勝　' + hp.number + '番' + (hp.name ? ' ' + hp.name : '') + '（100円）'));
      wrap.appendChild(secP);
    }
    /* 買い目 gate (owner, 2026-12-20, "買い候補は期待値馬だけ"):
       the 厳選 plan and the 3連 dream slot below are put forward
       only on races carrying an 期待値馬 (the day's signals
       file).  The ◎'s 複勝 above stays on every race. */
    if (!detail.hasSignals) return wrap.children.length ? wrap : null;
    if (!blend) return wrap.children.length ? wrap : null;
    /* 厳選の買い目 (2026-12-16): the day's 厳選 pick for this
       race, nothing else — the old rule bets (確率×オッズが1以上・
       10倍未満) are retired, see fillAimChip. */
    var sec = el('section', 'bets-sec');
    sec.appendChild(el('h3', 'bets-h', '厳選の買い目'));
    var pickLines = detail.seisenPick ? seisenPlanText(detail.seisenPick) : [];
    if (pickLines.length) {
      pickLines.forEach(function (t) {
        sec.appendChild(el('p', 'bets-line', t + '（各100円）'));
      });
    } else {
      sec.appendChild(el('p', 'bets-line none', '見送り（厳選の対象外）'));
    }
    wrap.appendChild(sec);
    /* 3連 夢枠: from the marks only; the probability is the mixed
       勝率 through Harville. 6+ marks = a wide-open race, no 3連. */
    var marked = rows.filter(function (r) { return fp[r.number] && fp[r.number].mark; })
      .sort(function (a, b) { return '◎○▲△'.indexOf(fp[a.number].mark) - '◎○▲△'.indexOf(fp[b.number].mark) || fp[b.number].probability - fp[a.number].probability; });
    var sec3 = el('section', 'bets-sec');
    sec3.appendChild(el('h3', 'bets-h', '3連複・3連単（夢枠・印の馬から）'));
    var m = marked.length;
    if (m < 3) {
      sec3.appendChild(el('p', 'bets-line none', '印が2頭の堅いレース：3連系は組みません'));
    } else if (m >= 6) {
      sec3.appendChild(el('p', 'bets-line none', '印が' + m + '頭の混戦：点数がふくらむので3連系は見送り'));
    } else {
      var prob = {}, nums = [];
      rows.forEach(function (r) { if (blend[r.number]) { prob[r.number] = blend[r.number].prob; nums.push(r.number); } });
      var top3 = {}, ordered = {};
      (function rec(chosen, left, p) {
        if (chosen.length === 3) {
          var key = chosen.slice().sort(function (a, b) { return a - b; }).join('-');
          top3[key] = (top3[key] || 0) + p;
          ordered[chosen.join('>')] = p;
          return;
        }
        var rest = 0;
        left.forEach(function (n) { rest += prob[n]; });
        if (rest <= 0) return;
        left.forEach(function (n) {
          rec(chosen.concat([n]), left.filter(function (x) { return x !== n; }), p * prob[n] / rest);
        });
      })([], nums, 1);
      var mk = marked.map(function (r) { return r.number; });
      var hit3 = 0;
      for (var i = 0; i < m; i++) for (var j = i + 1; j < m; j++) for (var k = j + 1; k < m; k++) {
        hit3 += top3[[mk[i], mk[j], mk[k]].sort(function (a, b) { return a - b; }).join('-')] || 0;
      }
      var pts3 = comb(m, 3);
      sec3.appendChild(el('p', 'bets-line', '3連複　' + mk.join('・') + ' ボックス　' + pts3 + '点（' + pts3 * 100 + '円）　当たる見込み ' + pct1(hit3)));
      var head = mk[0], rest = mk.slice(1), hitT = 0, ptsT = 0;
      rest.forEach(function (b) {
        rest.forEach(function (c) {
          if (b === c) return;
          ptsT++;
          hitT += ordered[head + '>' + b + '>' + c] || 0;
        });
      });
      sec3.appendChild(el('p', 'bets-line', '3連単　' + head + '番 1着固定 → ' + rest.join('・') + '　' + ptsT + '点（' + ptsT * 100 + '円）　当たる見込み ' + pct1(hitT)));
      sec3.appendChild(el('p', 'bets-note', '3連系は控除率が高く（JRAで3連複25%・3連単27.5%）、基準で選んだ買い目ではありません。金額は決めた夢枠の中だけで。'));
    }
    wrap.appendChild(sec3);
    return wrap;
  }

  function pct1(x) { return (Math.round(x * 1000) / 10).toFixed(1) + '%'; }

  /* WIN5 bets: the published plan itself — the win5 file's
     "plan" (the main-line plan), built by
     scripts/arvexq_build_jushoshiki.py from the candidate
     pools (2026-12-04: on the normalised market probabilities),
     exactly what the X post carries.  The high-payout plan in
     "plans.highPayout" is not displayed as a plan here (2026-12-05,
     user order: two versions on screen confused readers); its
     horses appear only as dimmed pool members on the list screen
     — see win5PlanRunners.  The app builds no plan of its own here
     (2026-12-03, user order: the screen used to rebuild the plan
     with live market figures folded in, so it could disagree
     with the X post).  The screen is the bets only, in the form
     the user specified the same day: per leg a WIN number and
     the race name, the picked numbers dotted on one line, then
     each number with the reason it was picked (the reasons are
     written into the plan by the builder, from the published
     figures only). */
  function renderWin5Bets() {
    fetchJson(staticWin5Url(todayJst())).then(function (body) {
      var races = body && Array.isArray(body.races) ? body.races : [];
      var plan = body && body.plan && Array.isArray(body.plan.legs) ? body.plan : null;
      betShell('#/win5', '← WIN5', 'WIN5　買い目');
      if (races.length !== 5 || !plan || plan.legs.length !== 5) {
        app.appendChild(el('p', 'jushoshiki-none', 'WIN5：本日対象なし'));
        return;
      }
      var byId = {};
      races.forEach(function (r) { byId[String(r.raceId)] = r; });
      var box = el('section', 'bets');
      function renderPlan(p, label) {
        if (label) box.appendChild(el('h3', 'bets-title', label));
        p.legs.forEach(function (leg, i) {
          var race = byId[String(leg.raceId)] || {};
          var picks = Array.isArray(leg.picks) ? leg.picks : [];
          var sub = String(race.track || '') + String(race.raceNumber) + 'R';
          var head = 'WIN' + (i + 1) + '　' + (race.title ? String(race.title) + '（' + sub + '）' : sub)
            + '（' + picks.length + '点）';
          box.appendChild(el('h3', 'bets-title', head));
          var nums = el('p', null);
          nums.appendChild(el('span', 'bets-combo',
            picks.map(function (pk) { return String(pk.number); }).join('.')));
          box.appendChild(nums);
          picks.forEach(function (pk) {
            box.appendChild(el('div', 'pick-main', String(pk.number)));
            if (pk.reason) box.appendChild(el('div', 'jushoshiki-reason', String(pk.reason)));
          });
        });
        var unit = Number(p.unitYen) || 100;
        box.appendChild(el('p', 'bets-sum',
          '合計 ' + p.points + '点（' + (p.points * unit).toLocaleString('ja-JP') + '円）'));
      }
      renderPlan(plan, null);
      app.appendChild(box);
    }).catch(function () {
      betShell('#/win5', '← WIN5', 'WIN5　買い目');
      app.appendChild(el('p', 'jushoshiki-none', 'WIN5：本日対象なし'));
    });
  }

  /* Triple-umantan bets: the published plan itself — the
     triple-umantan file's "selected" pairs, exactly what the X post
     carries.  The app builds no plan of its own here (2026-12-03,
     user order: the screen showed a self-built 12-point plan beside
     the published 48-point one).  Pairs are grouped by their axis
     (first) horse as "axis-second.second.second" (2026-12-03, user
     order: one pair per line was hard to read); a reversed pair
     forms its own group, and group / opponent order keeps the
     plan's priority order.  The screen is the bets only: no
     explanatory note, no value tags (same user order). */
  function renderTripleBets() {
    fetchJson(staticTripleUrl(todayJst())).then(function (body) {
      var races = body && Array.isArray(body.races) ? body.races : [];
      betShell('#/triple', '← トリプル馬単', 'トリプル馬単　買い目');
      if (races.length !== 3) { app.appendChild(el('p', 'jushoshiki-none', 'トリプル馬単：本日は対象開催なし')); return; }
      var box = el('section', 'bets');
      function renderLegs(legsPairs, label) {
        if (label) box.appendChild(el('h3', 'bets-title', label));
        var points = 1;
        var list = el('ul', 'bets-list');
        races.forEach(function (race, i) {
          var picks = legsPairs[i] || [];
          points *= Math.max(1, picks.length);
          var li = el('li', 'bets-row');
          li.appendChild(el('span', 'bets-kind', (i + 1) + 'R目（' + picks.length + '点）'));
          var cells = el('span', 'bets-combos');
          cells.appendChild(el('span', 'bets-leg', String(race.track || '') + String(race.raceNumber) + 'R'));
          var groups = [], byAxis = {};
          picks.forEach(function (x) {
            var a = Number(x.firstNumber);
            if (!byAxis[a]) { byAxis[a] = { axis: a, seconds: [] }; groups.push(byAxis[a]); }
            byAxis[a].seconds.push(Number(x.secondNumber));
          });
          groups.forEach(function (g) {
            cells.appendChild(el('span', 'bets-combo', g.axis + '-' + g.seconds.join('.')));
          });
          li.appendChild(cells);
          list.appendChild(li);
        });
        box.appendChild(list);
        return points;
      }
      var plans = body && body.plans ? body.plans : null;
      var posted = triplePostedPlan(plans);
      if (posted) {
        /* The posted plan only (2026-12-05: the high-payout plan is
           not displayed; 2026-12-09: the original plan, as posted). */
        var unit = Number(posted.unitYen) || 100;
        var pts = renderLegs(posted.legs.map(function (leg) { return leg.pairs || []; }), null);
        box.appendChild(el('p', 'bets-sum', '合計 ' + pts + '点（' + (pts * unit).toLocaleString('ja-JP') + '円）'));
      } else {
        var points = renderLegs(races.map(function (race) {
          return Array.isArray(race.selected) ? race.selected : [];
        }), null);
        box.appendChild(el('p', 'bets-sum', '合計 ' + points + '点（' + (points * 100).toLocaleString('ja-JP') + '円）'));
      }
      app.appendChild(box);
      /* 除外・取消 note (see tripleScratchMap): the printed
         pairs stay as posted; a leg whose horse is out says so. */
      tripleScratchMap(body).then(function (map) {
        races.forEach(function (race, i) {
          var m = map[String(race.raceId || '')];
          if (!m) return;
          var picks = posted
            ? ((posted.legs[i] || {}).pairs || [])
            : (Array.isArray(race.selected) ? race.selected : []);
          var hit = {};
          picks.forEach(function (x) {
            [x.firstNumber, x.secondNumber].forEach(function (n) {
              if (m[Number(n)]) hit[Number(n)] = m[Number(n)];
            });
          });
          var names = Object.keys(hit).map(Number).sort(function (a, b) { return a - b; })
            .map(function (n) { return n + '番 ' + hit[n]; });
          if (names.length) {
            box.appendChild(el('p', 'triple-scratch',
              String(race.track || '') + String(race.raceNumber) + 'R 除外・取消：'
              + names.join('、')));
          }
        });
      });
    }).catch(function () {
      betShell('#/triple', '← トリプル馬単', 'トリプル馬単　買い目');
      app.appendChild(el('p', 'jushoshiki-none', 'トリプル馬単：本日は対象開催なし'));
    });
  }

  /* 更新マーク (2026-12-02, user order "アプリに更新マークつけてよ"):
     a race whose marks were re-issued after the morning publication
     says so, with the time and how, above the racecard. */
  function updateBadge(detail) {
    var rp = ((detail.preparedMeta || {}).rewritePublish) || {};
    var r = rp.oddsRemark;
    if (!r || !r.at) return null;
    var t = String(r.at).slice(11, 16);
    var box = el('div', 'update-badge');
    box.appendChild(el('span', 'update-chip', '更新'));
    box.appendChild(el('span', 'update-text', t + ' 印を倍率込みで更新（勝率・3着内率は倍率なしの予想）'));
    return box;
  }

  /* コースの回り方向 (2026-12-03, user order "右回り・左回りとかも
     分かりやすくして"). Master table grounded in the official
     course guides (JRA course pages; NAR keiba.go.jp course list):
       左回り: 東京・新潟・中京 (JRA), 盛岡・船橋・浦和・川崎 (NAR)
       右回り: 札幌・函館・福島・中山・京都・阪神・小倉 (JRA),
               門別・水沢・金沢・笠松・名古屋・園田・姫路・高知・佐賀 (NAR)
       大井 is the only both-ways course: the 1650m only has been
       left-handed since 2021, every other distance is right-handed.
       帯広 (ban'ei) is a straight course with no turns.
     Tracks outside the table resolve to null and show nothing --
     no guessed direction. Per-horse records split the horse's own
     recorded past runs (allPastRuns: track + distance + finish)
     by the direction of the course each run was on. */
  var TRACK_LEFT = { '東京': 1, '新潟': 1, '中京': 1, '盛岡': 1, '船橋': 1, '浦和': 1, '川崎': 1 };
  var TRACK_RIGHT = { '札幌': 1, '函館': 1, '福島': 1, '中山': 1, '京都': 1, '阪神': 1, '小倉': 1,
    '門別': 1, '水沢': 1, '金沢': 1, '笠松': 1, '名古屋': 1, '園田': 1, '姫路': 1, '高知': 1, '佐賀': 1 };

  function courseDirection(track, distance) {
    track = String(track || '');
    if (track === '帯広') return '直線';
    if (track === '大井') return Number(distance) === 1650 ? '左' : '右';
    if (TRACK_LEFT[track]) return '左';
    if (TRACK_RIGHT[track]) return '右';
    return null;
  }

  /* [starts, 1st, 2nd, 3rd] per direction from the horse's own runs. */
  function directionRecord(horse) {
    var rec = { '右': [0, 0, 0, 0], '左': [0, 0, 0, 0], '直線': [0, 0, 0, 0] };
    ((horse && horse.allPastRuns) || []).forEach(function (x) {
      if (!x) return;
      var dir = courseDirection(x.track, x.distance);
      if (!dir || typeof x.finish !== 'number' || !(x.fieldSize > 1)) return;
      var r = rec[dir];
      r[0]++;
      if (x.finish === 1) r[1]++;
      else if (x.finish === 2) r[2]++;
      else if (x.finish === 3) r[3]++;
    });
    return rec;
  }

  /* One compact line for the racecard sub-line, e.g.
     "▶右回り 12戦 2-1-3｜左回り 3戦 0-0-1" (today's direction is
     marked). A direction with no runs says 出走なし; a horse with
     no recorded runs at all gets no line. */
  function directionLine(horse, todayDir) {
    if (!todayDir) return null;
    var rec = directionRecord(horse);
    var dirs = ['右', '左'];
    if (todayDir === '直線' || rec['直線'][0] > 0) dirs.push('直線');
    var any = dirs.some(function (d) { return rec[d][0] > 0; });
    if (!any) return null;
    return dirs.map(function (d) {
      var r = rec[d];
      var label = d === '直線' ? '直線' : d + '回り';
      var t = r[0] ? label + ' ' + r[0] + '戦 ' + r[1] + '-' + r[2] + '-' + r[3] : label + ' 出走なし';
      return d === todayDir ? '▶' + t : t;
    }).join('｜');
  }

  /* 展開予想 (2026-12-03 rework, user order): five-stage formation
     (スタート -> 3コーナー -> 4コーナー -> ラスト -> ゴール) for each
     pace pattern. The ゴール column (added 2026-12-04, user order:
     「展開予想で、ゴールはこうなる、みたいなんないの？」) is the
     projected finishing order under the chosen pattern, from the
     engine's goal ratio in pace.py mirrored below.
     Follow-up (2026-12-04, user report: 「展開と印あってない」,
     and the follow-up order to put the pace on the same base as
     the marks): strength in this panel is now one thing only --
     the race's issued win probabilities (unifiedForecast.diagnosis
     -- the full-field vector the marks are dealt from; the market
     vector on odds-based races). The historical finish ratio is
     no longer blended in as a strength proxy at the straight or
     the goal (it survives only inside the closing tendency, a
     style trait).
     Follow-up (2026-12-05, same user report again): the goal's
     bounded drift toward the strength-implied position was not
     enough -- the pattern's projected winner differed from the
     race's ◎ in 20 of 55 races on the day's packs, with the ◎
     as low as 9th at the goal. The goal is now anchored on the
     issued vector itself (pace.py's anchored goal, mirrored
     below): each runner's probability is tilted by how far its
     formation-only goal projection (no strength input) sits
     from its strength-implied position, and the goal order is
     the Plackett-Luce order of the tilted vector -- the issued
     order re-sorted only where the formation story is strong,
     so the pattern still moves closers up in a fast flow and
     holds the front in a slow one, while the ◎ stays on top
     unless a near-equal rival's formation projection is far
     better.
     The table's rows are sorted by the selected pattern's goal
     order (same day, user order), so the projected winner of the
     pattern being viewed sits on top.
     The 展開 tag shows the pattern probabilities and the
     most likely pattern's formation straight away: the user asked
     for exactly the expanded view without pressing a button first
     (2026-12-03 follow-up), so the 「各展開確率表示」 toggle is
     gone and the panel is rendered open. The formation model is
     the engine's own
     pace model (rewrite/analysis/pace.py) re-derived here from each
     runner's recorded corner positions in allPastRuns -- the same
     evidence and the same formulas; it was verified to reproduce
     unifiedForecast.paceStages exactly on live packs (NAR and JRA).
     Pattern probabilities are NOT computed here: they are the
     engine's measured scenario frequencies
     (pace.scenarioProbabilities -- historical results under the
     same course conditions), shown with their sample size and
     scope. When the engine has no measured frequency, the panel
     says so instead of inventing numbers.
     Follow-up (2026-12-03, user report: horses keep dropping out
     of the table): runners without corner evidence now get their
     own table row marked 「位置づけなし」 (number and name, no
     invented style or verdict) instead of only a footnote, and
     null corner entries are dropped before indexing exactly as
     the engine's normalize does, so a past run from an aborted
     race no longer places its horse at the front. */
  var TK_FRONT_RATIO = 0.35;
  /* The goal tilt (pace.py GOAL_STYLE_TILT): a runner whose
     formation-only goal projection sits a full field-ratio ahead
     of its strength-implied position gets its issued probability
     multiplied by e^0.5; typical gaps of 0.1-0.3 tilt a
     probability by only 5-16%, so the tilt re-sorts near-equals
     and leaves the rest of the issued order standing. */
  var TK_GOAL_STYLE_TILT = 0.5;
  /* Going scaling of the closing play-out, dirt only (pace.py
     GOING_CLOSING_FACTORS_DIRT): measured on the full results
     archive (24,591 NAR dirt races), the ground horses behind
     at the last corner made up by the finish shrank
     monotonically as the going worsened -- relative to
     良 = 1.00: 稍重 0.96 / 重 0.89 / 不良 0.84 -- so the
     closing tendency is compressed toward zero on wet dirt
     before it plays out in the straight and the goal. Any
     other surface, or an unrecorded condition, stays 1.0:
     turf carried almost no measurable sample in the archive,
     so no turf factor is invented here. */
  var TK_GOING_CLOSING_FACTORS_DIRT = { '良': 1.0, '稍重': 0.96, '重': 0.89, '不良': 0.84 };
  function tkGoingClosingScale(detail) {
    if (!detail || detail.surface !== 'ダート') return 1.0;
    var f = TK_GOING_CLOSING_FACTORS_DIRT[detail.condition];
    return typeof f === 'number' ? f : 1.0;
  }
  /* Style-profile run weights (pace.py PROFILE_*): each past run
     weighs DECAY ** (runs back from the most recent), times
     SAME_SURFACE_FACTOR when the run was on today's surface --
     the emphasis applies only when the runner has at least
     SAME_SURFACE_MIN_RUNS same-surface runs with corner evidence,
     otherwise every run counts alike (the staged fallback) --
     times exp(-|distance gap| / DISTANCE_SCALE_M) when both
     distances are recorded. The parameter sets are per circuit,
     designed and measured separately like the engine's lanes
     (2026-12-05): JRA decay 0.8 / surface x2.0 / scale 500m
     (stage correlation 0.445 -> 0.467), NAR decay 0.75 /
     surface x1.0 (no emphasis -- it measured neutral-to-
     negative on NAR's surface-homogeneous records) / scale
     350m (0.488 -> 0.537). Overall 0.479 -> 0.523 against the
     actual passing orders on the 2026-12-02..05 packs,
     goal/marks consistency preserved. */
  var TK_PROFILE_WEIGHTS = {
    jra: { decay: 0.8, surfaceFactor: 2.0, distanceScale: 500 },
    nar: { decay: 0.75, surfaceFactor: 1.0, distanceScale: 350 }
  };
  var TK_PROFILE_SAME_SURFACE_MIN_RUNS = 2;
  /* Early-stage order adjustments (pace.py STAGE_ADJUSTMENTS_*,
     2026-12-06 rework): the start / turn3 / turn4 orders read
     the profile ratios shifted by delta = jockeyLambda *
     residSum / (rides + SHRINK) + drawCoef *
     ((number - 1) / (field - 1) - 0.5). The rider term comes from the frozen jockey
     early-position table the pack embeds per horse as
     paceJockeyResid ([residual sum, rides]); a horse without
     an entry gets no rider term. Per circuit, like the
     profile weights: JRA lambda 1.0 with no draw term (its
     sign was unstable across windows), NAR lambda 1.0 and
     draw -0.04. The front set, the style labels, the
     formation and the goal keep the raw profile, so the
     goal/marks consistency is untouched. Measured on the
     results archive (confirmation windows 2026-03..08 and
     2026-09..11): composite stage correlation NAR 0.569 ->
     0.577 / 0.563 -> 0.572, JRA 0.500 -> 0.503 / 0.496 ->
     0.501. */
  var TK_STAGE_ADJUSTMENTS = {
    jra: { jockeyLambda: 1.0, drawCoef: 0 },
    nar: { jockeyLambda: 1.0, drawCoef: -0.04 }
  };
  var TK_JOCKEY_RESID_SHRINK = 20;
  var TK_STAGES = ['start', 'turn3', 'turn4', 'straight', 'goal'];
  var TK_SCENARIOS = [
    { key: 'slow', label: 'スロー', sub: '前が残る' },
    { key: 'normal', label: 'ミドル', sub: '標準的な流れ' },
    { key: 'fast', label: 'ハイ', sub: '先行勢が競り合う' }
  ];

  function tkProfile(horse, detail) {
    var runs = (horse.allPastRuns && horse.allPastRuns.length ? horse.allPastRuns : horse.recentRaces) || [];
    var entries = [];
    runs.forEach(function (x) {
      if (!x) return;
      var f = x.fieldSize;
      if (!(f > 1)) return;
      /* Corner entries can be null (an aborted race records
         [null, null, null]); the engine's normalize drops
         non-integer entries before indexing, so mirror that here.
         Reading a null as position 0 would place a horse with no
         evidence at the front (2026-11-30 Oi 2R, horse 9). */
      var cp = (x.cornerPositions || []).filter(function (v) { return typeof v === 'number'; });
      entries.push({ x: x, cp: cp });
    });
    /* Newest first, as the engine's normalize orders them; runs
       without a recorded date sort last, in their given order. */
    entries.sort(function (a, b) {
      var da = a.x.date || '', db = b.x.date || '';
      return da < db ? 1 : (da > db ? -1 : 0);
    });
    var todaySurface = detail ? detail.surface : null;
    var todayDistance = detail ? detail.distance : null;
    var weights = (detail && detail.circuit === '中央')
      ? TK_PROFILE_WEIGHTS.jra : TK_PROFILE_WEIGHTS.nar;
    var sameSurface = 0;
    entries.forEach(function (e) {
      if (e.cp.length && todaySurface && e.x.surface === todaySurface) sameSurface++;
    });
    var surfaceFactor = sameSurface >= TK_PROFILE_SAME_SURFACE_MIN_RUNS
      ? weights.surfaceFactor : 1.0;
    function runWeight(e, i) {
      var w = Math.pow(weights.decay, i);
      if (surfaceFactor !== 1.0 && todaySurface && e.x.surface === todaySurface)
        w *= surfaceFactor;
      if (typeof e.x.distance === 'number' && typeof todayDistance === 'number')
        w *= Math.exp(-Math.abs(e.x.distance - todayDistance) / weights.distanceScale);
      return w;
    }
    var starts = [], c3s = [], c4s = [], fins = [], clos = [];
    var leadW = 0, startW = 0, basis = 0;
    entries.forEach(function (e, i) {
      var x = e.x, f = x.fieldSize, fin = x.finish, cp = e.cp, w = runWeight(e, i);
      if (cp.length) {
        basis++;
        starts.push([cp[0] / f, w]);
        if (cp[0] === 1) leadW += w;
        startW += w;
        if (cp.length >= 3) c3s.push([cp[2] / f, w]);
        else if (cp.length === 2) c3s.push([cp[1] / f, w]);
        c4s.push([cp[cp.length - 1] / f, w]);
        if (typeof fin === 'number') clos.push([cp[cp.length - 1] / f - fin / f, w]);
      }
      if (typeof fin === 'number') fins.push([fin / f, w]);
    });
    var wmean = function (a) {
      if (!a.length) return null;
      var num = 0, den = 0;
      a.forEach(function (p) { num += p[0] * p[1]; den += p[1]; });
      return den > 0 ? num / den : null;
    };
    return {
      start: wmean(starts), c3: wmean(c3s), c4: wmean(c4s), fin: wmean(fins),
      closing: wmean(clos), ledStartRate: startW > 0 ? leadW / startW : null,
      basis: basis
    };
  }

  /* Running style from the profile: 逃げ = led at the first corner
     in at least half of the observed runs; 先行 = the engine's own
     front threshold (start ratio <= 0.35); 追い込み = starts in the
     last third; anything else with evidence is 差し. */
  function tkStyle(p) {
    if (!p || p.start == null) return '不明';
    if (p.ledStartRate != null && p.ledStartRate >= 0.5 && p.basis >= 2) return '逃げ';
    if (p.start <= TK_FRONT_RATIO) return '先行';
    if (p.start >= 0.65) return '追い込み';
    return '差し';
  }

  function tkOrder(profs, keyFn) {
    return Object.keys(profs).map(Number).filter(function (n) { return keyFn(profs[n]) != null; })
      .sort(function (a, b) { var d = keyFn(profs[a]) - keyFn(profs[b]); return d || a - b; });
  }

  /* Bounded pull toward the strength-implied position (pace.py
     _drift). Zero when the pack carries no issued vector for the
     runner: the pace then makes no strength claim of its own. */
  function tkDrift(p, base, weight, cap) {
    if (p.strength == null) return 0;
    var d = weight * (p.strength - base);
    if (d > cap) return cap;
    if (d < -cap) return -cap;
    return d;
  }

  /* The engine's per-scenario final-straight ratio (pace.py
     straight_ratio): the 4C position carried into the straight,
     adjusted by the pattern's flow (a crowded front is punished
     in a fast pattern, a lone front runner is let alone in a
     slow one, proven closers begin their move), plus the first
     bounded pull of the issued strength. The historical finish
     ratio used to be blended in here as a strength proxy; it is
     no longer one -- strength in this panel is the issued vector
     only, and the finish ratio survives only inside the closing
     tendency, a style trait. */
  function tkStraightRatio(p, scenario, frontCount, pressure) {
    if (p.c4 == null) return null;
    var base = p.c4;
    var isFront = p.start != null && p.start <= TK_FRONT_RATIO;
    var closing = p.closing || 0;
    if (scenario === 'fast') {
      if (isFront) base += 0.10 * pressure * 2;
      if (closing > 0.05) base -= 0.08;
    } else if (scenario === 'slow') {
      if (isFront && frontCount <= 1) base -= 0.06;
      if (closing > 0.05) base += 0.05;
    }
    return base + tkDrift(p, base, 0.25, 0.06);
  }

  /* The race's issued win probabilities, keyed by horse number
     (unifiedForecast.diagnosis -- the full-field vector the
     marks are dealt from). Runners missing from the vector get
     no entry: no strength is invented for them. */
  function tkIssuedProbabilities(detail) {
    var diag = ((detail.unifiedForecast || {}).diagnosis) || [];
    /* Scratched runners keep a diagnosis row but are not in the
       field: the engine's strength_ratios is keyed by the active
       runners only, so a scratched probability must not dilute
       the Plackett-Luce field here either. */
    var scratched = {};
    (detail.horses || []).forEach(function (h) {
      if (h && h.scratched) scratched[Number(h.horseNumber)] = true;
    });
    var probs = {};
    diag.forEach(function (d) {
      if (d && typeof d.winProbability === 'number' && d.winProbability >= 0
          && !scratched[Number(d.horseNumber)])
        probs[Number(d.horseNumber)] = d.winProbability;
    });
    return probs;
  }

  /* Plackett-Luce expected-rank ratios for a probability map:
     E[rank] = 1 + sum_j p_j / (p_i + p_j), in the same
     position/field units as the style ratios. Mirrors
     strength_ratios in pace.py. */
  function tkPlRanks(probs) {
    var nums = Object.keys(probs).map(Number);
    var out = {};
    if (nums.length < 2) return out;
    nums.forEach(function (n) {
      var e = 1;
      nums.forEach(function (m) {
        if (m === n) return;
        var den = probs[n] + probs[m];
        e += den > 0 ? probs[m] / den : 0.5;
      });
      out[n] = e / nums.length;
    });
    return out;
  }

  /* Strength-implied position ratios from the race's issued
     win probabilities, under the Plackett-Luce reading. */
  function tkStrengthRatios(detail) {
    return tkPlRanks(tkIssuedProbabilities(detail));
  }

  /* The engine's formation goal ratio with the strength drift
     still inside (pace.py's pre-anchor goal_ratio): the
     projected position at the finish, reached as movement from
     the straight. The closing tendency plays out, scaled by the
     pattern (a fast pattern gives closers more to run at, a
     slow pattern leaves them out of reach), and the runner's
     issued strength enters as a bounded drift toward its
     strength-implied position: a stronger runner holds or
     improves over the last stage, a weaker one slips. The
     stage's total movement is then capped by the pattern's
     fluidity (fast reshuffles most, slow least). The panel no
     longer orders the goal by this directly; it survives as
     the formation yardstick, read through tkStyleGoalRatio
     with the strength switched off. */
  function tkGoalRatio(p, scenario, frontCount, pressure) {
    var base = tkStraightRatio(p, scenario, frontCount, pressure);
    if (base == null) return null;
    var closing = p.closing || 0;
    var factor = scenario === 'fast' ? 1.25 : scenario === 'slow' ? 0.55 : 1.0;
    var delta = -0.6 * closing * factor + tkDrift(p, base, 0.35, 0.10);
    var caps = scenario === 'fast' ? [0.20, 0.15]
      : scenario === 'slow' ? [0.09, 0.08] : [0.15, 0.12];
    if (delta < -caps[0]) delta = -caps[0];
    else if (delta > caps[1]) delta = caps[1];
    return base + delta;
  }

  /* The formation-only goal projection (pace.py
     _formation_goal_ratio): tkGoalRatio read with the runner's
     strength switched off, so no strength input reaches it --
     the formation's own view of where this runner finishes
     under the pattern. */
  function tkStyleGoalRatio(p, scenario, frontCount, pressure) {
    var q = {};
    Object.keys(p).forEach(function (k) { q[k] = p[k]; });
    q.strength = null;
    return tkGoalRatio(q, scenario, frontCount, pressure);
  }

  /* The anchored goal (pace.py _anchored_goal_ratios): the
     issued probabilities tilted by the formation projection,
     read back as Plackett-Luce position ratios for one pattern.
     A runner the formation projects ahead of its
     strength-implied position is upgraded by
     exp(-TK_GOAL_STYLE_TILT * gap), one projected behind is
     downgraded; the rest of the vector enters the
     Plackett-Luce field untilted, so the ratios stay
     field-consistent. Only tilted runners get an entry;
     fewer than two of them returns null, and the goal falls
     back to the formation projection alone. */
  function tkAnchoredGoalRatios(detail, profs, frontCount, pressure, scenario) {
    var probs = tkIssuedProbabilities(detail);
    var tilted = {}, count = 0;
    Object.keys(profs).forEach(function (n) {
      var p = profs[n];
      if (p.strength == null || probs[n] == null) return;
      var style = tkStyleGoalRatio(p, scenario, frontCount, pressure);
      if (style == null) return;
      tilted[n] = probs[n] * Math.exp(-TK_GOAL_STYLE_TILT * (style - p.strength));
      count++;
    });
    if (count < 2) return null;
    var field = {};
    Object.keys(probs).forEach(function (n) {
      field[n] = tilted[n] != null ? tilted[n] : probs[n];
    });
    var ranks = tkPlRanks(field);
    var out = {};
    Object.keys(tilted).forEach(function (n) {
      if (ranks[n] != null) out[n] = ranks[n];
    });
    return out;
  }

  function tkModel(detail) {
    var profs = {};
    var names = {};
    var resids = {};
    (detail.horses || []).forEach(function (h) {
      if (!h || h.scratched) return;
      var prof = tkProfile(h, detail);
      prof.number = Number(h.horseNumber);
      profs[Number(h.horseNumber)] = prof;
      names[Number(h.horseNumber)] = h.name || '';
      resids[Number(h.horseNumber)] = h.paceJockeyResid || null;
    });
    /* Issued strength per runner, consumed by the goal stage's
       anchor (tkAnchoredGoalRatios). */
    var strengths = tkStrengthRatios(detail);
    Object.keys(profs).forEach(function (n) {
      profs[n].strength = strengths[n] != null ? strengths[n] : null;
    });
    /* Going (pace.py's closing scale): on wet dirt the closing
       tendency plays out compressed, so each profile's closing
       is scaled by the race's factor before any stage reads it.
       The style label never reads closing, so this changes only
       the straight/goal play-out, exactly as in the engine. */
    var closingScale = tkGoingClosingScale(detail);
    if (closingScale !== 1.0) {
      Object.keys(profs).forEach(function (n) {
        if (profs[n].closing != null)
          profs[n].closing = profs[n].closing * closingScale;
      });
    }
    /* Early-stage shifts (see TK_STAGE_ADJUSTMENTS): one shift
       per runner, persisting across the start / turn3 / turn4
       orders. Computed here, where the rider table entry and
       the field size are both known; the raw profile values
       stay in place for everything else. */
    var stageParams = (detail && detail.circuit === '中央')
      ? TK_STAGE_ADJUSTMENTS.jra : TK_STAGE_ADJUSTMENTS.nar;
    var fieldCount = Object.keys(profs).length;
    Object.keys(profs).forEach(function (n) {
      var p = profs[n], delta = 0;
      var resid = resids[n];
      if (resid && typeof resid[0] === 'number'
          && typeof resid[1] === 'number' && resid[1] > 0)
        delta += stageParams.jockeyLambda * resid[0]
          / (resid[1] + TK_JOCKEY_RESID_SHRINK);
      if (stageParams.drawCoef && fieldCount >= 2)
        delta += stageParams.drawCoef
          * ((p.number - 1) / (fieldCount - 1) - 0.5);
      p.stageDelta = delta;
    });
    var known = Object.keys(profs).map(Number).filter(function (n) { return profs[n].start != null; });
    var front = known.filter(function (n) { return profs[n].start <= TK_FRONT_RATIO; });
    var pressure = known.length ? front.length / known.length : 0;
    /* The goal is ordered by the anchored ratios: the issued
       vector tilted by the pattern's formation projection.
       Runners the anchor does not cover (no issued probability,
       or no anchor for the pattern) keep the formation
       projection alone. */
    var goalRatios = {};
    ['normal', 'fast', 'slow'].forEach(function (sc) {
      goalRatios[sc] = tkAnchoredGoalRatios(detail, profs, front.length, pressure, sc);
    });
    var orders = {};
    ['normal', 'fast', 'slow'].forEach(function (sc) {
      orders[sc] = {
        start: tkOrder(profs, function (p) { return p.start == null ? null : p.start + (p.stageDelta || 0); }),
        turn3: tkOrder(profs, function (p) { return p.c3 == null ? null : p.c3 + (p.stageDelta || 0); }),
        turn4: tkOrder(profs, function (p) { return p.c4 == null ? null : p.c4 + (p.stageDelta || 0); }),
        straight: tkOrder(profs, function (p) { return tkStraightRatio(p, sc, front.length, pressure); }),
        goal: tkOrder(profs, function (p) {
          var anchored = goalRatios[sc];
          if (anchored && anchored[p.number] != null) return anchored[p.number];
          return tkStyleGoalRatio(p, sc, front.length, pressure);
        })
      };
    });
    var styles = {};
    Object.keys(profs).forEach(function (n) { styles[n] = tkStyle(profs[n]); });
    return {
      profs: profs, names: names, front: front, pressure: pressure, orders: orders, styles: styles,
      unknown: Object.keys(profs).map(Number).filter(function (n) { return profs[n].start == null; })
    };
  }

  /* Whole-percent pattern probabilities summing to exactly 100
     (largest-remainder rounding, the generator's own rule). */
  function tkScenarioPercents(pace) {
    var sp = pace && pace.scenarioProbabilities;
    if (!sp || !pace.scenarioFrequencyMeasured) return null;
    var raw = {}, whole = {}, sum = 0;
    ['fast', 'normal', 'slow'].forEach(function (k) {
      raw[k] = (Number(sp[k]) || 0) * 100;
      whole[k] = Math.floor(raw[k]);
      sum += whole[k];
    });
    var rest = 100 - sum;
    ['fast', 'normal', 'slow'].slice().sort(function (a, b) {
      var d = (raw[b] - whole[b]) - (raw[a] - whole[a]);
      return d || (a < b ? -1 : 1);
    }).slice(0, rest).forEach(function (k) { whole[k]++; });
    return whole;
  }

  function tkScopeText(detail, pace) {
    var scope = pace.scenarioFrequencyScope;
    if (scope === 'track-surface-distance')
      return String(detail.track || '') + String(detail.surface || '') + String(detail.distance || '') + 'm';
    if (scope === 'track-surface')
      return String(detail.track || '') + String(detail.surface || '');
    return String(detail.surface || '') + '全体';
  }

  function tkVerdict(style, rank) {
    if (rank == null) return '';
    if (style === '逃げ') return rank === 1 ? '逃げ切り濃厚' : rank <= 3 ? '粘って上位' : '捕まって苦しい';
    if (style === '先行') return rank === 1 ? '押し切り濃厚' : rank <= 3 ? '上位に残る' : '伸びず苦しい';
    if (style === '差し') return rank === 1 ? '差し切り濃厚' : rank <= 3 ? '届いて上位' : '届かず';
    if (style === '追い込み') return rank === 1 ? '追い込み決まる' : rank <= 3 ? '届いて上位' : '届かず';
    return rank <= 3 ? '上位に来る想定' : '';
  }

  /* Movement arrow between two stages, netkeiba-style strength:
     big gain / gain / flat / drop / big drop. */
  function tkMove(delta) {
    if (delta >= 3) return ['⇈', 'tk-up2'];
    if (delta >= 1) return ['↑', 'tk-up'];
    if (delta === 0) return ['→', 'tk-flat'];
    if (delta >= -2) return ['↓', 'tk-down'];
    return ['⇊', 'tk-down2'];
  }

  function tkStageTable(model, scenario) {
    var ord = model.orders[scenario];
    var pos = {};
    TK_STAGES.forEach(function (st) {
      pos[st] = {};
      ord[st].forEach(function (n, i) { pos[st][n] = i + 1; });
    });
    var table = el('table', 'tk-table');
    var thead = el('thead');
    var htr = el('tr');
    ['馬', '脚質', 'スタート', '3角', '4角', 'ラスト', 'ゴール', '見立て'].forEach(function (t) {
      htr.appendChild(el('th', '', t));
    });
    thead.appendChild(htr);
    table.appendChild(thead);
    var tbody = el('tbody');
    /* Rows follow the selected pattern's goal order (2026-12-04,
       user order): the pattern's projected winner on top, the
       rest in goal order; switching the pattern re-sorts the
       table. Runners the goal stage cannot place (no last-corner
       or finish evidence) keep their start order after the
       placed ones, and the no-evidence rows stay at the bottom. */
    var rowOrder = ord.goal.slice();
    ord.start.forEach(function (n) {
      if (rowOrder.indexOf(n) === -1) rowOrder.push(n);
    });
    rowOrder.forEach(function (n) {
      var tr = el('tr');
      tr.appendChild(el('td', 'tk-no', String(n)));
      tr.appendChild(el('td', 'tk-style', model.styles[n]));
      TK_STAGES.forEach(function (st, i) {
        var td = el('td', 'tk-pos');
        var p = pos[st][n];
        if (p == null) {
          td.textContent = '－';
        } else {
          if (i > 0) {
            var prev = pos[TK_STAGES[i - 1]][n];
            if (prev != null) {
              var mv = tkMove(prev - p);
              var ar = el('span', 'tk-arrow ' + mv[1], mv[0]);
              td.appendChild(ar);
            }
          }
          td.appendChild(el('span', 'tk-rank', String(p)));
        }
        tr.appendChild(td);
      });
      tr.appendChild(el('td', 'tk-verdict', tkVerdict(model.styles[n], pos.goal[n])));
      tbody.appendChild(tr);
    });
    /* Runners without corner evidence are not placed, but they
       still belong to the field: one row each, number and name,
       marked 「位置づけなし」 with no style and no verdict
       (2026-12-03 user report: horses missing from the table). */
    (model.unknown || []).forEach(function (n) {
      var tr = el('tr');
      tr.appendChild(el('td', 'tk-no',
        String(n) + (model.names && model.names[n] ? ' ' + model.names[n] : '')));
      tr.appendChild(el('td', 'tk-style', '位置づけなし'));
      TK_STAGES.forEach(function () {
        tr.appendChild(el('td', 'tk-pos', '－'));
      });
      tr.appendChild(el('td', 'tk-verdict', ''));
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    return table;
  }

  function tenkaiBlock(detail) {
    var pace = ((detail.unifiedForecast || {}).pace) || {};
    var model = tkModel(detail);
    if (!pace.text && model.orders.normal.start.length < 4) return null;
    var box = el('section', 'tenkai');
    box.appendChild(el('h3', 'tenkai-title', '展開予想'));
    if (pace.text) box.appendChild(el('p', 'tenkai-text', String(pace.text)));
    var cond = detail.condition && detail.condition !== '不明' ? detail.condition : '';
    var wea = detail.weather && detail.weather !== '不明' ? detail.weather : '';
    if (cond || wea) box.appendChild(el('p', 'tenkai-text', '馬場' + (cond ? '：' + cond : '') + (wea ? '　天気：' + wea : '')));

    var pcts = tkScenarioPercents(pace);
    var current = 'normal';
    if (pcts) {
      current = ['slow', 'normal', 'fast'].slice().sort(function (a, b) { return pcts[b] - pcts[a]; })[0];
    }
    var panel = el('div', 'tk-panel');
    box.appendChild(panel);

    function drawPanel() {
      panel.textContent = '';
      if (pcts) {
        panel.appendChild(el('p', 'tk-note',
          '確率は同条件（' + tkScopeText(detail, pace) + '）の過去' +
          String(pace.scenarioFrequencySample || '') + 'レースの実績から算出'));
        TK_SCENARIOS.forEach(function (sc) {
          var row = el('div', 'tk-prob-row');
          row.appendChild(el('span', 'tk-prob-label', sc.label + ' ' + pcts[sc.key] + '%'));
          var wrap = el('span', 'tk-bar');
          var fill = el('span', 'tk-bar-fill');
          fill.style.width = pcts[sc.key] + '%';
          wrap.appendChild(fill);
          row.appendChild(wrap);
          row.appendChild(el('span', 'tk-prob-sub', sc.sub));
          panel.appendChild(row);
        });
      } else {
        panel.appendChild(el('p', 'tk-note', '同条件の実績データが少なく、確率は表示できません'));
      }
      var tabs = el('div', 'tk-tabs');
      TK_SCENARIOS.forEach(function (sc) {
        var b = el('button', 'tk-tab' + (sc.key === current ? ' on' : ''),
          sc.label + (pcts ? ' ' + pcts[sc.key] + '%' : ''));
        b.type = 'button';
        b.addEventListener('click', function () { current = sc.key; drawPanel(); });
        tabs.appendChild(b);
      });
      panel.appendChild(tabs);
      panel.appendChild(tkStageTable(model, current));
      panel.appendChild(el('p', 'tk-note',
        '数字は各時点の想定順位。ゴールはその展開での着順の想定。矢印は前の時点からの動き（⇈大きく前進／↑前進／→変わらず／↓後退／⇊大きく後退）'));
    }
    drawPanel();
    return box;
  }

  function renderRace(id) {
    var done = function (detail) {
      app.textContent = '';
      var back = el('a', 'back', '← レース一覧');
      back.href = '#/';
      app.appendChild(back);
      app.appendChild(el('h2', 'race-title',
        String(detail.track || '') + ' ' + String(detail.raceNumber) + 'R ' + String(detail.title || '')));
      var dirToday = courseDirection(detail.track, detail.distance);
      if (dirToday) {
        var courseLine = el('p', 'course-line',
          String(detail.surface || '') + String(detail.distance || '') + 'm');
        courseLine.appendChild(el('span',
          'dir-chip dir-' + (dirToday === '左' ? 'left' : dirToday === '右' ? 'right' : 'straight'),
          dirToday === '直線' ? '直線コース' : dirToday === '左' ? '↺ 左回り' : '↻ 右回り'));
        app.appendChild(courseLine);
      }
      var horseByNo = {};
      (detail.horses || []).forEach(function (h) { if (h) horseByNo[Number(h.horseNumber)] = h; });
      var nav = el('nav', 'race-nav');
      nav.appendChild(el('span', 'race-nav-slot'));
      nav.appendChild(el('span', 'race-nav-slot race-nav-next'));
      app.appendChild(nav);
      fillRaceNav(nav, detail, id);
      /* 買い目 tag (owner, 2026-12-20, "買い候補は期待値馬だけ"):
         the link to the bets page is put forward only on races
         with an 期待値馬, so it is added when the signals file
         lands (see the loadSignals call under drawCard below).
         The racecard keeps its other tags; WIN5 / triple keep
         theirs. */
      var tags = el('nav', 'bet-tags');
      var tkChip = el('a', 'bet-chip', '展開');
      tkChip.href = '#/t/' + encodeURIComponent(String(id));
      tags.appendChild(tkChip);
      /* 全頭診断 tag (owner order 2026-12-08: "説明は全頭診断のタグを
         作ってそこにいれて"): the original's per-horse reasons live
         on their own page (#/d/<id>), not under the names. */
      if (detail.fourPillar && Array.isArray(detail.fourPillar.horses)) {
        var dgChip = el('a', 'bet-chip', '全頭診断');
        dgChip.href = '#/d/' + encodeURIComponent(String(id));
        tags.appendChild(dgChip);
      }
      app.appendChild(tags);
      var oddsLabel = (detail.result && detail.result.status === '確定') ? '' : oddsTimeLabel(detail);
      if (oddsLabel) app.appendChild(el('p', 'odds-time', oddsLabel));
      var marks = marksByNumber(detail);
      var fpByNo = fourPillarByNumber(detail);
      var hasFp = Object.keys(fpByNo).length > 0;
      /* 期待値馬 on this race, by horse number; filled in when the
         signals file lands (see the loadSignals call under
         drawCard below), then the card redraws with the badges. */
      var sigByNo = {};
      /* Whether this race carries an 期待値馬 at all; gates the
         買い目 tag and the 買い目 line's 厳選 pick (2026-12-20). */
      var hasSignals = false;
      /* The marks are always on the card — the issued marks
         and the four-pillar marks side by side; under the
         card, the ミックス list pairs the two mark sets by
         mark, each kept exactly as dealt.  No word label
         names either side anywhere on the screen (user order
         2026-12-06, repeated the same night): the columns
         read apart by position and by the amber ground on
         the four-pillar column, and the toggle above the
         card only chooses which forecast the 勝率 column
         reads (and, on the four-pillar side, shows each
         horse's pillar reasons under its name).  The default
         is the issued side.  人気 and オッズ share one stacked
         column (odds on top, "N人気" below) so the horse name
         gets the freed width, and the 馬番 / オッズ・人気 /
         勝率 headings sort the card on a tap, with 馬番
         restoring the number order (user orders, 2026-12-06). */
      /* Original only (owner order 2026-12-08: "この勝率２ついらん",
         "通常買い目もオリジナルだけでいいよ"): with an original block
         the card shows the original's marks, 勝率 and reasons
         only — no toggle, no market marks column, no ミックス.
         A race without an original block keeps the market view. */
      var mode = hasFp ? 'original' : 'market';
      var sortKey = null;
      var sortAsc = true;
      var cardBox = el('div', 'racecard-box');
      var drawCard = function () {
        cardBox.textContent = '';
        var table = el('table', 'racecard');
        var colgroup = document.createElement('colgroup');
        (hasFp ? ['col-number', 'col-mark', 'col-name', 'col-oddspop', 'col-winprob']
               : ['col-number', 'col-mark', 'col-name', 'col-oddspop', 'col-winprob']).forEach(function (c) {
          var col = document.createElement('col');
          col.className = c;
          colgroup.appendChild(col);
        });
        table.appendChild(colgroup);
        var thead = el('thead');
        var htr = el('tr');
        function headTh(cls, label, key, defAsc) {
          var isActive = (key === null && !sortKey) || sortKey === key;
          var th = el('th', cls + ' sortable' + (isActive ? ' sorted' : ''),
            label + (sortKey && sortKey === key ? (sortAsc ? ' ▲' : ' ▼') : ''));
          th.addEventListener('click', function () {
            if (key === null) { sortKey = null; }
            else if (sortKey === key) { sortAsc = !sortAsc; }
            else { sortKey = key; sortAsc = defAsc; }
            drawCard();
          });
          return th;
        }
        htr.appendChild(headTh('number', '馬番', null, true));
        if (!hasFp) htr.appendChild(el('th', 'mark', ''));
        if (hasFp) htr.appendChild(el('th', 'mark mark-original', ''));
        htr.appendChild(el('th', 'name', '馬名'));
        htr.appendChild(headTh('oddspop', 'オッズ・人気', 'odds', true));
        htr.appendChild(headTh('winprob', '勝率', 'winprob', false));
        thead.appendChild(htr);
        table.appendChild(thead);
        var tbody = el('tbody');
        var rows = raceRows(detail);
        var blend = mode === 'original' ? blendedByNumber(rows, fpByNo, detail) : null;
        var dispByNo = displayProbByNumber(detail);
        var probOf = function (row) {
          if (blend && blend[row.number]) return blend[row.number].prob;
          var fp = fpByNo[row.number] || null;
          if (mode === 'original' && fp) {
            return dispByNo[row.number] != null ? dispByNo[row.number] : fp.probability;
          }
          return row.winProb;
        };
        if (sortKey) {
          var keyOf = function (row) {
            if (sortKey === 'odds') return row.winOdds;
            return probOf(row);
          };
          rows = rows.slice().sort(function (a, b) {
            var ka = keyOf(a), kb = keyOf(b);
            if (ka == null && kb == null) return a.number - b.number;
            if (ka == null) return 1;
            if (kb == null) return -1;
            if (ka === kb) return a.number - b.number;
            return sortAsc ? ka - kb : kb - ka;
          });
        }
        rows.forEach(function (row) {
          var fp = fpByNo[row.number] || null;
          var tr = el('tr');
          var waku = row.frame >= 1 && row.frame <= 8 ? ' waku' + row.frame : '';
          tr.appendChild(el('td', 'number' + waku, row.number));
          if (!hasFp) tr.appendChild(el('td', 'mark', marks[row.number] || ''));
          if (hasFp) {
            /* 印 = the original's own order, no odds (owner 2026-12-12:
               "中央の印人気順になってるやん" -> new rank model, "今日からな").
               The mixed 勝率 still uses the odds. */
            var mk = fp && fp.mark ? fp.mark : '';
            tr.appendChild(el('td', 'mark mark-original', mk));
          }
          var nameTd = el('td', 'name');
          var hn = el('div', 'hname', row.name);
          var kfl = detail.kochiFlags && detail.kochiFlags[String(row.number)];
          /* 狙い = the day's 厳選 pick only (2026-12-16, see
             fillAimChip); the old mixed-勝率 rule is retired. */
          if (detail.seisenPick && Number(detail.seisenPick.horseNumber) === Number(row.number) && !kfl) {
            hn.insertBefore(el('span', 'aim-chip', '狙い'), hn.firstChild);
          }
          if (kfl) {
            var kchip = el('span', 'keshi-chip', '消し');
            kchip.title = kfl.reason || '';
            hn.insertBefore(kchip, hn.firstChild);
          }
          var st = detail.steam && detail.steam[String(row.number)];
          if (st && !(detail.result && detail.result.status === '確定')) {
            hn.insertBefore(el('span', 'steam-chip', '売れてる ' + st.from + '→' + st.to), hn.firstChild);
          }
          /* 期待値馬 badge on the horse's own row (owner,
             2026-12-15: the 注 was nowhere on the racecard, the
             screen the owner actually reads).  Every signal horse
             carries it here, inside the 買い目 or not, so the role
             (単 / 単・紐) reads at a glance next to the name. */
          var sig = sigByNo[row.number];
          if (sig) hn.insertBefore(signalBadge(sig), hn.firstChild);
          var srcH = horseByNo[row.number];
          if (srcH && srcH.scratched) {
            hn.insertBefore(el('span', 'scratch-chip', '除外・取消'), hn.firstChild);
            tr.className = 'is-scratched';
          }
          nameTd.appendChild(hn);
          var sub = [row.sexAge, row.jockey, row.carriedWeight].filter(function (s) { return s; }).join(' ');
          nameTd.appendChild(el('div', 'hsub', sub));
          var dirText = directionLine(horseByNo[row.number], dirToday);
          if (dirText) nameTd.appendChild(el('div', 'hdir', dirText));
          tr.appendChild(nameTd);
          var opTd = el('td', 'oddspop');
          opTd.appendChild(el('div', oddsClass(row.winOdds) + ' odds-line', formatOdds(row.winOdds)));
          opTd.appendChild(el('div', 'pop-line',
            row.popularity != null ? String(row.popularity) + '人気' : ''));
          tr.appendChild(opTd);
          tr.appendChild(el('td', 'winprob', formatProb(probOf(row))));
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        /* 買い目 (owner, 2026-12-10: "やぱ買い目出してー"): one
           line above the card.  Since 2026-12-16 it carries the
           day's 厳選 pick for this race (see fillAimChip); the
           same day the owner added the ◎'s 複勝 on every race
           ("複勝をだして" — "全てのレース"), so a race with no
           pick shows the place bet instead of 見送り.  Not
           shown once the race is settled. */
        if (!(detail.result && detail.result.status === '確定')) {
          /* 買い目 gate (owner, 2026-12-20): the 厳選 pick's lines
             are put forward only on races with an 期待値馬; the
             ◎'s 複勝 line stays on every race, so the pick's own
             複勝 suppresses it only when the pick is shown. */
          var lines = (hasSignals && detail.seisenPick) ? seisenPlanText(detail.seisenPick) : [];
          var hp = honmeiPlace(detail);
          if (hp && !(hasSignals && detail.seisenPick && seisenHasPlace(detail.seisenPick)))
            lines = lines.concat(['複勝 ' + hp.number + '番']);
          var betBox = el('div', 'aim-bets' + (lines.length ? '' : ' none'));
          betBox.appendChild(el('span', 'aim-bets-label', '買い目'));
          betBox.appendChild(el('span', 'aim-bets-body', lines.length
            ? lines.join(' ／ ') + '（各100円）'
            : '見送り（厳選の対象外）'));
          cardBox.appendChild(betBox);
        }
        cardBox.appendChild(table);
        /* The combined marks (ミックス) sit under the card as
           a by-mark list.  The bets no longer sit under the
           card (user order 2026-12-06, late night: "出走表の
           下の買い目いらんよ。消して") — they live on the
           買い目 page (#/b/<raceId>) only. */
        var combinedBox = hasFp ? null : combinedMarksBox(detail);
        if (combinedBox) cardBox.appendChild(combinedBox);
      };
      drawCard();
      app.appendChild(cardBox);
      /* Signals arrive async; when this race has any, redraw the
         card once so their badges land on the horse rows. */
      loadSignals().then(function (signals) {
        var entries = signalEntries(signals, id);
        if (!entries.length) return;
        hasSignals = true;
        entries.forEach(function (e) { sigByNo[Number(e.number)] = e; });
        if (RACE_BETS && app.contains(tags)) {
          var bchip = el('a', 'bet-chip', '買い目');
          bchip.href = '#/b/' + encodeURIComponent(String(id));
          tags.insertBefore(bchip, tags.firstChild);
        }
        if (app.contains(cardBox)) drawCard();
      }).catch(function () { /* no signals file: card stays as drawn */ });
      /* The 厳選 pick arrives with the scope file; when this race
         carries one, redraw once so the 狙い chip and the 買い目
         box land (2026-12-16). */
      loadSeisenPick(id).then(function (pick) {
        if (!pick) return;
        detail.seisenPick = pick;
        if (app.contains(cardBox)) drawCard();
      }).catch(function () { /* no scope file: card stays as drawn */ });
    };
    if (raceCache[id]) { done(raceCache[id]); return; }
    loadRaceWithLiveOdds(id).then(function (detail) {
      raceCache[id] = detail;
      done(detail);
    }).catch(function () {
      renderMessage('レース情報がありません');
    });
  }

  /* 展開 page (#/t/<id>), opened from the 展開 tag beside 買い目. */
  function renderTenkai(id) {
    var done = function (detail) {
      betShell('#/r/' + encodeURIComponent(String(id)), '← 出走表',
        String(detail.track || '') + ' ' + String(detail.raceNumber) + 'R ' + String(detail.title || '') + '　展開');
      var tk = tenkaiBlock(detail);
      if (tk) app.appendChild(tk);
      else app.appendChild(el('p', 'jushoshiki-none', '展開予想はまだありません'));
    };
    if (raceCache[id]) { done(raceCache[id]); return; }
    fetchJson(staticRaceUrl(id)).then(function (body) {
      var detail = (body && body.detail) || {};
      raceCache[id] = detail;
      done(detail);
    }).catch(function () { renderMessage('レース情報がありません'); });
  }

  /* 全頭診断 page (#/d/<id>, owner order 2026-12-08): every runner
     in the original's order — mark, number, name, the original's
     win probability, odds for reference, and its reasons — with the
     race context (pace, track bias) on top. */
  function diagnosisBlock(detail) {
    var fpAll = detail.fourPillar || {};
    var dispByNo = displayProbByNumber(detail);
    var list = Array.isArray(fpAll.horses) ? fpAll.horses.slice() : [];
    if (!list.length) return null;
    var byNo = {};
    (detail.horses || []).forEach(function (h) { if (h) byNo[Number(h.horseNumber)] = h; });
    list = list.filter(function (h) { var x = byNo[Number(h.horseNumber)]; return x && !x.scratched; });
    list.sort(function (a, b) { return (a.abilityRank || 99) - (b.abilityRank || 99); });
    var box = el('section', 'diagnosis');
    var ctx = [];
    if (fpAll.scenario && fpAll.scenario.pace) ctx.push('展開：' + String(fpAll.scenario.pace) + '（ハナ候補' + String(fpAll.scenario.leadCount || 0) + '頭）');
    if (fpAll.bias) {
      var fbMap = { front: '前が残る', closer: '差しが届く', neutral: '前後互角' };
      var ioMap = { inner: '内が伸びる', outer: '外が伸びる', neutral: '内外互角' };
      ctx.push('馬場：' + (fbMap[fpAll.bias.frontBack] || '-') + '／' + (ioMap[fpAll.bias.innerOuter] || '-'));
    }
    if (ctx.length) box.appendChild(el('p', 'fp-context', ctx.join('　')));
    list.forEach(function (h) {
      var no = Number(h.horseNumber);
      var src = byNo[no] || {};
      var card = el('div', 'diag-horse');
      var head = el('div', 'diag-head');
      head.appendChild(el('span', 'diag-mark', String(h.mark || '')));
      head.appendChild(el('span', 'diag-no', no + '番'));
      head.appendChild(el('span', 'diag-name', String(src.name || '')));
      head.appendChild(el('span', 'diag-prob', '勝率 ' + formatProb(dispByNo[no] != null ? dispByNo[no] : h.probability)));
      if (src.winOdds) head.appendChild(el('span', 'diag-odds', formatOdds(src.winOdds) + '倍'));
      card.appendChild(head);
      (h.reasons || []).forEach(function (r) {
        var lab = r.step === 'ability' ? '' : (FP_STEP_LABELS[r.step] || '');
        card.appendChild(el('div', 'fp-reason', '・' + (lab ? lab + '：' : '') + String(r.label || '')));
      });
      box.appendChild(card);
    });
    return box;
  }

  function renderDiagnosis(id) {
    var done = function (detail) {
      betShell('#/r/' + encodeURIComponent(String(id)), '← 出走表',
        String(detail.track || '') + ' ' + String(detail.raceNumber) + 'R ' + String(detail.title || '') + '　全頭診断');
      var dg = diagnosisBlock(detail);
      if (dg) app.appendChild(dg);
      else app.appendChild(el('p', 'jushoshiki-none', '全頭診断はまだありません'));
    };
    if (raceCache[id]) { done(raceCache[id]); return; }
    fetchJson(staticRaceUrl(id)).then(function (body) {
      var detail = (body && body.detail) || {};
      raceCache[id] = detail;
      done(detail);
    }).catch(function () { renderMessage('レース情報がありません'); });
  }

  function render() {
    var hash = String(location.hash || '');
    var seg = hash.replace(/^#\/?/, '').split('/').map(function (s) {
      try { return decodeURIComponent(s); } catch (e) { return s; }
    });
    if (seg[0] === 'v' && seg.length >= 3) renderRaceList(seg[1], seg[2]);
    else if (seg[0] === 'win5' && seg[1] === 'bets') renderWin5Bets();
    else if (seg[0] === 'win5') renderWin5List();
    else if (seg[0] === 'triple' && seg[1] === 'bets') renderTripleBets();
    else if (seg[0] === 'triple') renderTripleList();
    else if (seg[0] === 'b' && seg.length >= 2) renderRaceBets(seg.slice(1).join('/'));
    else if (seg[0] === 't' && seg.length >= 2) renderTenkai(seg.slice(1).join('/'));
    else if (seg[0] === 'd' && seg.length >= 2) renderDiagnosis(seg.slice(1).join('/'));
    else if (seg[0] === 'signals') renderSignalList();
    else if (seg[0] === 'p' && seg.length >= 2) renderPickList(seg[1]);
    else if (seg[0] === 'r' && seg.length >= 2) renderRace(seg.slice(1).join('/'));
    else renderVenues();
  }

  /* 更新ボタン (2026-12-02, user order "更新マークって押したら更新されるやつね"):
     drops every cached pack and redraws the current page from fresh data. */
  function addRefreshButton() {
    var btn = el('button', 'refresh-btn', '⟳ 更新');
    btn.type = 'button';
    btn.addEventListener('click', function () {
      dayCache = null;
      scopeCache = null;
      tripleCache = null;
      signalsCache = null;
      raceCache = {};
      checkForUpdate();
      btn.textContent = '更新中…';
      btn.disabled = true;
      render();
      setTimeout(function () { btn.textContent = '⟳ 更新'; btn.disabled = false; }, 1200);
    });
    document.body.appendChild(btn);
  }

  /* Self-update (2026-12-11, owner: "いれて"): a home-screen app on
     the iPhone stays suspended for days and keeps running the page it
     loaded then (seen 12/11: a 12/7 home screen showing only the 厳選
     races).  When the app comes back to the front, and every five
     minutes, read the published index.html; if it names a different
     app script fingerprint, load the new page (the query string skips
     any cached copy).  One attempt per fingerprint per session, so a
     cache that still serves the old page cannot loop. */
  function currentFingerprint() {
    var s = document.querySelector('script[src*="/app-"]');
    var m = s && /[?&]fix=([A-Za-z0-9._-]+)/.exec(s.getAttribute('src') || '');
    return m ? m[1] : '';
  }
  var selfFix = currentFingerprint();
  var updateBusy = false;
  function checkForUpdate() {
    if (!selfFix || updateBusy || document.visibilityState === 'hidden') return;
    updateBusy = true;
    fetch(arvexqBasePath() + '?check=' + Date.now(), { cache: 'no-store' }).then(function (res) {
      return res.ok ? res.text() : '';
    }).then(function (html) {
      var m = /\/app-[A-Za-z0-9]+\.js\?fix=([A-Za-z0-9._-]+)/.exec(html || '');
      if (!m || m[1] === selfFix) return;
      var tried = '';
      try { tried = sessionStorage.getItem('arvexq-update-tried') || ''; } catch (e) { tried = ''; }
      if (tried === m[1]) return;
      try { sessionStorage.setItem('arvexq-update-tried', m[1]); } catch (e) { /* private mode */ }
      window.location.replace(arvexqBasePath() + '?v=' + encodeURIComponent(m[1]) + (window.location.hash || ''));
    }).catch(function () { /* offline: try again later */ }).then(function () {
      updateBusy = false;
    });
  }
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'visible') checkForUpdate();
  });
  window.addEventListener('pageshow', checkForUpdate);
  setInterval(checkForUpdate, 5 * 60 * 1000);

  window.addEventListener('hashchange', render);
  addRefreshButton();
  render();
  setTimeout(checkForUpdate, 3000);
})();
