# RPI Hailo Control Plane: Your own Agent DMV, run locally

![Agent DMV. Run local AI models on a Raspberry Pi 5 with AI HAT+ 2. One window open, one model at a time. A pixel art staff in a cartoon service hall with three windows. A sign says Now serving 041, and a ticket machine offers number 042. Only window 2 is open, with Barb, a coral robot with spiky purple hair and a plum blazer. Doug, a green robot with a leaf on top and a glowing red V on a dark visor, is at window 1. Gary, a teal teapot robot drawn like a Windows 3.1 icon, with a visor, a spout and a handle, is at the third window, which is labeled Windows 3.1. Both sit behind signs that say Next window please.](assets/banner.png)

A starter web page and server for running local AI models on a Raspberry Pi 5
with the AI HAT+ 2 (Hailo-10H). It's called the Agent DMV because it works like
a service counter with one window.

The model server runs one language model at a time on the Hailo chip. This
template lets you pick which one is at the window, see whether it's busy, chat
with it, and keep other programs from swapping it out while you're working.

This is a personal project. It isn't affiliated with or endorsed by my employer.

**Requirements:**

- Raspberry Pi 5 with 8 GB RAM (minimum)
- AI HAT+ 2 (Hailo-10H)
- Python 3 (no extra packages)
- A local Ollama-compatible model server, such as hailo-ollama

## Contents

- [Before you start](#before-you-start)
- [How the Agent DMV works](#how-the-agent-dmv-works)
- [Counter staff](#counter-staff)
- [About this template](#about-this-template)
- [What's in the template](#whats-in-the-template)
- [Configuration](#configuration)
- [Quick start](#quick-start)
- [Setup flow](#setup-flow)
- [Tested models](#tested-models)
- [API reference](#api-reference)
- [Loading models](#loading-models)
- [Hardware telemetry](#hardware-telemetry)
- [Lock / guard model](#lock--guard-model)
- [Security notes](#security-notes)
- [Adding your own pieces](#adding-your-own-pieces)
- [Validation](#validation)
- [License and credits](#license-and-credits)

## Before you start

To run models, you need Hailo's software working on your Pi. This template
doesn't include it, and its scripts don't install the driver or firmware.

| You need | What this template does | Where to get it |
|---|---|---|
| Hailo driver and firmware for the Hailo-10H | Nothing. Install these first. | Raspberry Pi's `hailo-h10-all` package ([setup guide](https://www.raspberrypi.com/documentation/computers/ai.html)), or [Hailo's driver source](https://github.com/hailo-ai/hailort-drivers) |
| HailoRT, including `hailortcli` | `scripts/build-hailort.sh` builds source that you download. Skip it if HailoRT is already installed. | The same `hailo-h10-all` package, or [Hailo's HailoRT source](https://github.com/hailo-ai/hailort) |
| hailo-ollama, the model server | Scripts install a `.deb` that you download, or build source that you download. | [Hailo Model Zoo GenAI](https://github.com/hailo-ai/hailo_model_zoo_genai) |
| At least one model | Nothing. No models are included or downloaded. | Pull one through hailo-ollama once it's running |

Keep the driver, firmware, HailoRT and hailo-ollama on matching versions. The
scripts default to 5.5.0. If your packages are a different version, change the
versions in `scripts/config.sh` rather than mixing them.

Check that the Pi can see the Hailo-10H before you go further:

```bash
hailortcli fw-control identify
```

**No Hailo yet?** You can still look around. `python3 server.py` starts on its
own and the page opens, with the window closed and "Backend offline" at the top.
Calling an agent and chatting won't work until a model server is running. You
can also point it at another Ollama-compatible server with `--upstream-port`.

## How the Agent DMV works

| At the DMV | In this template |
|---|---|
| The one open window | The one language model loaded on the chip |
| Calling someone to the window | **Call agent** loads that agent's model and unloads the other |
| Now serving | The selected agent, only after its model is loaded and a test prompt has completed successfully |
| Window reserved | **Lock guard**: new requests sent through this server are turned away |
| Tickets served | The ticket counter: requests served since the server started |
| Agent license | The card for each agent: its photo, its model and what it does to the guard |
| Counter staff | The character drawn at the window for the selected agent |

An "agent" here is a job with a model assigned to it. There are two: **coding**
and **general**. The template doesn't run agents that act on their own; your own
tools send the requests.

A normal visit:

1. Start your model server, then start this one.
2. Open the page and follow the four-step checklist.
3. Call an agent. Loading a model can take a minute or more.
4. Chat on the Chat tab, or point your own tool at `http://127.0.0.1:8011`.
5. Lock the guard when you don't want anything else taking the window. Calling
   the coding agent locks it for you, and calling the general agent unlocks it.

What happens to a request from the Chat tab or your own tool:

```mermaid
flowchart TD
    req["A request arrives"] --> locked{"Guard locked?"}
    locked -->|Yes| no["HTTP 503<br/>send it again later"]
    locked -->|No| busy{"Window busy?"}
    busy -->|Yes| no
    busy -->|No| fwd["Passed to the model server"]
    fwd --> reply["Reply comes back"]
```

There's no waiting line. A request that arrives while the window is busy or
locked gets an "unavailable" reply (HTTP 503), and you send it again later.

This server runs two addresses on the Pi:

- **Control page** (`127.0.0.1:8010`): the page you open in a browser. It also
  shows temperatures, fan speed and model activity.
- **Guard** (`127.0.0.1:8011`): the address your own tools send requests to. It
  only accepts connections from the Pi itself.

This is a starting point. It doesn't include any models or a login screen, so
you bring your own and add the pieces you need.

## Counter staff

Four characters can work the window. Pick one for each agent under **Choose who
works the window** on the Agents tab. The choice is saved in your browser and
changes only the artwork, never the model or the guard.

| Photo | Name | Looks like | On the job |
|---|---|---|---|
| <img src="assets/characters/gary.svg" width="88" alt="Portrait of Gary"> | Gary | Teal teapot robot drawn like a Windows 3.1 icon, with a spout, a handle, a visor and a loose red tie | At Windows 3.1 since 1994. About to go on break. |
| <img src="assets/characters/barb.svg" width="88" alt="Portrait of Barb"> | Barb | Round coral robot with spiky purple hair, side bolts, a wide open mouth and a plum blazer | Already knows you brought the wrong form. |
| <img src="assets/characters/doug.svg" width="88" alt="Portrait of Doug"> | Doug | Round green robot with a leaf on top, a glowing red V on a dark visor and a teal uniform | First week here. Thrilled to see you. |
| <img src="assets/characters/pixel.svg" width="88" alt="Portrait of Pixel"> | Pixel | The original pixel art robot, with a smiling screen for a face and a teal uniform | Here since before there were windows. |

Barb starts on the coding agent and Doug on the general agent. Gary covers the
window when no agent is selected.

When Doug is at the window, a light sweeps along the red V. **Pause Doug's
scanner**, under the window, stops it and remembers your choice. The V stays
still if your device is set to reduce motion.

To add your own, put a `<symbol>` in `static/index.html` and add its name, line
and text description to `STAFF` in the same file. The description is what a
screen reader announces, so write one for every character.

`assets/social-preview.png` is sized for GitHub's social preview image
(repository **Settings**, then **General**, then **Social preview**).

## About this template

This started as my own personal project, `pi-coder`, which isn't a public
repository. I made this template version for other Raspberry Pi 5 + AI HAT+ 2
folks. See [CREDITS.md](CREDITS.md) for the files derived from it and the
third-party projects referenced (Hailo, Raspberry Pi, Ollama, Python stdlib),
each under its own license. No source from those third-party projects is copied
here.

```mermaid
flowchart TB
    device["Your LAN device<br/>browser or curl"]
    tools["Local agent or your own code<br/>on the Pi"]
    subgraph pi["Raspberry Pi 5 + AI HAT+ 2"]
        nginx["nginx + TLS :443<br/>optional, you provide it"]
        subgraph server["server.py"]
            web["Control page :8010"]
            guard["Guard :8011<br/>loopback only"]
        end
        backend["Model server :8001<br/>you run it, e.g. hailo-ollama"]
        npu["Hailo-10H<br/>one language model at a time"]
    end
    device -->|HTTPS| nginx -->|HTTP| web
    tools -->|HTTP| guard
    web --> backend
    guard --> backend
    backend --> npu
```

In words: the optional nginx/TLS proxy on port 443 forwards LAN browser traffic to the control page on port 8010. Local tools use the loopback-only guard on port 8011. Both paths reach the model server on port 8001, which uses the Hailo-10H.

## What's in the template

| File / dir | Purpose |
|---|---|
| `server.py` | Control plane: web + guard + upstream passthrough + sysinfo telemetry + CLI layer |
| `store.py` | Versioned SQLite store for artifact metadata, fingerprints, and bounded control-operation receipts |
| `static/index.html` | Agent DMV control page: service window, ticket counter, first-run checklist, agent licenses, counter staff picker, models, hardware, chat, color schemes |
| `assets/` | README banner, social preview image and the four characters as standalone SVG files |
| `deploy/systemd/rpi-hailo-control-plane.service.example` | Example systemd unit (paths/user are placeholders) |
| `deploy/nginx/example-site.conf.example` | Minimal nginx reverse-proxy snippet (no login gate) |
| `tests/test_control_plane.py`, `tests/test_store.py` | Mock-upstream and SQLite tests (no live Pi or backend required) |
| `docs/ENGINEERING_CHECKLIST.md`, `docs/FEATURE_PLAN_TEMPLATE.md` | Invariant-to-test map and reusable feature/test plan |
| `CREDITS.md` | Upstream credits & attribution |
| `LICENSE` | MIT License |
| `README.md` | This file (canonical behavior doc) |

## Configuration

Configuration is read from environment variables, with optional command-line
flags on `python3 server.py` that override them. No `.env` file is required.
Precedence is CLI flag, then environment variable, then built-in default.

| Variable | Default | Meaning |
|---|---|---|
| `WEB_HOST` | `127.0.0.1` | Web server bind host |
| `WEB_PORT` | `8010` | Web server bind port |
| `GUARD_HOST` | `127.0.0.1` | Guard bind host (keep loopback) |
| `GUARD_PORT` | `8011` | Guard bind port |
| `UPSTREAM_HOST` | `127.0.0.1` | Upstream inference backend host |
| `UPSTREAM_PORT` | `8001` | Upstream inference backend port |
| `UPSTREAM_TIMEOUT` | `300` | Timeout in seconds for upstream HTTP requests |
| `MODEL_LOAD_TIMEOUT` | `180` | Timeout in seconds for each model-load or test-prompt step |
| `MAX_BODY_BYTES` | `1048576` | Maximum accepted request body size (1 MiB) |
| `CODER_MODEL` | `example-coder:1.5b` | Coding model name (synthetic placeholder) |
| `AGENT_MODEL` | `example-agent:4b` | Agent model name (synthetic placeholder) |
| `STATE_FILE` | `state.json` | Persisted lock and in-flight state |
| `STORE_FILE` | `store.db` | SQLite store for artifact metadata, fingerprints, and control-operation receipts |
| `ARTIFACTS_DIR` | `artifacts/` | Content-addressed artifact blob directory |
| `HAILORTCLI` | `hailortcli` | `hailortcli` binary path (resolved from PATH if missing) |
| `CLIP_RELEASE_CMD` | none | Optional command run before a model load |
| `CLIP_RESUME_CMD` | none | Optional command run after a model load |

### Command-line flags

| Flag | Env variable | Default | Meaning |
|---|---|---|---|
| `--host ADDR` | `WEB_HOST` | `127.0.0.1` | Web server bind host |
| `--port PORT` | `WEB_PORT` | `8010` | Web server bind port |
| `--guard-host ADDR` | `GUARD_HOST` | `127.0.0.1` | Guard bind host |
| `--guard-port PORT` | `GUARD_PORT` | `8011` | Guard bind port |
| `--upstream-host ADDR` | `UPSTREAM_HOST` | `127.0.0.1` | Upstream backend host |
| `--upstream-port PORT` | `UPSTREAM_PORT` | `8001` | Upstream backend port |
| `--coder-model NAME` | `CODER_MODEL` | `example-coder:1.5b` | Coding model name |
| `--agent-model NAME` | `AGENT_MODEL` | `example-agent:4b` | Agent model name |
| `--state-file PATH` | `STATE_FILE` | `state.json` | Persisted lock / in-flight state |
| `--hailortcli PATH` | `HAILORTCLI` | `hailortcli` | hailortcli binary path |
| `--clip-release-cmd CMD` | `CLIP_RELEASE_CMD` | none | Command run before a model load |
| `--clip-resume-cmd CMD` | `CLIP_RESUME_CMD` | none | Command run after a model load |
| `--check` | none | none | Print effective config and exit without starting |
| `--version` | none | none | Print version and exit |

Example:

```bash
python3 server.py --port 8022 --coder-model example-coder:1.5b
python3 server.py --check
```

## Quick start

1. Copy this tree to your Pi 5.
2. Make sure no other instance holds ports 8010/8011.
3. Start the server:

   ```bash
   python3 server.py
   ```

   Output:
   ```
   [2026-12-27T00:00:00Z] rpi-hailo-control-plane web server listening on http://127.0.0.1:8010
   [2026-12-27T00:00:00Z] rpi-hailo-control-plane guard listening on http://127.0.0.1:8011
   [2026-12-27T00:00:00Z] upstream inference backend: http://127.0.0.1:8001
   ```

4. Open the control page at `http://127.0.0.1:8010/`. It opens on the
   **Agents** tab, and looking at the list doesn't change anything.

   The checklist on the page has four steps: start the model server, name two
   installed models, confirm the model server is idle, and call your first
   agent. On first start (no `state.json` yet) the guard is locked until you
   confirm.

   The ticket has one button to lock or unlock the guard. On the Chat tab,
   **Unlock and chat** does both in one step. Locking or unlocking doesn't
   change which agent is selected.
5. (Optional) Install the example systemd unit:

   ```bash
   sudo cp deploy/systemd/rpi-hailo-control-plane.service.example \
     /etc/systemd/system/rpi-hailo-control-plane.service
   # edit paths/user to match your machine, then:
   sudo systemctl daemon-reload
   sudo systemctl enable --now rpi-hailo-control-plane.service
   ```

## Setup flow

Once the Hailo driver and firmware work (see [Before you start](#before-you-start)),
the scripts directory walks you through HailoRT, hailo-ollama and the control
plane:

```mermaid
flowchart LR
    config["Edit<br/>config.sh"] --> pre["Check<br/>prerequisites"]
    pre --> rt["Build HailoRT<br/>if missing"]
    rt --> ollama["Build or install<br/>hailo-ollama"]
    ollama --> smoke["Smoke test"]
    smoke --> service["Set up the<br/>service"]
    service --> run["Run<br/>server.py"]
```

```bash
cp scripts/config.example.sh scripts/config.sh
# edit scripts/config.sh to match your machine
scripts/prerequisites.sh
scripts/build-hailort.sh            # skip if HailoRT is already installed
scripts/build-hailo-ollama.sh       # or install-hailo-ollama-package.sh from a .deb
scripts/smoke-test.sh
scripts/setup-service.sh
python3 server.py
```

See [scripts/README.md](scripts/README.md) for the full flow, including what
each script does and what isn't included (no model downloads, no login gate).

A Hailo developer account may be necessary for some additional Hailo software
and gated resources: https://hailo.ai/developer-zone/request-access/
Browsing and downloading public models and HEF files does not require signing
in (see the model explorer links in [CREDITS.md](CREDITS.md)). This template does not include
any models, HEF files, or Hailo downloads. You get those separately under
Hailo's terms, then point the setup scripts at your local copies in
`scripts/config.sh`.

## Tested models

Run on 2026-12-28 on a Raspberry Pi 5 (8 GB) with AI HAT+ 2, HailoRT 5.5.0,
hailo-ollama 5.5.0 and kernel 6.18.65+rpt-rpi-2712. These are a record of one
test run, not defaults: the template ships placeholder names and no models.

| Model | Upstream model and license | Run through | Result |
|---|---|---|---|
| `qwen2.5:1.5b` | [Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct), Apache-2.0 | Agent selection, Chat tab, guard `/api/chat` (plain and streamed) and `/v1/chat/completions` | Loaded and answered |
| `qwen2.5-coder:1.5b` | [Qwen2.5-Coder-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct), Apache-2.0 | Agent selection, Chat tab, guard `/api/chat` | Loaded and answered |
| `qwen3:4b` | [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507), Apache-2.0 | hailo-ollama API directly, not through this server | Loaded and answered |

The backend runs Hailo's compiled, 4-bit (`Q4_0`) versions of these models.
Licenses were read from each model's Hugging Face page on 2026-12-28; check
them again before you redistribute weights. This repository includes no
weights. These were inference tests, not benchmarks.

On that Pi, another service held an open CLIP session on the NPU. While it was
open, both 1.5B models often failed to load (`HAILO_INTERNAL_FAILURE`). After
CLIP was released, the models loaded. The cause isn't confirmed. Hailo's
[guide to running apps in parallel](https://github.com/hailo-ai/hailo-apps/blob/main/doc/user_guide/running_parallel.md)
lists vision with GenAI as supported, and two GenAI apps as not supported.

The tests in the table used short prompts to check loading and replies. They
didn't test quality, speed or long-running stability.

Use them by name once they're installed on your backend:

```bash
python3 server.py --coder-model qwen2.5-coder:1.5b --agent-model qwen2.5:1.5b
```

## API reference

### Web server (`:8010`)

| Endpoint | Method | Description |
|---|---|---|
| `/` / `/index.html` | GET | Agent DMV control page |
| `/api/health` | GET | Control-plane liveness, lock and last-known backend flags; `status: "ok"` is not an inference check |
| `/api/status` | GET | Full snapshot: lock, active agent, upstream, uncertainty, models, sysinfo warnings, latest operation and latest verified load |
| `/api/tags` | GET | Proxy to upstream `/api/tags` |
| `/api/ps` | GET | Proxy to upstream `/api/ps` (loaded models) |
| `/api/version` | GET | Proxy to upstream `/api/version` |
| `/api/agents` | GET | List agents with model, lock state, active agent |
| `/api/sysinfo` | GET | System and hardware telemetry (CPU temp, fan, RP1, vcgencmd, hailortcli) |
| `/api/model-metrics` | GET | Per-model inference telemetry (best effort) |
| `/api/lock` | POST | `{"locked": bool}`: set the guard lock; the selected agent is unchanged |
| `/api/load` | POST | `{"model", "auto_lock", "keep_alive"}`: load and verify a model |
| `/api/unload` | POST | `{"model", "unlock"}`: unload and verify a model |
| `/api/recover` | POST | `{"confirm": true}`: acknowledge upstream recovery |
| `/api/select-agent` | POST | `{"agent":"coding"}` or `{"agent":"general"}`: load the role's model, then set its guard lock |
| `/api/chat` | POST | Proxy to upstream `/api/chat` |
| `/api/generate` | POST | Proxy to upstream `/api/generate` |
| `/api/show` | POST | Proxy to upstream `/api/show` |

The health route only proves that the control plane answered. Use `/api/version`
to check whether the upstream backend answers, `/api/ps` to see which model it
reports as loaded, and `/api/status` for the latest control-operation and
verified-load receipts. The page says **Now serving** only when the backend is
reachable, the selected model is listed as loaded, a verified-load receipt names
that same model, and upstream state is not uncertain.

Control operations (`/api/lock`, `/api/load`, `/api/select-agent`, `/api/unload`
and `/api/recover`) write bounded metadata receipts to the SQLite store. A
receipt records the operation ID, action and target, effective-configuration
hash, timestamps, stage, outcome, and short reason or verification code. It does
not store chat or inference request bodies, or the test-prompt text. The store
keeps at most 100 completed receipts and 16 in-progress receipts; a restart
marks unfinished operations as interrupted. The store is opened before the
listeners start, while `--check` exits without opening it.

### Loopback guard (`:8011`, loopback only)

| Endpoint | Method | Description |
|---|---|---|
| `GET /api/tags`, `/api/ps`, `/api/version` | GET | Proxy to upstream |
| `POST /api/chat`, `/api/generate`, `/v1/chat/completions` | POST | Forward when unlocked and idle; otherwise HTTP 503 |
| Everything else | Any | 404; not forwarded |

The guard protects only clients routed through it. A client connecting
directly to the upstream backend can bypass it. A listening guard does not
prove a client is configured to use it.

## Loading models

When you call an agent or load a model, the server first checks that the target
is installed in `/api/tags` and that it can inspect `/api/ps`. A missing target
returns HTTP 409 (`model_not_installed`); an unavailable or malformed preflight
returns HTTP 503. Neither case releases CLIP, unloads a model, or changes the
guard.

After preflight, the server:

1. releases CLIP if configured and the target is not already loaded,
2. unloads any other loaded model (`keep_alive: 0`),
3. loads the target,
4. checks that the model server lists it (`/api/ps`), and
5. asks it a short test question, requiring a completed reply.

```mermaid
flowchart TD
    call["Call agent or Load"] --> busy{"Window busy?"}
    busy -->|Yes| no["HTTP 503<br/>nothing changes"]
    busy -->|No| preflight["Check target in /api/tags<br/>and inspect /api/ps"]
    preflight --> installed{"Target installed?"}
    installed -->|No| refused["HTTP 409<br/>no model or guard change"]
    installed -->|Yes| release["Release CLIP<br/>only if configured and needed"]
    release --> unload["Unload any other model"]
    unload --> load["Load the target"]
    load --> listed{"Listed by the<br/>model server?"}
    listed -->|Yes| test{"Test prompt<br/>completes?"}
    test -->|Yes| ok["Verified load"]
    listed -->|No| fail["HTTP 503<br/>upstream state uncertain"]
    test -->|No| fail
    ok --> resume["Resume CLIP<br/>only if released"]
    fail --> resume
```

The CLIP steps are [optional](#optional-clip-step) and are skipped when the
target is already loaded.

If preflight refuses the request, the current model and guard are left alone.
If a later step fails, the guard stays as it was, but the previous model may
already have been unloaded; the server marks upstream state uncertain and does
not claim the window is serving. Check that the backend is idle or restarted
before using **Recover**. `MODEL_LOAD_TIMEOUT` (default `180` seconds) limits
each load step. `auto_lock: true` is accepted only for the coding model.

### One model at a time

The server keeps one model loaded. Use **Call agent**, **Load** and **Unload** on
the Agents tab, or **Load** and **Unload** on the Models tab. A second model
change or request made while one is running gets HTTP 503. A client that names
a different model in an inference request can still make the backend swap, and
that swap skips the CLIP step below.

### Optional CLIP step

If another process keeps a model such as CLIP open on the NPU, a load can fail.
Set both commands to release it and bring it back:

```bash
CLIP_RELEASE_CMD=/path/to/clip-release.sh \
CLIP_RESUME_CMD=/path/to/clip-resume.sh \
python3 server.py
```

Commands run without a shell, with a 30-second limit, and must exit 0. If the
release command fails, nothing is loaded or unloaded. The resume command runs
after the load, whether or not it worked; a resume failure is only logged. Both
are skipped when the model is already loaded.

## Hardware telemetry

`GET /api/sysinfo` reads Raspberry Pi 5 + AI HAT+ 2 sources best effort, and
caches the result for a few seconds:

- `/sys/class/thermal/thermal_zone0/temp` and `cpufreq`: CPU temperature, clock, governor
- hwmon device named `pwmfan`: fan RPM and PWM duty
- hwmon device named `rp1_adc`: RP1 chip temperature
- `vcgencmd`: board temperature, voltage, core clock, throttled flag
- `hailortcli monitor`: NPU temperature, voltage, utilization and memory
- `hailortcli -v` and the kernel release

`GET /api/model-metrics` totals requests, errors, tokens, tokens per second and
load time per model since the server started. Tokens per second uses total
request time when the backend reports no generation time. The Hardware tab
shows both.

Hwmon devices are resolved by their `name` file rather than a fixed `hwmonN`
index, because the index follows boot probe order and can swap between reboots.
Every source is read independently; an unreadable file reports that item as
unavailable instead of failing the whole response.

## Lock / guard model

- **Unlocked:** requests are passed to the model server when it's free.
- **Locked:** requests get HTTP 503, so another program using this server can't
  swap out your coding model.

The lock only covers programs that go through this server. One that talks to the
model server directly gets past it.

Lock and in-flight state are persisted to `state.json`. If the server restarts
while a request is in flight, further inference and handoffs are blocked. To
clear that, first check for yourself that the upstream is idle or restarted,
then use `POST /api/recover` with `{"confirm": true}`. The control plane also
requires a successful live `/api/version` probe before clearing the uncertain
state; the probe confirms reachability, not that the upstream is safe to use.

The **Agents** tab lists `coding` and `general`. Selecting `coding` locks the
loopback guard. Selecting `general` unlocks it. If a saved state file uses the
old role name `dashboard`, the server reads it as `general` without changing
the saved lock.

## Security notes

- The web server and guard both bind `127.0.0.1` by default, so other devices
  on the LAN can't reach them directly. Put nginx (or your choice of reverse proxy + TLS) in
  front on port 443 if you want LAN access.
- This template ships no login gate. Write routes are marked for a gate
  you add yourself (`deploy/nginx/example-site.conf.example` strips cookies/
  auth headers as a starting point). Do not expose write routes to the LAN
  without access control.
- `/api/sysinfo`, `/api/health`, `/api/status`, `/api/tags`, `/api/ps`,
  `/api/version`, `/api/agents`, `/api/model-metrics` are read-only GETs.
- Do not expose this to the internet. These notes describe how it connects;
  they don't mean any specific setup has been security-reviewed.

## Adding your own pieces

This template is only the Pi 5 + AI HAT+ 2 control plane. The following are not
included, so add them yourself with whatever tools you prefer:

- **Memory agents**: for example, a local embedding agent, vector store, or
  conversation memory layer. Wire it in as a separate process or as an
  additional route handler in `server.py`.
- **Graph memory**: for example, a knowledge-graph explorer or entity store. Serve
  it on its own port or mount it as a route under `server.py`, keeping it
  separate from the web server and guard listeners.
- **External MCP**: for example, an MCP server or bridge that exposes the control
  plane to other agents. Run it alongside the web server and have it call
  the local API endpoints (`:8010`) or the guard (`:8011`).

Keep write routes behind your own login gate (`data-needs-login`) and keep the guard loopback-only so
extensions can't accidentally expose inference to the LAN.

## Validation

Tests use a mocked upstream and temporary state; they do not contact a live
Hailo or Ollama service. The control plane is stdlib-only, so no external
test runner is needed:

```bash
python3 -m unittest discover tests
```

## License and credits

This template is released under the [MIT License](LICENSE). You can use, change
and share it, as long as you keep the copyright and license notice. It comes
with no warranty.

That license doesn't cover Hailo's software, hailo-ollama or any models you
install. Each has its own license or terms.

[CREDITS.md](CREDITS.md) lists where the code, patterns and artwork came from,
the third-party projects this template refers to, and the trademark notice.
