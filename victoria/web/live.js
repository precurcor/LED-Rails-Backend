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
function renderFeeds(h) {
  mode = h.mode;
  const live = mode === 'live';
  active('live', live);
  active('timetable', !live);
  $('feedDetails').hidden = !live;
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
    waiting = feeds.some((f) => f.status === 'waiting'),
    auth = feeds.some((f) => ['401', '403'].includes(f.status));
  txt('healthTitle', ok + ' of ' + feeds.length + ' feeds current · details');
  txt(
    'sourceNote',
    auth
      ? 'Key rejected on one or more feeds. Check the subscription.'
      : waiting
        ? 'Checking Transport Victoria…' +
          (!h.pending && h.wait ? ' Next check in ' + h.wait + ' s.' : '')
        : ok === feeds.length
          ? 'Live feeds connected. Unmatched data may use estimates.'
          : 'Some feeds are unavailable. Check feed details below.',
  );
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
      value.textContent =
        f.status === 'ok'
          ? f.count + (f.count === 1 ? ' record · ' : ' records · ') + f.age + ' s old'
          : f.status;
      if (f.status !== 'ok') value.className = 'bad';
      row.append(label, value);
      return row;
    }),
  );
  if (!waiting && ok < feeds.length) $('feedDetails').open = true;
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
    state = null;
    renderFeeds(h);
    $('connect').close();
    $('feedDetails').open = next === 'live';
    txt('connection', 'Refreshing');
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
