# Release notes of version 74 (12.12.2026)

This text is the GitHub release v74.

**AIBody v74**: download `AIBody Companion Setup.exe`; it installs AIBody Companion and the package `d0n.AIBody.74.var` (the plugin, the AI-Buddy scene with its thumbnail and the Dollmaster assets) into your VaM folder. `d0n.AIBody.74.var`, `AI-Buddy.json` and `AI-Buddy.jpg` are attached too, for installing by hand.

**Install:** double-click `AIBody Companion Setup.exe` (SmartScreen: **More info** > **Run anyway**); it runs over v73 and removes older `d0n.AIBody.<n>.var` / `.prefs` files as before. Start **AIBody Companion** first, then VaM, and load **AI-Buddy** from `d0n.AIBody.74`. Allow plugins from `d0n.AIBody.74` when VaM asks.

**Grok Bot mode (`ai.driver` = `grok_bot` in `config.json`):**
- The **Voice** tab is hidden: no Companion connection section, no XAI API Token field, no API Reconnect (Grok Bot answers; the app's own web API is not used). If the Voice tab was open when Grok Bot became active (config.json loaded or reloaded), the plugin switches to **AI Character**.
- The **Mute AI** checkbox (Config tab) is shown only for the API variant (`ai.driver` `direct`).
- No double replies: when the app's direct fallback has already answered an utterance and Grok Bot's late `/api/say` (without an event id) arrives within 30 s, that late line is not spoken (HTTP 409 with a clear reason). Lines Grok Bot says on its own later are spoken as usual.

**Mute from Carina:** new remote action `POST /api/mute` (same token as every `/api/...` call: `Authorization: Bearer <remote.token>` or `X-AIBody-Token`). Body `{"command": "Carina tranquilo"}` mutes, `{"command": "Carina según"}` (also "Carina segun", any case) unmutes; `{"muted": true|false}` works too. See `docs/REMOTE.md`.

**Idle poses:** the **Idle pose pool** menu is gone; idle poses always use the AIBody poses. Old saved values (`idle_pose_pool`, `idle_poses_all_files`) are ignored. **Idle pose interval** now goes down to **1 s** (up to 18000 s, default still 30 s).

**Pose apply:** while a pose is applied, VaM's **Freeze Motion and Sound** is switched on and the physics simulation is paused for a few frames; about 0.3 s later Freeze Motion and Sound is set back to exactly what it was before (also when the pose load fails, and when the plugin is removed). VaM offers plugins one switch for motion and sound together and a short physics pause; there is no separate "freeze physics" or sound-only switch for plugins.

**Grok Bot start:** "Start Grok Bot now" (only with the unchecked Grok Bot option) now looks for the exe in this order: `ai.grok_bot_exe_path` in `config.json` (new, optional, empty by default), `PATH`, the Grok Bot uninstall entry, `%LOCALAPPDATA%\Programs`. If it is not found you get a clear message (the Grok Bot installation may have failed or it is not in PATH: add it to PATH or set `ai.grok_bot_exe_path`), also in `Saves/PluginData/AIBody/logs/grok_bot_setup.log`.

The Grok Bot options in the setup stay unchecked by default.
