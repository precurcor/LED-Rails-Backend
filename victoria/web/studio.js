'use strict';
const $ = (id) => document.getElementById(id),
  txt = (id, v) => ($(id).textContent = v);
const { dial: routes, order, stations, legs, leds } = net,
  served = location.protocol.startsWith('http');
const map = $('map'),
  ctx = map.getContext('2d'),
  pid = $('oled').getContext('2d');
const art = new Image(),
  key = 'r10-' + net.catalog;
let sel = { line: 'LIL', station: 'LIL', platform: '' },
  cur = { ...sel },
  stage = 0,
  angle = 0,
  edit = false,
  stationMode = false;
let state = null,
  changes = { board: net.signature, stops: {}, sections: {} },
  dirty = false,
  seq = 0;
let center = [250, 225],
  zoom = 1,
  showAll = false,
  drag = null,
  scale = 1,
  W = 1,
  H = 1,
  dpr = 1,
  overlay = [],
  target = -1,
  trace = [];
const name = (k) => stations[k].name,
  pf = (p) => (p ? 'Platform ' + p : 'All platforms'),
  line = (k) => routes[k].name;
const wrap = (a, n) => ((a % n) + n) % n,
  distinct = (v) => Array.from(new Set(v));
const idLabel = (i) => 'D' + leds[i][2] + ' · ' + leds[i][3] + '/' + leds[i][4];
const address = (i) =>
  '#' +
  demo.numbered.index[i][1] +
  ' · D' +
  leds[i][2] +
  '  /  Chain ' +
  leds[i][3] +
  ' · Index ' +
  leds[i][4] +
  ' · Bank ' +
  leds[i][5] +
  '  /  ' +
  leds[i][0].toFixed(2) +
  ', ' +
  leds[i][1].toFixed(2) +
  ' mm';
function validated(c) {
  return (
    routes[c?.line]?.select?.includes(c.station) &&
    ['', ...stations[c.station].platforms].includes(c.platform)
  );
}
try {
  const v = JSON.parse(localStorage.getItem(key));
  if (validated(v)) sel = cur = v;
} catch {}
function options(id, items, label, value) {
  const select = $(id);
  select.replaceChildren(...items.map((i) => new Option(label(i), i)));
  if (items.includes(value)) select.value = value;
  select.disabled = !items.length;
}
function on(id, fn) {
  $(id).onclick = fn;
}
function active(id, v) {
  $(id).setAttribute('aria-pressed', String(v));
}
function light(c) {
  const hi = Math.max(...c, 1);
  return 'rgb(' + c.map((v) => Math.round(48 + (207 * v) / hi)).join(',') + ')';
}
function circle(x, y, r, fill, border, width = 1) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  if (fill) {
    ctx.fillStyle = fill;
    ctx.fill();
  }
  if (border) {
    ctx.lineWidth = width;
    ctx.strokeStyle = border;
    ctx.stroke();
  }
}
const point = (i) => [
  (leds[i][0] - center[0]) * scale + W / 2,
  (leds[i][1] - center[1]) * scale + H / 2,
];
function platformIndex(k, p) {
  const st = stations[k];
  const override = Object.entries(changes.stops[k] || {}).find(
    ([stop]) => st.stopCodes[stop] === p,
  );
  return override ? override[1] : st.platformLED[p];
}
function selectedLights() {
  return stage === 3 && cur.platform
    ? [platformIndex(cur.station, cur.platform)].filter(Number.isInteger)
    : stations[cur.station].leds;
}
const boardLayer = document.createElement('canvas');
let viewport = '';
function cacheBoard(ctx, x, y) {
  ctx.fillStyle = '#071019';
  ctx.fillRect(x, y, scale * 500, scale * 450);
  ctx.strokeStyle = '#37506a';
  ctx.lineWidth = 1;
  ctx.strokeRect(x, y, scale * 500, scale * 450);
  if (art.naturalWidth) {
    ctx.save();
    ctx.globalAlpha = edit ? 0.76 : 0.65;
    ctx.filter = 'invert(1)';
    // Only rasterise visible details at high zoom.
    const sx = Math.max(0, -x / scale),
      sy = Math.max(0, -y / scale),
      ex = Math.min(500, (W - x) / scale),
      ey = Math.min(450, (H - y) / scale);
    if (sx < ex && sy < ey)
      ctx.drawImage(
        art,
        (sx * art.naturalWidth) / 500,
        (sy * art.naturalHeight) / 450,
        ((ex - sx) * art.naturalWidth) / 500,
        ((ey - sy) * art.naturalHeight) / 450,
        x + sx * scale,
        y + sy * scale,
        (ex - sx) * scale,
        (ey - sy) * scale,
      );
    ctx.restore();
  }
  if (showAll || zoom > 2)
    leds.forEach((l, i) => {
      const [cx, cy] = point(i);
      if (cx < 0 || cx > W || cy < 0 || cy > H) return;
      const r = Math.max(0.78, 0.68 * scale);
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate((-l[7] * Math.PI) / 180);
      ctx.fillStyle = '#15293b';
      ctx.fillRect(-r, -r, 2 * r, 2 * r);
      ctx.lineWidth = 0.7;
      ctx.strokeStyle = '#7294ac';
      ctx.strokeRect(-r, -r, 2 * r, 2 * r);
      ctx.restore();
    });
}
function draw() {
  if (W <= 16 || H <= 10 || !map.width || !map.height) return;
  scale = Math.min((W - 16) / 500, (H - 10) / 450) * zoom;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const x = W / 2 - center[0] * scale,
    y = H / 2 - center[1] * scale;
  const stamp = [W, H, dpr, scale, x, y, edit, showAll, art.naturalWidth].join('/');
  if (stamp !== viewport) {
    boardLayer.width = map.width;
    boardLayer.height = map.height;
    const mat = boardLayer.getContext('2d');
    mat.setTransform(dpr, 0, 0, dpr, 0, 0);
    cacheBoard(mat, x, y);
    viewport = stamp;
  }
  ctx.drawImage(boardLayer, 0, 0, W, H);
  if (edit && trace.length) {
    ctx.save();
    ctx.strokeStyle = '#63ceff';
    ctx.lineWidth = Math.max(2, scale * 0.39);
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.beginPath();
    let start = true;
    for (const pt of trace) {
      if (!pt) {
        start = true;
        continue;
      }
      const [u, v] = pt;
      if (start) ctx.moveTo(x + scale * u, y + scale * v);
      else ctx.lineTo(x + scale * u, y + scale * v);
      start = false;
    }
    ctx.stroke();
    ctx.restore();
  }
  const dots = edit
    ? overlay
    : stage === 1
      ? routes[cur.line].paint.map((i) => [i, routes[cur.line].rgb])
      : stage > 1
        ? selectedLights().map((i) => [i, routes[cur.line].rgb])
        : state
          ? state.pages[0]
          : exampleDots();
  for (const [i, c] of dots) {
    const [x, y] = point(i);
    const r = Math.max(stage >= 2 ? 4 : 2.15, scale * 0.72);
    if (x < -r || x > W + r || y < -r || y > H + r) continue;
    ctx.save();
    ctx.shadowColor = light(c);
    ctx.shadowBlur = stage ? 8 : 5;
    circle(x, y, r, light(c), '#e7f8ff', 0.45);
    ctx.restore();
  }
  if (!edit && stage === 2) {
    const pts = selectedLights().map(point),
      x = pts.reduce((n, p) => n + p[0], 0) / pts.length,
      y = pts.reduce((n, p) => n + p[1], 0) / pts.length;
    circle(
      x,
      y,
      Math.max(12, ...pts.map(([u, v]) => Math.hypot(x - u, y - v) + 7)),
      null,
      '#ffcf55',
      2,
    );
  }
  const chosen = edit ? target : stage === 3 && cur.platform ? selectedLights()[0] : -1;
  if (chosen >= 0) {
    let [x, y] = point(chosen);
    circle(x, y, Math.max(11, scale * 1.2), null, '#ffcf55', 2);
    circle(x, y, Math.max(3, scale * 0.6), '#ffcf55', '#101e2e');
  }
}
art.onload = draw;
art.src = artwork;
new ResizeObserver(() => {
  W = map.clientWidth;
  H = map.clientHeight;
  dpr = Math.min(devicePixelRatio || 1, 2);
  map.width = W * dpr;
  map.height = H * dpr;
  draw();
}).observe($('glass'));
function fit() {
  zoom = 1;
  center = [250, 225];
  draw();
}
function focusPoints(ids) {
  if (!ids.length) return fit();
  const xs = ids.map((i) => leds[i][0]),
    ys = ids.map((i) => leds[i][1]),
    a = Math.min(...xs),
    b = Math.min(...ys),
    c = Math.max(...xs),
    d = Math.max(...ys);
  center = [(a + c) / 2, (b + d) / 2];
  zoom = Math.min(27, Math.max(1, Math.min(500 / (c - a + 16), 450 / (d - b + 16)) * 0.78));
  draw();
}
function resize(z, x = W / 2, y = H / 2) {
  const pre = scale;
  zoom = Math.min(45, Math.max(1, zoom * z));
  if (zoom === 1) return fit();
  scale = Math.min((W - 16) / 500, (H - 10) / 450) * zoom;
  center[0] += (x - W / 2) * (1 / pre - 1 / scale);
  center[1] += (y - H / 2) * (1 / pre - 1 / scale);
  draw();
}
on('zoomIn', () => resize(1.55));
on('zoomOut', () => resize(1 / 1.55));
on('fit', fit);
on('inspect', () => {
  showAll = !showAll;
  active('inspect', showAll);
  draw();
});
map.onwheel = (e) => {
  e.preventDefault();
  resize(e.deltaY > 0 ? 0.8 : 1.25, e.offsetX, e.offsetY);
};
map.onpointerdown = (e) => {
  map.setPointerCapture(e.pointerId);
  drag = [e.offsetX, e.offsetY, ...center];
};
map.onpointerup = map.onpointercancel = () => (drag = null);
map.onpointermove = (e) => {
  if (drag) {
    center = [drag[2] - (e.offsetX - drag[0]) / scale, drag[3] - (e.offsetY - drag[1]) / scale];
    draw();
    return;
  }
  let d = 11,
    hit = -1;
  for (let i = 0; i < leds.length; i++) {
    let [x, y] = point(i),
      dd = Math.hypot(x - e.offsetX, y - e.offsetY);
    if (dd < d) {
      d = dd;
      hit = i;
    }
  }
  if (hit >= 0) {
    txt('readout', address(hit));
    map.title = address(hit);
  } else map.title = '';
};
// Three-column fallback glyphs from the controller's Pid.h. Prefer the
// normal 5x7 alphabet and reduce spacing and labels before narrowing.
const narrowGlyphs = [
  [0,0,0], [0,95,0], [3,0,3], [31,10,31], [12,111,54], [81,8,69], [58,69,122], [0,3,0],
  [28,34,65], [65,34,28], [42,28,42], [8,28,8], [64,32,0], [8,8,8], [0,96,0], [112,8,7],
  [127,65,127], [66,127,64], [121,73,79], [65,73,127], [15,8,127], [79,73,121], [127,73,121], [1,113,15],
  [127,73,127], [79,73,127], [0,36,0], [64,36,0], [8,20,34], [20,20,20], [34,20,8], [2,89,6],
  [62,73,94], [126,9,126], [127,73,54], [62,65,65], [127,65,62], [127,73,65], [127,9,1], [62,65,121],
  [127,8,127], [65,127,65], [32,64,63], [127,8,119], [127,64,64], [127,6,127], [127,28,127], [62,65,62],
  [127,9,6], [62,33,126], [127,9,118], [70,73,49], [1,127,1], [127,64,127], [63,64,63], [127,48,127],
  [119,8,119], [7,120,7], [113,73,71], [127,65,0], [7,8,112], [0,65,127], [2,1,2], [64,64,64],
];
function oledText(x, y, str, sx = 1, sy = 1, color = '#ebf9ff', max = 256) {
  pid.fillStyle = color;
  str = str.toUpperCase();
  if (x + str.length * 6 * sx - sx > max) sx = 1;
  const narrow = x + str.length * 6 - 1 > max;
  // Unknown future feed labels may exceed even the narrow row. Preserve
  // the start and the distinguishing final words rather than cutting off.
  if (narrow) {
    const room = Math.floor((max - x + 1) / 4);
    const cut = Math.floor((room - 3) / 2);
    if (str.length > room) str = str.slice(0, cut) + '...' + str.slice(cut + 3 - room);
  }
  for (let ch of str) {
    if (narrow) {
      const cols = narrowGlyphs[ch.charCodeAt(0) - 32] || narrowGlyphs[31];
      for (let col = 0; col < 3; col++)
        for (let row = 0; row < 7; row++)
          if (cols[col] & (1 << row)) pid.fillRect(x + col, y + row * sy, 1, sy);
      x += 4;
      continue;
    }
    if (x + sx * 5 > max) break;
    const bits = font[ch] || font['?'];
    for (let col = 0; col < 5; col++) {
      let a = parseInt(bits.slice(col * 2, col * 2 + 2), 16);
      for (let row = 0; row < 7; row++)
        if (a & (1 << row)) pid.fillRect(x + col * sx, y + row * sy, sx, sy);
    }
    x += 6 * sx;
  }
}
function display() {
  const black = '#030911',
    white = '#ebf9ff',
    t = oledText,
    a = stage ? cur : sel;
  const title = (s, room = 252) =>
    t(2, stage ? 17 : 15, s, s.length * 12 <= room ? 2 : 1, 2, white, room);
  pid.fillStyle = black;
  pid.fillRect(0, 0, 256, 64);
  pid.fillStyle = white;
  pid.fillRect(0, 0, 256, 11);
  const head = (s, end) => {
    t(2, 2, s, 1, 1, black, stage ? 180 : 181);
    t(stage ? 255 - end.length * 6 : quarter >= 0 ? 206 : 223, 2, end, 1, 1, black);
  };
  const blurb = (s) => {
    txt('pidAlt', s);
    txt('pidNote', s);
  };
  if (stage) {
    head(
      ['', '01 / SELECT LINE', '02 / SELECT STATION', '03 / SELECT PLATFORM'][stage],
      'TURN + PRESS',
    );
    title(stage === 1 ? line(a.line) : stage === 2 ? name(a.station) : pf(a.platform));
    t(
      2,
      37,
      stage === 1
        ? order.indexOf(a.line) +
            1 +
            ' / ' +
            order.length +
            '    ' +
            routes[a.line].select.length +
            ' STOPS'
        : stage === 2
          ? line(a.line)
          : name(a.station),
    );
    const badge =
      stage !== 3
        ? 'PRESS TO CONTINUE'
        : !a.platform
          ? 'PRESS TO SAVE'
          : !selectedLights().length
            ? 'NO LAMP / DISPLAY ONLY'
            : stations[a.station].shared.includes(a.platform)
              ? 'SHARED LED / SAVE'
              : !stations[a.station].booked.includes(a.platform)
                ? 'NO TIMED PLATFORM / SAVE'
                : 'PRESS TO SAVE';
    t(2, 54, badge);
    t(166, 54, 'HOLD TO CANCEL');
    blurb(
      stage === 3 && !stations[a.station].platforms.length
        ? 'The feed supplies no platform numbers here.'
        : 'Selection preview · train positions hidden',
    );
    return;
  }
  const example = !served && quarter < 0,
    st = stations[a.station];
  if (quarter >= 0 && !state) {
    head('DAY / TIMETABLE', hhmm(quarter) + ':00');
    title(dayFailure ? 'SERVER OFFLINE' : 'LOADING');
    t(2, 54, 'PRESS TO EXIT');
    blurb(dayFailure ? 'Check the local server.' : 'Loading timetable…');
    return;
  }
  const rows = example ? demo.departures[a.station]?.[a.platform] || [] : state?.departures || [];
  head(
    name(a.station) + '  ' + (a.platform ? 'P' + a.platform : 'ALL'),
    example ? demo.clock : state?.eventTime || state?.clock || '--:--',
  );
  if (quarter >= 0) t(185, 2, 'DAY', 1, 1, black);
  if (!rows.length) {
    const label = state?.dstGap ? 'DST CLOCK GAP' :
      served && !state
        ? 'OFFLINE'
        : state && !state.calendar
          ? 'UPDATE TIMETABLE'
          : a.platform && !st.booked.includes(a.platform)
            ? 'NO PLATFORM TIMES'
            : 'NO DEPARTURES';
    title(label);
    t(
      2,
      39,
      state?.dstGap ? 'SKIPPED LOCAL HOUR' : label === 'OFFLINE'
        ? 'WAITING FOR SERVER'
        : label === 'NO PLATFORM TIMES'
          ? 'TRY ALL PLATFORMS'
          : 'NEXT 8 HOURS',
    );
    t(2, 54, quarter >= 0 ? 'TURN 10 S / PRESS TO EXIT' : 'PRESS TO SELECT');
    blurb(
      state?.dstGap ? 'Daylight saving skips this hour in Melbourne.' : label === 'OFFLINE'
        ? 'No recent server response.'
        : label === 'NO PLATFORM TIMES'
          ? 'The timetable does not assign services here. Choose All platforms for station departures.'
          : !st.served.length
            ? 'No trips in this timetable.'
            : quarter >= 0 && state?.calendar
              ? 'Timetable · ' +
                state.day +
                ' at ' +
                state.clock +
                ' · no departures in the next 8 hours.'
              : example
                ? 'Replay · ' + demo.date + ' at ' + demo.clock + ' · no service on this platform.'
                : 'Check service dates and platform.',
    );
    return;
  }
  const r = rows[0],
    parts = r.dest.split(' via ');
  title(parts[0], 188);
  const feed = state ? distinct(Object.values(state.sources)) : [];
  if (quarter < 0) t(188, 2, feed.length > 1 || feed[0] === 'MIXED'
    ? 'MIX' : feed[0] === 'GPS' ? 'GPS' : 'TT', 1, 1, black);
  t(193, 15, r.minutes ? String(r.minutes).padStart(3) + ' M' : '  DUE', 2, 2);
  const next = parts[1] ? 'VIA ' + parts.slice(1).join(' via ') : 'NEXT ' + r.via;
  const prefix = r.time + ' ' + (r.live ? 'LIVE' : 'TT') + ' P' + (r.platform || '-');
  const short = r.time + ' ' + (r.live ? 'L' : 'T') + ' P' + (r.platform || '-');
  let row = prefix + '  ' + next;
  if (row.length > 36) row = prefix + ' ' + next;
  if (row.length > 36) row = short + ' ' + next;
  if (row.length > 36 && !parts[1]) row = short + ' NXT ' + r.via;
  t(2, 33, row, 1, 1, '#c4dae9', 217);
  t(219, 33, quarter >= 0 ? 'DAY' : example ? 'DEMO' : 'WEB');
  pid.fillStyle = '#6f8898';
  pid.fillRect(0, 42, 256, 1);
  rows.slice(1).forEach((q, j) => {
    t(
      2,
      45 + j * 10,
      q.time +
        ' ' +
        (q.live ? 'L' : 'T') +
        ' P' +
        (q.platform || '-') +
        ' ' +
        q.dest.replace(/ via City Loop$/, ' (CL)'),
      1,
      1,
      white,
      217,
    );
    t(223, 45 + j * 10, String(q.minutes).padStart(3) + ' M');
  });
  blurb(
    quarter >= 0
      ? 'Scheduled departures · ' + state.day + ' at ' + state.eventTime
      : example
        ? 'Timetable replay · ' + demo.date + ' at ' + demo.clock
        : 'TT / T = timetable   ·   LIVE / L = updated time',
  );
}
if (!served) txt('connection', 'Timetable replay');
function exampleDots() {
  return served ? [] : demo.pages[0];
}
function powerSummary(scene) {
  const hidden = scene.visibility?.hidden.length ?? scene.hiddenCount ?? 0,
    reduced = scene.visibility?.reduced ?? scene.reducedCount ?? 0;
  if (!hidden && !reduced) return '';
  const effects = [];
  if (hidden) effects.push(hidden + ' hidden');
  if (reduced) effects.push(reduced + ' with reduced colour');
  return ' · Power limit · ' + effects.join(' · ');
}
function describe() {
  if (edit) return;
  dayLayout(quarter >= 0);
  if (quarter >= 0) return describeDay();
  let a = stage ? cur : sel,
    s = name(a.station),
    r = line(a.line),
    count = routes[a.line].paint.length;
  txt('chosen', [s, r, s, pf(a.platform)][stage]);
  txt(
    'sub',
    [
      r + ' · ' + pf(a.platform),
      'Line ' +
        (order.indexOf(a.line) + 1) +
        ' of ' +
        order.length +
        ' · ' +
        (routes[a.line].regional ? 'V/Line' : 'Metro'),
      r +
        ' · Station ' +
        (routes[a.line].select.indexOf(a.station) + 1) +
        ' of ' +
        routes[a.line].select.length,
      s + ' · ' + r,
    ][stage],
  );
  txt('mapLabel', stage ? 'Selection · ' + stage + ' / 3' : 'R10 · Front view');
  txt('mapName', !stage ? 'Victorian network' : stage === 1 ? r : s);
  const detail = state
    ? state.trains.length + ' trains · ' + state.pages[0].length + ' lit' + powerSummary(state)
    : served
      ? 'Waiting for the backend'
      : demo.count + ' scheduled trains · ' + demo.pages[0].length + ' lit' + powerSummary(demo);
  txt(
    'mapStatus',
    stage === 1
      ? count + ' lights · selected line only'
      : stage
        ? stage === 3 && a.platform
          ? pf(a.platform) +
            ' · ' +
            (selectedLights().length ? address(selectedLights()[0]) : 'Display only · no R10 lamp')
          : s + ' · ' + selectedLights().length + ' station LEDs'
        : detail,
  );
  txt(
    'hint',
    [
      'Press to select a line. Hold to browse the day in 10-second steps.',
      'Turn clockwise or anticlockwise to follow the lines around the board.',
      'Turn to move between stations. The selected station lights up.',
      a.platform
        ? platformHint(a.station, a.platform)
        : 'All station LEDs are on. Press to save all platforms.',
    ][stage],
  );
  txt('action', ['Select a line', 'Choose station', 'Choose platform', 'Save selection'][stage]);
  $('cancel').hidden = stage === 0;
  $('cancel').disabled = stage === 0;
  for (const i of ['left', 'right']) $(i).disabled = !stage;
  document.querySelectorAll('.steps span').forEach((x, i) => x.classList.toggle('on', stage === i));
  display();
  draw();
}
function platformHint(k, p) {
  if (!Number.isInteger(platformIndex(k, p)))
    return 'Display only. R10 has no separate LED for this platform. Select All platforms for station departures.';
  const others = stations[k].platforms.filter((q) => platformIndex(k, q) === platformIndex(k, p));
  const basis = Object.keys(changes.stops[k] || {}).some((i) => stations[k].stopCodes[i] === p)
    ? 'Manual'
    : stations[k].basis[p];
  return (
    (others.length > 1 ? 'Shared lamp for platforms ' + others.join(', ') : basis) +
    (stations[k].booked.includes(p)
      ? ' · Press to save.'
      : ' · No platform-specific calls in this timetable. Try All platforms.')
  );
}
function press() {
  if (edit) return;
  if (quarter >= 0) return cancel();
  if (stage === 0) {
    cur = { line: 'LIL', station: 'LIL', platform: '' };
    stage = 1;
    fit();
  } else if (stage === 1) {
    cur.station = routes[cur.line].select[0];
    stage = 2;
  } else if (stage === 2) {
    cur.platform =
      cur.line === sel.line && cur.station === sel.station && sel.platform
        ? sel.platform
        : stations[cur.station].platforms.find(
            (p) =>
              stations[cur.station].booked.includes(p) &&
              Number.isInteger(platformIndex(cur.station, p)),
          ) ||
          stations[cur.station].platforms[0] ||
          '';
    stage = 3;
    focusPoints(stations[cur.station].leds);
  } else {
    sel = { ...cur };
    stage = 0;
    state = null;
    fit();
    try {
      localStorage.setItem(key, JSON.stringify(sel));
    } catch {}
    poll();
  }
  describe();
}
function cancel() {
  leaveDay();
  stage = 0;
  cur = { ...sel };
  fit();
  describe();
}
function turn(d) {
  if (edit) return;
  if (quarter >= 0) {
    angle += d * 22.5;
    $('marker').style.transform = 'rotate(' + angle + 'deg)';
    return stepDay(d);
  }
  if (!stage) return;
  const move = (a, t) => a[wrap(a.indexOf(t) + d, a.length)];
  if (stage === 1) {
    cur.line = move(order, cur.line);
    cur.station = routes[cur.line].select[0];
  }
  if (stage === 2) {
    const q = routes[cur.line].select;
    cur.station = q[Math.min(q.length - 1, Math.max(0, q.indexOf(cur.station) + d))];
  }
  if (stage === 3) cur.platform = move(['', ...stations[cur.station].platforms], cur.platform);
  angle += d * 22.5;
  $('marker').style.transform = 'rotate(' + angle + 'deg)';
  describe();
}
on('left', () => turn(-1));
on('right', () => turn(1));
on('action', press);
on('cancel', cancel);
let held = false,
  timeout;
$('knob').onpointerdown = (e) => {
  if (!e.isPrimary || e.button !== 0) return;
  $('knob').setPointerCapture(e.pointerId);
  clearTimeout(timeout);
  held = false;
  timeout = setTimeout(() => {
    held = true;
    dayMode();
  }, 900);
};
$('knob').onpointerup =
  $('knob').onpointerleave =
  $('knob').onpointercancel =
    () => clearTimeout(timeout);
on('knob', () => {
  if (!held) press();
  held = false;
});
$('knob').onwheel = (e) => {
  e.preventDefault();
  if (e.deltaY) turn(e.deltaY > 0 ? 1 : -1);
};
document.addEventListener('keydown', (e) => {
  if (
    $('connect').open ||
    e.target.id === 'strategy' ||
    (e.target.id === 'dayRange' &&
      e.key !== 'Escape' &&
      e.key !== 'Enter' &&
      e.key.toLowerCase() !== 't') ||
    edit ||
    ([
      'dayButton',
      'live',
      'timetable',
      'healthTitle',
      'editTab',
      'previewTab',
      'inspect',
      'fit',
      'zoomIn',
      'zoomOut',
    ].includes(e.target.id) &&
      e.key === 'Enter') ||
    e.altKey ||
    e.ctrlKey ||
    e.metaKey
  )
    return;
  const commands = {
    ArrowRight: () => turn(1),
    ArrowLeft: () => turn(-1),
    Enter: press,
    Escape: cancel,
    t: dayMode,
    T: dayMode,
  };
  if (Object.hasOwn(commands, e.key)) {
    e.preventDefault();
    if (!e.repeat || e.key.startsWith('Arrow')) commands[e.key]();
  }
});
async function poll() {
  if (!served || quarter >= 0) return;
  const id = ++seq;
  try {
    const query = new URLSearchParams({ ...sel, strategy: $('strategy').value });
    const r = await fetch('/api/state?' + query, {
      cache: 'no-store',
      signal: AbortSignal.timeout(6000),
    });
    const data = await r.json();
    if (id !== seq) return;
    if (!r.ok || data.catalog !== net.catalog || data.strategy !== $('strategy').value)
      throw Error();
    state = data;
    showAlerts();
    renderSourceCounts();
    txt(
      'connection',
      !data.calendar
        ? 'Schedule expired'
        : sourceSummary(data),
    );
  } catch {
    if (id === seq) {
      state = null;
      txt('connection', 'Offline');
      renderSourceCounts();
      showAlerts();
    }
  }
  if (!edit) describe();
}
