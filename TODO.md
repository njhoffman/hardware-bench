# hardware-bench task list

Open work for hardware-bench. Every item carries a priority, `(p1)` high,
`(p2)` normal or `(p3)` low, and a category: `[bug]`, `[feature]`,
`[refactor]`, `[docs]`, `[test]`, `[chore]` or `[perf]`.

Reviewed: 2026-11-01

## 1. Real runs

- [ ] **First real quick and full runs.** (p2) [test] (added 2026-11-01) Run `hardware-bench`
  (quick) and `hardware-bench --full` on a real machine and keep the runs.
  Verified so far against the real suite: pybench, stream Copy and fio random
  read (presets applied, live percentiles, nothing in
  `~/.phoronix-test-suite`), plus coremark by hand. Not yet run for real: the
  GPU tests (gputest, unigine-heaven: fullscreen, and their `1920 x 1080`
  preset only matches when that mode is available; otherwise the suite falls
  back to its default and the recorded arguments show it) and the other
  `--full` tests.
- [x] **pt autorun.** (p2) [test] (added 2026-11-01) (done 2026-12-11 05:33) `pt -r 3` exits by itself,
  without asking to upload, and `pt.parse` reads every score from a real `results_all.yml`
  (kept in the tests).

## 2. Packaging and docs

- [x] **Add a LICENSE.** (p2) [chore] (done 2026-11-02 15:47) MIT, 2026-11-02.
- [x] **Help in help-format v1.** (p2) [feature] (added 2026-12-12) (done 2026-12-12 00:09) `--help`, `SUB --help` and
  `help SUB` in the layout of help-format v1 (~/.claude/CLAUDE.md), with a man page and zsh and
  bash completions generated from one spec, installed by `just install`, and a test that fails
  when one of them is out of date.
- [ ] **Install the suite from the repo.** (p3) [feature] (added 2026-11-01) The pinned suite
  (version, checksum, PHP packages, wrapper) is documented in the README but
  installed by a dotfiles recipe; a `just deps` would make the repo
  self-contained.
- [ ] **CI.** (p3) [test] (added 2026-11-01) Run `just test` and `just lint` on push (GitHub
  Actions; the stub suite needs no PHP).
