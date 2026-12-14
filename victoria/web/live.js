// The file preview has no server. Only the local Studio origin may take a key.
const localStudio =
  served && location.protocol === 'http:' && ['127.0.0.1', 'localhost'].includes(location.hostname);
let healthSeq = 0,
  healthTimer = null,
  loadedEdits = false,
  changing = false,
  mode = 'timetable';
function showAlerts() {
  const items = state?.alerts || [];
  $('alerts').hidden = quarter >= 0 || mode !== 'live' || !items.length;
  txt('alerts', items.join(' · '));
}
// Selection is local to this window. Health reports every subscribed feed,
// while these counts describe only the trips used to draw the current scene.
const strategyHints = {
  combined: 'Use matched GPS first, then trip updates, then the timetable.',
  positions: 'Use matched GPS and the timetable. Ignore trip updates.',
  updates: 'Estimate progress from updated stop times and the timetable. Ignore GPS.',
};
function sourceCounts(data) {
  const stats = Object.values(data?.matching || {});
  const total = (k) => stats.reduce((n, v) => n + (v[k] || 0), 0);
  return {
    gps: total('gps') + total('heldGPS'),
    updates: total('adjusted'),
    schedule: total('schedule'),
    held: total('held'),
    rejected: total('rejected'),
  };
}
function sourceSummary(data) {
  const { gps, updates, schedule } = sourceCounts(data);
  if (gps && updates) return 'GPS + trip updates';
  if (gps) return schedule ? 'GPS + timetable' : 'GPS positions';
  if (updates) return schedule ? 'Updates + timetable' : 'Trip updates';
  return 'Timetable estimates';
}
function renderSourceCounts() {
  const selected = $('strategy').value;
  txt('strategyHint', strategyHints[selected]);
  if (mode !== 'live' || quarter >= 0 || !state || state.strategy !== selected) {
    txt('sourceCounts', '');
    return;
  }
  const { gps, updates, schedule, held, rejected } = sourceCounts(state);
  const labels = [];
  if (selected !== 'updates') labels.push(gps + ' GPS');
  if (selected !== 'positions') labels.push(updates + ' updated');
  labels.push(schedule + ' scheduled');
  if (held) labels.push(held + ' held');
  if (rejected) labels.push(rejected + ' rejected');
  txt('sourceCounts', labels.join(' · '));
}
function renderFeeds(h) {
  mode = h.mode;
  const live = mode === 'live';
  active('live', live);
  active('timetable', !live);
  $('feedDetails').hidden = !live;
  $('strategyPanel').hidden = !live;
  renderSourceCounts();
  if (!live) {
    txt(
      'sourceNote',
      served
        ? 'Scheduled positions · Melbourne local time'
        : 'Offline replay · ' + demo.date + ' at ' + demo.clock,
    );
    $('feedRows').replaceChildren();
    showAlerts();
    return;
  }
  const feeds = h.feeds,
    ok = feeds.filter((f) => f.status === 'ok').length,
    waiting = h.pending || feeds.some((f) => f.status === 'waiting'),
    denied = feeds.filter((f) => ['401', '403', '407'].includes(String(f.status))).length,
    retry = h.keyConfigured && h.wait && !h.pending ? ' Next check in ' + h.wait + ' s.' : '';
  txt('healthTitle', ok + ' of ' + feeds.length + ' feeds current · details');
  let note = 'Connected to Transport Victoria.';
  if (waiting) note = 'Checking Transport Victoria…' + retry;
  else if (denied === feeds.length && denied) {
    note = 'Access denied on all feeds. Check the details below.' + retry;
  } else if (denied) note = 'Access denied on some feeds. See details below.' + retry;
  else if (ok < feeds.length) note = 'Some feeds are unavailable. See details below.' + retry;
  txt('sourceNote', note);
  $('feedRows').replaceChildren(
    ...feeds.map((f) => {
      const row = document.createElement('div'),
        label = document.createElement('span'),
        value = document.createElement('strong');
      label.textContent =
        (f.mode === 'metro' ? 'Metro' : 'V/Line') +
        ' ' +
        {
          'vehicle-positions': 'positions',
          'trip-updates': 'trip updates',
          'service-alerts': 'alerts',
        }[f.kind];
      const parts = [];
      if (f.status !== 'ok') {
        value.className = 'bad';
        parts.push(f.status, f.detail);
        if (f.retryIn && !h.pending) parts.push('retry in ' + f.retryIn + ' s');
      }
      if (f.status === 'ok' || f.usable) {
        parts.push(f.count + (f.count === 1 ? ' record' : ' records'));
        if (f.held) parts.push(f.held + ' held');
        parts.push(f.age + ' s old');
      }
      value.textContent = parts.filter(Boolean).join(' · ');
      row.append(label, value);
      return row;
    }),
  );
  const failed = !waiting && ok < feeds.length;
  if (failed && !$('feedDetails').hasAttribute('data-warning')) $('feedDetails').open = true;
  $('feedDetails').toggleAttribute('data-warning', failed);
  showAlerts();
}
async function refreshFeeds() {
  if (!localStudio || changing) return;
  clearTimeout(healthTimer);
  const id = ++healthSeq,
    previous = mode;
  let delay = 10000;
  try {
    const res = await fetch('/api/health', {
      cache: 'no-store',
      signal: AbortSignal.timeout(4500),
    });
    const h = await res.json();
    if (id !== healthSeq) return;
    if (!res.ok || h.catalog !== net.catalog) throw Error();
    if (!loadedEdits && !dirty && validate(h.overrides)) {
      changes = h.overrides;
      loadedEdits = true;
      if (edit) setEditor(stationMode);
    }
    renderFeeds(h);
    if (h.pending || h.feeds.some((f) => f.status === 'waiting')) delay = 1400;
    if (
      previous !== mode ||
      (mode === 'live' &&
        h.feeds.some((f) => f.status === 'ok') &&
        !h.pending &&
        $('connection').textContent === 'Timetable estimates')
    )
      poll();
  } catch {
    if (id === healthSeq) {
      txt('sourceNote', 'Local server unavailable. Restart Start-Tracker.cmd.');
      $('feedDetails').hidden = true;
    }
  }
  if (id === healthSeq) healthTimer = setTimeout(refreshFeeds, delay);
}
async function changeSource(next) {
  if (changing) return;
  if (!localStudio) {
    if (next === 'live')
      window.open('http://127.0.0.1:8765/?live=1', '_blank', 'noopener,noreferrer');
    else renderFeeds({ mode: 'timetable' });
    $('connect').close();
    return;
  }
  let secret = next === 'live' ? $('apiKey').value.trim() : '';
  $('apiKey').value = '';
  if (next === 'live' && (secret.length < 12 || secret.length > 256 || !/^[!-~]+$/.test(secret))) {
    txt('connectError', 'Enter the subscription key from Transport Victoria.');
    $('apiKey').focus();
    return;
  }
  changing = true;
  clearTimeout(healthTimer);
  healthSeq++;
  seq++;
  for (const i of ['live', 'timetable', 'connectNow']) $(i).disabled = true;
  try {
    const request = fetch('/api/source', {
      method: 'POST',
      mode: 'same-origin',
      redirect: 'error',
      cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-Tracker': 'R10' },
      body: JSON.stringify({ mode: next, key: secret }),
      signal: AbortSignal.timeout(5000),
    });
    secret = '';
    const res = await request;
    if (!res.ok) throw Error();
    const h = await res.json();
    if (quarter < 0) state = null;
    renderFeeds(h);
    $('connect').close();
    $('feedDetails').open = next === 'live';
    if (quarter < 0) txt('connection', 'Refreshing');
    poll();
  } catch {
    txt(
      $('connect').open ? 'connectError' : 'sourceNote',
      'Cannot switch data source. Check the local Studio server.',
    );
  } finally {
    secret = '';
    changing = false;
    for (const i of ['live', 'timetable', 'connectNow']) $(i).disabled = false;
    healthTimer = setTimeout(refreshFeeds, 800);
  }
}
function initialiseSource() {
  renderFeeds({ mode: 'timetable' });
  $('fileHelp').hidden = localStudio;
  $('keyEntry').hidden = !localStudio;
  if (!localStudio) txt('connectNow', 'Open local Studio');
  $('strategy').onchange = () => {
    if (!localStudio || mode !== 'live' || quarter >= 0) return;
    // Keep the prior scene until the backend acknowledges this selection.
    renderSourceCounts();
    txt('connection', 'Refreshing');
    poll();
  };
  on('live', () => {
    txt('connectError', '');
    $('apiKey').value = '';
    $('connect').showModal();
    if (localStudio) $('apiKey').focus();
  });
  on('timetable', () => changeSource('timetable'));
  on('connectNow', () => changeSource('live'));
  $('connect').onclose = () => {
    $('apiKey').value = '';
  };
  on('dismiss', () => $('connect').close());
  $('apiKey').onkeydown = (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      changeSource('live');
    }
  };
  if (localStudio) {
    refreshFeeds();
    if (new URLSearchParams(location.search).get('live') === '1') $('live').click();
  }
}
