// Platform-to-platform tester. Track options describe PCB connectivity, not services.
const planner = new RailPaths(net);
const alphabet = Object.keys(stations).sort((a, b) => name(a).localeCompare(name(b), 'en-AU'));
const stationAt = new Map(Object.entries(stations).flatMap(([k, s]) => s.leds.map((i) => [i, k])));
const numText = (n) => n.toLocaleString('en-AU');
let itineraries = [],
  chosenRoute = null,
  journey = null;
function portChoices(k) {
  const s = stations[k],
    labels = s.platforms
      .map((p) => ({ v: 'P' + p, id: platformIndex(k, p), p }))
      .filter((x) => Number.isInteger(x.id));
  return labels.concat(
    s.leds
      .filter((i) => !labels.some((t) => t.id === i))
      .map((i) => ({ v: 'D' + leds[i][2], id: i, p: '' })),
  );
}
function populateEnd(which, wanted) {
  const k = $(which).value,
    select = $(which + 'Port'),
    items = portChoices(k);
  select.replaceChildren(
    ...items.map((o) => {
      const label = o.p
        ? 'P' + o.p + ' · ' + ref(o.id)
        : ref(o.id) +
          ' · ' +
          (k === 'CARLSRUHE' ? 'through' : stations[k].platforms.length ? 'track' : 'unnumbered');
      const opt = new Option(label, o.v);
      opt.dataset.led = o.id;
      return opt;
    }),
  );
  const s = stations[k];
  for (const p of s.platforms)
    if (!Number.isInteger(platformIndex(k, p))) {
      const missing = new Option('P' + p + ' · no LED', 'P' + p);
      missing.disabled = true;
      select.add(missing);
    }
  const first = items.find((x) => x.p && s.booked.includes(x.p));
  if (items.some((x) => x.v === wanted)) select.value = wanted;
  else if (first) select.value = first.v;
}
function getEnd(which) {
  const k = $(which).value,
    sel = $(which + 'Port'),
    v = sel.value,
    id = Number(sel.selectedOptions[0].dataset.led);
  const p = v.startsWith('P') ? v.slice(1) : '';
  const label = p ? 'P' + p : ref(id);
  const shared = p && stations[k].platforms.filter((t) => platformIndex(k, t) === id).length > 1;
  const basis = p && stations[k].basis[p];
  const description = shared
    ? 'shared lamp'
    : basis === 'Estimated by order'
      ? 'estimated'
      : basis?.startsWith('Inferred')
        ? 'inferred'
        : '';
  return { k, id, p, v, label, description };
}
function openJourney() {
  if (!$('origin').length) {
    options('origin', alphabet, name, 'FSS');
    options('destination', alphabet, name, 'SSS');
    populateEnd('origin', 'P1');
    populateEnd('destination', 'P9');
  } else for (const field of ['origin', 'destination']) populateEnd(field, $(field + 'Port').value);
  searchJourney();
}
for (const which of ['origin', 'destination']) {
  $(which).onchange = () => {
    populateEnd(which);
    searchJourney();
  };
  $(which + 'Port').onchange = () => searchJourney();
}
// Highlight the actual fork or merge points. Many alternatives share most of
// their stops, especially when both ends are outside Melbourne.
function corridorLabels(routes) {
  const next = new Map(),
    prev = new Map();
  function add(m, x, y) {
    if (!m.has(x)) m.set(x, new Set());
    m.get(x).add(y);
  }
  for (const { seq } of routes)
    for (let j = 1; j < seq.length; j++) {
      add(next, seq[j - 1], seq[j]);
      add(prev, seq[j], seq[j - 1]);
    }
  return routes.map(({ seq, cost }, j) => {
    const mid = seq.slice(1, -1);
    let via = mid.filter((k, i) => next.get(seq[i]).size > 1 || prev.get(seq[i + 2]).size > 1);
    if (!via.length && mid.length) via = mid.length > 1 ? [mid[0], mid.at(-1)] : [mid[0]];
    const label = via.length ? 'via ' + via.map(name).join(' › ') : 'Direct';
    const transfer = cost ? ' · ' + cost + ' change' + (cost === 1 ? '' : 's') : '';
    return j + 1 + ' · ' + label + ' · ' + seq.length + ' stations' + transfer;
  });
}
function searchJourney(reversed = null) {
  stopPlaying();
  const a = getEnd('origin'),
    b = getEnd('destination');
  const mark = (x) => ref(x.id) + (x.description ? ' (' + x.description + ')' : '');
  txt('exactEndpoints', mark(a) + ' → ' + mark(b));
  txt('mapLabel', 'Platform test · R10');
  txt('mapName', name(a.k) + ' ' + a.label + ' → ' + name(b.k) + ' ' + b.label);
  itineraries = planner.search(a.k, b.k, a.id, b.id);
  $('journeyOptions').hidden = !itineraries.length;
  $('noRoute').hidden = !!itineraries.length;
  if (!itineraries.length) {
    journey = chosenRoute = null;
    trace = [];
    overlay = [
      [a.id, [2, 6, 12]],
      [b.id, [2, 6, 12]],
    ];
    target = -1;
    txt(
      'noRoute',
      a.k === b.k
        ? 'Choose a different destination station.'
        : 'No route joins these ports in the printed network. The two selected positions are shown. Try another endpoint.',
    );
    txt('mapStatus', 'No connected path selected');
    focusPoints([a.id, b.id]);
    return;
  }
  const exact = itineraries.filter((v) => !v.cost),
    combos = exact.reduce((n, r) => n + r.n, 0n);
  const extra = itineraries.length - exact.length;
  txt(
    'routeTotals',
    exact.length
      ? numText(combos) +
          ' continuous track ' +
          (combos === 1n ? 'option' : 'options') +
          ' across ' +
          exact.length +
          ' station ' +
          (exact.length === 1 ? 'route' : 'routes') +
          (extra ? '. ' + extra + ' more with transfers.' : '.')
      : 'No continuous track. The routes below require a platform change.',
  );
  $('routeTotals').classList.toggle('warning', !exact.length);
  const flipped = reversed?.arcs
    .slice()
    .reverse()
    .map((a) => a.b)
    .concat([b.k]);
  const descriptions = corridorLabels(itineraries);
  let idx = reversed ? itineraries.findIndex((r) => same(r.seq, flipped)) : 0;
  if (idx < 0) idx = 0;
  options(
    'corridor',
    itineraries.map((r, i) => i),
    (i) => descriptions[i],
    idx,
  );
  Array.from($('corridor').options).forEach((opt, j) => {
    opt.title = itineraries[j].seq.map(name).join(' → ');
  });
  chosenRoute = itineraries[idx];
  const rank = reversed ? RailPaths.reverseRank(chosenRoute, reversed.arcs) : 0n;
  chooseTrack(rank, true);
}
on('swapEnds', () => {
  const prev = journey,
    a = getEnd('origin'),
    b = getEnd('destination');
  $('origin').value = b.k;
  $('destination').value = a.k;
  populateEnd('origin', b.v);
  populateEnd('destination', a.v);
  searchJourney(prev);
});
$('corridor').onchange = () => {
  chosenRoute = itineraries[+$('corridor').value];
  chooseTrack(0n, true);
};
function goRank() {
  if (!chosenRoute) return;
  const val = $('variant').value.trim().replaceAll(',', '');
  if (!/^[0-9]{1,60}$/.test(val) || BigInt(val) < 1n || BigInt(val) > chosenRoute.n) {
    $('variant').setCustomValidity(
      'Enter a track number between 1 and ' + numText(chosenRoute.n) + '.',
    );
    $('variant').reportValidity();
    return;
  }
  chooseTrack(BigInt(val) - 1n);
}
$('variant').oninput = () => $('variant').setCustomValidity('');
$('variant').onchange = goRank;
$('variant').onkeydown = (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    goRank();
  }
};
on('priorTrack', () => chooseTrack(journey.rank - 1n));
on('nextTrack', () => chooseTrack(journey.rank + 1n));
function chooseTrack(rank, fitView = false) {
  if (!chosenRoute || rank < 0n || rank >= chosenRoute.n) return;
  stopPlaying();
  journey = RailPaths.pick(chosenRoute, rank);
  const { ids, transfers, turns, internal } = journey;
  const a = getEnd('origin'),
    b = getEnd('destination');
  $('corridor').title = chosenRoute.seq.map(name).join(' → ');
  if (ids[0] !== a.id || ids.at(-1) !== b.id) throw Error('Endpoint mismatch');
  $('variant').setCustomValidity('');
  $('variant').value = String(rank + 1n);
  $('variant').disabled = chosenRoute.n === 1n;
  $('priorTrack').disabled = rank === 0n;
  $('nextTrack').disabled = rank === chosenRoute.n - 1n;
  txt('variantCount', 'of ' + numText(chosenRoute.n));
  $('trackFinder').hidden = chosenRoute.n === 1n;
  const warnings = transfers.map(
    (t) => 'Change at ' + name(t.at) + ' · ' + ref(t.before) + ' to ' + ref(t.after),
  );
  if (turns.length) warnings.push('Direction reversal at ' + turns.map(name).join(', '));
  if (internal) warnings.push('Includes a reversal at a printed junction.');
  $('pathWarnings').hidden = !warnings.length;
  txt('pathWarnings', warnings.join(' / '));
  txt('progressFrom', name(a.k) + ' ' + a.label);
  txt('progressTo', name(b.k) + ' ' + b.label);
  const slider = $('pointer');
  slider.max = ids.length - 1;
  slider.value = 0;
  if (fitView) {
    $('followLight').checked = false;
    centerRoute();
  }
  showChoices();
  showJourneyStops();
  paintJourney();
}
function centerRoute() {
  if (!journey) return;
  focusPoints(journey.ids.filter((i) => i !== null));
}
function showChoices() {
  const div = $('switchFields');
  div.replaceChildren();
  const list = journey.choices;
  $('branchList').hidden = !list.length;
  txt(
    'choiceCount',
    list.length + ' track ' + (list.length === 1 ? 'choice' : 'choices') + ' along this route',
  );
  for (const c of list) {
    const text = document.createElement('label'),
      select = document.createElement('select'),
      edge = c.group[0].a;
    text.textContent = name(edge.a) + ' → ' + name(edge.b);
    let offset = c.base;
    c.group.forEach(({ a, n }, j) => {
      const label = j + 1 + ' · ' + a.ids.map(ref).join(' → ');
      const opt = new Option(label, String(offset));
      opt.title = label;
      select.add(opt);
      offset += n;
    });
    select.selectedIndex = c.pick;
    select.onchange = () => chooseTrack(BigInt(select.value));
    text.append(select);
    div.append(text);
  }
}
function showJourneyStops() {
  const holder = $('journeyStops');
  holder.replaceChildren();
  txt('callCount', journey.stationSteps.length + ' stations · jump to a stop');
  for (const { k, lit, step } of journey.stationSteps) {
    const el = document.createElement('button'),
      i = journey.ids[step];
    const platforms = lit ? stations[k].platforms.filter((p) => platformIndex(k, p) === i) : [];
    const caption = lit
      ? (platforms.length ? 'P' + platforms.join('/') + ' · ' : '') + ref(i)
      : 'Unlit through track';
    el.textContent = name(k) + ' · ' + caption;
    el.onclick = () => {
      stopPlaying();
      $('pointer').value = step;
      paintJourney();
    };
    holder.append(el);
  }
}
function paintJourney() {
  if (!journey || !edit || $('journey').hidden) return;
  const { ids, arcs, markers, transfers } = journey,
    slider = $('pointer'),
    step = +slider.value,
    i = ids[step];
  target = i ?? -1;
  const solo = $('soloLight').checked;
  trace = solo ? [] : journey.xy;
  const passed = new Set(ids.slice(0, step));
  overlay = solo
    ? []
    : Array.from(new Set(ids))
        .filter((v) => v !== null && v !== target)
        .map((v) => [v, passed.has(v) ? [1, 6, 9] : [2, 4, 8]]);
  $('prevLight').disabled = step === 0;
  $('nextLight').disabled = step === ids.length - 1;
  txt(
    'progress',
    step + 1 + ' / ' + ids.length + ' · ' + ((100 * step) / (ids.length - 1)).toFixed(1) + '%',
  );
  let position;
  if (i === null) {
    const t = transfers.find((x) => x.step === step);
    position = 'Transfer at ' + name(t.at) + ' · ' + ref(t.before) + ' to ' + ref(t.after);
    txt('mapStatus', 'Change platforms here. No connecting rail is drawn.');
  } else {
    const arc = arcs[markers[step]];
    position =
      ref(i) +
      ' · ' +
      (stationAt.has(i) ? name(stationAt.get(i)) : name(arc.a) + ' → ' + name(arc.b));
    txt('mapStatus', address(i));
  }
  txt('currently', position);
  slider.setAttribute('aria-valuetext', position + ', step ' + (step + 1) + ' of ' + ids.length);
  if ($('followLight').checked && target >= 0) {
    const [u, v] = point(target);
    if (zoom < 4 || u < W * 0.18 || u > W * 0.82 || v < H * 0.18 || v > H * 0.82) {
      center = leds[target].slice(0, 2);
      zoom = Math.max(zoom, 7);
    }
  }
  draw();
}
on('fitJourney', () => {
  $('followLight').checked = false;
  centerRoute();
});
$('soloLight').onchange = paintJourney;
$('followLight').onchange = () => {
  if (!$('followLight').checked) return centerRoute();
  if (target >= 0) {
    center = leds[target].slice(0, 2);
    zoom = 8;
  }
  paintJourney();
};
$('pointer').oninput = () => {
  stopPlaying();
  paintJourney();
};
on('prevLight', () => {
  stopPlaying();
  $('pointer').stepDown();
  paintJourney();
});
on('nextLight', () => {
  stopPlaying();
  $('pointer').stepUp();
  paintJourney();
});
on('animate', () => {
  if (playing) return stopPlaying();
  const p = $('pointer');
  if (p.value === p.max) p.value = 0;
  paintJourney();
  txt('animate', 'Pause');
  playing = setInterval(() => {
    p.stepUp();
    paintJourney();
    if (p.value === p.max || journey.ids[+p.value] === null) stopPlaying();
  }, 275);
});
