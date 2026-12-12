"""The command line in one place: commands, switches, arguments, examples.

bin/hardware-bench builds its argument parsers from this spec, and lib/helpfmt.py
renders --help, the man page, the zsh and bash completions and the README's usage
block from it, so none of them can drift from what the parser accepts. Loads
nothing but sets (the test keys --only takes).
"""
from pathlib import Path

import sets

NAME = 'hardware-bench'
ROOT = Path(__file__).resolve().parent.parent
SUMMARY = 'Benchmark this machine and rank it among OpenBenchmarking.org results'

# the test keys --only takes, with their labels; passmark is not one of the suite's tests
TEST_KEYS = tuple((t.key, t.label) for t in sets.TESTS) + (('passmark', 'PassMark pt -r 3 (CPU Mark, Memory Mark)'),)


def version():
    try:
        return (ROOT / 'VERSION').read_text().strip()
    except OSError:
        return 'unknown'


def switch(long, help, short=None, value=None, values=(), sep=None, **parse):
    """A switch: --long (and -short); value names its placeholder when it takes one, values are
    the (word, description) pairs it allows (the help lists them last, in parentheses, and the
    completions offer exactly them), sep the separator of a list of them; parse holds argparse's
    keywords."""
    about = help
    if values:
        help += ' (' + ', '.join(w for w, _ in values) + ')'
    return {'long': long, 'short': short, 'value': value, 'values': tuple(values), 'sep': sep, 'help': help,
            'about': about, 'parse': parse}


def _keys(text):
    return [x for x in text.split(',') if x]


RUN_SWITCHES = (
    switch('full', 'Every test, three runs each, plus PassMark pt (about an hour)', action='store_true'),
    switch('no-gpu', 'Skip the GPU tests (they are skipped anyway without a display)', action='store_true'),
    switch('offline', "Use only the percentile data bundled with the suite's test profiles (early 2022), "
           'no OpenBenchmarking.org lookups', action='store_true'),
    switch('only', 'Only these tests, comma-separated keys; passmark is PassMark pt', value='KEYS',
           values=TEST_KEYS, sep=',', type=_keys),
    switch('add', "With --only: put the results into this machine's latest quick or full run, with "
           'its runs per test', action='store_true'),
    switch('yes', 'Run on a busy machine without asking', short='y', action='store_true'),
    switch('dry-run', 'Print the plan (sets, suite runs, presets) without running anything', short='n',
           action='store_true'),
)

GLOBAL_SWITCHES = (
    switch('help', 'Print this help, or a command\'s with COMMAND --help', short='h'),
    switch('version', 'Print the version', short='V'),
)

ENVIRONMENT = (
    ('HB_RESULTS', 'Where runs are saved, as HOST/DATE.json (default: $XDG_DATA_HOME/hardware-bench/results)'),
    ('HB_NOTES', 'The notes file whose generated block is rewritten (default: '
     '$XDG_DATA_HOME/hardware-bench/hardware.md)'),
    ('HB_PTS_HOME', "The Phoronix Test Suite's own home, nothing goes to ~/.phoronix-test-suite (default: "
     '$XDG_DATA_HOME/hardware-bench/pts)'),
    ('HB_PTS', 'The phoronix-test-suite launcher (default: the one on PATH)'),
    ('HB_PT', 'The PassMark pt binary (default: pt on PATH)'),
    ('HB_HOST', "The host name runs are saved under (default: this machine's)"),
    ('XDG_DATA_HOME', 'The base of the default paths above (default: ~/.local/share)'),
    ('NO_COLOR', 'Turns colors off; CLICOLOR_FORCE=1 turns them on in a pipe (help only)'),
)

FILES = (
    ('$HB_RESULTS/HOST/DATE.json', 'One run: conditions, scores, percentiles, skipped tests'),
    ('$HB_NOTES', 'Notes; only the part between the hardware-bench:begin and :end markers is rewritten'),
)

COMMANDS = (
    {
        'name': 'run',
        'summary': 'Benchmark this machine and save the run (the default command)',
        'usage': ('hardware-bench [run] [switches]', 'hardware-bench [run] --only=KEYS [--add] [switches]'),
        'details': 'Runs the quick set (one run per test, about 10 minutes) or, with --full, every test three '
                   'times plus PassMark pt (about an hour), through the Phoronix Test Suite with uploads turned '
                   'off. Each score gets its percentile among OpenBenchmarking.org results; the run is saved '
                   'under HB_RESULTS and the generated block of the notes file is rewritten. GPU tests are '
                   'skipped without a display, and a busy machine asks before it starts.',
        'switches': RUN_SWITCHES,
        'environment': ENVIRONMENT,
        'files': FILES,
        'examples': (
            ('hardware-bench -n', 'Print the quick set\'s plan, nothing run'),
            ('hardware-bench', 'The quick set: one run per test, about 10 minutes'),
            ('hardware-bench --full', 'Every test three times, plus PassMark pt'),
            ('hardware-bench --only=coremark,stream-copy', 'Only these two tests, saved as a run of their own'),
            ('hardware-bench --only=passmark,kernel-build --add',
             'Run these two and put them into the latest quick or full run'),
        ),
        'see_also': ('hardware-bench list', 'hardware-bench show', 'hardware-bench report'),
    },
    {
        'name': 'show',
        'summary': "Print a host's latest run",
        'usage': ('hardware-bench show [HOST] [switches]',),
        'details': 'Prints the latest saved run of HOST, or of this machine: a bar per test with its percentile, '
                   'then the components and the overall score.',
        'args': (('HOST', "A host with runs under HB_RESULTS (default: this machine)"),),
        'complete_args': 'hosts',
        'switches': (switch('json', 'Print the whole run record as JSON', action='store_true'),),
        'environment': (ENVIRONMENT[0], ENVIRONMENT[5]),
        'examples': (
            ('hardware-bench show', "This machine's latest run"),
            ('hardware-bench show charon --json', "charon's latest run as JSON"),
        ),
        'see_also': ('hardware-bench run', 'hardware-bench report'),
    },
    {
        'name': 'report',
        'summary': 'Rewrite the notes file from the saved runs',
        'usage': ('hardware-bench report',),
        'details': "Rewrites the generated block of the notes file from each host's latest quick or full run: "
                   'a section per host and a comparison of the machines. The rest of the file is left alone.',
        'environment': ENVIRONMENT[:2],
        'files': FILES[1:],
        'examples': (('hardware-bench report', 'Rewrite the block in $HB_NOTES'),),
        'see_also': ('hardware-bench show',),
    },
    {
        'name': 'list',
        'summary': 'Print the tests of the quick and full sets',
        'usage': ('hardware-bench list',),
        'details': 'One line per test: its set (quick, or full only), component, key (what --only takes), '
                   'suite test and preset options.',
        'examples': (('hardware-bench list', 'Every test with its key'),),
        'see_also': ('hardware-bench run',),
    },
    {
        'name': 'completion',
        'summary': 'Print the zsh or bash completion script',
        'usage': ('hardware-bench completion zsh | bash',),
        'details': 'The script completes the commands, switches, test keys for --only and hosts for show. '
                   'just install links the generated copies in share/completions where the shells load them.',
        'args': (('zsh', 'The zsh script, for a directory in $fpath as _hardware-bench'),
                 ('bash', 'The bash script, for ~/.local/share/bash-completion/completions/hardware-bench')),
        'complete_args': ('zsh', 'bash'),
        'arg_name': 'shell',
        'examples': (
            ('hardware-bench completion zsh > ~/.cache/zsh/completions/_hardware-bench',
             'Write the zsh completion where zsh finds it'),
            ('hardware-bench completion bash | less', 'Read the bash completion'),
        ),
        'see_also': ('hardware-bench manpage',),
    },
    {
        'name': 'manpage',
        'summary': 'Print the man page (roff)',
        'usage': ('hardware-bench manpage',),
        'details': 'The man page comes from the same spec as the help. just install links the generated copy, '
                   'share/man/hardware-bench.1, into ~/.local/share/man/man1.',
        'examples': (('hardware-bench manpage | man -l -', 'Read the man page without installing it'),),
        'see_also': ('hardware-bench completion',),
    },
    {
        'name': 'help',
        'summary': 'Print the help of hardware-bench or of one of its commands',
        'usage': ('hardware-bench help [COMMAND]',),
        'details': 'hardware-bench help COMMAND, COMMAND --help and COMMAND -h print the same text.',
        'args': (('COMMAND', 'One of the commands in hardware-bench --help'),),
        'complete_args': 'commands',
        'examples': (('hardware-bench help run', 'The help of run'),),
    },
)

COMMAND_NAMES = tuple(c['name'] for c in COMMANDS)

PROGRAM = {
    'usage': ('hardware-bench [switches]', 'hardware-bench COMMAND [ARGUMENTS] [switches]'),
    'details': 'Benchmarks this machine through the Phoronix Test Suite, with uploads turned off, and ranks '
               'every score among OpenBenchmarking.org results, per test, per component (CPU, memory, GPU, '
               'disk) and overall. Without a command it runs the run command.',
    'switches': GLOBAL_SWITCHES + RUN_SWITCHES,
    'examples': (
        ('hardware-bench -n', "Print the quick set's plan, nothing run"),
        ('hardware-bench --full', 'Every test three times, plus PassMark pt (about an hour)'),
        ('hardware-bench show', "This machine's latest run"),
        ('hardware-bench list', 'The tests of each set, with the keys --only takes'),
    ),
}


def command(name):
    for c in COMMANDS:
        if c['name'] == name:
            return c
    return None
