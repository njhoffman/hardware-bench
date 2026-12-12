"""hardware-bench: percentiles, test sets, suite config, conditions, pt parsing, rendering, and a run against a stub suite."""
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'lib'))
import clispec  # noqa: E402
import conditions  # noqa: E402
import helpfmt  # noqa: E402
import percentile as pc  # noqa: E402
import pt  # noqa: E402
import pts  # noqa: E402
import render  # noqa: E402
import sets  # noqa: E402
import store  # noqa: E402

CUTS = [float(i * 10) for i in range(100)]  # cut i = 10 * i

# Stub suite: batch-benchmark writes a result file and logs its env;
# hb_percentiles.json prints module JSON for the tests of that run.
STUB = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, sys
    home = os.environ['PTS_USER_PATH_OVERRIDE']
    log = os.path.join(home, 'calls.log')
    cmd = sys.argv[1]
    with open(log, 'a') as f:
        f.write(json.dumps({'argv': sys.argv[1:], 'preset': os.environ.get('PRESET_OPTIONS'),
                            'times': os.environ.get('FORCE_TIMES_TO_RUN'), 'name': os.environ.get('TEST_RESULTS_NAME'),
                            'offline': os.environ.get('HB_OFFLINE')}) + '\\n')
    if cmd == 'version':
        print('Phoronix Test Suite v10.8.4')
    elif cmd == 'batch-benchmark':
        if os.environ.get('STUB_STRAY'):
            os.makedirs(os.path.expanduser('~/.phoronix-test-suite'), exist_ok=True)
        d = os.path.join(home, 'test-results', os.environ['TEST_RESULTS_NAME'])
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, 'tests'), 'w').write(' '.join(sys.argv[2:]))
        open(os.path.join(d, 'composite.xml'), 'w').write(
            '<PhoronixTestSuite><System><Hardware>Processor: Test CPU (4 Cores), Memory: 16GB, Graphics: Test GPU'
            '</Hardware><Software>OS: Ubuntu 25.10, Kernel: 6.17</Software></System></PhoronixTestSuite>')
        sys.exit(2)  # the real suite exits 2 after a good run
    elif cmd == 'hb_percentiles.json':
        tests = open(os.path.join(home, 'test-results', sys.argv[2], 'tests')).read().split()
        cuts = [i * 10 for i in range(100)]
        res = []
        for t in tests:
            if t == 'pts/fio':
                res.append({'test': t, 'version': '2.2.0', 'unit': 'MB/s', 'hib': True, 'value': 900.0,
                            'source': 'openbenchmarking.org', 'ae': {'percentiles': cuts, 'samples': 40}})
                res.append({'test': t, 'version': '2.2.0', 'unit': 'IOPS', 'hib': True, 'value': 505.0,
                            'source': 'openbenchmarking.org', 'ae': {'percentiles': cuts, 'samples': 40}})
            elif t == 'pts/pybench':
                res.append({'test': t, 'version': '1.1.3', 'unit': 'Milliseconds', 'hib': False, 'value': 250.0,
                            'source': 'bundled', 'ae': {'percentiles': cuts, 'samples': 6362, 'last_appeared': 1644624000}})
            else:
                res.append({'test': t, 'version': '1.0', 'unit': 'Points', 'hib': True, 'value': 755.0,
                            'source': 'openbenchmarking.org', 'ae': {'percentiles': cuts, 'samples': 7108}})
        print('PHP noise')
        print(json.dumps({'system_type': 'D', 'retrieved': 1793000000, 'results': res}))
    ''')


class Percentiles(unittest.TestCase):
    def test_higher_is_better_follows_the_suite(self):
        self.assertEqual(pc.rank(505, CUTS, True), 50)    # first cut above is 51 -> 50
        self.assertEqual(pc.rank(5, CUTS, True), 0)
        self.assertEqual(pc.rank(10_000, CUTS, True), 99)

    def test_lower_is_better(self):
        self.assertEqual(pc.rank(250, CUTS, False), 74)   # first cut above is 26 -> 100 - 26
        self.assertEqual(pc.rank(-1, CUTS, False), 100)
        self.assertEqual(pc.rank(10_000, CUTS, False), 0)

    def test_missing_data(self):
        self.assertIsNone(pc.rank(5, [], True))
        self.assertIsNone(pc.rank(None, CUTS, True))

    def test_cut_points_from_dict_keyed_by_index(self):
        self.assertEqual(pc.cut_points({'1': 2, '0': 1, '10': 3}), [1.0, 2.0, 3.0])

    def test_ordinal_and_summary(self):
        self.assertEqual([pc.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 99, None)],
                         ['1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '22nd', '99th', '-'])
        s = pc.summarize([{'component': 'cpu', 'percentile': 20}, {'component': 'cpu', 'percentile': 40},
                          {'component': 'disk', 'percentile': 90}, {'component': 'gpu', 'percentile': None}])
        self.assertEqual(s, {'cpu': 30, 'disk': 90, 'overall': 60})


class Sets(unittest.TestCase):
    def test_quick_full_and_gpu(self):
        quick = {t.key for t in sets.select()}
        self.assertEqual(quick, {'coremark', 'pybench', 'stream-copy', 'gputest-plot3d', 'fio-randread'})
        self.assertEqual(len(sets.select(full=True)), len(sets.TESTS))
        self.assertFalse(any(t.needs_display for t in sets.select(full=True, gpu=False)))
        self.assertEqual([t.key for t in sets.select(only=['c-ray', 'gputest-plot3d'], gpu=False)], ['c-ray'])
        with self.assertRaises(ValueError):
            sets.select(only=['nope'])

    def test_variants_of_one_test_run_apart(self):
        groups = sets.passes(sets.select(full=True))
        for g in groups:
            names = [t.test for t in g]
            self.assertEqual(len(names), len(set(names)))
        self.assertEqual(sum(len(g) for g in groups), len(sets.TESTS))

    def test_preset_string(self):
        t = next(t for t in sets.TESTS if t.key == 'gputest-plot3d')
        self.assertEqual(t.preset(), 'gputest.test=Plot3D;gputest.auto-resolution=1920 x 1080;gputest.mode=Fullscreen')
        self.assertEqual(next(t for t in sets.TESTS if t.key == 'coremark').preset(), '')

    def test_every_multi_option_test_is_preset(self):
        # In batch mode an unset option runs every combination.
        for t in sets.TESTS:
            if t.test in ('pts/coremark', 'pts/pybench'):
                continue
            self.assertTrue(t.options, t.key)


class SuiteConfig(unittest.TestCase):
    def test_configure_sets_paths_and_uploads_and_keeps_other_keys(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d) / 'pts'
            home.mkdir()
            (home / 'user-config.xml').write_text(
                '<?xml version="1.0"?><PhoronixTestSuite><Options><OpenBenchmarking>'
                '<AllowResultUploadsToOpenBenchmarking>TRUE</AllowResultUploadsToOpenBenchmarking>'
                '<IndexCacheTTL>3</IndexCacheTTL></OpenBenchmarking></Options></PhoronixTestSuite>')
            s = pts.Suite(home, '/bin/false')
            s.configure()
            s.configure()
            root = ET.parse(home / 'user-config.xml').getroot()
            opt = root.find('Options')
            self.assertEqual(opt.findtext('OpenBenchmarking/AllowResultUploadsToOpenBenchmarking'), 'FALSE')
            self.assertEqual(opt.findtext('OpenBenchmarking/IndexCacheTTL'), '3')
            self.assertEqual(opt.findtext('BatchMode/UploadResults'), 'FALSE')
            for key in ('Installation/EnvironmentDirectory', 'Installation/CacheDirectory', 'Testing/ResultsDirectory'):
                self.assertTrue(opt.findtext(key).startswith(str(home) + '/'), key)
            self.assertEqual(len(opt.findall('BatchMode')), 1)
            self.assertTrue((home / 'modules' / 'hb_percentiles.php').exists())


class Screen(unittest.TestCase):
    def test_the_suite_leaves_the_screen_to_powerd(self):
        path = os.environ['PATH']
        self.addCleanup(os.environ.__setitem__, 'PATH', path)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'systemctl'
            os.environ['PATH'] = d + ':' + path
            for status, want in ((0, '1'), (3, None)):
                f.write_text(f'#!/bin/sh\nexit {status}\n')
                f.chmod(0o755)
                env = pts.Suite(Path(d), '/bin/false').env()
                self.assertEqual(env.get('PTS_SCREENSAVER_PM_ALREADY_INHIBITED'), want)
            os.environ['PATH'] = '/nonexistent'
            self.assertNotIn('PTS_SCREENSAVER_PM_ALREADY_INHIBITED', pts.Suite(Path(d), '/bin/false').env())


class Conditions(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.sys = Path(self.d.name)
        os.environ['HB_SYS'] = str(self.sys)

    def tearDown(self):
        os.environ.pop('HB_SYS', None)
        os.environ.pop('HB_LOAD', None)
        self.d.cleanup()

    def supply(self, name, kind, online):
        p = self.sys / 'class/power_supply' / name
        p.mkdir(parents=True)
        (p / 'type').write_text(kind + '\n')
        (p / 'online').write_text(online + '\n')

    def test_power_and_load(self):
        self.assertIsNone(conditions.on_ac())
        self.supply('BAT0', 'Battery', '1')
        self.supply('AC', 'Mains', '0')
        self.assertIs(conditions.on_ac(), False)
        (self.sys / 'firmware/acpi').mkdir(parents=True)
        (self.sys / 'firmware/acpi/platform_profile').write_text('balanced\n')
        os.environ['HB_LOAD'] = '99'
        c = conditions.snapshot()
        self.assertTrue(c['busy'])
        w = conditions.warnings(c)
        self.assertEqual(len(w), 3)
        self.assertIn('on battery', w)
        os.environ['HB_LOAD'] = '0.1'
        (self.sys / 'class/power_supply/AC/online').write_text('1\n')
        (self.sys / 'firmware/acpi/platform_profile').write_text('performance\n')
        self.assertEqual(conditions.warnings(conditions.snapshot()), [])


class PassMark(unittest.TestCase):
    def test_parse_the_file_pt_writes(self):
        # cut from a real results_all.yml (pt 11.0.1001)
        text = textwrap.dedent("""\
            BaselineInfo:
              WebDBID: -1
              TimeStamp: 20261211113319
            Version:
              Major: 11
              SpecialBuildName: ""
            Results:
              Results Complete: true
              NumTestProcesses: 8
              CPU_INTEGER_MATH: 9989.0846666666657
              CPU_SINGLETHREAD: 846.33370292239181
              m_CPU_enc_SHA: 2045884952.1997666
              ME_LATENCY: 86.199905309198229
              SUMM_CPU: 3004.4821838829203
              SUMM_ME: 899.94017016209966
            SystemInformation:
              Device: ""
              Processor: 11th Gen Intel Core i7-1195G7 @ 2.90GHz
              MemModuleInfo:
                iNumMemSticks: 0
            Checksum: 81DFFC5F942B3E7354D60B7765101A19C8EC8E47
            """)
        self.assertEqual({k: round(v) for k, v in pt.parse(text).items()},
                         {'cpu_mark': 3004, 'memory_mark': 900, 'single_thread': 846, 'integer_math': 9989,
                          'memory_latency': 86})

    def test_network_is_blocked(self):
        env = pt.offline_env()
        for k in ('http_proxy', 'https_proxy', 'HTTPS_PROXY', 'ALL_PROXY'):
            self.assertEqual(env[k], pt.NO_NETWORK)
        self.assertNotIn('no_proxy', env)


def record(host='host-a', **kw):
    tests = [{'key': 'coremark', 'label': 'CoreMark, all cores', 'component': 'cpu', 'unit': 'Iterations/Sec',
              'value': 54092.7, 'percentile': 14, 'samples': 7108, 'data_source': 'openbenchmarking.org'},
             {'key': 'fio-randread', 'label': 'fio random read 4KB', 'component': 'disk', 'unit': 'IOPS',
              'value': 505.0, 'percentile': 50, 'samples': 40, 'data_source': 'openbenchmarking.org'}]
    rec = {'host': host, 'started': '2026-10-31T14:02:00-05:00', 'set': 'quick', 'runs_per_test': 1,
           'tests': tests, 'skipped': [{'key': 'gputest-plot3d', 'reason': 'no display'}],
           'summary': pc.summarize(tests), 'system': {'Processor': 'Test CPU'}, 'data_retrieved': '2026-10-31T14:30:00'}
    rec.update(kw)
    return rec


    def test_run_keeps_what_pt_wrote(self):
        with tempfile.TemporaryDirectory() as d:
            def stub(body):
                f = Path(d) / 'pt'
                f.write_text('#!/bin/sh\n' + body + '\n')
                f.chmod(0o755)
                return pt.run(str(f), Path(d) / 'keep')
            self.assertEqual(stub('exit 127'), (None, 'pt wrote no results'))
            self.assertEqual(stub('echo "SUMM_CPU: 9000" >results_all.yml'), ({'cpu_mark': 9000.0}, None))
            kept = Path(d) / 'keep' / pt.LAST
            self.assertEqual(kept.read_text(), 'SUMM_CPU: 9000\n')
            for bad in ('Other: 1', '{'):
                marks, why = stub(f'echo "{bad}" >results_all.yml')
                self.assertIsNone(marks)
                self.assertIn(str(kept), why)


class Render(unittest.TestCase):
    def test_terminal_plain(self):
        out = render.terminal(record(), color=False, warnings=['on battery'])
        self.assertNotIn('\x1b', out)
        self.assertIn('CoreMark, all cores', out)
        self.assertIn('14th', out)
        self.assertIn('only 40 samples', out)
        self.assertIn('! on battery', out)
        self.assertIn('skipped gputest-plot3d: no display', out)
        self.assertIn('OpenBenchmarking.org uploads', out)

    def test_terminal_colors_follow_percentile(self):
        out = render.terminal(record(), color=True)
        self.assertIn('\x1b[38;2;190;112;112m' + render.bar(14), out)   # red: 14th
        self.assertIn('\x1b[38;2;196;178;118m' + render.bar(50), out)   # yellow: 50th

    def test_notes_append_then_replace(self):
        text = '# Hardware\n\n## PassMark PerformanceTest\n\nold tables\n'
        one = render.update_notes(text, render.md_block([record()]))
        self.assertIn('## Benchmarks (hardware-bench)', one)
        self.assertIn('| **CPU** (14th) | CoreMark, all cores | 54,093 Iterations/Sec |', one)
        self.assertIn('old tables', one)
        two = render.update_notes(one, render.md_block([record(), record('host-b', passmark={'cpu_mark': 11306})]))
        self.assertEqual(two.count(render.END), 1)
        self.assertEqual(two.count('## Benchmarks (hardware-bench)'), 1)
        self.assertIn('### Hosts compared', two)
        self.assertIn('| PassMark CPU Mark | - | 11,306 |', two)


class Store(unittest.TestCase):
    def test_save_latest_hosts(self):
        with tempfile.TemporaryDirectory() as d:
            store.save(record(), d)
            p = store.save(record(started='2026-11-01T09:05:00-05:00'), d)
            self.assertEqual(p.name, '2026-11-01-0905.json')
            self.assertEqual(store.latest('host-a', d)['started'][:10], '2026-11-01')
            self.assertEqual(store.hosts(d), ['host-a'])
            self.assertIsNone(store.latest('nope', d))
            store.save(record(started='2026-11-02T09:05:00-05:00', set='only'), d)
            self.assertEqual(store.latest('host-a', d)['set'], 'only')
            self.assertEqual(store.latest('host-a', d, complete=True)['started'][:10], '2026-11-01')


class Add(unittest.TestCase):
    def test_results_replace_skips_and_earlier_results(self):
        target = record(skipped=[{'key': 'passmark', 'reason': 'x'}, {'key': 'kernel-build', 'reason': 'y'}])
        new = dict(target['tests'][0], value=60000.0)
        rec = {'started': '2026-11-03T09:05:00-05:00', 'conditions': {}, 'warnings': ['on battery'], 'tests': [new],
               'passmark': {'cpu_mark': 9000.0}, 'skipped': [{'key': 'kernel-build', 'reason': 'no gelf.h'},
                                                             {'key': 'fio-randread', 'reason': 'failed'}]}
        self.assertEqual(store.add(target, rec), ['coremark', 'passmark'])
        self.assertEqual([(t['key'], t['value']) for t in target['tests']], [('coremark', 60000.0), ('fio-randread', 505.0)])
        self.assertEqual(target['passmark'], {'cpu_mark': 9000.0})
        self.assertEqual(target['skipped'], [{'key': 'kernel-build', 'reason': 'no gelf.h'}])
        store.add(target, dict(rec, started='2026-11-04T09:05:00-05:00', passmark=None))
        self.assertEqual([(a['key'], a['at'][:10]) for a in target['added']],
                         [('passmark', '2026-11-03'), ('coremark', '2026-11-04')])
        self.assertIn('added passmark (2026-11-03 09:05, on battery)', render.terminal(target))
        self.assertIn('Added later: passmark (2026-11-03 09:05, on battery); coremark', render.md_host(target))


class SuiteErrors(unittest.TestCase):
    def test_the_tests_own_message(self):
        with tempfile.TemporaryDirectory() as d:
            s = pts.Suite(Path(d), '/bin/false')
            self.assertEqual(s.errors('x'), {})
            s.results_dir('x').mkdir(parents=True)
            entry = '<Result><Identifier>pts/{}-1.18.0</Identifier><Data><Entry><Value>{}</Value><JSON>{}</JSON></Entry></Data></Result>'
            failed = json.dumps({'error': 'The test quit. The test quit. E: elf.h:10:10: fatal error: gelf.h: No such file'})
            (s.results_dir('x') / 'composite.xml').write_text(
                '<P>' + entry.format('build-linux-kernel', '', failed) + entry.format('fio', '5', failed)
                + entry.format('c-ray', '', '') + '</P>')
            self.assertEqual(s.errors('x'), {'pts/build-linux-kernel': 'elf.h:10:10: fatal error: gelf.h: No such file'})


class Run(unittest.TestCase):
    """The CLI end to end against the stub suite, with HOME in a temp dir."""

    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        t = Path(self.d.name)
        self.t = t
        stub = t / 'pts-stub'
        stub.write_text(STUB)
        stub.chmod(0o755)
        (t / 'notes.md').write_text('# Hardware\n')
        self.env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
        self.env.update(HOME=str(t / 'home'), HB_PTS=str(stub), HB_PTS_HOME=str(t / 'pts'), HB_RESULTS=str(t / 'results'),
                        HB_NOTES=str(t / 'notes.md'), HB_HOST='testhost', HB_LOAD='0', HB_PT=str(t / 'missing-pt'),
                        NO_COLOR='1')

    def tearDown(self):
        self.d.cleanup()

    def cli(self, *args):
        return subprocess.run([str(ROOT / 'bin' / 'hardware-bench'), *args], env=self.env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def calls(self):
        return [json.loads(line) for line in (self.t / 'pts' / 'calls.log').read_text().splitlines()]

    def test_quick_run_without_display(self):
        r = self.cli()
        self.assertEqual(r.returncode, 0, r.stderr)
        runs = list((self.t / 'results' / 'testhost').glob('*.json'))
        self.assertEqual(len(runs), 1)
        rec = json.loads(runs[0].read_text())
        self.assertEqual([t['key'] for t in rec['tests']], ['coremark', 'pybench', 'stream-copy', 'fio-randread'])
        fio = rec['tests'][-1]
        self.assertEqual((fio['unit'], fio['value'], fio['percentile']), ('IOPS', 505.0, 50))
        py = rec['tests'][1]
        self.assertEqual((py['percentile'], py['data_source'], py['data_last']), (74, 'bundled', '2022-02-12'))
        self.assertEqual(rec['skipped'], [{'key': 'gputest-plot3d', 'reason': 'no display'}])
        self.assertEqual(rec['system']['Processor'], 'Test CPU (4 Cores)')
        self.assertEqual(rec['suite'], {'version': '10.8.4', 'system_type': 'D'})
        bench = [c for c in self.calls() if c['argv'][0] == 'batch-benchmark']
        self.assertEqual(len(bench), 1)
        self.assertEqual(bench[0]['times'], '1')
        self.assertNotIn('gputest', bench[0]['preset'])
        self.assertIn('fio.type=Random Read', bench[0]['preset'])
        self.assertIn('## Benchmarks (hardware-bench)', (self.t / 'notes.md').read_text())
        self.assertIn('fio random read 4KB', r.stdout)
        self.assertFalse((self.t / 'home' / '.phoronix-test-suite').exists())
        self.assertEqual(ET.parse(self.t / 'pts' / 'user-config.xml').getroot()
                         .findtext('Options/BatchMode/UploadResults'), 'FALSE')

    def test_full_run_splits_variants_and_skips_pt(self):
        r = self.cli('--full', '--offline')
        self.assertEqual(r.returncode, 0, r.stderr)
        bench = [c for c in self.calls() if c['argv'][0] == 'batch-benchmark']
        self.assertEqual(len(bench), 2)
        self.assertEqual({c['times'] for c in bench}, {'3'})
        self.assertIn('stream.run-type=Triad', bench[1]['preset'])
        self.assertTrue(all(c['offline'] == '1' for c in self.calls() if c['argv'][0] == 'hb_percentiles.json'))
        rec = store.latest('testhost', self.t / 'results')
        self.assertIn({'key': 'passmark', 'reason': 'pt not installed (README: Requirements)'}, rec['skipped'])
        self.assertEqual(len(rec['tests']), 12)
        self.assertIn('unigine-heaven', {s['key'] for s in rec['skipped']})

    def test_add_to_the_latest_run(self):
        r = self.cli('--only', 'kernel-build', '--add')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('no quick or full run of testhost', r.stderr)
        self.assertIn('--add needs --only', self.cli('--add').stderr)
        self.assertEqual(self.cli('--full').returncode, 0)
        results = self.t / 'results' / 'testhost'
        path = next(results.glob('*.json'))
        # a full run from earlier, without its kernel build
        rec = json.loads(path.read_text())
        path.unlink()
        rec['started'] = '2026-01-02T03:04:00-06:00'
        rec['tests'] = [t for t in rec['tests'] if t['key'] != 'kernel-build']
        rec['skipped'].append({'key': 'kernel-build', 'reason': 'no result value'})
        store.save(rec, self.t / 'results')
        dry = self.cli('--only', 'kernel-build,passmark', '--add', '-n').stdout
        self.assertIn('3 run(s) per test', dry)
        self.assertIn('added to the run of 2026-01-02 03:04', dry)
        self.assertIn('PassMark pt', dry)
        r = self.cli('--only', 'kernel-build', '--add')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([p.name for p in results.glob('*.json')], ['2026-01-02-0304.json'])
        rec = store.latest('testhost', self.t / 'results')
        self.assertEqual(rec['set'], 'full')
        self.assertIn('kernel-build', [t['key'] for t in rec['tests']])
        self.assertNotIn('kernel-build', [s['key'] for s in rec['skipped']])
        self.assertIn('passmark', [s['key'] for s in rec['skipped']])
        self.assertEqual([c['times'] for c in self.calls() if c['argv'][0] == 'batch-benchmark'][-1], '3')
        self.assertIn('Added later: kernel-build', (self.t / 'notes.md').read_text())
        # nothing ran: the run stays as it is
        before = (results / '2026-01-02-0304.json').read_text()
        r = self.cli('--only', 'passmark', '--add')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('nothing ran: passmark: pt not installed', r.stderr)
        self.assertEqual((results / '2026-01-02-0304.json').read_text(), before)

    def test_missing_suite_and_dry_run_and_show(self):
        r = self.cli('-n')
        self.assertEqual(r.returncode, 0)
        self.assertIn('PRESET_OPTIONS=stream.run-type=Copy', r.stdout)
        self.assertFalse((self.t / 'pts').exists())
        r = self.cli('show')
        self.assertNotEqual(r.returncode, 0)
        self.env['HB_PTS'] = ''
        self.env['PATH'] = '/usr/bin:/bin'
        r = self.cli()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('phoronix-test-suite not found', r.stderr)

    def test_a_suite_writing_to_home_is_reported(self):
        self.env['STUB_STRAY'] = '1'
        r = self.cli('--only', 'coremark')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('.phoronix-test-suite despite its config', r.stderr)
        rec = store.latest('testhost', self.t / 'results')
        self.assertTrue(any('.phoronix-test-suite' in w for w in rec['warnings']))

    def test_busy_machine_without_terminal_still_runs_and_records_it(self):
        self.env['HB_LOAD'] = '999'
        r = self.cli('--only', 'coremark')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('busy', r.stderr)
        rec = store.latest('testhost', self.t / 'results')
        self.assertTrue(rec['conditions']['busy'])
        self.assertEqual(rec['set'], 'only')
        self.assertTrue(any('busy' in w for w in rec['warnings']))
        r = self.cli('show', 'testhost')
        self.assertEqual(r.returncode, 0)
        self.assertIn('! busy', r.stdout)


SECTIONS = ('Usage', 'Description', 'Commands', 'Arguments', 'Switches', 'Environment', 'Files', 'Examples',
            'See also')
ANSI = re.compile(r'\x1b\[[0-9;]*m')


def load_cli():
    """bin/hardware-bench as a module, for its parsers."""
    loader = importlib.machinery.SourceFileLoader('hardware_bench_cli', str(ROOT / 'bin' / 'hardware-bench'))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


def sections(text):
    """{heading: body lines} of a help text, and the headings in order."""
    out, order, cur = {}, [], None
    for line in text.splitlines()[2:]:
        m = re.match(r'^([A-Z][a-z ]*):$', line)
        if m:
            cur = m.group(1)
            order.append(cur)
            out[cur] = []
        elif cur and line:
            out[cur].append(line)
    return out, order


def switch_labels(body):
    """The first column of a Switches section: its labels, without the Global switches line."""
    return [re.split(r'  +', line[2:])[0] for line in body
            if re.match(r'^  [^ ]', line) and not line.startswith('  Global switches:')]


class Help(unittest.TestCase):
    """--help in help-format v1, and the files generated from the same spec."""

    def cli(self, *args, **env):
        e = {k: v for k, v in os.environ.items() if k not in ('NO_COLOR', 'CLICOLOR_FORCE', 'FZF_PREVIEW_COLUMNS')}
        e.update(COLUMNS='80', **env)
        start = time.monotonic()
        r = subprocess.run([str(ROOT / 'bin' / 'hardware-bench'), *args], env=e, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return r, time.monotonic() - start

    def all_helps(self):
        yield None, helpfmt.program_help()
        for c in clispec.COMMANDS:
            yield c['name'], helpfmt.command_help(c)

    def test_generated_files_are_current(self):
        self.assertEqual(helpfmt.stale(), [], 'run just docs')

    def test_layout(self):
        for name, text in self.all_helps():
            lines = text.splitlines()
            head = f'hardware-bench {name}' if name else 'hardware-bench'
            self.assertTrue(lines[0].startswith(head + ' - '), lines[0])
            summary = lines[0][len(head) + 3:]
            self.assertLessEqual(len(summary), 70, summary)
            self.assertFalse(summary.endswith('.'), summary)
            self.assertEqual(lines[1], '')
            body, order = sections(text)
            self.assertIn('Usage', order)
            self.assertEqual(order, [s for s in SECTIONS if s in order], name)
            for line in lines[1:]:
                self.assertTrue(line == '' or line.startswith('  ') or line[:-1] in SECTIONS
                                or line.startswith('Run hardware-bench'), (name, line))
                self.assertLessEqual(len(line), 80, (name, line))
            self.assertNotIn('\n\n\n', text)
            for u in body['Usage']:
                self.assertTrue(u.startswith('  hardware-bench'), u)
            cmds = [line for line in body.get('Examples', []) if re.match(r'^  [^ ]', line)]
            self.assertTrue(1 <= len(cmds) <= 5, name)
            self.assertTrue(all(c.startswith('  hardware-bench') for c in cmds), cmds)
            explained = [line for line in body.get('Examples', []) if line.startswith('      ')]
            self.assertGreaterEqual(len(explained), len(cmds))
            if name:
                self.assertEqual(body['Switches'][-1], '  Global switches: hardware-bench --help')
            else:
                self.assertEqual(lines[-1], 'Run hardware-bench COMMAND --help for details.')
                self.assertEqual(order, ['Usage', 'Commands', 'Switches', 'Examples'])
                self.assertEqual([re.split(r'  +', x[2:]) for x in body['Commands']],
                                 [[c['name'], c['summary']] for c in clispec.COMMANDS])

    def test_switches_are_what_the_parser_takes(self):
        cli = load_cli()

        def taken(p):
            return sorted(o for a in p._actions for o in a.option_strings)

        def documented(text):
            out = []
            for label in switch_labels(sections(text)[0]['Switches']):
                out += [f.split('=')[0] for f in label.split(', ')]
            return sorted(out)
        top = [s for s in clispec.PROGRAM['switches'] if s['long'] not in ('help', 'version')]
        self.assertEqual(sorted(taken(cli.parser('hardware-bench', top)) + ['-h', '--help', '-V', '--version']),
                         documented(helpfmt.program_help()))
        for c in clispec.COMMANDS:
            p = cli.parser('x', c.get('switches', ()), cli.POSITIONALS.get(c['name'], ()))
            self.assertEqual(taken(p), documented(helpfmt.command_help(c)), c['name'])
        self.assertEqual(set(clispec.COMMAND_NAMES), {'run', 'show', 'report', 'list', 'completion', 'manpage', 'help'})

    def test_allowed_values_match_the_completions(self):
        zsh = helpfmt.zsh_completion()
        bash = helpfmt.bash_completion()
        scopes = [(c['name'], helpfmt.command_help(c), c.get('switches', ())) for c in clispec.COMMANDS]
        scopes.append(('main', helpfmt.program_help(), clispec.PROGRAM['switches']))
        seen = 0
        for scope, text, switches in scopes:
            entries = {}
            for line in sections(text)[0]['Switches']:
                if re.match(r'^  [^ ]', line):
                    key = re.split(r'  +', line[2:])[0]
                    entries[key] = line
                elif key:
                    entries[key] += ' ' + line.strip()
            for s in switches:
                if not s['values']:
                    continue
                seen += 1
                entry = entries[helpfmt.switch_label(s)]
                in_help = re.search(r'\(([^()]*)\)$', entry).group(1).split(', ')
                fn = re.search(rf"_hardware-bench_{scope}_{s['long']}\(\) {{(.*?)\n}}", zsh, re.S).group(1)
                in_zsh = re.findall(r"^    '([^'\[]+)\[", fn, re.M)
                in_bash = re.search(rf'{scope}:[^)]*--{s["long"]}\) values="([^"]*)"', bash).group(1).split()
                self.assertEqual(in_help, [w for w, _ in s['values']], (scope, s['long']))
                self.assertEqual(in_zsh, in_help, (scope, s['long']))
                self.assertEqual(in_bash, in_help, (scope, s['long']))
        self.assertEqual(seen, 2)

    def test_help_forms_agree_and_time(self):
        for name in (None,) + clispec.COMMAND_NAMES:
            r, took = self.cli(*([name] if name else []), '--help')
            self.assertEqual((r.returncode, r.stderr), (0, ''), name)
            self.assertLess(took, 2.0, f'{name} --help took {took:.2f}s')
            if took > 0.3:
                print(f'warning: hardware-bench {name or ""} --help took {took:.2f}s', file=sys.stderr)
            expect = helpfmt.program_help() if name is None else helpfmt.command_help(clispec.command(name))
            self.assertEqual(r.stdout, expect + '\n')
            if name:
                self.assertEqual(self.cli(name, '-h')[0].stdout, r.stdout)
                self.assertEqual(self.cli('help', name)[0].stdout, r.stdout)
        self.assertEqual(self.cli('help')[0].stdout, helpfmt.program_help() + '\n')
        self.assertEqual(self.cli('-h')[0].stdout, helpfmt.program_help() + '\n')
        for args in (('nosuch',), ('nosuch', '--help'), ('help', 'nosuch')):
            r, _ = self.cli(*args)
            self.assertNotEqual(r.returncode, 0, args)
            self.assertEqual(r.stdout, '')
            self.assertIn("unknown command 'nosuch'", r.stderr)
        r, _ = self.cli('show', '--full')
        self.assertEqual(r.returncode, 2)
        self.assertIn('hardware-bench show --help', r.stderr)
        self.assertEqual(self.cli('-V')[0].stdout, f'hardware-bench {clispec.version()}\n')

    def test_width_and_color(self):
        self.assertEqual(helpfmt.width({'FZF_PREVIEW_COLUMNS': '50', 'COLUMNS': '120'}), 50)
        self.assertEqual(helpfmt.width({'COLUMNS': '120'}), 100)
        r, _ = self.cli('run', '--help', FZF_PREVIEW_COLUMNS='50')
        # line 1, usage lines and example commands are not wrapped; the rest is
        wrapped = [x for x in r.stdout.splitlines()[1:] if not x.startswith('  hardware-bench')]
        self.assertEqual([x for x in wrapped if len(x) > 50 and ' ' in x.strip()], [])
        plain = self.cli('run', '--help')[0].stdout
        self.assertNotIn('\x1b', plain)
        colored = self.cli('run', '--help', CLICOLOR_FORCE='1')[0].stdout
        self.assertIn('\x1b[', colored)
        self.assertEqual(ANSI.sub('', colored), plain)
        self.assertNotIn('\x1b', self.cli('run', '--help', CLICOLOR_FORCE='1', NO_COLOR='1')[0].stdout)
        top = self.cli('--help', CLICOLOR_FORCE='1')[0].stdout
        self.assertEqual(ANSI.sub('', top), self.cli('--help')[0].stdout)

    def test_help_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            r, _ = self.cli('run', '--help', HOME=d, HB_RESULTS=d + '/r', HB_NOTES=d + '/n.md', HB_PTS_HOME=d + '/p',
                            XDG_DATA_HOME=d + '/x', XDG_CACHE_HOME=d + '/c')
            self.assertEqual(r.returncode, 0)
            self.assertEqual(os.listdir(d), [])

    def test_completions_and_manpage(self):
        self.assertEqual(self.cli('completion', 'zsh')[0].stdout, helpfmt.zsh_completion())
        self.assertEqual(self.cli('completion', 'bash')[0].stdout, helpfmt.bash_completion())
        self.assertEqual(self.cli('manpage')[0].stdout, helpfmt.manpage())
        zsh = helpfmt.zsh_completion()
        for c in clispec.COMMANDS:
            self.assertIn(helpfmt.zq(c['name'] + ':' + c['summary']), zsh)
            for s in c.get('switches', ()):
                self.assertIn(helpfmt.zbr(s['about']).replace("'", "'\\''"), zsh)
        if shutil.which('zsh'):
            r = subprocess.run(['zsh', '-n', str(ROOT / 'share' / 'completions' / '_hardware-bench')],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        r = subprocess.run(['bash', '-n', str(ROOT / 'share' / 'completions' / 'hardware-bench.bash')],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        if shutil.which('groff'):
            r = subprocess.run(['groff', '-man', '-ww', '-z', str(ROOT / 'share' / 'man' / 'hardware-bench.1')],
                               capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stderr), (0, ''))

    def test_bash_completion_offers_the_keys(self):
        script = (f'source {ROOT}/share/completions/hardware-bench.bash; '
                  'COMP_WORDS=(hardware-bench run --only coremark,py); COMP_CWORD=3; _hardware_bench; '
                  'echo "${COMPREPLY[*]}"; '
                  'COMP_WORDS=(hardware-bench sh); COMP_CWORD=1; _hardware_bench; echo "${COMPREPLY[*]}"')
        r = subprocess.run(['bash', '--norc', '-c', script], capture_output=True, text=True,
                           env=dict(os.environ, HISTFILE=''))
        self.assertEqual(r.stdout.splitlines(), ['coremark,pybench', 'show'], r.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=1)
