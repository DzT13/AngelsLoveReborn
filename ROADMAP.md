# Angels Love Reborn · Launch tracker

**Goal** — An invited player opens a browser or an installed Windows app, joins the same private server, plays alongside a friend and returns to the same character after a server restart.

**Tutorial baseline** — [1517f27](https://github.com/DzT13/AngelsLoveReborn/commit/1517f2724641492ee9fb33191e39ee33671ee093) demonstrated the local tutorial with one player. M01 supports independent browser profiles on one loopback server.

**Next task** — M04 · Save identity and position in SQLite and test recovery after a restart. W01 passed its Windows cache checks and [W02](W02.md) demonstrated local graphics with remote state. **Next multiplayer demo** — Two players reconnect after a server restart and recover their last committed positions.

## How we track work

Keep this file with the code. At the start of a session, read the handoff and select one ready task. Mark it **Active**. At the end, check the box only after the pass condition is demonstrated. Add a short evidence row with the commit, environment, test and result. Record outstanding failures and replace the handoff. Keep raw logs, user paths, credentials, saves and game files private.

## What we know

| Check | Result | Remaining uncertainty |
| --- | --- | --- |
| Local tutorial | Four adapter tests passed on Linux. All four professions reached stage 41. The Chromium test completed the Swordsman route through stages 51, 57 and 41. | Attacks are simplified, monsters do not retaliate, and only selected dialogue branches work. |
| Windows field test | Windows 11, Python 3.12.10. All 10 cold/warm pairs passed and the tutorial reached Angel Lyceum. No cache errors in the supplied log. | An asyncio callback raised an assertion during teardown. Track verifier shutdown separately. |
| Character lifetime | Separate browser profiles play independently. Each profile can resume its own character for 30 minutes after disconnect. | Only one tab per player can control it. Closing the server clears progress. There are no accounts yet. |
| Shared Angel Lyceum | Two independent Chromium profiles completed private tutorials, saw each other and reconnected mid-walk. Both observed one winner for a contested tile. | Tests ran on Linux. Windows M02 and M03 reports are pending. |
| Movement | The server reserves a complete route, times travel at six tiles per second and checks interaction range on arrival. A stalled socket writer did not delay its peer's arrival. | Reserving an entire route can block paths that would cross at different times. No positions survive a server restart yet. |
| Upstream compatibility | A previous comparison found all 456 stage IDs in both datasets. 451 stage rows matched exactly. Six selected Preservation test files produced 29 passes and two failures after setup. | Validate each playable route. See the M02 ordering check below. Investigate Shadowblade equipment before enabling that class. |

[Setup and test commands](README.md) · [Adapter tests](tests/test_tutorial.py) · [Browser smoke test](tests/browser_smoke.py) · [Private sessions](tests/verify_m01.py) · [Shared Lyceum](tests/verify_m02.py) · [Tile race](tests/verify_m03.py)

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
| 2 · Active | Two players in one world | M01–M04 pass. Two independent browsers agree on movement, occupancy, room membership and recovery. |
| 3 | Durable progression | P01–P03 pass. A player recovers after a crash without lost or duplicated items. |
| 4 | Browser and Windows app together | C01–C02 pass. Each client can resume the same account, and two different accounts can play together. |
| 5 | First complete play session | G01–G03 pass. Friends finish training, leave the city, complete an encounter and return with a saved reward. |
| 6 | Private launch | L01–L03 pass. Operators can invite, support, update, restore and roll back safely. |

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
- [ ] **M04 · Next.** Persist identity and position to a temporary SQLite database before announcing success. Simulate failed writes, dropped replies, a restart and two isolated instances of one map. Run the [ALO-RE T01–T15 matrix](https://github.com/DzT13/ALO-RE/blob/main/docs/04-validation.md) on a small original grid and repeat collision, reconnect and restart in Lyceum. Log 100 alternating moves, median, p95, queue depth and recovery time. Proposed local targets are p95 below 250 ms and reconnect below 3 seconds once reachable.

**Decision after M04.** Continue using Preservation if these tests pass without a second simulation. If shared globals leak across players or rooms, isolate those modules and rerun the failing case before adding content. Keep the independent grid as a regression fixture.

### 3 · Make a character worth keeping

- [ ] **P01.** Add invite-only accounts, authenticated sessions and character ownership. Use an established password hashing library, revocable sessions and login throttling. Deny cross-account reads, resets and actions. Define how a second login takes over safely.
- [ ] **P02.** Version the save schema outside the rebuildable `.runtime` cache. Save appearance, profession, skills, level, HP, currency, equipment, item identities, quest checkpoints and location. Restart mid-tutorial, after buying the document and after graduation. Verify all four professions recover correctly.
- [ ] **P03.** Make purchases, drops, rewards and transfers transactional. Give every item instance a stable identity and each accepted operation a durable receipt. Retry after a lost response and after a process crash. Charge once, grant once, and show the resulting balance. Two identical-looking items remain distinct.

### 4 · Ship one experience through two clients

- [ ] **C01.** Build the Windows shell using the same versioned HTTP and WebSocket contract as the browser. Test installation, content selection, permission prompts, update, uninstall and reconnect on a clean Windows machine without developer tools. Restrict navigation and native access to approved functions.
- [ ] **C02.** Player A on the browser and player B on Windows see each other, move and transfer maps. Sign A out and resume A on Windows. Verify inventory, location and progression match. An old client receives a clear update prompt before it can change state.

### 5 · Build the first repeatable outing

- [ ] **G01.** Replace tutorial shortcuts with working inventory, equipment, shop and skill controls. Make instructions match the controls. Test all four jobs, interrupted dialogue and re-entry.
- [ ] **G02.** Implement one bounded encounter with server-timed attacks, aggro, retaliation, skill costs, death, revival and loot ownership. Resolve simultaneous kills and disconnects without double credit.
- [ ] **G03.** Connect one approved quest and a nearby hunting map to Lyceum. Two friends form a party, leave, finish the objective, collect one reward each and return. Verify both portal directions, shared credit, saved progress and the next objective.

### 6 · Run a private pilot

- [ ] **L01.** Separate development, staging and pilot data. Enable HTTPS/WSS, authenticated access, origin checks, message limits, rate limits, restricted admin roles, redacted logs and moderation actions. Test rejected access and session revocation. Keep native server and database ports private.
- [ ] **L02.** Create a backup, restore into a clean environment, verify balances and quest state, then rehearse a failed migration and rollback. Document who can stop admissions, recover data and communicate an incident. Agree on acceptable downtime and data loss before invites.
- [ ] **L03.** Exercise 10 concurrent test players for one hour, including reconnects, transfers and both client types. Record CPU, memory, latency, disconnects and failed saves. Require no cross-account leaks, duplicated rewards, lost committed progress or unresolved launch blockers. Confirm distribution rights, publish supported versions and recovery instructions, then invite a small first group.

## Inspiration and later work

[ALO-RE architecture](https://github.com/DzT13/ALO-RE/blob/main/docs/02-architecture.md) and its [browser contract](https://github.com/DzT13/ALO-RE/blob/main/docs/03-browser-contract.md) proposed an independent test world. The working adapter changes the starting point. M01–M03 verify private sessions, shared visibility and contested movement. The independent grid and restart recovery remain open.

The [RE:AO discovery notes](https://github.com/DzT13/ALO-RE/blob/main/docs/05-reao-guide.md) describe a player journey from learning where a reward comes from to finding a group, finishing a run and spending the reward. Aim for that connected experience first. After the pilot, prioritize an item and quest guide, party finder, a single instanced challenge with a reward receipt, then production, pets, guilds and helper settings according to player feedback. The [73 feature groups](https://github.com/DzT13/ALO-RE/blob/main/docs/06-feature-catalog.md) are research leads. Public documentation does not establish backend ancestry or feature parity.

## Session handoff

**Start M04 only.** Use a temporary SQLite database and persist the player, character, room and position before acknowledging a successful arrival. Exercise write failures, dropped replies, two instances and restart recovery. Run the T01–T15 grid, the Lyceum checks and 100 alternating moves from M04 above. Report response latency separately from intentional travel time. Keep both submodules pinned, AO on loopback and W02 isolated.

**M03 handoff.** In [the bridge](bridge.py), `World.city` holds active players and `World.reservations` protects city paths. `Game.arrive` updates native coordinates at the deadline. A city walk continues while disconnected. A private approach cancels on disconnect. Reconnect assigns a fresh scene, restarts movement numbering and avoids tiles claimed by others. Only accepted moves consume a sequence number. Browser cookies currently identify in-memory sessions only.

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
