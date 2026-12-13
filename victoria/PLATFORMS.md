# Station and platform audit · Studio 4

**13 December 2026** · [322 station records](data/station-audit.csv) · [527 numbered choices](data/platform-audit.csv) · [Seven route exceptions](data/continuity-review.csv)

## What was checked

- The bundled [Transport Victoria GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule) was published on 11 December 2026. The two rail stops files match 319 station identities. All 524 numbered records at 225 stations agree with the application on parent station, stop ID and platform. Non-rail access points and replacement buses are excluded. [DTP describes the coverage of platform numbers](https://www.data.vic.gov.au/improving-platform-information-public-transport-timetables).
- The other three map locations are Showgrounds, Flemington Racecourse and Carlsruhe. The first two retain P1 and P1/P2 from the design records, consistent with [Transport Victoria event instructions](https://transport.vic.gov.au/news-and-resources/events-and-public-transport/public-transport-for-the-good-things). They have no ordinary calls in this timetable. Carlsruhe has two through LEDs and no station selection.
- The importer used to discard platforms without a call. It now includes 30 additional numbers, keeping station inventory and the train timetable separate. All 770,869 numbered calls across the timetable resolve to the same station and address as the selector. The other 134,631 calls have no number. V/Line station-only calls remain unallocated even at interchanges.
- The matcher now reads all quoted stop IDs in each Kea block. It requires the block to belong to that R9 station. Earlier code read the first stop ID only. The station-local match supplies 485 assignments including two event choices. Another 19 have one numbered platform and one lamp. Other decisions and exceptions are recorded in tools/platforms.py. The history of the board, schematic geometry, station coordinates and connected trip tests inform these decisions. They do not constitute physical inspection.
- Independent checks covered 527 platform selections on 321 selectable stations, every mapped lamp's chain and bank, 811 distinct timetable patterns and the eight physical chains. Reproduce the original stop file comparison using **python tools/verify_source.py path/to/gtfs.zip**. Compare data/source-audit.json against the input you used.

## What the dial means

| Indicator | Choices | Behaviour |
|---|---:|---|
| Individual | 514 | A single assigned LED. 489 of these have numbered timetable calls. |
| Shared | 5 | Flinders Street 10, 12 and 13 share D1422. Frankston 2 and 3 share D692. Each PID filter still uses its own stop. |
| Display only | 8 | Southern Cross 1–7 and Brighton Beach 1 have no separate R9 lamp. No substitute light is shown. They are unavailable as physical endpoints in Between stations. |

The dial starts at a platform with timed calls where possible. **No platform times** means there are no departures allocated to this number in the loaded timetable. Use **All platforms** to see station-level departures. In particular, 94 V/Line locations only supply station-level records. Numbering these from track count would be unreliable. A platform without scheduled assignments may still be a real platform.

## Three decisions worth reviewing

**Southern Cross** has nine R9 lights. [The official precinct plan](https://www.ptv.vic.gov.au/assets/PTV-default-site/Maps-and-Timetables-PDFs/Maps/Southern-Cross-Station-maps/Southern-Cross-Station-Precinct-map.pdf) distinguishes metropolitan and regional platforms. P9 through P14 retain D1407 through D1402 respectively. D1408 matches stop 22187 for P8. P15 and P16 are inferred from the western pair in the drawing as D1401 and D1400 respectively. The map cannot distinguish the A/B halves. The 9,231 V/Line calls at Southern Cross use stop 20043 without a number. P1 through P7 have no dedicated indicator. Choosing the station-wide view includes the unnumbered calls.

**Ringwood** now assigns P1 to D203, P2 to D204 and P3 to D205. Stops 12236 and 12237 are south to north in that order. The PCB has the same order at D203 and D204. The Kea hints had these two swapped. The R9 track from Heatherdale P2 reaches D204 but cannot reach D203. The correction removed 42 mismatches from the 811-pattern replay.

**Coolaroo** retains P2 at D5368. The older D1058 hint cannot continue to Roxburgh Park P2 on R9. The only continuous path from Broadmeadows P2 to Roxburgh Park P2 goes through D5368. Trying D1058 introduced 16 extra pattern mismatches. Treat this as a schematic mapping decision.

Other inferences are the extra track at Broadmeadows P3, the additional P3 and P4 tracks at Hawksburn, Toorak and Armadale, and the event lamp at Showgrounds. The CSV records each individual basis. Recheck any reassigned stops after service or track changes. Manual changes take precedence.

## Remaining differences

There are seven conflicts between an exact dwell platform and a continuous printed route across 13,359 calls counted once per distinct trip pattern. This differs from the count of calls in the full schedule. The selector identifies the requested platform. Train movement keeps the connected rail when both cannot be satisfied.

| Location | Cases | Requested | Connected |
|---|---:|---|---|
| Mooroolbark | 3 | P1 D216 | D217 |
| Flinders Street | 2 | P2 D1430 | D1431 |
| Caulfield | 2 | P2 D449 | D448 |

Use LED test → Timetabled trip with the pattern numbers from the exceptions CSV. Keep any proposed track changes separate until the silkscreen and real platform routing agree. This version changes no wiring.

Rail data © State of Victoria, Department of Transport and Planning, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Schedule data are filtered and adapted for the R9 schematic. Original Kea map credit and licence are retained.
