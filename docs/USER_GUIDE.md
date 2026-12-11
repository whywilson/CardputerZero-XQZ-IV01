# XQZ-IV01 user guide

XQZ-IV01 controls a Sony XQZ-IV01 external display from the CardputerZero's built-in 320 × 170 screen. The external screen shows the device's system desktop, supplied by Sway or Labwc. Closing the control panel leaves the desktop running.

For downloads and source, visit [whywilson/CardputerZero-XQZ-IV01](https://github.com/whywilson/CardputerZero-XQZ-IV01). Installation and build requirements are in the [README](../README.md).

## 1. Connect the display

Use the same video adapter, cables, and power arrangement that already works with your Sony display:

```text
CardputerZero HDMI output ── working video adapter ── Sony video input
CardputerZero USB host    ── USB data connection  ── Sony USB interface
```

Some adapters combine these connections physically. Follow the adapter's requirements for power and cable direction. The application does not replace the video adapter or make an incompatible cable arrangement work.

The video path carries the desktop picture. The USB connection carries the heartbeat that keeps the Sony display awake and its button events. **USB data alone does not carry a streamed desktop picture.** A connected USB status therefore does not prove that the video path is working.

## 2. Install and open the application

On the CardputerZero, install the release package:

```sh
sudo apt install ./xqz-iv01_0.1.0_arm64.deb
```

The package provides the control panel, launcher entries, Sony heartbeat, and saved-settings integration. The heartbeat and settings services run as the desktop user under `systemctl --user`, using `xqz-iv01-heartbeat.service` and `xqz-iv01-settings.service`. Normal application use requires no sudo or root process. A working Sway or Labwc desktop and video connection are still required.

The package's `70-xqz-iv01.rules` udev rule grants Sony USB access to the `plugdev` group. If installation adds your account to that group, start a new login session to activate the membership. Reconnect the Sony USB cable if necessary so its access rule takes effect.

Upgrades stop and disable legacy root heartbeat/settings services so that only the user services control the display. Backups of legacy command scripts are preserved.

Open **XQZ-IV01** in the application launcher. The top status line shows USB presence, heartbeat on/off state, and the current desktop video mode. Select **Open desktop** to reuse the running desktop and re-enable its output. Then select **External display** to enable it if necessary.

If no compositor is running on Gh0st, Open desktop can start the installed `gh0st-desktop` session as the current user. Stock systems use the existing LightDM/Labwc session; Open desktop does not start or restart LightDM. Display controls require no reboot or session restart.

![The built-in XQZ-IV01 control panel](screenshots/control-panel.png)

## 3. Navigate with the keyboard

| Action | Built-in keyboard | Arrow-key equivalent |
| --- | --- | --- |
| Select the previous control | `;` | Up |
| Select the next control | `.` | Down |
| Apply or advance the selected control | `,`, `/`, or Enter | Left, Right, or Enter |
| Close the control panel | Esc | Esc |

Use the physical punctuation keys directly. These mappings account for the CardputerZero keyboard's hardware key codes. Left and Right both advance a setting; neither moves backward through its values.

There are six controls, with five rows visible at once. Moving down to **Open desktop** scrolls the list. Wait for an action to finish before applying the next one. The panel reports backend errors in its message area.

## 4. Choose display settings

### External display

This control starts or stops the Sony heartbeat. When it stops, the display's watchdog powers the Sony panel down. The compositor's output configuration is retained so the desktop can resume when the display is enabled again.

Turning the external display off does not close the control panel. Use the built-in screen to turn it back on. USB presence and display on/off are separate status values: the USB cable may remain connected while the heartbeat is off.

### Resolution

Each press advances to the next video mode reported by the connected adapter. The refresh rate is part of the mode. For example, `1280x720@60` means a 1280 × 720 signal at 60 Hz.

The tested adapter advertised 1280 × 720, 720 × 480, and 640 × 480. Your adapter may offer different modes or refresh rates. The application accepts advertised modes only and does not generate custom timings.

Changes take effect immediately. There is no automatic rollback timer. If a mode looks wrong, keep using the built-in panel to select another advertised mode.

### UI scale

The scale sequence is **1× → 1.25× → 1.5× → 2× → 1×**. A larger scale makes desktop interface elements larger and reduces the logical space available to desktop windows.

| Video signal | Scale | Approximate logical desktop |
| --- | --- | --- |
| 1280 × 720 | 1× | 1280 × 720 |
| 1280 × 720 | 1.25× | 1024 × 576 |
| 1280 × 720 | 1.5× | 853 × 480 |
| 1280 × 720 | 2× | 640 × 360 |

The video signal stays at the chosen resolution. Desktop scaling does not change the built-in 320 × 170 control panel.

### Orientation

This control cycles through normal, 90°, 180°, and 270° rotation, then mirrored variants: flipped, flipped-90, flipped-180, and flipped-270.

The Sony display's physical FLIP button is handled by the heartbeat implementation. Set the orientation in the application when you want that choice saved and restored. A temporary change made with a hardware button may be replaced when saved settings are reapplied.

### Start at boot

This setting enables or disables automatic startup of the Sony heartbeat in the user's systemd service manager. User services normally start with the user's login session; this is separate from the desktop's login policy. The application retains the existing Gh0st or LightDM desktop startup configuration.

Startup enable/disable was configured and checked during device validation. A cold-boot test has not yet been performed.

### Open desktop

This reuses a running Sway or Labwc desktop and re-enables its external output. When no compositor is running on Gh0st, it can launch the installed `gh0st-desktop` session as the current user. On stock systems, an existing LightDM/Labwc session must be available. The application does not start or restart LightDM, provide a separate desktop shell, or install a desktop environment.

## 5. Saved settings

Resolution, scale, and orientation are saved for the desktop user in `~/.config/xqz-display/settings.json`. The internal `xqz-display` name remains in commands and paths for integration compatibility; the application is shown as **XQZ-IV01**.

The settings service watches for a usable Wayland desktop and reapplies saved settings when a session appears or the heartbeat is enabled again. A saved mode must still be advertised by the currently connected adapter. If you change adapters, choose a supported mode for the new adapter.

Closing the panel with Esc does not stop the heartbeat or settings service.

## 6. Troubleshooting

| Symptom | What to check |
| --- | --- |
| **Waiting for Sony USB / USB offline** | Check the Sony USB data connection and the adapter's power. The video cable alone does not provide the USB heartbeat interface. |
| **USB connected, but no picture** | Check the separate video path, adapter direction, and power. Select Open desktop and enable External display. USB presence alone does not confirm a video signal. |
| **Desktop is not running** | On Gh0st, select Open desktop with `gh0st-desktop` installed. On stock systems, check that your existing LightDM/Labwc login session is running. |
| **Heartbeat cannot access Sony USB** | Check that the desktop user belongs to `plugdev`, activate new group membership with a fresh login, and reconnect USB to apply the udev rule. |
| **Saved mode is not advertised** | The adapter's available modes changed. Select another mode in Resolution or use a mode reported by the current adapter. |
| **Desktop text is too small or too large** | Adjust UI scale. Change Resolution separately if you need a different video timing. |
| **Panel cannot open its framebuffer or keyboard** | Check the device user's video/input permissions and that another foreground application does not hold the APPLaunch display lock. |
| **Picture has the wrong orientation** | Cycle Orientation in the panel to save the desired rotation or mirrored mode. |

For command-line diagnostics, run these as the same user that owns the desktop session:

```sh
python3 /usr/share/APPLaunch/apps/xqz-display/controller.py status
python3 /usr/share/APPLaunch/apps/xqz-display/controller.py enable
python3 /usr/share/APPLaunch/apps/xqz-display/controller.py disable
python3 /usr/share/APPLaunch/apps/xqz-display/controller.py reconnect
```

To set an exact mode, use a value advertised by your adapter. For an adapter that offers `1280x720@60`, for example:

```sh
python3 /usr/share/APPLaunch/apps/xqz-display/controller.py mode=1280x720@60
python3 /usr/share/APPLaunch/apps/xqz-display/controller.py scale=1
python3 /usr/share/APPLaunch/apps/xqz-display/controller.py transform=normal
```

Inspect the relevant service logs locally:

```sh
systemctl --user status xqz-iv01-heartbeat.service xqz-iv01-settings.service
journalctl --user -u xqz-iv01-heartbeat -u xqz-iv01-settings --no-pager -n 40
```

## Validation scope

The application has been exercised on two CardputerZero installations: Gh0st with Sway and the stock launcher with Labwc. Real output-mode changes, scaling, heartbeat enable/disable, launcher integration, and built-in control-panel rendering were checked. Startup configuration was inspected, but **cold boot was not tested**. Compatibility with every adapter, desktop image, or custom compositor configuration has not been established.

Sony heartbeat and button-protocol research is credited to [artizirk/sony-xqz-iv01](https://github.com/artizirk/sony-xqz-iv01).
