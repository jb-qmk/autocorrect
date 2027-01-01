#!/usr/bin/env python3
"""Reads from the keyboard how often its autocorrect rules are used, and puts saved statistics back.

    correction_statistics.py retrieve FILE      keyboard -> FILE (JSON), and a summary on the screen
    correction_statistics.py restore FILE       FILE -> keyboard, replaces its counters
    correction_statistics.py show FILE          the summary of a saved FILE

A file can be restored only to a keyboard with the same dictionary. The keyboard must be connected with a cable.
Needs the hidapi package, except for `show`. The protocol is described in statistics_raw_hid.c.
"""

import argparse
import json
import struct
import sys
from datetime import datetime
from pathlib import Path

from compile_dictionary import UNDO_COUNTER, CounterLayout

USAGE_PAGE = 0xFF60
USAGE = 0x61
REPORT_SIZE = 32
HEADER = struct.Struct('<4sBB')
PAYLOAD_SIZE = REPORT_SIZE - HEADER.size
PROTOCOL_ID = b'ACS1'
TIMEOUT_MS = 3000
COUNTERS_PER_RESPONSE = PAYLOAD_SIZE // 2
COUNTERS_PER_REQUEST = (PAYLOAD_SIZE - 4) // 2

DESCRIBE, READ_JSON, READ_COUNTERS, RESTORE_BEGIN, RESTORE_COUNTERS, RESTORE_COMMIT = range(1, 7)
ERRORS = {
    1: 'The keyboard does not know this command',
    2: 'The statistics belong to another dictionary',
    3: 'The keyboard got the counters out of order',
    4: 'The keyboard failed to write its EEPROM',
}


class Keyboard:
    """`exchange`: sends a 32-byte report and returns the 32-byte response."""

    def __init__(self, exchange):
        self.exchange = exchange

    def request(self, command, payload=b''):
        report = HEADER.pack(PROTOCOL_ID, command, 0) + payload.ljust(PAYLOAD_SIZE, b'\0')
        response = self.exchange(report)
        if len(response) != REPORT_SIZE:
            raise RuntimeError('No response. Is the firmware built with the autocorrect statistics?')
        protocol_id, answered_command, status = HEADER.unpack_from(response)
        if protocol_id != PROTOCOL_ID or answered_command != command:
            raise RuntimeError('Unexpected response')
        if status:
            raise RuntimeError(ERRORS.get(status, f'Error {status}'))
        return response[HEADER.size:]

    def retrieve(self):
        _, json_length, counter_count, persistent = struct.unpack_from('<IHHB', self.request(DESCRIBE))
        text = b''.join(self.request(READ_JSON, struct.pack('<H', offset))
                        for offset in range(0, json_length, PAYLOAD_SIZE))
        counters = []
        for first in range(0, counter_count, COUNTERS_PER_RESPONSE):
            counters += struct.unpack(f'<{COUNTERS_PER_RESPONSE}H', self.request(READ_COUNTERS, struct.pack('<H', first)))
        return json.loads(text[:json_length]), counters[:counter_count], bool(persistent)

    def restore(self, dictionary_id, counters):
        self.request(RESTORE_BEGIN, struct.pack('<I', dictionary_id))
        for first in range(0, len(counters), COUNTERS_PER_REQUEST):
            chunk = counters[first:first + COUNTERS_PER_REQUEST]
            self.request(RESTORE_COUNTERS, struct.pack(f'<HH{len(chunk)}H', first, len(chunk), *chunk))
        self.request(RESTORE_COMMIT)


def explain(dictionary, counters):
    """Assigns the counters to seed files, slices of the ranked rules and kinds of mistakes."""
    layout = CounterLayout(**dictionary['layout'])
    ranked_rule_count = dictionary['rule_count'] - dictionary['seed_rule_count']

    seed = [{'file': name, 'kinds': {kind: counters[layout.seed_counter(index, kind)] for kind in layout.seed_kinds}}
            for index, name in enumerate(layout.seed_files)]
    ranked = []
    for index in range(layout.slice_count):
        first_rule = index * layout.slice_size + 1
        ranked.append({
            'first_rule': first_rule,
            'last_rule': min(first_rule + layout.slice_size - 1, ranked_rule_count),
            'kinds': {kind: counters[layout.slice_counter(index, kind)] for kind in layout.ranked_kinds},
        })
    for group in seed + ranked:
        group['corrections'] = sum(group['kinds'].values())

    ranked_corrections = sum(group['corrections'] for group in ranked)
    corrections_so_far = 0
    for group in ranked:
        corrections_so_far += group['corrections']
        group['cumulative_share'] = round(corrections_so_far / ranked_corrections, 4) if ranked_corrections else 0
    return {'undone': counters[UNDO_COUNTER], 'seed': seed, 'ranked': ranked}


def print_summary(statistics):
    dictionary, explained = statistics['dictionary'], statistics['explained']
    seed, ranked = explained['seed'], explained['ranked']
    kept, undone = sum(group['corrections'] for group in seed + ranked), explained['undone']
    print(f"Dictionary {dictionary['dictionary_id']} {dictionary['description']}, {dictionary['rule_count']} rules")
    print(f'Corrections: {kept}, and {undone} more taken back with Backspace')

    print('\nSeed files')
    for group in seed:
        print(f"  {group['file']:<20} {group['corrections']:>7}")

    print('\nRanked rules           corrections   cumulative')
    for group in ranked:
        rules = f"{group['first_rule']}-{group['last_rule']}"
        print(f"  {rules:<20} {group['corrections']:>11} {group['cumulative_share']:>12.1%}")

    print('\nKind of mistake             seed       ranked')
    for kind in sorted({kind for group in seed + ranked for kind in group['kinds']}):
        seed_count, ranked_count = (sum(group['kinds'].get(kind, 0) for group in groups) for groups in (seed, ranked))
        print(f'  {kind:<20} {seed_count:>9} {ranked_count:>12}')


def open_keyboard(vid, pid, interface):
    import hid

    def is_raw_hid(device):
        if interface is not None:
            return device['interface_number'] == interface
        return device['usage_page'] == USAGE_PAGE and device['usage'] == USAGE

    devices = [device for device in hid.enumerate(vid or 0, pid or 0) if is_raw_hid(device)]
    if len(devices) != 1:
        raise RuntimeError(f'Expected one Raw HID interface, found {len(devices)}: check --vid, --pid and --interface')
    connection = hid.device()
    connection.open_path(devices[0]['path'])

    def exchange(report):
        packet = b'\0' + report
        if connection.write(packet) != len(packet):
            raise RuntimeError('Incomplete HID write')
        return bytes(connection.read(REPORT_SIZE, TIMEOUT_MS))

    return Keyboard(exchange)


def load(path):
    statistics = json.loads(path.read_text(encoding='utf-8'))
    return statistics | {'explained': explain(statistics['dictionary'], statistics['counters'])}


def retrieve(keyboard, path):
    dictionary, counters, persistent = keyboard.retrieve()
    statistics = {
        'retrieved_at': datetime.now().astimezone().isoformat(timespec='seconds'),
        'persistent': persistent,
        'dictionary': dictionary,
        'counters': counters,
        'explained': explain(dictionary, counters),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(statistics, indent=2) + '\n', encoding='utf-8')
    return statistics


def restore(keyboard, path):
    statistics = load(path)
    keyboard.restore(int(statistics['dictionary']['dictionary_id'], 0), statistics['counters'])
    return statistics


def main():
    def number(text):
        return int(text, 0)

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=('retrieve', 'restore', 'show'))
    parser.add_argument('file', type=Path)
    parser.add_argument('--vid', type=number)
    parser.add_argument('--pid', type=number)
    parser.add_argument('--interface', type=int, help='USB interface number, when the Raw HID one is not found by itself')
    args = parser.parse_args()
    try:
        if args.command == 'show':
            statistics = load(args.file)
        else:
            action = {'retrieve': retrieve, 'restore': restore}[args.command]
            statistics = action(open_keyboard(args.vid, args.pid, args.interface), args.file)
    except (ImportError, OSError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1
    print_summary(statistics)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
