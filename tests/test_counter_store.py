"""Tests counter_store.c on a storage that loses power in the middle of a write.

The main check: power is cut at every single page write of a run, in every way a page can be
left behind. After each cut the counters read back must be the counters as they were after
some earlier change, and only a few changes may be missing.
"""
import ctypes as c
import random
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE_SIZE = 32
COUNTER_MAX = 65535
JOURNAL_PAGE_CAPACITY = 12
OWNER = 0x1234
OTHER_OWNER = 0x1235

# (counters, journal pages, flush threshold)
DEFAULT_GEOMETRY = (128, 16, 8)
GEOMETRIES = [DEFAULT_GEOMETRY, (256, 16, 12), (128, 4, 8), (30, 3, 3), (12, 1, 1), (13, 2, 12)]

UNCHANGED, COMPLETE, PARTIAL, FILLED, BITS_CLEARED, BITS_SET, GARBAGE = range(7)
# How the page being written looks after the power loss: (kind, parameter).
TORN_PAGES = [(UNCHANGED, 0), (COMPLETE, 0), (BITS_CLEARED, 0), (BITS_SET, 0), (GARBAGE, 0), (FILLED, 0x00), (FILLED, 0xff),
              *[(PARTIAL, written_bytes) for written_bytes in (1, 4, 6, 16, 30, 31)]]


class Store:
    def __init__(self, path):
        self.lib = c.CDLL(str(path))
        self.lib.counter_store_init.argtypes = [c.c_uint32]
        self.lib.counter_store_increment.argtypes = [c.c_uint8]
        self.lib.counter_store_decrement.argtypes = [c.c_uint8]
        self.lib.counter_store_read.argtypes = [c.c_uint8]
        self.lib.counter_store_read.restype = c.c_uint16
        self.lib.counter_store_has_failed.restype = c.c_bool
        self.lib.mock_power_is_off.restype = c.c_bool
        self.lib.mock_lose_power.argtypes = [c.c_long, c.c_int, c.c_uint8, c.c_char_p]
        self.lib.mock_break_page.argtypes = [c.c_int]
        self.lib.mock_page_write_count.argtypes = [c.c_uint8]
        self.lib.mock_page_write_count.restype = c.c_ulong
        self.counter_count = self.lib.mock_counter_count()
        self.page_count = self.lib.mock_page_count()
        self.counter_page_count = self.lib.mock_counter_page_count()
        self.journal_page_count = self.lib.mock_journal_page_count()
        self.flush_threshold = self.lib.mock_flush_threshold()
        self.storage_size = self.page_count * PAGE_SIZE

    def set_storage(self, content):
        assert len(content) == self.storage_size
        self.lib.mock_set_storage(content)

    def get_storage(self):
        content = c.create_string_buffer(self.storage_size)
        self.lib.mock_get_storage(content)
        return content.raw

    def start(self, owner=OWNER):
        """Power on: everything in RAM is lost, the counters are read from the storage."""
        self.lib.mock_power_on()
        self.lib.counter_store_init(owner)

    def change(self, counter, delta):
        if delta > 0:
            self.lib.counter_store_increment(counter)
        else:
            self.lib.counter_store_decrement(counter)

    def task(self, times=1):
        self.lib.mock_call_task(times)

    def flush(self):
        self.lib.counter_store_flush()

    def values(self):
        return [self.lib.counter_store_read(counter) for counter in range(self.counter_count)]

    def has_failed(self):
        return self.lib.counter_store_has_failed()

    def lose_power(self, writes_before, torn, parameter, garbage):
        self.lib.mock_lose_power(writes_before, torn, parameter, garbage)

    def replace_all(self, values):
        self.lib.counter_store_replace_all((c.c_uint16 * self.counter_count)(*values))

    def power_is_off(self):
        return self.lib.mock_power_is_off()

    def break_page(self, page):
        self.lib.mock_break_page(-1 if page is None else page)

    def clear_write_counts(self):
        self.lib.mock_clear_write_counts()

    def page_writes(self):
        return [self.lib.mock_page_write_count(page) for page in range(self.page_count)]

    def writes(self):
        return sum(self.page_writes())


def build(folder, geometry):
    counter_count, journal_page_count, flush_threshold = geometry
    library = Path(folder) / f'counter_store_{counter_count}_{journal_page_count}_{flush_threshold}.so'
    subprocess.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-pedantic', '-shared', '-fPIC',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    f'-DCOUNTER_STORE_COUNTER_COUNT={counter_count}',
                    f'-DCOUNTER_STORE_JOURNAL_PAGE_COUNT={journal_page_count}',
                    f'-DCOUNTER_STORE_FLUSH_THRESHOLD={flush_threshold}',
                    '-I', str(ROOT), str(ROOT / 'counter_store.c'), str(ROOT / 'tests/mocks/counter_storage.c'),
                    '-o', str(library)], check=True)
    return Store(library)


def changed(value, delta):
    return min(max(value + delta, 0), COUNTER_MAX)


def make_operations(rng, count, store, task_calls):
    """A list of (delta, counter, number of counter_store_task calls after the change).

    Half of the changes hit a few counters, the rest any counter; one in five is a decrement.
    """
    hot_counters = [rng.randrange(store.counter_count) for _ in range(5)]
    operations = []
    for _ in range(count):
        counter = rng.choice(hot_counters) if rng.random() < 0.5 else rng.randrange(store.counter_count)
        delta = -1 if rng.random() < 0.2 else 1
        operations.append((delta, counter, rng.choice(task_calls)))
    return operations


def run(store, operations, model):
    """Makes the changes until the power is lost. Returns the counters after 0, 1, 2... changes.

    A decrement of a counter at zero changes nothing and adds no state.
    """
    states = [tuple(model)]
    for delta, counter, task_calls in operations:
        store.change(counter, delta)
        if store.power_is_off():
            break
        if changed(model[counter], delta) != model[counter]:
            model[counter] = changed(model[counter], delta)
            states.append(tuple(model))
        store.task(task_calls)
        if store.power_is_off():
            break
    return states


def count_lost_changes(restored, states):
    """Finds the latest state equal to the restored counters; returns how many changes came after it."""
    for lost in range(len(states)):
        if states[-1 - lost] == restored:
            return lost
    raise AssertionError('The counters read after the power loss match no state before it')


def make_storages(store, rng):
    """Storage contents to start from: as QMK initialises it, never written, random, and used for a long time."""
    storages = {
        'zeros': bytes(store.storage_size),
        'erased': b'\xff' * store.storage_size,
        'random': rng.randbytes(store.storage_size),
    }
    store.set_storage(storages['zeros'])
    store.start()
    model = [0] * store.counter_count
    run(store, make_operations(rng, 40 * store.journal_page_count * store.flush_threshold, store, [1, 2, 3]), model)
    store.flush()
    assert store.values() == model and not store.has_failed()
    storages['used'] = store.get_storage()
    store.start(OTHER_OWNER)
    assert not any(store.values()), 'Counters of another owner were read'
    run(store, make_operations(rng, 5 * store.journal_page_count * store.flush_threshold, store, [1, 2, 3]), [0] * store.counter_count)
    store.flush()
    storages['used by another owner'] = store.get_storage()
    return storages


def exercise_power_loss(store, rng, storage, task_calls, max_lost_changes):
    """Cuts the power at every page write of a run. Returns (power losses checked, most changes lost)."""
    operations = make_operations(rng, 3 * store.journal_page_count * store.flush_threshold + 30, store, task_calls)
    later_operations = make_operations(rng, 2 * store.journal_page_count * store.flush_threshold + 20, store, task_calls)
    garbage = rng.randbytes(PAGE_SIZE)

    store.set_storage(storage)
    store.start()
    start_values = store.values()
    store.clear_write_counts()
    run(store, operations, list(start_values))
    assert not store.power_is_off() and not store.has_failed()
    write_count = store.writes()
    assert write_count > 0

    most_lost = 0
    for writes_before in range(write_count):
        for torn, parameter in TORN_PAGES:
            situation = f'power lost at write {writes_before} of {write_count}, torn page {torn}/{parameter}'
            store.set_storage(storage)
            store.start()
            assert store.values() == start_values, situation
            store.lose_power(writes_before, torn, parameter, garbage)
            states = run(store, operations, list(start_values))
            assert store.power_is_off(), situation

            store.start()
            assert not store.has_failed(), situation
            restored = store.values()
            lost = count_lost_changes(tuple(restored), states)
            assert lost <= max_lost_changes, f'{situation}: {lost} changes lost'
            most_lost = max(most_lost, lost)

            model = list(restored)
            run(store, later_operations, model)
            assert store.values() == model, situation
            store.flush()
            store.start()
            assert store.values() == model and not store.has_failed(), f'{situation}: wrong counters after the next power cycle'
    return write_count * len(TORN_PAGES), most_lost


def exercise_repeated_power_loss(store, rng, storage, round_count):
    """Power is lost again and again, during a write or between writes, and the storage is never repaired.

    Returns the most changes lost between writes; fewer than the flush threshold wait in RAM then.
    """
    enough_task_calls = [store.page_count + 2]
    store.set_storage(storage)
    store.start()
    most_lost_between_writes = 0
    for round_number in range(round_count):
        situation = f'power loss number {round_number}'
        start_values = store.values()
        operations = make_operations(rng, rng.randrange(1, 4 * store.flush_threshold), store, enough_task_calls)
        is_lost_during_write = rng.random() < 0.7
        if is_lost_during_write:
            torn, parameter = rng.choice(TORN_PAGES)
            store.lose_power(rng.randrange(3), torn, parameter, rng.randbytes(PAGE_SIZE))
        states = run(store, operations, list(start_values))
        is_lost_during_write = store.power_is_off()

        store.start()
        assert not store.has_failed(), situation
        lost = count_lost_changes(tuple(store.values()), states)
        if is_lost_during_write:
            assert lost <= store.flush_threshold, f'{situation}: {lost} changes lost'
        else:
            assert lost < store.flush_threshold, f'{situation}: {lost} changes lost between writes'
            most_lost_between_writes = max(most_lost_between_writes, lost)
    return most_lost_between_writes


def exercise_empty_storage(store, storages):
    for name in ('zeros', 'erased', 'random', 'used by another owner'):
        store.set_storage(storages[name])
        store.clear_write_counts()
        store.start()
        assert not any(store.values()), f'Counters read from a storage with {name}'
        assert store.writes() == 0 and not store.has_failed()
        assert store.get_storage() == storages[name], 'Reading changed the storage'
    return 4


def exercise_limits(store):
    store.set_storage(bytes(store.storage_size))
    store.start()
    last = store.counter_count - 1
    store.clear_write_counts()
    store.change(0, -1)
    if store.counter_count <= 255:
        store.change(store.counter_count, 1)
        store.change(255, 1)
    store.flush()
    assert not any(store.values())
    assert store.writes() == 0, 'A change that changes nothing was written'
    for _ in range(COUNTER_MAX + 10):
        store.change(last, 1)
        store.task()
    assert store.values()[last] == COUNTER_MAX
    store.flush()
    store.start()
    assert store.values()[last] == COUNTER_MAX
    store.change(last, 1)
    store.change(last, -1)
    store.flush()
    store.start()
    assert store.values()[last] == COUNTER_MAX - 1
    return 5


def exercise_owner(store, storages, rng):
    store.set_storage(storages['used'])
    store.start()
    values = store.values()
    assert any(values)

    store.clear_write_counts()
    store.start(OTHER_OWNER)
    assert not any(store.values())
    store.start()
    assert store.values() == values, 'Another owner that wrote nothing changed the counters'
    assert store.writes() == 0

    store.start(OTHER_OWNER)
    store.change(0, 1)
    store.flush()
    assert store.writes() == store.page_count + 1, 'A new owner must erase every page before its first write'
    store.start()
    assert not any(store.values()), 'Counters of the earlier owner are back'
    store.start(OTHER_OWNER)
    assert store.values() == [1] + [0] * (store.counter_count - 1)

    # Power lost while the new owner erases: the earlier owner may still find its counters,
    # the new owner must never see them.
    for writes_before in range(store.page_count + 1):
        store.set_storage(storages['used'])
        store.start(OTHER_OWNER)
        store.lose_power(writes_before, GARBAGE, 0, rng.randbytes(PAGE_SIZE))
        store.change(3, 1)
        store.flush()
        assert store.power_is_off()
        store.start(OTHER_OWNER)
        assert not any(store.values()) and not store.has_failed()
        store.change(3, 1)
        store.flush()
        store.start(OTHER_OWNER)
        assert store.values()[3] == 1 and sum(store.values()) == 1
    return 4 + store.page_count + 1


def exercise_broken_page(store, storages, rng):
    """A page that no longer accepts writes: the store must notice it and stop writing."""
    detected = 0
    for page in range(store.page_count):
        store.set_storage(storages['used'])
        store.start()
        model = store.values()
        store.break_page(page)
        operations = make_operations(rng, 4 * store.journal_page_count * store.flush_threshold, store, [2])
        for position, (delta, counter, task_calls) in enumerate(operations):
            store.change(counter, delta)
            model[counter] = changed(model[counter], delta)
            store.task(task_calls)
            if store.has_failed():
                break
        if store.has_failed():
            detected += 1
            store.clear_write_counts()
            for delta, counter, task_calls in operations[position + 1:]:
                store.change(counter, delta)
                model[counter] = changed(model[counter], delta)
                store.task()
            store.flush()
            assert store.writes() == 0, f'Page {page} is broken, yet the store went on writing'
            assert store.values() == model, f'Page {page} is broken: the counters in RAM are wrong'
        store.break_page(None)
        store.start()
        assert not store.has_failed()
    assert detected >= store.journal_page_count, f'Only {detected} broken pages were noticed'
    return detected


def measure_writes(store, rng, hot_share):
    """Returns page writes per change and the writes of the least and the most written page."""
    store.set_storage(bytes(store.storage_size))
    store.start()
    hot_counters = [rng.randrange(store.counter_count) for _ in range(5)]
    model = [0] * store.counter_count
    change_count = 100000
    store.clear_write_counts()
    for _ in range(change_count):
        counter = rng.choice(hot_counters) if rng.random() < hot_share else rng.randrange(store.counter_count)
        store.change(counter, 1)
        model[counter] = changed(model[counter], 1)
        store.task()
    assert store.values() == model
    store.flush()
    store.start()
    assert store.values() == model
    page_writes = store.page_writes()
    writes_per_change = sum(page_writes) / change_count
    limit = (1 + store.counter_page_count / store.journal_page_count) / store.flush_threshold
    assert writes_per_change <= limit * 1.01, (writes_per_change, limit)
    return writes_per_change, min(page_writes), max(page_writes), change_count


def exercise_replace_all(store, storages, rng):
    for storage in storages.values():
        store.set_storage(storage)
        store.start()
        store.change(0, 1)
        model = [rng.choice((0, 1, COUNTER_MAX, rng.randrange(COUNTER_MAX))) for _ in range(store.counter_count)]
        store.replace_all(model)
        assert store.values() == model
        store.start()
        assert store.values() == model, 'Replaced counters were not stored'
        for _ in range(500):
            counter = rng.randrange(store.counter_count)
            store.change(counter, 1)
            model[counter] = changed(model[counter], 1)
            store.task()
        store.flush()
        store.start()
        assert store.values() == model, 'Changes made after the replacement were lost'
        store.start(OWNER + (1 << 16))
        assert not any(store.values()), 'An owner that differs only in the upper half was taken for the same one'
    return len(storages)


def main():
    rng = random.Random(20261231)
    with tempfile.TemporaryDirectory() as folder:
        for geometry in GEOMETRIES:
            store = build(folder, geometry)
            name = '%d counters, %d journal pages, threshold %d' % geometry
            print(f'{name}: {store.page_count} pages, {store.storage_size} bytes')
            storages = make_storages(store, rng)
            print(f'  {exercise_empty_storage(store, storages)} empty storage checks passed')
            print(f'  {exercise_limits(store)} limit checks passed')
            print(f'  {exercise_owner(store, storages, rng)} owner checks passed')
            print(f'  {exercise_broken_page(store, storages, rng)} broken pages noticed')
            print(f'  {exercise_replace_all(store, storages, rng)} replacements of all counters passed')
            for storage_name, storage in storages.items():
                enough_task_calls = [store.page_count + 2]
                losses, most_lost = exercise_power_loss(store, rng, storage, enough_task_calls, store.flush_threshold)
                print(f'  storage with {storage_name}, task called between changes: {losses} power losses, at most {most_lost} changes lost')
                losses, most_lost = exercise_power_loss(store, rng, storage, [0, 0, 1, 1, 2, 5], JOURNAL_PAGE_CAPACITY)
                print(f'  storage with {storage_name}, task called irregularly: {losses} power losses, at most {most_lost} changes lost')
            round_count = 3000
            most_lost = max(exercise_repeated_power_loss(store, rng, storage, round_count) for storage in storages.values())
            print(f'  {round_count} power losses in a row on each storage: at most {most_lost} changes lost between writes')
            for hot_share, description in ((0.0, 'changes spread evenly'), (0.8, '80% of changes in 5 counters')):
                writes_per_change, least, most, change_count = measure_writes(store, rng, hot_share)
                print(f'  {description}: {writes_per_change:.3f} page writes per change; in {change_count} changes a page was written {least} to {most} times')


if __name__ == '__main__':
    main()
