#pragma once
#include "Glyphs.h"
#include "WireFrame.h"
namespace pid {
struct Screen {
  uint8_t buf[8192];
  void dot(int x, int y, int c) {
    if (x < 0 || x >= 256 || y < 0 || y >= 64)
      return;
    uint8_t &b = buf[y * 128 + x / 2];
    if (x & 1)
      b = (b & 240) | c;
    else
      b = (b & 15) | (c << 4);
  }
  void box(int x, int y, int w, int h, int c) {
    for (int j = y; j < y + h; j++)
      for (int i = x; i < x + w; i++)
        dot(i, j, c);
  }
  void text(int x, int y, const char *s, int sx = 1, int sy = 1, int c = 15,
            int edge = 256) {
    for (; *s && x + sx * 5 <= edge; s++, x += 6 * sx) {
      uint8_t ch = uint8_t(*s);
      if (ch >= 'a' && ch <= 'z')
        ch -= 32;
      if (ch < 32 || ch > 95)
        ch = '?';
      for (int a = 0; a < 5; a++) {
        int col = glyphs[(ch - 32) * 5 + a];
        for (int b = 0; b < 7; b++)
          if (col & (1 << b))
            box(x + a * sx, y + b * sy, sx, sy, c);
      }
    }
  }
  void title(const char *s, int y, int room = 252) {
    text(2, y, s, strlen(s) * 12 <= size_t(room) ? 2 : 1, 2, 15, room);
  }
  void render(const ui::Picker &menu, const wire::Frame *f, const char *power) {
    memset(buf, 0, sizeof(buf));
    auto c = menu.visible();
    const auto &route = c.route();
    const auto &st = c.stop();
    char buf1[72];
    box(0, 0, 256, 11, 15);
    if (menu.step != ui::Board) {
      text(2, 2,
           menu.step == ui::Line      ? "01 / SELECT LINE"
           : menu.step == ui::Station ? "02 / SELECT STATION"
                                      : "03 / SELECT PLATFORM",
           1, 1, 0);
      text(183, 2, "TURN + PRESS", 1, 1, 0);
      if (menu.step == ui::Platform) {
        snprintf(buf1, sizeof(buf1), "%s%s",
                 c.p ? "PLATFORM " : "ALL PLATFORMS", c.pf());
        title(buf1, 17);
        text(2, 37, st.name);
      } else if (menu.step == ui::Station) {
        title(st.name, 17);
        text(2, 37, route.name);
      } else {
        title(route.name, 17);
        snprintf(buf1, sizeof(buf1), "%u / %u    %u STOPS", c.l + 1,
                 maps::routeCount, route.n);
        text(2, 37, buf1);
      }
      box(0, 49, 256, 1, 5);
      text(2, 54,
           menu.step != ui::Platform ? "PRESS TO CONTINUE"
           : !c.assigned()           ? "NO LAMP / DISPLAY ONLY"
           : c.shared()              ? "SHARED LED / SAVE"
           : !c.scheduled()          ? "NO TIMED PLATFORM / SAVE"
                                     : "PRESS TO SAVE");
      text(166, 54, "HOLD TO CANCEL", 1, 1, 10);
      return;
    }
    snprintf(buf1, sizeof(buf1), "%s  %s%s", st.name, c.p ? "P" : "ALL",
             c.pf());
    text(2, 2, buf1, 1, 1, 0, 181);
    if (menu.quarter >= 0) {
      const int q = menu.quarter;
      char when[6];
      snprintf(when, sizeof(when), "%02d:%02d", q / 4, 15 * (q % 4));
      text(185, 2, "DAY", 1, 1, 0);
      text(223, 2, when, 1, 1, 0);
      if (!f) {
        title("TIMETABLE", 17);
        text(2, 39, "WAITING FOR SERVER");
        text(2, 54, "TURN 15 MIN / PRESS TO EXIT");
        text(217, 54, power);
        return;
      }
    }
    if (f && menu.quarter < 0)
      text(188, 2,
           !strcmp(f->source, "GPS")       ? "GPS"
           : !strcmp(f->source, "MIXED")   ? "MIX"
           : !strcmp(f->source, "EXPIRED") ? "EXP"
                                           : "TT",
           1, 1, 0);
    if (menu.quarter < 0)
      text(223, 2, f ? f->clock : "--:--", 1, 1, 0);
    if (!f || !f->rows) {
      title(!f                              ? "OFFLINE"
            : !strcmp(f->source, "EXPIRED") ? "UPDATE TIMETABLE"
            : !c.scheduled()                ? "NO PLATFORM TIMES"
                                            : "NO DEPARTURES",
            17);
      text(2, 39,
           !f               ? "WAITING FOR SERVER"
           : !c.scheduled() ? "TRY ALL PLATFORMS"
                            : "NEXT 8 HOURS",
           1, 1, 12);
      text(2, 54,
           menu.quarter >= 0 ? "TURN 15 MIN / PRESS TO EXIT"
                             : "PRESS TO SELECT");
      text(217, 54, power);
      return;
    }
    auto &first = f->dep[0];
    char name[32];
    strcpy(name, first.dest);
    char *via = strstr(name, " via ");
    if (via) {
      *via = 0;
      via += 5;
    }
    title(name, 15, 188);
    snprintf(buf1, sizeof(buf1), "%3d M", first.mins);
    text(193, 15, first.mins ? buf1 : "  DUE", 2, 2);
    snprintf(buf1, sizeof(buf1), "%s %s P%s  %s %s", first.time,
             first.live ? "LIVE" : "TT", first.platform, via ? "VIA" : "NEXT",
             via ? via : first.via);
    text(2, 33, buf1, 1, 1, 12, 215);
    text(219, 33, power, 1, 1, 12);
    box(0, 42, 256, 1, 6);
    for (int i = 1; i < f->rows; i++) {
      const auto &r = f->dep[i];
      strcpy(name, r.dest);
      char *suffix = strstr(name, " via ");
      if (suffix)
        *suffix = 0;
      snprintf(buf1, sizeof(buf1), "%s %s P%s %s%s", r.time, r.live ? "L" : "T",
               r.platform, name,
               strstr(r.dest, "via City Loop") ? " (CL)" : "");
      text(2, i == 1 ? 45 : 55, buf1, 1, 1, 15, 217);
      snprintf(buf1, sizeof(buf1), "%3d M", r.mins);
      text(223, i == 1 ? 45 : 55, buf1);
    }
  }
};
} // namespace pid
