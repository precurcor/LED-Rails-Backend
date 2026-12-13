# R10 controller and deployment

## Build and connect

The target is the ESP32-S3FN8 with 8 MB quad flash. The project uses the Arduino framework and PlatformIO's ESP32-S3 board definition as a build target. R10 is custom hardware. Do not substitute an octal memory variant. This package contains source only.

1. Copy **firmware/include/Local.example.h** to **firmware/include/Local.h**. Keep Local.h private. Start with the panel and both banks disabled. The default build also works without Local.h.
2. Enter the Wi-Fi SSID and password, the computer's private LAN URL with port 8765 and no trailing slash, and a random board token. The board never needs Transport Victoria's API key.
3. Run the server on a trusted isolated network. The example below creates a fresh token in a PowerShell session. Place that same token in BOARD_TOKEN before building. Retain it privately across restarts or update the board when you change it. Omit --live to run with scheduled data.

~~~powershell
$env:TRACKER_TOKEN = python -c "import secrets;print(secrets.token_hex(24))"
$env:TRACKER_TOKEN
python start.py --lan --live
~~~

The browser and health pages stay local. Remote clients can request only authenticated frames. The LAN endpoint uses plain HTTP. The bearer token and CRC do not encrypt traffic. Do not expose the service on the public internet. The phone or board must be on the same trusted network.

4. Choose option 4 in Start-Tracker.cmd or use the commands below. Building does not flash anything.

~~~sh
python -m pip install "platformio>=6.1,<7"
python -m platformio run -d firmware
~~~

Use the full output of a successful PlatformIO build for commissioning. The diagnostic serial console runs at 115200. Verify the USB boot, reset and power arrangements against the R10 schematic before attaching power. USB data alone does not supply the map's LED load.

## Hardware interfaces

| Function | ESP32-S3 GPIO | Behaviour |
|---|---|---|
| Chains 1 to 8 | 37, 33, 47, 35, 38, 39, 34, 36 | GRB data in physical index order |
| Number of pixels | 426, 366, 305, 602, 383, 324, 125, 42 | 2,573 total |
| LED power | 42, 41, 48 | Bank 1 enable, bank 2 enable, active-low buffer enable |
| Current monitors | 5, 6 | Filtered eFuse IMON signals |
| Encoder | 1, 2, 4 | A, B and active-low press |
| Controls | 7, 8, 9 | Dim, brighten and mode |
| Status | 10, 11 | Wi-Fi and fresh server frame |
| OLED | 12, 13, 14, 17, 18, 21 | Clock, MOSI, CS, DC, reset and boost enable |

The pin definitions are from the R10 schematic. Use the supplied GPIO-map.csv and hardware-pins.h when checking assembly. ENCODER_SIGN reverses the physical direction if A and B are opposite the preview. ENCODER_COUNTS is 4 by default and can be set to 2 for a different detent pattern. Confirm one detent equals one step. The firmware times out of a selection after 60 seconds or cancels on a long press.

From the normal map, hold the encoder for 900 ms to enter **Day view**. The display starts at the previous quarter-hour of the last valid server clock, or 08:30 until the clock is available. Turn one detent per quarter-hour. The cursor cycles through 00:00 to 23:45 on the same Melbourne date. A short press returns to normal service. A second hold or 60 seconds of inactivity also exits. The preview does not change the saved route or platform. It requires a running Studio 5 server. A frame for another slot is ignored, so rapid scrolling can briefly leave the map blank while it updates.

The first short Mode press steps along the saved line. Turn to move one LED and press the dial to select the next line. A second Mode press switches to physical wiring order. Turn to step through the serial addresses and press the dial to jump to the next chain. The third Mode press or a long dial press exits diagnostics. Compare the chain and zero-based index on the OLED or serial output with Studio. The full trip-pattern browser and numbered track runs are available on the computer.

The encoder starts with Lilydale and offers 21 destinations. The station step stops at each end. A mapped platform lights one catalogue entry. All 527 current choices resolve. Future unassigned choices use sentinel 65535 and a zero light count. The firmware never sends this sentinel as a pixel index. The physical selector marks shared LEDs and missing timetable assignments. Southern Cross starts on P9 with the included schedule. All platforms lights every LED within that station. The new catalogue signature keeps the old selection from being interpreted as a different route. Rebuild the firmware and viewer together after changing platform assignments.


## Limits that matter before hardware testing

**The supplied build keeps the banks off.** The ADC inputs indicate current. They cannot prove that the 5 V rail is at the correct voltage. Both PGOOD pins are unconnected on R10. An ESP32 die reading cannot replace direct temperature measurements at the buck, LDO, eFuses and nearby copper.

- Have the assembler or a suitably equipped electronics lab verify the supply rails, short-circuit protection, actual idle draw, monitor scaling, startup transients, optical orientation and thermals on the finished assembly. Use a current-limited supply. Do not fabricate a passing IMON window. BANK_MIN_MV and BANK_MAX_MV are **measured ADC pin millivolts** for each bank, including tolerance. BENCH_QUALIFIED should stay false until current, voltage, thermal and startup limits have been independently established.
- The R10 frame model assumes 400 µA per unlit device and 5.5 mA per active colour channel, with a 600 mA logic allowance and a 2 A combined policy. Its separate average bank limits are 800 and 600 mA. These are assumptions for initial qualification. A measured idle load above budget cannot be repaired by reducing brightness. The guard rejects broad patterns even at low PWM duty. The backend uses at most 145 and 167 simultaneous colour channels per bank per group. Line selection retains a point at every station, with intermediate points sampled to fit.
- Once qualified, a deliberate mode hold requests startup after ten seconds of valid die readings at or below 55 °C. A hold during running requests shutdown. A thermal or power fault requires acknowledgement after recovery and a separate start request. Persistent driver faults require recovery and reset. The R10 watchdog, thermal guard and bank state machine run independently of networking. The controller disables the banks at the conserve threshold, 65 °C, and latches a thermal shutdown at 75 °C or on invalid readings. Software cannot guarantee these actions if the MCU, sensing or external hardware fails.
- Bank startup waits at least 25 ms per bank and requires valid settled signals. A black frame must latch on all eight chains before visible output. The RMT transmitter uses nominal 800 kbit/s GRB with 320 µs inter-chain reset time. Test waveform timing, colour order and latching at the far end of the longest chain. Output is blanked between groups. Some transition flicker is possible. A stale server response clears train lights after 16 seconds. The local selector and chain diagnostic are independent of the server.
- FITTED_OLED controls the optional 256 × 64 SSD1362 display. Only enable it after the fitted panel, flex orientation, supply voltages and boost sequencing have been checked. The driver uses four-wire SPI, 4-bit pixels and command ADh with 9Eh because R10 leaves IREF unconnected. Confirm scan direction, brightness and contrast on the glass. This setting has no effect on the LED power lock.

## Protocol

The local JSON endpoint is /api/state?line=BEG&station=BEG&platform=2. Remove the platform parameter for all platforms. Browser and board selections are independent. To inspect a compact board response use /frame?line=BEG&station=BEG&platform=2&page=0. Requests use zero-based pages. Response page numbers start at one.

Append &quarter=0 through &quarter=95 to either endpoint for schedule-only positions at the requested time. During preview the map source is Q followed by the slot number, or X followed by the slot number outside calendar coverage. The controller verifies the slot and clock before accepting the frame. Normal requests omit the parameter. Each controller keeps its own time cursor.

Each plain-text frame begins with version V1, catalogue signature, route, station, platform, clock, map source and group counters. D rows carry departures. P rows carry a flat physical index and three channel values. The Z trailer is CRC-32 over every preceding byte, including the last newline. The receiver checks length, checksum, identity, current selection, duplicates, ranges and row counts before publishing a frame. The frame limiter still runs locally after brightness changes.

The network task polls independently of encoder input and the 5 ms power supervisor. If a timetable refresh changes the catalogue, regenerate the project and rebuild both ends. Only the server needs the overrides file.
