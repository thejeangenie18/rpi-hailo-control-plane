# Setup scripts

These scripts set up the `rpi-hailo-control-plane` control plane and the
`hailo-ollama` upstream inference backend on a Pi 5 + AI HAT+ 2 (Hailo-10H). They don't install the Hailo driver
or firmware, so get those working first (see
[Before you start](../README.md#before-you-start) in the main README). None of them download models automatically. The scripts don't need a
Hailo account, but the site you download the `.deb` from may ask for one.

## Order of operations

All script names below are in `scripts/`. Set up `config.sh` first (next
section).

```mermaid
flowchart TD
    pre["1. prerequisites.sh<br/>confirm system tools"] --> have{"HailoRT already<br/>installed?"}
    have -->|No| rt["2. build-hailort.sh"]
    have -->|Yes| how
    rt --> how{"3. How to get<br/>hailo-ollama?"}
    how -->|"Staged .deb (recommended)"| deb["install-hailo-ollama-package.sh"]
    how -->|From source| src["build-hailo-ollama.sh<br/>then cmake --install"]
    deb --> smoke["4. smoke-test.sh<br/>binaries and config"]
    src --> smoke
    smoke --> service["5. setup-service.sh<br/>systemd unit and nginx notes"]
    service --> start["6. Start hailo-ollama,<br/>then server.py"]
    start --> live["7. smoke-test.sh<br/>live endpoints"]
```

Text version: check prerequisites; build HailoRT only if it is missing; install hailo-ollama from a staged `.deb` or build it from source; run the binary/config smoke test; set up the service and nginx notes; start hailo-ollama and then the control plane; finally smoke-test the live endpoints.

## Before you run anything

Copy `scripts/config.example.sh` to `scripts/config.sh` and edit the values to
match your Pi:

```bash
cp scripts/config.example.sh scripts/config.sh
# edit scripts/config.sh  (CONTROL_PLANE_DIR, HAILORT_INSTALL_PREFIX,
#                          HAILO_OLLAMA_INSTALL_PREFIX, SYSTEMD_USER, ...)
```

`config.sh` is gitignored, so never commit it. The scripts fall back to
`config.example.sh` when `config.sh` is absent, so you can read what each
variable means without editing first.

## Prerequisites

On Raspberry Pi OS / Debian you typically need:

```bash
sudo apt install python3 cmake build-essential git
```

HailoRT and hailo-ollama source trees are not included in this template.
Check out the tagged source yourself (see [CREDITS.md](../CREDITS.md) for the upstream repos).
Point `HAILORT_SOURCE_DIR` and `HAILO_OLLAMA_SOURCE_DIR` in `config.sh` at
the checked-out trees.

## Install hailo-ollama

There are two supported ways to install it:

**A) From a staged .deb (recommended).** This matches the upstream build guide.
Download the `.deb` yourself, verify its SHA-256, set `HAILO_OLLAMA_PKG` in
`config.sh`, then run:

```bash
scripts/install-hailo-ollama-package.sh
```

**B) From source.** Use this if you need to customize or audit it:

```bash
scripts/build-hailo-ollama.sh
sudo cmake --install "$HAILO_OLLAMA_BUILD_DIR"
```

After either one, create the PATH symlink once the smoke test passes:

```bash
sudo ln -s "${HAILO_OLLAMA_INSTALL_PREFIX}/bin/hailo-ollama" /usr/local/bin/hailo-ollama
```

## Smoke test

`scripts/smoke-test.sh` checks python3, `server.py --check`, `hailortcli`,
`hailo-ollama`, and (when something is listening) hits `/api/health` on the
control plane and `/api/version` on the upstream. Warnings are non-fatal.

```bash
scripts/smoke-test.sh
```

## Run the control plane

Start the upstream backend first (loopback only), then the control plane:

```bash
# terminal 1: upstream inference backend (loopback port 8001)
OLLAMA_HOST=127.0.0.1:8001 hailo-ollama

# terminal 2: control plane (web :8010, guard :8011)
python3 server.py
```

Open `http://127.0.0.1:8010/` for the control page. For LAN access put nginx
(or your reverse proxy + TLS) in front on 443. See
`deploy/nginx/example-site.conf.example`.

## Systemd

`scripts/setup-service.sh` copies the example unit into
`/etc/systemd/system/`. Edit `User`, `Group`, and `WorkingDirectory` for your
checkout, and set `HAILORTCLI` to the versioned install path used by
`HAILORT_VERSION` in `scripts/config.sh`. The unit stores state, the SQLite
store, and artifacts under `/var/lib/rpi-hailo-control-plane` using
`StateDirectory`; that path is writable even with `ProtectSystem=strict`.

The example uses `ProtectHome=read-only`, so a home-directory checkout can be
read but not modified by the service. It sets `PrivateDevices=false` because
`hailortcli` must see the physical Hailo device. Keep the service non-root and
grant it only the device-node access required by the OS's udev/group policy.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now rpi-hailo-control-plane.service
```

## What's not included

- No model downloads. HEF files can be several GB, so you start and watch each
  pull yourself.
- No login gate. Add one before exposing write routes to a LAN.
- No extras beyond the control plane. See
  [Adding your own pieces](../README.md#adding-your-own-pieces).

## Hailo developer access and official repos

A Hailo developer account may be necessary for some additional Hailo software
and gated resources: https://hailo.ai/developer-zone/request-access/

Hailo's official public GitHub organization is https://github.com/hailo-ai.
The hailo-ollama source (tag v5.5.0 of `hailo_model_zoo_genai`) and other Hailo
repos referenced in [CREDITS.md](../CREDITS.md) live there.

You can browse available models without an account at the Hailo model explorer:

- [Vision models](https://hailo.ai/products/hailo-software/model-explorer-vision/)
- [Generative AI models](https://hailo.ai/products/hailo-software/model-explorer/generative-ai/)

Downloading models and HEF files from these pages does not require signing in
(verified in a private browser session).

This template does not include any models, HEF files, or Hailo downloads. You
get those separately under Hailo's terms, then point the setup scripts at your
local copies in `scripts/config.sh`.
