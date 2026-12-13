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
  uint32_t received;
  char clock[6], source[12];
  uint16_t count, page, total;
  uint8_t rows;
  Row dep[3];
  Light dots[312];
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
  if (!v || !*v)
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
inline bool parse(char *src, size_t len, ui::Selection expected, Frame &frame,
                  int quarter = -1) {
  if (len < 30 || len > 6100 || strlen(src) != len || src[len - 1] != '\n' ||
      !expected.valid())
    return false;
  char *trailer = src + len - 11;
  if (trailer[-1] != '\n' || strncmp(trailer, "Z|", 2) != 0)
    return false;
  char check[9];
  snprintf(check, 9, "%08lx", (unsigned long)crc(src, len - 11));
  if (strncmp(check, trailer + 2, 8))
    return false;
  *trailer = 0;
  frame = {};
  frame.sel = expected;
  char *pos = nullptr;
  bool first = true;
  bool seen[2572] = {};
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
          !copy(frame.clock, fields[5]) || !copy(frame.source, fields[6]) ||
          !bounded(fields[7], 99, a) || !bounded(fields[8], 99, b) || a == 0 ||
          a > b)
        return false;
      const bool preview = frame.source[0] == 'Q' || frame.source[0] == 'X';
      if (preview) {
        int q;
        if (!bounded(frame.source + 1, 95, q) || q != quarter)
          return false;
        char match[6];
        snprintf(match, sizeof(match), "%02d:%02d", q / 4, (q % 4) * 15);
        if (strcmp(match, frame.clock))
          return false;
        frame.quarter = q;
        if (frame.source[0] == 'X')
          strcpy(frame.source, "EXPIRED");
      } else if (quarter != -1)
        return false;
      frame.page = a;
      frame.total = b;
      first = false;
    } else if (is(0, "P") && n == 5 && frame.count < 312) {
      if (!bounded(fields[1], 2571, a) || seen[a] ||
          !bounded(fields[2], 12, b) || !bounded(fields[3], 12, c) ||
          !bounded(fields[4], 12, d))
        return false;
      seen[a] = true;
      frame.dots[frame.count++] = {uint16_t(a), uint8_t(b), uint8_t(c),
                                   uint8_t(d)};
    } else if (is(0, "D") && n == 7 && frame.rows < 3) {
      Row &r = frame.dep[frame.rows++];
      if (!copy(r.dest, fields[1]) || !copy(r.time, fields[2]) ||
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
