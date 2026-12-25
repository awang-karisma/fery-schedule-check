/* Ferry ticket availability checker: static front end.
 * Reads ./schedules.json and ./changes.json (or ./sample/* with ?sample=1).
 * Data contract: docs/data-schema.md
 */
(function () {
  'use strict';

  var REFRESH_MS = 5 * 60 * 1000;
  var CHANGES_PAGE = 20;

  var search = new URLSearchParams(location.search);
  var IS_SAMPLE = search.get('sample') === '1';
  var BASE = IS_SAMPLE ? './sample/' : './';

  var SHORT_NAMES = { alp: 'ALP', ferizy: 'Ferizy' };
  var DEFAULT_PROVIDERS = ['alp', 'ferizy'];
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  var ZONES = { '+07:00': 'WIB', '+08:00': 'WITA', '+09:00': 'WIT' };

  var state = {
    data: null,          // last good schedules.json
    changes: [],         // last good changes.json (array)
    schedulesError: null,
    changesError: null,
    changesMissing: false,
    lastAttempt: null,   // Date.now() of the last fetch attempt
    lastSuccess: null,
    loading: false,
    showAllChanges: false,
    filters: { provider: 'all', match: false, trip: 'all' }
  };

  var $ = function (id) { return document.getElementById(id); };

  /* ---------- tiny DOM helper (always textContent, never innerHTML) ---------- */
  function h(tag, attrs) {
    var el = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v === null || v === undefined || v === false) return;
        if (k === 'class') el.className = v;
        else if (k === 'text') el.textContent = v;
        else if (k.slice(0, 2) === 'on' && typeof v === 'function') el.addEventListener(k.slice(2), v);
        else el.setAttribute(k, v === true ? '' : String(v));
      });
    }
    for (var i = 2; i < arguments.length; i++) append(el, arguments[i]);
    return el;
  }
  function append(el, kid) {
    if (kid === null || kid === undefined || kid === false) return;
    if (Array.isArray(kid)) { kid.forEach(function (k) { append(el, k); }); return; }
    el.appendChild(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); }

  /* ---------- formatting ---------- */
  function formatIDR(n) {
    if (typeof n !== 'number' || !isFinite(n)) return '–';
    var neg = n < 0;
    var s = String(Math.round(Math.abs(n))).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
    return (neg ? '-' : '') + 'Rp' + s;
  }

  // Parse "YYYY-MM-DD" into a UTC Date (calendar arithmetic only).
  function parseYMD(s) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || '');
    return m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])) : null;
  }
  function ymd(d) { return d.toISOString().slice(0, 10); }
  function addDays(s, n) {
    var d = parseYMD(s);
    if (!d) return null;
    d.setUTCDate(d.getUTCDate() + n);
    return ymd(d);
  }
  function dayLabel(s) {
    var d = parseYMD(s);
    if (!d) return s;
    return WEEKDAYS[d.getUTCDay()] + ' ' + d.getUTCDate() + ' ' + MONTHS[d.getUTCMonth()] + ' ' + d.getUTCFullYear();
  }
  // Wall-clock parts of an ISO string in its *own* offset (no timezone conversion).
  function isoParts(iso) {
    var m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?/.exec(iso || '');
    if (!m) return null;
    var off = m[3] || '';
    if (off === 'Z') off = '+00:00';
    else if (off && off.indexOf(':') < 0) off = off.slice(0, 3) + ':' + off.slice(3);
    return { date: m[1], time: m[2], offset: off };
  }
  function zoneLabel(off) {
    if (!off) return '';
    return ZONES[off] || ('UTC' + off);
  }
  function formatIsoWall(iso, withZone) {
    var p = isoParts(iso);
    if (!p) return iso || '–';
    var d = parseYMD(p.date);
    var s = WEEKDAYS[d.getUTCDay()] + ' ' + d.getUTCDate() + ' ' + MONTHS[d.getUTCMonth()] + ' ' + p.time;
    return withZone && p.offset ? s + ' ' + zoneLabel(p.offset) : s;
  }
  // All run/fetch timestamps are ISO 8601 strings with offset; returns ms or NaN.
  function tsMs(v) {
    return typeof v === 'string' && v ? new Date(v).getTime() : NaN;
  }
  function tsIso(v) {
    var t = tsMs(v);
    return isNaN(t) ? null : new Date(t).toISOString();
  }
  function relTime(ts) {
    var t = tsMs(ts);
    if (isNaN(t)) return '';
    var diff = Date.now() - t;
    var future = diff < 0;
    var sec = Math.abs(diff) / 1000;
    var out;
    if (sec < 60) return future ? 'in under a minute' : 'just now';
    if (sec < 3600) out = plural(Math.floor(sec / 60), 'minute');
    else if (sec < 86400) out = plural(Math.floor(sec / 3600), 'hour');
    else out = plural(Math.floor(sec / 86400), 'day');
    return future ? 'in ' + out : out + ' ago';
  }
  function plural(n, word) { return n + ' ' + word + (n === 1 ? '' : 's'); }
  // ISO timestamp shown in the viewer's locale and time zone, with tz name.
  function formatLocal(ts) {
    var t = tsMs(ts);
    if (isNaN(t)) return '–';
    try {
      return new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short',
        hour: '2-digit', minute: '2-digit', timeZoneName: 'short' }).format(new Date(t));
    } catch (e) { return new Date(t).toLocaleString(); }
  }
  // <time>local</time> (<span data-rel>x min ago</span>), refreshed by the 30 s ticker.
  function timeWithRel(ts) {
    if (isNaN(tsMs(ts))) return h('span', { class: 'muted', text: 'never' });
    return h('span', { class: 'time-rel' },
      h('time', { datetime: tsIso(ts), title: tsIso(ts), text: formatLocal(ts) }), ' (',
      h('span', { 'data-rel': ts, text: relTime(ts) }), ')');
  }
  // "Data is 3 hours old." for a timestamp (never negative).
  function ageText(ts) {
    var t = tsMs(ts);
    if (isNaN(t)) return '';
    var min = Math.max(0, Math.floor((Date.now() - t) / 60000));
    var age = min < 1 ? 'less than a minute'
      : min < 60 ? plural(min, 'minute')
      : min < 1440 ? plural(Math.floor(min / 60), 'hour')
      : plural(Math.floor(min / 1440), 'day');
    return ' Data is ' + age + ' old.';
  }
  function clockNow(ms) {
    var d = new Date(ms);
    return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  }
  function safeUrl(u) {
    return typeof u === 'string' && /^https?:\/\//i.test(u) ? u : null;
  }
  function shortName(key) { return SHORT_NAMES[key] || key; }
  function providerName(key) {
    var p = state.data && state.data.providers && state.data.providers[key];
    return (p && p.name) || shortName(key);
  }

  /* ---------- URL hash <-> filter state ---------- */
  function readHash() {
    var hp = new URLSearchParams(location.hash.replace(/^#/, ''));
    var prov = hp.get('provider') || 'all';
    if (!/^[a-z0-9_-]+$/i.test(prov)) prov = 'all';
    state.filters.provider = prov;
    state.filters.match = hp.get('match') === '1';
    var trip = hp.get('trip') || 'all';
    state.filters.trip = /^[a-z0-9_.-]+$/i.test(trip) ? trip : 'all';
  }
  function writeHash() {
    var hp = new URLSearchParams();
    if (state.filters.trip !== 'all') hp.set('trip', state.filters.trip);
    if (state.filters.provider !== 'all') hp.set('provider', state.filters.provider);
    if (state.filters.match) hp.set('match', '1');
    var str = hp.toString();
    var url = location.pathname + location.search + (str ? '#' + str : '');
    history.replaceState(null, '', url);
  }

  /* ---------- fetching ---------- */
  function fetchJson(name) {
    return fetch(BASE + name + '?t=' + Date.now(), { cache: 'no-store' }).then(function (r) {
      if (r.status === 404) return { missing: true };
      if (!r.ok) throw new Error('HTTP ' + r.status + ' for ' + name);
      return r.json().then(function (j) { return { json: j }; }, function () {
        throw new Error(name + ' is not valid JSON');
      });
    });
  }

  function load() {
    if (state.loading) return;
    state.loading = true;
    state.lastAttempt = Date.now();
    renderFetchStatus();

    var pSched = fetchJson('schedules.json').then(function (res) {
      if (res.missing) throw new Error('schedules.json not found (has the scraper run yet?)');
      var j = res.json;
      if (!j || typeof j !== 'object' || !Array.isArray(j.schedules)) {
        throw new Error('schedules.json has an unexpected shape');
      }
      state.data = j;
      state.schedulesError = null;
    }).catch(function (e) {
      state.schedulesError = e && e.message ? e.message : String(e);
    });

    var pChanges = fetchJson('changes.json').then(function (res) {
      if (res.missing) {
        state.changes = [];
        state.changesMissing = true;
      } else {
        state.changes = Array.isArray(res.json) ? res.json : [];
        state.changesMissing = false;
      }
      state.changesError = null;
    }).catch(function (e) {
      state.changesError = e && e.message ? e.message : String(e);
    });

    Promise.all([pSched, pChanges]).then(function () {
      state.loading = false;
      if (!state.schedulesError) state.lastSuccess = Date.now();
      renderAll();
    });
  }

  /* ---------- trips ---------- */
  var DEFAULT_TRIP = '_default';
  var OTHER_TRIP = '_other';

  // Trips in configured order. Old snapshots without `trips` become a single trip
  // built from query.origin/destination that holds every schedule.
  function getTrips() {
    var d = state.data;
    if (!d) return [];
    var list = [];
    if (Array.isArray(d.trips) && d.trips.length) {
      d.trips.forEach(function (t) {
        if (t && t.id != null) list.push({ id: String(t.id), label: t.label || (t.origin || '?') + ' → ' + (t.destination || '?'),
          routes: Array.isArray(t.routes) ? t.routes.filter(Boolean) : [],
          errors: t.errors && typeof t.errors === 'object' ? t.errors : {} });
      });
      // Schedules pointing at an unknown trip id still get shown somewhere.
      var known = {};
      list.forEach(function (t) { known[t.id] = true; });
      var orphan = (d.schedules || []).some(function (s) { return !known[String(s.trip)]; });
      if (orphan) list.push({ id: OTHER_TRIP, label: 'Other departures', routes: [], errors: {} });
      return list;
    }
    var q = d.query || {};
    var provs = d.providers || {};
    var routes = Object.keys(provs).filter(function (k) { return provs[k] && provs[k].route; })
      .map(function (k) { return { provider: k, label: provs[k].route }; });
    return [{ id: DEFAULT_TRIP, label: q.origin || q.destination ? (q.origin || '?') + ' → ' + (q.destination || '?') : 'All departures',
      routes: routes, errors: {}, legacy: true }];
  }
  function tripOf(s, trips) {
    if (trips.length === 1 && trips[0].legacy) return DEFAULT_TRIP;
    var id = String(s.trip);
    for (var i = 0; i < trips.length; i++) if (trips[i].id === id && id !== OTHER_TRIP) return id;
    return OTHER_TRIP;
  }
  function tripLabel(id) {
    var trips = getTrips();
    for (var i = 0; i < trips.length; i++) if (trips[i].id === String(id)) return trips[i].label;
    return id ? String(id) : '';
  }
  // Providers with a non-empty error for this trip, honouring the provider filter.
  function tripErrorKeys(trip) {
    var f = state.filters.provider;
    return Object.keys(trip.errors || {}).filter(function (k) {
      return trip.errors[k] != null && trip.errors[k] !== '' && (f === 'all' || f === k);
    });
  }
  function tripErrorsBox(trip) {
    var keys = tripErrorKeys(trip);
    if (!keys.length) return null;
    return h('div', { class: 'trip-errors', role: 'note' },
      keys.map(function (k) {
        return h('p', null,
          h('span', { class: 'badge provider-' + k, text: shortName(k) }), ' ',
          h('strong', { text: 'could not be checked for this trip. ' }),
          h('span', { class: 'trip-error-msg', text: String(trip.errors[k]) }),
          ' ', h('span', { class: 'muted', text: 'Its ' + shortName(k) + ' schedules may be stale.' }));
      }));
  }
  function routesText(trip) {
    return trip.routes.map(function (r) { return shortName(r.provider) + ': ' + (r.label || '?'); }).join(' · ');
  }

  /* ---------- rendering: header ---------- */
  function renderHeader() {
    var d = state.data;
    $('sample-banner').hidden = !IS_SAMPLE;
    if (!d) return;
    var q = d.query || {};
    var trips = getTrips().filter(function (t) { return t.id !== OTHER_TRIP; });
    var title = trips.length === 1 ? trips[0].label : 'Ferry availability: ' + plural(trips.length, 'trip');
    $('route-title').textContent = title;
    document.title = trips.length === 1 ? title + ' · Ferry availability' : title;

    var bits = [];
    var tripNames = Array.isArray(q.trips) && q.trips.length ? q.trips : trips.map(function (t) { return t.label; });
    if (trips.length > 1 || (Array.isArray(q.trips) && q.trips.length > 1)) bits.push('Trips: ' + tripNames.join(', '));
    var pax = q.passengers || {};
    var paxParts = [];
    if (pax.adult) paxParts.push(plural(pax.adult, 'adult'));
    if (pax.child) paxParts.push(pax.child === 1 ? '1 child' : pax.child + ' children');
    if (pax.infant) paxParts.push(plural(pax.infant, 'infant'));
    bits.push(paxParts.length ? paxParts.join(', ') : 'no passengers');
    if (q.vehicle_class) bits.push('vehicle class ' + q.vehicle_class);
    else bits.push('no vehicle');
    if (q.passenger_class) bits.push('passenger class ' + q.passenger_class);
    var summary = $('query-summary');
    clear(summary);
    append(summary, bits.join(' · '));

    var gen = $('generated-at');
    gen.textContent = formatLocal(d.generated_at);
    if (tsIso(d.generated_at)) gen.setAttribute('datetime', tsIso(d.generated_at));
    renderRelative();

    // Last data update: last_run is the last run that produced new data (falls back to generated_at when last_run is absent).
    var lr = (d.last_run && typeof d.last_run === 'object') ? d.last_run : null;
    var runAt = lr && lr.at != null ? lr.at : d.generated_at;
    var runBox = $('last-run');
    clear(runBox);
    var runUrl = lr ? safeUrl(lr.url) : null;
    var runLabel = lr && lr.run_number ? 'run #' + lr.run_number : (runUrl ? 'view run' : null);
    append(runBox, timeWithRel(runAt));
    if (runUrl) {
      append(runBox, [' · ', h('a', { href: runUrl, target: '_blank', rel: 'noopener noreferrer' }, runLabel,
        h('span', { class: 'visually-hidden', text: ' on GitHub Actions (opens in a new tab)' }))]);
    } else if (runLabel) {
      append(runBox, ' · ' + runLabel);
    }
    if (!lr) append(runBox, h('span', { class: 'muted', text: ' (from generated_at)' }));

    var note = $('pages-note');
    if (typeof d.pages_note === 'string' && d.pages_note.trim()) {
      note.textContent = d.pages_note;
      note.hidden = false;
    } else {
      note.hidden = true;
    }

    var range = $('window-range');
    var w = d.window || {};
    range.textContent = w.from && w.to ? '(' + dayLabel(w.from) + ' – ' + dayLabel(w.to) + ')' : '';
  }

  function renderRelative() {
    var d = state.data;
    if (!d) return;
    var rel = relTime(d.generated_at);
    $('generated-rel').textContent = rel ? '(' + rel + ')' : '';
    // Quiet periods are normal (Pages redeploys only on data changes), so warn
    // only when a provider reported an error and its schedules are stale.
    var provs = d.providers || {};
    var failed = Object.keys(provs).filter(function (k) { return provs[k] && provs[k].status === 'error'; });
    var warn = $('outdated-warning');
    if (failed.length) {
      warn.hidden = false;
      warn.textContent = failed.map(shortName).join(', ') + ' could not be checked on the last run; ' +
        (failed.length === 1 ? 'its' : 'their') + ' schedules are stale.';
    } else {
      warn.hidden = true;
    }
  }

  function providerKeys() {
    var keys = DEFAULT_PROVIDERS.slice();
    var d = state.data;
    if (d && d.providers) Object.keys(d.providers).forEach(function (k) { if (keys.indexOf(k) < 0) keys.push(k); });
    if (d && d.schedules) d.schedules.forEach(function (s) { if (s.provider && keys.indexOf(s.provider) < 0) keys.push(s.provider); });
    return keys;
  }

  function renderProviders() {
    var ul = $('provider-status');
    clear(ul);
    var d = state.data;
    if (!d || !d.providers) return;
    Object.keys(d.providers).forEach(function (key) {
      var p = d.providers[key] || {};
      var ok = p.status === 'ok';
      // status "ok" with an error = some trips failed, others worked (amber, not red).
      var partial = ok && p.error != null && p.error !== '';
      var url = safeUrl(p.url);
      var li = h('li', { class: 'provider-chip ' + (!ok ? 'is-error' : partial ? 'is-warn' : 'is-ok') },
        h('span', { class: 'badge provider-' + key, text: shortName(key) }),
        h('span', { class: 'status-word' },
          h('span', { class: 'dot', 'aria-hidden': 'true' }),
          !ok ? 'Error' : partial ? 'OK, some trips failed' : 'OK'),
        url ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, p.name || shortName(key)) : (p.name || shortName(key)),
        p.route ? h('span', { class: 'muted', text: p.route }) : null,
        !ok ? h('span', { class: 'provider-error', text: p.error || 'Unknown error' }) : null,
        partial ? h('span', { class: 'provider-warning', text: String(p.error) }) : null,
        // Fields absent from older snapshots are left out; null means "never".
        h('dl', { class: 'provider-times' },
          h('div', null, h('dt', { text: 'Checked:' }), h('dd', null, timeWithRel(p.fetched_at))),
          'last_success_at' in p ? h('div', { class: !ok ? 'provider-old' : null },
            h('dt', { text: 'Last successful update:' }),
            h('dd', null, timeWithRel(p.last_success_at),
              !ok ? h('strong', { class: 'old-warning', 'data-age': p.last_success_at != null ? p.last_success_at : null,
                text: p.last_success_at != null ? ageText(p.last_success_at) : ' No successful fetch on record.' }) : null)) : null,
          'last_changed_at' in p ? h('div', { title: 'Last time this source\'s data changed, quota changes included' }, h('dt', { text: 'Last change:' }), h('dd', null, timeWithRel(p.last_changed_at))) : null
        ),
        !ok ? h('span', { class: 'muted', text: 'Showing last known schedules, marked stale.' }) : null,
        partial ? h('span', { class: 'muted', text: 'Affected trips show a warning; their schedules from this provider may be stale.' }) : null
      );
      ul.appendChild(li);
    });
  }

  function renderFetchStatus() {
    var t = $('fetch-status-text');
    var box = $('fetch-status');
    var parts = [];
    var isErr = false;
    if (state.loading) parts.push('Loading…');
    else if (state.schedulesError) {
      isErr = true;
      parts.push('Could not load schedules: ' + state.schedulesError + '.');
      if (state.data) parts.push('Showing the last data loaded at ' + clockNow(state.lastSuccess) + '.');
    } else if (state.lastSuccess) {
      parts.push('Checked at ' + clockNow(state.lastSuccess) + '; refreshes every 5 minutes.');
    }
    if (!state.loading && state.changesError) {
      isErr = true;
      parts.push('Could not load changes: ' + state.changesError + '.');
    }
    t.textContent = parts.join(' ');
    box.classList.toggle('is-error', isErr);
    $('refresh-btn').disabled = state.loading;
  }

  /* ---------- rendering: filters ---------- */
  // Keep a radio group in sync; rebuild only when its options change, so keyboard focus is kept.
  function syncRadios(wrap, name, options, current) {
    var sel = 'input[name=' + name + ']';
    var existing = Array.prototype.map.call(wrap.querySelectorAll(sel), function (i) { return i.value + '=' + i.getAttribute('data-label'); });
    var wanted = options.map(function (o) { return o.value + '=' + o.label; });
    if (existing.join('|') !== wanted.join('|')) {
      clear(wrap);
      options.forEach(function (o) {
        wrap.appendChild(h('label', null, h('input', { type: 'radio', name: name, value: o.value, 'data-label': o.label }), ' ',
          h('span', { text: o.label })));
      });
    }
    Array.prototype.forEach.call(wrap.querySelectorAll(sel), function (i) { i.checked = i.value === current; });
  }

  function renderFilterControls() {
    var keys = ['all'].concat(providerKeys());
    if (keys.indexOf(state.filters.provider) < 0) state.filters.provider = 'all';
    syncRadios($('provider-options'), 'provider',
      keys.map(function (k) { return { value: k, label: k === 'all' ? 'All' : shortName(k) }; }), state.filters.provider);

    var trips = getTrips();
    var fs = $('trip-filter');
    if (state.data) {
      var ids = trips.map(function (t) { return t.id; });
      if (state.filters.trip !== 'all' && ids.indexOf(state.filters.trip) < 0) { state.filters.trip = 'all'; writeHash(); }
    }
    fs.hidden = trips.length < 2;
    if (trips.length >= 2) {
      syncRadios($('trip-options'), 'trip',
        [{ value: 'all', label: 'All trips' }].concat(trips.map(function (t) { return { value: t.id, label: t.label }; })),
        state.filters.trip);
    }
    $('only-match').checked = state.filters.match;
  }

  /* ---------- rendering: days ---------- */
  function sortedSchedules() {
    var list = (state.data && state.data.schedules) || [];
    return list.slice().sort(function (a, b) {
      var ta = Date.parse(a.departure), tb = Date.parse(b.departure);
      if (isNaN(ta)) ta = Infinity;
      if (isNaN(tb)) tb = Infinity;
      if (ta !== tb) return ta - tb;
      return String(a.provider).localeCompare(String(b.provider));
    });
  }

  function dayKey(s) {
    var p = isoParts(s.departure);
    return p ? p.date : 'unknown';
  }

  function windowDays() {
    var w = (state.data && state.data.window) || {};
    var out = [];
    if (parseYMD(w.from) && parseYMD(w.to)) {
      for (var d = w.from, i = 0; d <= w.to && i < 62; d = addDays(d, 1), i++) out.push(d);
    }
    return out;
  }

  function todayInJakarta() {
    try {
      return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Jakarta', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
    } catch (e) { return ymd(new Date()); }
  }

  function renderDays() {
    var root = $('days');
    clear(root);
    if (!state.data) {
      root.appendChild(h('p', { class: state.schedulesError ? 'error-box' : 'empty' },
        state.schedulesError ? 'No schedule data available yet. ' + state.schedulesError : 'Loading schedules…'));
      return;
    }
    var trips = getTrips();
    var byTrip = {};
    sortedSchedules().forEach(function (s) {
      var id = tripOf(s, trips);
      (byTrip[id] = byTrip[id] || []).push(s);
    });
    var selected = state.filters.trip;
    var shownTrips = trips.length === 1 ? trips
      : trips.filter(function (t) { return selected === 'all' || t.id === selected; });
    if (!shownTrips.length) {
      root.appendChild(h('p', { class: 'empty', text: 'No trips configured.' }));
      return;
    }
    if (shownTrips.length === 1) {
      // One trip: show it directly, with its provider routes as a subtitle.
      var t = shownTrips[0];
      if (t.routes.length || trips.length > 1) {
        root.appendChild(h('p', { class: 'trip-routes' },
          trips.length > 1 ? h('strong', { text: t.label + ' ' }) : null,
          t.routes.length ? h('span', { class: 'muted', text: routesText(t) }) : null));
      }
      append(root, tripErrorsBox(t));
      renderTripDays(root, t, byTrip[t.id] || [], 'h3');
      return;
    }
    shownTrips.forEach(function (t) {
      var list = byTrip[t.id] || [];
      var headId = 'trip-' + t.id;
      var nMatch = list.filter(function (s) { return s.match_available === true; }).length;
      var sec = h('section', { class: 'trip', 'aria-labelledby': headId },
        h('h3', { id: headId, class: 'trip-head' },
          h('span', { text: t.label }),
          h('span', { class: 'trip-meta', text: plural(list.length, 'departure') + ' · ' + nMatch + ' matching & available' })),
        t.routes.length ? h('p', { class: 'trip-routes muted', text: routesText(t) }) : null,
        tripErrorsBox(t));
      renderTripDays(sec, t, list, 'h4');
      root.appendChild(sec);
    });
  }

  function renderTripDays(root, trip, schedules, headTag) {
    var f = state.filters;
    var byDay = {};
    schedules.forEach(function (s) {
      var k = dayKey(s);
      (byDay[k] = byDay[k] || []).push(s);
    });
    var days = windowDays();
    Object.keys(byDay).forEach(function (k) { if (days.indexOf(k) < 0) days.push(k); });
    days.sort();

    // A provider filter for a provider that does not serve this trip: say so once.
    // Legacy single trip covers every provider; its routes are display-only.
    var tripProviders = trip.legacy ? [] : trip.routes.map(function (r) { return r.provider; });
    if (f.provider !== 'all' && tripProviders.length && tripProviders.indexOf(f.provider) < 0 &&
        !schedules.some(function (s) { return s.provider === f.provider; })) {
      root.appendChild(h('p', { class: 'empty', text: 'No ' + shortName(f.provider) + ' route is configured for this trip.' }));
      return;
    }

    var providers = (state.data && state.data.providers) || {};
    // "Could not be checked" only when this trip has an error for the provider,
    // or the provider failed entirely (and serves this trip).
    var erroredProviders = Object.keys(providers).filter(function (k) {
      return providers[k] && providers[k].status !== 'ok' && (f.provider === 'all' || f.provider === k) &&
        (!tripProviders.length || tripProviders.indexOf(k) >= 0);
    });
    tripErrorKeys(trip).forEach(function (k) { if (erroredProviders.indexOf(k) < 0) erroredProviders.push(k); });
    var today = todayInJakarta();

    days.forEach(function (day) {
      var dayAll = byDay[day] || [];
      var forProvider = dayAll.filter(function (s) { return f.provider === 'all' || s.provider === f.provider; });
      var shown = forProvider.filter(function (s) { return !f.match || s.match_available === true; });
      var nMatch = forProvider.filter(function (s) { return s.match_available === true; }).length;

      var headId = 'day-' + trip.id + '-' + day;
      var headBits = [h('span', { class: 'day-name', text: dayLabel(day) })];
      if (day === today) headBits.push(h('span', { class: 'tag tag-today', text: 'Today' }));
      var meta = forProvider.length
        ? plural(forProvider.length, 'departure') + ' · ' + nMatch + ' matching & available'
        : 'no departures';
      var section = h('section', { class: 'day' + (forProvider.length ? '' : ' day-empty') + (nMatch ? ' day-has-match' : ''), 'aria-labelledby': headId },
        h(headTag, { id: headId, class: 'day-head' }, headBits, h('span', { class: 'day-meta', text: meta }))
      );

      if (!forProvider.length) {
        var note = erroredProviders.length
          ? ' (' + erroredProviders.map(shortName).join(', ') + ' could not be checked, so this may be incomplete)'
          : '';
        section.appendChild(h('p', { class: 'no-schedule' },
          h('span', { class: 'no-schedule-icon', 'aria-hidden': 'true', text: '○' }),
          h('strong', { text: 'No schedule published yet' }),
          f.provider !== 'all' ? ' for ' + shortName(f.provider) : '',
          note));
      } else if (!shown.length) {
        section.appendChild(h('p', { class: 'filtered-out' },
          plural(forProvider.length, 'departure') + ' hidden: none is matching & available. ',
          h('button', { type: 'button', class: 'linklike', onclick: function () { setFilters({ match: false }); } }, 'Show all')));
      } else {
        var ul = h('ul', { class: 'departures' });
        shown.forEach(function (s) { ul.appendChild(renderDeparture(s)); });
        section.appendChild(ul);
      }
      root.appendChild(section);
    });
  }

  function renderDeparture(s) {
    var dep = isoParts(s.departure);
    var available = s.match_available === true;
    var classes = Array.isArray(s.classes) ? s.classes : [];
    var matching = classes.filter(function (c) { return c && c.matches; });
    var others = classes.filter(function (c) { return c && !c.matches; });
    var url = safeUrl(s.booking_url);
    // Ferizy publishes port check-in slots, not sailings (no ship, no arrival).
    var kind = s.provider === 'ferizy' ? 'Check-in' : 'Departure';

    var tags = [
      h('span', { class: 'badge provider-' + s.provider, text: shortName(s.provider), title: providerName(s.provider) }),
      available
        ? h('span', { class: 'tag tag-avail' }, h('span', { 'aria-hidden': 'true', text: '✓ ' }), 'Available for your query')
        : h('span', { class: 'tag tag-unavail' }, h('span', { 'aria-hidden': 'true', text: '✕ ' }), 'Not available for your query'),
      s.stale ? h('span', { class: 'tag tag-stale', title: 'The provider could not be checked on the last run; this is the last known data.' }, 'Stale') : null
    ];

    var li = h('li', { class: 'departure ' + (available ? 'is-avail' : 'is-unavail') + (s.stale ? ' is-stale' : '') },
      h('div', { class: 'dep-top' },
        h('div', null,
          h('span', { class: 'dep-kind', text: kind }),
          h('time', { class: 'dep-time', datetime: s.departure || null }, dep ? dep.time : '??:??',
            dep && dep.offset ? h('span', { class: 'zone', text: ' ' + zoneLabel(dep.offset) }) : null)),
        h('div', { class: 'dep-tags' }, tags)
      ),
      s.ship ? h('p', { class: 'ship', text: s.ship })
        : (s.provider === 'ferizy' ? null : h('p', { class: 'ship muted', text: 'Ship not listed' })),
      h('dl', { class: 'dep-info' },
        h('div', null, h('dt', { text: s.provider === 'ferizy' ? 'Check-in' : 'Departs' }), h('dd', null, s.departure_text || formatIsoWall(s.departure, true), s.origin_port ? h('span', { class: 'muted', text: ' · ' + s.origin_port }) : null)),
        (s.arrival_text || s.arrival)
          ? h('div', null, h('dt', { text: 'Arrives' }), h('dd', null, s.arrival_text || formatIsoWall(s.arrival, true), s.destination_port ? h('span', { class: 'muted', text: ' · ' + s.destination_port }) : null))
          : (s.destination_port ? h('div', null, h('dt', { text: 'To' }), h('dd', { text: s.destination_port })) : null)
      ),
      classes.length ? null : h('p', { class: 'muted', text: 'No class information.' }),
      matching.length ? renderClassList(matching) : null,
      others.length
        ? (matching.length
          ? h('details', { class: 'other-classes' }, h('summary', null, 'Other classes (' + others.length + ')'), renderClassList(others))
          : renderClassList(others))
        : null,
      url ? h('p', { class: 'book' }, h('a', { class: 'btn btn-book', href: url, target: '_blank', rel: 'noopener noreferrer' },
        'Book on ' + shortName(s.provider), h('span', { class: 'visually-hidden', text: ' (opens in a new tab)' }), h('span', { 'aria-hidden': 'true', text: ' ↗' }))) : null
    );
    return li;
  }

  function renderClassList(list) {
    var ul = h('ul', { class: 'classes' });
    list.forEach(function (c) {
      var avail = c.available === true;
      ul.appendChild(h('li', { class: 'cls' + (c.matches ? ' cls-match' : '') + (avail ? ' cls-avail' : ' cls-unavail') },
        h('span', { class: 'cls-name' },
          c.matches ? h('span', { class: 'tag tag-yours', text: 'Your class' }) : null,
          c.name || 'Unnamed class'),
        h('span', { class: 'cls-meta' },
          h('span', { class: 'cls-status' }, h('span', { class: 'dot', 'aria-hidden': 'true' }), c.status || (avail ? 'available' : 'unavailable')),
          h('span', { class: 'cls-price', text: formatIDR(c.price) }),
          typeof c.quota === 'number' ? h('span', { class: 'cls-quota', text: 'quota ' + c.quota }) : null)
      ));
    });
    return ul;
  }

  /* ---------- rendering: changes ---------- */
  function renderChanges() {
    var root = $('changes');
    clear(root);
    var list = (state.changes || []).filter(function (e) { return e && typeof e === 'object'; }).slice();
    list.sort(function (a, b) { return (tsMs(b.at) || 0) - (tsMs(a.at) || 0); });

    if (state.changesError && !list.length) {
      root.appendChild(h('p', { class: 'error-box', text: 'Could not load recent changes: ' + state.changesError }));
      return;
    }
    if (!list.length) {
      root.appendChild(h('p', { class: 'empty', text: state.changesMissing
        ? 'No changes recorded yet. Changes appear here after the scraper has run at least twice.'
        : 'No changes recorded yet.' }));
      return;
    }
    var shown = state.showAllChanges ? list : list.slice(0, CHANGES_PAGE);
    var ol = h('ol', { class: 'change-list' });
    shown.forEach(function (ev) {
      var body = [];
      body.push(changeGroup('Added', 'added', ev.added, function (it) {
        return [it.match_available === true ? h('span', { class: 'tag tag-avail', text: 'available' })
          : it.match_available === false ? h('span', { class: 'tag tag-unavail', text: 'not available' }) : null];
      }));
      body.push(changeGroup('Removed', 'removed', ev.removed));
      body.push(changeGroup('Changed', 'changed', ev.changed, function (it) {
        var det = Array.isArray(it.details) ? it.details : [];
        return det.length ? h('ul', { class: 'change-details' }, det.map(function (d) { return h('li', { text: String(d) }); })) : null;
      }));
      ol.appendChild(h('li', { class: 'change' },
        h('p', { class: 'change-head' },
          h('time', { datetime: tsIso(ev.at), text: formatLocal(ev.at) }),
          h('span', { class: 'muted', 'data-rel': ev.at != null ? ev.at : null, text: relTime(ev.at) }),
          h('span', { class: 'change-summary', text: ev.summary || '' })),
        body));
    });
    root.appendChild(ol);
    if (list.length > CHANGES_PAGE) {
      root.appendChild(h('button', { type: 'button', class: 'btn', onclick: function () {
        state.showAllChanges = !state.showAllChanges;
        renderChanges();
      } }, state.showAllChanges ? 'Show fewer' : 'Show all ' + list.length + ' changes'));
    }
  }

  function changeGroup(label, cls, items, extra) {
    if (!Array.isArray(items) || !items.length) return null;
    return h('div', { class: 'change-group change-' + cls },
      h('h4', { text: label + ' (' + items.length + ')' }),
      h('ul', null, items.map(function (it) {
        it = it || {};
        var tl = it.trip != null && !(getTrips()[0] || {}).legacy ? tripLabel(it.trip) : '';
        return h('li', null,
          tl ? [h('span', { class: 'tag tag-trip', text: tl }), ' '] : null,
          h('span', { class: 'badge provider-' + it.provider, text: shortName(it.provider || '?') }), ' ',
          it.provider === 'ferizy' ? h('span', { class: 'muted', text: 'check-in ' }) : null,
          h('time', { datetime: it.departure || null, text: formatIsoWall(it.departure, true) }), ' ',
          h('span', { text: it.ship || '' }), ' ',
          extra ? extra(it) : null);
      })));
  }

  /* ---------- glue ---------- */
  function renderAll() {
    renderHeader();
    renderProviders();
    renderFetchStatus();
    renderFilterControls();
    renderDays();
    renderChanges();
  }

  function setFilters(patch) {
    Object.keys(patch).forEach(function (k) { state.filters[k] = patch[k]; });
    writeHash();
    renderFilterControls();
    renderDays();
  }

  function init() {
    readHash();
    renderFilterControls();
    $('filters').addEventListener('change', function (e) {
      var t = e.target;
      if (t.name === 'provider') setFilters({ provider: t.value });
      else if (t.name === 'trip') setFilters({ trip: t.value });
      else if (t.id === 'only-match') setFilters({ match: t.checked });
    });
    window.addEventListener('hashchange', function () {
      readHash();
      renderFilterControls();
      renderDays();
    });
    $('refresh-btn').addEventListener('click', load);

    load();
    setInterval(load, REFRESH_MS);
    setInterval(function () {
      renderRelative();
      Array.prototype.forEach.call(document.querySelectorAll('[data-rel]'), function (el) {
        el.textContent = relTime(el.getAttribute('data-rel'));
      });
      Array.prototype.forEach.call(document.querySelectorAll('[data-age]'), function (el) {
        el.textContent = ageText(el.getAttribute('data-age'));
      });
    }, 30 * 1000);
    // Catch up immediately when returning to a tab that was hidden for a while.
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'visible' && state.lastAttempt && Date.now() - state.lastAttempt > REFRESH_MS) load();
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
