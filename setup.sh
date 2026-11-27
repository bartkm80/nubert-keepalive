#!/usr/bin/env bash
# Install the validated A-125 Pro configuration for the current desktop user.
set -euo pipefail

case "${1:-}" in
    --help|-h)
        echo 'Usage: bash setup.sh [--check]'
        echo 'Run in an unlocked KDE desktop terminal, without sudo.'
        echo '--check validates prerequisites, the USB target and session; no installation or audio.'
        exit 0 ;;
    ''|--check) ;;
    *) echo 'Unknown option. Use --help.' >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { echo 'Too many arguments.' >&2; exit 2; }
[[ $EUID -ne 0 ]] || { echo 'Run as your desktop user, without sudo.' >&2; exit 1; }
[[ ${XDG_CONFIG_HOME:-$HOME/.config} == "$HOME/.config" ]] || {
    echo 'This package requires the standard ~/.config user configuration path.' >&2; exit 1;
}
for tool in python3 paplay pw-dump loginctl busctl systemctl systemd-analyze install mktemp cp; do
    command -v "$tool" >/dev/null || { echo "Missing dependency: $tool" >&2; exit 1; }
done
[[ -x /usr/bin/python3 ]] || { echo 'Missing /usr/bin/python3 (required by the service).' >&2; exit 1; }
source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
target='alsa_output.usb-A-125_Pro_A-125_Pro_A-125_Pro-00.analog-stereo'
script="$HOME/.local/bin/nubert-keepalive.py"
unit_dir="$HOME/.config/systemd/user"
unit='nubert-keepalive.service'
timer='nubert-keepalive.timer'

# All preflight checks finish before changing files or stopping the old service.
systemd-analyze --user verify "$source_dir/$unit"
systemctl --user is-active --quiet graphical-session.target
/usr/bin/python3 "$source_dir/nubert-keepalive.py" --target "$target" --watch-session --check
/usr/bin/python3 "$source_dir/nubert-keepalive.py" --target "$target" --test-wav --check
echo 'Checks passed; no test audio was sent.'
[[ ${1:-} != --check ]] || exit 0

if [[ -e $script || -e $unit_dir/$unit || -e $unit_dir/$timer ]]; then
    install -d -m700 "$HOME/.local/share/nubert/backups"
    backup=$(mktemp -d "$HOME/.local/share/nubert/backups/install-XXXXXXXX")
    for file in "$script" "$unit_dir/$unit" "$unit_dir/$timer"; do
        [[ ! -e $file ]] || cp -p -- "$file" "$backup/"
    done
    echo "Previous files saved in: $backup"
fi
if systemctl --user cat "$timer" >/dev/null 2>&1; then
    systemctl --user disable --now "$timer"
fi
if systemctl --user cat "$unit" >/dev/null 2>&1; then
    systemctl --user stop "$unit"
fi
install -Dm755 "$source_dir/nubert-keepalive.py" "$script"
install -Dm644 "$source_dir/$unit" "$unit_dir/$unit"
systemctl --user daemon-reload
systemctl --user enable --now "$unit"
systemctl --user is-active --quiet "$unit"
echo 'Installed and started. First eligible check in about 30–35 seconds, then every 14 minutes.'
echo 'Logs: journalctl --user -u nubert-keepalive.service -n 20 --no-pager'
echo 'Check the speaker LED: a running service alone does not confirm hardware wake-up.'
