---
name: pi5-hailo-hardware
description: "Bring up a Raspberry Pi 5 8 GB with an AI HAT+ 2 (Hailo-10H). Use for power, cooling, PCIe ribbon installation, Raspberry Pi OS, selecting hailo-h10-all and verifying first detection."
---

# Bring up the AI HAT+ 2

**Success:** after a reboot the PCIe bus sees the accelerator and HailoRT identifies it as a 10H. A camera, model download and Python environment are not needed for this check.

1. **Confirm the label and power budget.** The AI HAT+ 2 is not the AI Kit or original AI HAT+ (8L/8). Use a suitable Pi 5 USB-C supply (5 V/5 A specification) and a case with room for the HAT, heatsink and airflow. The HAT's specified ambient operating range is 0 to 50 °C; this is not a die-temperature alarm threshold.
2. **Assemble with power disconnected.** Shut down the Pi, unplug power and follow the mounting diagrams. Fit the recommended Pi Active Cooler and HAT heatsink/thermal pads before stacking. Use the supplied spacers, header and screws. Open both PCIe cable latches gently, seat the ribbon evenly at each end in the illustrated orientation, then close both latches. The GPIO header alone does not carry PCIe data. Never reseat the cable live.
3. **Check the OS and package family** before changing anything:

   ```bash
   cat /etc/os-release
   dpkg --print-architecture
   uname -r
   apt-cache policy hailo-h10-all hailo-all
   ```

   Expect Raspberry Pi OS Trixie and `arm64`. On the official HAT+ 2, PCIe Gen 3 configuration is automatic; the manual enablement instructions are for the AI Kit. Do not add an overlay or force a link speed as a first fix. On the wrong OS/architecture or with the Hailo-8 `hailo-all` stack installed, stop and plan a supported migration or use a spare clean image. The two meta-packages cannot coexist.

   ```bash
   sudo apt update
   apt-get -s install dkms hailo-h10-all
   ```

   If the candidates are from the expected Pi repositories and no unexpected removals are proposed, install with `sudo apt install dkms hailo-h10-all`, then reboot. Keep kernel driver, firmware and user-space runtime together. No pip installation provides a PCIe driver.
4. **Verify as the account that will use the board:**

   ```bash
   lspci -nnk -d 1e60:
   hailortcli scan
   hailortcli fw-control identify
   ```

   Look for the 10H endpoint (the PCI ID may display as `1e60:45c4` without a friendly name), a device from `scan`, and the 10H identity/firmware version. Do not compare the serial number or copy example output as expected. Keep a redacted record of OS, kernel, HailoRT and firmware versions.

**If a check fails:** If there is no endpoint, power off and check ribbon, power and mounting. If the endpoint is present but there is no runtime device, use [kernel/driver diagnosis](../pi5-hailo-kernel-build/SKILL.md). If identity passes, try a [known-good model](../pi5-hailo-model-deploy/SKILL.md) before changing the kernel.

**Manuals:** Consult the official Raspberry Pi 5 product brief, AI HAT+ documentation, and HailoRT user guide for your installed release. Page references depend on your release's pagination, so use the guide's table of contents to locate power, interfaces, HAT assembly, package selection, and PCIe identification sections. Do not redistribute vendor PDFs; obtain them from the official documentation channels.

**Citation rule:** When answering from this skill, cite the supporting manual and viewer page(s) for each product fact or command group. Use the exact manual name and section from your installed release. Distinguish vendor statements from project recommendations.

**License:** This skill is provided under the MIT License. See the LICENSE file in the repository root. It references Raspberry Pi and Hailo product names and concepts for instructional purposes only; vendor documentation and software remain subject to their respective licenses.
