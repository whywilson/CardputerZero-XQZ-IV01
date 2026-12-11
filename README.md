# XQZ-IV01

**A Sony XQZ-IV01 external-display control panel for CardputerZero.**

XQZ-IV01 runs on the CardputerZero's built-in **320 × 170 screen**, leaving the Sony display free to show the device's **real Linux desktop**. Adjust the external display without leaving the handheld control interface: switch it on or off, choose a video mode, change desktop scaling, rotate or mirror the picture, configure startup, and open the desktop.

Version **0.1.0** · Maintained by [whywilson](https://github.com/whywilson) · [Source](https://github.com/whywilson/CardputerZero-XQZ-IV01) · [User guide](docs/USER_GUIDE.md)

![XQZ-IV01 control panel preview](docs/screenshots/control-panel.png)

The screenshots are host-rendered previews of the shared LVGL interface. See [screenshot provenance](docs/screenshots/README.md); a separate real-device demo will accompany the Store submission.

## Hardware and desktop requirements

- A CardputerZero with its built-in 320 × 170 display and keyboard.
- A Sony XQZ-IV01 display, a **working video adapter and cable arrangement**, and suitable power for that arrangement.
- Both the video connection and the Sony USB connection. Video travels through the existing HDMI-to-USB-C video path; USB carries the heartbeat that keeps the Sony display awake and its button events. **A USB data cable alone does not stream the desktop to the display.**
- An ARM64 Linux installation with an existing Sway or Labwc desktop. The controller uses `wlr-randr` to manage the external `HDMI-A-1` output.

The application controls an existing desktop session, including Gh0st/Sway desktops and stock LightDM/Labwc sessions. On Gh0st, it can start the installed `gh0st-desktop` session as the logged-in user if no compositor is running. The application does not install a complete desktop environment.

## Install

Download **`xqz-iv01_0.1.0_arm64.deb`** from the project's [Releases page](https://github.com/whywilson/CardputerZero-XQZ-IV01/releases), copy it to the CardputerZero, and run on the device:

```sh
sudo apt install ./xqz-iv01_0.1.0_arm64.deb
```

The package supplies the control panel, desktop and launcher entries, and two per-user services: `xqz-iv01-heartbeat.service` for the Sony USB heartbeat and `xqz-iv01-settings.service` for restoring saved display settings. They run as the desktop user through `systemctl --user`. A udev rule grants Sony USB access to the `plugdev` group; normal application use requires no sudo or root process. A configured video adapter and desktop are still required.

On upgrade, legacy root heartbeat/settings services are stopped and disabled to avoid competing for the display. Backups of legacy command scripts are preserved.

Open **XQZ-IV01** from the application launcher. Select **Open desktop** to reuse the running desktop and re-enable its output, then enable **External display** if needed. If no compositor is running on Gh0st, Open desktop can start the installed `gh0st-desktop` session as the current user. Stock systems use their existing LightDM/Labwc session; the application does not start or restart LightDM. Display controls do not require a reboot or a session restart. The default CardputerZero account already belongs to `plugdev`; custom accounts need that group membership or an active `uaccess` session. The package does not alter account memberships.

See the [user guide](docs/USER_GUIDE.md) for connections, settings, and troubleshooting.

## Six controls

| Control | What it does |
| --- | --- |
| **External display** | Starts or stops the Sony USB heartbeat. Stopping it lets the Sony display power down; the built-in control panel remains available to turn it back on. |
| **Resolution** | Cycles through modes advertised by the connected video adapter, including their refresh rates. It does not create custom video timings. |
| **UI scale** | Cycles through **1×, 1.25×, 1.5×, and 2×** desktop scaling without changing the video timing. |
| **Orientation** | Cycles through normal, 90°, 180°, and 270° rotation, followed by their mirrored variants. |
| **Start at boot** | Enables or disables automatic heartbeat startup in the user's systemd service manager. The desktop's existing login configuration is retained. |
| **Open desktop** | Reuses the running desktop and re-enables its output; on Gh0st it can start the installed user desktop when no compositor is running. |

Use **Up/Down** to select a control and **Enter, Left, or Right** to apply it. On the built-in keyboard, **`;`** moves up, **`.`** moves down, and **`,`** or **`/`** applies the selected control. Press **Esc** to close the panel; the external desktop and its services continue running. Left and Right both advance a setting; they do not select opposite directions.

**Resolution and scaling are separate.** A 1280 × 720 video mode at 2× scale still sends a 1280 × 720 signal, with a logical desktop of approximately 640 × 360. Scaling changes the size of desktop interface elements, not the resolution of the built-in control panel.

## Build from source

Clone the standalone source, which includes the exact LVGL 9.5 core source snapshot used by the build:

```sh
git clone https://github.com/whywilson/CardputerZero-XQZ-IV01.git
cd CardputerZero-XQZ-IV01
```

The build requires Python 3, an AArch64 Linux GNU C++ compiler, and an ARM64 Linux development sysroot containing the target headers and libraries for FreeType, libpng, zlib, and the C/C++ runtime. **For a standalone checkout, set `LVGL_SYSROOT` explicitly**; the historical default points into the larger UserDemo workspace and is not a downloadable SDK.

```sh
LVGL_SYSROOT=/absolute/path/to/arm64-sysroot \
CXX=aarch64-linux-gnu-g++ \
./build.sh
```

An AArch64 Linux host can use its native compiler by setting `CXX=g++` and supplying an appropriate sysroot. The compiler must report an AArch64 Linux target. The build output is `dist/xqz-display`; the internal executable name is retained for integration compatibility.

The following environment variables make the build inputs explicit:

| Variable | Purpose |
| --- | --- |
| `CXX` | AArch64 Linux GNU C++ compiler executable. |
| `LVGL_SYSROOT` | ARM64 target development sysroot. Required for an independent checkout. |
| `LVGL_INCLUDE_DIR` | Directory containing `lvgl/lvgl.h`; defaults to `third_party` when the bundled snapshot is present. |
| `LVGL_CONFIG_HEADER` | LVGL configuration header; defaults to `config/lvgl_config.h`. |
| `LVGL_STATIC_LIBRARY` | Optional prebuilt LVGL archive compiled for the target with the same configuration. Otherwise the build can compile LVGL from source. |

For repeatable builds, keep the source and LVGL revisions, compiler version, sysroot contents, and LVGL configuration fixed. A compatible sysroot is an external build prerequisite; it is not included in the source repository.

## Validation and current limits

The display-control prototype was exercised on **two CardputerZero environments**: a Debian ARM64 Gh0st/Sway installation and a stock launcher/Labwc installation. Checks covered real output-mode changes, desktop scaling, display enable/disable, launcher integration, and built-in framebuffer rendering. This release migrates the heartbeat and settings to non-root user services to meet Store policy; that migration has automated tests but has not yet been retested on the unavailable devices. **Cold boot was not tested.**

- Available modes depend on the adapter's EDID. The tested arrangement advertised 1280 × 720, 720 × 480, and 640 × 480; other adapters may differ.
- Mode changes apply immediately. There is no timed confirmation or automatic rollback.
- The built-in application needs access to the SPI framebuffer and keyboard input devices, normally through the device user's video/input permissions.
- The display's physical FLIP button is handled by the heartbeat implementation. Choose an orientation in the application when you want it saved and restored.

## Acknowledgments

Sony USB heartbeat and button-protocol work is based on [artizirk/sony-xqz-iv01](https://github.com/artizirk/sony-xqz-iv01). The control interface uses [LVGL](https://github.com/lvgl/lvgl).

XQZ-IV01 is a community project by [whywilson](https://github.com/whywilson) and is not affiliated with Sony.
