#include "Pid.h"
#include "Settings.h"
#include "TrackerBankStart.h"
#include "TrackerFrameGuard.h"
#include "driver/rmt.h"
#include "driver/temp_sensor.h"
#include "esp_task_wdt.h"
#include "hardware-pins.h"
#include "soc/gpio_sig_map.h"
#include <Arduino.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <SPI.h>
#include <WiFi.h>
#include <WiFiClient.h>

using tracker8::RGB;
namespace {
constexpr int MODE = 9, DOWN = 7, UP = 8;
constexpr uint32_t frameLife = 16000;
struct UiState {
  ui::Picker picker;
  uint8_t brightness = 8;
  uint32_t stamp = 1;
  int16_t probe = -1;
  int8_t walkLine = -1;
  uint16_t walkPos = 0;
};
struct Power {
  bool black, running, fault;
  uint32_t cycle;
};
struct Feedback {
  uint32_t complete;
  bool failed;
};
QueueHandle_t uiQ, frames, powerQ, feedbackQ;
UiState uiNow;
Preferences prefs;
wire::Frame view;
pid::Screen panel;
tracker8::FrameGuard guard;
RGB pixels[tracker8::N];
uint8_t grb[602 * 3];
SPIClass displayBus(FSPI);

void output(int pin, bool level) {
  digitalWrite(pin, level);
  pinMode(pin, OUTPUT);
  digitalWrite(pin, level);
}
void safePins() {
  output(LED_OE_N_PIN, true);
  output(LED_BANK2_ENABLE_PIN, false);
  output(LED_BANK1_ENABLE_PIN, false);
  for (int pin : R07_LED_DATA_PINS)
    output(pin, false);
  output(OLED_ENABLE_PIN, false);
  output(OLED_CS_PIN, true);
  output(OLED_RESET_PIN, false);
  output(OLED_DC_PIN, false);
}
void spiSend(bool data, const uint8_t *bytes, size_t n) {
  displayBus.beginTransaction(SPISettings(4000000, MSBFIRST, SPI_MODE0));
  digitalWrite(OLED_DC_PIN, data);
  digitalWrite(OLED_CS_PIN, LOW);
  displayBus.writeBytes(bytes, n);
  digitalWrite(OLED_CS_PIN, HIGH);
  displayBus.endTransaction();
}
void refreshPanel() {
  const uint8_t win[] = {0x15, 0, 0x7f, 0x75, 0, 0x3f};
  spiSend(false, win, sizeof(win));
  spiSend(true, panel.buf, sizeof(panel.buf));
}
void startPanel() {
  if (!FITTED_OLED)
    return;
  displayBus.begin(OLED_SCLK_PIN, -1, OLED_MOSI_PIN, -1);
  delay(12);
  digitalWrite(OLED_RESET_PIN, HIGH);
  delay(10);
  const uint8_t cfg[] = {0xfd,
                         0x12,
                         0xae,
                         0x81,
                         0x50,
                         0xa0,
                         0xc1,
                         0xa1,
                         0,
                         0xa2,
                         0,
                         0xa4,
                         0xa8,
                         0x3f,
                         0xab,
                         1,
                         OLED_INTERNAL_IREF_COMMAND,
                         OLED_INTERNAL_IREF_ARGUMENT,
                         0xb1,
                         0x22,
                         0xb3,
                         0xa0,
                         0xb6,
                         4,
                         0xb9,
                         0xbc,
                         0x10,
                         0xbd,
                         1,
                         0xbe,
                         7};
  spiSend(false, cfg, sizeof(cfg));
  refreshPanel();
  digitalWrite(OLED_ENABLE_PIN, HIGH);
  delay(125);
  const uint8_t on[] = {0xaf};
  spiSend(false, on, 1);
  delay(110);
}

// One hardware RMT transmitter. The preceding output is detached and held LOW.
// 40 MHz ticks. 0 = 350 ns high, 1 = 700 ns high, 1.25 us total per bit.
void IRAM_ATTR translate(const void *raw, rmt_item32_t *dest, size_t size,
                         size_t room, size_t *consumed, size_t *sent) {
  const uint8_t *bytes = (const uint8_t *)raw;
  size_t n = size < room / 8 ? size : room / 8;
  for (size_t j = 0; j < n; j++)
    for (int b = 7; b >= 0; b--) {
      uint32_t t = (bytes[j] & (1 << b)) ? 28 : 14;
      dest++->val = t | (1u << 15) | ((50 - t) << 16);
    }
  *consumed = n;
  *sent = n * 8;
}
constexpr auto CH = RMT_CHANNEL_0;
bool initTx() {
  rmt_config_t cfg =
      RMT_DEFAULT_CONFIG_TX(gpio_num_t(R07_LED_DATA_PINS[0]), CH);
  cfg.clk_div = 2;
  cfg.mem_block_num = 4;
  return rmt_config(&cfg) == ESP_OK && rmt_driver_install(CH, 0, 0) == ESP_OK &&
         rmt_translator_init(CH, translate) == ESP_OK;
}
bool sendAll(bool blank, uint32_t cycle) {
  unsigned offset = 0;
  for (int k = 0; k < 8; k++) {
    Power p{};
    if (!xQueuePeek(powerQ, &p, 0) || p.cycle != cycle ||
        (!p.black && !p.running))
      return false;
    int pin = R07_LED_DATA_PINS[k], n = R07_LED_COUNTS[k];
    if (blank)
      memset(grb, 0, n * 3);
    else
      for (int i = 0; i < n; i++) {
        RGB c = pixels[offset + i];
        grb[i * 3] = c.g;
        grb[i * 3 + 1] = c.r;
        grb[i * 3 + 2] = c.b;
      }
    if (rmt_set_gpio(CH, RMT_MODE_TX, gpio_num_t(pin), false) != ESP_OK)
      return false;
    auto r = rmt_write_sample(CH, grb, n * 3, true);
    gpio_matrix_out(pin, SIG_GPIO_OUT_IDX, false, false);
    gpio_set_level(gpio_num_t(pin), 0);
    if (r != ESP_OK)
      return false;
    delayMicroseconds(320);
    offset += n;
  }
  return offset == tracker8::N;
}

bool fresh(const wire::Frame &f, const UiState &ui, uint32_t now) {
  return f.total && f.sel.equal(ui.picker.chosen) &&
         f.quarter == ui.picker.quarter &&
         uint32_t(now - f.received) < frameLife;
}
bool drawLEDs(const UiState &ui, const wire::Frame &f, bool valid) {
  memset(pixels, 0, sizeof(pixels));
  const auto &menu = ui.picker;
  auto c = menu.visible();
  const auto &r = c.route();
  if (ui.probe >= 0 && ui.probe < int(tracker8::N))
    pixels[ui.probe] = {8, 8, 8};
  else if (menu.step == ui::Line) {
    for (unsigned j = 0; j < r.count; j++)
      pixels[r.paint[j]] = {r.r, r.g, r.b};
  } else if (menu.step != ui::Board) {
    bool platform = menu.step == ui::Platform;
    for (unsigned j = 0; j < c.litCount(platform); j++)
      pixels[c.litIndex(platform, j)] = {r.r, r.g, r.b};
  } else if (valid) {
    for (int j = 0; j < f.count; j++) {
      auto p = f.dots[j];
      pixels[p.i] = {p.r, p.g, p.b};
    }
  }
  for (auto &a : pixels) {
    auto fade = [&](uint8_t v) -> uint8_t {
      return (v * ui.brightness + 11) / 12;
    };
    a = {fade(a.r), fade(a.g), fade(a.b)};
  }
  auto report = guard.limit(pixels);
  return report.status == tracker8::unchanged ||
         report.status == tracker8::reduced;
}
void txTask(void *) {
  Feedback fb{};
  static wire::Frame f;
  UiState ui;
  Power p{};
  if (!initTx()) {
    fb.failed = true;
    xQueueOverwrite(feedbackQ, &fb);
    vTaskDelete(nullptr);
    return;
  }
  uint32_t lastUi = 0, lastRx = 0;
  bool wasValid = false;
  for (;;) {
    delay(3);
    xQueuePeek(powerQ, &p, 0);
    if (p.black && p.cycle != fb.complete) {
      if (sendAll(true, p.cycle)) {
        fb.complete = p.cycle;
        lastUi = 0;
      } else
        fb.failed = true;
      xQueueOverwrite(feedbackQ, &fb);
      continue;
    }
    if (!p.running || fb.failed)
      continue;
    xQueuePeek(uiQ, &ui, 0);
    xQueuePeek(frames, &f, 0);
    bool valid = fresh(f, ui, millis());
    uint32_t rx = ui.picker.step == ui::Board && ui.probe < 0 ? f.received : 0;
    if (ui.stamp == lastUi && rx == lastRx && valid == wasValid)
      continue;
    lastUi = ui.stamp;
    lastRx = rx;
    wasValid = valid;
    bool ok = drawLEDs(ui, f, valid);
    // Removing the previous frame first also bounds the mixed pattern during a
    // serial update.
    if (!sendAll(true, p.cycle) || !ok || !sendAll(false, p.cycle)) {
      fb.failed = true;
      xQueueOverwrite(feedbackQ, &fb);
    }
  }
}
void supervisor(void *) {
  tracker8::ThermalGuard temp;
  tracker8::BankStart bank;
  ui::Button mode;
  temp_sensor_config_t cfg = TSENS_CONFIG_DEFAULT();
  bool sensor =
      temp_sensor_set_config(cfg) == ESP_OK && temp_sensor_start() == ESP_OK;
  bool watched = esp_task_wdt_add(nullptr) == ESP_OK;
  Feedback fb{};
  Power p{};
  uint32_t lastSample = 0;
  bool first = true;
  TickType_t next = xTaskGetTickCount();
  int good[2] = {};
  analogReadResolution(12);
  analogSetPinAttenuation(5, ADC_11db);
  analogSetPinAttenuation(6, ADC_11db);
  for (;;) {
    using namespace tracker8;
    uint32_t now = millis();
    xQueuePeek(feedbackQ, &fb, 0);
    bool ack = mode.event(digitalRead(MODE) == LOW, now) == 2;
    ThermalAction action = temp.service(now);
    if (first || ack || now - lastSample >= 250) {
      first = false;
      lastSample = now;
      float deg = 0;
      bool valid =
          sensor && temp_sensor_read_celsius(&deg) == ESP_OK && isfinite(deg);
      action =
          temp.tick(now, valid, valid ? int32_t(lroundf(deg * 100)) : 0, ack);
    }
    auto old = bank.pins();
    for (int i = 0; i < 2; i++) {
      unsigned mv =
          analogReadMilliVolts(i ? LED_BANK2_ADC_PIN : LED_BANK1_ADC_PIN);
      bool enabled = i ? old.gpio41 : old.gpio42;
      if (enabled && mv >= BANK_MIN_MV[i] && mv <= BANK_MAX_MV[i] &&
          BENCH_QUALIFIED) {
        if (good[i] < 4)
          good[i]++;
      } else
        good[i] = 0;
    }
    if (ack && old.allowFrames)
      action = ThermalAction::holdOff;
    bool clear = ack && bank.phase() == PowerPhase::fault;
    bool arm = ack && !clear && BENCH_QUALIFIED && watched;
    auto io = bank.tick(now, action, arm, clear, good[0] >= 4, good[1] >= 4,
                        old.sendBlack && fb.complete == p.cycle,
                        fb.failed || !watched);
    if (io.gpio48)
      digitalWrite(LED_OE_N_PIN, HIGH);
    digitalWrite(LED_BANK2_ENABLE_PIN, io.gpio41);
    digitalWrite(LED_BANK1_ENABLE_PIN, io.gpio42);
    if (!io.gpio48)
      digitalWrite(LED_OE_N_PIN, LOW);
    if (io.sendBlack && !p.black)
      p.cycle++;
    p.black = io.sendBlack;
    p.running = io.allowFrames;
    p.fault = bank.phase() == PowerPhase::fault;
    xQueueOverwrite(powerQ, &p);
    if (watched)
      esp_task_wdt_reset();
    vTaskDelayUntil(&next, pdMS_TO_TICKS(5));
  }
}

void networkTask(void *) {
  if (!*SSID_NAME || strlen(BOARD_TOKEN) < 24) {
    vTaskDelete(nullptr);
    return;
  }
  WiFi.mode(WIFI_STA);
  WiFi.persistent(false);
  WiFi.setAutoReconnect(true);
  WiFi.begin(SSID_NAME, WIFI_SECRET);
  static wire::Frame incoming;
  static char bytes[6101];
  unsigned page = 0;
  UiState ui;
  for (;;) {
    if (WiFi.status() != WL_CONNECTED) {
      delay(500);
      continue;
    }
    xQueuePeek(uiQ, &ui, 0);
    auto s = ui.picker.chosen;
    int quarter = ui.picker.quarter;
    char arg[24] = {};
    if (quarter >= 0)
      snprintf(arg, sizeof(arg), "&quarter=%d", quarter);
    char url[256];
    snprintf(url, sizeof(url),
             "%s/frame?line=%s&station=%s&platform=%s&page=%u%s", SERVER_URL,
             s.route().code, s.stop().code, s.pf(), page, arg);
    WiFiClient client;
    HTTPClient http;
    http.setTimeout(3000);
    http.setConnectTimeout(2500);
    http.setReuse(false);
    if (http.begin(client, url)) {
      http.addHeader("Authorization", String("Bearer ") + BOARD_TOKEN);
      int rc = http.GET();
      int n = http.getSize();
      if (rc == 200 && n > 0 && n <= 6100 &&
          http.getStream().readBytes(bytes, n) == size_t(n)) {
        bytes[n] = 0;
        if (wire::parse(bytes, n, s, incoming, quarter)) {
          incoming.received = millis();
          xQueueOverwrite(frames, &incoming);
          page = incoming.page % incoming.total;
        }
      }
      http.end();
    }
    for (int i = 0; i < 35; i++) {
      delay(100);
      xQueuePeek(uiQ, &ui, 0);
      if (!s.equal(ui.picker.chosen) || quarter != ui.picker.quarter) {
        page = 0;
        break;
      }
    }
  }
}
void announce() {
  uiNow.stamp++;
  xQueueOverwrite(uiQ, &uiNow);
  auto s = uiNow.picker.visible();
  Serial.printf("Step %d  %s  %s  %s  brightness %d\n", int(uiNow.picker.step),
                s.route().name, s.stop().name, s.p ? s.pf() : "ALL",
                uiNow.brightness);
}
} // namespace

void setup() {
  safePins();
  Serial.begin(115200);
  for (int pin : {ENC_A_PIN, ENC_B_PIN, ENC_PUSH_PIN, DOWN, UP, MODE})
    pinMode(pin, INPUT_PULLUP);
  output(10, false);
  output(11, false);
  uiQ = xQueueCreate(1, sizeof(UiState));
  frames = xQueueCreate(1, sizeof(wire::Frame));
  powerQ = xQueueCreate(1, sizeof(Power));
  feedbackQ = xQueueCreate(1, sizeof(Feedback));
  if (!uiQ || !frames || !powerQ || !feedbackQ) {
    safePins();
    for (;;)
      delay(500);
  }
  prefs.begin("train-r9", false);
  uint32_t stored = prefs.getUInt(maps::version + 2, 0xffffffff);
  ui::Selection candidate = {uint8_t(stored >> 16), uint8_t(stored >> 8),
                             uint8_t(stored)};
  if (candidate.valid())
    uiNow.picker.chosen = candidate;
  announce();
  startPanel();
  esp_task_wdt_init(3, true);
  if (xTaskCreatePinnedToCore(txTask, "LED", 5120, nullptr, 4, nullptr, 1) !=
      pdPASS)
    return;
  if (xTaskCreatePinnedToCore(supervisor, "Guard", 5120, nullptr, 7, nullptr,
                              1) != pdPASS)
    return;
  xTaskCreatePinnedToCore(networkTask, "DTP", 10240, nullptr, 2, nullptr, 0);
}
void loop() {
  static ui::Quadrature rotary;
  static ui::Button push, minus, plus, mode;
  static uint32_t touched = 0, rendered = 0, last = 0, prevRx = 0;
  static bool wasFresh = false;
  static Power power{};
  static const char *before = "";
  uint32_t now = millis();
  auto &m = uiNow.picker;
  int turn = rotary.read(digitalRead(ENC_A_PIN) * 2 + digitalRead(ENC_B_PIN),
                         ENCODER_COUNTS) *
             ENCODER_SIGN;
  int key = push.event(!digitalRead(ENC_PUSH_PIN), now);
  int bright = (plus.event(!digitalRead(UP), now) == 1) -
               (minus.event(!digitalRead(DOWN), now) == 1);
  bool toggle = mode.event(!digitalRead(MODE), now) == 1;
  if (toggle) {
    m.cancel();
    if (uiNow.probe < 0) {
      uiNow.walkLine = m.chosen.l;
      uiNow.walkPos = 0;
      uiNow.probe = maps::routes[uiNow.walkLine].walk[0];
    } else if (uiNow.walkLine >= 0) {
      uiNow.walkLine = -1;
      uiNow.probe = 0;
    } else
      uiNow.probe = -1;
    touched = now;
    announce();
  }
  if (uiNow.probe >= 0 && (key || turn)) {
    touched = now;
    if (key == 2)
      uiNow.probe = -1;
    else if (uiNow.walkLine >= 0) {
      if (key == 1) {
        uiNow.walkLine = (uiNow.walkLine + 1) % maps::routeCount;
        uiNow.walkPos = 0;
      }
      const auto &route = maps::routes[uiNow.walkLine];
      int next = int(uiNow.walkPos) + turn;
      uiNow.walkPos = next < 0 ? 0 : (next >= route.nw ? route.nw - 1 : next);
      uiNow.probe = route.walk[uiNow.walkPos];
    } else if (key == 1) {
      int end = 0;
      for (int len : R07_LED_COUNTS) {
        end += len;
        if (end > uiNow.probe)
          break;
      }
      uiNow.probe = end % tracker8::N;
    } else
      uiNow.probe = (uiNow.probe + turn + int(tracker8::N)) % int(tracker8::N);
    announce();
    key = turn = 0;
  }
  if (turn || key || bright) {
    touched = now;
    if (turn)
      m.rotate(turn);
    if (key == 2)
      m.hold(fresh(view, uiNow, now) ? view.clock : nullptr);
    if (key == 1 && m.press()) {
      auto s = m.chosen;
      prefs.putUInt(maps::version + 2,
                    (uint32_t(s.l) << 16) | (s.s << 8) | s.p);
    }
    if (bright)
      uiNow.brightness = constrain(uiNow.brightness + bright, 1, 12);
    announce();
  }
  if ((m.step != ui::Board || m.quarter >= 0 || uiNow.probe >= 0) &&
      now - touched > 60000) {
    m.cancel();
    uiNow.probe = -1;
    announce();
  }
  if (now - last >= 50) {
    last = now;
    xQueuePeek(powerQ, &power, 0);
    xQueuePeek(frames, &view, 0);
    bool valid = fresh(view, uiNow, now);
    digitalWrite(10, WiFi.status() == WL_CONNECTED);
    digitalWrite(11, valid);
    const char *label = power.fault        ? "FAULT"
                        : !BENCH_QUALIFIED ? "LOCK"
                        : power.running    ? "ON"
                                           : "OFF";
    if (rendered != uiNow.stamp || prevRx != view.received ||
        wasFresh != valid || label != before) {
      if (uiNow.probe < 0)
        panel.render(m, valid ? &view : nullptr, label);
      else {
        int j = 0, index = uiNow.probe;
        while (j < 7 && index >= R07_LED_COUNTS[j]) {
          index -= R07_LED_COUNTS[j];
          j++;
        }
        char info[44];
        snprintf(info, sizeof(info), "CHAIN %d  INDEX %d", j + 1, index);
        memset(panel.buf, 0, sizeof(panel.buf));
        panel.text(2, 1,
                   uiNow.walkLine < 0 ? "WIRING ORDER"
                                      : maps::routes[uiNow.walkLine].name);
        panel.text(212, 1, label);
        panel.title(info, 16);
        if (uiNow.walkLine >= 0) {
          char step[44];
          snprintf(step, sizeof(step), "STEP %u / %u    PRESS FOR NEXT LINE",
                   uiNow.walkPos + 1, maps::routes[uiNow.walkLine].nw);
          panel.text(2, 39, step);
          panel.text(2, 54, "MODE FOR WIRING / HOLD DIAL TO EXIT");
        } else {
          panel.text(2, 39, "TURN FOR LED / PRESS FOR NEXT CHAIN");
          panel.text(2, 54, "MODE TO EXIT");
        }
        Serial.println(info);
      }
      if (FITTED_OLED)
        refreshPanel();
      rendered = uiNow.stamp;
      prevRx = view.received;
      wasFresh = valid;
      before = label;
    }
  }
  delay(1);
}
