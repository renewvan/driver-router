# driver-router

Teltonika RUT-360 Data to Server MQTT → renewvan-bus router remap. Bridges
the router's own connectivity feed (RutOS *Data to Server*, server type MQTT)
onto the shared `renewvan/entity/router/<id>/*` schema — no new sensing, just a
payload remap, same shape as `driver-battery` but for one broker instead of
two.

## One persistent MQTT connection

The hub bus carries both directions on a single connection:

- **Subscribe** `renewvan/driver/router/raw/<id>` (QoS 1) — the topic the RUT's
  Data to Server collection publishes one JSON document to every 60 s
  (`{input:{…}}` keyed by input name). See [Router setup](#router-setup).
- **Publish** (retained, JSON-encoded scalars) `renewvan/entity/router/<id>/<property>`
  per the [router schema](https://renewvan.dev/schema/router.schema.json),
  plus driver liveness on `renewvan/driver/router/health` (`online`/`offline` via MQTT
  LWT). Every topic names its kind (hub ADR 0039): the Driver's own topics sit
  under `renewvan/driver/router/`, the router instance under `renewvan/entity/router/`.
- **Driver info:** `renewvan/driver/router/info` — one retained JSON message
  describing this Driver (see [Driver info](#driver-info)). Published on **every
  connect, before `online`**, so a consumer that sees `online`
  always finds info already retained. It is **never cleared**: it stays
  retained when the Driver goes offline or its last will fires, which is what
  lets a consumer show "offline, last seen vX". `renewvan/driver/router/health` is
  unchanged: a bare `online`/`offline`.
- **Instance driver:** `renewvan/entity/router/<id>/driver` — retained JSON string
  `"router"` (this Driver's key), naming the Driver that owns the router
  instance. The push feed only carries live readings, so it is (re)published on
  every connect, between `info` and `online`, for the configured `ROUTER_ID`.

## Router setup

In RutOS, **Services → Data to Server**, the collection's MQTT server (the hub
broker) must publish to this topic, with `<id>` the `ROUTER_ID` (default `main`):

```
renewvan/driver/router/raw/main
```

The topic before hub ADR 0039 (contract 2) was `renewvan/router/main/raw`; a
router still set to it feeds nothing, so reconfigure it at the cutover.

## Mapping

| Data to Server key | → property | |
|---|---|---|
| `gsm.rsrp` | `signal_rsrp_dbm` | direct copy |
| `gsm.rsrq` | `signal_rsrq_db` | direct copy |
| `gsm.sinr` | `signal_sinr_db` | direct copy |
| `gsm.rssi` | `signal_rssi_dbm` | direct copy |
| `gsm.operator` | `operator` | direct copy (numeric PLMN, e.g. `26203`) |
| `gsm.conntype` | `network_type` | normalized: `LTE`/`4G` → `lte`, `5G` forms → `nr`, anything else → `unknown` |
| `uptime.uptime` | `uptime_s` | direct copy (seconds) |
| `mobile_usage.tx` | `data_used_month_tx_b` | direct copy (bytes, month window) |
| `mobile_usage.rx` | `data_used_month_rx_b` | direct copy (bytes, month window) |

A source key that is missing or wrongly typed omits its property — never a
fake zero or a coerced string. All other vendor keys (`imei`, `temp`, …)
never reach the bus. The mapping is a pure function
(`driver_router/mapping.py`, no network/MQTT client) — this is what
`tests/test_mapping.py` exercises against the live-captured payload
(`tests/fixtures/raw-capture.json`), no broker or router required.

## Configuration

Environment variables (matches `hub`'s `docker-compose.yml` `driver-router:`
service block):

| Variable | Default | Notes |
|---|---|---|
| `MQTT_HOST` | `mosquitto` | Renewvan bus broker |
| `MQTT_PORT` | `1883` | |
| `MQTT_USERNAME` | _(none)_ | |
| `MQTT_PASSWORD` | _(none)_ | |
| `ROUTER_ID` | `main` | `renewvan/entity/router/<id>/…` and `renewvan/driver/router/raw/<id>` segment; one router per hub |

## Running

```bash
pip install -r requirements.txt
MQTT_HOST=<pi> python -m driver_router.main
```

## Testing

```bash
pip install -r requirements.txt -r requirements-test.txt
pytest tests/ -v
```

## Releasing

Start a release from **Actions → Release → Run workflow**, or
`gh workflow run release.yml -f bump=minor` (`patch`, `major`, or `-f version=0.2.0`
to set it explicitly). One run works out the next version from the latest `v*` tag,
tags `main`, creates the GitHub release and builds and publishes
`ghcr.io/<owner>/driver-router:<tag>` (and `:latest`), which `hub`'s deployment compose
file pins by tag (never builds from source — see
`hub/docs/adr/0001-compose-services-via-pinned-images-not-git-submodules.md`).

A beta from a feature branch: dispatch the workflow on that branch with **prerelease**
ticked. It runs the tests, publishes only its own tag (never `:latest`) and writes nothing
to `main`. The process is shared by every Renewvan repo and lives in `hub` (`hub/docs/adr/0015-one-release-process-via-reusable-workflows.md`);
this repo's `release.yml` only says what it ships.

The release workflow passes the tag as the `DRIVER_VERSION` build argument, which
the Dockerfile promotes to an environment variable the driver reads (see
[Driver info](#driver-info)). Nothing else carries a version.

## Driver info

The Driver describes itself to the dashboard with a manifest plus two runtime
values. Contract: `hub`'s `schema/driver-info.schema.json` (decision record:
`hub/docs/adr/0011-node-manifest-and-retained-info-topic.md`).

**`manifest.json`** (repo root) is the single source of the static fields:
`driver` (`router`, the topic key), `product`, `source`, `publishes`, and
optional `manufacturer` / `homepage`. `version` and `board_serial` are
**forbidden** in it. The image build copies it beside the module
(`driver_router/manifest.json`); the Driver reads that copy first and falls back
to the repo-root file for a checkout run.

**`version`** comes from the git release tag and nowhere else. The release
workflow passes it as the `DRIVER_VERSION` build argument, which becomes an
environment variable the Driver reads. When `DRIVER_VERSION` is unset or empty (a
checkout run, a local `docker build`) the Driver reports the literal **`dev`**.
There is no `version` file or `__version__`, and the `pyproject.toml` version
is a fixed placeholder nothing reads.

**`board_serial`** is the `Serial` line of the host's `/proc/cpuinfo`, read once
at start. A default container can read it, so no compose or Dockerfile mount
change is needed. It is **omitted** (never faked, never `unknown`) when the
file is unreadable, the line is missing or empty, or the value is all zeros.

`driver_router/driver_info.py` is a small helper deliberately **copied** into each
Python driver repo rather than shared as a package, so each Driver releases
independently.

**CI gate:** `.github/workflows/manifest.yml` calls hub's reusable manifest workflow,
which validates `manifest.json` against `driver-manifest.schema.json` at a **pinned hub
commit** (`hub-ref`, the same SHA the workflow is pinned with) and fails if a manifest
containing `version` is accepted. Bump both together to adopt a newer contract. To check
locally:

```bash
npx --yes ajv-cli@5 validate -s path/to/hub/schema/driver-manifest.schema.json -d manifest.json
```
