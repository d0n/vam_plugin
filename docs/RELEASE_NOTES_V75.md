# Release notes of version 75 (12.12.2026)

This text is the GitHub release v75.

**AIBody v75**: download `AIBody Companion Setup.exe`; it installs AIBody Companion and the package `d0n.AIBody.75.var` (the plugin, the AI-Buddy scene with its thumbnail and the Dollmaster assets) into your VaM folder. `d0n.AIBody.75.var`, `AI-Buddy.json` and `AI-Buddy.jpg` are attached too, for installing by hand.

**Install:** double-click `AIBody Companion Setup.exe` (SmartScreen: **More info** > **Run anyway**); it runs over v74 and removes older `d0n.AIBody.<n>.var` / `.prefs` files as before. Start **AIBody Companion** first, then VaM, and load **AI-Buddy** from `d0n.AIBody.75`. Allow plugins from `d0n.AIBody.75` when VaM asks.

## Bridge watchdog and stability (SOP-42)

**Layer 1 - the companion keeps itself alive:**
- The remote HTTP listener is watched: if its thread dies while the companion runs, it is reopened on the same port with backoff (1 s, 2 s, 4 s ... 60 s).
- The loopback UDP listener ("Network Active") reopens its socket after an unexpected socket error and restarts a dead receiver thread.
- Heartbeat file `Saves/PluginData/AIBody/logs/companion.alive` (time, PID, version) every 5 s.
- Speech clips the plugin never started expire after 60 s; the `Speech backlog` and `Utterance held` warnings back off (10 s, 20 s, 40 s ... up to 5 min / once per minute) instead of repeating every 10 s while the plugin is disconnected.
- `logs/crash.log`: Python faulthandler output and unhandled thread exceptions.
- An unexpected exception in the companion restarts it inside the app (at most 5 times in 60 s).

**Layer 2 - Windows supervisor `--watchdog`:** `AIBody Companion.exe --watchdog` runs the companion as a child process and restarts it when it exits with a non-zero code, when `companion.alive` is older than 30 s, when the remote HTTP port stops answering (only with `remote.enabled` true; 3 failed probes), or when the plugin left a `restart_request` in its outbox. Crash-loop protection: at most 5 restarts in 60 s, then a 5 minute pause. Each restart writes `logs/crash-<timestamp>.log` with the reason, the exit code and the last 50 lines of `companion.log`. Quitting from the tray (exit code 0) ends the watchdog too.
- New optional setup task **Autostart with watchdog** (unchecked by default): a per-user Run entry (HKCU, no admin rights) that starts `AIBody Companion.exe --watchdog` at sign-in. The Grok Bot options stay unchecked by default.

**Layer 3 - the plugin:** after 15 s without a companion heartbeat the status shows **Companion not responding** (logged once). After 60 s the plugin writes one `restart_request` event into its outbox (file channel) - only the watchdog acts on it. New trigger action **Request Companion restart**. The link state (heartbeat timer, flags, ready/config) is reset cleanly when the companion connects again.

## Poses (SOP-43)

- **Add Pose always saves the full pose path** (also for poses in sub folders such as `Saves/Person/Pose/don`, in `.var` packages, or beyond the scan limit), so a pose command no longer breaks silently after a reload.
- A pose command whose saved pose path is missing or unreadable now logs a clear warning (and still falls back to a substitute pose).
- The pose list now also scans `Saves/Person/Pose` (VaM's Save Pose folder), and every pose folder is scanned with its sub folders (up to 4 levels, 200 folders, 1000 pose files, so a huge library cannot stall VaM).
- New optional `poses.folders` in `config.json`: extra pose folders relative to the VaM folder (e.g. `["Saves/Person/Pose/don"]`; at most 16, no drive letters, no `..`).
- Same file name in two folders: the second pose gets its folder in front (`don/sit`), so poses of `Custom/`, `Saves/` and packages never collide.
- Two buttons: **Add Pose (Custom)** opens `Custom/Atom/Person/Pose`, **Add Pose (Saves)** opens `Saves/Person/Pose`.
- Pose paths may now be up to 512 characters (200 before), so long `.var` paths are accepted.
- Saving a command that already exists says clearly that it was **updated (overwritten)** and shows the old pose.

## Not solved / unclear

- **VaM's built-in "Save Pose" target folder cannot be changed by a plugin; AIBody can only read from more folders (Saves/Person/Pose is now scanned).**
- **`.var` packages are read-only at runtime: poses inside a package can be linked and loaded, but not saved into the package.**
- **The VaM plugin sandbox forbids starting or restarting programs: the plugin can only write a restart_request file; a restart happens only when AIBody Companion runs with the watchdog (setup task "Autostart with watchdog" or `--watchdog`).**
- **Unclear: whether "Custom Plugins" on the 2nd addPose click meant VaM's file browser start folder or the atom's Plugins tab; v75 implements the two file browser start folders (Custom / Saves).**
- **Unclear: the exact VaM-side cause of the 7-second UDP drop still needs a log with Verbose log on; v75 only makes the companion side recover (socket rebind, watchdog).**
- **Not verified in VaM yet: FileManagerSecure.GetDirectories on Saves/Person/Pose and Custom/ folders in the sandbox (TODO(verify)); if VaM refuses it, only the top level of each folder is listed.**

Test step: `docs/TEST_PROTOCOL.md` T133.

## Would have been clarified beforehand
- Whether the plugin should write restart_request automatically after 60 s or only on request (both are in: automatic once per outage, plus the trigger action "Request Companion restart") - an automatic request restarts a companion that only lost the plugin link.
- Scan limits for Saves/Person/Pose (chosen: 4 levels, 200 folders, 1000 files) - very large libraries may hit them.
- Whether "Add Pose (Saves)" / "Add Pose (Custom)" replace the old single button (they do) or come in addition.
- Whether the watchdog autostart should replace the existing "Start with Windows" task (it is a separate opt-in task; ticking both starts the companion once, the second start says "already running").
