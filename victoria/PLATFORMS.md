# Platform assignments · Studio 5

The [per-platform audit](data/platform-audit.csv) lists the stop ID, position, recorded calls, original Kea match, R10 component and physical address for every choice. See [station coverage](data/station-audit.csv), [all candidates](data/platform-review.csv) and the [continuity exceptions](data/continuity-review.csv). An empty exception file with a header is the required result for the pinned schedule.

| Location | Passenger selection | Physical association |
|---|---|---|
| Southern Cross | P1 through P8 | D1408 shared. Keep the actual platform on the display. |
| Southern Cross | P9 through P14 | D1407 through D1402 in descending order. P9 is the first scheduled numbered option. |
| Southern Cross | P15 and P16 | D1401 and D1400, inferred from the regional tracks. |
| Flinders Street | P10, P12 and P13 | D1422 shared. Preserve three separate filters. |
| Brighton Beach | P1 and P2 | D745 shared. Stop 14274 exists in the inventory but had no P1 calls. |
| Brighton Beach | P3 | D746, unchanged. |
| Frankston | P1, P2 and P3 | D691 at the bottom, D5502 at the top, D692 in the middle on the straight track to Leawarra. |
| Regional stations with no published numbers | All platforms only | All physical lamps at the selected station. The editor can still inspect individual components. |

## Why Kea had one lamp at this end

In the original [MEL mapping](tools/inputs/MEL-trackBlocks.kml), the Southern Cross block 1408 lists stop **22187**, which matches P8. P1–7 have no entries on that block. The source maps the adjacent Metro platforms individually. Kea’s Melbourne configuration includes Metro and V/Line feeds. Its stops file supplies P9–14 and an unnumbered regional Southern Cross stop (20043). That feed structure is a plausible reason for grouping the regional end of the station. The KML alone does not establish how every live service was drawn. Only the author can confirm his design intent. The eight-way sharing is the Victorian adaptation.

The inventory uses the [DTP schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule) archived in December 2026. See [source hashes](data/source-audit.json). 319 matching parent records provide 524 numbered stops. Three event platform choices at Showgrounds and Flemington Racecourse complete the 527. Carlsruhe is a through location. The other 94 unnumbered stations serve regional routes. Mixed stations retain numbered selections as well as All platforms. A blank stop assignment is never evidence for a numbered departure. A light can be assigned even when there are no scheduled calls for that platform.

## Evidence and residual uncertainty

The [rules](tools/platforms.py) key an override to station, platform and exact stop ID. Keep the review notes on Ringwood, Coolaroo, Broadmeadows, Showgrounds, Hawksburn, Toorak and Armadale. Inferred entries and shared lights remain map conventions. Topological continuity does not establish real signal or dispatch permission.

R10 adds crossovers to correct the City Loop departure at Flinders Street P2, Frankston services through Caulfield P2 and Lilydale services terminating at Mooroolbark P1. Frankston P2 branches to D690. The matching Kananook crossover allows working back towards the city. The five additions appear in the artwork and the graph. No path exception was suppressed. If the timetable changes, regenerate and inspect the full exception file.

The checks apply to the bundled dates. Use the newest verified timetable for operation. Live assignment is a separate question. Never fill a missing platform by copying a nearby station or selecting the first track.
