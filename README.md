# Angels Love Reborn

A local prototype of the English AO1 tutorial with private tutorial maps and a shared Angel Lyceum. The browser uses [REMAO](https://github.com/frankolivari/REMAO) for rendering, input, pathfinding and WebSocket events. [Angels Online Preservation](https://github.com/DzT13/Angels-Online-Preservation) runs all player sessions in one Python process. Both dependencies are pinned Git submodules.

[Launch roadmap and session tracker](ROADMAP.md) · [W02 local content demo](W02.md) · [UI01 interface explorer](UI01.md)

## Run locally

Use Git, 64-bit Python 3.12, a current desktop browser and a locally extracted English AO1 client. The tested client has 33 data and update packs. Point the server to the **folder containing data1.pak, update.pak and the numbered update packs including update26.pak**. Keep the packs intact. The original game executable can stay closed.

Clone with submodules. A GitHub source ZIP omits the dependencies.

~~~sh
git clone --recurse-submodules https://github.com/DzT13/AngelsLoveReborn.git
cd AngelsLoveReborn
~~~

If you already cloned the project, stop the previous server, run `git pull --ff-only` and `git submodule update --init --recursive` from its root. Read [Upgrading existing saves](#upgrading-existing-saves-p02) before launching. Returning accounts can skip `--invite`.

### Windows PowerShell

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py --invite
.\.venv\Scripts\python.exe run.py --client "$env:USERPROFILE\Downloads\Angels Online"
~~~

### Linux or macOS

~~~sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py --invite
.venv/bin/python run.py --client "/path/to/Angels Online"
~~~

Replace the example path with your local folder. Alternatively put that folder at `AO-Client/` and omit the client argument. Wait for the server address, then open **[http://127.0.0.1:8095](http://127.0.0.1:8095)**. Startup and the first visit to each map take longer while the server reads settings and builds its graphics cache. Use `--port 8096` if the default port is busy. Stop with Ctrl+C.

### Register or sign in (P01)

The `--invite` command prints one private code valid for 24 hours and exits. Use it once for each new account. Run the server with the same database. Open **Register with an invite**, enter a username, a unique test password and the code, then select **Create account**. Registration signs you in. Returning players only need **Sign in**. The server accepts 3–24 letters, digits or underscores starting with a letter for usernames, ignores username case and requires 12–128 characters for passwords.

**Upgrading from M04** — Before registering, keep your original database, browser profile, host and port. With an unclaimed M04 cookie, the registration form offers **Bring my existing local character into this account**. Check it to transfer that save once. Leaving it unchecked creates an empty slot and leaves the old save unclaimed. Transfer is available only during registration and requires that browser cookie. There is no password reset or recovery for lost M04 cookies.

Use **Sign out** to end a session without deleting the character. Signing in from another profile immediately takes over the same account and disconnects its previous session. Opening a second tab on the same cookie still reports an active player. Usernames and addresses are limited to 5 and 30 validly formed attempts per minute respectively, including successful ones. Wait a minute before trying again if limited.

Keep the server on loopback. It uses local HTTP. Use unique test credentials, keep invites and database files private and avoid sharing terminal logs that contain invitation codes.

## Try the route

1. Name your angel and customize the live preview. Enter Guide Palace.
2. Click Raphael or use the guide buttons. The Interface Tutor is optional. Some original dialogue mentions desktop shortcuts. Use the on-screen buttons for the web version.
3. Choose Swordsman, Warrior, Bowman or Mage. Equip the gloves and shoes, then report back to Raphael.
4. Receive 10 gold and buy the exam document from the Angel Aide for 8 gold. Take it back to Raphael.
5. In the Fighting Palace, click a Little Slarm or use **Attack nearest**. Defeat two and speak to Raphael to enter Angel Lyceum.
6. Click the ground to explore the city with other connected players. **Restart** discards the current character.

Combat is a guided basic attack using server stats, monster HP and Preservation's death and quest credit logic. Enemies do not fight back. Only the tutorial's forward dialogue branches and selected NPCs are interactive. City quests and travel beyond the Lyceum are outside this test.

## Test two players in Angel Lyceum (M01–M04)

1. Start one server. Open [the local game](http://127.0.0.1:8095) in a normal window and the same URL in a private window or another browser profile. Two normal tabs share a cookie. Two private windows may also share one.
2. Run `run.py --invite` with the same Python environment and database for each new player. Register or sign in to a **different account** in each window. Create characters with different names and professions. Finish both tutorials. Guide Palace and Fighting Palace stay private, including monsters, kills and rewards.
3. Keep the first player near the Lyceum entrance. When the second finishes loading, look for both names and appearances in each window. The second arrival should stand a few tiles from the first.
4. Walk a short distance in one window and watch from the other. Refresh the moving player's window. The same city walk should finish on its original schedule. Repeat with the other window.
5. Stand several tiles apart. Pick the same free spot between the players and click it in both windows. The first valid request reserves the path. Both windows should show one player arriving there and the other staying put. Try walking through the winner to a point beyond them. The server should reject that route.
6. Leave the two characters on different tiles. Wait for each walk to finish. Keep both windows open, stop Python with Ctrl+C and start it again with the same command. The browsers reconnect automatically after startup. Check both characters, their positions and the view from each window. Try moving again.
7. **Restart** inside the game deletes that player's saved character after confirmation. The other player stays in the city. A second tab in the same profile should report that the player is already active.

Movement runs at six tiles per second. Wait for the current walk to finish before choosing a new destination. The server reserves the entire city path until arrival, including diagonal corners. Paths that overlap at different times can still conflict. The server also checks walls and the 256-tile travel limit. If the browser still shows an earlier build, use **Ctrl+F5**.

Guide actions can walk you into range automatically. Dialogue, purchases and attacks take effect only once the server checks the target again within one tile. Refreshing during a private approach cancels it. Select the action again to retry.

### Upgrading existing saves (P02)

**Stop the old server before upgrading.** Keep a private copy of the database and any matching `-wal` and `-shm` files. Start the new build with your usual command. Both startup and `--invite` use the same migration rules.

| Previous setup | What the first P02 run does |
| --- | --- |
| Default M04 or P01 file at `.runtime/m04.sqlite3` | Takes a SQLite backup including committed WAL pages, upgrades a copy and publishes `player-data/angels.sqlite3`. The old file stays in place. |
| Explicit `--database "C:\Games\ALR\local.sqlite3"` | Creates a backup beside the specified file, then upgrades it in a transaction at the same path. Keep using that argument for startup and invites. |
| Fresh install | Creates the default database in `player-data` unless an explicit path is supplied. |

A backup is named `<database>.pre-p02-<random>.sqlite3`. The server prints its path. Keep backups private. Each contains authentication data. After success, verify the same account, character and location. The current default takes precedence on later starts. The old copy receives no further updates. Never run two servers against one file or switch between old and new copies for live play.

If migration fails, stop and preserve both files. A failed row conversion rolls back the custom database or leaves the new default unpublished. For a rollback, use the previous build with a **copy** of the pre-P02 backup at a fresh `--database` path. That snapshot predates all subsequent progress and session revocations. Keep it isolated from live play.

### What recovers

Sign in from any local browser profile connected to the same server. Each invited account owns one character slot. The HttpOnly session cookie expires after 30 days. Clearing it requires another sign-in. Disconnected players leave memory after 30 minutes and reload their last checkpoint on return.

Schema version 1 preserves account ownership, the character and room IDs, map and last committed tile, appearance, profession, skills and action bar, level, XP, HP, MP, SP, gold, equipment, inventory stacks, quest progress and tutorial combat state. Older saves gain an identity per occupied inventory slot. Native item identities then travel with equipment. Fields absent from older saves start at their defaults.

A restart during movement returns to the last committed tile. An occupied city tile can cause admission at a nearby free tile. Open dialogue can restart at the beginning of its lesson. Keep client data and dependency pins consistent. Durable transaction receipts and retry handling are scheduled for P03.

## How it works

- **setup_local.py** mounts the local packs in numerical patch order, prepares a private server copy, copies lookup databases and extracts settings under the ignored .runtime directory. It shares the browser collision mask with Preservation and flips tile Y between coordinate systems. No client files, gameplay databases or generated caches are committed to this repository.
- **bridge.py** uses Preservation's character factory, Session, Servidor handlers and spawn packets. It translates a small allowlist of web actions into native calls. The browser receives stage, entity, movement, appearance and guide updates. The adapter controls lesson order, appearance, guided walking and simplified attacks.
- **movement.py** validates the path against Preservation’s collision grid and tracks travel with a monotonic clock. **bridge.py** reserves city tiles on one event loop. The adapter in **run.py** disables REMAO’s immediate local walking and automatic retries when serving the pinned scene module. Neither submodule is modified.
- **web/session.js** adds the scene ID to game input and numbers movement requests. Once REMAO loads the floor, collision mask and objects, the browser confirms the map revision. The server admits the current scene and exchanges avatars with active city players.
- **save_migration.py** checks the SQLite application ID and schema version, creates backups and upgrades old checkpoints. **progression.py** translates character state to JSON and restores native keys, instance bytes and skill data.
- **accounts.py** uses Argon2id password hashes, single-use invite digests and a replaceable session digest per account. The server assigns a permanent owner key separate from the browser session.
- **player_sessions.py** grants one active connection per player. A reconnect keeps the character and room and gets a new connection and scene. The browser sends its random HttpOnly session cookie only under `/ws`, including the account endpoints.
- **run.py** serves the three maps and REMAO modules on loopback. It does not start Preservation's standalone TCP, file or patch services. Keep this prototype local and use only trusted client files.

If you change the dependency pins, stop the process and move the generated `.runtime/ao-*` build folder aside to rebuild the private copy. Preserve `player-data`, any custom database and your legacy files. Keep your client folder outside the build directory.

## Inspect the original interface (UI01)

The separate [interface explorer](UI01.md) reads your local English packs. It runs without a game session, invite or save database. From PowerShell after setup, run the following.

~~~powershell
.\.venv\Scripts\python.exe ui_preview.py --client "$env:USERPROFILE\Downloads\Angels Online"
~~~

Open [http://127.0.0.1:8096/](http://127.0.0.1:8096/). Try **Character shape** at 100% and 150%, inspect button states and open **Source packs** for patch history. The preview shows static layouts with approximate fonts and borders. The playable client still uses the P02 screens. See [the inventory and browser test](UI01.md#repeat-the-browser-check) for verification.

## Verification

### P02 migration and four-profession recovery

Run in PowerShell from the repository root after installing the normal requirements. These tests use disposable SQLite files. They leave your personal saves alone.

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_migration.py -v
.\.venv\Scripts\python.exe tests\verify_p02.py --client "$env:USERPROFILE\Downloads\Angels Online"
~~~

[Migration tests](tests/test_migration.py) exercise the old default, explicit paths, accounts, sessions, password login, pending invitations, M04 claims, WAL recovery, backup contents and failure rollback. They require no game assets.

[The P02 verifier](tests/verify_p02.py) creates four independent accounts through the normal HTTP endpoints and plays over WebSockets. It terminates and restarts its own server before equipping gear, after purchasing the document, after the first Slarm kill and after graduation. It compares the full checkpoint after each re-entry, including item identities. One player signs in again and three reconnect with their existing cookies. Expect four level 12 characters with 18 gold on different Lyceum tiles and **P02 four-profession restart verification passed.** Allow several minutes for five server startups.

### P01 accounts and M04 restart tests

Run from the repository root. These tests start and stop their own servers on unused loopback ports. They use temporary databases and browser profiles and leave normal saves alone. The first two commands install the optional browser tools once.

~~~powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe tests\verify_p01.py --client "$env:USERPROFILE\Downloads\Angels Online"
.\.venv\Scripts\python.exe tests\verify_m04.py --client "$env:USERPROFILE\Downloads\Angels Online"
.\.venv\Scripts\python.exe tests\verify_yard.py
~~~

[The account verifier](tests/verify_p01.py) registers two accounts through Chromium, checks character isolation and denied operations, tests failed and successful login, live takeover, logout, revoked cookies, owner-only reset and an opt-in M04 save transfer. To test invitations, password hashing, expiry and throttling without game files, run `python -m unittest discover -s tests -p test_accounts.py -v`.

[The Lyceum verifier](tests/verify_m04.py) completes both tutorials, forces a failed SQLite write, checks collision, kills its own server process and starts a new one. It checks both recovered players, moves again and deletes one test character. Look for **M04 Lyceum restart verification passed.**

[The independent grid verifier](tests/verify_yard.py) runs the [ALO-RE validation matrix](https://github.com/DzT13/ALO-RE/blob/main/docs/04-validation.md) without AO data. It runs 100 alternating moves, reports render latency, queue depth and recovery time, and prints **T01–T15 passed.** Add `--evidence .runtime/yard-proof` for the two viewport screenshots and timing samples.

### Regression tests

Run the integration suite from the project root with the virtual environment active. Use the same client directory as above.

~~~sh
AO_CLIENT="/path/to/Angels Online" python -m unittest discover -s tests -v
~~~

In PowerShell, set the environment variable first.

~~~powershell
$env:AO_CLIENT = "C:\Games\Angels Online"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~

The suite checks both race orders, travel deadlines, blocked corners, stalled readers, native map-ready ordering, city admission, stale input, connection ownership, session expiry, combat isolation, all four professions, server-side equipment and purchase results, the optional tutor, invalid actions, reconnects, movement validation, two kills and arrival on stage 41 at native tile (152, 74).

For isolated Chromium tests, supply the path to your local client. M01–M03 start a disposable server with `--client`. Omitting that argument uses a running server on `--port` (default 8095) and prompts for a new invite per profile. Use a disposable database for those tests. The W01 verifier includes the single-player smoke test.

~~~sh
python -m pip install playwright
python -m playwright install chromium
python tests/verify_m03.py --client "/path/to/Angels Online"
python tests/verify_m01.py --client "/path/to/Angels Online"
python tests/verify_w01.py --client "/path/to/Angels Online"
~~~

The [M03 verifier](tests/verify_m03.py) includes [M02](tests/verify_m02.py) admission, visibility and reconnect checks. Two Chromium profiles complete their tutorials, race five tiles to the same destination, then try an occupied tile and blocked ground. Either character can win. This PowerShell command starts its own server with an empty city.

~~~powershell
.\.venv\Scripts\python.exe tests\verify_m03.py --client "$env:USERPROFILE\Downloads\Angels Online"
~~~

A successful run prints **M03 browser verification passed.** The reported time includes movement, browser scheduling and local network delay.

The [M01 verifier](tests/verify_m01.py) checks duplicate tabs, reconnects and character replacement with two independent players. A second pair completes both tutorials and reconnects in Angel Lyceum. The smoke test checks the preview, follows the Swordsman route and waits for assets on all three maps. All three tests use temporary browser profiles. For tests against a running instance, supply its port and generate an invite for each test profile.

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
