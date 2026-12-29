---
name: pi5-hailo-vision
description: "Isolate camera or vision pipeline failures on Raspberry Pi 5 with Hailo-10H. Use for rpicam-apps, Picamera2, TAPPAS, GStreamer caps, blank overlays, wrong boxes, postprocessing or dropped frames."
---

# Debug camera capture separately from inference

Use a non-sensitive fixture such as a labelled mug or a short consented test clip. First pass [hardware detection](../pi5-hailo-hardware/SKILL.md) and [HEF checks](../pi5-hailo-model-deploy/SKILL.md). A model, a camera and an overlay are three different things to test.

1. **Capture only, on the Pi:** use the distro's `rpicam-apps`. Run `rpicam-hello --list-cameras`, then `rpicam-hello -n -t 5000` for a bounded headless test. On a Pi with a display, omit `-n` to inspect the preview. If no camera is listed, check the CSI camera/cable and camera stack, not PCIe. End other camera consumers before testing.
2. **Inference without a live camera:** use a known-good 10H vision HEF. If using the TAPPAS example checkout, run from its detection example directory, with `CLIP` set to a local video. Inspect the pipeline before running it:

   ```bash
   ./detection.sh --arch h10 --input "$CLIP" --print-gst-launch
   ./detection.sh --arch h10 --input "$CLIP" --show-fps
   ```

   TAPPAS 5.5's example defaults to `h8`. Its selector is `h10`; the DFC architecture name is `hailo10h`. The full TAPPAS example tree is not guaranteed to be installed by the Pi core package. For missing GStreamer elements, inspect `gst-inspect-1.0 hailonet` and `gst-inspect-1.0 hailofilter` under the app's account. Use the release's headless sink if there is no display; an unavailable display is not an NPU failure.
3. **Overlay with rpicam-assets (Pi AI package only):** check for a posted JSON that matches the candidate HEF.

   ```bash
   find /usr/share/rpi-camera-assets -iname '*hailo*.json'
   ```

   Inspect the JSON for the model and postprocessor; confirm the referenced HEF/labels exist for 10H. Set `POSTPROCESS` to that JSON's full path. Run `rpicam-hello -t 5000 --post-process-file "$POSTPROCESS"` for a short preview (add `-n` when headless and inspect metadata instead of the overlay). If no matching asset is installed, use the packaged examples for the installed release or the file pipeline above; don't substitute an 8L HEF with the same network name.
4. **Locate bad results by stage:** sensor → Pi ISP/camera stream → resize/colour conversion → `hailonet` → decode/NMS/labels → overlay or sink. Compare a fixed frame to the model's reference at each boundary. Check negotiated caps, dimensions and channel order before inference; avoid normalizing twice. Correct scores but misplaced boxes suggest a missing inverse letterbox/crop transform. Correct metadata but no overlay suggests the renderer, not the model. For Picamera2, capture a plain frame first and check the returned array's shape, strides and channel order rather than assuming them from its format name.
5. **If frames drop**, compare file input with live input, then disable only the display/overlay. Measure capture rate, inference rate, queue depth and output frame age, not just overlay FPS. Enable bounded GStreamer diagnostics on a synthetic clip only. [Performance tuning](../pi5-hailo-performance/SKILL.md) covers interpreting a fast NPU with a slow pipeline.

**Deliver:** source type/resolution, sensor-only result, HEF hash, selected JSON or printed pipeline, first failing stage, and the smallest non-sensitive input that shows it. Do not attach raw camera footage by default.

**Manuals:** Consult the official Raspberry Pi AI software documentation, TAPPAS user guide, PiSP specification, and RP1 peripherals documentation for your installed release. Page references depend on your release's pagination, so use the guide's table of contents to locate camera AI/example assets, TAPPAS detection flags/tracing, PiSP front/back-end and camera integration, and RP1 peripheral controller sections. Do not redistribute vendor PDFs; obtain them from the official documentation channels.

**Citation rule:** When answering from this skill, cite the supporting manual and viewer page(s) for each product fact or command group. Use the exact manual name and section from your installed release. Distinguish vendor statements from project recommendations.

**License:** This skill is provided under the MIT License. See the LICENSE file in the repository root. It references Raspberry Pi, TAPPAS, and Hailo product names and concepts for instructional purposes only; vendor documentation and software remain subject to their respective licenses.
