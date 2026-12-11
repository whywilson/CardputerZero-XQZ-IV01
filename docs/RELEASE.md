# XQZ-IV01 0.1.0

Initial public release for CardputerZero (ARM64 Linux, glibc 2.38 or newer).

## Included

- Built-in 320x170 display control panel with the XQZ-IV01 name.
- External display enable/disable, advertised HDMI modes, desktop scaling,
  orientation, user-session startup and desktop output controls.
- Bundled Sony USB heartbeat and saved-settings services running as the device user.
- Sony-specific USB permission rule and migration from the recognized manual install.
- English documentation, original 256x256 icon and two generated UI previews.
- Exact LVGL core sources, application sources and third-party license notices.

## Validation

The standalone checkout was rebuilt from its bundled LVGL source snapshot.
All 14 controller and package regression tests pass. Two successive package
builds produce identical bytes. Debian archive metadata and the catalog's
installation-path and store-metadata policies pass. A locale advisory is
expected because this release intentionally provides English only.

The display-control prototype was tested on two CardputerZero desktop
environments (Gh0st/Sway and the stock launcher/Labwc). Devices were unavailable
for this publication, so the final non-root service migration has automated
coverage but still needs a real-device retest. Cold boot has not been tested.
The listed screenshots are host-rendered previews of the actual shared UI,
not new device captures.

## Store review

A first release requires a real-device video showing launch, main features
and exit before Store maintainers can approve it. The developer will add the
video link to the catalog pull request separately. Publishing the source and
GitHub Release does not itself make the app live in the Store.
