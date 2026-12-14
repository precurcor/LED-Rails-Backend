#pragma once
#include "Controls.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
namespace wire {
struct Row {
  char dest[32], time[6], platform[8], via[32];
  int mins;
  bool live;
};
struct Light {
  uint16_t i;
  uint8_t r, g, b;
};
struct Frame {
  ui::Selection sel;
  int16_t quarter = -1;
  int32_t event = 0;
  uint32_t received;
  char clock[6], source[16];
  uint16_t count, page, total;
  uint8_t rows;
  Row dep[3];
  Light dots[312];
  void previewClock(char (&out)[9]) const {
    // Clock minutes were checked against the echoed detent before publication.
    memcpy(out, clock, 5);
    int sec = ui::Picker::previewSeconds(quarter, event) % 60;
    out[5] = ':';
    out[6] = char('0' + sec / 10);
    out[7] = char('0' + sec % 10);
    out[8] = 0;
  }
};
inline uint32_t crc(const char *src, size_t n) {
  uint32_t sum = 0xffffffff;
  for (size_t i = 0; i < n; i++) {
    sum ^= uint8_t(src[i]);
    for (int k = 0; k < 8; k++)
      sum = (sum >> 1) ^ ((sum & 1) ? 0xedb88320u : 0);
  }
  return ~sum;
}
inline bool bounded(const char *v, int mx, int &number) {
  if (!v || !*v || (*v == '0' && v[1]))
    return false;
  number = 0;
  for (; *v; v++) {
    if (*v < '0' || *v > '9')
      return false;
    number = number * 10 + *v - '0';
    if (number > mx)
      return false;
  }
  return true;
}
template <size_t N> bool copy(char (&out)[N], const char *v) {
  if (!v || strlen(v) >= N)
    return false;
  strcpy(out, v);
  return true;
}
inline bool clockValid(const char *p) {
  if (strlen(p) != 5 || p[2] != ':')
    return false;
  for (unsigned j = 0; j < 5; j++)
    if (j != 2 && (p[j] < '0' || p[j] > '9'))
      return false;
  return (p[0] < '2' || (p[0] == '2' && p[1] <= '3')) && p[3] <= '5';
}
// Destructive, length-delimited parser. Publish the candidate only on success.
// V1 now transports a single complete scene, including its source and cursor.
inline bool parse(char *src, size_t len, ui::Selection expected, Frame &frame,
                  int quarter = -1, int32_t event = 0) {
  if (!src || len < 30 || len > 6100 || src[len - 1] != '\n' ||
      !expected.valid() || quarter < -1 || quarter >= 1440 ||
      event < -ui::Picker::eventLimit || event > ui::Picker::eventLimit ||
      (quarter == -1 && event))
    return false;
  char *trailer = src + len - 11;
  if (trailer[-1] != '\n' || strncmp(trailer, "Z|", 2) != 0)
    return false;
  char check[9];
  snprintf(check, 9, "%08lx", (unsigned long)crc(src, len - 11));
  if (strncmp(check, trailer + 2, 8))
    return false;
  // strtok_r would otherwise collapse empty rows and missing fields.
  bool empty = true;
  for (const char *p = src; p < trailer; ++p) {
    if (*p == '|' || *p == '\n') {
      if (empty)
        return false;
      empty = true;
    } else {
      if (*p < 32 || *p > 126)
        return false;
      empty = false;
    }
  }
  *trailer = 0;
  frame = {};
  frame.sel = expected;
  char *pos = nullptr;
  bool first = true;
  uint8_t seen[(2573 + 7) / 8] = {};
  for (char *row = strtok_r(src, "\n", &pos); row;
       row = strtok_r(nullptr, "\n", &pos)) {
    char *fields[10];
    int n = 0;
    char *ctx = nullptr;
    for (char *f = strtok_r(row, "|", &ctx); f;
         f = strtok_r(nullptr, "|", &ctx)) {
      if (n == 10)
        return false;
      fields[n++] = f;
    }
    auto is = [&](int i, const char *s) {
      return i < n && !strcmp(fields[i], s);
    };
    int a, b, c, d;
    if (first) {
      if (n != 9 || !is(0, "V1") || !is(1, maps::version) ||
          !is(2, expected.route().code) || !is(3, expected.stop().code) ||
          !is(4, *expected.pf() ? expected.pf() : "-") ||
          !clockValid(fields[5]) || !copy(frame.clock, fields[5]) ||
          !copy(frame.source, fields[6]) || !is(7, "1") || !is(8, "1"))
        return false;
      if (quarter >= 0) {
        char match[sizeof(frame.source)];
        char mode = frame.source[0];
        if (mode != 'Q' && mode != 'X')
          return false;
        int size = snprintf(match, sizeof(match), "%c%d@%ldT", mode, quarter,
                            (long)event);
        if (size < 0 || size >= int(sizeof(match)) || !is(6, match))
          return false;
        // The T suffix distinguishes this contract from movement-based servers.
        if (ui::Picker::fromClock(frame.clock) !=
            ui::Picker::previewSeconds(quarter, event) / 60)
          return false;
        frame.quarter = quarter;
        frame.event = event;
        if (mode == 'X')
          strcpy(frame.source, "EXPIRED");
      } else if (!is(6, "SCHEDULE") && !is(6, "GPS") &&
                 !is(6, "MIXED") && !is(6, "EXPIRED"))
        return false;
      frame.page = frame.total = 1;
      first = false;
    } else if (is(0, "P") && n == 5 && frame.count < 312) {
      if (!bounded(fields[1], 2572, a) || (seen[a / 8] & (1u << (a % 8))) ||
          !bounded(fields[2], 12, b) || !bounded(fields[3], 12, c) ||
          !bounded(fields[4], 12, d) || !(b | c | d))
        return false;
      seen[a / 8] |= uint8_t(1u << (a % 8));
      frame.dots[frame.count++] = {uint16_t(a), uint8_t(b), uint8_t(c),
                                   uint8_t(d)};
    } else if (is(0, "D") && n == 7 && !frame.count && frame.rows < 3) {
      Row &r = frame.dep[frame.rows++];
      if (!copy(r.dest, fields[1]) || !clockValid(fields[2]) ||
          !copy(r.time, fields[2]) ||
          !bounded(fields[3], 481, r.mins) || !copy(r.platform, fields[4]) ||
          !copy(r.via, fields[6]) || !(is(5, "L") || is(5, "S")))
        return false;
      r.live = is(5, "L");
    } else
      return false;
  }
  return !first;
}
} // namespace wire
