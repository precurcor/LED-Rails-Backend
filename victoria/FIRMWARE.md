# R10 firmware and desktop simulation with alternate LED timing

**Locked engineering candidate.** Keep the LED banks and OLED boost disabled until the fitted parts, supply and timing are qualified. The alternate pulse train uses the [Xinglight December 2025 data sheet, page 8](https://www.xinglight.cn/uploadfile/202512/60ccf0c0db4a258.pdf#page=8). Verify the exact LED order code and lot with the supplier.

The same C++ application drives the ESP32-S3FN8 build and the desktop controller. The desktop runs peripheral models. It can verify a frame, a rendered image and the sequence of transmissions. Electrical margins, temperature, physical encoder behaviour and panel orientation still need measurements on an assembled board.

## What to expect

Hold the encoder for 900 ms from the map to enter **Day view**. The last fresh Melbourne clock sets the starting minute, with 08:30 as the fallback. Each detent advances or reverses ten seconds on the selected Melbourne timetable day. Six clicks make one minute. The dial wraps at midnight and a direct time seek sets a new anchor. Several trains can move together, and a stationary train can keep its lamp through consecutive clicks.

ENC_SW1 uses the [Alps EC11E15244G1](https://tech.alpsalpine.com/e/products/detail/EC11E15244G1/) with 15 quadrature cycles and 30 detents per revolution. That gives two transitions per click and five timetable minutes per full turn. See the [Alps output waveform on page 7](https://www.tme.com/Document/947fff760d3e8051ff1d91b3169c392a/ALPS-EC11.pdf#page=7). If upgrading an existing private Local.h, set ENCODER_COUNTS to 2 for this part. Confirm sign and count mechanically on assembly.

A full display write occupies 16.384 ms at 4 MHz. The firmware samples both contacts during that write after each 256-byte burst, every 512 µs of nominal wire time. Chip-select stays active. This prevents the write from masking two edges in a fast turn. The host tests drive both directions at 5 and 10 ms per edge. Interrupt delays, actual contact bounce and missed physical edges still need measurement.

Fast turns enter a first-in, first-out queue. The controller waits for the requested frame to reach the OLED renderer and, if the banks are running, for all its LED writes to finish. A turn in the other direction follows the already queued turns. The buffer holds 64 waiting detents plus the active request. At capacity, further turns are discarded with a serial warning. A running controller displays **FULL** until space is available. A brief press, another hold or 60 seconds without input exits and clears pending detents. The saved station and platform are unchanged.

The last received map stays visible while a replacement is pending. Its original 16-second expiry still applies. A delayed, rejected or mismatched response cannot extend that deadline. The OLED shows **HH:MM:SS** from the validated preview packet or **--:--:--** while waiting. Departures use measured text widths, compact labels and a narrow font when necessary. **L** means a live departure time, **T** a timetable time and **CL** City Loop.

A short encoder press from the normal map opens the line, station and platform selector. The 21-line list starts at Lilydale. Station selection stops at each end. At a station the first scheduled, assigned platform opens first. Southern Cross starts on P9 with this timetable. All 527 numbered options resolve to a lamp, including 13 options that share lamps. **All platforms** lights all station LEDs. A long hold cancels a selection.

A short MODE press opens the saved line's printed route. Turn to walk one physical position and press the dial to change line. The next MODE press opens wiring order. Turn to step a serial address and press the dial to jump to the next chain. MODE again or a long dial press returns to the map.

## Frame contract

Use the matching backend and controller together. The catalogue remains `8000b59230fa4e2a`. The updated V1 contract accepts **one complete scene per packet**. Old rotating pages and old preview tokens fail validation.

- A normal request looks like `/frame?line=BEG&station=BEG&platform=2&page=0`. Omit the platform or leave it empty for all platforms. The local JSON equivalent uses `/api/state`.
- Day view appends `&quarter=510&event=-1&step=10` for 08:29:50, one click before the 08:30 anchor. Despite its legacy name, `quarter` ranges from 0 to 1439 minutes after midnight. A signed `event` counts detents up to ±2,000,000. Normal requests omit all three values.
- The header is `V1|catalogue|line|station|platform|HH:MM|source|1|1`. The all-platforms token is `-`. Normal sources are `SCHEDULE`, `GPS`, `MIXED` and `EXPIRED`. Day view echoes both cursor fields, for example `Q510@-1T`. The T suffix identifies ten-second intervals. An expired timetable uses `X` in place of `Q`. The controller computes seconds since midnight as `(60 × quarter + 10 × event) modulo 86400` and rejects every packet with a mismatched minute, detent, or missing suffix. For unavailable times, an empty X preview shows TIME UNAVAILABLE. The dial can continue stepping.
- Up to three `D` departure rows precede up to 312 `P` pixel rows. Departure times use a 24-hour clock and minutes range from 0 to 481. Destination and via fields allow 31 printable ASCII characters each, platform seven. Each pixel has a unique index from 0 to 2572 and RGB channels from 0 to 12. Omit unlit pixels.
- The final `Z` row holds eight lowercase hexadecimal CRC-32 digits over the preceding bytes including the last newline. The whole message is at most 6,100 bytes. The parser rejects missing fields, duplicate indices, malformed clocks, wrong selections, invalid source and cursor combinations, partial pages and bad checksums. The HTTP task checks that the selection is still current before publishing.
- Server updates normally wait 3.5 seconds between requests. Selection and cursor changes short-circuit that wait. Wireless delay can slow playback. The encoder queue preserves the order of registered detents until it fills.

## LED updates and limits

The board has eight serial chains and one RMT transmitter. The smallest addressable transfer here is a complete chain. Each 40 MHz RMT tick is 25 ns. Each chain carries GRB words and has a 320 µs reset gap. One write to each of the 2,573 LEDs takes 82.8376 ms in the zero-overhead model. Previously latched pixels keep their output during transmission.

| Quantity | Candidate | Manufacturer limits, page 8 |
|---|---:|---:|
| Zero high | 14 ticks, 350 ns | ≥300 ns |
| Zero low | 38 ticks, 950 ns | ≥900 ns and <20 µs |
| One high | 38 ticks, 950 ns | ≥900 ns |
| One low | 14 ticks, 350 ns | ≥300 ns and <20 µs |
| Bit period | 52 ticks, 1,300 ns | ≥1,200 ns |
| Reset low | 320 µs | >200 µs |

The 1,250 ns period with a 950 ns one-high interval would leave 300 ns low and no nominal margin. The 1,300 ns period leaves 50 ns nominal width margin for every high and low. At 24 bits per pixel each pixel takes 31.2 µs. The host assumes a digital latch at 201 µs and flags a programmed reset shorter than 300 µs. The actual receiver threshold, propagation and supply sensitivity need oscilloscope measurements. Test the longest paths, both logic levels, Wi-Fi load and startup.

1. Each power-up still sends a black frame to every chain before enabling visible patterns. During ordinary changes there is no blanket black sweep.
2. The application applies brightness and the frame guard. Before a transition it also bounds each pixel by the larger number of active channels and the largest channel duty of the two states. Checking that conservative image protects mixed old/new chains and partially latched prefixes under the whole-pixel latch assumption.
3. With enough headroom, incoming lamps turn on first. Outgoing lamps turn off on later writes. A 420 µs wait plus the shortest complete transfer gives at least 2 ms nominal spacing between consecutive handoff latches. Longer chains and additional writes can lengthen the overlap substantially.
4. Under pressure, the controller retains each persistent lamp. It tries to keep an outgoing and incoming lamp on each changing chain, using their strongest original component alone if necessary. It checks every intermediate transfer. A chain with no spare channel may briefly lose its last outgoing lamp. In that case the peak guard takes precedence. Up to four complete passes plus one 420 µs wait take 331.7704 ms before CPU overhead.
5. Power loss, thermal shutdown, invalid monitor feedback, a driver failure, an over-budget frame or stale data can still remove illumination. The controller checks the power cycle before each chain write and disables output before dropping the banks on a protection fault.

The model assumes 400 µA idle per LED, 5.5 mA per active colour channel and 600 mA for logic. It enforces a 2 A combined policy, 800/600 mA average bank limits, a 1.4 A peak per bank and a 60 mA local dynamic limit. Under those assumptions the bank peak ceilings are 149 and 172 simultaneously active channels. Lower PWM duty alone cannot reduce the assumed coincident on-edge count. The backend targets 145 and 167 channels, prioritises distinct train positions and adds colour components with remaining capacity. Extreme crowding may hide positions. Review the visibility counts with the scene.

## Hardware and commissioning

**The supplied physical build keeps both banks and the OLED boost disabled.** The virtual bench flags apply only in the desktop process. The default firmware can be built without private settings. The target uses 8 MB quad flash. Use the ESP32-S3 board definition in the supplied PlatformIO project.

| Function | ESP32-S3 GPIO |
|---|---|
| Chains 1–8, in order | 37, 33, 47, 35, 38, 39, 34, 36 |
| Bank 1 and 2 enables | 42, 41 |
| Active-low output enable | 48 |
| Bank current monitor inputs | 5, 6 |
| Encoder A, B and push | 1, 2, 4 |
| Dim, brighten and MODE | 7, 8, 9 |
| Wi-Fi and fresh frame status | 10, 11 |
| OLED clock, data, CS, DC, reset and boost | 12, 13, 14, 17, 18, 21 |
| USB presence | 40 |

Compare the supplied GPIO-map.csv, hardware-pins.h and native R10 schematic before commissioning. ENCODER_COUNTS accepts two or four valid transitions per detent and ENCODER_SIGN sets the direction. The SSD1362 uses 256 × 64 pixels, four-bit grayscale and four-wire SPI. The configured ADh/9Eh combination selects internal IREF on the board's unconnected IREF pin. Confirm optical orientation, brightness, supply sequence, signal timing and colour order on the actual hardware.

The monitor inputs indicate current. Neither PGOOD signal is connected. Physical rail voltages and regulator temperatures need independent measurement. Keep BENCH_QUALIFIED false pending electrical qualification, including idle draw, current-monitor calibration, startup transients, thermal tests and far-end latch timing. BANK_MIN_MV and BANK_MAX_MV refer to measured ADC pin millivolts. The ESP32 die sensor cannot establish buck, LDO, eFuse or copper temperature.

After qualification, startup requires ten seconds of valid die readings at or below 55 °C and a deliberate MODE hold. Each bank has at least 25 ms to settle and must pass its monitor checks. The supervisor runs every 5 ms. A MODE hold while running requests shutdown. At 65 °C the controller disables the banks. At 75 °C or on invalid input the thermal protection latches. After recovery, acknowledgement and a separate start request are required. Persistent driver faults may require a reset.

## Build and connect

From the folder containing `firmware`, build with the following commands. Building does not flash the board.

~~~sh
python -m pip install "platformio>=6.1,<7"
python -m platformio run -d firmware
~~~

For hardware networking, copy `firmware/include/Local.example.h` to private `Local.h` in the same directory. Set the SSID, Wi-Fi password, LAN server URL without a trailing slash and a private board token of at least 24 characters. Transport Victoria credentials stay on the backend. Keep the hardware enables off until qualified.

Only the separate backend repository's `victoria` directory supplies `start.py`. For its trusted-LAN mode set TRACKER_TOKEN to the same private value as BOARD_TOKEN and run `python start.py --lan`. Add `--live` when using authenticated feeds. Only the frame endpoint is available remotely. Its plain HTTP bearer token and CRC provide no traffic encryption. Use a trusted private network. The desktop simulator does not require LAN mode or a board token.
