#!/usr/bin/env bash
# Run this integration's tests inside a Home Assistant core checkout.
# Usage: scripts/test.sh [extra pytest args]
# The checkout is cloned from GitHub (needs git and uv,
# https://docs.astral.sh/uv/; Python 3.14 is fetched by uv) or, when GitHub is
# unreachable, built from the Home Assistant source on PyPI (needs a Python
# 3.14.2-or-newer interpreter; python3.14 is preferred when installed).
# HA_VERSION picks the release (default 2026.11.2); HA_SOURCE=pypi forces the
# PyPI source.
set -euo pipefail

DEFAULT_HA_VERSION=2026.11.2
HA_VERSION="${HA_VERSION:-$DEFAULT_HA_VERSION}"
HA_SOURCE="${HA_SOURCE:-auto}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CORE="$ROOT/.ha-core"

# Reuse the checkout when .source records the same version and a compatible
# source type (HA_SOURCE=auto accepts any recorded type).
SOURCE_TYPE=""
if [ -f "$CORE/.source" ]; then
  mapfile -t source_meta <"$CORE/.source"
  saved_type="${source_meta[0]:-}"
  saved_version="${source_meta[1]:-}"
  if [ -n "$saved_type" ] && [ "$saved_version" = "$HA_VERSION" ] \
    && { [ "$HA_SOURCE" = auto ] || [ "$HA_SOURCE" = "$saved_type" ]; }; then
    SOURCE_TYPE="$saved_type"
  fi
fi

# Checkouts made before .source existed: a .git tree at the default version
# is the git source; reuse it without writing anything into it.
if [ -z "$SOURCE_TYPE" ] && [ -d "$CORE/.git" ] && [ "$HA_SOURCE" != pypi ] \
  && [ "$HA_VERSION" = "$DEFAULT_HA_VERSION" ]; then
  SOURCE_TYPE=git
fi

# Every 2026.x homeassistant release needs Python >= 3.14.2; an older python3
# fails in pip with a misleading "No matching distribution found", so probe
# the interpreter up front and prefer python3.14 when installed.
pick_python() {   # sets PYTHON to an interpreter >= 3.14.2
  local candidate
  for candidate in python3.14 python3; do
    command -v "$candidate" >/dev/null 2>&1 || continue
    if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 14, 2) else 1)' >/dev/null 2>&1; then
      PYTHON="$candidate"
      return 0
    fi
  done
  return 1
}

require_python() {
  if ! pick_python; then
    python3_version="$(python3 -V 2>&1)" || python3_version="not installed"
    echo "Home Assistant $HA_VERSION needs Python 3.14.2 or newer (python3 is $python3_version); install python3.14 or set HA_SOURCE=git" >&2
    exit 1
  fi
}

if [ -z "$SOURCE_TYPE" ]; then
  # Fetch into a staging directory and swap it in only after the fetch fully
  # succeeded, so a failed fetch cannot destroy a working checkout.
  STAGE="$ROOT/.ha-core.new.$$"
  rm -rf "$STAGE"
  mkdir -p "$STAGE"
  # Also drop the download venv on failure; it is only removed inline on success.
  trap 'rm -rf "$STAGE" ${DLDIR:+"$DLDIR"}' EXIT
  if [ "$HA_SOURCE" != pypi ]; then
    echo "Checking out Home Assistant $HA_VERSION into .ha-core ..."
    clone_rc=0
    # A firewall may drop packets silently; cap the wait instead of hanging on
    # the TCP timeout, and keep git's own error visible on failure.
    clone_out="$(timeout 600 git clone --depth 1 --branch "$HA_VERSION" https://github.com/home-assistant/core.git "$STAGE" 2>&1 >/dev/null)" || clone_rc=$?
    if [ "$clone_rc" -eq 0 ]; then
      SOURCE_TYPE=git
    elif [ "$clone_rc" -eq 124 ]; then
      echo "git clone timed out; using the PyPI source" >&2
    else
      if [ -n "$clone_out" ]; then printf '%s\n' "$clone_out" >&2; fi
      echo "GitHub unreachable; using the PyPI source"
    fi
  else
    echo "Using the PyPI source for Home Assistant $HA_VERSION"
  fi
  if [ -z "$SOURCE_TYPE" ]; then
    require_python
    # The download venv is a sibling of $STAGE, not inside it, so it never
    # lands in the checkout that is moved into place below.
    DLDIR="$ROOT/.ha-core.dl.$$"
    rm -rf "$DLDIR"
    mkdir -p "$DLDIR"
    "$PYTHON" -m venv "$DLDIR/venv"
    timeout 900 "$DLDIR/venv/bin/python" -m pip download --no-deps --no-binary :all: -d "$DLDIR" "homeassistant==$HA_VERSION"
    tar xzf "$DLDIR/homeassistant-$HA_VERSION.tar.gz" -C "$STAGE" --strip-components=1
    SOURCE_TYPE=pypi
    rm -rf "$DLDIR"
  fi
  rm -rf "$CORE"
  mv "$STAGE" "$CORE"
  printf '%s\n%s\n' "$SOURCE_TYPE" "$HA_VERSION" >"$CORE/.source"
fi

cd "$CORE"
if [ ! -x .venv/bin/python ]; then
  echo "Building the test environment (first run only) ..."
  # Build into .venv.new and move it into place only when complete, so a
  # failed install leaves no half-built .venv that the guard would reuse.
  rm -rf .venv.new
  if [ "$SOURCE_TYPE" = git ]; then
    uv venv -p 3.14 .venv.new
    uv pip install -p .venv.new/bin/python -e . -r requirements_test.txt \
      -e packages/pytest-homeassistant \
      aiohasupervisor==0.8.1 pyvesync==3.5.1
    .venv.new/bin/python -m script.translations develop --all >/dev/null
  else
    # The sdist has no script/ directory, so translations are not built here.
    require_python
    "$PYTHON" -m venv .venv.new
    .venv.new/bin/python -m pip install "homeassistant==$HA_VERSION" \
      "pytest-homeassistant==$HA_VERSION" pyvesync==3.5.1 aiohasupervisor==0.8.1 ruff
  fi
  # A partial .venv from an interrupted build must go, or mv would nest into it.
  rm -rf .venv
  mv .venv.new .venv
fi

rm -rf homeassistant/components/vesync tests/components/vesync
mkdir -p tests/components
cp -r "$ROOT/custom_components/vesync" homeassistant/components/vesync
cp -r "$ROOT/tests/vesync" tests/components/vesync
# Same as above: the sdist has no script/ to compile translations with.
if [ "$SOURCE_TYPE" = git ]; then
  .venv/bin/python -m script.translations develop --integration vesync >/dev/null
fi

ruff_check=()
if [ "$SOURCE_TYPE" = pypi ]; then
  # Core's own tests/pyproject.toml, which ignores SLF001 for the test tree,
  # is not in the sdist, so the flag replaces it. The test tree reaches into
  # private attributes on purpose.
  ruff_check+=(--extend-ignore=SLF001)
fi
.venv/bin/ruff check ${ruff_check[@]+"${ruff_check[@]}"} homeassistant/components/vesync tests/components/vesync
.venv/bin/ruff format --check homeassistant/components/vesync tests/components/vesync
.venv/bin/python -m pytest tests/components/vesync -q -p no:cacheprovider "$@"

# Bring updated snapshots back into the repo.
cp tests/components/vesync/snapshots/*.ambr "$ROOT/tests/vesync/snapshots/"
