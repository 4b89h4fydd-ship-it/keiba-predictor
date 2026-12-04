/* ARVEXQ minimal UI.
   Venue list (JRA / NAR) -> race list -> racecard table; a 買い目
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
   The home screen also carries two jushoshiki (multi-race win)
   tags, WIN5 and triple-umantan, which lead to a per-product race
   list fed by api-static/win5/<date>.json and
   api-static/triple-umantan/<date>.json (built by
   scripts/arvexq_build_jushoshiki.py from the same packs).
   Each list shows the races plus, under each race, the runners a
   review picked out as able to win despite a low win probability
   (data-file "selected" entries with their reasons; never a
   mechanical top-N).  On the WIN5 list, each race's top
   win-probability runner (the data file's "honsen", taken from
   its candidate pool) is merged into that same per-race list:
   one list per race, ordered by win probability, with no
   separate main-line section or combination line.  On the WIN5 list,
   a runner that carries a forecast mark shows it beside its
   name (the data file's "mark", from the race pack's
   predictionMarks); the triple list shows no marks.  Picking a
   race in the list opens the normal racecard above via
   #/r/<raceId>.
   A missing data file simply means the product is not on sale
   that day. */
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
  function staticOddsTimelineUrl(id) {
    return arvexqBasePath() + 'api-static/odds-timeline/' + encodeURIComponent(String(id || '')) + '.json';
  }
  function staticLateBetUrl(id) {
    return arvexqBasePath() + 'api-static/late-bet/' + encodeURIComponent(String(id || '')) + '.json';
  }
  function staticTripleUrl(date) {
    return arvexqBasePath() + 'api-static/triple-umantan/' + encodeURIComponent(String(date || '')) + '.json';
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
     sex+age, jockey and carried weight. These live on horses[] in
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
      map[String(h.name)] = {
        sexAge: sexAge,
        jockey: h.jockey ? String(h.jockey) : '',
        carriedWeight: isFinite(cw) && cw > 0 ? cw.toFixed(1) : ''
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
      var d = details[row.name] || { sexAge: '', jockey: '', carriedWeight: '' };
      row.sexAge = d.sexAge;
      row.jockey = d.jockey;
      row.carriedWeight = d.carriedWeight;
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

  var app = document.getElementById('app');
  var dayCache = null; // {date, races}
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

  function renderMessage(text) {
    app.textContent = '';
    app.appendChild(el('p', 'message', text));
  }

  /* Jushoshiki (multi-race win): home tags -> per-product race
     list -> the normal racecard (#/r/<raceId>).  The target races
     are fixed by the data files (built from the published JRA /
     NAR designations); the client never guesses them.  Under each
     race the list shows the data file's "selected" runners:
     horses the review judged able to win although their win
     probability is low, each with its reason.  The WIN5 list
     merges each race's top win-probability runner (the data
     file's "honsen") into that same per-race list, ordered by
     win probability, with no separate main-line section; the
     triple list is "selected" only.  On the WIN5 list, a runner
     that carries a forecast mark (the data file's "mark") shows
     it beside its name; the triple list shows no marks.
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

  function jushoshikiSelBox(mainNode, reason) {
    var box = el('div', 'jushoshiki-sel');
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
    var back = el('a', 'back', '← 会場一覧');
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

  /* The runners listed under one WIN5 race: the race's top
     runner (win5Honsen) merged with the curated "selected"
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
        win5Runners(race).forEach(function (r) {
          var pct = formatProb(r.winProbability);
          li.appendChild(jushoshikiSelBox(
            jushoshikiRunnerMain(r.number, r.name, r.mark,
              pct ? ' ' + pct : ''), r.reason));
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

  function renderTripleList() {
    fetchJson(staticTripleUrl(todayJst())).then(function (body) {
      var races = body && Array.isArray(body.races) ? body.races : [];
      if (races.length !== 3 || !body.venue) {
        jushoshikiShell('トリプル馬単');
        app.appendChild(el('p', 'jushoshiki-none', 'トリプル馬単：本日は対象開催なし'));
        return;
      }
      jushoshikiShell('トリプル馬単（' + String(body.venue) + '）');
      var list = el('ul', 'pick-list');
      races.forEach(function (race) {
        var li = el('li');
        li.appendChild(jushoshikiRaceLink(race));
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
        (Array.isArray(race.selected) ? race.selected : []).forEach(function (s) {
          var a = Number(s.firstNumber);
          if (!byAxis[a]) { byAxis[a] = { axis: a, seconds: [], reasons: [] }; groups.push(byAxis[a]); }
          byAxis[a].seconds.push(Number(s.secondNumber));
          if (s.reason) byAxis[a].reasons.push(String(s.reason));
        });
        groups.forEach(function (g) {
          li.appendChild(jushoshikiSelected(
            g.axis + '-' + g.seconds.join('.') + '（' + g.seconds.length + '点）',
            g.reasons.length ? g.reasons.join('') : null));
        });
        list.appendChild(li);
      });
      app.appendChild(list);
      /* Every group carries its pair count, and the list closes
         with the total points and purchase amount (2026-12-04,
         user order "全部の点数、金額だして") — the same total the
         X post and the bets screen carry. */
      var totalPoints = races.reduce(function (n, r) {
        return n * Math.max(1, (Array.isArray(r.selected) ? r.selected.length : 0));
      }, 1);
      app.appendChild(el('p', 'bets-sum',
        '合計 ' + totalPoints + '点（' + (totalPoints * 100).toLocaleString('ja-JP') + '円）'));
    }).catch(function () {
      jushoshikiShell('トリプル馬単');
      app.appendChild(el('p', 'jushoshiki-none', 'トリプル馬単：本日は対象開催なし'));
    });
  }

  function renderVenues() {
    loadDay().then(function (day) {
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
    }).catch(function () {
      renderMessage('本日のレース情報がありません');
    });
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
      var back = el('a', 'back', '← 会場一覧');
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

  /* 直前版の買い目 (2026-12-04, user order): the late version of the
     morning plan, built by scripts/arvexq_late_bet.mjs from the
     recorded odds movement up to the 10-minute band and published
     as api-static/late-bet/<raceId>.json.  This page only displays
     it — the changes, warnings and additions were all decided by
     the generator and are printed verbatim, so what the reader
     sees is exactly what the night scoring scores. */
  function renderLateBets(detail, lb) {
    var late = lb.late || {};
    var bets = Array.isArray(late.items) ? late.items : [];
    if (!bets.length) return null;
    var marks = marksByNumber(detail);
    var names = {};
    (detail.horses || []).forEach(function (h) { if (h) names[Number(h.horseNumber)] = String(h.name || ''); });
    var box = el('section', 'bets');
    box.appendChild(el('h3', 'bets-title', '直前版（推移と照らし合わせた参考版）'));
    var bandTime = /T(\d{2}:\d{2})/.exec(String((lb.basis || {}).bandAt || ''));
    box.appendChild(el('p', 'bets-note',
      '正式な買い目は朝のプランです。これは発走10分前のオッズ推移と照らし合わせた参考版で、変更は相手の追加だけです'
      + (bandTime ? '（' + bandTime[1] + ' 時点の記録で判定）' : '')));
    (Array.isArray(late.warnings) ? late.warnings : []).forEach(function (w) {
      var wp = el('p', 'bets-note', String(w));
      wp.style.color = '#b3261e';
      wp.style.fontWeight = 'bold';
      box.appendChild(wp);
    });
    var changes = Array.isArray(late.changes) ? late.changes : [];
    if (late.unchanged || !changes.length) {
      box.appendChild(el('p', 'bets-note', '朝のプランからの変更はありません（推移と照らし合わせて変更なし）'));
    } else {
      var clist = el('ul', 'bets-list');
      changes.forEach(function (c) {
        var li = el('li', 'bets-group-note');
        li.appendChild(el('p', 'bets-note', '変更：' + String((c && c.text) || '')));
        clist.appendChild(li);
      });
      box.appendChild(clist);
    }
    var list = el('ul', 'bets-list');
    var total = 0;
    function noteRow(b) {
      if (b.reason) {
        var note = el('li', 'bets-group-note');
        note.appendChild(el('p', 'bets-note', b.reason));
        list.appendChild(note);
      }
      if (Array.isArray(b.addedPartners) && b.addedPartners.length) {
        var add = el('li', 'bets-group-note');
        add.appendChild(el('p', 'bets-note',
          '直前版で相手に追加：' + b.addedPartners.map(function (n) { return String(n) + '番'; }).join('・')));
        list.appendChild(add);
      }
    }
    bets.forEach(function (b) {
      var combos = Array.isArray(b.combos) ? b.combos : [];
      if (!combos.length) return;
      total += combos.length * 100;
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

  /* While a race has a morning plan but no late version yet, the
     bets page says when the late version will appear — but only
     before the race starts (after the off it would be a false
     promise, and races whose 10-minute band was never recorded
     simply keep the morning plan). */
  function lateBetPendingNote(detail) {
    var time = detail.startTime || detail.scheduledStartTime || '';
    if (!detail.date || !/^\d{2}:\d{2}/.test(String(time))) return null;
    var post = new Date(String(detail.date) + 'T' + String(time).slice(0, 5) + ':00+09:00');
    if (isNaN(post.getTime()) || Date.now() >= post.getTime()) return null;
    return '発走10分前に、オッズ推移と照らし合わせた直前版の買い目が出ます';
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
      var show = function (lb) {
        slot.textContent = '';
        /* With a late version, it is the main display and the
           morning plan stays below it, labelled as the pre-check
           original (2026-12-04, user order). */
        if (lb) {
          var lateBox = renderLateBets(detail, lb);
          if (lateBox) slot.appendChild(lateBox);
          slot.appendChild(el('p', 'message', '朝のプラン（発走10分前の照らし合わせ前）'));
          var morningBox = renderBets(detail);
          if (morningBox) { slot.appendChild(morningBox); return; }
          if (lateBox) return;
          slot.appendChild(el('p', 'message', 'このレースの買い目はまだありません（予想の発行前か、見送りのレースです）'));
          return;
        }
        var box = renderBets(detail);
        if (box) {
          slot.appendChild(box);
          var note = lateBetPendingNote(detail);
          if (note) slot.appendChild(el('p', 'message', note));
        } else {
          slot.appendChild(el('p', 'message', 'このレースの買い目はまだありません（予想の発行前か、見送りのレースです）'));
        }
      };
      fetchJson(staticLateBetUrl(id)).then(function (lb) {
        show(lb && lb.late && Array.isArray(lb.late.items) ? lb : null);
      }).catch(function () { show(null); });
    };
    if (raceCache[id]) { done(raceCache[id]); return; }
    fetchJson(staticRaceUrl(id)).then(function (body) {
      var detail = (body && body.detail) || {};
      raceCache[id] = detail;
      done(detail);
    }).catch(function () { renderMessage('レース情報がありません'); });
  }

  function pct1(x) { return (Math.round(x * 1000) / 10).toFixed(1) + '%'; }

  /* WIN5 bets: the published plans themselves — the win5 file's
     "plan" (本線版) and, when present, "plans.highPayout" (高配当版),
     built by scripts/arvexq_build_jushoshiki.py from the candidate
     pools (2026-12-04: on the normalised market probabilities),
     exactly what the X post carries.  The app builds no plan of its
     own here (2026-12-03, user order: the screen used to rebuild
     the plan with live market figures folded in, so it could
     disagree with the X post).  The screen is the bets only, in
     the form the user specified the same day: per leg a WIN number
     and the race name, the picked numbers dotted on one line, then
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
      var two = body.plans && body.plans.highPayout && Array.isArray(body.plans.highPayout.legs);
      renderPlan(plan, two ? '本線版' : null);
      if (two) renderPlan(body.plans.highPayout, '高配当版');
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
      if (plans && plans.honsen && Array.isArray(plans.honsen.legs)) {
        var unit = Number(plans.honsen.unitYen) || 100;
        var two = plans.highPayout && Array.isArray(plans.highPayout.legs);
        var pts = renderLegs(plans.honsen.legs.map(function (leg) { return leg.pairs || []; }),
          two ? '本線版' : null);
        box.appendChild(el('p', 'bets-sum', '合計 ' + pts + '点（' + (pts * unit).toLocaleString('ja-JP') + '円）'));
        if (two) {
          var unit2 = Number(plans.highPayout.unitYen) || unit;
          var pts2 = renderLegs(plans.highPayout.legs.map(function (leg) { return leg.pairs || []; }), '高配当版');
          box.appendChild(el('p', 'bets-sum', '合計 ' + pts2 + '点（' + (pts2 * unit2).toLocaleString('ja-JP') + '円）'));
        }
      } else {
        var points = renderLegs(races.map(function (race) {
          return Array.isArray(race.selected) ? race.selected : [];
        }), null);
        box.appendChild(el('p', 'bets-sum', '合計 ' + points + '点（' + (points * 100).toLocaleString('ja-JP') + '円）'));
      }
      app.appendChild(box);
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

  /* 展開予想 (2026-12-03 rework, user order): four-stage formation
     (スタート -> 3コーナー -> 4コーナー -> ラスト) for each pace
     pattern. The 展開 tag shows the pattern probabilities and the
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
  var TK_STAGES = ['start', 'turn3', 'turn4', 'straight'];
  var TK_SCENARIOS = [
    { key: 'slow', label: 'スロー', sub: '前が残る' },
    { key: 'normal', label: 'ミドル', sub: '標準的な流れ' },
    { key: 'fast', label: 'ハイ', sub: '先行勢が競り合う' }
  ];

  function tkProfile(horse) {
    var runs = (horse.allPastRuns && horse.allPastRuns.length ? horse.allPastRuns : horse.recentRaces) || [];
    var starts = [], c3s = [], c4s = [], fins = [], clos = [], lead = 0;
    runs.forEach(function (x) {
      if (!x) return;
      var f = x.fieldSize, fin = x.finish;
      /* Corner entries can be null (an aborted race records
         [null, null, null]); the engine's normalize drops
         non-integer entries before indexing, so mirror that here.
         Reading a null as position 0 would place a horse with no
         evidence at the front (2026-11-30 Oi 2R, horse 9). */
      var cp = (x.cornerPositions || []).filter(function (v) { return typeof v === 'number'; });
      if (!(f > 1)) return;
      if (cp.length) {
        starts.push(cp[0] / f);
        if (cp[0] === 1) lead++;
        if (cp.length >= 3) c3s.push(cp[2] / f);
        else if (cp.length === 2) c3s.push(cp[1] / f);
        c4s.push(cp[cp.length - 1] / f);
        if (typeof fin === 'number') clos.push(cp[cp.length - 1] / f - fin / f);
      }
      if (typeof fin === 'number') fins.push(fin / f);
    });
    var mean = function (a) {
      return a.length ? a.reduce(function (s, v) { return s + v; }, 0) / a.length : null;
    };
    return {
      start: mean(starts), c3: mean(c3s), c4: mean(c4s), fin: mean(fins),
      closing: mean(clos), ledStartRate: starts.length ? lead / starts.length : null,
      basis: starts.length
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

  /* The engine's per-scenario final-straight ratio (pace.py
     straight_ratio): the early stages do not move between
     scenarios in the engine model, only the straight does. */
  function tkStraightRatio(p, scenario, frontCount, pressure) {
    if (p.c4 == null || p.fin == null) return null;
    var base = 0.6 * p.c4 + 0.4 * p.fin;
    var isFront = p.start != null && p.start <= TK_FRONT_RATIO;
    var closing = p.closing || 0;
    if (scenario === 'fast') {
      if (isFront) base += 0.10 * pressure * 2;
      if (closing > 0.05) base -= 0.08;
    } else if (scenario === 'slow') {
      if (isFront && frontCount <= 1) base -= 0.06;
      if (closing > 0.05) base += 0.05;
    }
    return base;
  }

  function tkModel(detail) {
    var profs = {};
    var names = {};
    (detail.horses || []).forEach(function (h) {
      if (!h || h.scratched) return;
      profs[Number(h.horseNumber)] = tkProfile(h);
      names[Number(h.horseNumber)] = h.name || '';
    });
    var known = Object.keys(profs).map(Number).filter(function (n) { return profs[n].start != null; });
    var front = known.filter(function (n) { return profs[n].start <= TK_FRONT_RATIO; });
    var pressure = known.length ? front.length / known.length : 0;
    var orders = {};
    ['normal', 'fast', 'slow'].forEach(function (sc) {
      orders[sc] = {
        start: tkOrder(profs, function (p) { return p.start; }),
        turn3: tkOrder(profs, function (p) { return p.c3; }),
        turn4: tkOrder(profs, function (p) { return p.c4; }),
        straight: tkOrder(profs, function (p) { return tkStraightRatio(p, sc, front.length, pressure); })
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
    ['馬', '脚質', 'スタート', '3角', '4角', 'ラスト', '見立て'].forEach(function (t) {
      htr.appendChild(el('th', '', t));
    });
    thead.appendChild(htr);
    table.appendChild(thead);
    var tbody = el('tbody');
    ord.start.forEach(function (n) {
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
      tr.appendChild(el('td', 'tk-verdict', tkVerdict(model.styles[n], pos.straight[n])));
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
        '数字は各時点の想定順位。矢印は前の時点からの動き（⇈大きく前進／↑前進／→変わらず／↓後退／⇊大きく後退）'));
    }
    drawPanel();
    return box;
  }

  function renderRace(id) {
    var done = function (detail) {
      app.textContent = '';
      var back = el('a', 'back', '← レース一覧');
      back.href = '#/v/' + encodeURIComponent(String(detail.circuit || '')) + '/' + encodeURIComponent(String(detail.track || ''));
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
      var tags = betTag('#/b/' + encodeURIComponent(String(id)));
      var tkChip = el('a', 'bet-chip', '展開');
      tkChip.href = '#/t/' + encodeURIComponent(String(id));
      tags.appendChild(tkChip);
      var odChip = el('a', 'bet-chip', 'オッズ推移');
      odChip.href = '#/o/' + encodeURIComponent(String(id));
      tags.appendChild(odChip);
      app.appendChild(tags);
      var marks = marksByNumber(detail);
      var table = el('table', 'racecard');
      var colgroup = document.createElement('colgroup');
      ['col-number', 'col-mark', 'col-name', 'col-winprob', 'col-top3prob'].forEach(function (c) {
        var col = document.createElement('col');
        col.className = c;
        colgroup.appendChild(col);
      });
      table.appendChild(colgroup);
      var thead = el('thead');
      var htr = el('tr');
      htr.appendChild(el('th', 'number', '馬番'));
      htr.appendChild(el('th', 'mark', '印'));
      htr.appendChild(el('th', 'name', '馬名'));
      htr.appendChild(el('th', 'winprob', '勝率'));
      htr.appendChild(el('th', 'top3prob', '3着内率'));
      thead.appendChild(htr);
      table.appendChild(thead);
      var tbody = el('tbody');
      var rows = raceRows(detail);
      rows.forEach(function (row) {
        var tr = el('tr');
        var waku = row.frame >= 1 && row.frame <= 8 ? ' waku' + row.frame : '';
        tr.appendChild(el('td', 'number' + waku, row.number));
        tr.appendChild(el('td', 'mark', marks[row.number] || ''));
        var nameTd = el('td', 'name');
        nameTd.appendChild(el('div', 'hname', row.name));
        var sub = [row.sexAge, row.jockey, row.carriedWeight].filter(function (s) { return s; }).join(' ');
        nameTd.appendChild(el('div', 'hsub', sub));
        var dirText = directionLine(horseByNo[row.number], dirToday);
        if (dirText) nameTd.appendChild(el('div', 'hdir', dirText));
        tr.appendChild(nameTd);
        tr.appendChild(el('td', 'winprob', formatProb(row.winProb)));
        tr.appendChild(el('td', 'top3prob', formatProb(row.top3Prob)));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      app.appendChild(table);
    };
    if (raceCache[id]) { done(raceCache[id]); return; }
    fetchJson(staticRaceUrl(id)).then(function (body) {
      var detail = (body && body.detail) || {};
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

  /* オッズ推移 page (#/o/<id>), opened from the オッズ推移 tag beside
     展開 on the racecard (2026-12-04, user order).  A display of the
     recorded market prices only: the research captures (morning
     checkpoints and the 30/10/5/2-minute pre-race bands) republished
     as api-static/odds-timeline/<raceId>.json by
     scripts/arvexq_odds_timeline_static.mjs.  The forecast itself
     stays odds-free; nothing here feeds a mark or a probability.
     Layout (revised 2026-12-04, user screenshot report "みきれてる
     はやく"): four columns — horse number (frame colour) / one wide
     cell carrying the full horse name, the sparkline of the win odds
     across the recorded points (log scale), the first -> last odds
     and the popularity rank movement, each on its own line / latest
     win odds / latest popularity rank.  The name and movement lines
     wrap instead of truncating: the racecard .hname/.hsub ellipsis
     is overridden inline for this page only, so nothing is cut off
     on a phone-width screen.  Rows are ordered by the latest
     popularity rank.  A race with no recorded points yet simply has
     no file and shows the empty message.
     The buy mark (2026-12-04, user order): a horse whose recorded
     movement marks it as one the money gathered on -- popularity
     rank improved by two or more, or win odds shortened by a
     quarter or more, between the first and last recorded points --
     gets a red 買い badge beside its name, with the reason in small
     type (人気 5→3 / オッズ 8.0→5.6).  A race with no such horse
     shows no badge; nothing is forced.  Each row also carries the
     direction of its own odds in words (▼ 買われている /
     ▲ 見放されている / → ほぼ横ばい, a tenth either way).  All of it
     is a reading of the recorded numbers only -- no claim about
     what will win. */
  function oddsTrendSparkline(values) {
    var present = [];
    values.forEach(function (v, i) {
      if (typeof v === 'number' && isFinite(v) && v > 0) present.push({ v: v, i: i });
    });
    if (!present.length) return '';
    var w = 96, h = 28, pad = 3;
    var logs = present.map(function (p) { return Math.log(p.v); });
    var lo = Math.min.apply(null, logs), hi = Math.max.apply(null, logs);
    var n = values.length;
    var pts = present.map(function (p) {
      var x = n === 1 ? w / 2 : pad + (w - 2 * pad) * p.i / (n - 1);
      var y = hi === lo ? h / 2 : pad + (h - 2 * pad) * (1 - (Math.log(p.v) - lo) / (hi - lo));
      return x.toFixed(1) + ',' + y.toFixed(1);
    });
    var last = pts[pts.length - 1].split(',');
    return '<svg width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '" aria-hidden="true">'
      + '<polyline points="' + pts.join(' ') + '" fill="none" stroke="#146c2e" stroke-width="1.5"/>'
      + '<circle cx="' + last[0] + '" cy="' + last[1] + '" r="2.2" fill="#146c2e"/></svg>';
  }

  /* Direction of one horse's win odds between the first and last
     recorded points.  A tenth either way is the line between a real
     move and noise: at or below 0.90 the price shortened (money
     gathering), at or above 1.10 it drifted (money leaving), and
     between them it is essentially flat. */
  function oddsTrendDirection(firstOdds, lastOdds) {
    if (typeof firstOdds !== 'number' || typeof lastOdds !== 'number'
        || !isFinite(firstOdds) || !isFinite(lastOdds)
        || firstOdds <= 0 || lastOdds <= 0) return null;
    var ratio = lastOdds / firstOdds;
    if (ratio <= 0.9) return { kind: 'bought', arrow: '▼', label: '買われている', color: '#146c2e', ratio: ratio };
    if (ratio >= 1.1) return { kind: 'drifted', arrow: '▲', label: '見放されている', color: '#b3261e', ratio: ratio };
    return { kind: 'flat', arrow: '→', label: 'ほぼ横ばい', color: '#888888', ratio: ratio };
  }

  /* The buy mark (2026-12-04, user order): the recorded movement
     that counts as "money gathering on this horse" -- the
     popularity rank improved by two or more, or the win odds
     shortened by a quarter or more, between the first and last
     recorded points.  Returns the small-type reasons to print
     beside the badge, or null when neither happened.  Needs two
     recorded points; a single point has no movement to read. */
  function oddsTrendBuyReasons(seen, rankFirst, rankLast) {
    if (!seen || seen.length < 2) return null;
    var reasons = [];
    if (rankFirst != null && rankLast != null && rankFirst - rankLast >= 2) {
      reasons.push('人気 ' + rankFirst + '→' + rankLast);
    }
    var firstOdds = seen[0], lastOdds = seen[seen.length - 1];
    if (firstOdds > 0 && lastOdds <= firstOdds * 0.75) {
      reasons.push('オッズ ' + firstOdds.toFixed(1) + '→' + lastOdds.toFixed(1));
    }
    return reasons.length ? reasons : null;
  }

  function renderOddsTrend(id) {
    var done = function (detail) {
      betShell('#/r/' + encodeURIComponent(String(id)), '← 出走表',
        String(detail.track || '') + ' ' + String(detail.raceNumber) + 'R ' + String(detail.title || '') + '　オッズ推移');
      var slot = el('div');
      app.appendChild(slot);
      fetchJson(staticOddsTimelineUrl(id)).then(function (body) {
        var points = body && Array.isArray(body.points) ? body.points : [];
        points = points.filter(function (p) { return p && p.win && typeof p.win === 'object'; });
        if (!points.length) {
          slot.appendChild(el('p', 'jushoshiki-none', 'オッズ推移はまだありません（記録が始まると表示されます）'));
          return;
        }
        var latest = points[points.length - 1];
        var first = points[0];
        var upd = /T(\d{2}:\d{2})/.exec(String(body.updatedAt || latest.at || ''));
        var meta = el('p', 'course-line',
          '発走 ' + String(body.postTime || detail.startTime || '') + '　最終更新 ' + (upd ? upd[1] : ''));
        slot.appendChild(meta);
        var scratched = {};
        (Array.isArray(latest.scratched) ? latest.scratched : []).forEach(function (n) { scratched[Number(n)] = true; });
        /* The published marks, from the same source the racecard
           uses (unifiedForecast.marks via marksByNumber), so this
           page can be read against the 買い badges below: a horse
           carrying both a mark and a badge is visible at a glance
           (2026-12-04, user order "アプリの印も入れて").  Never
           recomputed here; horses with no mark stay blank. */
        var marks = marksByNumber(detail);
        var rows = raceRows(detail).map(function (row) {
          var key = String(row.number);
          var series = points.map(function (p) {
            var v = Number(p.win[key]);
            return isFinite(v) && v > 0 ? v : null;
          });
          var rankFirst = Number((first.popularity || {})[key]);
          var rankLast = Number((latest.popularity || {})[key]);
          return {
            row: row, series: series,
            odds: series[series.length - 1],
            rankFirst: isFinite(rankFirst) && rankFirst > 0 ? rankFirst : null,
            rankLast: isFinite(rankLast) && rankLast > 0 ? rankLast : null
          };
        });
        rows.sort(function (a, b) {
          var ra = a.rankLast == null ? 999 : a.rankLast;
          var rb = b.rankLast == null ? 999 : b.rankLast;
          return ra - rb || a.row.number - b.row.number;
        });
        var table = el('table', 'racecard');
        var colgroup = document.createElement('colgroup');
        ['col-number', 'col-mark', 'col-name', 'col-winprob', 'col-top3prob'].forEach(function (c) {
          var col = document.createElement('col');
          col.className = c;
          colgroup.appendChild(col);
        });
        table.appendChild(colgroup);
        var thead = el('thead');
        var htr = el('tr');
        htr.appendChild(el('th', 'number', '馬番'));
        htr.appendChild(el('th', 'mark', '印'));
        htr.appendChild(el('th', 'name', '馬名・推移'));
        htr.appendChild(el('th', 'winprob', '単勝'));
        htr.appendChild(el('th', 'top3prob', '人気'));
        thead.appendChild(htr);
        table.appendChild(thead);
        var tbody = el('tbody');
        /* Lines on this page wrap in full: the racecard .hname/.hsub
           rules ellipsise, which cut off horse names and the movement
           text on phone-width screens (2026-12-04 screenshot report). */
        var wrapLine = function (cls, text) {
          var node = el('div', cls, text);
          node.style.whiteSpace = 'normal';
          node.style.overflow = 'visible';
          node.style.textOverflow = 'clip';
          return node;
        };
        rows.forEach(function (item) {
          var row = item.row;
          var tr = el('tr');
          var waku = row.frame >= 1 && row.frame <= 8 ? ' waku' + row.frame : '';
          tr.appendChild(el('td', 'number' + waku, row.number));
          tr.appendChild(el('td', 'mark', marks[row.number] || ''));
          var mainTd = el('td', 'name');
          var seen = item.series.filter(function (v) { return v != null; });
          var nameNode = wrapLine('hname', row.name);
          /* The buy mark beside the name (2026-12-04, user order):
             a red 買い badge with the reason in small type, only on
             the horses whose recorded movement qualifies.  Scratched
             horses and horses with no movement get nothing. */
          var buyReasons = scratched[row.number] ? null
            : oddsTrendBuyReasons(seen, item.rankFirst, item.rankLast);
          if (buyReasons) {
            var buyBadge = el('span', null, '買い');
            buyBadge.style.display = 'inline-block';
            buyBadge.style.marginLeft = '6px';
            buyBadge.style.padding = '0 8px';
            buyBadge.style.fontSize = '12px';
            buyBadge.style.fontWeight = 'bold';
            buyBadge.style.lineHeight = '1.7';
            buyBadge.style.color = '#ffffff';
            buyBadge.style.background = '#b3261e';
            buyBadge.style.borderRadius = '6px';
            buyBadge.style.whiteSpace = 'nowrap';
            buyBadge.style.verticalAlign = 'middle';
            nameNode.appendChild(buyBadge);
            var buyWhy = el('span', null, buyReasons.join('・'));
            buyWhy.style.marginLeft = '6px';
            buyWhy.style.fontSize = '11px';
            buyWhy.style.fontWeight = 'normal';
            buyWhy.style.color = '#555555';
            buyWhy.style.whiteSpace = 'normal';
            nameNode.appendChild(buyWhy);
          }
          mainTd.appendChild(nameNode);
          if (scratched[row.number]) mainTd.appendChild(el('div', 'hsub', '取消'));
          var spark = el('div');
          spark.innerHTML = oddsTrendSparkline(item.series);
          mainTd.appendChild(spark);
          if (seen.length) {
            mainTd.appendChild(wrapLine('hsub',
              seen[0].toFixed(1) + ' → ' + seen[seen.length - 1].toFixed(1)));
            /* The direction of the move, spelled out with an arrow
               and a colour, so the numbers are not left to speak for
               themselves (2026-12-04, user report "わかりにくい").
               Needs two recorded points; a single point has no
               direction to read. */
            if (seen.length >= 2) {
              var dir = oddsTrendDirection(seen[0], seen[seen.length - 1]);
              if (dir) {
                var dirNode = el('div', 'hsub');
                dirNode.style.whiteSpace = 'normal';
                dirNode.style.overflow = 'visible';
                dirNode.style.textOverflow = 'clip';
                var dirSpan = el('span', null, dir.arrow + ' ' + dir.label);
                dirSpan.style.color = dir.color;
                dirSpan.style.fontWeight = 'bold';
                dirNode.appendChild(dirSpan);
                mainTd.appendChild(dirNode);
              }
            }
            if (item.rankFirst != null && item.rankLast != null) {
              mainTd.appendChild(wrapLine('hsub',
                '人気 ' + item.rankFirst + ' → ' + item.rankLast));
            }
          }
          tr.appendChild(mainTd);
          tr.appendChild(el('td', 'winprob', item.odds != null ? item.odds.toFixed(1) : ''));
          tr.appendChild(el('td', 'top3prob', item.rankLast != null ? String(item.rankLast) : ''));
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        slot.appendChild(table);
        slot.appendChild(el('p', 'hsub',
          '記録時点：' + points.map(function (p) { return String(p.label || ''); }).join(' → ')));
      }).catch(function () {
        slot.appendChild(el('p', 'jushoshiki-none', 'オッズ推移はまだありません（記録が始まると表示されます）'));
      });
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
    else if (seg[0] === 'o' && seg.length >= 2) renderOddsTrend(seg.slice(1).join('/'));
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
      raceCache = {};
      btn.textContent = '更新中…';
      btn.disabled = true;
      render();
      setTimeout(function () { btn.textContent = '⟳ 更新'; btn.disabled = false; }, 1200);
    });
    document.body.appendChild(btn);
  }

  window.addEventListener('hashchange', render);
  addRefreshButton();
  render();
})();
