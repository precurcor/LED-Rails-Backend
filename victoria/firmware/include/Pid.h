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
  // Three columns plus one space. Used only for unusually long fields.
  // Column masks use bit 0 for the top pixel, as in the main font.
  void narrow(int x, int y, const char *s, int c, int edge, int sy = 1) {
    static constexpr uint8_t font[][3] = {
      {0,0,0}, {0,95,0}, {3,0,3}, {31,10,31}, // 32..35
      {12,111,54}, {81,8,69}, {58,69,122}, {0,3,0}, // 36..39
      {28,34,65}, {65,34,28}, {42,28,42}, {8,28,8}, // 40..43
      {64,32,0}, {8,8,8}, {0,96,0}, {112,8,7}, // 44..47
      {127,65,127}, {66,127,64}, {121,73,79}, {65,73,127}, // 48..51
      {15,8,127}, {79,73,121}, {127,73,121}, {1,113,15}, // 52..55
      {127,73,127}, {79,73,127}, {0,36,0}, {64,36,0}, // 56..59
      {8,20,34}, {20,20,20}, {34,20,8}, {2,89,6}, // 60..63
      {62,73,94}, {126,9,126}, {127,73,54}, {62,65,65}, // 64..67
      {127,65,62}, {127,73,65}, {127,9,1}, {62,65,121}, // 68..71
      {127,8,127}, {65,127,65}, {32,64,63}, {127,8,119}, // 72..75
      {127,64,64}, {127,6,127}, {127,28,127}, {62,65,62}, // 76..79
      {127,9,6}, {62,33,126}, {127,9,118}, {70,73,49}, // 80..83
      {1,127,1}, {127,64,127}, {63,64,63}, {127,48,127}, // 84..87
      {119,8,119}, {7,120,7}, {113,73,71}, {127,65,0}, // 88..91
      {7,8,112}, {0,65,127}, {2,1,2}, {64,64,64}, // 92..95
    };
    for (; *s && x + 3 <= edge; s++, x += 4) {
      uint8_t ch = uint8_t(*s);
      if (ch >= 'a' && ch <= 'z')
        ch -= 32;
      if (ch < 32 || ch > 95)
        ch = '?';
      for (int a = 0; a < 3; a++)
        for (int b = 0; b < 7; b++)
          if (font[ch - 32][a] & (1 << b))
            box(x + a, y + b * sy, 1, sy, c);
    }
  }
  // The last glyph needs no trailing gap. All right edges are exclusive.
  static bool fits(const char *s, int edge, int sx = 1) {
    return 2 + int(strlen(s)) * 6 * sx - sx <= edge;
  }
  void line(const char *s, int y, int edge = 256, int c = 15, int sy = 1) {
    if (fits(s, edge))
      text(2, y, s, 1, sy, c, edge);
    else
      narrow(2, y, s, c, edge, sy);
  }
  void title(const char *s, int y, int room = 252) {
    if (fits(s, room, 2))
      text(2, y, s, 2, 2, 15, room);
    else
      line(s, y, room, 15, 2);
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
        line(st.name, 37);
      } else if (menu.step == ui::Station) {
        title(st.name, 17);
        line(route.name, 37);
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
    line(buf1, 2, 181, 0);
    if (menu.quarter >= 0) {
      char time[9] = "--:--:--";
      if (f)
        f->previewClock(time);
      text(185, 2, "DAY", 1, 1, 0);
      text(206, 2, time, 1, 1, 0);
      if (!f) {
        title("TIMETABLE", 17);
        text(2, 39, "WAITING FOR SERVER");
        text(2, 54, "TURN 10 S / PRESS TO EXIT");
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
      const bool unavailable =
          f && menu.quarter >= 0 && !strcmp(f->source, "EXPIRED");
      title(!f                              ? "OFFLINE"
            : unavailable                   ? "TIME UNAVAILABLE"
            : !strcmp(f->source, "EXPIRED") ? "UPDATE TIMETABLE"
            : !c.scheduled()                ? "NO PLATFORM TIMES"
                                            : "NO DEPARTURES",
            17);
      text(2, 39,
           !f               ? "WAITING FOR SERVER"
           : unavailable    ? "CHECK TIMETABLE DATE OR CLOCK CHANGE"
           : !c.scheduled() ? "TRY ALL PLATFORMS"
                            : "NEXT 8 HOURS",
           1, 1, 12);
      text(2, 54,
           menu.quarter >= 0 ? "TURN 10 S / PRESS TO EXIT"
                             : "PRESS TO SELECT");
      text(217, 54, power);
      return;
    }
    auto &first = f->dep[0];
    char name[32];
    strcpy(name, first.dest);
    char *via = strstr(name, " via ");
    if (via && via != name && via[5]) {
      *via = 0;
      via += 5;
    } else {
      via = nullptr;
    }
    title(name, 15, 188);
    snprintf(buf1, sizeof(buf1), "%3d M", first.mins);
    text(193, 15, first.mins ? buf1 : "  DUE", 2, 2);
    // Keep normal labels on short rows. Reduce layout space first, then use
    // the L/T key from the other departures. Longest packet needs at most 53 cells
    // (5 + 1 + 1 + 1 + 8 + 1 + 4 + 1 + 31), or 211 px at narrow width.
    const char *kind = via ? "VIA" : "NEXT";
    const char *where = via ? via : first.via;
    const char *status = first.live ? "LIVE" : "TT";
    snprintf(buf1, sizeof(buf1), "%s %s P%s  %s %s", first.time, status,
             first.platform, kind, where);
    if (!fits(buf1, 217))
      snprintf(buf1, sizeof(buf1), "%s %s P%s %s %s", first.time, status,
               first.platform, kind, where);
    if (!fits(buf1, 217))
      snprintf(buf1, sizeof(buf1), "%s %s P%s %s %s", first.time,
               first.live ? "L" : "T", first.platform, kind, where);
    if (!via && !fits(buf1, 217))
      snprintf(buf1, sizeof(buf1), "%s %s P%s NXT %s", first.time,
               first.live ? "L" : "T", first.platform, where);
    line(buf1, 33, 217, 12);
    // Right-align with the time columns. FAULT is the longest label and
    // still leaves seven dark columns after a 36-character departure row.
    text(254 - 6 * int(strlen(power)), 33, power, 1, 1, 12);
    box(0, 42, 256, 1, 6);
    for (int i = 1; i < f->rows; i++) {
      const auto &r = f->dep[i];
      // Preserve non-loop routing details. Only the literal City Loop suffix
      // has a short form. A 31-character destination plus prefix fits 48 cells.
      strcpy(name, r.dest);
      char *suffix = strstr(name, " via City Loop");
      if (suffix && !strcmp(suffix, " via City Loop"))
        strcpy(suffix, " (CL)");
      snprintf(buf1, sizeof(buf1), "%s %s P%s %s", r.time, r.live ? "L" : "T",
               r.platform, name);
      line(buf1, i == 1 ? 45 : 55, 217);
      snprintf(buf1, sizeof(buf1), "%3d M", r.mins);
      text(223, i == 1 ? 45 : 55, buf1);
    }
  }
};
} // namespace pid
