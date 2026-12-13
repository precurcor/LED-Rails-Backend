// The time cursor is local to this display. Live polling for other displays continues.
let quarter = -1,
  dayTimer = null,
  dayFetch = null,
  dayFailure = false;
function hhmm(m) {
  return String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
}
function replayAt(slot, selection) {
  const [count, pages] = demo.day.frames[slot],
    events = demo.day.events[selection.station] || [],
    now = slot * 900;
  const departures = [];
  for (const [when, p, di, via, m] of events) {
    if (when < now - 20 || (selection.platform && selection.platform !== p)) continue;
    if (when > now + 28800) break;
    departures.push({
      dest: demo.day.labels[di],
      time: hhmm(m),
      minutes: Math.max(0, Math.floor((when - now + 30) / 60)),
      platform: p,
      live: false,
      via: name(via),
    });
    if (departures.length === 3) break;
  }
  return {
    count,
    pages,
    departures,
    sources: { metro: 'SCHEDULE', vline: 'SCHEDULE' },
    clock: hhmm(slot * 15),
    day: demo.date,
    quarter: slot,
    calendar: true,
    alerts: [],
  };
}
function dayMode() {
  if (edit) return;
  if (stage || quarter >= 0) return cancel();
  const clock = served ? state?.clock : demo.clock;
  const [h, m] = (clock || '08:30').split(':').map(Number);
  fit();
  setQuarter(h * 4 + Math.floor(m / 15));
}
function setQuarter(q) {
  quarter = wrap(q, 96);
  const requested = quarter;
  clearTimeout(dayTimer);
  dayFetch?.abort();
  dayFetch = null;
  seq++;
  dayFailure = false;
  state = null;
  if (!served) {
    state = replayAt(quarter, sel);
    return describe();
  }
  describe();
  const version = seq;
  dayTimer = setTimeout(async () => {
    if (requested !== quarter || version !== seq) return;
    const controller = new AbortController();
    dayFetch = controller;
    const timer = setTimeout(() => controller.abort(), 6500);
    try {
      const r = await fetch('/api/state?' + new URLSearchParams({ ...sel, quarter: requested }), {
        cache: 'no-store',
        signal: controller.signal,
      });
      const data = await r.json();
      if (
        !r.ok ||
        data.catalog !== net.catalog ||
        data.quarter !== requested ||
        data.clock !== hhmm(requested * 15)
      )
        throw Error();
      if (version === seq && requested === quarter) state = data;
    } catch {
      if (version === seq) dayFailure = true;
    } finally {
      clearTimeout(timer);
      if (version === seq) describe();
    }
  }, 65);
}
function leaveDay() {
  if (quarter < 0) return;
  seq++;
  clearTimeout(dayTimer);
  dayFetch?.abort();
  dayFetch = null;
  quarter = -1;
  state = null;
  dayLayout(false);
  txt('connection', served ? 'Refreshing' : 'Timetable replay');
  showAlerts();
  poll();
}
function dayLayout(onDay) {
  $('sourcePanel').hidden = onDay;
  $('dayPanel').hidden = !onDay;
  document.querySelector('.steps').hidden = onDay;
  $('cancel').hidden = onDay;
  $('left').setAttribute('aria-label', onDay ? 'Rewind 15 minutes' : 'Anticlockwise');
  $('right').setAttribute('aria-label', onDay ? 'Advance 15 minutes' : 'Clockwise');
  $('knob').querySelector('b').textContent = onDay ? 'Exit' : 'Press';
  $('dayButton').hidden = onDay || stage !== 0;
}
function describeDay() {
  const clock = hhmm(quarter * 15),
    count = state?.count ?? state?.trains?.length;
  txt('connection', 'Timetable · ' + clock);
  txt('mapLabel', 'Day view · Timetable only');
  txt('mapName', (state?.day || 'Melbourne time') + ' · ' + clock);
  txt(
    'mapStatus',
    !state
      ? dayFailure
        ? 'Server unavailable. Turn to retry.'
        : 'Loading scheduled positions…'
      : !state.calendar
        ? 'Update the timetable'
        : count + ' scheduled trains · ' + state.pages.flat().length + ' LED positions',
  );
  txt('chosen', clock);
  txt('sub', name(sel.station) + ' · ' + pf(sel.platform));
  txt('slotLabel', clock);
  $('dayRange').value = quarter;
  $('dayRange').setAttribute('aria-valuetext', clock);
  txt(
    'hint',
    'Turn one click for 15 minutes. Midnight wraps within this day. Press to return to the network.',
  );
  txt('action', 'Exit day view');
  $('left').disabled = $('right').disabled = false;
  display();
  draw();
}
on('dayButton', dayMode);
$('dayRange').oninput = () => setQuarter(+$('dayRange').value);
$('knob').oncontextmenu = (e) => e.preventDefault();
