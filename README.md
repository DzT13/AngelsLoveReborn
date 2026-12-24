# Angels Love Reborn

A local prototype of the English AO1 tutorial with independent browser players. The browser uses [REMAO](https://github.com/frankolivari/REMAO) for rendering, input, pathfinding and WebSocket events. [Angels Online Preservation](https://github.com/DzT13/Angels-Online-Preservation) runs all player sessions in one Python process. Both dependencies are pinned Git submodules.

[Launch roadmap and session tracker](ROADMAP.md) · [W02 local content demo](W02.md)

## Run locally

Use Git, 64-bit Python 3.12, a current desktop browser and a locally extracted English AO1 client. The tested client has 33 data and update packs. Point the server to the **folder containing data1.pak, update.pak and the numbered update packs including update26.pak**. Keep the packs intact. The original game executable can stay closed.

Clone with submodules. A GitHub source ZIP omits the dependencies.

~~~sh
git clone --recurse-submodules https://github.com/DzT13/AngelsLoveReborn.git
cd AngelsLoveReborn
~~~

If you already cloned the project, run `git submodule update --init --recursive` from its root.

### Windows PowerShell

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py --client "C:\Games\Angels Online"
~~~

### Linux or macOS

~~~sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py --client "/path/to/Angels Online"
~~~

Replace the example path with your local folder. Alternatively put that folder at `AO-Client/` and omit the client argument. Wait for the server address, then open **[http://127.0.0.1:8095](http://127.0.0.1:8095)**. Startup and the first visit to each map take longer while the server reads settings and builds its graphics cache. Use `--port 8096` if the default port is busy. Stop with Ctrl+C.

## Try the route

1. Name your angel and customize the live preview. Enter Guide Palace.
2. Click Raphael or use the guide buttons. The Interface Tutor is optional. Some original dialogue mentions desktop shortcuts. Use the on-screen buttons for the web version.
3. Choose Swordsman, Warrior, Bowman or Mage. Equip the gloves and shoes, then report back to Raphael.
4. Receive 10 gold and buy the exam document from the Angel Aide for 8 gold. Take it back to Raphael.
5. In the Fighting Palace, click a Little Slarm or use **Attack nearest**. Defeat two and speak to Raphael to enter Angel Lyceum.
6. Click the ground to explore. This prototype ends at arrival. **Restart** discards the current character.

Combat is a guided basic attack using server stats, monster HP and Preservation's death and quest credit logic. Enemies do not fight back. Only the tutorial's forward dialogue branches and selected NPCs are interactive. City quests and travel beyond the Lyceum are outside this test.

## Test two independent players (M01)

1. Start one server. Open [the local game](http://127.0.0.1:8095) in a normal window and the same URL in a private window or another browser profile. Two normal tabs share a cookie. Two private windows may also share one.
2. Create different characters and choose different professions. Each player has private maps and monsters, including a separate Angel Lyceum. Seeing each other in the city is planned for M02.
3. Leave the second player in dialogue. Click **Restart** in the first window and create a replacement. The second player's dialogue, equipment and progress should stay intact.
4. Refresh the second window to resume. A second tab in the same profile should report that the player is already active.

A temporary browser cookie identifies each player on the same host and port. Keep the private browsing session open to retain its cookie. The server keeps disconnected players in memory for 30 minutes. Losing the cookie prevents access to that character. Stopping Python clears all players. This build has no accounts or persistent saves.

## How it works

- **setup_local.py** mounts the local packs in numerical patch order, prepares a private server copy, copies lookup databases and extracts settings under the ignored .runtime directory. It shares the browser collision mask with Preservation and flips tile Y between coordinate systems. No client files, gameplay databases or generated caches are committed to this repository.
- **bridge.py** uses Preservation's character factory, Session, Servidor handlers and spawn packets. It translates a small allowlist of web actions into native calls. The browser receives stage, entity, movement, appearance and guide updates. The adapter controls lesson order, appearance, guided walking and simplified attacks.
- **player_sessions.py** grants one active connection per player. A reconnect keeps the character and room and gets a new connection and scene. The browser sends its random HttpOnly session cookie only on the WebSocket path.
- **run.py** serves the three maps and REMAO modules on loopback. It does not start Preservation's standalone TCP, file or patch services. Keep this prototype local and use only trusted client files.

If you change the dependency pins, stop the process and move the generated .runtime directory aside to rebuild the private copy. Keep your client folder outside that directory.

## Verification

Run the integration suite from the project root with the virtual environment active. Use the same client directory as above.

~~~sh
AO_CLIENT="/path/to/Angels Online" python -m unittest discover -s tests -v
~~~

In PowerShell, set the environment variable first.

~~~powershell
$env:AO_CLIENT = "C:\Games\Angels Online"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~

The suite checks connection ownership, session expiry, combat isolation, all four professions, server-side equipment and purchase results, the optional tutor, invalid actions, reconnects, movement validation, two kills and arrival on stage 41 at native tile (152, 74).

For the optional Chromium tests, leave the local server running. In a second terminal with the Python environment active, run the following.

~~~sh
python -m pip install playwright
python -m playwright install chromium
python tests/verify_m01.py
python tests/browser_smoke.py
~~~

The [M01 verifier](tests/verify_m01.py) checks duplicate tabs, reconnects and character replacement with two independent players. A second pair completes both tutorials and reconnects in Angel Lyceum. The smoke test checks the preview, follows the Swordsman route and waits for assets on all three maps. Both use temporary browser profiles. Add `--port 8096` to either command if the server uses that port.

### W01 Windows cache check

Stop the local game server first. Run this from the repository root in PowerShell with the Python 3.12 environment from setup. The first two commands install the optional browser test tools once.

~~~powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe tests\verify_w01.py --client "C:\Games\Angels Online"
~~~

Use the same client folder as for normal play. The check starts its own loopback server, bypasses the browser cache and uses temporary image caches under .runtime. It leaves your normal graphics cache in place. Use a different port with `--port 8096` if needed.

Each of 10 rounds requests images and JSON together for the cursor aliases, object and five sprites from the Windows report. Chromium decodes the PNGs and compares their dimensions with the metadata. The first pass fills an empty cache. The second must reuse those files without rewriting them. A separate empty cache is used for one full tutorial run.

The updated verifier separates the server listener from Windows Proactor subprocess handling and reports callback failures. A passing run prints **Pair 10/10 passed (cold and warm)** and **W01 asset replay and tutorial passed.** Record the OS, Python version, commit and result in the [tracker](ROADMAP.md). On failure, include the affected asset and error code after removing personal paths.

To run just the synthetic concurrency and permission tests without the game installation or Playwright, use the following in the virtual environment.

~~~sh
python -m unittest discover -s tests -p test_asset_cache.py -v
~~~
