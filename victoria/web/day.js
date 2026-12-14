// The time cursor is local to this display. Live polling for other displays continues.
let quarter = -1,
  dayEvent = 0,
  dayQueue = [],
  dayFetch = null,
  dayFailure = false;
function hhmm(m) {
  return String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
}
const dayStepSeconds = 10, daySlots = 86400 / dayStepSeconds;
function daySlot(anchor, detents) {
  return wrap(anchor * (60 / dayStepSeconds) + detents, daySlots);
}
function slotTime(slot) {
  const seconds = slot * dayStepSeconds;
  return hhmm(Math.floor(seconds / 60)) + ':' + String(seconds % 60).padStart(2, '0');
}
// Built by tools/replay.py from the same schedule and power-limited scene as
// the connected Studio. Decode once, then seek from the nearest full frame.
let movementIndex;
function replayAt(anchor, delta, selection) {
  const stream = demo.day.movements;
  if (!movementIndex) {
    if (stream.step !== dayStepSeconds || stream.count !== daySlots ||
        !Number.isInteger(stream.checkpoint) || stream.checkpoint < 1)
      throw Error('Incompatible replay');
    const raw = atob(stream.data), bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
    const view = new DataView(bytes.buffer), offsets = new Uint32Array(stream.count);
    let pos = 0;
    for (let i = 0; i < offsets.length; i++) {
      if (view.getUint32(pos, true) !== i * dayStepSeconds * 1000)
        throw Error('Invalid replay clock');
      offsets[i] = pos;
      pos += 12 + 5 * view.getUint16(pos + 10, true);
    }
    if (pos !== bytes.length) throw Error('Damaged timetable index');
    movementIndex = { view, offsets };
  }
  const { view, offsets } = movementIndex;
  const frame = daySlot(anchor, delta);
  const cursor = view.getUint32(offsets[frame], true);
  const scene = new Map();
  for (let j = frame - frame % stream.checkpoint; j <= frame; j++) {
    let p = offsets[j], n = view.getUint16(p + 10, true);
    p += 12;
    for (let i = 0; i < n; i++, p += 5) {
      const offset = view.getUint16(p, true);
      const rgb = [view.getUint8(p+2), view.getUint8(p+3), view.getUint8(p+4)];
      if (rgb.some(Boolean)) scene.set(offset, rgb);
      else scene.delete(offset);
    }
  }
  const count = view.getUint16(offsets[frame] + 4, true),
    hiddenCount = view.getUint16(offsets[frame] + 6, true),
    reducedCount = view.getUint16(offsets[frame] + 8, true),
    pages = [[...scene.entries()].sort((a, b) => a[0] - b[0])],
    events = demo.day.events[selection.station] || [],
    now = Math.floor(cursor / 1000), clock = hhmm(Math.floor(now / 60));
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
    clock,
    hiddenCount,
    reducedCount,
    step: dayStepSeconds, eventTime: slotTime(frame),
    eventIndex: frame, eventCount: offsets.length, eventCursor: cursor, event: delta,
    day: demo.date,
    quarter: anchor,
    calendar: true,
    alerts: [],
  };
}

// Keep every detent in order. A fast turn must not collapse into one large
// seek or blank the map while an HTTP request is outstanding.
function dayMode() {
  if (edit) return;
  if (stage || quarter >= 0) return cancel();
  const clock = served ? state?.clock : demo.clock;
  const [h, m] = (clock || '08:30').split(':').map(Number);
  fit();
  setQuarter(h * 60 + m);
}
function clearDayRequests() {
  seq++;
  dayQueue = [];
  dayFetch?.abort();
  dayFetch = null;
  dayFailure = false;
}
function setQuarter(q) {
  const entering = quarter < 0;
  clearDayRequests();
  quarter = wrap(q, 1440);
  dayEvent = 0;
  if (entering) state = null;
  describe();
  loadDay(0);
}
function stepDay(d) {
  if (quarter < 0 || state?.eventCount === 0) return;
  if (dayFailure && (!state || state.quarter !== quarter)) {
    setQuarter(quarter);
  }
  dayQueue.push(d);
  if (!dayFetch) loadDay(dayEvent + dayQueue.shift());
}
async function loadDay(requested) {
  const version = seq, anchor = quarter;
  const controller = new AbortController();
  dayFetch = controller;
  const timer = setTimeout(() => controller.abort(), 6500);
  try {
    if (!served) {
      state = replayAt(anchor, requested, sel);
      dayEvent = requested;
      dayFailure = false;
      return;
    }
    const slot = daySlot(anchor, requested);
    const query = new URLSearchParams({ ...sel, quarter: anchor, event: requested, step: dayStepSeconds });
    const r = await fetch('/api/state?' + query, {
      cache: 'no-store',
      signal: controller.signal,
    });
    const data = await r.json();
    if (
      !r.ok || data.catalog !== net.catalog || data.quarter !== anchor ||
      data.event !== requested || data.step !== dayStepSeconds || data.eventCount !== daySlots ||
      data.eventIndex !== slot || data.eventTime !== slotTime(slot) ||
      data.clock !== data.eventTime.slice(0, 5) || data.pages?.length !== 1
    ) throw Error();
    if (version !== seq) return;
    state = data;
    dayEvent = requested;
    dayFailure = false;
    if (Math.abs(dayEvent) === 2000000) dayEvent %= daySlots;
  } catch {
    if (version !== seq) return;
    dayFailure = true;
    dayQueue = [];
  } finally {
    clearTimeout(timer);
    if (version === seq) {
      dayFetch = null;
      describe();
      if (dayQueue.length) {
        // Give the browser an opportunity to paint each acknowledged frame.
        requestAnimationFrame(() => {
          if (version === seq && !dayFetch && dayQueue.length)
            loadDay(dayEvent + dayQueue.shift());
        });
      }
    }
  }
}
function leaveDay() {
  if (quarter < 0) return;
  clearDayRequests();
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
  $('left').setAttribute('aria-label', onDay ? 'Back 10 seconds' : 'Anticlockwise');
  $('right').setAttribute('aria-label', onDay ? 'Forward 10 seconds' : 'Clockwise');
  $('knob').querySelector('b').textContent = onDay ? 'Exit' : 'Press';
  $('dayButton').hidden = onDay || stage !== 0;
}
function describeDay() {
  const clock = state?.eventTime || state?.clock || hhmm(quarter),
    count = state?.count ?? state?.trains?.length;
  txt('connection', dayFailure ? (served ? 'Day request failed' : 'Replay unavailable') : 'Timetable · ' + clock);
  txt('mapLabel', served ? 'Day view · Timetable only' : 'Offline · Timetable replay');
  txt('mapName', (state?.day || 'Melbourne time') + ' · ' + clock);
  txt('mapStatus', dayFailure
    ? 'No valid 10 s response. Check the Studio version and turn to retry.'
    : !state ? 'Loading scheduled positions…'
    : state.dstGap ? 'Daylight saving skips this hour in Melbourne.'
    : !state.calendar ? 'Update the timetable'
    : count + ' trains · ' + state.pages[0].length + ' lit' + powerSummary(state));
  txt('chosen', clock);
  txt('sub', state?.eventCount
    ? '10 s per click · ' + (state.eventIndex + 1).toLocaleString('en-AU') + ' / ' +
      state.eventCount.toLocaleString('en-AU') + (dayQueue.length ? ' · ' + dayQueue.length + ' queued' : '')
    : name(sel.station) + ' · ' + pf(sel.platform));
  txt('slotLabel', clock);
  const slider = $('dayRange');
  const [h, m] = clock.split(':').map(Number);
  slider.value = state?.quarter === quarter ? h * 60 + m : quarter;
  slider.setAttribute('aria-valuetext', hhmm(+slider.value));
  txt('hint', 'Turn to move 10 seconds per click. Drag to seek by minute. Press to exit.');
  txt('action', 'Exit day view');
  $('left').disabled = $('right').disabled = state?.eventCount === 0;
  display();
  draw();
}
on('dayButton', dayMode);
$('dayRange').oninput = () => setQuarter(+$('dayRange').value);
$('knob').oncontextmenu = (e) => e.preventDefault();
