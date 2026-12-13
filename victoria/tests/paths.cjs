// Node 18+, no dependencies. Exercise the real built map and production path solver.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const root = __dirname + '/../';
const html = fs.readFileSync(root + 'Victorian-Tracker-Studio.html', 'utf8');
const net = JSON.parse(html.split('const net=')[1].split(';const demo=')[0]);
const Paths = Function(fs.readFileSync(root + 'web/paths.js', 'utf8') + '\nreturn RailPaths')();
const engine = new Paths(net),
  st = net.stations,
  lamps = new Set(),
  covered = new Set();
const lamp = (k, p) => st[k].platformLED[p] ?? st[k].leds[0];
const arcsOf = (k) => Array.from(engine.adj.get(k).values()).flat();
let sections = 0,
  arcs = 0,
  directPairs = 0,
  samples = 0;
function checkTrip(route, rank) {
  const { arcs, ids, markers, transfers, stationSteps } = Paths.pick(route, rank);
  assert.equal(ids[0], route.from);
  assert.equal(ids.at(-1), route.to);
  assert.equal(new Set(route.seq).size, route.seq.length);
  assert.equal(route.cost, transfers.length);
  assert.equal(ids.filter((i) => i === null).length, transfers.length);
  assert.equal(markers.length, ids.length);
  assert.equal(stationSteps.length, route.seq.length);
  for (const { step, k, lit } of stationSteps) {
    assert.ok(step >= 0 && step < ids.length);
    if (lit) assert(st[k].leds.includes(ids[step]), 'Incorrect station marker ' + k);
  }
  for (const { step, before, after, at } of transfers) {
    assert.deepEqual(ids.slice(step - 1, step + 2), [before, null, after]);
    assert.notEqual(at, 'CARLSRUHE');
    assert(st[at].leds.includes(before) && st[at].leds.includes(after));
  }
  for (let j = 1; j < arcs.length; j++) {
    const a = arcs[j - 1],
      b = arcs[j];
    assert.equal(a.b, b.a);
    if (a.q === b.p) assert.equal(a.to, b.from);
    else assert(transfers.some((t) => t.at === b.a));
  }
  samples++;
  return { arcs, ids };
}
for (const [a, destinations] of engine.adj) {
  assert(st[a].leds.length < 31);
  for (const [b, hops] of destinations) {
    sections++;
    for (const hop of hops) {
      arcs++;
      const rev = hop.rev;
      assert.equal(rev.rev, hop);
      assert.equal(hop.a, a);
      assert.equal(hop.b, b);
      assert.equal(hop.p, rev.q);
      assert.equal(hop.to, rev.from);
      assert.deepEqual(hop.ids, rev.ids.slice().reverse());
      assert.deepEqual(hop.xy, rev.xy.slice().reverse());
      assert.deepEqual(
        hop.steps,
        rev.steps
          .slice()
          .reverse()
          .map(([i, j]) => [-i, j]),
      );
      if (hop.from !== null) {
        lamps.add(hop.from);
        assert.equal(hop.ids[0], hop.from);
        assert(st[a].leds.includes(hop.from));
      }
      hop.ids.forEach((i) => covered.add(i));
    }
    for (const u of st[a].leds)
      for (const v of st[b].leds) {
        directPairs++;
        const expected = hops.filter((h) => h.from === u && h.to === v);
        const route = engine.solve([a, b], u, v);
        assert.equal(route?.n ?? 0n, BigInt(expected.length));
        if (route) {
          const unique = new Set();
          for (let n = 0n; n < route.n; n++) unique.add(checkTrip(route, n).arcs[0]);
          assert.deepEqual(unique, new Set(expected));
        }
      }
  }
}
assert.equal(engine.adj.size, 322);
assert.equal(lamps.size, 697);
assert.equal(covered.size, 2569);
assert.equal(arcs, 2394);
assert.equal(sections, 656);
console.log(
  'All',
  lamps.size,
  'endpoint LEDs,',
  sections / 2,
  'sections,',
  arcs,
  'directed arcs,',
  directPairs,
  'neighbouring endpoint pairs',
);
// Independent forward reachability sweep. Each bit represents one origin lamp.
// Only pass between ports via an identical lane or a visible platform change.
// Enumerate simple station paths once per origin, not all switch permutations.
const keys = Object.keys(st);
const index = new Map(keys.map((k, i) => [k, i]));
const rows = keys.map((k) => {
  const lights = st[k].leds,
    ports = [...new Set(arcsOf(k).map((a) => a.p))];
  const mapped = ports.map((p) => lights.indexOf(arcsOf(k).find((a) => a.p === p).from));
  return {
    ports,
    lights,
    mapped,
    mask: (1 << lights.length) - 1,
    transfer: k !== 'CARLSRUHE',
    next: [],
  };
});
for (const [k, dests] of engine.adj)
  for (const [b, hops] of dests) {
    const r = rows[index.get(k)],
      s = rows[index.get(b)];
    r.next.push([
      index.get(b),
      [...new Set(hops.map((a) => r.ports.indexOf(a.p) * 32 + s.ports.indexOf(a.q)))],
    ]);
  }
const bits = (n) => {
  let r = 0;
  while (n) {
    n &= n - 1;
    r++;
  }
  return r;
};
const seen = new Uint8Array(rows.length);
function sweep(changes) {
  let available = 0,
    missing = 0;
  const stack = rows.map(() => new Int32Array(32));
  for (let home = 0; home < rows.length; home++) {
    const start = rows[home];
    const reached = rows.map((r) => new Int32Array(r.lights.length));
    const seed = stack[0];
    seed.fill(0);
    start.mapped.forEach((i, p) => {
      if (i >= 0) seed[p] = 1 << i;
    });
    function visit(k, depth) {
      seen[k] = 1;
      const r = rows[k],
        here = stack[depth],
        out = reached[k];
      let shared = 0;
      if (changes && r.transfer)
        for (let p = 0; p < r.mapped.length; p++) if (r.mapped[p] >= 0) shared |= here[p];
      for (let p = 0; p < r.mapped.length; p++) {
        const i = r.mapped[p];
        if (i >= 0) {
          here[p] |= shared;
          out[i] |= here[p];
        }
      }
      for (const [to, hops] of r.next)
        if (!seen[to]) {
          const next = stack[depth + 1];
          next.fill(0);
          let any = 0;
          for (const code of hops) {
            const u = here[code >> 5];
            next[code & 31] |= u;
            any |= u;
          }
          if (any) visit(to, depth + 1);
        }
      seen[k] = 0;
    }
    visit(home, 0);
    for (let dest = 0; dest < rows.length; dest++)
      if (home !== dest)
        for (const ok of reached[dest]) {
          available += bits(ok);
          missing += bits(start.mask & ~ok);
        }
  }
  console.log(
    changes ? 'Allowing marked changes' : 'Continuous rail only',
    available,
    'of',
    available + missing,
    'ordered inter-station LED pairs',
  );
  return { available, missing };
}
const continuous = sweep(false),
  allowed = sweep(true);
assert.equal(allowed.missing, 0);
assert(continuous.missing > 0);
function search(a, b, p, q) {
  return engine.search(a, b, lamp(a, p), lamp(b, q));
}
const short = search('FSS', 'SSS', 1, 9)[0];
assert.equal(short.n, 2n);
assert.deepEqual(Paths.pick(short).ids, [2506, 2420, 2421, 2422, 2428, 2445]);
assert.throws(() => Paths.pick(short, short.n), RangeError);
assert.deepEqual(Paths.pick(search('ERM', 'BLY', 2, 4)[0]).ids, [25, 29, 33, 37, 41]);
assert.equal(search('ERM', 'BLY', 1, 4)[0].cost, 1);
assert.equal(search('FSS', 'FSS', 1, 2).length, 0);
assert(search('BDE', 'WBL')[0].n > 1000000n);
for (const [a, b, p, q] of [
  ['FSS', 'SSS', 1, 9],
  ['ERM', 'BLY', 1, 4],
  ['ERM', 'BLY', 2, 4],
  ['LIL', 'BEG'],
  ['BDE', 'WBL'],
  ['HBE', 'WBL'],
  ['ABY', 'CARLSRUHE'],
  ['MDD', 'HBE'],
  ['RCE', 'ABY'],
  ['ECH', 'SWL'],
  ['SNH', 'UFD'],
  ['FSS', 'SSS', 13, 12],
  ['CBE', 'LIL'],
]) {
  const forward = search(a, b, p, q),
    rev = search(b, a, q, p);
  assert(forward.length > 0);
  assert.equal(forward.length, rev.length);
  for (const r of forward) {
    const other = rev.find((row) => row.seq.join() === r.seq.slice().reverse().join());
    assert(other);
    assert.equal(other.n, r.n);
    assert.equal(other.cost, r.cost);
    for (const n of new Set([0n, r.n / 2n, r.n - 1n])) {
      const pick = checkTrip(r, n),
        back = checkTrip(other, Paths.reverseRank(other, pick.arcs));
      assert.deepEqual(back.ids, pick.ids.slice().reverse());
    }
  }
}
console.log('PASS', samples, 'selected track options, including reversal and transfer tests');
