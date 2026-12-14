#include "Pid.h"
#include "TrackerFrameGuard.h"
#include "hardware-pins.h"
#include <cassert>
#include <cstdio>
using namespace ui;
static tracker8::RGB pixels[tracker8::N];
static tracker8::FrameGuard guard;
static pid::Screen panel;
void testCatalog() {
  int offset = 0;
  for (int k = 0; k < 8; k++)
    for (int i = 0; i < R07_LED_COUNTS[k]; i++)
      assert(((tracker8::cellAndBank[offset++] & 1) + 1) ==
             R07_LED_POWER_BANKS[k]);
  assert(offset == 2573);
  assert(maps::routeCount == 21);
  for (auto &r : maps::routes) {
    assert(r.nw > r.n);
    for (int j = 0; j < r.nw; j++)
      assert(r.walk[j] < 2573);
    memset(pixels, 0, sizeof pixels);
    for (int i = 0; i < r.count; i++) {
      auto index = r.paint[i];
      assert(index < 2573);
      pixels[index] = {r.r, r.g, r.b};
    }
    auto report = guard.limit(pixels);
    assert(report.status == tracker8::unchanged);
    for (int j = 0; j < r.n; j++) {
      auto &s = maps::stops[r.stops[j]];
      bool any = false;
      for (unsigned a = 0; a < s.n; a++) {
        auto p = pixels[s.indices[a]];
        any |= p.r + p.g + p.b > 0;
      }
      assert(any);
      for (unsigned k = 0; k < s.np; k++) {
        Selection sel{uint8_t(&r - maps::routes), uint8_t(j), uint8_t(k)};
        assert(sel.valid());
        assert(sel.litCount(false) == s.n);
        assert(sel.litCount(true) == (k ? (s.pfLed[k] == 65535 ? 0 : 1) : s.n));
        assert(sel.assigned());
        if (!strcmp(s.code, "SSS") && k && k <= 8)
          assert(sel.shared() && sel.litIndex(true, 0) == s.pfLed[8]);
        if (!strcmp(s.code, "BBH") && k && k <= 2)
          assert(sel.shared() && sel.litIndex(true, 0) == s.pfLed[2]);
        if (!strcmp(s.code, "FKN") && k) {
          const unsigned frankston[] = {0,1058,1060,1059};
          assert(k <= 3 && !sel.shared() && sel.litIndex(true, 0) == frankston[k]);
        }
        if (!strcmp(s.code, "SSS"))
          assert(sel.firstPlatform() == 9);
        if (!strcmp(s.code, "RWD") && k)
          assert(sel.litIndex(true, 0) == 335 + k);
        if (!strcmp(s.code, "FSS") && k >= 10)
          assert(sel.shared());
        for (unsigned a = 0; a < sel.litCount(true); a++) {
          auto px = sel.litIndex(true, a);
          bool found = false;
          for (unsigned b = 0; b < s.n; b++)
            found |= s.indices[b] == px;
          assert(found && px < 2573 &&
                 (k ? px == s.pfLed[k] : px == s.indices[a]));
        }
      }
    }
  }
}
int main(int argc, char **argv) {
  testCatalog();
  const char *ordered[] = {"LIL", "BEG", "ALM", "GWY", "BDE", "CBE", "STY",
                           "SHM", "WIL", "WER", "WBL", "ART", "MBY", "SWL",
                           "ECH", "RCE", "SNH", "ABY", "UFD", "MDD", "HBE"};
  Picker dial;
  dial.press();
  for (auto code : ordered) {
    assert(!strcmp(dial.cursor.route().code, code));
    dial.rotate(1);
  }
  assert(dial.cursor.l == 0);
  dial.hold("08:37");
  assert(dial.step == Board && dial.quarter == -1);
  dial.hold("08:37");
  assert(dial.quarter == 517);
  assert(!dial.event);
  for (int q = 1; q <= 8640; q++) {
    dial.rotate(1);
    assert(dial.quarter == 517 && dial.event == q);
    assert(Picker::previewSeconds(dial.quarter, dial.event) ==
           (517 * 60 + q * 10) % 86400);
  }
  for (int q = 8639; q >= -8640; q--) {
    dial.rotate(-1);
    assert(dial.quarter == 517 && dial.event == q);
    assert(Picker::previewSeconds(dial.quarter, dial.event) ==
           (86400 + 517 * 60 + q * 10) % 86400);
  }
  // Check the whole signed cursor range, including the numerator near zero.
  int seconds = (86400 - (10 * Picker::eventLimit) % 86400) % 86400;
  for (int t = -Picker::eventLimit; t <= Picker::eventLimit; t++) {
    assert(Picker::previewSeconds(0, t) == seconds);
    seconds = (seconds + 10) % 86400;
  }
  dial.rotate(INT32_MIN);
  assert(dial.event == -Picker::eventLimit);
  dial.rotate(INT32_MAX);
  assert(dial.event == Picker::eventLimit);
  assert(!dial.press() && dial.step == Board && dial.quarter == -1 && !dial.event);
  dial.hold("23:59");
  assert(dial.quarter == 1439);
  dial.hold(nullptr);
  assert(dial.quarter == -1);
  assert(Picker::fromClock("invalid") == 510);

  Picker p;
  assert(!p.press() && p.step == Line && !strcmp(p.cursor.route().code, "LIL"));
  p.rotate(-1);
  assert(p.cursor.l == maps::routeCount - 1);
  p.rotate(1);
  assert(!p.press() && p.step == Station);
  assert(p.cursor.s == 0);
  p.rotate(-1);
  assert(p.cursor.s == 0);
  assert(!p.press() && p.step == Platform);
  p.rotate(1);
  assert(p.press() && p.step == Board && p.chosen.p == 2);
  auto original = p.chosen;
  p.press();
  p.rotate(2);
  p.cancel();
  assert(p.chosen.equal(original));
  Quadrature knob;
  int sum = 0;
  int cw[] = {3, 2, 3, 2, 0, 1, 3};
  for (int x : cw)
    sum += knob.read(x, 4);
  assert(sum == 1);
  int ccw[] = {3, 1, 0, 2, 3};
  for (int x : ccw)
    sum += knob.read(x, 4);
  assert(sum == 0);
  // EC11E15244G1 rests at 01 and 10. Include a bounce on every first edge.
  Quadrature alps;
  int states[] = {1, 3, 2, 0};
  int phase = 0;
  assert(alps.read(states[phase]) == 0);
  const int directions[] = {1, -1};
  for (int direction : directions) {
    for (int detent = 0; detent < 30; ++detent) {
      int half = (phase + direction + 4) % 4;
      assert(!alps.read(states[half]));
      assert(!alps.read(states[phase]));
      assert(!alps.read(states[half]));
      phase = (half + direction + 4) % 4;
      assert(alps.read(states[phase]) == direction);
    }
    assert(phase == 0);
  }
  Button button;
  assert(!button.event(true, 1));
  assert(!button.event(true, 30));
  assert(button.event(true, 975) == 2);
  assert(!button.event(false, 990));
  assert(!button.event(false, 1020));
  int tested = 0, legacyRejected = 0;
  for (int i = 1; i < argc; i++) {
    FILE *input = fopen(argv[i], "rb");
    assert(input);
    char raw[6200] = {};
    size_t n = fread(raw, 1, 6199, input);
    fclose(input);
    char work[6200];
    memcpy(work, raw, n + 1);
    wire::Frame f{};
    Picker demo;
    // Preserve the four R10 sample packets as explicit compatibility checks.
    // R10.2 must reject quarter-hour cursors and incomplete multi-page scenes.
    const char *name = strrchr(argv[i], '/');
    name = name ? name + 1 : argv[i];
    const char *win = strrchr(name, '\\');
    if (win)
      name = win + 1;
    bool q34 = !strcmp(name, "day34.txt"), q95 = !strcmp(name, "day95.txt");
    if (q34 || q95 || !strcmp(name, "frame1.txt") || !strcmp(name, "frame2.txt")) {
      assert(n > 11 && n < sizeof(raw) - 1);
      char expected[12];
      snprintf(expected, sizeof(expected), "Z|%08lx\n",
               (unsigned long)wire::crc(raw, n - 11));
      assert(!strcmp(raw + n - 11, expected));
      assert(!wire::parse(work, n, demo.chosen, f, q34 ? 510 : q95 ? 1425 : -1));
      ++legacyRejected;
      continue;
    }
    int slot = -1;
    int cases[] = {0, 510, 1425, 1439};
    for (int q : cases) {
      char key[20];
      snprintf(key, sizeof(key), "day%d.txt", q);
      if (strstr(argv[i], key))
        slot = q;
    }
    if (strstr(argv[i], "next.txt") || strstr(argv[i], "prev.txt")) {
      slot = 510;
      demo.event = strstr(argv[i], "next.txt") ? 1 : -1;
    }
    demo.quarter = slot;
    if (slot >= 0) {
      assert(!wire::parse(work, n, demo.chosen, f));
      memcpy(work, raw, n + 1);
      assert(!wire::parse(work, n, demo.chosen, f, (slot + 1) % 1440, demo.event));
      memcpy(work, raw, n + 1);
      assert(!wire::parse(work, n, demo.chosen, f, slot, demo.event + 1));
      memcpy(work, raw, n + 1);
    }
    assert(wire::parse(work, n, demo.chosen, f, slot, demo.event));
    assert(f.quarter == slot && f.event == demo.event);
    assert(f.total && (slot >= 0 || f.count));
    panel.render(demo, &f, "LOCK");
    assert(panel.buf[0] == 255);
    memset(pixels, 0, sizeof pixels);
    for (int j = 0; j < f.count; j++) {
      auto d = f.dots[j];
      pixels[d.i] = {d.r, d.g, d.b};
    }
    assert(guard.limit(pixels).status == tracker8::unchanged);
    memcpy(work, raw, n + 1);
    work[9] ^= 1;
    assert(!wire::parse(work, n, demo.chosen, f, slot, demo.event));
    assert(!wire::parse(raw, n - 1, demo.chosen, f, slot));
    assert(!wire::parse(raw, n, p.chosen, f, slot));
    tested++;
  }
  printf("PASS 8 chains, %u line patterns, encoder and PID, %d server frames + "
         "integrity rejection, %d legacy packets rejected\n",
         maps::routeCount, tested, legacyRejected);
  return 0;
}
