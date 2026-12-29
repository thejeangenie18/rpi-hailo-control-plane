# Upstream credits & attribution

`rpi-hailo-control-plane` is a starter template for a Raspberry Pi 5 + AI HAT+
2 (Hailo-10H) control plane. It was developed from the originating `pi-coder`
control plane (codebase by thejeangenie18, not a public repository), adapted
here as a generic, shareable template with synthetic/example data throughout.

## Directly derived source files

| Template file | Derived from (originating codebase) | Notes |
|---|---|---|
| `server.py` | `pi-coder/server.py` | Stdlib-only control plane: web UI, guard, Ollama passthrough, OpenAI shim, sysinfo telemetry. Hindsight ops-memory, estate memory, MCP bridge, and knowledge-graph routes removed for this template. |
| `static/index.html` | `pi-coder/static/index.html` | Agent DMV control page UI: ticket/roster/window visuals, themes, chat, model inventory. Styles are inline in this file; reworked with synthetic branding and data. |
| `deploy/systemd/rpi-hailo-control-plane.service.example` | `pi-coder` systemd unit (live unit, not repo-tracked) | Example systemd unit; paths and user are placeholders. |
| `deploy/nginx/example-site.conf.example` | `pi-coder` deploy/nginx snippets | Example nginx reverse-proxy snippet; simplified, login-gate references removed. |
| `tests/test_control_plane.py` | `pi-coder/tests/test_control_plane.py` | Trimmed to the template's API surface. |

## Historically borrowed patterns (from the originating pi-coder codebase)

The originating `pi-coder` codebase borrows design patterns from the source code
repositories below, documented in `pi-coder/docs/INTEGRATION_GUIDE.md`. Those
patterns were considered when shaping this template.

| Pattern area | Source repo | What was borrowed |
|---|---|---|
| Control plane (primary) | `pi-coder` (thejeangenie18, not a public repository) | `server.py`, `static/index.html`, systemd unit, nginx snippet, control-plane tests |
| Static route/XSS/access-control/dependency-pin checkers | Microsoft simplechat (https://github.com/microsoft/simplechat, public) | `check_swagger_routes.py`, `check_xss_sinks.py`, `check_broken_access_control.py`, `check_dependency_pins.py` |
| Route auth registry (`public` vs `login`) | simplechat `@swagger_route(security=...)` decorator | `ROUTE_REGISTRY` in `server.py` marking each route public/login |
| Settings secret stripping | simplechat `sanitize_settings_for_user()` | defensive secret redaction pattern (no settings route in template) |
| Data-model scoping invariants | Microsoft scope (https://github.com/microsoft/scope, public) | `data-organization-projects.md` (never slug-only; `_id`/`projectId` lookups) |
| AGENTS.md typed delivery | scope AGENTS.md | inline ≤16KB else blob prompt delivery |
| Gates pipeline (static→compile→test→deploy) | scope `queue-scheduler.md` | stop-on-failure gate pattern |
| Hover-preview badges | scope Portal UI | lazy-fetch tooltips, `stopPropagation` copy buttons |

No source from simplechat or scope is included in this template. Their licenses
are noted here for attribution:

- **simplechat**: MIT License, Copyright (c) 2024 Paul Lizer
- **scope**: MIT License, Copyright (c) Microsoft Corporation

## Hailo source repositories referenced (not copied)

The originating `pi-coder` codebase audited local copies of the following repos
(no git remote) and borrowed design patterns from them, documented in
`pi-coder/HAILO_REPOS_AUDIT_2026-12-24.md`. No source from these repos is
included in this template. They are listed for license and attribution, and
because the template's upstream passthrough targets a HailoRT-compatible
backend such as hailo-ollama.

| Repo | License | Copyright | Notes |
|---|---|---|---|
| `hailo_toolbox` | MIT | Copyright (c) 2024 Deep Learning Toolbox | Thin HailoRT wrapper + preprocessing/postprocessing layer; `HailoInference` engine, `ModelsZoo` HEF loaders |
| `hailo_model_zoo` | MIT | Copyright (c) Hailo, Inc. and its affiliates | Model configs, postprocess params, S3 HEF URLs |
| `hailo_model_zoo_genai` | MIT | Copyright (c) 2019-2026 Hailo Technologies Ltd. | Contains hailo-ollama (Ollama-protocol REST server over HailoRT GenAI API) |
| `hailort` (drivers) | GNU GPL v2 | Free Software Foundation | HailoRT driver stack (drivers LICENSE file) |
| `rpi-aws-examples` (Raspberry Pi official) | BSD 3-clause | Copyright 2025 (c) 2025 Raspberry Pi Ltd. | https://github.com/raspberrypi/rpi-aws-examples (commit ccd5b4a, "Add a Hailo-10H YOLOv8 example"); device onboarding, key ladder, sbc/hailo/ YOLOv8→HEF→Greengrass pipeline |
| `rpicam-apps` (Raspberry Pi official) | BSD 2-Clause | Copyright (c) 2020 2021, Raspberry Pi (Trading) Limited | Camera stack reference; checked during the Hailo repos audit |

Hailo's official public GitHub organization is https://github.com/hailo-ai. The local audited trees above are private copies used for provenance only; the corresponding public repos live under that organization.

## Third-party projects referenced (not copied)

These are mentioned for context only. No source from them is included in
this template. Install and configure them separately per their own licenses.

- **Hailo AI HAT+ / Hailo-10H**: Hailo Ltd. https://hailo.ai
  - HailoRT software stack (`hailortcli`, NPU firmware/HEF files)
  - Hailo-10H M.2 HAT+ hardware documentation
- **Raspberry Pi 5**: Raspberry Pi Ltd. https://www.raspberrypi.com
  - RPi 5 8 GB board, RP1, vcgencmd, hwmon/sysfs telemetry
- **Ollama / hailo-ollama**: Ollama https://ollama.ai
  - Example model names (`example-coder:1.5b`, `example-agent:4b`) are
    placeholders; substitute models you are authorized to run.
  - License: MIT License, Copyright (c) Ollama
  - hailo-ollama comes from Hailo's `hailo_model_zoo_genai` (MIT License,
    Copyright (c) Hailo Technologies Ltd.):
    https://github.com/hailo-ai/hailo_model_zoo_genai
- **Models used for inference testing**: Qwen team, Alibaba Cloud. Weights
  are not included. All Apache-2.0 per their Hugging Face pages (2026-12-28):
  - https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct
  - https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct
  - https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507
- **Python standard library**: Python Software Foundation https://python.org
  - `server.py` has zero external dependencies (stdlib only).

## Control page artwork

The Pixel character (the robot and its counter scene, also in
`assets/characters/pixel.svg`), ticket layout and color
schemes in `static/index.html` are adapted from the originating `pi-coder`
control page.

Gary, Barb and Doug, in `static/index.html` and `assets/`, are original
characters based on the repository owner's own sketches and redrawn as pixel
art. Gary is drawn in the style of a 16-color Windows 3.1 icon to match the sign
on the window. No Microsoft icon artwork is included.

## Documentation consulted (not copied)

The following documentation PDFs were consulted while shaping the template. No
content or source from them is copied into this template.

- **Hailo AI SW Suite User Guide**: Hailo Ltd.
- **HailoRT 5.5.0 User Guide**: Hailo Ltd.
- **Hailo Dataflow Compiler v5.5.0 User Guide**: Hailo Ltd.
- **Hailo Model Zoo v5.5.0**: Hailo Ltd.
- **Hailo Model Zoo GenAI 5.5.0 User Guide**: Hailo Ltd.
- **Hailo Command Line Interface**: Hailo Ltd.
- **Hailo Quantization Scheme**: Hailo Ltd.
- **Hailo Quantization-Aware Fine-Tuning**: Hailo Ltd.
- **tappas 5.5.0 User Guide**: Hailo Ltd.
- **Raspberry Pi 5 Product Brief**: Raspberry Pi Ltd.
- **Raspberry Pi AI HAT+ 2 Product Brief**: Raspberry Pi Ltd.
- **RP1 Peripherals**: Raspberry Pi Ltd.
- **AI HATs, Raspberry Pi Documentation**: Raspberry Pi Ltd.
- **AI Software, Raspberry Pi Documentation**: Raspberry Pi Ltd.

**Hailo model explorer:**

- [Vision models](https://hailo.ai/products/hailo-software/model-explorer-vision/)
- [Generative AI models](https://hailo.ai/products/hailo-software/model-explorer/generative-ai/)

You can browse these pages and download models and HEF files without an account
(verified in a private browser session without signing in).

## Hailo developer access

A Hailo developer account may be necessary for some additional Hailo software
and gated resources. Browsing and downloading public models and HEF files does
not require signing in (see the model explorer links above). Request access for
gated resources here:
https://hailo.ai/developer-zone/request-access/

This template does not include any models, HEF files, or Hailo software
downloads. You obtain those separately, per Hailo's terms, and point the
setup scripts at your local copies via `scripts/config.sh`.

## Trademarks

Raspberry Pi, Hailo, Ollama, Windows, and related marks are trademarks of their
respective owners. This template is not affiliated with or endorsed by them.
