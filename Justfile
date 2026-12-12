default:
    @just --list

# ~/.shell's test-progress shows the run live and keeps it (~/.local/state/test-progress);
# without it, the plain runner
tp := if path_exists(env_var("HOME") / ".shell/scripts/test-progress") == "true" { env_var("HOME") / ".shell/scripts/test-progress run --" } else { "" }

# run the test suite (bats; the Python cases run inside it)
test *ARGS:
    {{ tp }} bats {{ ARGS }} tests

# lint the Python
lint:
    pyflakes bin/hardware-bench lib/*.py tests/*.py

# regenerate the man page, the completions and the README usage block from lib/clispec.py
docs:
    python3 lib/helpfmt.py --write

# symlink bin/hardware-bench into ~/.local/bin (or $XDG_BIN_HOME), the man page into ~/.local/share/man/man1 and the
# completions where zsh and bash load them; refuses to replace anything that is not a symlink
install:
    #!/usr/bin/env bash
    set -euo pipefail
    root="$(pwd -P)"
    data="${XDG_DATA_HOME:-$HOME/.local/share}"
    link() {
      local src="$root/$1" dest="$2"
      mkdir -p "${dest%/*}"
      if [[ -e "$dest" && ! -L "$dest" ]]; then
        echo "install: $dest exists and is not a symlink; remove it first" >&2
        return 1
      fi
      ln -sfn "$src" "$dest"
      echo "$dest -> $src"
    }
    link bin/hardware-bench "${XDG_BIN_HOME:-$HOME/.local/bin}/hardware-bench"
    link share/man/hardware-bench.1 "$data/man/man1/hardware-bench.1"
    link share/completions/_hardware-bench "${XDG_CACHE_HOME:-$HOME/.cache}/zsh/completions/_hardware-bench"
    link share/completions/hardware-bench.bash "$data/bash-completion/completions/hardware-bench"
