#!/usr/bin/env python3

import argparse
import datetime
import logging
import time
from pathlib import Path
import sys

if sys.platform == "linux":
    import hidraw as hid
else:
    import hid

USAGE_PAGE = 0xFF31
USAGE = 0x0074
READ_SIZE = 64
READ_TIMEOUT_MS = 1000
RECONNECT_DELAY = 2

log = logging.getLogger("qmk-console")


def is_console(device):
    return (
            device.get("usage_page") == USAGE_PAGE
            and device.get("usage") == USAGE
    )


def describe(device):
    return (
        f"{device['vendor_id']:04X}:{device['product_id']:04X} "
        f"{device.get('product_string')} "
        f"page=0x{(device.get('usage_page') or 0):04X} "
        f"usage=0x{(device.get('usage') or 0):04X} "
        f"interface={device.get('interface_number')}"
    )


def list_devices():
    devices = hid.enumerate()

    log.info("Found %d HID interfaces", len(devices))

    for device in devices:
        marker = "[CONSOLE]" if is_console(device) else "         "
        log.info("%s %s", marker, describe(device))
        log.debug("Path: %r", device.get("path"))


def listen(device, out):
    dev = hid.device()

    try:
        log.info("Opening %s", describe(device))
        log.debug("Path: %r", device["path"])

        try:
            dev.open_path(device["path"])
        except OSError as exc:
            log.error("Cannot open HID device: %r", exc)
            return

        log.info("Connected, waiting for data")

        out.write(f"\n# connected {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n")
        out.flush()

        first_report = True

        while True:
            try:
                data = dev.read(READ_SIZE, READ_TIMEOUT_MS)
            except OSError as exc:
                log.warning("HID read failed: %r", exc)
                return

            if not data:
                continue

            if first_report:
                log.info("First HID report received: %d bytes", len(data))
                first_report = False

            log.debug("Received %d bytes: %r", len(data), bytes(data))

            payload = bytes(data).rstrip(b"\0").decode("ascii", "replace")
            out.write(payload)
            out.flush()

            out.write(payload)
            out.flush()

            sys.stdout.write(payload)
            sys.stdout.flush()

    finally:
        try:
            dev.close()
        except OSError as exc:
            log.warning("HID close failed: %r", exc)

        log.info("HID session ended")


def run(out):
    waiting = False

    while True:
        try:
            devices = hid.enumerate()
        except OSError as exc:
            log.error("HID enumeration failed: %r", exc)
            time.sleep(RECONNECT_DELAY)
            continue

        consoles = [device for device in devices if is_console(device)]

        if consoles:
            waiting = False
            listen(consoles[0], out)
            log.info("Reconnecting in %d seconds", RECONNECT_DELAY)
        elif not waiting:
            log.info(
                "Waiting for QMK console (%d HID interfaces found)",
                len(devices)
            )
            waiting = True

        time.sleep(RECONNECT_DELAY)


def main():
    parser = argparse.ArgumentParser(description="QMK console logger")
    parser.add_argument(
        "file",
        nargs="?",
        default=f"qmk_console_{datetime.date.today():%Y%m%d}.log"
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("-l", "--list", action="store_true")

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S"
    )

    log.info("HID module: %s", hid.__file__)

    if not callable(getattr(hid, "device", None)):
        parser.exit(1, "Incompatible HID module. Use the 'hidapi' package.\n")

    if args.list:
        list_devices()
        return

    log.info("Logging to %s", Path(args.file).resolve())

    try:
        with open(args.file, "a", encoding="utf-8", newline="\n") as out:
            run(out)
    except KeyboardInterrupt:
        log.info("Stopped by user")


if __name__ == "__main__":
    main()
