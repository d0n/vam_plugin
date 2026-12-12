# Release notes of version 72 (12.12.2026)

This text is the GitHub release v72.

**AIBody v72**: download `AIBody Companion Setup.exe`; it installs AIBody Companion and the package `d0n.AIBody.72.var` (the plugin, the AI-Buddy scene with its thumbnail and the Dollmaster assets) into your VaM folder. `d0n.AIBody.72.var`, `AI-Buddy.json` and `AI-Buddy.jpg` are attached too, for installing by hand.

**Install:** double-click `AIBody Companion Setup.exe` (SmartScreen: **More info** > **Run anyway**); it runs over v71 and cleans up old versions for you (see below). Start **AIBody Companion** first, then VaM, and load **AI-Buddy** from `d0n.AIBody.72`. Allow plugins from `d0n.AIBody.72` when VaM asks.

**New: the installer removes old AIBody packages and their VaM prefs.** Once the new package `d0n.AIBody.72.var` is in `<VaM>\AddonPackages` and its SHA-256 matches the bundled file, the setup removes:
- every other `d0n.AIBody.<n>.var` in `<VaM>\AddonPackages` (as before);
- every other `d0n.AIBody.<n>.prefs` in `<VaM>\AddonPackagesUserPrefs` (new; VaM's per-version Always Allow / Always Deny choice; stale files kept an old choice for versions that are gone, for example the one Always Deny of v66). `d0n.AIBody.72.prefs` is kept if it exists.

Only exact names (`d0n.AIBody.` + digits + `.var` / `.prefs`, top level of the folder) are touched; sub folders, other packages, the old `d0n.AIBodySession` / `AIBodyPerson` / `AIBodyPerson2` names and all other names stay. Nothing is removed unless the new package was installed and verified (a failed or cancelled install keeps everything). A missing `AddonPackagesUserPrefs` folder is only written to the setup log (it is not created), and a file that cannot be deleted (VaM still running) is logged and skipped instead of failing the setup. Every found and removed file is in the setup log (`%TEMP%\Setup Log <date> #<n>.txt`). The uninstaller still removes only `d0n.AIBody.<n>.var`.

The plugin code is unchanged apart from its version number (no enum). The Grok Bot installer options stay unchecked.

Test step: `docs/TEST_PROTOCOL.md` T130.
