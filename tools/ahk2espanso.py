#!/usr/bin/env python3
"""Converts typo rules between TSV, AutoHotkey hotstrings and Espanso matches, in any direction.

Only plain word -> word rules are supported. Anything else in the input is an error, nothing is skipped.
"""

import argparse
import re
import sys
from pathlib import Path

import yaml

FORMATS = {'.tsv': 'tsv', '.ahk': 'ahk', '.yml': 'espanso', '.yaml': 'espanso'}

WORD = re.compile(r'\w+')
TSV_LINE = re.compile(r'(\w+)\s+(\w+)(\s.*)?')
AHK_LINE = re.compile(r'::(\w+)::(\w+)')

YAML_STR = 'tag:yaml.org,2002:str'
YAML_SEQ = 'tag:yaml.org,2002:seq'
YAML_BOOL = 'tag:yaml.org,2002:bool'
YAML_NULL = 'tag:yaml.org,2002:null'
MATCH_KEYS = {'trigger', 'triggers', 'replace', 'word', 'propagate_case'}
FLAGS = ('word', 'propagate_case')


def read_lines(path, comment, pattern, expected):
    """Yields (line number, trigger, replacement). Empty lines and lines starting with `comment` are skipped."""
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        line = line.strip()
        if not line or line.startswith(comment):
            continue
        match = pattern.fullmatch(line)
        if not match:
            raise ValueError(f'{path}:{number}: expected {expected}: {line!r}')
        yield number, match[1], match[2]


def read_tsv(path):
    return read_lines(path, '#', TSV_LINE, 'a trigger word and a replacement word')


def read_ahk(path):
    return read_lines(path, ';', AHK_LINE, '::trigger::replacement')


def fail(path, node, message):
    raise ValueError(f'{path}:{node.start_mark.line + 1}: {message}')


def fields(path, node, allowed):
    """YAML mapping node -> {key: value node}"""
    if not isinstance(node, yaml.MappingNode):
        fail(path, node, f'expected a mapping with {", ".join(sorted(allowed))}')
    result = {}
    for key, value in node.value:
        if key.tag != YAML_STR or key.value not in allowed:
            fail(path, key, f'unsupported key {key.value!r}')
        if key.value in result:
            fail(path, key, f'repeated key {key.value!r}')
        result[key.value] = value
    return result


def word(path, node):
    if node.tag != YAML_STR or not WORD.fullmatch(node.value):
        fail(path, node, 'expected a single word')
    return node.value


def read_espanso(path):
    """Yields (line number, trigger, replacement). Works on YAML nodes: they know their line and keep repeated keys."""
    with path.open('rb') as stream:
        loader = yaml.SafeLoader(stream)
        try:
            root = loader.get_single_node()
            if root is None:
                raise ValueError(f'{path}: expected matches')
            top = fields(path, root, {'matches'})
            if 'matches' not in top:
                fail(path, root, 'expected matches')
            matches = top['matches']
            if matches.tag == YAML_NULL:
                return
            if not isinstance(matches, yaml.SequenceNode):
                fail(path, matches, 'expected a list of matches')
            for item in matches.value:
                match = fields(path, item, MATCH_KEYS)
                if 'replace' not in match or ('trigger' in match) == ('triggers' in match):
                    fail(path, item, 'expected replace and either trigger or triggers')
                for flag in FLAGS:
                    if flag in match and (match[flag].tag != YAML_BOOL or not loader.construct_object(match[flag])):
                        fail(path, match[flag], f'only `{flag}: true` is supported')
                if 'trigger' in match:
                    triggers = [match['trigger']]
                else:
                    triggers = match['triggers']
                    if not isinstance(triggers, yaml.SequenceNode) or not triggers.value:
                        fail(path, triggers, 'expected a list of triggers')
                    triggers = triggers.value
                replacement = word(path, match['replace'])
                for trigger in triggers:
                    yield trigger.start_mark.line + 1, word(path, trigger), replacement
        finally:
            loader.dispose()


def collect(path, rows):
    """-> {trigger: replacement} in the input order. A repeated rule is taken once, a contradicted one is an error."""
    rules = {}
    for number, trigger, replacement in rows:
        if rules.setdefault(trigger, replacement) != replacement:
            raise ValueError(f'{path}:{number}: {trigger!r} is already replaced with {rules[trigger]!r}')
    return rules


def write_tsv(path, rules):
    with path.open('w', encoding='utf-8', newline='\n') as out:
        for trigger, replacement in rules.items():
            out.write(f'{trigger}\t{replacement}\n')


def write_ahk(path, rules):
    with path.open('w', encoding='utf-8-sig', newline='\n') as out:
        for trigger, replacement in rules.items():
            out.write(f'::{trigger}::{replacement}\n')


class Quoted(str):
    """Dumped as "text" """


class Inline(list):
    """Dumped as [a, b]"""


class EspansoDumper(yaml.SafeDumper):
    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


EspansoDumper.add_representer(Quoted, lambda dumper, data: dumper.represent_scalar(YAML_STR, data, style='"'))
EspansoDumper.add_representer(Inline, lambda dumper, data: dumper.represent_sequence(YAML_SEQ, data, flow_style=True))


def write_espanso(path, rules):
    """One match per replacement, placed where its first trigger was."""
    triggers = {}
    for trigger, replacement in rules.items():
        triggers.setdefault(replacement, []).append(Quoted(trigger))
    matches = []
    for replacement, group in triggers.items():
        match = {'trigger': group[0]} if len(group) == 1 else {'triggers': Inline(group)}
        matches.append({**match, 'replace': Quoted(replacement), 'word': True, 'propagate_case': True})
    text = yaml.dump({'matches': matches}, Dumper=EspansoDumper, allow_unicode=True, sort_keys=False,
                     width=float('inf'))
    # An empty line between matches. Every match ends with `propagate_case: true`.
    text = text.replace('true\n  - ', 'true\n\n  - ')
    with path.open('w', encoding='utf-8', newline='\n') as out:
        # Not `matches: []`: tools append matches to the end of such a file.
        out.write(text if matches else 'matches:\n')


READERS = {'tsv': read_tsv, 'ahk': read_ahk, 'espanso': read_espanso}
WRITERS = {'tsv': write_tsv, 'ahk': write_ahk, 'espanso': write_espanso}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--input-format', choices=list(READERS),
                        help='Required unless --input ends with .tsv, .ahk, .yml or .yaml')
    parser.add_argument('--output-format', choices=list(WRITERS),
                        help='Required unless --output ends with .tsv, .ahk, .yml or .yaml')
    args = parser.parse_args()
    input_format = args.input_format or FORMATS.get(args.input.suffix.lower())
    output_format = args.output_format or FORMATS.get(args.output.suffix.lower())
    if not input_format:
        parser.error(f'--input-format is required: {args.input} has no known extension')
    if not output_format:
        parser.error(f'--output-format is required: {args.output} has no known extension')

    try:
        rules = collect(args.input, READERS[input_format](args.input))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        WRITERS[output_format](args.output, rules)
    except (ValueError, OSError, yaml.YAMLError) as error:
        sys.exit(f'{parser.prog}: {error}')
    print(f'{len(rules)} rules, {input_format} -> {output_format}')


if __name__ == '__main__':
    main()
