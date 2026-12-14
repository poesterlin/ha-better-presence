<img src="assets/icon.svg" width="72" height="72" alt="">

# Better Presence

A Home Assistant custom integration that fuses multiple presence inputs into one
reliable room or zone presence sensor with **source roles**, **debounce timings**
and **Noisy-OR confidence scoring**.

It is built specifically for multi-sensor setups like:

- **Fast IR / PIR trigger + stationary mmWave keep-alive**: IR turns presence on
  instantly when you walk in, mmWave keeps presence on while you sit still after
  IR clears, and a ceiling fan or curtain triggering mmWave in an empty room
  never causes a false positive.
- **BLE beacon tracking (Bermuda, ESPresense, iBeacon) & confidence fusion**:
  Each source has a confidence weight (0–100%) and optional smooth numeric
  scaling (distance in meters, RSSI in dBm, target count) or area-name matching.
  Combined confidence is exposed as a first-class sensor and can optionally
  trigger or sustain presence with hysteresis.
- **One entry per room or zone**: Create separate Better Presence devices for
  Living Room, Office, Kitchen, Hallway, etc.

## Features

- **Role-based state machine** (`absent` → `pending_on` → `present` → `holding`):
  - **Trigger & keep alive** (`trigger_and_hold`): activates presence and keeps
    it on while active (e.g. IR/PIR motion sensor, reliable person tracker).
  - **Keep alive only** (`hold`): keeps presence on once already active, cannot
    trigger from an empty room (e.g. mmWave radar, chair sensor, TV).
  - **Trigger only** (`trigger`): triggers on a rising edge without holding
    presence on forever if left active (e.g. door contact).
  - **Confidence only** (`confidence_only`): contributes to the confidence score
    without directly triggering or holding unless confidence thresholds are set.
- **Noisy-OR confidence sensor (`0–100%`)**: combines active source weights
  without diluting a strong sensor when another sensor is inactive
  (`confidence = 1 - ∏(1 - contribution_i)`).
- **Optional confidence hysteresis**: configure a trigger threshold (e.g. `75%`
  so mmWave + BLE beacon together can trigger even without IR) and a lower hold
  threshold (e.g. `40%`).
- **BLE & numeric sensor matching**: match area names (`active_states`), invert
  binary sensors (`invert`), or map numeric sensors (`below` for BLE distance,
  `above` for RSSI/target count) with an optional smooth ramp to full confidence.
- **Full UI management**: fast 1-step setup for Trigger + Hold sources, plus a
  menu-driven **Configure** flow to add, edit or remove sources and tune
  timings/thresholds — automatically cleaning up removed diagnostic entities.
- **Diagnostics & translations**: full diagnostic download, per-source raw
  sensors, lifecycle state sensor, and English + German translations.

## Requirements

- Home Assistant 2026.9.0 or newer (`probatio` config flow schemas).
- HACS / Marketplace, or manual installation.

## Installation

Through the Marketplace (Home Assistant 2026.11 and newer):

1. Open **Settings → Marketplace**.
2. Add this repository as a custom repository, category **Integration**.
3. Install **Better Presence** and restart Home Assistant.

Manually:

1. Copy `custom_components/better_presence` into the `custom_components`
   directory of your Home Assistant config.
2. Restart Home Assistant.
3. Open **Settings → Devices & services → Add integration** and search for
   **Better Presence**.

## Configuration

### Quick setup (IR + mmWave example)

1. Click **Add integration → Better Presence**.
2. Set **Name** to `Living Room`.
3. Under **Trigger & keep-alive sources**, select your fast IR/PIR motion sensor
   (e.g. `binary_sensor.living_room_pir`).
4. Under **Keep-alive only sources**, select your mmWave radar
   (e.g. `binary_sensor.living_room_mmwave`).
5. Keep **On delay** at `0 s` for instant response and set **Hold time** to
   `60–120 s` (bridges the handoff if IR clears before mmWave locks on, and
   prevents flicker when leaving).

How that behaves:

| Situation | IR (Trigger & keep alive) | mmWave (Keep alive only) | Presence | State | Confidence |
| --- | --- | --- | --- | --- | --- |
| Room empty, fan triggers mmWave | off | on | **off** | `absent` | 60% |
| You walk in (IR fires first) | on | off | **on** | `present` | 80% |
| mmWave locks on | on | on | **on** | `present` | 92% |
| You sit still (IR clears) | off | on | **on** | `present` | 60% |
| You leave (both clear) | off | off | **on** (countdown) | `holding` | 0% |
| Hold time expires | off | off | **off** | `absent` | 0% |

### Adding BLE beacon tracking later

Open **Configure** on your room entry and choose **Add presence source**:

- **Bermuda / ESPresense area sensor** (`sensor.phone_area`):
  - Role: `Confidence only` (or `Keep alive only`), Weight: `60%`
  - Advanced → Active states: `Living Room`
- **BLE distance sensor** (`sensor.phone_living_room_distance` in meters):
  - Role: `Confidence only` (or `Keep alive only`), Weight: `70%`
  - Advanced → Numeric comparison: `At or below threshold`
  - Numeric threshold: `4.0` (0% beyond 4 m)
  - Full-confidence value: `1.0` (100% of weight within 1 m, linear ramp in between)
- **Optional confidence triggering**: under **Configure → Timings & confidence
  thresholds**, set **Confidence trigger threshold** to e.g. `75%` and
  **Confidence hold threshold** to `40%`. Now mmWave (`60%`) alone still cannot
  false-trigger an empty room, but mmWave (`60%`) + BLE (`50%`) combine to
  `80%` and trigger presence even if IR missed you.

## Entities

For an entry named `Living Room`:

| Entity | Category | Description |
| --- | --- | --- |
| `binary_sensor.living_room` | Primary | Fused presence. Attributes: `presence_state`, `confidence`, `active_sources`, `trigger_sources`, `hold_sources`, `triggered_by`, `source_count`, `last_active`, `on_delay`, `hold_time`, `hold_expires_at`, `confidence_trigger_threshold`, `confidence_hold_threshold`. |
| `sensor.living_room_confidence` | Primary | Combined Noisy-OR confidence (`0–100%`). Attributes: `contributions`, `presence_state`, thresholds. |
| `sensor.living_room_state` | Diagnostic | Enum lifecycle phase: `absent`, `pending_on`, `present`, `holding`. |
| `sensor.living_room_last_seen` | Diagnostic | Timestamp of the last confirmed presence activity. |
| `binary_sensor.living_room_<source>_active` | Diagnostic | Per-source raw status. Attributes: `source_type`, `source_role`, `source_weight`, `signal_strength`, `confidence_contribution`, `source_entity`, `source_state`, `last_active`. |

### Default entity semantics

| Domain | Active (default) | Inactive |
| --- | --- | --- |
| `binary_sensor`, `input_boolean`, `switch`, `light` | `on` | `off` |
| `device_tracker`, `person` | `home` or any zone name | `not_home` |
| `media_player` | `playing`, `on` | everything else |
| `sensor` | `on`, `home`, `detected`, `occupied`, `true` (or use `active_states` / numeric threshold) | everything else |

`unavailable` and `unknown` never count as presence, even when `invert` is enabled.

## Architecture

```
custom_components/better_presence/
├── __init__.py        Entry setup, v1→v2 migration, stale entity cleanup
├── manager.py         Role state machine, Noisy-OR confidence, timers
├── sources/
│   ├── base.py        PresenceSource (role, weight, signal_strength) & SourceConfig
│   ├── entity.py      Implemented: binary, zone, state-match & numeric-ramp sources
│   ├── mqtt.py        Stub: ESPresense, ESPHome MQTT
│   ├── webhook.py     Stub: push-based bridges
│   └── manual.py      Stub: service calls and manual overrides
├── binary_sensor.py   Fused presence and per-source diagnostic sensors
├── sensor.py          Confidence %, lifecycle state enum, last seen timestamp
├── config_flow.py     Multi-room setup, reconfigure, menu-driven options flow
├── diagnostics.py
├── strings.json
└── translations/      en, de
```

## Development

```sh
./scripts/test.sh
ruff check . && ruff format --check .
docker run --rm -v "$PWD":/github/workspace ghcr.io/home-assistant/hassfest:latest
```

## License

MIT, see [LICENSE](LICENSE).
