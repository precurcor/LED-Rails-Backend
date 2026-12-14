function advice(s, error = false) {
  txt('advice', s);
  $('advice').classList.toggle('error', error);
}
function countEdits() {
  const n = ['stops', 'sections']
    .map((k) => Object.values(changes[k]).reduce((n, m) => n + Object.keys(m).length, 0))
    .reduce((a, b) => a + b);
  txt('edits', n + (n === 1 ? ' edit' : ' edits'));
}
let playing = null,
  single = false;
const routeLabel = () => routes[$('route').value]?.name || 'All sections';
function editorMode(on) {
  if (on) leaveDay();
  stopPlaying();
  edit = on;
  stage = 0;
  trace = [];
  overlay = [];
  target = -1;
  active('previewTab', !on);
  active('editTab', on);
  $('sim').hidden = on;
  $('editor').hidden = !on;
  if (on) {
    options(
      'route',
      [...order, '*'],
      (k) =>
        k === '*'
          ? 'Entire network · all ' + Object.keys(legs).length + ' sections'
          : line(k) + (routes[k].regional ? ' · V/Line' : ''),
      sel.line,
    );
    setEditor(stationMode);
  } else {
    fit();
    describe();
  }
}
on('editTab', () => editorMode(true));
on('previewTab', () => editorMode(false));
function panel(k) {
  stopPlaying();
  trace = [];
  overlay = [];
  target = -1;
  advice('');
  for (const [tab, id] of Object.entries({
    leg: 'section',
    stop: 'station',
    chain: 'chainPanel',
  })) {
    $(id).hidden = k !== tab;
    active(tab + 'Tab', k === tab);
  }
  const pair = k === 'leg' && !single;
  $('journey').hidden = !pair;
  $('modeBar').hidden = k !== 'leg';
  $('section').hidden = k !== 'leg' || pair;
  txt('toggleSection', pair ? 'Edit one section' : 'Platform tester');
  txt('journeyMode', pair ? 'Platform to platform' : 'Section editor');
  for (const id of ['applyGroup', 'files', 'help', 'lineField', 'advice', 'edits'])
    $(id).hidden = k === 'chain' || pair;
  countEdits();
}
function setEditor(atStation) {
  stationMode = atStation;
  panel(atStation ? 'stop' : 'leg');
  if (!atStation && !single) {
    openJourney();
    return;
  }
  const r = routes[$('route').value];
  txt('reset', atStation ? 'Reset stop' : 'Reset direction');
  if (atStation) {
    const list = r
      ? r.select
      : Object.keys(stations).sort((a, b) => name(a).localeCompare(name(b)));
    options('st', list, name, sel.station);
    loadStops();
  } else {
    const label = (k) =>
      name(legs[k].a) + ' → ' + name(legs[k].b) + (k.endsWith('-alt') ? ' · alt' : '');
    const list = r ? r.legs : Object.keys(legs).sort((a, b) => label(a).localeCompare(label(b)));
    options('leg', list, label);
    loadSection();
  }
}
$('route').onchange = () => setEditor(stationMode);
on('legTab', () => {
  single = false;
  setEditor(false);
});
on('toggleSection', () => {
  single = !single;
  setEditor(false);
});
on('stopTab', () => setEditor(true));
const blue = [1, 7, 12],
  yellow = [12, 9, 2],
  ref = (i) => 'D' + leds[i][2];
const reverse = () => $('direction').value === 'r',
  leg = () => legs[$('leg').value],
  currentWalk = () => leg().walks[+$('path').value],
  same = (a, b) => Array.isArray(b) && a.length === b.length && a.every((v, j) => v === b[j]);
const savedTrack = () => changes.sections[$('leg').value]?.[$('direction').value];
function endLabel(k, i, n) {
  if (i === null) return 'Port ' + (n + 1) + ' (unlit)';
  const p = stations[k].platforms.filter((x) => platformIndex(k, x) === i);
  return (p.length ? 'P' + p.join('/') + ' · ' : '') + ref(i);
}
function pathLabel(g, j) {
  const w = g.walks[j],
    ends = [endLabel(g.a, w.ends[0], w.ports[0]), endLabel(g.b, w.ends[1], w.ports[1])];
  if (reverse()) ends.reverse();
  return j + 1 + '  /  ' + ends.join(' → ') + '  ·  ' + w.ids.length + ' LEDs';
}
function loadSection() {
  stopPlaying();
  const g = leg(),
    r = reverse(),
    start = r ? g.b : g.a,
    end = r ? g.a : g.b;
  txt('mapLabel', routeLabel() + ' · ' + (r ? 'B to A' : 'A to B'));
  txt('mapName', name(start) + ' → ' + name(end));
  txt('source', g.source + ' · north up');
  txt('length', (g.length / 1000).toFixed(2) + ' km');
  txt('from', name(start));
  txt('to', name(end));
  $('travel').value = 0;
  const saved = savedTrack(),
    match = g.walks.findIndex((w) => same(w.ids, saved?.ids));
  options(
    'path',
    g.walks.map((v, j) => j),
    (j) => pathLabel(g, j),
    match < 0 ? g.default[+r] : match,
  );
  loadPath();
  focusPoints([...stations[g.a].leds, ...g.walks.flatMap((w) => w.ids), ...stations[g.b].leds]);
}
function loadPath() {
  stopPlaying();
  const w = currentWalk(),
    ids = w.ids;
  const inner = ids.map((i, j) => j).slice(1, -1);
  if (reverse()) inner.reverse();
  options(
    'slot',
    inner,
    (j) => ref(ids[j]) + ' · ' + (reverse() ? ids.length - j : j + 1) + '/' + ids.length,
  );
  $('frac').disabled = !inner.length;
  $('distances').hidden = !inner.length;
  $('apply').disabled = $('reset').disabled = false;
  advice(
    'The ring follows one connected track. ' +
      leg().walks.length +
      ' available. ' +
      (w.ends.includes(null)
        ? 'An unlit port is crossed without inventing a station light.'
        : 'Use Apply to keep this direction.'),
  );
  loadSlot();
  showTest();
}
function fractions() {
  const w = currentWalk(),
    saved = savedTrack();
  return (same(w.ids, saved?.ids) ? saved.t : w.t).slice();
}
function loadSlot() {
  $('frac').value = $('slot').disabled ? '' : +(fractions()[+$('slot').value] * 100).toFixed(6);
}
function trackPreview() {
  const w = currentWalk(),
    j = +$('slot').value,
    t = fractions();
  if (!$('slot').disabled) t[j] = Number($('frac').value) / 100;
  return { ids: w.ids.slice(), t };
}
const ordered = (t) =>
  t.every((x, i) => Number.isFinite(x) && x >= 0 && x <= 1 && (!i || t[i - 1] < x));
function nearest(t, x) {
  let j = 0;
  for (let i = 1; i < t.length; i++) if (Math.abs(t[i] - x) < Math.abs(t[j] - x)) j = i;
  return j;
}
function showTest() {
  const w = currentWalk(),
    p = +$('travel').value / 1000,
    r = reverse(),
    x = r ? 1 - p : p,
    v = trackPreview();
  const t = ordered(v.t) ? v.t : fractions(),
    j = nearest(t, x),
    step = r ? t.length - j : j + 1;
  target = w.ids[j];
  trace = w.xy;
  overlay = w.ids.filter((i) => i !== target).map((i) => [i, blue]);
  txt('at', (p * 100).toFixed(1) + '% · ' + ref(target) + ' · ' + step + '/' + t.length);
  txt('mapStatus', address(target));
  $('prevPoint').disabled = step === 1;
  $('nextPoint').disabled = step === t.length;
  shape(leg(), x);
  draw();
}
function stopPlaying() {
  clearInterval(playing);
  playing = null;
  txt('play', 'Play');
  txt('probePlay', 'Play');
  txt('animate', 'Play');
}
function gotoStep(d) {
  stopPlaying();
  const p = +$('travel').value / 1000,
    r = reverse(),
    v = trackPreview(),
    t = ordered(v.t) ? v.t : fractions();
  let j = nearest(t, r ? 1 - p : p) + (r ? -d : d);
  if (j < 0 || j >= t.length) return;
  $('travel').value = Math.round(1000 * (r ? 1 - t[j] : t[j]));
  showTest();
}
on('play', () => {
  if (playing) return stopPlaying();
  if (+$('travel').value === 1000) $('travel').value = 0;
  txt('play', 'Pause');
  const dt = Math.max(4500, currentWalk().ids.length * 480),
    start = performance.now() - dt * (+$('travel').value / 1000);
  playing = setInterval(() => {
    $('travel').value = Math.round((1000 * (performance.now() - start)) / dt);
    showTest();
    if (+$('travel').value >= 1000) stopPlaying();
  }, 50);
});
on('prevPoint', () => gotoStep(-1));
on('nextPoint', () => gotoStep(1));
$('leg').onchange = $('direction').onchange = loadSection;
$('path').onchange = loadPath;
$('travel').oninput = () => {
  stopPlaying();
  showTest();
};
$('slot').onchange = () => {
  loadSlot();
  $('frac').oninput();
};
$('frac').oninput = () => {
  stopPlaying();
  let x = +$('frac').value / 100;
  if (ordered(trackPreview().t)) {
    $('travel').value = Math.round(1000 * (reverse() ? 1 - x : x));
    advice('Preview only. Apply to keep this spacing.');
    showTest();
  } else advice('Use a distance strictly between the neighbouring LEDs.', true);
};
function shape(g, fraction) {
  const geo = $('geo'),
    pts = g.geo.map(([y, x]) => [x * 88000, -y * 111200]);
  geo.replaceChildren();
  if (!pts.length) return;
  const xs = pts.map((a) => a[0]),
    ys = pts.map((a) => a[1]),
    x1 = Math.min(...xs),
    y1 = Math.min(...ys),
    x2 = Math.max(...xs),
    y2 = Math.max(...ys);
  let s = Math.min(330 / Math.max(1, x2 - x1), 63 / Math.max(1, y2 - y1));
  const path = pts.map(([x, y]) => [180 + (x - (x1 + x2) / 2) * s, 42.5 + (y - (y1 + y2) / 2) * s]);
  function tag(name, props) {
    let el = document.createElementNS('http://www.w3.org/2000/svg', name);
    for (let k in props) el.setAttribute(k, props[k]);
    geo.append(el);
    return el;
  }
  tag('polyline', {
    points: path.map((p) => p.join(',')).join(' '),
    stroke: '#64c4fd',
    fill: 'none',
    'stroke-width': 3,
    'stroke-dasharray': g.source === 'GTFS shape' ? 'none' : '5 4',
  });
  let left = g.length * s * fraction,
    p = path.at(-1);
  for (let j = 1; j < path.length; j++) {
    const a = path[j - 1],
      b = path[j],
      len = Math.hypot(a[0] - b[0], a[1] - b[1]);
    if (left <= len && len) {
      p = a.map((c, i) => c + ((b[i] - c) * left) / len);
      break;
    }
    left -= len;
  }
  for (let a of [path[0], path.at(-1)]) tag('circle', { cx: a[0], cy: a[1], r: 4, fill: 'white' });
  tag('circle', {
    cx: p[0],
    cy: p[1],
    r: 6,
    fill: '#ffd164',
    stroke: '#102133',
    'stroke-width': 2,
  });
  tag('text', {
    x: Math.min(341, path[0][0] + 7),
    y: path[0][1] + 4,
    fill: 'white',
    'font-size': 11,
  }).textContent = 'A';
  tag('text', {
    x: Math.min(341, path.at(-1)[0] + 7),
    y: path.at(-1)[1] + 4,
    fill: 'white',
    'font-size': 11,
  }).textContent = 'B';
}
function loadStops() {
  const k = $('st').value,
    s = stations[k],
    list = Object.keys(s.stopCodes).sort((a, b) => Number(s.stopCodes[a]) - Number(s.stopCodes[b]));
  options(
    'stop',
    list,
    (c) => (s.stopCodes[c] ? 'Platform ' + s.stopCodes[c] : 'Unnumbered') + ' · ' + c,
  );
  $('apply').disabled = $('reset').disabled = !list.length;
  loadStopLed();
}
function loadStopLed() {
  const k = $('st').value,
    s = stations[k],
    stop = $('stop').value,
    p = s.stopCodes[stop];
  const manual = changes.stops[k]?.[stop],
    i = manual ?? (p ? s.platformLED[p] : s.leds.length === 1 ? s.leds[0] : null);
  options('stationLed', s.leds, idLabel, i);
  if (!Number.isInteger(i)) {
    const option = new Option(p ? 'No R10 lamp assigned' : 'No fixed platform lamp', '-1');
    option.disabled = true;
    $('stationLed').add(option, 0);
    $('stationLed').value = '-1';
  }
  txt('mapLabel', routeLabel() + ' · Station');
  txt('mapName', s.name);
  txt(
    'where',
    !stop
      ? 'No published platform stops.'
      : (manual !== undefined ? 'Manual' : s.basis[p] || 'Direction fallback') +
          ' · ' +
          s.leds.length +
          ' station LEDs',
  );
  advice(
    Number.isInteger(i)
      ? 'The ring identifies the physical LED. The other station positions are shown in blue.'
      : 'No single LED is assigned. Only choose a lamp to make a documented correction.',
  );
  showStop();
  focusPoints(s.leds);
}
function showStop() {
  const s = stations[$('st').value];
  target = +$('stationLed').value;
  overlay = s.leds.filter((i) => i !== target).map((i) => [i, blue]);
  $('apply').disabled = target < 0 || !$('stop').value;
  txt('mapStatus', target < 0 ? 'No fixed platform assignment' : address(target));
  draw();
}
$('st').onchange = loadStops;
$('stop').onchange = loadStopLed;
$('stationLed').onchange = showStop;
const numbered = () => $('walkMode').value === 'runs';
const wiring = () => $('walkMode').value === 'wire';
const riding = () => $('walkMode').value === 'ride';
function tripLabel(r, j) {
  const first = r.calls[0][0],
    last = r.calls.at(-1)[0];
  return (
    j +
    1 +
    ' · ' +
    name(first) +
    ' → ' +
    name(last) +
    ' · ' +
    r.calls.length +
    ' stops' +
    (r.mismatch.length ? ' *' : '')
  );
}
function rideWalk(r) {
  const ids = [],
    xy = [];
  for (const [k, index] of r.path) {
    const w = legs[k].walks[Math.abs(index) - 1],
      rev = index < 0;
    for (let i of rev ? w.ids.slice().reverse() : w.ids) if (ids.at(-1) !== i) ids.push(i);
    xy.push(...(rev ? w.xy.slice().reverse() : w.xy));
  }
  return { ids, xy };
}
function probe(zoomTo = false) {
  const id = $('chain').value,
    r = routes[id],
    wire = wiring(),
    range = $('probe');
  const trip = riding() ? demo.rides[id][+$('trip').value] : null,
    ride = trip ? rideWalk(trip) : null;
  const run = numbered() ? demo.numbered.runs[+id] : null;
  const ids = run
    ? run.ids
    : ride
      ? ride.ids
      : wire
        ? leds.map((v, i) => i).filter((i) => leds[i][3] === +id)
        : r.walk;
  range.max = ids.length - 1;
  const j = +range.value;
  target = ids[j];
  const [x, y, ref, ch, index, bank, lane, rot] = leds[target];
  trace =
    wire || run ? [] : ride ? ride.xy : r.legs.flatMap((k, n) => legs[k].walks[r.choice[n]].xy);
  txt(
    'idx',
    run
      ? 'Test #' + (run.first + j) + ' of ' + leds.length
      : wire
        ? 'Index ' + j + ' / ' + (ids.length - 1)
        : 'Step ' + (j + 1) + ' / ' + ids.length,
  );
  txt('bank', 'Bank ' + bank);
  txt(
    'mapLabel',
    run
      ? run.label + ' · Run ' + (+id + 1)
      : wire
        ? 'Wiring · Chain ' + id
        : ride
          ? net.routes[id].name + ' · Timetable trip'
          : line(id) + ' · Track order',
  );
  const stop = Object.values(stations).find((s) => s.leds.includes(target));
  txt('mapName', 'D' + ref + ' · ' + (stop ? stop.name : 'Chain ' + ch + ' / ' + index));
  txt('mapStatus', address(target));
  txt(
    'probeInfo',
    'D' +
      ref +
      ' · rotation ' +
      rot +
      '° · flat address ' +
      target +
      ' · lane ' +
      lane +
      (net.benchOnly.includes(target) ? ' · one-sided or unused track port' : ''),
  );
  overlay = ids.filter((i) => i !== target).map((i) => [i, [2, 5, 8]]);
  advice(
    wire
      ? 'DIN order follows the copper and can cross the map. This is the real address sent to R10.'
      : 'Follow one continuous track from the city to the terminus. The wiring address is shown below the map.',
  );
  if (run)
    advice(
      'Each LED has one test number. Playback stops at the end of this run. Select another run to change tracks.',
    );
  if (trip) {
    const i = trip.lamps.indexOf(target),
      s = i < 0 ? '' : stations[trip.calls[i][0]],
      p = s && s.stopCodes[trip.calls[i][1]];
    const call =
      i < 0
        ? 'Between calls'
        : s.name +
          ' · ' +
          (p ? 'Platform ' + p : 'Unnumbered') +
          ' · stop ' +
          (i + 1) +
          '/' +
          trip.calls.length;
    txt(
      'probeInfo',
      call +
        (trip.mismatch.includes(i)
          ? ' · The printed route uses an adjacent track for continuity.'
          : ''),
    );
    advice(
      'Steps follow LED order, independent of train speed. ' +
        (trip.mismatch.length
          ? '* ' +
            trip.mismatch.map((j) => name(trip.calls[j][0])).join(', ') +
            ' has a platform conflict. See continuity-review.csv.'
          : 'The full trip follows connected tracks.'),
    );
  }
  $('probePlay').disabled = range.disabled = ids.length < 2;
  $('back').disabled = j === 0;
  $('next').disabled = j === ids.length - 1;
  if (zoomTo) focusPoints([target]);
  else if (zoom > 1) {
    const [a, b] = point(target);
    if (a < 16 || a > W - 16 || b < 16 || b > H - 16) center = [x, y];
    draw();
  } else draw();
}
function probeList() {
  stopPlaying();
  const wire = wiring();
  $('tripField').hidden = !riding();
  txt(
    'probeLabel',
    numbered() ? 'Track run' : wire ? 'Data chain' : riding() ? 'Timetable service' : 'Destination',
  );
  txt(
    'numbering',
    numbered()
      ? 'Position within run'
      : wire
        ? 'Index from DIN · first address is 0'
        : 'Position along the line',
  );
  if (numbered())
    options(
      'chain',
      demo.numbered.runs.map((_, j) => j),
      (i) => {
        const a = demo.numbered.runs[i];
        return (
          i +
          1 +
          ' · ' +
          a.label +
          ' · #' +
          a.first +
          (a.ids.length > 1 ? '–' + (a.first + a.ids.length - 1) : '')
        );
      },
    );
  else if (wire)
    options(
      'chain',
      net.chainLengths.map((n, i) => i + 1),
      (k) => 'Chain ' + k + ' · ' + net.chainLengths[k - 1] + ' LEDs',
    );
  else if (riding())
    options(
      'chain',
      Object.keys(demo.rides).sort((a, b) => net.routes[a].name.localeCompare(net.routes[b].name)),
      (k) => net.routes[k].name + ' · ' + demo.rides[k].length + ' trip patterns',
      $('route').value,
    );
  else
    options(
      'chain',
      order,
      (k) => line(k) + ' · ' + routes[k].walk.length + ' LEDs',
      $('route').value,
    );
  $('chain').onchange();
}
$('chain').onchange = () => {
  if (riding()) {
    const rides = demo.rides[$('chain').value];
    options(
      'trip',
      rides.map((r, i) => i),
      (j) => tripLabel(rides[j], j),
    );
  }
  $('trip').onchange();
};
$('trip').onchange = () => {
  stopPlaying();
  $('probe').value = 0;
  fit();
  probe();
};
on('probePlay', () => {
  if (playing) return stopPlaying();
  const range = $('probe');
  if (range.value === range.max) range.value = 0;
  probe();
  txt('probePlay', 'Pause');
  playing = setInterval(() => {
    range.stepUp();
    probe();
    if (range.value === range.max) stopPlaying();
  }, 380);
});
on('chainTab', () => {
  panel('chain');
  $('walkMode').value = 'line';
  probeList();
});
$('walkMode').onchange = probeList;
$('probe').oninput = () => probe();
on('locate', () => probe(true));
on('next', () => {
  stopPlaying();
  $('probe').stepUp();
  probe();
});
on('back', () => {
  stopPlaying();
  $('probe').stepDown();
  probe();
});
on('find', () => {
  stopPlaying();
  const str = $('reference').value.trim();
  if (/^#\d+$/.test(str)) {
    const n = Number(str.slice(1)),
      i = demo.numbered.index.findIndex((v) => v[1] === n);
    if (i < 0) return advice('Use a test number from #1 to #2573.', true);
    $('walkMode').value = 'runs';
    probeList();
    const r = demo.numbered.index[i][0] - 1;
    $('chain').value = r;
    $('chain').onchange();
    $('probe').value = n - demo.numbered.runs[r].first;
    probe(true);
    return;
  }
  const n = Number(str.replace(/^D/i, '')),
    q = leds.find((v) => v[2] === n);
  if (!q) return advice('No LED with that reference on R10.', true);
  $('walkMode').value = 'wire';
  probeList();
  $('chain').value = q[3];
  $('probe').max = net.chainLengths[q[3] - 1] - 1;
  $('probe').value = q[4];
  probe(true);
});
$('reference').onkeydown = (e) => {
  if (e.key === 'Enter') $('find').click();
};
function validate(v) {
  const obj = (a) => a && typeof a === 'object' && !Array.isArray(a);
  if (
    !obj(v) ||
    Object.keys(v).length !== 3 ||
    v.board !== net.signature ||
    !obj(v.stops) ||
    !obj(v.sections)
  )
    return false;
  for (const [k, m] of Object.entries(v.stops)) {
    if (!Object.hasOwn(stations, k) || !obj(m)) return false;
    for (const [stop, i] of Object.entries(m))
      if (!Object.hasOwn(stations[k].stopCodes, stop) || !stations[k].leds.includes(i))
        return false;
  }
  for (const [k, m] of Object.entries(v.sections)) {
    if (!Object.hasOwn(legs, k) || !obj(m)) return false;
    for (const [dir, p] of Object.entries(m)) {
      if (
        !['f', 'r'].includes(dir) ||
        !obj(p) ||
        Object.keys(p).length !== 2 ||
        !Array.isArray(p.t)
      )
        return false;
      const w = legs[k].walks.find((w) => same(w.ids, p.ids));
      if (
        !w ||
        w.t.length !== p.t.length ||
        !ordered(p.t) ||
        p.t[0] !== w.t[0] ||
        p.t.at(-1) !== w.t.at(-1)
      )
        return false;
    }
  }
  return true;
}
on('apply', () => {
  let copy = structuredClone(changes);
  if (stationMode) (copy.stops[$('st').value] ??= {})[$('stop').value] = +$('stationLed').value;
  else (copy.sections[$('leg').value] ??= {})[$('direction').value] = trackPreview();
  if (!validate(copy))
    return advice('Select a connected path and keep its distances in order.', true);
  changes = copy;
  dirty = true;
  countEdits();
  advice('Applied in this tab. Export JSON to keep your changes.');
});
on('reset', () => {
  const m = stationMode ? changes.stops : changes.sections,
    k = stationMode ? $('st').value : $('leg').value;
  if (m[k]) {
    delete m[k][stationMode ? $('stop').value : $('direction').value];
    if (!Object.keys(m[k]).length) delete m[k];
  }
  if (stationMode) loadStopLed();
  else loadSection();
  dirty = true;
  countEdits();
  advice('Removed this override. Export to keep this change.');
});
on('export', () => {
  const url = URL.createObjectURL(
      new Blob([JSON.stringify(changes, null, 2)], { type: 'application/json' }),
    ),
    a = document.createElement('a');
  a.href = url;
  a.download = 'overrides.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
  dirty = false;
  advice(
    'Exported overrides.json. Save it next to server.py and run prepare.py before restarting.',
  );
});
on('import', () => $('file').click());
$('file').onchange = async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  try {
    if (f.size > 1000000) throw Error();
    const v = JSON.parse(await f.text());
    if (!validate(v)) throw Error();
    changes = v;
    dirty = false;
    setEditor(stationMode);
    advice('Imported matching R10 corrections.');
  } catch {
    advice('Rejected file. Check the board version, LED choices and point order.', true);
  }
  e.target.value = '';
};
window.addEventListener('beforeunload', (e) => {
  if (dirty) {
    e.preventDefault();
    e.returnValue = true;
  }
});
describe();
poll().then(() => {
  if (served && new URLSearchParams(location.search).get('day') === '1' && quarter < 0 && !stage && !edit)
    dayMode();
});
initialiseSource();
if (served) setInterval(poll, 10000);
setInterval(() => {
  if (!edit && !stage) describe();
}, 1750);
