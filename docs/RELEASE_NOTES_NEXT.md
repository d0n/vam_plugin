# Release notes of version 73 (12.12.2026)

This text is the GitHub release v73.

**AIBody v73**: download `AIBody Companion Setup.exe`; it installs AIBody Companion and the package `d0n.AIBody.73.var` (the plugin, the AI-Buddy scene with its thumbnail and the Dollmaster assets) into your VaM folder. `d0n.AIBody.73.var`, `AI-Buddy.json` and `AI-Buddy.jpg` are attached too, for installing by hand.

**Install:** double-click `AIBody Companion Setup.exe` (SmartScreen: **More info** > **Run anyway**); it runs over v72 and removes older `d0n.AIBody.<n>.var` / `.prefs` files as in v72. Start **AIBody Companion** first, then VaM, and load **AI-Buddy** from `d0n.AIBody.73`. Allow plugins from `d0n.AIBody.73` when VaM asks.

**New: Grok Bot starts before AIBody Companion (only with the Grok Bot option).** If you tick the optional task "Install Grok Bot on this computer" (it stays unchecked by default), the last setup page now has a second checkbox, **Start Grok Bot now (before AIBody Companion)**, right above **Launch AIBody Companion now**. When you click Finish, Grok Bot is started first, then (after a 2 s head start) AIBody Companion, whose `config.json` uses the Grok Bot bridge with that option.
- The setup does not wait for Grok Bot to exit.
- Grok Bot is found read-only: its per-user uninstall entry (`DisplayIcon` / `InstallLocation`), else the usual folders under `%LOCALAPPDATA%\Programs`. If it is not found (for example the Grok Bot download failed), nothing is started for it, the setup log says so and AIBody Companion starts as usual.
- Silent setups start neither app (as before).
- Without the Grok Bot option nothing changes: no new checkbox, the companion launch is exactly as in v72.

Sign-in and local-execution permission in Grok Bot are still done by you (the last setup page says so).

The plugin code is unchanged apart from its version number (no enum).

Test step: `docs/TEST_PROTOCOL.md` T131.
