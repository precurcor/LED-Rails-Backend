#pragma once
#include "Catalog.h"
namespace ui {
enum Step : uint8_t { Board, Line, Station, Platform };
struct Selection {
  uint8_t l = 0, s = 0, p = 0;
  const maps::Route &route() const { return maps::routes[l]; }
  const maps::Stop &stop() const { return maps::stops[route().stops[s]]; }
  bool assigned() const { return !p || stop().pfLed[p] != 65535; }
  bool scheduled() const { return !p || (stop().booked & (1u << p)); }
  bool shared() const {
    if (!p || !assigned())
      return false;
    for (int i = 1; i < stop().np; i++)
      if (i != p && stop().pfLed[i] == stop().pfLed[p])
        return true;
    return false;
  }
  uint8_t firstPlatform() const {
    for (uint8_t a = 1; a < stop().np; a++)
      if ((stop().booked & (1u << a)) && stop().pfLed[a] != 65535)
        return a;
    return stop().np > 1 ? 1 : 0;
  }
  unsigned litCount(bool platform) const {
    return platform && p ? unsigned(assigned()) : stop().n;
  }
  uint16_t litIndex(bool platform, unsigned j) const {
    return platform && p ? stop().pfLed[p] : stop().indices[j];
  }
  const char *pf() const { return stop().platforms[p]; }
  bool valid() const {
    return l < maps::routeCount && s < route().n && p < stop().np;
  }
  bool equal(Selection o) const { return l == o.l && s == o.s && p == o.p; }
};
struct Picker {
  Step step = Board;
  // The wire parameter "quarter" identifies a minute-of-day anchor.
  // "event" counts signed 10-second detents from this fixed anchor.
  static constexpr int stepSeconds = 10;
  static constexpr int32_t eventLimit = 2000000;
  int16_t quarter = -1;
  int32_t event = 0;
  static int previewSeconds(int anchor, int32_t turns) {
    constexpr int day = 24 * 60 * 60;
    // Reduce first so even a large negative offset wraps within the same day.
    int t = anchor * 60 + int(turns % (day / stepSeconds)) * stepSeconds;
    return (t + day) % day;
  }
  static int fromClock(const char *c) {
    if (!c || !c[0] || !c[1] || c[2] != ':' || !c[3] || !c[4])
      return 510;
    for (int j = 0; j < 5; j++)
      if (j != 2 && (c[j] < '0' || c[j] > '9'))
        return 510;
    int h = 10 * (c[0] - '0') + c[1] - '0', m = 10 * (c[3] - '0') + c[4] - '0';
    return h < 24 && m < 60 ? 60 * h + m : 510;
  }
  void hold(const char *clock) {
    if (step == Board && quarter < 0) {
      quarter = fromClock(clock);
      event = 0;
    } else
      cancel();
  }
  Selection chosen = {0, uint8_t(maps::routes[0].n - 1), 0}, cursor{};
  const Selection &visible() const { return step == Board ? chosen : cursor; }
  void cancel() {
    step = Board;
    quarter = -1;
    event = 0;
  }
  bool press() {
    if (quarter >= 0) {
      cancel();
      return false;
    }
    switch (step) {
    case Board:
      cursor = {};
      step = Line;
      break;
    case Line:
      cursor.s = 0;
      step = Station;
      break;
    case Station:
      cursor.p = cursor.l == chosen.l && cursor.s == chosen.s && chosen.p
                     ? chosen.p
                     : cursor.firstPlatform();
      step = Platform;
      break;
    case Platform:
      chosen = cursor;
      step = Board;
      return true;
    }
    return false;
  }
  static uint16_t cycle(int a, int d, int n) { return ((a + d) % n + n) % n; }
  void rotate(int delta) {
    if (quarter >= 0) {
      int64_t next = int64_t(event) + delta;
      event = next > eventLimit ? eventLimit
              : next < -eventLimit ? -eventLimit : int32_t(next);
      return;
    }
    if (step == Line) {
      cursor.l = cycle(cursor.l, delta, maps::routeCount);
      cursor.s = cursor.p = 0;
    } else if (step == Station) {
      int index = int(cursor.s) + delta;
      cursor.s = index < 0                   ? 0
                 : index >= cursor.route().n ? cursor.route().n - 1
                                             : index;
      cursor.p = 0;
    } else if (step == Platform)
      cursor.p = cycle(cursor.p, delta, cursor.stop().np);
  }
};
struct Quadrature {
  int previous = -1, ticks = 0;
  int read(int ab, int perClick = 2) {
    static const int8_t moves[] = {0, 1, -1, 0,  -1, 0,  0, 1,
                                   1, 0, 0,  -1, 0,  -1, 1, 0};
    if (previous < 0 || (ab ^ previous) == 3)
      ticks = 0;
    else
      ticks += moves[previous * 4 + ab];
    previous = ab;
    if (ticks >= perClick || ticks <= -perClick) {
      int dir = ticks > 0 ? 1 : -1;
      ticks = 0;
      return dir;
    }
    return 0;
  }
};
struct Button {
  uint32_t since = 0, down = 0;
  bool raw = false, stable = false, held = false;
  int event(bool input, uint32_t now) {
    if (input != raw) {
      raw = input;
      since = now;
    }
    if (stable != raw && now - since >= 24) {
      stable = raw;
      if (stable) {
        held = false;
        down = now;
      } else if (!held)
        return 1;
    }
    if (stable && !held && now - down >= 900) {
      held = true;
      return 2;
    }
    return 0;
  }
};
} // namespace ui
