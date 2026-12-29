---
name: pi5-hailo-performance
description: "Measure and tune Raspberry Pi 5 and Hailo-10H performance. Use for low FPS, frame latency, time to first token, decode tokens/s, throttling, host versus device memory pressure and reproducible A/B benchmarks."
---

# Find which part of inference is slow

Start with one [working model](../pi5-hailo-model-deploy/SKILL.md) and one goal with units, e.g. frame age at the consumer in milliseconds or time to first visible token. The HAT's 40 INT4 TOPS is not a latency or throughput target. Do not compare vendor model-only measurements directly with a camera, chat UI or streaming service.

1. **Freeze the baseline.** Record OS/kernel, runtime/firmware, model/tag+digest, model input shape or prompt length, output length, batch size, number of clients, camera rate, PSU/cooling and ambient conditions. Use the same non-sensitive fixture and output-quality test in every run. Measure cold model load separately; warm up before sampling steady state. Record trial count and duration; collect enough observations before reporting p95.
2. **Observe both memory pools and both temperatures.** On the Pi use `free -h`, `vmstat 1` and `top` for host memory pressure, swapping and CPU. `vcgencmd measure_temp` is the Pi SoC temperature; `vcgencmd get_throttled` includes current and historical power/thermal flags. Record those before and after testing. In another terminal, `hailortcli monitor` on 5.5 Hailo-10 shows device-level NNC utilization, device RAM and die temperature without `HAILO_MONITOR=1`. Do not report those as Pi process metrics. Stop samplers after the measurement window.
3. **Measure the appropriate path:**

   | Workload | Baseline and application measurement |
   |---|---|
   | Classic vision | On a compatible 10H HEF check `hailortcli benchmark --help` and, where supported, `hailortcli benchmark "$HEF"`. For the 10H inference path use `hailortcli run2 set-net "$HEF"` in the release's full asynchronous mode; confirm the selection in installed help. Do not switch to a 15-only raw/HW-only mode to improve the number. Then measure delivered FPS, drops and capture-to-result age in the **real** pipeline at the same input shape. |
   | LLM | Record separate load time, **TTFT** (request start to first non-empty streamed token), decode tokens/s after that, and total response time. Hold prompt and output budget fixed. Count model tokens, not words or HTTP chunks; if unavailable, report time and output length without inventing tokens/s. With `stream:false` you can measure total time, not TTFT. |
   | VLM | Include image capture/decode, resize and image encoding in the user-visible TTFT. Hold image number, resolution and prompt constant. Compare text-only vs one image only if the model supports both. Never run an LLM and VLM concurrently to benchmark this board. |

4. **Change one thing and measure again:**
   - Fast HEF benchmark, slow camera: try file input, then remove display or postprocessing one at a time. Watch host CPU and copies; bound queues. Drop stale frames only if freshness matters more than completeness. A deeper queue can raise FPS while worsening frame age.
   - Host switching to swap: reduce buffers, preview/UI overhead and workers; extra swap will not enlarge HAT memory. HAT allocation failure: release previous GenAI sessions, shorten history/output within the model limit or choose a smaller supported model. Distinguish a context-limit error from a DRAM allocation error.
   - Faster first minute than last: repeat a sustained trial with the documented cooling and stable power. Correlate Pi throttling flags and device temperature with the slowdown. Do not mask undervoltage or change clocks as a first fix.
   - Backlog with low compute usage: timestamp capture, preprocessing, enqueue, inference completion, postprocessing and delivery with a monotonic clock. Change batch size only if the measured latency budget allows it.
5. **Report the trade-off.** Use a run record for baseline and candidate. Keep a change only if output quality, target latency/throughput and thermal/memory headroom pass under sustained load. Otherwise restore the baseline and note the limiting stage.

**Manuals:** Consult the official HailoRT and Hailo Model Zoo GenAI user guides, and the Raspberry Pi AI HAT+ product brief, for your installed release. Page references depend on your release's pagination, so use the guide's table of contents to locate run2/benchmark and Hailo-10 monitor, load time/TTFT/TPS/DRAM tables, single GenAI model constraint, and HAT+ thermal specification sections. Do not redistribute vendor PDFs; obtain them from the official documentation channels.

**Citation rule:** When answering from this skill, cite the supporting manual and viewer page(s) for each product fact or command group. Use the exact manual name and section from your installed release. Distinguish vendor statements from project recommendations.

**License:** This skill is provided under the MIT License. See the LICENSE file in the repository root. It references Hailo and Raspberry Pi product names and concepts for instructional purposes only; vendor documentation and software remain subject to their respective licenses.
