# Release notes of version 76 (01.01.2027)

This text is the GitHub release v76.

**AIBody v76**: download `AIBody Companion Setup.exe`; it installs AIBody Companion and the package `d0n.AIBody.76.var` (the plugin, the AI-Buddy scene with its thumbnail and the Dollmaster assets) into your VaM folder. `d0n.AIBody.76.var`, `AI-Buddy.json` and `AI-Buddy.jpg` are attached too, for installing by hand.

**Install:** double-click `AIBody Companion Setup.exe` (SmartScreen: **More info** > **Run anyway**); it runs over v75 and removes older `d0n.AIBody.<n>.var` / `.prefs` files as before. Start **AIBody Companion** first, then VaM, and load **AI-Buddy** from `d0n.AIBody.76`. Allow plugins from `d0n.AIBody.76` when VaM asks. The Grok Bot options and **Autostart with watchdog** stay unchecked by default.

## Poses: VaM's own file browser

- **One Add Pose button** replaces the two v75 buttons **Add Pose (Custom)** / **Add Pose (Saves)**. It opens VaM's own file browser the way VaM's Load Pose does: the shortcut list holds the user folders `Custom/Atom/Person/Pose` and `Saves/Person/Pose` plus every add-on package (`.var`) that has one of them (VaM's `FileManagerSecure.GetShortCutsForDirectory`), so sub folders and packages are browsed with VaM's own navigation.
- Pose commands keep the **full path** of the chosen pose, also package paths (`Author.Package.N:/Custom/Atom/Person/Pose/...vap`).
- **AIBody's own recursive pose scan of v75 is removed**: no `Saves/Person/Pose` scan, no sub folder scan, no 4 levels / 200 folders / 1000 files limits. The pose menu, the AI's pose names and idle poses list the top level of `Custom/Atom/Person/Pose` and `Custom/Atom/Person/Pose/AIBody` again (up to 200 files, as in v74); any other pose is linked with **Add Pose**.
- `poses.folders` in `config.json` (v75) is ignored without a warning and dropped the next time the plugin saves the pose commands.
- Saving poses, scenes and characters stays with VaM's own **Save Pose**, **Save Scene** and **Save Character**; AIBody writes no `.vap` files.

## Start a program through AIBody Companion (file trigger)

- New trigger action **Start program** with the text setting **Program to start** (saved with the scene, settable by triggers), also in the tab Config under **Programs** (field + **Start program** button).
- The plugin writes an empty file `start_program-<ProgramName>.trigger` into `Saves/PluginData/AIBody/triggers/` (VaM's `FileManagerSecure.WriteAllText` in the plugin's own PluginData folder; the plugin itself still starts nothing).
- AIBody Companion checks that folder about once a second. The program name is the text after `start_program-`; the last extension of the trigger file is ignored (`start_program-notepad.trigger` = `notepad`, `start_program-notepad.exe.trigger` = `notepad.exe`).
- Lookup order: 1. `PATH` (with `PATHEXT`: .exe, .bat, .cmd ...), 2. the Windows **App Paths** registry entries (HKCU, then HKLM), 3. the AIBody Companion folder, 4. the VaM folder (in 3. and 4. the name as given and with each PATHEXT extension and .lnk). The program is started without waiting.
- The trigger file is **always deleted** afterwards, also when the program was not found or could not be started; `companion.log` then has a warning. A file that cannot be deleted is never run twice.
- No whitelist: any program the lookup finds is started.
- If the companion is not running, nobody reads the folder; the trigger is carried out once it runs again. Restarting a dead companion stays the job of `restart_request` + `--watchdog`.

## Unchanged from v75

- The automatic `restart_request` after 60 s without a companion heartbeat, the trigger action **Request Companion restart**, the `--watchdog` supervisor and the opt-in setup task **Autostart with watchdog** work exactly as in v75.

## Not solved / unclear

- **Not verified in VaM yet: that VaM 1.22's file browser shows the combined shortcut list (user folders + packages) exactly like VaM's own Load Pose. The call is the documented one (GetMediaPathDialog with the GetShortCutsForDirectory list, as Timeline does); VaM's own Load Pose uses its internal preset browser, which a plugin cannot open directly.**
- **Unclear: whether the pose menu / idle poses should still list the top level of the Custom pose folders (kept as in v74) or nothing at all besides pose commands; v76 keeps the v74 top-level listing and only removes the v75 recursive scan.**
- **Not verified in VaM yet: whether VaM asks the user to confirm the trigger file (VaM's API doc says WriteAllText file creation may go through its confirm/deny system); AIBody's other files in Saves/PluginData/AIBody are written the same way without a prompt.**
- **The file trigger cannot start AIBody Companion itself when it is dead (nobody watches the folder then); that needs the watchdog (Autostart with watchdog or --watchdog).**
- **Security: without a whitelist, any plugin in a loaded scene can write such a trigger file and have AIBody Companion start any program it finds (owner's decision).**
- **A program name cannot contain / \ : * ? " < > | (Windows file name rules), so a full path cannot be given; the program must be found through PATH, App Paths, the companion folder or the VaM folder. Command line arguments are not supported.**
- **VaM-side cause of the 7-second UDP drop: still unknown (suspected Freeze Motion & Sound); handled by the watchdog for now.**

Test step: `docs/TEST_PROTOCOL.md` T134.
