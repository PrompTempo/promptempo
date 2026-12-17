#!/bin/sh
# Install Promptempo for this user. No sudo, and nothing outside your home folder.
#
#   ./install.sh               install or update
#   ./install.sh --uninstall   remove the app (your data stays)
#
# Uses uv or pipx if you have one, otherwise a private Python environment.
set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
bin="$HOME/.local/bin"
app="$HOME/.local/share/promptempo-app"
say() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

action=install
for a in "$@"; do
  case "$a" in
    --uninstall) action=uninstall ;;
    --force) force=1 ;;
    -h|--help) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option $a" ;;
  esac
done
force=${force:-0}

with_uv() { have uv && uv tool list 2>/dev/null | grep -q '^promptempo '; }
with_pipx() { have pipx && pipx list --short 2>/dev/null | grep -q '^promptempo '; }

if [ "$action" = uninstall ]; then
  # take out the Claude Code hook and the schedule first, while the command still exists
  if [ -x "$bin/promptempo" ]; then "$bin/promptempo" setup --uninstall || true; fi
  if with_uv; then uv tool uninstall promptempo
  elif with_pipx; then pipx uninstall promptempo
  elif [ -d "$app" ]; then
    for c in pt promptempo; do
      case "$(readlink "$bin/$c" 2>/dev/null || true)" in "$app"/*) rm -f "$bin/$c" ;; esac
    done
    rm -rf "$app"
  else die "Promptempo isn't installed for this user"; fi
  say "Removed. Your numbers are still in your data folder; delete it yourself if you want them gone."
  exit 0
fi

# ---- what to install: a wheel next to this script, or the source folder it belongs to
pkg=$(ls -t "$here"/promptempo-*.whl 2>/dev/null | head -n 1 || true)
if [ -z "$pkg" ]; then
  src=$(dirname -- "$here")
  [ -f "$src/pyproject.toml" ] && pkg=$src
fi
[ -n "$pkg" ] || die "no promptempo-*.whl next to this script"

# ---- don't step on anything
if [ "$force" = 0 ]; then
  if [ -f "$HOME/.local/share/uv/tools/promptempo/uv-receipt.toml" ] && grep -q editable "$HOME/.local/share/uv/tools/promptempo/uv-receipt.toml"; then
    die "Promptempo is already installed as a live link to its source folder, so it's always up to date. Use --force to replace that with a fixed copy"
  fi
  if [ -e "$bin/pt" ] && ! "$bin/pt" --version 2>/dev/null | grep -qi promptempo; then
    die "another program called pt is already in $bin. Move it, or use --force to replace it"
  fi
fi

# ---- install
if have uv; then
  say "Installing with uv"
  uv tool install --quiet --force --reinstall-package promptempo --python '>=3.10' "$pkg"
  bin=$(uv tool dir --bin 2>/dev/null || printf '%s' "$bin")
elif have pipx; then
  say "Installing with pipx"
  pipx install --force "$pkg" >/dev/null
else
  py="" no_venv=""
  for c in python3 python3.14 python3.13 python3.12 python3.11 python3.10; do
    have "$c" && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null || continue
    if "$c" -c 'import venv, ensurepip' 2>/dev/null; then py=$c; break; fi
    no_venv=${no_venv:-$c}
  done
  if [ -z "$py" ] && [ -n "$no_venv" ]; then
    die "your Python can't make private environments yet. Do one of these, then run this again:
  install uv (no sudo):     https://docs.astral.sh/uv/
  on Debian or Ubuntu:      sudo apt install python3-venv"
  fi
  [ -n "$py" ] || die "this needs Python 3.10 or newer. The quickest way is uv, which brings its own: https://docs.astral.sh/uv/"
  say "Installing into its own Python environment"
  "$py" -m venv --clear "$app"
  "$app/bin/python" -m pip install --quiet --disable-pip-version-check "$pkg"
  mkdir -p "$bin"
  for c in pt promptempo; do ln -sf "$app/bin/$c" "$bin/$c"; done
fi

say ""
say "Installed $("$bin/pt" --version)"
case ":$PATH:" in
  *":$bin:"*) ;;
  *) say "Add it to your PATH:  export PATH=\"$bin:\$PATH\"   (put that line in your shell's startup file)" ;;
esac
say ""
say "  pt              read your logs and show totals"
say "  pt ui           open the dashboard"
say "  pt me           your vibe type, level and badges"
say "  pt setup        optional: record which account each Claude Code session uses"
say ""
say "Everything stays on this computer."
