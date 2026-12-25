# Angels Love Reborn · Launch tracker

**Goal** — An invited player opens a browser or an installed Windows app, joins the same private server, plays alongside a friend and returns to the same character after a server restart.

**Tutorial baseline** — [1517f27](https://github.com/DzT13/AngelsLoveReborn/commit/1517f2724641492ee9fb33191e39ee33671ee093) demonstrated the local tutorial with one player. M01 supports independent browser profiles on one loopback server.

**Next task** — UI02 · Connect login, server selection and owned characters to authenticated sessions. [UI01](UI01.md) passed at 100% and 150% on Linux.

## How we track work

Keep this file with the code. At the start of a session, read the handoff and select one ready task. Mark it **Active**. At the end, check the box only after the pass condition is demonstrated. Add a short evidence row with the commit, environment, test and result. Record outstanding failures and replace the handoff. Keep raw logs, user paths, credentials, saves and game files private.

## What we know

| Check | Result | Remaining uncertainty |
| --- | --- | --- |
| Local tutorial | Four adapter tests passed on Linux. All four professions reached stage 41. The Chromium test completed the Swordsman route through stages 51, 57 and 41. | Attacks are simplified, monsters do not retaliate, and only selected dialogue branches work. |
| Windows field test | Windows 11, Python 3.12.10. All 10 cold/warm pairs passed and the tutorial reached Angel Lyceum. No cache errors in the supplied log. | An asyncio callback raised an assertion during teardown. Track verifier shutdown separately. |
| Character lifetime | Invited accounts recover their characters in another browser profile. The default SQLite file lives under `player-data`. Four professions recovered their progression after process loss. | Open dialogue can restart at the lesson boundary. No password reset. Durable item transaction receipts are pending P03. |
| Shared Angel Lyceum | Two independent Chromium profiles completed private tutorials, saw each other and reconnected mid-walk. Both observed one winner for a contested tile. | Tests ran on Linux. Windows multiplayer verification is pending. |
| Movement | The server reserves a complete route, times travel at six tiles per second and checks interaction range on arrival. A stalled socket writer did not delay its peer's arrival. | Reserving an entire route can block paths that would cross at different times. An unfinished walk returns to its last committed tile after restart. |
| Original interface | The read-only viewer indexed 6,496 definitions from 33 English client packs. All 12 examples loaded at both scales. | 157 unresolved first-frame paths. Native text metrics, dialog framing, runtime behavior and Windows verification remain open. |
| Upstream compatibility | A previous comparison found all 456 stage IDs in both datasets. 451 stage rows matched exactly. Six selected Preservation test files produced 29 passes and two failures after setup. | Validate each playable route. See the M02 ordering check below. Investigate Shadowblade equipment before enabling that class. |

[Setup and test commands](README.md) · [Adapter tests](tests/test_tutorial.py) · [Browser smoke test](tests/browser_smoke.py) · [Private sessions](tests/verify_m01.py) · [Shared Lyceum](tests/verify_m02.py) · [Tile race](tests/verify_m03.py) · [Restart](tests/verify_m04.py) · [Independent grid](tests/verify_yard.py) · [Account ownership](tests/verify_p01.py) · [Migration](tests/test_migration.py) · [Progression recovery](tests/verify_p02.py) · [Interface preview](tests/verify_ui01.py)

## Decisions for the first private pilot

- **One world.** Keep Preservation as the candidate for game rules. Give each player a separate session and let one server process own shared state. REMAO handles display and input. The server validates movement, inventory, rewards and transitions. Never trust a client-supplied character ID or balance.
- **One client codebase.** Start with the browser. Try a Windows WebView2 shell around the same web UI and protocol. The installed app must launch without a terminal or a local Python game server. Treat this as a proposed standalone client. Compatibility with the original native executable is a separate investigation.
- **Separate content from play.** Today's Python process reads local packs and serves graphics on loopback. A hosted browser cannot silently read a visitor's installation. Test explicit folder selection and local processing, or a local asset helper where needed. Confirm what can be distributed before choosing hosted assets. A helper installation must be disclosed in the browser requirements.
- **Keep the first release small.** One invite-only group, four tested professions, the tutorial, a shared Lyceum and one repeatable outing. Use a proposed pilot cap of 10 simultaneous players until measured. No public signups, cash shop, player trading or broad content rollout in this pilot.

## Milestones and pass conditions

| Order | Deliverable | What proves it works |
| --- | --- | --- |
| 0 · Demonstrated | Local character creation and tutorial | Raphael, equipment, document purchase, two Slarms and Lyceum arrival verified. Preserve this regression test. |
| 1 · Demonstrated | Reliable local client and content feasibility | Windows cache checks and the separate-machine fixture passed. Verifier teardown needs a Windows retest. AO distribution remains gated. |
| 2 · Demonstrated | Two players in one world | M01–M04 pass. Two independent browsers agree on movement, occupancy, room membership and recovery. |
| 3 · Demonstrated | Accounts and character saves | P01–P02 pass. An invited player signs in and recovers the correct character. |
| 4 · Active | Original AO interface foundations | UI01–UI05 pass. Local client resources support the route from sign-in to equipped character. |
| 5 | Reliable item transactions | P03 passes. A crash or retry cannot duplicate rewards or charges. |
| 6 | Original AO interaction windows | UI06–UI09 pass. Dialogue, skills, social windows and settings work against supported server features. |
| 7 | First complete play session | G01–G03 pass. Friends finish training, leave the city, complete an encounter and return with a saved reward. |
| 8 | Browser and Windows app together | C01–C02 pass. Both clients use the same accounts and world. |
| 9 | Private launch | L01–L03 pass. Operators can invite, support, update, restore and roll back safely. |

### 1 · Fix the Windows issue and test asset delivery

- [x] **W01 · Passed.** Windows cache reliability and tutorial regression.
  - [x] Reproduce duplicate work for concurrent PNG and JSON requests through different cursor aliases.
  - [x] Share the result by resolved cache path inside one server. Allow unrelated assets to load in parallel.
  - [x] Exercise temporary and persistent write denial, atomic replacement, error reporting, temporary file cleanup and recovery.
  - [x] Replay the affected graphics and rerun the tutorial on Linux.
  - [x] Run the [Windows check](README.md#w01-windows-cache-check) and record the outcome.
- [x] **W02 · Passed with an original fixture.** A browser on the Linux host selected the local map and animated fox. A separate Linux VM served state and enforced collision. Incompatible revisions were rejected before map entry. [Test procedure, timings, permissions, update behavior and distribution review](W02.md).
  - Remaining launch constraint — obtain redistribution and branding permissions before sharing integrated game builds. Keep actual AO packs local. The W02 fixture tests feasibility for original content only.

**W01 baseline.** All eight Windows traces end in REMAO's [cache writer](https://github.com/frankolivari/REMAO/blob/9a35d7067ba47a8d518618366982067d78eb47c1/server/assets.py#L291-L310) at `os.replace`. Five involved sprite PNGs, one an object PNG and two the same cursor metadata file. [run.py](run.py) dispatches requests to worker threads. A Linux probe with two synchronized requests and a synthetic one-pixel image generated the same entry twice in 10 of 10 cold pairs and zero times in 10 warm pairs. This confirms duplicate work. The cause of Windows access denial is still unverified. Check open file handles and folder permissions if serialization alone does not resolve it.

### 2 · Prove shared play before expanding the world

- [x] **M01 · Passed.** Replace the single `game` and `current` in [run.py](run.py) with a session registry. Separate connection, player, character, room instance and scene IDs. Preserve one world owner. Check Preservation's global registries and delayed callbacks. Two browser contexts create different characters, and resetting one cannot affect the other.
- [x] **M02 · Passed.** Implement loading → ready → active admission with the correct map revision. Assign unique entity IDs. Keep personal tutorial progress isolated. Put both players into a shared Lyceum. A late close, old scene or stale movement cannot remove or move a reconnected player. Check the upstream map-ready ordering issue with a fully initialized server.
- [x] **M03 · Passed.** Validate collision, elapsed travel time, interaction range and target ownership on the server. Serialize competing moves. Two players racing for one tile produce one winner. Replayed moves, gaps, invalid coordinates and premature inputs cause no extra mutation. A stalled reader cannot freeze another player.
- [x] **M04 · Passed.** Persist identity and position to a temporary SQLite database before announcing success. Simulate failed writes, dropped replies, a restart and two isolated instances of one map. Run the [ALO-RE T01–T15 matrix](https://github.com/DzT13/ALO-RE/blob/main/docs/04-validation.md) on a small original grid and repeat collision, reconnect and restart in Lyceum. Log 100 alternating moves, median, p95, queue depth and recovery time. Proposed local targets are p95 below 250 ms and reconnect below 3 seconds once reachable.

**Decision after M04.** Continue using Preservation. The two-player Lyceum test verified recovery and collision with one server. Keep the independent grid as a regression fixture. Its versioned step protocol and retry cache are test-only. The AO bridge still uses the M03 scene and route protocol. W02 remains isolated.

### 3 · Make a character worth keeping

- [x] **P01 · Passed.** Add invite-only accounts, authenticated sessions and character ownership. Use an established password hashing library, revocable sessions and login throttling. Deny cross-account reads, resets and actions. Define how a second login takes over safely.
- [x] **P02 · Passed.** Version the save schema outside the rebuildable `.runtime` cache. Save appearance, profession, skills, level, HP, currency, equipment, item identities, quest checkpoints and location. Restart mid-tutorial, after buying the document and after graduation. Verify all four professions recover correctly.

### 4 · Original Angels Online UI foundations

Use the player's locally supplied client files. Keep extracted art and proprietary data out of Git. Document missing assets and behavior implemented by the original executable. Compare supported windows against local references at normal and scaled resolutions. Keep authoritative decisions in Preservation.

- [x] **UI01 · Passed.** Inventory the original interface resources, layouts, fonts, text, anchors and button states. Record their source packs and patch order. Demonstrate a browser preview from a local install and document gaps.
- [ ] **UI02 · Next.** Connect login, server selection and character selection to authenticated sessions. Only owned slots may appear. Test errors, logout and reconnection.
- [ ] **UI03.** Build character creation with local appearance previews, naming, validation and confirmation. Compare preview, spawned character and restored appearance.
- [ ] **UI04.** Build the main HUD with HP, MP, EXP and minimap. Check live values, map changes and reconnects against server state.
- [ ] **UI05.** Build inventory, equipment and character statistics. Verify slot selection, tooltips, equip and unequip, stat refresh and rejected changes. Keep irreversible transfers gated on P03.

### 5 · Make item operations durable

- [ ] **P03.** Make purchases, drops, rewards and transfers transactional. Give every item instance a stable identity and each accepted operation a durable receipt. Retry after a lost response and after a process crash. Charge once, grant once, and show the resulting balance. Two identical-looking items remain distinct.

### 6 · Original Angels Online interaction windows

- [ ] **UI06.** Connect NPC dialogue, quest windows and shops. Verify dialogue branches, quest state, purchase confirmation, rejection and a retried receipt.
- [ ] **UI07.** Connect skills, hotkeys and action bars. Verify binding persistence, cooldown display and server rejection of unavailable actions.
- [ ] **UI08.** Connect chat, friends, party and guild windows to supported services. Check membership and permissions with two players. Mark unavailable actions clearly.
- [ ] **UI09.** Add settings, draggable windows and responsive scaling. Verify saved positions, focus, resizing and layout reset at desktop and compact widths.

### 7 · Build the first repeatable outing

- [ ] **G01.** Replace tutorial shortcuts with working inventory, equipment, shop and skill controls. Make instructions match the controls. Test all four jobs, interrupted dialogue and re-entry.
- [ ] **G02.** Implement one bounded encounter with server-timed attacks, aggro, retaliation, skill costs, death, revival and loot ownership. Resolve simultaneous kills and disconnects without double credit.
- [ ] **G03.** Connect one approved quest and a nearby hunting map to Lyceum. Two friends form a party, leave, finish the objective, collect one reward each and return. Verify both portal directions, shared credit, saved progress and the next objective.

### 8 · Ship one experience through two clients

- [ ] **C01.** Build the Windows shell using the same versioned HTTP and WebSocket contract as the browser. Test installation, content selection, permission prompts, update, uninstall and reconnect on a clean Windows machine without developer tools. Restrict navigation and native access to approved functions.
- [ ] **C02.** Player A on the browser and player B on Windows see each other, move and transfer maps. Sign A out and resume A on Windows. Verify inventory, location and progression match. An old client receives a clear update prompt before it can change state.

### 9 · Run a private pilot

- [ ] **L01.** Separate development, staging and pilot data. Enable HTTPS/WSS, authenticated access, origin checks, message limits, rate limits, restricted admin roles, redacted logs and moderation actions. Test rejected access and session revocation. Keep native server and database ports private.
- [ ] **L02.** Create a backup, restore into a clean environment, verify balances and quest state, then rehearse a failed migration and rollback. Document who can stop admissions, recover data and communicate an incident. Agree on acceptable downtime and data loss before invites.
- [ ] **L03.** Exercise 10 concurrent test players for one hour, including reconnects, transfers and both client types. Record CPU, memory, latency, disconnects and failed saves. Require no cross-account leaks, duplicated rewards, lost committed progress or unresolved launch blockers. Confirm distribution rights, publish supported versions and recovery instructions, then invite a small first group.

## Inspiration and later work

[ALO-RE architecture](https://github.com/DzT13/ALO-RE/blob/main/docs/02-architecture.md) and its [browser contract](https://github.com/DzT13/ALO-RE/blob/main/docs/03-browser-contract.md) proposed an independent test world. The working adapter changes the starting point. M01–M03 verify private sessions, shared visibility and contested movement. M04 adds an original 7 × 5 Lantern Yard fixture and verifies restart recovery.

The [RE:AO discovery notes](https://github.com/DzT13/ALO-RE/blob/main/docs/05-reao-guide.md) describe a player journey from learning where a reward comes from to finding a group, finishing a run and spending the reward. Aim for that connected experience first. After the pilot, prioritize an item and quest guide, party finder, a single instanced challenge with a reward receipt, then production, pets, guilds and helper settings according to player feedback. The [73 feature groups](https://github.com/DzT13/ALO-RE/blob/main/docs/06-feature-catalog.md) are research leads. Public documentation does not establish backend ancestry or feature parity.

## Session handoff

**Start UI02 only.** Connect login, server selection and character selection to the existing P01 sessions. Show only the signed-in account's slot, including its empty state. Test incorrect credentials, account isolation, logout and reconnection with two browser profiles. Keep loopback, both dependency pins, the independent fixtures and P02 save compatibility. Keep private resources out of Git.

**UI01 handoff.** See the [resource inventory and gaps](UI01.md) and [local viewer](ui_preview.py). Inspect windows 2529, 2530, 2565 and 2548 in wnd02. The preview is read-only. Populate account, world and character data from the local server. Keep credentials in the existing authentication flow. Preserve the separate inspector and repeat [both scale checks](tests/verify_ui01.py). Windows and native visual comparison remain open.

**P02 handoff.** [Database migration](save_migration.py) upgrades the old default from `.runtime/m04.sqlite3` to `player-data/angels.sqlite3` with a pre-upgrade backup. An explicit path upgrades in place. Keep all save files and backups private. [Schema version 1](progression.py) carries native skills, quest state, combat progress, stats, item instance bytes, quantities and upgrades. Old saves receive missing IDs and defaults once. Preserve the complete checkpoint and the single-owner session model when connecting UI. See [upgrade and rollback instructions](README.md#upgrading-existing-saves-p02).

**P01 handoff.** [Registration and login](accounts.py) share the existing SQLite database. Each 24-hour invitation can create one account. The browser keeps a 30-day HttpOnly session. Signing in elsewhere rotates it and detaches the old connection. A second tab with the same cookie still gets a busy notice. Only a server-assigned account key selects the character. During registration, the original browser can opt into a one-time M04 checkpoint transfer. Keep the same host, port and database for that transfer. [Local setup and sign-in](README.md#register-or-sign-in-p01).

**UI sequence.** Treat the current account page as a functional prototype. Use UI01–UI05 for resource discovery, account and character screens, the HUD and equipment. Complete P03 before enabling transactions in UI06–UI09. Track missing services separately from window layouts.

**M04 handoff.** [SQLite checkpoints](saves.py) record the player, character, room and tile before admission or arrival confirmation. A disconnect preserves an accepted city walk on the running server. A hard restart restores the last commit with new scene and connection IDs. An open dialogue can return to the start of its lesson. P02 migrates these checkpoints. P03 will add transaction receipts.

**M04 timing.** The first verified Lyceum recovery took 11.04 seconds after HTTP readiness. Stage 41 now requests Preservation map spawns directly and skips an unused shop lookup. The final run met the three-second recovery target. The grid benchmark reports the slower of two browser views per step. It excludes AO travel and measures through the frame after the rendered update.

**Native ordering check.** [The regression test](tests/test_tutorial.py) uses a constructed Preservation `Servidor` and native `Session` with real Lyceum data. No updates escaped between change-map and ready. The character packet preceded deferred inventory and the old animation was discarded. Additional packets surrounded this sequence, so the pinned upstream test's strict first and last positions do not describe this run. No submodule changes were made.

**M01 inspection.** [The registry](player_sessions.py) owns browser connections. [The bridge](bridge.py) calls one Preservation server directly. Browser sessions bypass native socket registration in `Servidor.mundos` and room admission through `_entrar_en_sala` on `0x0009`. They stay out of `app._SALAS_DEL_MUNDO` and the presence registries `_POR_MAPA` and `_ENTIDADES_ASIGNADAS`. Each session has its own monsters. Death and respawn callbacks can run after a reset, so each character has a separate packet queue and discarding it disables further sends.

**Windows follow-up.** The original W01 log passed the cache and tutorial checks but reported a late asyncio accept during shutdown. The revised verifier uses a selector for the HTTP listener and reports callback errors. Confirm clean shutdown on Windows when available. Keep the follow-up distinct from W01 asset reliability.

[ImageCache](asset_cache.py) runs after REMAO resolves aliases and uses its existing single-file writer. A blocked write gets three retries after 10, 30 and 90 ms. Persistent denial is logged and propagated. The cache coordinates threads in one process. Keep both submodules pinned.

| Task | Build and environment | Evidence | Status |
| --- | --- | --- | --- |
| Tutorial | 1517f27 · Linux Python 3.12 and Chromium | 4 adapter tests passed. Browser reached stage 41 at the end of the guided route. | Demonstrated |
| W01 | 1517f27 · Windows report and Linux cache probe | 8 access denials. Duplicate generation confirmed under forced overlap. | Baseline |
| W01 | [66996e6](https://github.com/DzT13/AngelsLoveReborn/commit/66996e6a001980a67a31f53ba73dc824b7edbbe2) · Linux Python 3.12.14 and Chromium | 9 tests passed. 10 cold and 10 warm rounds passed across 320 asset requests. All images decoded with matching dimensions. No warm rewrites. A fresh tutorial reached stage 41 with no browser or HTTP errors. | Linux passed |
| W01 | Player report · Windows 11, Python 3.12.10 · exact revision unreported | 33 packs, 714 settings, 10 cold and 10 warm passes. Guide Palace → Fighting Palace → Angel Lyceum with 18 gold. No cache or asset failures reported. | Passed |
| Verifier cleanup | Same Windows run | A late Proactor accept reached Server._attach after the listener closed. The final success message missed that callback exception. | Windows retest pending |
| Verifier cleanup | [70ed41e](https://github.com/DzT13/AngelsLoveReborn/commit/70ed41ec992c1969f916e6cc0c4a8d1a9057b1f6) · Linux Python 3.12.14 | 10 cold/warm pairs and the tutorial passed again with no callback errors. | Windows retest pending |
| W02 | [ed8aa2f](https://github.com/DzT13/AngelsLoveReborn/commit/ed8aa2f2178f700dac1cb3158b3d6f91c3d4f87d) · Chromium 156 and separate Debian VM | 3 browser runs passed. Selection to draw took 27–118 ms. Stale entry returned 409. All 11 repository tests passed. | Fixture passed |
| M01 | [55b9493](https://github.com/DzT13/AngelsLoveReborn/commit/55b9493c53a049409c6f84fd03cebbedc8f22afc) · Linux Python 3.12.14 and Chromium 156 | All 16 tests and the Swordsman smoke test passed. The two-player verifier confirmed duplicate-tab refusal, reconnect ownership and isolated resets. Bowman and Warrior both reached stage 41 with 18 gold and resumed in separate rooms. | Passed on Linux |
| M02 | [98d278d](https://github.com/DzT13/AngelsLoveReborn/commit/98d278d5d2de79e742a3859ff2743eda5f2e25de) · Linux Python 3.12.14 and Chromium 156 | 18 tests and the tutorial smoke test passed. The browser test held one city map back, confirmed mutual visibility after admission, reconnected each player during movement and removed only the restarted character. | Passed on Linux |
| M03 | [fd135ca](https://github.com/DzT13/AngelsLoveReborn/commit/fd135ca3334d1762bee08a3773fcb9610871ddad) · Linux Python 3.12.14 and Chromium 156 | 25 tests passed, including both race orders, early timers, collisions, range, sequence gaps and a stalled writer. In Chromium Jade won the five-tile race in 931 ms including loopback delay. Both clients agreed and rejected blocked and occupied tiles. Both reconnected mid-walk. | Passed on Linux |
| M04 grid | [ba64fa1](https://github.com/DzT13/AngelsLoveReborn/commit/ba64fa1a89b67f59e3384c793f513dc9ac2e63fd) · Linux Python 3.12.14, SQLite 3.53.1, Chromium 156 | T01–T15 passed, including dropped replies, rollback, room isolation, stale scenes, stalled reader, hard restart and both viewport sizes. 100 alternating steps to the slower rendered view. Median 31.9 ms, p95 37.6 ms, peak queue 2/8, recovery 0.287 s after HTTP readiness. | Passed on Linux |
| M04 Lyceum | [ba64fa1](https://github.com/DzT13/AngelsLoveReborn/commit/ba64fa1a89b67f59e3384c793f513dc9ac2e63fd) · Linux Python 3.12.14, SQLite 3.53.1, Chromium 156 | 36 tests passed. Two profiles completed private tutorials. SQLite rejected a forced write and both views rolled back. Occupancy held. After process termination both resumed their own characters, positions and 18 gold in 1.340 s after HTTP readiness. Cold startup took 15.087 s separately. A new move and isolated reset passed. | Passed on Linux |
| P01 accounts | [399a01d](https://github.com/DzT13/AngelsLoveReborn/commit/399a01dd09daf399297ca86732af9eb8c6c7fe02) · Linux, Python 3.12.14, SQLite 3.53.1, Chromium 156 | 42 tests passed, including invite races, expiry, throttling, rollback and stale session cleanup. [Browser verification](tests/verify_p01.py) registered two accounts, rejected anonymous play, incorrect login and foreign reads, actions and resets. Takeover, logout, stale cookie rejection, owner-only reset and opt-in M04 import passed. | Passed on Linux. Windows verification pending. |
| P01 Lyceum recovery | [399a01d](https://github.com/DzT13/AngelsLoveReborn/commit/399a01dd09daf399297ca86732af9eb8c6c7fe02) · Linux, Python 3.12.14, Chromium 156 | Two authenticated accounts completed the tutorial, rolled back a failed write and recovered their own characters, positions and 18 gold after a hard restart. Recovery took 3.200 s with another verifier running and 1.901 s in isolation after HTTP readiness. Isolated cold startup took 16.686 s separately. | Functional checks passed twice. Only the isolated run met the 3 s target. |
| P02 migration | [4e04594](https://github.com/DzT13/AngelsLoveReborn/commit/4e0459412bd87daac8bd8f826c8ae02c1a53ca74) · Linux, Python 3.12.14, SQLite 3.53.1 | 49 tests passed. Verified default and custom paths, WAL snapshots, backups, existing accounts, cookies, pending invite, M04 claim, malformed-row rollback and refusal of foreign databases. Four graduates saved using the P01 build were migrated and admitted to a shared Lyceum. | Passed on Linux. Windows migration pending. |
| P02 progression | [4e04594](https://github.com/DzT13/AngelsLoveReborn/commit/4e0459412bd87daac8bd8f826c8ae02c1a53ca74) · Linux, Python 3.12.14, HTTP and WebSocket clients | Four independent accounts, one per profession, recovered at the equipment lesson, with the document and 2 gold, with one Slarm kill and 10 gold, then in Lyceum with two kills and 18 gold. All 16 checkpoints matched after hard restarts. Equipment identities survived slot changes. Final level 12, 16,000 XP each on four distinct tiles. | Passed on Linux. Windows recovery pending. |
| P02 browser regression | [4e04594](https://github.com/DzT13/AngelsLoveReborn/commit/4e0459412bd87daac8bd8f826c8ae02c1a53ca74) · Linux, Chromium 156 | Both profiles rolled back a forced write failure, checked occupancy and recovered their own Lyceum characters, positions and gold. Cold startup took 35.440 s with other tests running. Both rejoined in 2.820 s after HTTP readiness. | Passed on Linux |
| UI01 | [a5280c9](https://github.com/DzT13/AngelsLoveReborn/commit/a5280c97063d8859de8f7a5ef37ce4e7f2af31fc) · Linux, Python 3.12.14, Chromium 156 | 53 tests passed. All 1,654 matched first frames decoded, 176 with nonzero anchors. The [browser verifier](tests/verify_ui01.py) loaded 12 layouts at 100% and 150%. Character shape measured 494 × 298 and 741 × 447. State pixels, bounds and nested clicks passed. [Documented gaps](UI01.md#coordinates-and-runtime-gaps) include 157 unresolved paths. | Passed on Linux. Windows preview pending. |
