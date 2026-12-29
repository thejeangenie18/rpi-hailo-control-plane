---
name: pi5-hailo-genai
description: "Run local LLM text chat or native vision-language inference on a Pi 5 AI HAT+ 2. Use for Hailo-Ollama discovery, model pull, offline chat, HailoRT VLM image inputs, context limits and device memory errors."
---

# Choose text chat or image + text

Confirm `hailortcli fw-control identify` reports the 10H. Choose a compiled model by task, API, context length and on-module DRAM in the GenAI Zoo. Check the actual row for your model and release; context length and DRAM fit vary by model. An image-encoder-only HEF is not a full VLM. Budget input, history, image tokens and output together.

## Text: one model, one local request

1. Obtain the official arm64 GenAI Zoo/Hailo-Ollama Debian package compatible with the Pi's installed HailoRT. Inspect its version and dependencies with `dpkg-deb --info "$DEB"` (`DEB` is the verified local file); review `apt -s install "$DEB"` with an absolute path before an approved `sudo apt install "$DEB"`. Hailo-Ollama runs HEFs, not a stock Ollama installation with GGUF files. No WebUI or Docker is needed.
2. With the 5.5 backend, start `OLLAMA_HOST=127.0.0.1:8000 hailo-ollama`. In another Pi terminal run `ss -ltn 'sport = :8000'`. **Require loopback only**; stop if bound to `0.0.0.0`, `*`, `[::]` or a LAN address. If using an older package, confirm it honours the bind setting on an isolated host first. Stop an existing service before launching another copy.
3. Discover catalog vs local models. **Only pull during an approved online provisioning window.** Substitute a tag from the list in both requests below; example tags are illustrative, not guaranteed installed tags.

   ```bash
   BASE=http://127.0.0.1:8000
   curl -fsS --max-time 5 "$BASE/api/version"
   curl -fsS "$BASE/hailo/v1/list"   # available to download
   curl -fsS "$BASE/api/tags"        # already stored locally
   curl -fsS "$BASE/api/pull" -H 'Content-Type: application/json' \
     -d '{"model":"example-model:1.5b","stream":false}'
   curl -fsS --max-time 120 "$BASE/api/chat" -H 'Content-Type: application/json' \
     -d '{"model":"example-model:1.5b","messages":[{"role": "user", "content": "Name one colour."}],"stream":false}'
   ```

   Verify the pull completed without a JSON error, `/api/tags` now contains the model, and chat returns non-empty assistant content. `/api/ps` shows what is loaded, not everything installed. After staging, repeat chat only with external network access blocked; the local route should still work. If pulling worked as one user but not serving as another, check the service's model store and permissions.

## Image + text: use a full VLM with native HailoRT

Stop the LLM process or [service](../pi5-hailo-operations/SKILL.md) and release its device first. In 5.5 only one LLM or VLM can use the device's KV cache at a time. The Hailo-Ollama API does not accept VLM inference or LoRA adapters; sending a JPEG to `/api/chat` is not a workaround.

In the Pi checkout's `.venv`, verify `.venv/bin/python -c 'from hailo_platform.genai import VLM; import numpy'`. Create a Pi-native `.venv` with the matching distro Python and `--system-site-packages` if needed for apt-installed bindings. Do not install wheels into system Python. Set `VLM_HEF` to a verified local full RGB VLM HEF. This example uses a synthetic red frame: no camera access, uploads or saved images.

```bash
.venv/bin/python - "$VLM_HEF" <<'PY'
import sys
import numpy as np
from hailo_platform import VDevice
from hailo_platform.genai import VLM

with VDevice() as dev, VLM(dev, sys.argv[1]) as vlm:
    shape = tuple(vlm.input_frame_shape())
    dtype = np.dtype(vlm.input_frame_format_type())
    order = str(vlm.input_frame_format_order()).upper()
    if len(shape) != 3 or shape[-1] != 3 or dtype != np.uint8 or 'NHWC' not in order:
        raise SystemExit(f'Use this test only for NHWC uint8 RGB: {shape}, {dtype}, {order}')
    frame = np.zeros(shape, dtype=dtype)
    frame[..., 0] = 255
    if frame.nbytes != vlm.input_frame_size():
        raise SystemExit('Frame byte count does not match the loaded VLM')
    prompt = [{'role': 'user', 'content': [{'type': 'image'},
               {'type': 'text', 'text': 'What is the main colour? One word.'}]}]
    print(vlm.generate_all(prompt=prompt, frames=[frame], max_generated_tokens=24))
PY
```

**Check:** the answer should describe red; change the fixture to blue (`frame[..., 2] = 255` instead of setting channel 0) as a control. This checks wiring, not general accuracy. With a real image, resize to the queried shape, convert BGR to RGB if using OpenCV for an RGB model, and make one correctly ordered frame per image placeholder. For independent sessions, clear native model context; close the model before the device. On failure, compare shape/type/byte count, check for another model owner, then check context and on-device memory before shortening the prompt or choosing a smaller supported model.

**Manuals:** Consult the official Hailo Model Zoo GenAI and HailoRT user guides for your installed release. Page references depend on your release's pagination, so use the guide's table of contents to locate model/API/memory tables, server/REST limitations, binding, KV cache, and VLM frame/tutorial sections. Do not redistribute vendor PDFs; obtain them from Hailo's official release channels.

**Citation rule:** When answering from this skill, cite the supporting manual and viewer page(s) for each product fact or command group. Use the exact manual name and section from your installed release. Distinguish vendor statements from project recommendations.

**License:** This skill is provided under the MIT License. See the LICENSE file in the repository root. It references Hailo product names and concepts for instructional purposes only; Hailo documentation and software remain subject to Hailo's own licenses.
