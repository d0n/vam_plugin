# Release notes of version 71 (10.12.2026)

This text is the GitHub release v71.

**AIBody v71**: download `AIBody Companion Setup.exe`; it installs AIBody Companion and the package `d0n.AIBody.71.var` (the plugin, the AI-Buddy scene with its thumbnail and the Dollmaster assets) into your VaM folder. `d0n.AIBody.71.var`, `AI-Buddy.json` and `AI-Buddy.jpg` are attached too, for installing by hand.

**Install:** double-click `AIBody Companion Setup.exe` (SmartScreen: **More info** > **Run anyway**); it runs over v70. Remove older `d0n.AIBody.*.var` files from AddonPackages. Start **AIBody Companion** first, then VaM, and load **AI-Buddy** from `d0n.AIBody.71`. Allow plugins from `d0n.AIBody.71` when VaM asks.

**Fixed: the character stayed silent with `ai.driver` = `grok_bot`.** Up to v70 the companion only queued what you said for Grok Bot and never answered itself; with nobody reading the queue, she said nothing.

**New**
- **No-silence fallback.** With `ai.driver` `grok_bot`, anything you say that the bridge consumer does not claim or answer in time is answered by the companion itself through the normal direct path (xAI). Defaults: 3 s while no consumer is connected, 10 s to claim, 60 s to answer. All limits are in `config.json` `ai.bridge` (`fallback_direct`, `claim_timeout_s`, `no_consumer_timeout_s`, `answer_timeout_s`, `lease_s`, `poll_timeout_max_s`, `consumer_seen_s`, `event_ttl_s`, `max_events`). A late reply is refused, so she never answers twice.
- **Bridge queue protocol** for an external consumer (Grok Bot or any script on the same computer): `GET /api/bridge/status` (queue depth, consumer connected, last poll), `POST /api/bridge/claim` (long-poll with `wait`, lease with `lease`), `POST /api/bridge/extend`, `POST /api/bridge/reply` (words, expression, gesture, pose command, stop, tied to the event id), `POST /api/bridge/ack` (`done`, `skip`, `release`, `fallback`). A claim whose lease runs out goes back to the queue instead of being lost. The version 61 calls (`GET /api/bridge/events`, `POST /api/say`) still work.
- **Reference consumer** `tools/grok_bot_bridge_consumer.py` (Python, standard library only): reads the token from `AIBODY_REMOTE_TOKEN` or `config.json`, never prints it. Protocol: `docs/GROK_BOT_BRIDGE.md`.
- **Installer:** the Grok Bot sub-option "Install Grok Bot on this computer" is now unchecked as well; nothing about Grok Bot is pre-selected or recommended.

The default stays `ai.driver` `direct`; nothing changes for it. The plugin code is unchanged apart from its version number (no enum).

Test step: `docs/TEST_PROTOCOL.md` T129.
