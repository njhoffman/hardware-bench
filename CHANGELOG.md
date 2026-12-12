# Changelog

All notable changes to hardware-bench. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [semantic versioning](https://semver.org/).

## [Unreleased]

## [0.3.0] - 2026-12-12

### Added

- `--help` in a new layout (Usage, Description, Arguments, Switches, Environment, Files, Examples, See also), with
  examples for every command; `COMMAND --help`, `COMMAND -h` and `help COMMAND` print the same. It wraps to the
  terminal (or an fzf preview) and is colored on a terminal (`NO_COLOR` turns colors off, `CLICOLOR_FORCE=1` on).
- `hardware-bench completion zsh|bash`: completion of commands, switches, the test keys `--only` takes and the
  hosts `show` takes. `hardware-bench manpage`: the man page. `just install` links both where the shells and
  `man` find them.
- `-V`, `--version`.

### Changed

- A command has to come first: `hardware-bench --full show` and `hardware-bench --full run` are errors now, where
  the first ran show and the second dropped `--full`. An unknown command is an error with exit status 2.

## [0.2.1] - 2026-12-11

### Fixed

- Where powerd sets the screen's blanking, a run no longer turns it back on when it ends (10 minutes without input
  then switched the monitor off).

## [0.2.0] - 2026-12-11

### Added

- `--add` (with `--only`) puts the results into this machine's latest quick or full run, so a test that failed
  there, or a better try at one, does not need the whole set again. The run lists what was added and when.
- `--only passmark` runs PassMark pt alone.

### Changed

- A skipped test says why when the suite knows, e.g. the header file its build did not find.
- pt's own results file is kept (`pt-results_all.yml` in `HB_PTS_HOME`), and a pt that ran without scores that could
  be read is told apart from one that did not run.

## [0.1.2] - 2026-11-27

### Changed

- `just test` runs through `~/.shell/scripts/test-progress` when it is installed: results
  stream with a live view, and each run is kept in `~/.local/state/test-progress`
  (`TEST_PROGRESS_MODE=pane` or `events just test` picks the view). Without it the recipe
  runs bats as before.

## [0.1.1] - 2026-11-02

### Added

- MIT license (`LICENSE`).

## [0.1.0] - 2026-11-01

First release on its own, extracted from njhoffman/.shell (`scripts/tools/hardware-bench/`), where it shipped
in 0.24.0 through 0.39.0.

### Added

- `hardware-bench` benchmarks the machine through the Phoronix Test Suite and ranks every score among
  OpenBenchmarking.org results, with bars per test, per component (CPU, memory, GPU, disk) and overall. The
  quick set takes about 10 minutes (one run per test); `--full` runs every test three times and adds PassMark
  pt's CPU Mark and Memory Mark. `show`, `report` and `list` read the saved runs; `-n` prints the plan.
- Nothing is uploaded: the suite runs from its own state directory with uploads turned off, and pt runs with
  its network blocked. Percentile lookups send only a test's identifier and the system type. Each percentile is
  shown with its sample count, a note under 100 results, and the date of the data.
- The busy-machine check warns about load, battery and power profile and stores them with the run.
- `just test`, `just lint`, `just install`.

### Changed

- Runs and the notes file default to `$XDG_DATA_HOME/hardware-bench/` (`results/`, `hardware.md`) instead of
  `deploy/notes/` in the dotfiles repo; `HB_RESULTS` and `HB_NOTES` still override them.
- Messages about a missing suite or pt point at the README's Requirements instead of a dotfiles recipe.
