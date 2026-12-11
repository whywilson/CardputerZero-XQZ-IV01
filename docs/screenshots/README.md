# Screenshot provenance

`control-panel.png` and `desktop-controls.png` are host-rendered UI previews.
They are rendered by LVGL 9.5 from the same `main/ui.hpp` used by the ARM64
application, using representative local state. They are not photographs or
claims of a new hardware test. The PNG metadata records the renderer and UI
source hash.

Regenerate them with:

```sh
python3 tools/render_preview.py
```

A separate real-device demonstration video is required by the CardputerZero
Store before a first-release submission can be approved. The maintainer will
provide that video in the submission PR.
