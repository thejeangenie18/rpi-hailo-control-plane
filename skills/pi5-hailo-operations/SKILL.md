---
name: pi5-hailo-operations
description: "Operate a Hailo-10H inference service on Raspberry Pi OS. Use for a non-root systemd service, startup after reboot, device permissions, model staging, health checks, bounded restarts, updates and rollback."
---

# Run an inference service that survives a reboot

First prove one foreground request with [local LLM/VLM](../pi5-hailo-genai/SKILL.md). The example below is for the native 5.5 Hailo-Ollama text service, not a VLM server, Docker requirement, or vendor-supplied unit. For a vision application, use its verified absolute executable (or the Pi project `.venv/bin/python` plus its entry point), model and health check instead.

## Stage and start

1. **Record the working release.** Save OS/kernel, runtime/driver/firmware versions, backend path/version, model tag and artifact digest, and a redacted successful response. Check `command -v hailo-ollama`, `ls -l /dev/h1x-*`, and `ss -ltn 'sport = :8000'`. Check for a vendor or existing service first: adapt it or stop it before starting a second instance. The sample assumes `/usr/bin/hailo-ollama` and `/dev/h1x-0`; edit it for the verified paths.
2. **Set up the identity and storage.** Use a dedicated non-login system account (sample: `hailo-app`) without sudo. Grant only the OS-managed group/ACL required by the actual device node; check `id hailo-app` and `stat -c '%A %U %G %n' /dev/h1x-0`. On an authorized install, create `/var/lib/pi-hailo-ollama` owned by this account, mode `0700`, or let systemd create it with `StateDirectory=`. Keep executables, unit files and released model manifests read-only to the service.
3. **Pre-stage one model.** During an approved download window run the supported provisioning flow using the same model store and service identity as at boot. The sample sets `HOME=/var/lib/pi-hailo-ollama`; verify where this release actually searches for manifests and blobs. If the backend uses a shared packaged directory, pre-stage it using the package's supported mechanism and grant read/traverse access, not write access to `/usr`. Verify `/api/tags` and a chat request as that account. Then stop the foreground process. No `/api/pull` in startup or health probes.
4. **Review the systemd unit.** It binds the 5.5 backend to loopback, allows the selected accelerator node, restricts writes and requests a loopback-only IP policy. These are project defaults for an offline appliance. Confirm kernel/systemd support for cgroup device and IP filtering; use a host egress policy or physical isolation if offline operation is required. On the Pi, from the directory containing the reviewed unit:

   ```bash
   systemd-analyze verify ./pi-hailo-ollama.service
   sudo install -m 0644 ./pi-hailo-ollama.service /etc/systemd/system/pi-hailo-ollama.service
   sudo systemctl daemon-reload
   sudo systemctl start pi-hailo-ollama.service
   ```

5. **Test liveness and readiness before enabling boot startup:**
   ```bash
   systemctl is-active pi-hailo-ollama.service
   ss -ltn 'sport = :8000'
   curl -fsS --max-time 5 http://127.0.0.1:8000/api/version
   curl -fsS --max-time 5 http://127.0.0.1:8000/api/tags
   ```

   `active` or a version response proves only liveness. Require a listener **only on loopback**, the expected cached tag, and one bounded synthetic [chat request](../pi5-hailo-genai/SKILL.md) returning content with external networking unavailable. Do not run a full generation on every liveness poll. If these pass, `sudo systemctl enable pi-hailo-ollama.service`; repeat the same checks after a planned reboot.

## Keep it running or roll back

- **Crash loop:** `systemctl status pi-hailo-ollama.service --no-pager` and `journalctl -u pi-hailo-ollama.service -b -n 50 --no-pager` on the Pi. Distinguish a missing node/firmware from denied access, an occupied port, missing model store, or a full disk (`df -h`). Check `journalctl -k -b` for OOM or driver errors locally. Do not post raw logs. Correct the first failure, then reset the systemd failure limit and start once. Do not remove isolation or increase restart rates to hide errors.
- **Backpressure:** the 5.5 backend documents one simultaneous connection and one pending request. Bound the application queue, request sizes and timeouts; do not add workers to load another LLM/VLM on the same accelerator. HailoRT's Hailo-15 multi-process service is **not required** for 10H.
- **Update:** drain pending work, stop the service and keep a restorable OS/package snapshot plus the last verified model, unit and config. Stage the candidate alongside it. Run the same boot/readiness, latency and privacy checks before promotion. If a candidate fails, stop it, restore the previous *matched* package/model/config set or boot image, reload systemd if the unit changed, restart and repeat the known fixture. Never downgrade just the driver to chase a HEF error.

**Manuals:** Consult the official Hailo Model Zoo GenAI, Raspberry Pi AI software documentation, and HailoRT user guides for your installed release. Page references depend on your release's pagination, so use the guide's table of contents to locate service behaviour, model endpoints, bind/concurrency limits, backend/frontend setup, and 10H vs 15 multi-process service sections. Do not redistribute vendor PDFs; obtain them from the official documentation channels.

**Citation rule:** When answering from this skill, cite the supporting manual and viewer page(s) for each product fact or command group. Use the exact manual name and section from your installed release. Distinguish vendor statements from project recommendations.

**License:** This skill is provided under the MIT License. See the LICENSE file in the repository root. It references Hailo and Raspberry Pi product names and concepts for instructional purposes only; vendor documentation and software remain subject to their respective licenses.
