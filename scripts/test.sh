#!/usr/bin/env bash
# Run this integration's tests inside a Home Assistant core checkout.
# Usage: scripts/test.sh [extra pytest args]
# The checkout is cloned from GitHub (needs git and uv,
# https://docs.astral.sh/uv/; Python 3.14 is fetched by uv) or, when GitHub is
# unreachable, built from the Home Assistant source on PyPI (needs python3).
# HA_VERSION picks the release (default 2026.11.2); HA_SOURCE=pypi forces the
# PyPI source.
set -euo pipefail

HA_VERSION="${HA_VERSION:-2026.11.2}"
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

if [ -z "$SOURCE_TYPE" ]; then
  rm -rf "$CORE"
  if [ "$HA_SOURCE" != pypi ]; then
    echo "Checking out Home Assistant $HA_VERSION into .ha-core ..."
    if git clone --depth 1 --branch "$HA_VERSION" https://github.com/home-assistant/core.git "$CORE"; then
      SOURCE_TYPE=git
    else
      echo "GitHub unreachable; using the PyPI source"
    fi
  else
    echo "Using the PyPI source for Home Assistant $HA_VERSION"
  fi
  if [ -z "$SOURCE_TYPE" ]; then
    tmpdir="$(mktemp -d)"
    trap 'rm -rf "$tmpdir"' EXIT
    mkdir -p "$CORE"
    # The download venv lives in the temporary directory so that $CORE/.venv
    # is left untouched for the first-run guard below.
    python3 -m venv "$tmpdir/venv"
    "$tmpdir/venv/bin/python" -m pip download --no-deps --no-binary :all: -d "$tmpdir" "homeassistant==$HA_VERSION"
    tar xzf "$tmpdir/homeassistant-$HA_VERSION.tar.gz" -C "$CORE" --strip-components=1
    SOURCE_TYPE=pypi
  fi
  printf '%s\n%s\n' "$SOURCE_TYPE" "$HA_VERSION" >"$CORE/.source"
fi

cd "$CORE"
if [ ! -x .venv/bin/python ]; then
  echo "Building the test environment (first run only) ..."
  if [ "$SOURCE_TYPE" = git ]; then
    uv venv -p 3.14 .venv
    uv pip install -p .venv/bin/python -e . -r requirements_test.txt \
      -e packages/pytest-homeassistant \
      aiohasupervisor==0.8.1 pyvesync==3.5.1
    .venv/bin/python -m script.translations develop --all >/dev/null
  else
    # The sdist has no script/ directory, so translations are not built here.
    python3 -m venv .venv
    .venv/bin/python -m pip install "homeassistant==$HA_VERSION" \
      "pytest-homeassistant==$HA_VERSION" pyvesync==3.5.1 aiohasupervisor==0.8.1 ruff
  fi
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
