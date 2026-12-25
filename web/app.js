/* Ferry ticket availability checker: static front end.
 * Reads ./schedules.json and ./changes.json (or ./sample/* with ?sample=1).
 * Data contract: docs/data-schema.md
 */
(function () {
  'use strict';

  var REFRESH_MS = 5 * 60 * 1000;
  var CHANGES_SHOWN = 5;

  var search = new URLSearchParams(location.search);
  var IS_SAMPLE = search.get('sample') === '1';
  var BASE = IS_SAMPLE ? './sample/' : './';

  // ferizycom = ferizy.com (main crossings), ferizy = trip.ferizy.com (every other port)
  var SHORT_NAMES = { alp: 'ALP', ferizycom: 'Ferizy', ferizy: 'Ferizy Trip' };
  var DEFAULT_PROVIDERS = ['alp', 'ferizycom', 'ferizy'];
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  var ZONES = { '+07:00': 'WIB', '+08:00': 'WITA', '+09:00': 'WIT' };
  // Time-of-day buckets, by port-local departure hour.
  var TIME_SLOTS = {
    morning: { from: 0, to: 12, label: 'Morning' },
    afternoon: { from: 12, to: 18, label: 'Afternoon' },
    evening: { from: 18, to: 24, label: 'Evening' }
  };
  var DEFAULT_FILTERS = { trip: 'all', provider: 'all', day: 'all', time: 'all', match: false, q: '' };

  var state = {
    data: null,          // last good schedules.json
    changes: [],         // last good changes.json (array)
    schedulesError: null,
    changesError: null,
    changesMissing: false,
    lastAttempt: null,
    lastSuccess: null,
    loading: false,
    showAllChanges: false,
    filtersOpen: false,
    filters: Object.assign({}, DEFAULT_FILTERS)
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
  function dayShort(s) {
    var d = parseYMD(s);
    return d ? WEEKDAYS[d.getUTCDay()] + ' ' + d.getUTCDate() + ' ' + MONTHS[d.getUTCMonth()] : s;
  }
  function dayRange(a, b) {
    if (a === b) return dayShort(a);
    var da = parseYMD(a), db = parseYMD(b);
    if (!da || !db) return a + ' – ' + b;
    var left = WEEKDAYS[da.getUTCDay()] + ' ' + da.getUTCDate() + (da.getUTCMonth() === db.getUTCMonth() ? '' : ' ' + MONTHS[da.getUTCMonth()]);
    return left + ' – ' + dayShort(b);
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
  function zoneLabel(off) { return off ? (ZONES[off] || 'UTC' + off) : ''; }
  function formatIsoWall(iso) {
    var p = isoParts(iso);
    if (!p) return iso || '–';
    return dayShort(p.date) + ' ' + p.time + (p.offset ? ' ' + zoneLabel(p.offset) : '');
  }
  // All run/fetch timestamps are ISO 8601 strings with offset; returns ms or NaN.
  function tsMs(v) { return typeof v === 'string' && v ? new Date(v).getTime() : NaN; }
  function tsIso(v) {
    var t = tsMs(v);
    return isNaN(t) ? null : new Date(t).toISOString();
  }
  function plural(n, word) { return n + ' ' + word + (n === 1 ? '' : 's'); }
  function relTime(ts) {
    var t = tsMs(ts);
    if (isNaN(t)) return '';
    var diff = Date.now() - t;
    var future = diff < 0;
    var sec = Math.abs(diff) / 1000;
    var out;
    if (sec < 60) return future ? 'in under a minute' : 'just now';
    if (sec < 3600) out = Math.floor(sec / 60) + ' min';
    else if (sec < 86400) out = plural(Math.floor(sec / 3600), 'hour');
    else out = plural(Math.floor(sec / 86400), 'day');
    return future ? 'in ' + out : out + ' ago';
  }
  // ISO timestamp shown in the viewer's locale and time zone, with tz name.
  function formatLocal(ts) {
    var t = tsMs(ts);
    if (isNaN(t)) return '–';
    try {
      return new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short',
        hour: '2-digit', minute: '2-digit', timeZoneName: 'short' }).format(new Date(t));
    } catch (e) { return new Date(t).toLocaleString(); }
  }
  // <time title="local time">x min ago</time>, refreshed by the 30 s ticker.
  function relEl(ts, cls) {
    if (isNaN(tsMs(ts))) return h('span', { class: 'muted', text: 'never' });
    return h('time', { class: cls || null, datetime: tsIso(ts), title: formatLocal(ts), 'data-rel': ts, text: relTime(ts) });
  }
  function ageText(ts) {
    var t = tsMs(ts);
    if (isNaN(t)) return '';
    var min = Math.max(0, Math.floor((Date.now() - t) / 60000));
    var age = min < 1 ? 'less than a minute' : min < 60 ? plural(min, 'minute')
      : min < 1440 ? plural(Math.floor(min / 60), 'hour') : plural(Math.floor(min / 1440), 'day');
    return 'Data is ' + age + ' old.';
  }
  function clockNow(ms) {
    var d = new Date(ms);
    return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  }
  function safeUrl(u) { return typeof u === 'string' && /^https?:\/\//i.test(u) ? u : null; }
  function shortName(key) { return SHORT_NAMES[key] || String(key); }
  function providerName(key) {
    var p = state.data && state.data.providers && state.data.providers[key];
    return (p && p.name) || shortName(key);
  }
  function todayInJakarta() {
    try {
      return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Jakarta', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(Date.now()));
    } catch (e) { return ymd(new Date(Date.now())); }
  }

  /* ---------- URL hash <-> filter state ---------- */
  var ID_RE = /^[a-z0-9_.-]+$/i;
  function readHash() {
    var hp = new URLSearchParams(location.hash.replace(/^#/, ''));
    var f = Object.assign({}, DEFAULT_FILTERS);
    var v;
    if ((v = hp.get('trip')) && ID_RE.test(v)) f.trip = v;
    if ((v = hp.get('provider')) && ID_RE.test(v)) f.provider = v;
    if ((v = hp.get('day')) && /^\d{4}-\d{2}-\d{2}$/.test(v)) f.day = v;
    if ((v = hp.get('time')) && TIME_SLOTS.hasOwnProperty(v)) f.time = v;
    f.match = hp.get('match') === '1';
    f.q = (hp.get('q') || '').slice(0, 100);
    state.filters = f;
  }
  function writeHash() {
    var f = state.filters;
    var hp = new URLSearchParams();
    if (f.trip !== 'all') hp.set('trip', f.trip);
    if (f.provider !== 'all') hp.set('provider', f.provider);
    if (f.day !== 'all') hp.set('day', f.day);
    if (f.time !== 'all') hp.set('time', f.time);
    if (f.match) hp.set('match', '1');
    if (f.q) hp.set('q', f.q);
    var str = hp.toString();
    history.replaceState(null, '', location.pathname + location.search + (str ? '#' + str : ''));
  }
  function activeFilterCount(onlyMore) {
    var f = state.filters, n = 0;
    if (!onlyMore && f.trip !== 'all' && getTrips().length > 1) n++;
    if (!onlyMore && f.match) n++;
    if (f.provider !== 'all') n++;
    if (f.day !== 'all') n++;
    if (f.time !== 'all') n++;
    if (f.q) n++;
    return n;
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
      if (!j || typeof j !== 'object' || !Array.isArray(j.schedules)) throw new Error('schedules.json has an unexpected shape');
      state.data = j;
      state.schedulesError = null;
    }).catch(function (e) { state.schedulesError = e && e.message ? e.message : String(e); });

    var pChanges = fetchJson('changes.json').then(function (res) {
      state.changes = res.missing ? [] : (Array.isArray(res.json) ? res.json : []);
      state.changesMissing = !!res.missing;
      state.changesError = null;
    }).catch(function (e) { state.changesError = e && e.message ? e.message : String(e); });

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
          errors: t.errors && typeof t.errors === 'object' ? t.errors : {},
          notes: t.notes && typeof t.notes === 'object' ? t.notes : {} });
      });
      var known = {};
      list.forEach(function (t) { known[t.id] = true; });
      var orphan = (d.schedules || []).some(function (s) { return !known[String(s.trip)]; });
      if (orphan) list.push({ id: OTHER_TRIP, label: 'Other departures', routes: [], errors: {}, notes: {} });
      return list;
    }
    var q = d.query || {};
    var provs = d.providers || {};
    var routes = Object.keys(provs).filter(function (k) { return provs[k] && provs[k].route; })
      .map(function (k) { return { provider: k, label: provs[k].route }; });
    return [{ id: DEFAULT_TRIP, label: q.origin || q.destination ? (q.origin || '?') + ' → ' + (q.destination || '?') : 'All departures',
      routes: routes, errors: {}, notes: {}, legacy: true }];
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
  // Providers with a non-empty error for this trip (optionally honouring the provider filter).
  function tripErrorKeys(trip, honourFilter) {
    var f = state.filters.provider;
    return Object.keys(trip.errors || {}).filter(function (k) {
      return trip.errors[k] != null && trip.errors[k] !== '' && (!honourFilter || f === 'all' || f === k);
    });
  }
  // Providers that checked this trip fine but whose route does not sell the requested ticket.
  function tripNoteKeys(trip, honourFilter) {
    var f = state.filters.provider;
    return Object.keys(trip.notes || {}).filter(function (k) {
      return trip.notes[k] != null && trip.notes[k] !== '' && (!honourFilter || f === 'all' || f === k);
    });
  }
  // "Route: vehicle class II not offered (only …)" -> ["Route: vehicle class II not offered", …]
  function noteParts(text, brief) {
    return String(text).split('; ').map(function (p) { return brief ? p.replace(/\s*\(.*\)\s*$/, '') : p; });
  }
  function routesText(trip) {
    return trip.routes.map(function (r) { return shortName(r.provider) + ': ' + (r.label || '?'); }).join(' · ');
  }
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
  function schedulesByTrip(trips) {
    var byTrip = {};
    trips.forEach(function (t) { byTrip[t.id] = []; });
    sortedSchedules().forEach(function (s) {
      var id = tripOf(s, trips);
      (byTrip[id] = byTrip[id] || []).push(s);
    });
    return byTrip;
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
  function providerKeys() {
    // providers present in the data, in the usual order; all known ones when there is no data
    var d = state.data, seen = [];
    if (d && d.providers) Object.keys(d.providers).forEach(function (k) { if (seen.indexOf(k) < 0) seen.push(k); });
    if (d && d.schedules) d.schedules.forEach(function (s) { if (s.provider && seen.indexOf(s.provider) < 0) seen.push(s.provider); });
    if (!seen.length) return DEFAULT_PROVIDERS.slice();
    var keys = DEFAULT_PROVIDERS.filter(function (k) { return seen.indexOf(k) >= 0; });
    seen.forEach(function (k) { if (keys.indexOf(k) < 0) keys.push(k); });
    return keys;
  }

  /* ---------- filtering ---------- */
  function inTimeSlot(s, slot) {
    var p = isoParts(s.departure);
    if (!p) return false;
    var hr = parseInt(p.time.slice(0, 2), 10);
    return hr >= TIME_SLOTS[slot].from && hr < TIME_SLOTS[slot].to;
  }
  function matchesSearch(s, q) {
    var hay = [s.ship, s.origin_port, s.destination_port];
    (Array.isArray(s.classes) ? s.classes : []).forEach(function (c) { if (c) hay.push(c.name); });
    return hay.join(' \u0001 ').toLowerCase().indexOf(q) >= 0;
  }
  // Everything except trip/day/provider, which decide the "published?" signal.
  function passesDetailFilters(s) {
    var f = state.filters;
    if (f.time !== 'all' && !inTimeSlot(s, f.time)) return false;
    if (f.match && s.match_available !== true) return false;
    var q = f.q.trim().toLowerCase();
    if (q && !matchesSearch(s, q)) return false;
    return true;
  }
  function passesProvider(s) { return state.filters.provider === 'all' || s.provider === state.filters.provider; }

  /* ---------- header ---------- */
  function renderHeader() {
    var d = state.data;
    $('sample-tag').hidden = !IS_SAMPLE;
    if (!d) return;
    var trips = getTrips().filter(function (t) { return t.id !== OTHER_TRIP; });
    var title = trips.length === 1 ? trips[0].label : 'Ferry availability';
    $('title').textContent = title;
    document.title = trips.length === 1 ? title + ' · Ferry availability' : 'Ferry availability · ' + plural(trips.length, 'trip');

    var q = d.query || {};
    var bits = [];
    var pax = q.passengers || {};
    var paxParts = [];
    if (pax.adult) paxParts.push(plural(pax.adult, 'adult'));
    if (pax.child) paxParts.push(pax.child === 1 ? '1 child' : pax.child + ' children');
    if (pax.infant) paxParts.push(plural(pax.infant, 'infant'));
    bits.push(paxParts.length ? paxParts.join(', ') : 'no passengers');
    bits.push(q.vehicle_class ? 'vehicle ' + q.vehicle_class : 'no vehicle');
    if (q.passenger_class) bits.push('class ' + q.passenger_class);
    $('query-summary').textContent = bits.join(' · ');

    // last_run = last run that wrote new data; falls back to generated_at.
    var lr = d.last_run && typeof d.last_run === 'object' ? d.last_run : null;
    var runAt = lr && lr.at != null ? lr.at : d.generated_at;
    var box = $('last-update');
    clear(box);
    var runUrl = lr ? safeUrl(lr.url) : null;
    append(box, [h('span', { class: 'hide-narrow', text: 'Updated ' }), relEl(runAt)]);
    if (runUrl) {
      append(box, [' · ', h('a', { href: runUrl, target: '_blank', rel: 'noopener noreferrer' },
        lr.run_number ? 'run #' + lr.run_number : 'run',
        h('span', { class: 'visually-hidden', text: ' on GitHub Actions (opens in a new tab)' }))]);
    }

    var note = $('pages-note');
    var hasNote = typeof d.pages_note === 'string' && d.pages_note.trim();
    note.hidden = !hasNote;
    note.textContent = hasNote ? d.pages_note : '';

    var provs = d.providers || {};
    var failed = Object.keys(provs).filter(function (k) { return provs[k] && provs[k].status === 'error'; });
    var warn = $('stale-warning');
    warn.hidden = !failed.length;
    warn.textContent = failed.length ? failed.map(shortName).join(', ') + ' could not be checked on the last run; ' +
      (failed.length === 1 ? 'its' : 'their') + ' schedules are stale.' : '';

    var w = d.window || {};
    $('window-range').textContent = w.from && w.to ? dayRange(w.from, w.to) : '';
  }

  function providerHealth(p) {
    if (p.status !== 'ok') return 'error';
    return p.error != null && p.error !== '' ? 'warn' : 'ok';
  }

  function renderHealth() {
    var sum = $('health-summary');
    var panel = $('health-panel');
    clear(sum);
    clear(panel);
    var d = state.data;
    if (!d || !d.providers) { $('health').hidden = true; return; }
    $('health').hidden = false;
    var words = { ok: 'OK', warn: 'some trips failed', error: 'error' };
    Object.keys(d.providers).forEach(function (key) {
      var p = d.providers[key] || {};
      var st = providerHealth(p);
      sum.appendChild(h('span', { class: 'hp' }, shortName(key), ' ',
        h('span', { class: 'dot dot-' + st, 'aria-hidden': 'true' }),
        h('span', { class: 'visually-hidden', text: ' ' + words[st] + ',' })));

      var url = safeUrl(p.url);
      panel.appendChild(h('div', { class: 'hp-block' },
        h('p', { class: 'hp-name' },
          h('span', { class: 'dot dot-' + st, 'aria-hidden': 'true' }), ' ',
          url ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, p.name || shortName(key)) : (p.name || shortName(key)),
          h('span', { class: 'hp-word hp-' + st, text: ' · ' + (st === 'ok' ? 'OK' : st === 'warn' ? 'OK, some trips failed' : 'Error') })),
        p.route ? h('p', { class: 'muted small', text: p.route }) : null,
        p.error ? h('p', { class: 'hp-error hp-' + st, text: String(p.error) }) : null,
        h('dl', { class: 'hp-times' },
          h('div', null, h('dt', { text: 'Checked' }), h('dd', null, relEl(p.fetched_at))),
          'last_success_at' in p ? h('div', { class: st === 'error' ? 'hp-error' : null },
            h('dt', { text: 'Last success' }),
            h('dd', null, relEl(p.last_success_at),
              st === 'error' ? h('strong', { 'data-age': p.last_success_at || null,
                text: ' ' + (p.last_success_at ? ageText(p.last_success_at) : 'No successful fetch on record.') }) : null)) : null,
          'last_changed_at' in p ? h('div', { title: 'Last time this source\'s data changed, quota changes included' },
            h('dt', { text: 'Last change' }), h('dd', null, relEl(p.last_changed_at))) : null)));
    });
    panel.appendChild(h('p', { class: 'muted small',
      text: 'The checker runs every 10 minutes; this page updates only when ticket data changes.' }));
  }

  function renderFetchStatus() {
    var parts = [];
    if (state.loading && !state.data) parts.push('Loading…');
    if (!state.loading && state.schedulesError) {
      parts.push('Could not load schedules: ' + state.schedulesError + '.');
      if (state.data) parts.push('Showing data loaded at ' + clockNow(state.lastSuccess) + '.');
    }
    if (!state.loading && state.changesError) parts.push('Could not load changes: ' + state.changesError + '.');
    var el = $('fetch-status');
    el.textContent = parts.join(' ');
    el.classList.toggle('is-error', !state.loading && !!(state.schedulesError || state.changesError));
    var btn = $('refresh-btn');
    btn.disabled = state.loading;
    btn.title = state.lastSuccess ? 'Reload the data now (last loaded ' + clockNow(state.lastSuccess) + '; reloads every 5 minutes)' : 'Reload the data now';
  }

  /* ---------- overview ---------- */
  function renderOverview() {
    var root = $('overview');
    clear(root);
    if (!state.data) {
      root.appendChild(h('p', { class: state.schedulesError ? 'error-text' : 'muted' },
        state.schedulesError ? 'No schedule data available yet. ' + state.schedulesError : 'Loading schedules…'));
      return;
    }
    var trips = getTrips();
    var byTrip = schedulesByTrip(trips);
    var days = windowDays();
    var today = todayInJakarta();
    var now = Date.now();
    var f = state.filters;
    var multi = trips.length > 1;
    var grid = h('div', { class: 'ov-grid' });
    root.appendChild(grid);

    trips.forEach(function (t) {
      var list = byTrip[t.id] || [];
      var bookable = list.filter(function (s) { return s.match_available === true; });
      var next = null;
      for (var i = 0; i < bookable.length; i++) {
        var ts = Date.parse(bookable[i].departure);
        if (!isNaN(ts) && ts >= now) { next = bookable[i]; break; }
      }
      var selected = multi && f.trip === t.id;
      var errKeys = tripErrorKeys(t, false);
      var noteKeys = tripNoteKeys(t, false);

      var strip = h('ol', { class: 'strip', 'aria-label': 'Departures per day for ' + t.label });
      days.forEach(function (day) {
        var dl = list.filter(function (s) { return dayKey(s) === day; });
        var nb = dl.filter(function (s) { return s.match_available === true; }).length;
        var kind = !dl.length ? 'empty' : nb ? 'bookable' : 'some';
        var dd = parseYMD(day);
        var pressed = (multi ? f.trip === t.id : true) && f.day === day;
        var label = dayShort(day) + ': ' + (!dl.length ? 'no schedule published yet'
          : plural(dl.length, 'departure') + ', ' + nb + ' bookable');
        strip.appendChild(h('li', null, h('button', {
          type: 'button', class: 'cell cell-' + kind + (day === today ? ' is-today' : ''),
          'aria-pressed': pressed ? 'true' : 'false', 'aria-label': label, title: label,
          onclick: function () {
            var patch = { day: pressed ? 'all' : day };
            if (multi) patch.trip = t.id;
            setFilters(patch);
            if (!pressed) scrollToResults();
          }
        },
          h('span', { class: 'cell-wd', 'aria-hidden': 'true', text: WEEKDAYS[dd.getUTCDay()] }),
          h('span', { class: 'cell-num', 'aria-hidden': 'true', text: String(dd.getUTCDate()) }),
          h('span', { class: 'cell-count', 'aria-hidden': 'true', text: !dl.length ? '–' : nb + '/' + dl.length }))));
      });

      var nextP = next ? isoParts(next.departure) : null;
      grid.appendChild(h('article', { class: 'ov-card' + (selected ? ' is-selected' : '') + (bookable.length ? ' has-bookable' : '') },
        h('div', { class: 'ov-head' },
          h('h3', { class: 'ov-title' }, multi
            ? h('button', { type: 'button', class: 'linklike ov-trip', 'aria-pressed': selected ? 'true' : 'false',
                onclick: function () { setFilters({ trip: selected ? 'all' : t.id, day: 'all' }); if (!selected) scrollToResults(); } }, t.label)
            : t.label),
          h('span', { class: 'ov-count' },
            h('strong', { class: bookable.length ? 'ok-text' : null, text: String(bookable.length) }),
            ' bookable / ' + list.length)),
        t.routes.length ? h('p', { class: 'ov-routes muted', text: routesText(t) }) : null,
        h('p', { class: 'ov-next' }, next
          ? [h('span', { class: 'muted', text: 'Next bookable ' }),
             h('strong', { text: dayShort(nextP.date) + ' ' + nextP.time + ' ' + zoneLabel(nextP.offset) }),
             h('span', { class: 'muted', text: ' · ' + shortName(next.provider) })]
          : h('span', { class: 'muted', text: 'Nothing bookable yet' })),
        errKeys.length ? h('p', { class: 'ov-warn' }, errKeys.map(function (k, i) {
          return [i ? ' · ' : '', h('span', { 'aria-hidden': 'true', text: '⚠ ' }),
            h('span', { title: String(t.errors[k]), text: shortName(k) + ' check failed' })];
        })) : null,
        noteKeys.length ? h('p', { class: 'ov-note muted' }, noteKeys.map(function (k, i) {
          return [i ? ' · ' : '', h('span', { title: String(t.notes[k]),
            text: shortName(k) + ': ' + noteParts(t.notes[k], true).join(', ') })];
        })) : null,
        strip));
    });
    if (days.length) {
      root.appendChild(h('p', { class: 'ov-legend muted' },
        h('span', { class: 'lg-item' }, h('span', { class: 'lg lg-bookable', 'aria-hidden': 'true' }), 'bookable'),
        h('span', { class: 'lg-item' }, h('span', { class: 'lg lg-some', 'aria-hidden': 'true' }), 'published, none bookable'),
        h('span', { class: 'lg-item' }, h('span', { class: 'lg lg-empty', 'aria-hidden': 'true' }), 'nothing published'),
        h('span', { class: 'lg-item', text: 'numbers: bookable/total · tap a day to filter' })));
    }
  }

  function scrollToResults() {
    var el = $('results');
    if (el && el.scrollIntoView) el.scrollIntoView({ block: 'start', behavior: 'smooth' });
  }

  /* ---------- filter bar ---------- */
  function syncSelect(sel, options, current) {
    var sig = options.map(function (o) { return o.value + '=' + o.label; }).join('|');
    if (sel.getAttribute('data-sig') !== sig) {
      clear(sel);
      options.forEach(function (o) { sel.appendChild(h('option', { value: o.value, text: o.label })); });
      sel.setAttribute('data-sig', sig);
    }
    sel.value = current;
  }

  function renderFilterControls() {
    var f = state.filters;
    var trips = getTrips();
    var days = windowDays();
    var hasData = !!state.data;
    var changed = false;
    if (hasData) {
      var ids = trips.map(function (t) { return t.id; });
      if (f.trip !== 'all' && (trips.length < 2 || ids.indexOf(f.trip) < 0)) { f.trip = 'all'; changed = true; }
      if (f.day !== 'all' && days.length && days.indexOf(f.day) < 0) { f.day = 'all'; changed = true; }
    }
    var provs = ['all'].concat(providerKeys());
    if (provs.indexOf(f.provider) < 0) { f.provider = 'all'; changed = true; }
    if (changed) writeHash();

    $('fb-trip-wrap').hidden = trips.length < 2;
    syncSelect($('f-trip'), [{ value: 'all', label: 'All trips' }].concat(trips.map(function (t) { return { value: t.id, label: t.label }; })), f.trip);
    syncSelect($('f-provider'), provs.map(function (k) { return { value: k, label: k === 'all' ? 'All providers' : shortName(k) }; }), f.provider);
    var dayOpts = [{ value: 'all', label: 'Any day' }].concat(days.map(function (d) { return { value: d, label: dayShort(d) }; }));
    if (f.day !== 'all' && days.indexOf(f.day) < 0) dayOpts.push({ value: f.day, label: dayShort(f.day) });
    syncSelect($('f-day'), dayOpts, f.day);
    $('f-time').value = f.time;
    $('f-match').checked = f.match;
    var qi = $('f-q');
    if (qi.value !== f.q && document.activeElement !== qi) qi.value = f.q;

    var more = activeFilterCount(true);
    var badge = $('fb-more-count');
    badge.hidden = !more;
    badge.textContent = more ? String(more) : '';
    var any = activeFilterCount(false) > 0;
    $('fb-clear').hidden = !any;
    $('results-clear').hidden = !any;
    $('filterbar').classList.toggle('is-open', state.filtersOpen);
    $('fb-more-btn').setAttribute('aria-expanded', state.filtersOpen ? 'true' : 'false');
  }

  /* ---------- results ---------- */
  function renderResults() {
    var root = $('results-body');
    clear(root);
    if (!state.data) {
      $('fb-count').textContent = '';
      $('results-count').textContent = '';
      return;
    }
    var f = state.filters;
    var trips = getTrips();
    var byTrip = schedulesByTrip(trips);
    var shownTrips = trips.length === 1 ? trips : trips.filter(function (t) { return f.trip === 'all' || t.id === f.trip; });
    var total = 0, shown = 0;
    trips.forEach(function (t) { total += (byTrip[t.id] || []).length; });
    shownTrips.forEach(function (t) {
      shown += (byTrip[t.id] || []).filter(function (s) {
        return passesProvider(s) && (f.day === 'all' || dayKey(s) === f.day) && passesDetailFilters(s);
      }).length;
    });
    var countText = shown + ' of ' + plural(total, 'departure');
    $('fb-count').textContent = countText;
    $('results-count').textContent = countText;

    if (!shownTrips.length) {
      root.appendChild(h('p', { class: 'muted', text: 'No trips configured.' }));
      return;
    }
    shownTrips.forEach(function (t) {
      root.appendChild(renderTripResults(t, byTrip[t.id] || [], trips.length > 1));
    });
  }

  function errorNote(trip) {
    var keys = tripErrorKeys(trip, true);
    if (!keys.length) return null;
    return h('div', { class: 'trip-warn', role: 'note' }, keys.map(function (k) {
      return h('p', null,
        h('strong', { text: '⚠ ' + shortName(k) + ' could not be checked for this trip. ' }),
        h('span', { class: 'muted', text: 'Its ' + shortName(k) + ' schedules may be stale. ' }),
        h('details', { class: 'inline-details' }, h('summary', null, 'Details'),
          h('span', { class: 'trip-warn-msg', text: String(trip.errors[k]) })));
    }));
  }

  function infoNote(trip) {
    var keys = tripNoteKeys(trip, true);
    if (!keys.length) return null;
    return h('div', { class: 'trip-note', role: 'note' }, keys.map(function (k) {
      return noteParts(trip.notes[k], false).map(function (part) {
        return h('p', null, h('strong', { text: shortName(k) + ' · ' }), h('span', { text: part }));
      });
    }));
  }

  function renderTripResults(trip, list, showHead) {
    var f = state.filters;
    var headId = 'trip-' + trip.id;
    var base = list.filter(passesProvider);
    var nb = base.filter(function (s) { return s.match_available === true; }).length;
    var sec = h('section', { class: 'trip', 'aria-labelledby': showHead ? headId : null },
      showHead ? h('div', { class: 'trip-head' },
        h('h3', { id: headId, text: trip.label }),
        trip.routes.length ? h('span', { class: 'muted small', text: routesText(trip) }) : null,
        h('span', { class: 'trip-meta muted small', text: plural(base.length, 'departure') + ' · ' + nb + ' bookable' }))
        : (trip.routes.length ? h('p', { class: 'muted small', text: routesText(trip) }) : null),
      errorNote(trip), infoNote(trip));

    // Provider filter for a provider that does not serve this trip: say so once.
    var tripProviders = trip.legacy ? [] : trip.routes.map(function (r) { return r.provider; });
    if (f.provider !== 'all' && tripProviders.length && tripProviders.indexOf(f.provider) < 0 && !base.length) {
      sec.appendChild(h('p', { class: 'empty-row', text: 'No ' + shortName(f.provider) + ' route is configured for this trip.' }));
      return sec;
    }

    // "Could not be checked" only when this trip has an error for the provider,
    // or the provider failed entirely (and serves this trip).
    var providers = state.data.providers || {};
    var errored = Object.keys(providers).filter(function (k) {
      return providers[k] && providers[k].status !== 'ok' && (f.provider === 'all' || f.provider === k) &&
        (!tripProviders.length || tripProviders.indexOf(k) >= 0);
    });
    tripErrorKeys(trip, true).forEach(function (k) { if (errored.indexOf(k) < 0) errored.push(k); });

    var byDay = {};
    base.forEach(function (s) { var k = dayKey(s); (byDay[k] = byDay[k] || []).push(s); });
    var days;
    if (f.day !== 'all') days = [f.day];
    else {
      days = windowDays();
      Object.keys(byDay).forEach(function (k) { if (days.indexOf(k) < 0) days.push(k); });
      days.sort();
    }
    var today = todayInJakarta();
    var emptyRun = [];
    function flushEmpty() {
      if (!emptyRun.length) return;
      sec.appendChild(h('div', { class: 'day day-empty' },
        h('h4', { class: 'day-head' }, h('span', { class: 'day-name', text: dayRange(emptyRun[0], emptyRun[emptyRun.length - 1]) }),
          emptyRun.indexOf(today) >= 0 ? h('span', { class: 'tag tag-today', text: 'Today' }) : null),
        h('p', { class: 'empty-row' },
          h('strong', { text: 'No schedule published yet' }),
          f.provider !== 'all' ? ' for ' + shortName(f.provider) : '',
          errored.length ? h('span', { class: 'muted', text: ' · ' + errored.map(shortName).join(', ') + ' could not be checked, so this may be incomplete' }) : null)));
      emptyRun = [];
    }
    days.forEach(function (day) {
      var dayAll = byDay[day] || [];
      if (!dayAll.length) { emptyRun.push(day); return; }
      flushEmpty();
      var vis = dayAll.filter(passesDetailFilters);
      var dnb = dayAll.filter(function (s) { return s.match_available === true; }).length;
      var block = h('div', { class: 'day' },
        h('h4', { class: 'day-head' },
          h('span', { class: 'day-name', text: dayShort(day) }),
          day === today ? h('span', { class: 'tag tag-today', text: 'Today' }) : null,
          h('span', { class: 'day-meta muted', text: plural(dayAll.length, 'departure') + ' · ' + dnb + ' bookable' })));
      if (!vis.length) {
        block.appendChild(h('p', { class: 'empty-row' },
          plural(dayAll.length, 'departure') + ' hidden by filters. ',
          h('button', { type: 'button', class: 'linklike', onclick: clearFilters }, 'Clear filters')));
      } else {
        var ul = h('ul', { class: 'cards' });
        vis.forEach(function (s) { ul.appendChild(renderCard(s)); });
        block.appendChild(ul);
      }
      sec.appendChild(block);
    });
    flushEmpty();
    return sec;
  }

  function renderCard(s) {
    var dep = isoParts(s.departure);
    var arr = isoParts(s.arrival);
    var ok = s.match_available === true;
    var classes = Array.isArray(s.classes) ? s.classes.filter(Boolean) : [];
    var mine = classes.filter(function (c) { return c.matches; });
    var others = classes.filter(function (c) { return !c.matches; });
    if (!mine.length) { mine = others; others = []; }
    var url = safeUrl(s.booking_url);
    var isCheckin = s.provider === 'ferizy' || s.provider === 'ferizycom';
    var sub = [];
    if (s.ship) sub.push(s.ship);
    var ports = [s.origin_port, s.destination_port].filter(Boolean).join(' → ');
    if (ports) sub.push(ports);
    if (arr) sub.push('arr ' + (arr.date !== (dep && dep.date) ? dayShort(arr.date) + ' ' : '') + arr.time + ' ' + zoneLabel(arr.offset));

    return h('li', { class: 'card ' + (ok ? 'is-ok' : 'is-no') + (s.stale ? ' is-stale' : '') },
      h('div', { class: 'card-top' },
        h('time', { class: 'card-time', datetime: s.departure || null, title: s.departure_text || null },
          dep ? dep.time : '??:??', dep && dep.offset ? h('span', { class: 'zone', text: ' ' + zoneLabel(dep.offset) }) : null),
        h('span', { class: 'mark ' + (ok ? 'mark-ok' : 'mark-no') },
          h('span', { 'aria-hidden': 'true', text: ok ? '✓ ' : '✕ ' }), ok ? 'Bookable' : 'Not bookable')),
      h('p', { class: 'card-sub muted' },
        h('span', { class: 'prov', title: providerName(s.provider), text: shortName(s.provider) }), ' ',
        (isCheckin ? 'Check-in' : 'Departs') + (sub.length ? ' · ' + sub.join(' · ') : '')),
      mine.length ? h('ul', { class: 'cls-list' }, mine.map(renderClass)) : h('p', { class: 'muted small', text: 'No class information.' }),
      h('div', { class: 'card-foot' },
        s.stale ? h('span', { class: 'tag tag-stale', title: 'The provider could not be checked on the last run; this is the last known data.', text: 'Stale' }) : null,
        others.length ? h('details', { class: 'more-classes' }, h('summary', null, others.length + ' other class' + (others.length === 1 ? '' : 'es')),
          h('ul', { class: 'cls-list' }, others.map(renderClass))) : null,
        url ? h('a', { class: 'book', href: url, target: '_blank', rel: 'noopener noreferrer' },
          'Book', h('span', { class: 'visually-hidden', text: ' on ' + providerName(s.provider) + ' (opens in a new tab)' }),
          h('span', { 'aria-hidden': 'true', text: ' ↗' })) : null));
  }

  function renderClass(c) {
    var avail = c.available === true;
    return h('li', { class: 'cls ' + (avail ? 'cls-ok' : 'cls-no') },
      h('span', { class: 'cls-name', text: c.name || 'Unnamed class' }),
      h('span', { class: 'cls-meta' },
        h('span', { class: 'cls-status' }, h('span', { class: 'dot', 'aria-hidden': 'true' }), c.status || (avail ? 'available' : 'unavailable')),
        typeof c.quota === 'number' && !/\d/.test(c.status || '') ? h('span', { class: 'muted', text: 'quota ' + c.quota }) : null,
        h('span', { class: 'cls-price', text: formatIDR(c.price) })));
  }

  /* ---------- changes ---------- */
  function renderChanges() {
    var root = $('changes');
    var meta = $('changes-meta');
    clear(root);
    var list = (state.changes || []).filter(function (e) { return e && typeof e === 'object'; }).slice();
    list.sort(function (a, b) { return (tsMs(b.at) || 0) - (tsMs(a.at) || 0); });
    clear(meta);
    if (list.length) append(meta, ['· ' + list.length + ' · latest ', relEl(list[0].at)]);

    if (state.changesError && !list.length) {
      root.appendChild(h('p', { class: 'error-text', text: 'Could not load recent changes: ' + state.changesError }));
      return;
    }
    if (!list.length) {
      root.appendChild(h('p', { class: 'muted', text: state.changesMissing
        ? 'No changes recorded yet. Changes appear here after the scraper has run at least twice.'
        : 'No changes recorded yet.' }));
      return;
    }
    var legacy = (getTrips()[0] || {}).legacy;
    var shown = state.showAllChanges ? list : list.slice(0, CHANGES_SHOWN);
    var ol = h('ol', { class: 'change-list' });
    shown.forEach(function (ev) {
      var groups = [['Added', 'added', ev.added], ['Removed', 'removed', ev.removed], ['Changed', 'changed', ev.changed]]
        .filter(function (g) { return Array.isArray(g[2]) && g[2].length; });
      var n = groups.reduce(function (a, g) { return a + g[2].length; }, 0);
      ol.appendChild(h('li', { class: 'change' },
        h('p', { class: 'change-head' },
          relEl(ev.at, 'change-time'),
          h('span', { class: 'change-summary', text: ev.summary || '' })),
        n ? h('details', { class: 'change-details' }, h('summary', null, plural(n, 'item')),
          groups.map(function (g) {
            return h('div', { class: 'change-group change-' + g[1] },
              h('h4', { text: g[0] }),
              h('ul', null, g[2].map(function (it) {
                it = it || {};
                var tl = it.trip != null && !legacy ? tripLabel(it.trip) : '';
                var det = Array.isArray(it.details) ? it.details : [];
                return h('li', null,
                  tl ? h('span', { class: 'muted', text: tl + ' · ' }) : null,
                  h('span', { class: 'prov', text: shortName(it.provider || '?') }), ' ',
                  h('time', { datetime: it.departure || null, text: formatIsoWall(it.departure) }),
                  it.ship ? ' · ' + it.ship : '',
                  it.match_available === true ? h('span', { class: 'ok-text', text: ' · bookable' })
                    : it.match_available === false ? h('span', { class: 'no-text', text: ' · not bookable' }) : null,
                  det.length ? h('ul', { class: 'change-lines muted' }, det.map(function (x) { return h('li', { text: String(x) }); })) : null);
              })));
          })) : null));
    });
    root.appendChild(ol);
    if (list.length > CHANGES_SHOWN) {
      root.appendChild(h('button', { type: 'button', class: 'linklike', onclick: function () {
        state.showAllChanges = !state.showAllChanges;
        renderChanges();
      } }, state.showAllChanges ? 'Show latest ' + CHANGES_SHOWN : 'Show all ' + list.length));
    }
  }

  /* ---------- glue ---------- */
  function renderAll() {
    renderHeader();
    renderHealth();
    renderFetchStatus();
    renderFilterControls();
    renderOverview();
    renderResults();
    renderChanges();
  }
  function renderFiltered() {
    renderFilterControls();
    renderOverview();
    renderResults();
  }
  function setFilters(patch) {
    Object.keys(patch).forEach(function (k) { state.filters[k] = patch[k]; });
    writeHash();
    renderFiltered();
  }
  function clearFilters() {
    state.filters = Object.assign({}, DEFAULT_FILTERS);
    $('f-q').value = '';
    writeHash();
    renderFiltered();
  }

  function init() {
    readHash();
    renderFilterControls();
    var bar = $('filterbar');
    bar.addEventListener('change', function (e) {
      var t = e.target;
      if (t.id === 'f-trip') setFilters({ trip: t.value });
      else if (t.id === 'f-provider') setFilters({ provider: t.value });
      else if (t.id === 'f-day') setFilters({ day: t.value });
      else if (t.id === 'f-time') setFilters({ time: t.value });
      else if (t.id === 'f-match') setFilters({ match: t.checked });
    });
    $('f-q').addEventListener('input', function (e) { setFilters({ q: e.target.value.slice(0, 100) }); });
    $('fb-more-btn').addEventListener('click', function () {
      state.filtersOpen = !state.filtersOpen;
      renderFilterControls();
    });
    $('fb-done').addEventListener('click', function () {
      state.filtersOpen = false;
      renderFilterControls();
      $('fb-more-btn').focus();
    });
    $('fb-clear').addEventListener('click', clearFilters);
    $('results-clear').addEventListener('click', clearFilters);
    window.addEventListener('hashchange', function () { readHash(); renderFiltered(); });
    $('refresh-btn').addEventListener('click', load);

    load();
    setInterval(load, REFRESH_MS);
    setInterval(function () {
      Array.prototype.forEach.call(document.querySelectorAll('[data-rel]'), function (el) {
        el.textContent = relTime(el.getAttribute('data-rel'));
      });
      Array.prototype.forEach.call(document.querySelectorAll('[data-age]'), function (el) {
        el.textContent = ' ' + ageText(el.getAttribute('data-age'));
      });
    }, 30 * 1000);
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'visible' && state.lastAttempt && Date.now() - state.lastAttempt > REFRESH_MS) load();
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
