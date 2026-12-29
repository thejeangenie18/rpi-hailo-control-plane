---
name: pi5-hailo-conversion
description: "Convert and optimize vision models for Hailo-10H on an x86-64 build host. Use for ONNX or TensorFlow parsing, HAR to HEF compilation, Hailo Model Zoo recipes, calibration, quantization accuracy, QAT and profiling before Pi deployment."
---

# Compile a vision model for the Pi, not on the Pi

**Inputs:** model/recipe and licence, fixed example input and reference output, input/output contract, representative calibration data, separate labelled validation set, acceptable metric loss and performance target. Without calibration or a quality baseline, label the result a bring-up build, not a validated model. For LLM/VLM weights, start with [GenAI model support](../pi5-hailo-genai/SKILL.md); generic vision conversion does not imply arbitrary transformer support.

## Prepare the build host

Use x86-64 Ubuntu 22.04/24.04, Python 3.10 to 3.12 and 16 GB+ RAM (32 GB+ recommended for DFC 5.5). Windows support in this guide means WSL2, CPU-only. For production optimization, verify the DFC GPU/driver/CUDA requirements for this edition; a CPU fallback can reduce optimization to level 0. The Pi and its dedicated accelerator memory are not compiler resources.

Use the suite release matrix, not a PDF cover number alone. The 2026-10 accelerator row groups the 5.5 components; the classic Zoo's getting-started page also contains older 5.3 prerequisites. Prefer a matched released suite and its release notes. Do not install Linux compiler wheels into the Windows PDF `.venv` or the Pi runtime. On the build host, in its own checkout, create a project `.venv` with a supported interpreter only if it doesn't already exist. Example with an installed Python 3.11 and an official, verified wheel path in `DFC_WHEEL`:

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install "$DFC_WHEEL"
.venv/bin/hailo --help
```

No system/user pip. For the classic Zoo workflow also install the matching official Zoo release into that `.venv` per its guide. Keep build scripts, data manifest and exact tool versions with the release.

## Choose one build path

| Path | Workflow on the **build host** |
|---|---|
| Model already has a **classic Zoo** recipe | Set `MODEL` to the supported recipe name and `CALIB` to a directory of representative images. Run `.venv/bin/hailomz parse "$MODEL" --hw-arch hailo10h`. Set `PARSED` to its emitted HAR. Run `.venv/bin/hailomz optimize "$MODEL" --har "$PARSED" --calib-path "$CALIB"`. Set `QUANT` to that step's output, then `.venv/bin/hailomz compile "$MODEL" --har "$QUANT"`. HAR-based steps inherit the chosen architecture. Verify paths from actual tool output. |
| Custom ONNX/TF graph without a tested Zoo recipe | Use **DFC**: inspect `.venv/bin/hailo parser onnx --help` (or `parser tf`), `hailo optimize --help` and `hailo compiler --help` from the activated build venv. Set target `hailo10h` when parsing. Alternatively use `ClientRunner(hw_arch="hailo10h")`, `translate_onnx_model`, `save_har`, `optimize(calib_dataset)`, `save_har` to a new path, then `compile()` and save the returned HEF bytes. Keep native and quantized HARs separate. |

1. **After parsing:** check input sizes/layout, actual graph start/end nodes and supported operators. Run the native representation on the fixed fixture; compare to the original model before optimizing. For an unsupported operator, consult the DFC supported layers and select valid graph cuts only if the app implements the omitted processing. A successful parse of the wrong subgraph is a failure.
2. **Calibrate:** feed the model what its deployed input will see: representative lighting/classes, resize/crop, channels and value range. Apply normalization once (host or model script). Keep calibration out of the validation set. DFC recommends at least 1,024 representative inputs and a supported GPU for its normal optimization workflow; random data only tests plumbing. For non-image models follow that recipe's calibration format.
3. **Find where quality changes:** on the same held-out set compare original → parsed native → optimized full precision → quantized emulator → compiled device. Record the same task metric (e.g. top-1 or mAP) and the agreed tolerance at each stage. If native differs, fix graph cuts or preprocessing. If only quantized differs, inspect calibration coverage, ranges/outliers and layer noise; change one optimization setting and re-evaluate. Consider fine-tuning/QAT with suitable training data only after fixing these. Do not assume the HAT's INT4 headline means every model should use 4-bit activations or weights.
4. **Compile and deliver:** inspect the resulting HEF for 10H; `hailo profiler` on the matching HAR can explain compiler estimates, not camera-to-result latency. Save source revision, parser boundaries, calibration/validation IDs, model script, HARs, HEF digest, labels and metrics. Send only the runtime bundle to the Pi. Accept only after [device and application checks](../pi5-hailo-model-deploy/SKILL.md); otherwise keep the previous model.

**Manuals:** Consult the official Hailo Dataflow Compiler, Hailo Model Zoo, and Hailo AI SW Suite user guides for your installed release. Page references depend on your release's pagination, so use the guide's table of contents to locate parse, calibrate, optimize, compile, QAT, and profiler sections. Do not redistribute vendor PDFs; obtain them from Hailo's official release channels.

**Citation rule:** When answering from this skill, cite the supporting manual and viewer page(s) for each product fact or command group. Use the exact manual name and section from your installed release. Distinguish vendor statements from project recommendations.

**License:** This skill is provided under the MIT License. See the LICENSE file in the repository root. It references Hailo product names and concepts for instructional purposes only; Hailo documentation and software remain subject to Hailo's own licenses.
