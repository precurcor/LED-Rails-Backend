# Studio 4 verification · R9 · 13 December 2026

This release keeps R9 artwork, physical wiring, LED positions, references and bank assignments unchanged. The changes affect how the software uses those addresses. It is a simulator and firmware source release. No board was flashed or measured.

## Checks on the included data

| Check | Result |
|---|---|
| Wiring | 2,572 unique physical LEDs on eight chains. All 2,564 consecutive DOUT to DIN links matched the R9 connection file. |
| Original design | The compiler follows the lane pairs in 751 edges across 737 nodes. It checks node coordinates against the LED manifest, keeps unlit ports and uses the original curve handles where available. A crossing only joins the tracks when the source graph connects the ports. |
| Sections | 1,309 complete alternatives across 332 sections. The tests reconstruct each path using edge IDs, direction, lane and the intermediate LEDs. All 664 default directional paths passed 1,001 slider positions each. The two reported failures were also swept in Chromium. |
| Platform tester | 322 locations and 697 station LEDs. Splitting the through lights at Carlsruhe and merging duplicate sections gives 328 pairs of adjacent locations and 2,394 directed track alternatives. All 4,162 ordered combinations of neighbouring station LEDs were checked against the direct connections. |
| Pair coverage | A separate forward reachability check covered all 483,932 ordered pairs of LEDs at different locations. It found 436,106 continuous pairs and 47,826 requiring a platform change. Each count includes both directions. The test respects the printed port at every unlit junction. The path solver independently passed 3,366 checks of selected track options including long cross-state paths, exact reversals and transfers. |
| Day view | All 96 offline frames matched schedule-only server results for 14 December. The embedded index has 58,988 pickup events including next-morning lookahead. The tests prohibit a live lookup, verify the slot and clock on every page, check sample PID departures across midnight and reject out-of-range inputs. |
| Diagnostic coverage | All 2,572 logical test numbers appear exactly once in 140 runs. A test checks every neighbouring step against connected track evidence, including continuations at unlit ports. D1432, D4666 and D5401 are one-sided or unused ports in the supplied geometry. These are individually testable. The graph alone cannot diagnose a physical LED failure. |
| Encoder | All 21 printed routes have continuous port assignments. The dial reaches 321 locations, including Showgrounds and Flemington Racecourse. Carlsruhe is through-only. The timetable has 31 service families. |
| Platforms | 524 published numbers and three event choices. All 527 selections exercised in the browser across 321 selectable stations. Five numbers share two lights. Eight have no R9 indicator. The verification script independently matched all 319 current parent records and checked the 524 stop numbers against the original DTP archive. See PLATFORMS.md. |
| Trains | All 1,255 distinct route and successive-call pairs and all 811 distinct ordered trip patterns in the included timetable have continuous paths. The test checks every intermediate port and both ends of each interpolation against the dwell LED. |
| Remaining differences | 7 of 13,359 calls across those patterns cannot use the preferred platform lamp along the chosen continuous path. Mooroolbark accounts for three, Flinders Street two and Caulfield two. Each pattern is counted once, regardless of frequency. Unnumbered stops are excluded from the mismatch count. This statistic does not measure real-world accuracy. |
| Peak replay | Monday 14 December 2026 at 08:30 Melbourne time gives 227 scheduled trains at 225 distinct LED positions. Three groups of 109, 73 and 43 positions satisfy the existing display budget. Collocated trains share a lamp. |
| Tests | 29 Python tests cover connectivity, logical numbers, trip patterns, platform selections, feed handling, dates, the local server, corrections and CRCs. Desktop C++ tests exercised the encoder, all 21 line patterns, the platform LED arrays, the frame limiter, the PID buffer and six complete backend frames including three timetable frames and wrong-slot rejection. The dial test stepped all 96 quarter-hours forward and backward. |
| Browser | Chromium checked the standalone file, HTTP mode, both directions, saved selections, single and all platforms, complete path selection, trip playback, JSON validation, test number lookup, reference lookup, desktop and 390 px width. A local synthetic data source exercised the five-feed Live API button, Metro alerts, rapid quarter-hour changes in the preview, return to live mode and return to timetable. |
| Target | The ESP32-S3 GCC 14.2 front end emitted Xtensa assembly for main.cpp with the Arduino ESP32 2.0.17 headers. Two SDK section attributes conflicted. Windows reported DLL relocation error 623 for the regular Xtensa compiler driver, assembler and linker. No linked firmware or boot verification is included. |

## Limits and interpretation

data/continuity-review.csv lists each remaining platform conflict with the trip pattern number and both references. Choose the same service and pattern under **LED test → Timetabled trip**. A moving train stays on the connected track even where a preferred platform LED sits across a switch. The PID retains the platform published for the call. The selector uses the station's platform mapping. A platform-only edit may improve one pattern and worsen another, so regenerate and compare this CSV after editing.

The new platform tester uses equal steps and physical track geometry. It omits paths that revisit a station and retains only the fewest transfers for each station sequence. A route can involve a direction reversal. These are diagnostic paths. No service availability is inferred from them. The previous Ringwood assignment was replaced after testing the two alternatives.

In the separate single-section editor, geographic progress is interpolated against the chosen drawn route. GTFS geometry is available for 330 sections. The other two use estimated geometry. Intermediate LED distances are schematic. Express services traverse the intervening track. Real GPS samples can skip LEDs, especially at speed. The equal-step Play control is a diagnostic.

The backend checks freshness, feed identity and proximity. A missing or stale vehicle feed falls back to schedule estimates for that operator. It does not fill in individual vehicles missing from a partially populated feed. Alert text is advisory. Actual authenticated responses, service quality, platform allocations and hardware performance remain unverified. Simulation cannot establish power delivery, thermal margins, radio performance or optical alignment.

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
tests/generated/check tests/generated/frame*.txt tests/generated/day*.txt
c++ -std=c++17 -Ifirmware/include tests/GuardTests.cpp -o tests/generated/frames
tests/generated/frames
c++ -std=c++17 -Ifirmware/include tests/ThermalTests.cpp -o tests/generated/thermal
tests/generated/thermal
c++ -std=c++17 -Ifirmware/include tests/BankTests.cpp -o tests/generated/banks
tests/generated/banks
~~~

The board compiler reads the R9 manifest, the connection list, stations, a reduced copy of the design graph and Kea's Melbourne block file from tools/inputs. It regenerated the included board.json identically. For a changed design or feed, rebuild board.json as needed, then run refresh.py and prepare.py in that order. The included regression fixtures and expected counts refer specifically to this release. The R9 address signature is 8215dcfa23814cf2. The navigation catalogue is d8774ad3d530c13b.

## Credits and primary references

- [Jay's R9 hardware base](https://github.com/precurcor/Victoria-Live-Train-Map), [LED-Rails firmware](https://github.com/precurcor/LED-Rails-Firmware) and [LED-Rails backend](https://github.com/precurcor/LED-Rails-Backend). Original Melbourne map and block data by Chris Dirks, Kea Studios. The code in this package is distributed under GPL version 3, see LICENSE. The included Melbourne block file retains its MIT notice in Kea-LICENCE.txt. The map artwork and wiring come from Jay's R9 project. This independent adaptation does not imply endorsement.
- © State of Victoria, Department of Transport and Planning. [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule), resource 8af7737c-5c9e-4022-aa98-911aa04370a7, updated 11 December 2026, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Modifications include extraction of train modes, indexing, exclusion of replacement buses, station-ID reconciliation, simplified geometry and a scheduled replay. [GTFS Realtime](https://opendata.transport.vic.gov.au/dataset/gtfs-realtime) is an optional runtime source. No live capture is bundled.
- [Wongm's Rail Gallery, Flinders Street platform 2](https://railgallery.wongm.com/melbourne-suburban-pids/H115_6485.jpg.html) informed the original monochrome PID layout. No photograph is included.
- [Raystar REX025664A](https://www.raystar-optronics.com/oled-graphic-display-module/oled-grayscale.html) and [SSD1362 controller data sheet](https://www.orientdisplay.com/wp-content/uploads/2022/08/SSD1362_v1.0.pdf), particularly the internal IREF selection in section 9.1.11.
