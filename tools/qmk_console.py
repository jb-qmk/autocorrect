#!/usr/bin/env python3

import datetime
import sys
import time
import hid

USAGE_PAGE = 0xFF31
USAGE = 0x0074

REPORT_SIZE = 64


def console_path():
    for d in hid.enumerate():
        if d['usage_page'] == USAGE_PAGE and d['usage'] == USAGE:
            return d['path']
    return None


def listen(path, out):
    dev = hid.device()
    dev.open_path(path)
    try:
        out.write(f'\n# connected {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n')
        out.flush()
        while True:
            data = dev.read(REPORT_SIZE, 1000)
            if data:
                out.write(bytes(data).replace(b'\0', b'').decode('ascii', 'replace'))
                out.flush()
    finally:
        dev.close()


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else f'key_timing_{datetime.date.today():%Y%m%d}.log'
    print(f'Logging to {name}')
    with open(name, 'a', encoding='utf-8', newline='\n') as out:
        while True:
            path = console_path()
            if path:
                try:
                    listen(path, out)
                except OSError:
                    pass
            time.sleep(1)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
