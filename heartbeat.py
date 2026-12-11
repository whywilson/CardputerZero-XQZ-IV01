#!/usr/bin/env python3
"""Keep a Sony XQZ-IV01 Vlog Monitor awake as a DisplayPort sink.

The monitor is invisible to *any* video source until the "show" command is
written to its vendor USB device (054c:0e48).  "show" only holds the DP sink
and panel alive for ~1.000 s, so Sony's app repeats it every 400 ms.  This
daemon does the same, reconnecting whenever the monitor is replugged, and
mirrors the local HDMI connector state into the journal so a blank screen can
be triaged from `journalctl --user -u xqz-iv01-heartbeat`.

Protocol (verified by artizirk/sony-xqz-iv01):
    OUT bulk 0x02  "show"      -> enables DP sink + panel (watchdog 1 s)
    OUT bulk 0x02  "stop"      -> disables DP sink + panel
    IN  bulk 0x81  "disp_on" / "disp_off" / "flip"
No video or audio travels over this channel; video goes over DP Alt Mode.

Runs as the logged-in device user (xqz-iv01-heartbeat.service).
USB access is granted by the package's Sony-specific plugdev udev rule.
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time

try:
    import usb.core
    import usb.util
except ImportError:  # pragma: no cover
    sys.exit("pyusb is required: apt install python3-usb")

VID = 0x054C
PID = 0x0E48
INTERVAL = 0.4          # seconds between "show" heartbeats (Sony uses 400 ms)
FORCE_HDMI = False      # normal operation never writes privileged DRM controls
RETRY = 1.0             # seconds between reconnect attempts
HDMI_STATUS = "/sys/class/drm/card0-HDMI-A-1/status"
HDMI_MODES = "/sys/class/drm/card0-HDMI-A-1/modes"
WAYLAND_RUNTIME = os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
STATE_FILE = os.path.join(WAYLAND_RUNTIME, 'xqz-iv01-heartbeat.state')
OUTPUT = "HDMI-A-1"
# Same cycle as Sony's app: ORIGINAL -> HORIZONTAL -> VERTICAL -> HV.
# wlroots names them; HV (both mirrored) is a 180 deg rotation.
TRANSFORMS = ["normal", "flipped", "flipped-180", "180"]
FLIP_DEBOUNCE = 0.25


def log(msg: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}", flush=True)


class Monitor:
    """One opened 054c:0e48 device with a claimed bulk interface."""

    def __init__(self, dev):
        self.dev = dev
        self.ep_in = None
        self.ep_out = None
        self.iface = None

    def open(self) -> bool:
        dev = self.dev
        try:
            dev.set_configuration()
        except usb.core.USBError:
            pass
        cfg = dev.get_active_configuration()
        for intf in cfg:
            ep_in = ep_out = None
            for ep in intf:
                if usb.util.endpoint_type(ep.bmAttributes) != usb.util.ENDPOINT_TYPE_BULK:
                    continue
                if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN:
                    ep_in = ep
                else:
                    ep_out = ep
            if ep_in is not None and ep_out is not None:
                self.iface, self.ep_in, self.ep_out = intf, ep_in, ep_out
                break
        if self.iface is None:
            return False
        num = self.iface.bInterfaceNumber
        try:
            if dev.is_kernel_driver_active(num):
                dev.detach_kernel_driver(num)
                log(f"detached kernel driver from interface {num}")
        except (NotImplementedError, usb.core.USBError):
            pass
        try:
            usb.util.claim_interface(dev, num)
        except usb.core.USBError as exc:
            log(f"claim interface {num} failed: {exc}")
            return False
        log(f"claimed interface {num}: bulk OUT {self.ep_out.bEndpointAddress:#04x}, "
            f"bulk IN {self.ep_in.bEndpointAddress:#04x}")
        return True

    def send(self, payload: bytes) -> bool:
        try:
            self.ep_out.write(payload, timeout=100)
            return True
        except usb.core.USBError:
            return False

    def drain(self) -> list[str]:
        """Read any pending ACKs without blocking."""
        out = []
        for _ in range(8):
            try:
                raw = bytes(self.ep_in.read(self.ep_in.wMaxPacketSize or 16, timeout=10))
            except usb.core.USBTimeoutError:
                break
            except usb.core.USBError:
                break
            text = raw.decode("utf-8", errors="replace")
            for line in text.replace("\r", "\n").splitlines():
                if line.strip():
                    out.append(line.strip())
        return out

    def close(self) -> None:
        try:
            usb.util.release_interface(self.dev, self.iface.bInterfaceNumber)
        except Exception:
            pass
        try:
            usb.util.dispose_resources(self.dev)
        except Exception:
            pass


def find() -> Monitor | None:
    dev = usb.core.find(idVendor=VID, idProduct=PID)
    if dev is None:
        return None
    mon = Monitor(dev)
    if not mon.open():
        mon.close()
        return None
    return mon


def hdmi_force_on() -> str:
    """Force the HDMI connector on when nothing asserts HPD.

    The XQZ-IV01 keeps HPD low until its own `show` watchdog is fed, and the
    adapter in front of it only reports an EDID while the monitor is awake, so
    the Pi would otherwise stay at "disconnected" and never output video.
    """
    try:
        with open(HDMI_STATUS, "w") as f:
            f.write("on")
        return "forced"
    except OSError as exc:
        return f"force-failed: {exc}"


def hdmi_status() -> str:
    try:
        with open(HDMI_STATUS) as f:
            return f.read().strip()
    except OSError:
        return "absent"


def wayland_socket() -> str | None:
    for name in ("wayland-1", "wayland-0"):
        if os.path.exists(os.path.join(WAYLAND_RUNTIME, name)):
            return name
    return None


def apply_transform(transform: str) -> bool:
    sock = wayland_socket()
    if sock is None:
        log("no Wayland socket; cannot apply flip")
        return False
    env = dict(os.environ, XDG_RUNTIME_DIR=WAYLAND_RUNTIME, WAYLAND_DISPLAY=sock)
    try:
        res = subprocess.run(["wlr-randr", "--output", OUTPUT, "--transform", transform],
                             env=env, capture_output=True, timeout=5, text=True)
    except (OSError, subprocess.SubprocessError) as exc:
        log(f"wlr-randr failed: {exc}")
        return False
    if res.returncode != 0:
        log(f"wlr-randr {transform} failed: {res.stderr.strip()}")
        return False
    log(f"flip -> {transform}")
    return True


def hdmi_first_mode() -> str:
    try:
        with open(HDMI_MODES) as f:
            for line in f:
                if line.strip():
                    return line.strip()
    except OSError:
        pass
    return "-"


def run(interval: float, duration: float, force_hdmi: bool = FORCE_HDMI) -> int:
    stop = {"now": False}

    def on_signal(signum, _frame):
        log(f"signal {signum}; shutting down")
        stop["now"] = True

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    mon: Monitor | None = None
    last_hdmi = None
    last_rx = 0.0
    beats = 0
    flip_index = 0
    last_flip = 0.0
    started = time.monotonic()

    while not stop["now"]:
        if force_hdmi and hdmi_status() == "disconnected":
            log(f"HDMI-A-1 disconnected -> {hdmi_force_on()}")

        if mon is None:
            mon = find()
            if mon is None:
                status = hdmi_status()
                if status != last_hdmi:
                    log(f"waiting for monitor 054c:0e48 (HDMI-A-1={status})")
                    last_hdmi = status
                _sleep(stop, RETRY)
                continue
            log("monitor found")
            if not mon.send(b"show"):
                log("first 'show' failed; reconnecting")
                mon.close()
                mon = None
                continue

        if not mon.send(b"show"):
            log("'show' write failed (monitor unplugged?); reconnecting")
            mon.close()
            mon = None
            _sleep(stop, RETRY)
            continue
        beats += 1

        for line in mon.drain():
            last_rx = time.monotonic()
            if line == "flip":
                now = time.monotonic()
                if now - last_flip < FLIP_DEBOUNCE:
                    continue
                last_flip = now
                flip_index = (flip_index + 1) % len(TRANSFORMS)
                apply_transform(TRANSFORMS[flip_index])
            else:
                log(f"RX {line}")

        status = hdmi_status()
        if status != last_hdmi:
            log(f"HDMI-A-1 -> {status} (mode {hdmi_first_mode()})")
            last_hdmi = status

        try:
            with open(STATE_FILE, "w") as f:
                f.write(f"beats={beats} hdmi={status} mode={hdmi_first_mode()} "
                        f"uptime={time.monotonic() - started:.0f}\n")
        except OSError:
            pass

        if duration and time.monotonic() - started >= duration:
            break
        _sleep(stop, interval)

    if mon is not None:
        mon.send(b"stop")
        log("sent 'stop'")
        mon.close()
    return 0


def _sleep(stop, seconds: float) -> None:
    end = time.monotonic() + seconds
    while not stop["now"] and time.monotonic() < end:
        time.sleep(min(0.05, max(0.0, end - time.monotonic())))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--interval", type=float, default=INTERVAL)
    ap.add_argument("--duration", type=float, default=0.0)
    ap.add_argument("--transform", choices=["normal", "flipped", "flipped-180", "180", "90", "270"],
                    help="apply a display transform and exit (debug)")
    ap.add_argument("--no-force-hdmi", action="store_true",
                    help="do not force HDMI-A-1 on when HPD stays low")
    ap.add_argument("--status", action="store_true",
                    help="print the monitor and HDMI state, then exit")
    args = ap.parse_args()

    if args.transform:
        return 0 if apply_transform(args.transform) else 1
    if args.status:
        dev = usb.core.find(idVendor=VID, idProduct=PID)
        print(f"monitor 054c:0e48: {'present' if dev is not None else 'absent'}")
        print(f"HDMI-A-1: {hdmi_status()} ({hdmi_first_mode()})")
        return 0
    return run(args.interval, args.duration, FORCE_HDMI and not args.no_force_hdmi)


if __name__ == "__main__":
    sys.exit(main())
