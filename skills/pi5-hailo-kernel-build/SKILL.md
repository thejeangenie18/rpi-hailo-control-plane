---
name: pi5-hailo-kernel-build
description: "Diagnose Hailo-10H PCIe, DKMS, headers, firmware, permissions and version mismatches after a Pi 5 kernel upgrade. Use for native HailoRT CMake builds or matching an out-of-tree kernel module, not for compiling models."
---

# Diagnose the stack before rebuilding it

Follow the first failing layer on the Pi. A visible PCI device does not prove firmware loaded; a module built for a different Pi kernel does not become compatible because both kernels are arm64.

| Layer | Read-only check | Interpret and act |
|---|---|---|
| Bus | `lspci -nnk -d 1e60:` | No 10H endpoint: return to [physical setup](../pi5-hailo-hardware/SKILL.md). Do not rebuild user space. |
| Running kernel | `uname -r`; `readlink -e /lib/modules/$(uname -r)/build`; `dkms status` | A missing build tree or a DKMS build for a different release explains many post-update failures. Boot the intended kernel; get the matching headers/flavour from the Pi repository. Look at the failed module's DKMS `make.log`, not just the apt exit code. |
| Driver bound | `lspci -nnk -d 1e60:`; `lsmod \| grep -i hailo`; `modinfo -F vermagic hailo1x_pci` | In the 5.x PCIe stack the 10H module is `hailo1x_pci`, not `hailo_pci`. Check the bound driver and that the first part of vermagic matches `uname -r`. Do not force-load a mismatch. |
| Firmware and node | `journalctl -k -b --grep='hailo\|h1x\|firmware'`; `ls -l /dev/h1x-*` | An endpoint but a firmware-load failure points to the packaged firmware/driver pair. The expected 5.x character device is `/dev/h1x-N`; `/dev/hailo0` is a Hailo-8 example. Check the actual node's owner, group and packaged udev rules. |
| User space | `command -v hailortcli`; `hailortcli --version`; `hailortcli scan`; `hailortcli fw-control identify` | Verify as the application user. Works only as administrator → fix access to the specific node; do not run the app as root. `ldd "$(command -v hailortcli)"` can reveal a stale `/usr/local` library shadowing a packaged one. |

Record the running kernel, header/module versions, installed Hailo packages (`dpkg-query -W 'hailo*'`), firmware version and the first failing layer. Redact serial numbers. Prefer repairing or restoring the matching packaged set and rebooting over installing a second driver. Stop active inference before an authorized driver change; keep a bootable previous image.

## If a source build is actually required

- **PCIe kernel module:** use the Hailo `hailort-drivers` release/tag matching the installed runtime, not a moving default branch. On the Pi, confirm the prepared tree for the running kernel includes headers and configuration. For a cross-build, match the target kernel commit/patches, `.config`, generated headers/symbol versions and compiler; a generic arm64 sysroot is not enough. In the release's driver source directory, build without installing:

  ```bash
  make pcie
  modinfo -F vermagic ./hailo1x_pci.ko
  ```

  Expect `hailo1x_pci.ko`. A successful compile is not an install or a working device. Use the release's packaging/signing and firmware steps on a spare image; don't overwrite a DKMS-managed module, bypass a signing error, or flash firmware as a diagnostic shortcut.

- **User-space CLI/library:** the release's CMake generates `hailortcli`, `libhailort` and the C++ headers. On the Pi, a native build with the system toolchain suffices:

  ```bash
  cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
  cmake --build build --target hailortcli --parallel 2
  build/hailort/hailortcli/hailortcli --version
  ```

  Keep build outputs out of system paths. A cross-built binary must be arm64 and linked against the target sysroot; an x86-64 CLI cannot be copied to the Pi. A C++ client links to `libhailort`, not the kernel `.ko`; see the release examples for `find_package(HailoRT)` usage. Model compilation is a [different workflow](../pi5-hailo-conversion/SKILL.md).

**Acceptance:** reboot the test image; repeat bus → bound module → firmware → runtime checks as the intended user, then run one previously working 10H HEF. If the baseline fails, restore the known-good image or matched package set before investigating the application.

**Manuals:** Consult the official HailoRT user guide for your installed release. Page references depend on your release's pagination, so use the guide's table of contents to locate install/device/library families, native builds/troubleshooting, out-of-tree driver/cross-build requirements, and suite release pairings sections. Do not redistribute vendor PDFs; obtain them from Hailo's official release channels.

**Citation rule:** When answering from this skill, cite the supporting manual and viewer page(s) for each product fact or command group. Use the exact manual name and section from your installed release. Distinguish vendor statements from project recommendations.

**License:** This skill is provided under the MIT License. See the LICENSE file in the repository root. It references Hailo product names and concepts for instructional purposes only; Hailo documentation and software remain subject to Hailo's own licenses.
