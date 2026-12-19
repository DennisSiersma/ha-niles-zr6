# Changelog

## 1.5.1 (2026-12-19)

### Fixed
- The dashboard card could stay on an old copy in the browser cache when the
  integration was reinstalled with the same version number (for example a
  test branch followed by the release). The card URL now also carries a hash
  of the card file, so a changed card is always fetched again. This also
  brings the Dutch description in the card picker to browsers that still had
  the earlier copy.

## 1.5.0 (2026-12-19)

### Added
- **Dashboard card** `custom:niles-zr6-card`, shipped with the integration and
  loaded automatically (no dashboard resource needed). It finds the zones of a
  receiver by itself and offers power, source, volume slider and steps, mute,
  bass/treble, party mode, all zones off, the tuner and the connection status.
  Visual editor, theme colours, English and Dutch.
- Bass/treble number entities expose `zone` and `control` attributes, so the
  card pairs them with their zone without relying on entity IDs.

### Fixed
- **Zones flipping on and off every poll.** Right after a zone switch the
  ZR-6 answers the status query with the new zone number but the previous
  zone's data. The integration now waits 0.3 s after switching zones, reads
  the status twice and only accepts a status the amp repeats. Reads of the
  zone that is already selected (volume and tone loops) skip the wait. A
  poll of four zones now takes about 2.3 s instead of 0.8 s.

### Changed
- `frontend` and `http` added as `after_dependencies` (to serve the card).

## 1.4.0 (2026-12-13)

Release-readiness for the HACS default catalog / Home Assistant Marketplace.

### Fixed
- **Compatibility with Home Assistant 2026.12**: the options flow now uses
  `OptionsFlowWithReload` instead of an update listener. Combining an update
  listener with `async_update_reload_and_abort` (used by Reconfigure) is an
  error from 2026.12.
- Reconfigure now updates the entry's unique ID when host/port change and
  refuses a host/port that another entry already uses.
- Selecting an unknown source is now a translated validation error.
- Exclusive mode: a timed-out reply now drops the persistent connection, so a
  late reply can never be read as the answer to the next command.

- Fresh installs got entity IDs without the device prefix for the
  diagnostic entities (`binary_sensor.connection`, `sensor.last_response`):
  those platforms registered the device without a name. All entities now
  share the full device info. Existing entity IDs are not changed.

### Changed
- Actions are registered once in `async_setup` and take an optional
  `config_entry_id` (required only with more than one receiver).
- `tune` validates the frequency format and `send_command` accepts a single
  printable ASCII line only (no CR/LF injection).
- Coordinator receives its config entry explicitly; typed `runtime_data`.
- Added brand icon (`brand/icon.png`, `brand/icon@2x.png`) and the manifest
  category `media_entertainment.speakers_audio`.
- Home Assistant tests (config flow, setup, entities, actions, options
  reload, reconfigure) with `pytest-homeassistant-custom-component`, in CI.
- Minimum Home Assistant version raised to 2025.8.0 (needed for
  `OptionsFlowWithReload`).

## 1.3.1 (2026-12-13)

### Fixed
- Unit tests no longer hang on Python 3.12.1+ (the fake server closed its
  client connections after `wait_closed()`, which now waits for them). CI
  test job gets a 10-minute timeout.
- Failed commands (power, source, volume, mute, bass/treble) now raise an
  error in the UI instead of only logging it, so a failed action is visible.
- Diagnostics redact the bridge host.

### Changed
- `hacs.json` declares the minimum Home Assistant version (2025.3.0).
- `EntityCategory` imported from `homeassistant.const`.

## 1.3.0 (2026-07-03)

### Added
- **Adaptive polling**: after any command the integration polls every 5 s for
  one minute, then falls back to the configured interval. Snappy dashboards
  during interaction without a permanently higher poll load.
- **Linked zones option** (options flow): tell the integration which zones
  form the amp's Zone Linking group. Power/source commands then verify only
  the relevant zones (the group for linked zones, just the zone itself for
  independent ones) instead of all zones — less bridge traffic and faster
  commands. Without configuration all zones are verified (safe default).

### Changed
- Modernized to the ``entry.runtime_data`` pattern (replaces ``hass.data``).
- CI: added ruff lint job.

## 1.2.1 (2026-07-03)

### Fixed
- **Exclusive mode: connection leak on failed setup.** When the first refresh
  failed (e.g. the bridge briefly held the previous connection), the
  persistent connection was never closed, wedging the single-client bridge
  for every subsequent retry. Setup failures and entry unload now always
  disconnect the client.

## 1.2.0 (2026-07-03)

### Added
- **Exclusive connection mode**: optional persistent TCP connection to the
  RS232 bridge (options flow: `connection_mode` = `shared`/`exclusive`).
  In exclusive mode the integration keeps one connection open with automatic
  reconnect when the bridge drops it — much lower per-command latency. Use
  shared (default) when other tools (e.g. Node-RED) share the bridge.
- README: documented the ZR-6 **Zone Linking** behavior discovered on real
  hardware, and the new connection mode.

### Notes
- Tests: 31 total, including persistent-mode reuse/reconnect scenarios
  against the fake ZR-6 TCP server.

## 1.1.1 (2026-07-03)

### Fixed
- **Zone Linking support**: power and source commands are applied by the amp
  to all zones in a configured Zone Linking group at once. The integration
  now re-reads **all** configured zones in the same TCP session after every
  power/source command (volume/mute/tone still verify only their own zone,
  as those remain independent per the ZR-6 manual). Previously the linked
  partner zones showed a stale state until the next poll (up to 30 s).
- `async_zone_command` now returns a dict of verified zone statuses;
  coordinator gained `apply_statuses` for multi-zone merges.

## 1.1.0 (2026-07-02)

### Added
- **Absolute volume** (`VOLUME_SET`): the volume slider now works. Since the
  ZR-6 has no absolute volume command, the level is set with a closed loop of
  volume up/down steps over a single connection, with status feedback and a
  measured per-step size (safety caps: max 60 steps / 4 correction rounds).
- **Bass and treble number entities** per zone (-7..+7), set via step codes
  (decimal 128/129/130/131 from the protocol document's hex table 80-83) with
  status verification. Adjustment aborts safely if the amp ignores the codes.
- **Services**:
  - `niles_zr6.all_zones_source` — party mode: select a source in all
    party-enabled zones at once (`znt,<code>,h`).
  - `niles_zr6.all_zones_off` — all zones off (`znt,10,h`).
  - `niles_zr6.tune` — direct-tune the tuner (`src,11,<freq>`).
  - `niles_zr6.send_command` — raw protocol command with response
    (returns response lines; for diagnostics).
- **Configurable poll interval** (5-600 s) in the options flow.
- **Reconfigure flow** for the bridge host/port (Settings → ⋯ → Reconfigure).
- **Diagnostics download** for the config entry (zone status, options,
  update health).
- Dutch translations for the new options/services.
- CI: GitHub Actions with hassfest, HACS validation and unit tests.

### Changed
- Commands now **verify in the same TCP session**: after `zsc` the affected
  zone's status is read back and merged immediately, instead of scheduling a
  full poll of all zones. Less bridge traffic, faster UI feedback.
- Command terminator fixed to a bare `\r` (carriage return) per the protocol
  document (was `\r\n`).

### Notes
- The global (`znt`) commands only affect zones with party mode enabled on
  the amp, per the Niles protocol document.
- Bass/treble step codes come from the protocol document's R-6L hex-code
  table; they are verified against zone status on every step and the
  integration stops if they have no effect on your firmware.

## 1.0.4

- Fix zone status flip-flop: flush stale input, validate `usc` reply zone
  against the requested zone, retry on mismatch, keep last known state on
  discarded replies.

## 1.0.3

- Options flow (zone count + zone/source names reconfigurable), stale zone
  entity cleanup.

## 1.0.2

- Diagnostic entities: connection binary_sensor, last-response timestamp
  sensor.

## 1.0.1

- Use `has_entity_name` for deterministic entity IDs
  (`media_player.niles_zr_6_<zone>`).

## 1.0.0

- Initial release: config flow, media_player per zone, RS232-over-IP.
