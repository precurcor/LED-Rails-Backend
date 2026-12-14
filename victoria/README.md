# Victorian Train Tracker · Studio 5 for R10

[R10.4 hardware](https://github.com/precurcor/Victoria-Live-Train-Map/tree/victoria-r10/victoria/R10.4) uses the same 2,573 LED addresses and GPIO assignments. Pair the R10.2 ten-second [controller](https://github.com/precurcor/LED-Rails-Firmware/tree/victoria-r10/victoria) with this server. The firmware keeps both LED banks and OLED boost disabled until commissioning.

[Project handoff and remaining work](https://github.com/precurcor/Victoria-Live-Train-Map/blob/victoria-r10/victoria/HANDOFF.md) · [Platform findings](PLATFORMS.md) · [Station audit](data/station-audit.csv) · [Platform audit](data/platform-audit.csv)

## Start here

Open the victoria folder in your clone or extract the release to a writable folder. On Windows, install Python 3.11 or later if needed and open **Start-Tracker.cmd**. Choose **1**, or wait five seconds. The first launch installs the packages in requirements.txt into a local virtual environment. Leave the terminal open while you use [Studio](http://127.0.0.1:8765). Stop the server with Ctrl+C.

For a quick offline check, double-click **Victorian-Tracker-Studio.html**. It opens at 08:30 on Monday 14 December 2026 and holds a single scene. Hold the dial or press T to browse 8,640 time slots. The map editor and its platform tester work offline. The local server adds a running clock and live data.

For other desktop systems, run the following from the extracted folder in a Python environment.

~~~sh
python -m pip install -r requirements.txt
python start.py
~~~

## Live data

Choose **Live API** in the locally served Studio window. Enter your private subscription key from [Transport Victoria](https://opendata.transport.vic.gov.au/dataset/gtfs-realtime) and click **Test five feeds**. The separately named Data Platform tokens are unnecessary here. The server sends only the KeyId credential header plus an application user agent, with redirects disabled. No credentials are included.

Each service uses matched position fixes, revised times and platforms where available, then its booked timetable. Never infer physical position accuracy from the source badge alone. Use the matching ten-second controller and backend together.

Choose Combined, GPS or Trip updates to compare each estimate. The strategy query is specific to each viewer. The board uses combined mode by default. Day requests use quarter=510&event=1&step=10 for 08:30:10. The T marker after the event number distinguishes the 10-second protocol.

Open feed details to see Metro and V/Line vehicle positions, both trip-update streams and Metro alerts. The server checks them every 30 seconds while connected. A failure on one feed leaves the others running. Authentication denials retry after five minutes. Trip and position records age out after 90 seconds. Alert headers may be up to ten minutes old and individual alert periods still apply. Vehicle positions can be live while the PID still uses scheduled times. TT indicates an estimate, LIVE an updated departure time and GPS a position feed. Metro alert headlines appear below the controls when they match the selection. A 401 or 403 indicates denied access. Verify gateway and network status. A 429 means the service is rate limiting requests.

**Timetable** disconnects the live feeds, discards pending results and clears the session key from the local feed manager. The source choice applies to all sessions and boards using that server. Switching source, station or platform does not require restarting. The key is never exported, sent to the ESP32 or saved in the selection. Avoid saving the key in browser autofill if prompted. The optional second launcher menu choice prompts for a key directly in the terminal.

The bundle includes the 11 December rail schedule covering 9 December 2026 to 14 March 2027. Coverage varies by service. Use launcher option 3 to refresh after stopping the server. From another shell use the following commands. A downloaded GTFS ZIP can also be supplied to refresh.py. Counts in VERIFICATION.md apply to the bundled data.

~~~sh
python refresh.py
python prepare.py
~~~

## Encoder

Press to start at Lilydale. Turn clockwise through Belgrave, Alamein, Glen Waverley, Bairnsdale, Cranbourne, Stony Point, Sandringham, Williamstown, Werribee, Warrnambool, Ararat, Maryborough, Swan Hill, Echuca, Flemington Racecourse, Shepparton, Albury, Upfield, Mernda and Hurstbridge. Turning back reverses the order. City Loop and short workings remain in the timetable.

Press again to begin at the city end. The station cursor visits the printed stops, including places that an express train skips. At either end it stops. Select **Cranbourne** to check Town Hall, Anzac, Hawksburn, Toorak, Armadale and Malvern. The Bairnsdale path includes Pakenham and Traralgon. Stony Point includes the Frankston approach. The station list is for finding a location on the board. The PID lists actual services at the chosen station and platform, including other lines.

Press to choose a platform. The first numbered platform with scheduled calls opens first. Southern Cross starts on P9. P1–8 share D1408. Brighton Beach P1 and P2 share D745. Flinders Street P10, P12 and P13 share D1422. The PID filters remain separate. Frankston now has three separate LEDs. All platforms lights every station LED and includes trains with no assigned number. This is the only passenger choice at 94 regional stops in this timetable.

### Browse a day

1. From the network view, hold the dial for about a second. In Studio you can also click **Day view** or press **T**. It opens at the last received clock minute. Holding the dial inside a selection menu still cancels that selection.
2. Turn one click or use the arrow buttons for ten seconds forward or back. Midnight wraps within the same day. Drag the time slider to move further. The highlighted positions and the departures for your saved station and platform change together.
3. Press the dial once to resume. Esc also works in Studio. The controller closes this mode after 60 seconds without input.

The standalone file uses the bundled Monday. The server and controller use the current Melbourne date and require a timetable covering that date. Day view uses only scheduled data. If you were watching live trains, other screens can continue using their feeds and your screen returns to its previous source when you exit. The same power-limited scene is used on the board. At busy times secondary colour channels give way to additional train markers. Remaining overflows are reported in the visibility data.

Studio 5 uses a new catalogue. Select your preferred platform again the first time you open this version.

## Check the map

Open **Map editor → Between stations**. Choose a starting station, its platform, a different destination station and its platform. The two platform menus also show the component references. At locations without a published number, pick a D reference directly. Unnumbered track lamps and the through-only lights at Carlsruhe are available for testing.

- **Station route** chooses which stations you pass through. **Track option** chooses the exact sequence of switches for that route. Use the arrows, enter an option number or expand the track choices to select a particular section. The stop list jumps to individual stations.
- Drag **Train position** or use **Previous** and **Next**. One step corresponds to one LED or a clearly marked platform change. **Play** advances automatically and pauses at a change. A gold ring shows the active LED. **Follow LED** keeps it in view and **Solo LED** hides the path and other route lights. **Reverse** retraces exactly the same switches.
- Try **Flinders Street P1 → Southern Cross P9**. Compare the direct track options in both directions. **East Richmond P2 → Burnley P4** follows five lights in either direction. Switch the starting platform to East Richmond P1 and check that the route pauses for a platform change.

This is a test of the printed network. The explorer lists paths without repeated stations, including every continuous track option for those paths. When a station sequence needs transfers it shows the combinations with the fewest changes along that sequence. A change can be at either endpoint. The slider leaves a blank step between disconnected tracks. Direction reversals are marked. Some combinations are physically linked on the map but have no scheduled train.

For the original distance slider, GTFS shape, 332 individual sections and adjustments, click **Edit one section**. Choose **Entire network** to list all sections. Return with **Platform tester**. On the Lilydale line, the standard Flinders Street to Southern Cross section reaches D2563 at 82.1%.

**Map editor → LED test** has four numbering options.

| Option | What it tests |
|---|---|
| Along the tracks | Step through one continuous route to each of the 21 destinations. |
| Timetabled trip | Inspect a particular pattern of calls from the schedule. Press Play for equal time per LED. A star flags a platform conflict. |
| All 2,573 LEDs | Use unique numbers #1 to #2573. The test stops before a change of run. Select another run to continue. |
| Physical wiring | Inspect the real DIN order on each of the eight chains. Crossing the map is expected in this mode. |

Search for **#120** for a logical test number or **D120** for a component reference. The readout shows both along with the chain and zero-based DIN address. The LED numbers in data/track-index.csv are independent of the physical board. The last three entries are diagnostic only.

### Corrections

Use **At station** to change the physical lamp for a particular feed stop. Use **Between stations → Edit one section** to choose an entire connected path in either direction and optionally adjust its interior distances. Distances in the edit fields always run from A to B. Apply the edit before changing points. The connected track is preferred on journeys where the adjoining sections can reach it. The route planner preserves track continuity first.

Edits are local to the tab. Export **overrides.json**, put it next to server.py, stop the server and run the following from the extracted folder. This rebuilds the HTML, trip previews and controller catalogue.

~~~sh
python prepare.py
python start.py
~~~

With the Windows launcher you can use the Python interpreter in .venv/Scripts. Rebuild the firmware when the catalogue changes. Keep a copy of your original overrides. Studio 1 section edits could mix disconnected LEDs and are rejected. R10 inserts D5502 at chain 3 index 268. Re-enter R9 corrections by LED reference. Renaming the signature of an old export would misaddress later pixels.

The firmware directory is a matching snapshot for local builds and tests. Edit controller sources in [LED-Rails-Firmware](https://github.com/precurcor/LED-Rails-Firmware/tree/victoria-r10/victoria). Read the project handoff before synchronising the two. For the ESP32-S3, read **FIRMWARE.md**. The supplied settings keep both LED banks and the OLED boost disabled pending hardware checks. **VERIFICATION.md** lists the checks, remaining limits and data credits.
