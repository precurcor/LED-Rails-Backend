// Exact loop-free paths on the printed station graph. A state is an arrival port,
// including unlit bypasses. The suffix counts allow random access even when
// multiplying independent switch choices would create billions of paths.
class RailPaths {
  constructor(net) {
    this.net = net;
    this.adj = new Map(Object.keys(net.stations).map((k) => [k, new Map()]));
    const seen = new Set();
    const insert = (a, b, p, q, from, to, ids, xy, steps, mm) => {
      const code = [a, b, p, q, JSON.stringify(steps)].join('/');
      if (seen.has(code)) return;
      seen.add(code);
      const ends = steps.map(([z]) => {
        const s = net.railSides[Math.abs(z) - 1];
        return z > 0 ? s : [s[1], s[0]];
      });
      const turns = ends.filter((v, j) => j > 0 && v[0] === ends[j - 1][1]).length;
      const arc = {
        a,
        b,
        p,
        q,
        from,
        to,
        ids,
        xy,
        steps,
        mm,
        turns,
        entry: ends[0][0],
        exit: ends.at(-1)[1],
      };
      const dest = this.adj.get(a);
      if (!dest.has(b)) dest.set(b, []);
      dest.get(b).push(arc);
      return arc;
    };
    const link = (a, b, p, q, from, to, ids, xy, steps, mm) => {
      const direct = insert(a, b, p, q, from, to, ids, xy, steps, mm);
      if (!direct) return;
      const rev = insert(
        b,
        a,
        q,
        p,
        to,
        from,
        ids.slice().reverse(),
        xy.slice().reverse(),
        steps
          .slice()
          .reverse()
          .map(([i, l]) => [-i, l]),
        mm,
      );
      if (!rev) throw Error('Asymmetric printed track');
      direct.rev = rev;
      rev.rev = direct;
    };
    for (const g of Object.values(net.legs))
      for (const w of g.walks) {
        const [p, q] = w.ports,
          [a, b] = w.ends;
        // Carlsruhe has two through lights, but no passenger timetable call.
        // Split the WNO–KYN leg at the actual port so both are inspectable.
        if (g.a === 'WNO' && g.b === 'KYN') {
          const j = w.ids.findIndex((i) => net.stations.CARLSRUHE.leds.includes(i));
          if (j < 1 || w.steps.length !== 3) throw Error('Check the Carlsruhe junction');
          const lamp = w.ids[j],
            [x, y] = net.leds[lamp],
            lane = net.leds[lamp][6];
          const z = w.xy.findIndex(([u, v]) => Math.hypot(u - x, v - y) < 0.002);
          if (z < 0) throw Error('Missing Carlsruhe position');
          link(
            g.a,
            'CARLSRUHE',
            p,
            lane,
            a,
            lamp,
            w.ids.slice(0, j + 1),
            w.xy.slice(0, z + 1),
            w.steps.slice(0, 1),
            w.mm * w.t[j],
          );
          link(
            'CARLSRUHE',
            g.b,
            lane,
            q,
            lamp,
            b,
            w.ids.slice(j),
            w.xy.slice(z),
            w.steps.slice(1),
            w.mm * (1 - w.t[j]),
          );
        } else link(g.a, g.b, p, q, a, b, w.ids, w.xy, w.steps, w.mm);
      }
    this.cache = new Map();
  }
  corridors(a, b) {
    const key = a + '>' + b;
    if (this.cache.has(key)) return this.cache.get(key);
    const seen = new Set([a]),
      seq = [a],
      out = [];
    const visit = (k) => {
      if (k === b) {
        out.push(seq.slice());
        return;
      }
      for (const to of this.adj.get(k).keys())
        if (!seen.has(to)) {
          seen.add(to);
          seq.push(to);
          visit(to);
          seq.pop();
          seen.delete(to);
        }
    };
    if (a !== b) visit(a);
    if (this.cache.size > 24) this.cache.delete(this.cache.keys().next().value);
    this.cache.set(key, out);
    return out;
  }
  // Only visible station lamps can be used for a transfer. Never transfer
  // between tracks at an unlit pass-through port or within a junction.
  solve(seq, from, to, access = false) {
    let next = null;
    for (let j = seq.length - 2; j >= 0; j--) {
      const edges = this.adj.get(seq[j]).get(seq[j + 1]),
        group = [];
      for (const a of edges) {
        if (j === 0 && a.from !== from && (!access || a.from === null || seq[0] === 'CARLSRUHE'))
          continue;
        const startCost = Number(j === 0 && a.from !== from);
        if (next === null) {
          if (a.to === to || (access && a.to !== null && a.b !== 'CARLSRUHE'))
            group.push({
              a,
              cost: startCost + Number(a.to !== to),
              n: 1n,
              access: startCost + Number(a.to !== to),
              turns: a.turns,
              mm: a.mm,
              children: [],
            });
          continue;
        }
        const compatible = [];
        let cost = Infinity;
        for (const row of next) {
          const change = row.a.p !== a.q;
          if (change && (a.to === null || row.a.from === null || seq[j + 1] === 'CARLSRUHE'))
            continue;
          const c = row.cost + (change ? 1 : 0);
          if (c > cost) continue;
          if (c < cost) {
            cost = c;
            compatible.length = 0;
          }
          compatible.push(row);
        }
        if (!compatible.length) continue;
        const turn = (r) => r.turns + Number(a.q === r.a.p && a.exit === r.a.entry);
        compatible.sort((x, y) => x.access - y.access || turn(x) - turn(y) || x.mm - y.mm);
        group.push({
          a,
          cost: cost + startCost,
          n: compatible.reduce((n, r) => n + r.n, 0n),
          access: startCost + compatible[0].access,
          turns: a.turns + turn(compatible[0]),
          mm: a.mm + compatible[0].mm,
          children: compatible,
        });
      }
      if (!group.length) return null;
      next = group;
    }
    if (!next) return null;
    const cost = Math.min(...next.map((r) => r.cost));
    const rows = next
      .filter((r) => r.cost === cost)
      .sort((x, y) => x.access - y.access || x.turns - y.turns || x.mm - y.mm);
    return {
      seq,
      from,
      to,
      rows,
      cost,
      access: rows[0].access,
      n: rows.reduce((n, r) => n + r.n, 0n),
      turns: rows[0].turns,
      mm: rows[0].mm,
    };
  }
  search(a, b, from, to) {
    if (
      a === b ||
      !this.net.stations[a]?.leds.includes(from) ||
      !this.net.stations[b]?.leds.includes(to)
    )
      return [];
    const seqs = this.corridors(a, b);
    // Minimise transfers independently for each station sequence, including
    // endpoints. Break ties in favour of leaving and arriving at the exact ports.
    const found = seqs.map((seq) => this.solve(seq, from, to, true)).filter(Boolean);
    return found.sort(
      (x, y) =>
        x.cost - y.cost ||
        x.access - y.access ||
        x.turns - y.turns ||
        x.mm - y.mm ||
        x.seq.length - y.seq.length,
    );
  }
  static pick(route, rank = 0n) {
    if (rank < 0n || rank >= route.n) throw RangeError('Track number out of range');
    const arcs = [],
      choices = [];
    let group = route.rows,
      base = 0n;
    while (group.length) {
      const offset = base;
      let i = 0;
      while (rank >= base + group[i].n) {
        base += group[i].n;
        i++;
      }
      const row = group[i];
      if (group.length > 1) choices.push({ base: offset, group, pick: i });
      arcs.push(row.a);
      group = row.children;
    }
    const ids = [],
      xy = [],
      transfers = [],
      turns = [],
      markers = [],
      stationSteps = [];
    function append(id, k) {
      if (ids.at(-1) !== id) ids.push(id);
      markers[ids.length - 1] = k;
    }
    if (route.from !== arcs[0].from) {
      append(route.from, 0);
      transfers.push({ at: arcs[0].a, before: route.from, after: arcs[0].from, step: 1 });
      ids.push(null);
      markers.push(arcs[0].a);
    }
    for (let j = 0; j < arcs.length; j++) {
      const a = arcs[j],
        prior = arcs[j - 1];
      if (prior && prior.q !== a.p) {
        transfers.push({ at: a.a, before: prior.to, after: a.from, step: ids.length });
        ids.push(null);
        markers.push(a.a);
        xy.push(null);
      } else if (prior && prior.exit === a.entry) turns.push(a.a);
      const at = ids.length - (prior && prior.q === a.p && a.from !== null ? 1 : 0);
      stationSteps.push({ k: a.a, step: j === 0 ? 0 : at, lit: a.from !== null });
      for (const id of a.ids) append(id, j);
      xy.push(...a.xy);
    }
    stationSteps.push({ k: arcs.at(-1).b, step: ids.length - 1, lit: true });
    if (route.to !== arcs.at(-1).to) {
      transfers.push({
        at: arcs.at(-1).b,
        before: arcs.at(-1).to,
        after: route.to,
        step: ids.length,
      });
      ids.push(null);
      markers.push(arcs.at(-1).b);
      append(route.to, arcs.length - 1);
      stationSteps.at(-1).step = ids.length - 1;
    }
    return {
      arcs,
      ids,
      xy,
      markers,
      stationSteps,
      choices,
      transfers,
      turns,
      internal: arcs.reduce((t, a) => t + a.turns, 0),
      rank,
    };
  }
  static reverseRank(route, arcs) {
    let group = route.rows,
      n = 0n;
    for (let j = arcs.length - 1; j >= 0; j--) {
      const idx = group.findIndex((r) => r.a === arcs[j].rev);
      if (idx < 0) throw Error('The reverse switch sequence is unavailable');
      for (let i = 0; i < idx; i++) n += group[i].n;
      group = group[idx].children;
    }
    return n;
  }
}
