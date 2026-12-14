# Studio 5 verification · R10.4 hardware · 14 December 2026

The R10.2 software pair retains the R10 LED addressing and GPIO assignments. The tests below ran offline using the supplied December timetable.

| Check | R10.2 software result |
|---|---|
| Regeneration | All 2,565 LED links checked. Studio reproduced byte for byte. All 14 controller project files matched the firmware checkout. |
| Regression | All 36 Python tests and 3,390 sampled Node route options passed. |
| Ten-second replay | 8,640 scenes matched on 14 December 2026. Peaks were 241 trains, 233 lit positions and a 3,404-byte message for Lilydale with all platforms selected. |
| Power limiting | The guard hid up to 12 positions in 206 scenes and reduced colours for up to 196 positions in 6,353 scenes. |
| Native C++ tests | Six current frames matched the firmware examples. The controller rejected four legacy packets. Power, thermal and bank guard checks passed. |

These host checks do not establish target boot, actual current, LED signal integrity or OLED operation.

## Original R10 results · 13 December 2026

| Check | Result on the pinned data |
|---|---|
| Board / catalogue | 9f69f59c2ee33318 / 8000b59230fa4e2a. 2,573 lamps, eight chains and 2,565 consecutive links. |
| Published schedule | 53,355 trips, 905,500 calls including 770,869 numbered calls. 330 of 332 sections have GTFS shapes. |
| Platform audit | 321 passenger locations, 527 choices, 514 dedicated and 13 shared. 94 regional locations only offer All platforms. One additional through-only location. |
| Timetable continuity | 811 patterns and 13,359 calls within those patterns. Zero platform conflicts. |
| Track graph | 1,331 section walks. 2,570 physical lamps on complete station walks. D1432, D5401 and D4666 remain testable on the board index. |
| Tester | 698 physical endpoint LEDs, 2,422 directed arcs, 4,168 adjacent pairs. 437,258 of 485,322 directed endpoint pairs have continuous routes. Marked transfers cover the remainder. 3,390 sampled alternatives checked. |
| Regression | 30 Python tests. Node path and reversal checks. Desktop and mobile browser checks including all numbered selections and the day dial. |
| Firmware | Production C++ controller test with six scheduled frames, PID and controls. Three guard suites including 5,000 seeded input frames. Xtensa GCC 14.2 emitted assembly using Arduino headers with two SDK attribute warnings. Complete target link and boot remain open. |

These checks exercise the bundled timetable and test fixtures. No private key or live service was used. The graph represents paths printed on this map. Some physical station lamps are shared. [Platform decisions](PLATFORMS.md) records the reasoning. [Hardware verification brief](https://github.com/precurcor/Victoria-Live-Train-Map/blob/victoria-r10/victoria/SIMULATOR.md) defines work for a separate tool.

## Reproduce the checks

Run from the extracted root with the supplied December timetable. The path test uses Node.js 18 or later with no additional packages. The C++ examples use a C++17 compiler on Linux or macOS.

~~~sh
python -m pip install -r requirements.txt
python tools/board.py
python prepare.py
# Optional, using the original unmodified DTP archive
# python tools/verify_source.py /path/to/gtfs.zip
python -m unittest discover -s tests -v
node tests/paths.cjs
python tools/fixtures.py
c++ -std=c++17 -Ifirmware/include tests/controller.cpp -o tests/generated/check
tests/generated/check tests/generated/*.txt
c++ -std=c++17 -Ifirmware/include tests/GuardTests.cpp -o tests/generated/frames
tests/generated/frames
c++ -std=c++17 -Ifirmware/include tests/ThermalTests.cpp -o tests/generated/thermal
tests/generated/thermal
c++ -std=c++17 -Ifirmware/include tests/BankTests.cpp -o tests/generated/banks
tests/generated/banks
~~~

The board compiler reads the R10 manifest, the connection list, stations, a reduced copy of the design graph and Kea's Melbourne block file from tools/inputs. It regenerated the included board.json identically. For a changed design or feed, rebuild board.json as needed, then run refresh.py and prepare.py in that order. The included regression fixtures and expected counts refer specifically to this release. The R10 address signature is 9f69f59c2ee33318. The navigation catalogue is 8000b59230fa4e2a.

## Credits and primary references

- [Jay's R10 hardware base](https://github.com/precurcor/Victoria-Live-Train-Map), [LED-Rails firmware](https://github.com/precurcor/LED-Rails-Firmware) and [LED-Rails backend](https://github.com/precurcor/LED-Rails-Backend). Original Melbourne map and block data by Chris Dirks, Kea Studios. The code in this package is distributed under GPL version 3, see LICENSE. The included Melbourne block file retains its MIT notice in Kea-LICENCE.txt. The map artwork and wiring come from Jay's R10 project. This independent adaptation does not imply endorsement.
- © State of Victoria, Department of Transport and Planning. [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule), resource 8af7737c-5c9e-4022-aa98-911aa04370a7, updated 11 December 2026, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Modifications include extraction of train modes, indexing, exclusion of replacement buses, station-ID reconciliation, simplified geometry and a scheduled replay. [GTFS Realtime](https://opendata.transport.vic.gov.au/dataset/gtfs-realtime) is an optional runtime source. No live capture is bundled.
- [Wongm's Rail Gallery, Flinders Street platform 2](https://railgallery.wongm.com/melbourne-suburban-pids/H115_6485.jpg.html) informed the original monochrome PID layout. No photograph is included.
- [Raystar REX025664A](https://www.raystar-optronics.com/oled-graphic-display-module/oled-grayscale.html) and [SSD1362 controller data sheet](https://www.orientdisplay.com/wp-content/uploads/2022/08/SSD1362_v1.0.pdf), particularly the internal IREF selection in section 9.1.11.
