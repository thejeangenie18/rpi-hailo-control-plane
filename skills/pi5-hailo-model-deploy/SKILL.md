---
name: pi5-hailo-model-deploy
description: "Check model compatibility and deploy a known-good vision HEF on the Raspberry Pi 5 AI HAT+ 2. Use to distinguish Hailo-10H from Hailo-8/8L targets, validate model I/O, choose the right runtime and promote or roll back a model."
---

# Decide whether a model can run on this HAT

Ask for the artifact type, its source and target architecture, the expected task, and the Pi's `hailortcli --version` and `hailortcli fw-control identify` output (serial redacted). Do not infer support from the extension, the network name, or the Pi's free RAM.

| Artifact | Next action |
|---|---|
| Classic vision **HEF** (Hailo Executable Format) | Inspect it against the connected **Hailo-10H**. A Hailo-8/8L or Hailo-15 HEF is not interchangeable; obtain a 10H build. |
| **HAR** (Hailo Archive), ONNX or TensorFlow vision graph | These are build inputs/intermediates, not runtime models. Use [conversion](../pi5-hailo-conversion/SKILL.md) on a supported build host. Renaming a file is not conversion. |
| GenAI HEF, text model tag, full VLM, or image encoder | Check the **GenAI** Zoo's API, context and on-module DRAM columns. An encoder is not a chat model. Use [local LLM/VLM](../pi5-hailo-genai/SKILL.md), not a classic vision benchmark. |
| GGUF, safetensors, PyTorch checkpoint or a hub model name | Not a directly loadable NPU model. Look for an explicitly supported Hailo artifact or conversion path; otherwise report unsupported/unverified, rather than silently falling back to CPU or cloud. |

## Stage a classic vision HEF

1. Start with a vendor 10H HEF for the task. Check the suite compatibility row for the compiler/Zoo, runtime and driver family. Record model revision, licence, trusted download/build source, expected SHA-256 and associated labels/postprocessor/config. Put the candidate in a new versioned directory beside the working copy.
2. **Device and HEF check:** on the Pi, set `HEF` to the actual candidate path. Inspect before running:

   ```bash
   sha256sum "$HEF"
   hailortcli scan
   hailortcli fw-control identify
   hailortcli parse-hef "$HEF"
   ```

   Compare the digest with the trusted manifest. From the HEF record target, graph(s), input/output names, shapes, formats, quantization and whether postprocessing such as NMS is included. Combine with the model recipe for RGB/BGR, resize/letterbox, normalization, labels and coordinate mapping. `parse-hef` only reads metadata; it does **not** prove a device ran inference.
3. **Application check:** feed one known, non-sensitive input through the release-matched app using the same preprocessing and labels as the baseline. Compare a task-specific output (e.g. top label, score within tolerance, or box and class), then validate a small set including a negative case. If the old HEF works and the new one fails to configure, inspect architecture/release/I/O first. If it runs with wrong labels or boxes, inspect the host transformations and postprocessor before recompiling.
4. **Promote only after both checks (steps 2 and 3) pass.** Deliver the HEF digest, target/release tuple, I/O contract, test fixture ID and result, and path to the previous model bundle. Switch model, labels, postprocessor and config together. If a regression appears, restore the previous bundle and repeat the same fixture.

**Manuals:** Consult the official Hailo AI SW Suite, Hailo Model Zoo, and HailoRT user guides for your installed release. Page references depend on your release's pagination, so use the guide's table of contents to locate suite compatibility, classic Zoo flow/evaluation, HEF inspection, 10H run modes, and GenAI API/memory/encoder tables sections. Do not redistribute vendor PDFs; obtain them from Hailo's official release channels.

**Citation rule:** When answering from this skill, cite the supporting manual and viewer page(s) for each product fact or command group. Use the exact manual name and section from your installed release. Distinguish vendor statements from project recommendations.

**License:** This skill is provided under the MIT License. See the LICENSE file in the repository root. It references Hailo product names and concepts for instructional purposes only; Hailo documentation and software remain subject to Hailo's own licenses.
