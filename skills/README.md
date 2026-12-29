# Skills

Public versions of the `pi5-hailo-*` Claude Code skills, shared under the MIT
License (see the [LICENSE](../LICENSE) file in the repo root).

They reference Hailo and Raspberry Pi product names and concepts for
instructional purposes only. Vendor documentation (PDFs, user guides, product
briefs) remains subject to Hailo's and Raspberry Pi's respective licenses;
obtain it from the official documentation channels and do not redistribute it.

## Skills

| Skill | What it covers |
|---|---|
| `pi5-hailo-conversion` | Convert and optimize vision models for Hailo-10H on an x86-64 build host (DFC, HAR→HEF, calibration, QAT) |
| `pi5-hailo-genai` | Run local LLM text chat or native vision-language inference on Pi 5 + AI HAT+ 2 (Hailo-Ollama, native VLM) |
| `pi5-hailo-hardware` | Bring up a Pi 5 8 GB with AI HAT+ 2: power, cooling, PCIe ribbon, OS, `hailo-h10-all`, first detection |
| `pi5-hailo-kernel-build` | Diagnose Hailo-10H PCIe, DKMS, headers, firmware, permissions after a kernel upgrade |
| `pi5-hailo-model-deploy` | Check model compatibility and deploy a known-good vision HEF on Pi 5 + AI HAT+ 2 |
| `pi5-hailo-operations` | Operate a Hailo-10H inference service: non-root systemd, device permissions, model staging, health checks, rollback |
| `pi5-hailo-performance` | Measure and tune Pi 5 + Hailo-10H performance: FPS, TTFT, tokens/s, throttling, A/B benchmarks |
| `pi5-hailo-security` | Harden a local Hailo-10H inference deployment: API exposure, device access, model provenance, offline operation |
| `pi5-hailo-vision` | Isolate camera or vision pipeline failures: rpicam-apps, Picamera2, TAPPAS, GStreamer, overlays, dropped frames |

## Attribution

These skills were first written for the `pi-dashboard` estate skills directory,
which is local-only and gitignored. The public versions here leave out:

- All references to local/proprietary Hailo PDF manuals (replaced with guidance
  to obtain vendor documentation from official channels)
- Page-number anchors into vendor PDFs
- Estate-specific paths, user accounts, hostnames, and internal links
- Any non-public operational details

The underlying technical guidance is the author's own writing, provided under
the MIT License alongside this template.

## Using the skills

Copy a skill directory into your Claude Code skills directory
(`~/.claude/skills/<name>/`) and invoke it with `/skill-name` or reference it in
agent prompts. Each skill file is self-contained and contains its own license
notice.
