# Nubert USB keepalive during a desktop session

Current project version: one persistent **systemd user service**, replacing the
old independent timer. It uses a five-second, 440 Hz **−60 dBFS peak WAV** with
100 ms cosine fades, played through local PipeWire-Pulse using `paplay`.
On October 12, after the session-detection correction, the user reported that
it appears to work. Keep the old timer disabled. No global audio settings are
changed. Long-term hardware reliability is not yet established.

## Installation

Clone this repository (or extract a release ZIP), open a terminal in its
directory, connect the Nubert USB speakers and unlock the KDE session:

```sh
bash setup.sh --check
bash setup.sh
```

Do not use `sudo`. The installer checks dependencies, the USB device and the
session, backs up previous files to `~/.local/share/nubert/backups/`, disables
the old timer, and installs and starts the user service. It installs no
dependencies and changes no audio settings. The first signal attempt follows
after about 30–35 seconds, unless Spotify, mpv or another program other than
Firefox is playing. Further attempts run every 14 minutes in an unlocked session.

This package preserves the exact USB target and signal already tested on this
PC. It is intended for reinstalls with the same A-125 Pro and a KDE/PipeWire
desktop, not arbitrary speaker models. The WAV is generated at runtime; no
audio file, private PipeWire dump or machine snapshot is included in the ZIP.
`--check` makes no changes and emits no audio. Installation enables startup
for future graphical sessions. If an installation command fails, it exits
without continuing; existing-file backups are retained for manual recovery.
Restore backed-up script/unit files to their original paths, run
`systemctl --user daemon-reload`, and start/enable only the old units you want.
The uninstall commands below remove the installation; backups remain available.

## Session behavior

- After login, screen unlock or resume, wait **30 seconds** before a check.
  Subsequent checks occur every **14 minutes** while the session is eligible.
- Require one active local user session, logind `LockedHint=no`, and KDE's
  ScreenSaver `GetActive=false`. Errors or ambiguous sessions mean no sound.
  This PC's desktop login is reported as `Type=tty`; therefore the script does
  not incorrectly require `wayland` or `x11` in logind.
- Lock, logout or session switch cancels the pending signal. The service is
  tied to `graphical-session.target` and stops when the graphical session ends,
  even if the user manager remains running. A locked session sends no new
  signals; a running helper is cancelled when the lock is detected.
- Checks poll every five seconds, so the initial delay is approximately
  30–35 seconds plus query time. Lock/unlock entirely between polls may not be
  observed. During playback the session is checked about once per second;
  detection and cancellation are not instantaneous. No sleep inhibitor is used.
- Resume is detected from Linux boot-time minus monotonic time, without using
  the adjustable wall clock. There is no catch-up burst after sleep. Errors
  cancel state; recovery starts a new 30-second wait.
- Skip if an active or starting non-Firefox stream feeds Nubert. Spotify, mpv
  and unidentified sources prevent playback; Firefox is exempt by the user's
  explicit request (`application.process.binary=firefox`). This may overlap
  audible Firefox content. A silent active non-Firefox app also causes a skip.
  After a normal skip the next check is in 14 minutes. A failed/cancelled helper
  causes a new 30-second delay rather than an immediate retry.

## Target and safety

The script resolves exactly one live Audio/Sink with the verified name
`alsa_output.usb-A-125_Pro_A-125_Pro_A-125_Pro-00.analog-stereo`, and checks its
associated USB Device IDs **2fc6:f801**. It never selects the default sink.
No volume, default device, audio daemon, ALSA configuration or profile is
changed. Missing/ambiguous Nubert means refusal, not playback elsewhere.

The WAV player pins the local `/run/user/UID/pulse/native` socket and sets
`node.dont-fallback`, `node.dont-reconnect`, `node.dont-move`, and disables
saved stream property/target restoration. These are described in the
[PipeWire property reference](https://docs.pipewire.org/devel/page_man_pipewire-props_7.html).
WAV files are generated privately for each test and removed on completion,
failure or ordinary cancellation. Use the guarded script rather than playing a
generated WAV with a default media player. No dependencies were installed.

## USB diagnosis and optional manual recovery

See `diagnosis-2026-10-12.md` for the USB power audit and evidence. USB
autosuspend is already disabled on Nubert. A stronger candidate is VirtualBox:
VMs use ALSA `default`, which this host does not redirect through PipeWire.
VM logs show opening that device before both PipeWire busy errors. This is a
probable cause, not confirmation of the historical PCM owner. The proposed
preventive change is **Host Audio Driver: PulseAudio in each affected VM**,
with that VM shut down, rather than changing global ALSA settings. No VM
settings have been changed by the agent.

The repository also contains `nubert-usb-recover.py`. Run it from an unlocked
desktop terminal to inspect fresh USB/PCM/PipeWire state, without playing audio:

```sh
python3 nubert-usb-recover.py
```

Only during another missing-output failure, with no playback or capture on
Nubert, the optional manual trial is:

```sh
sudo python3 nubert-usb-recover.py --recover
```

It requires one verified Nubert, a correct active profile, no associated
PipeWire nodes, closed PCM devices, and an unlocked user session. It rechecks
after three seconds, then logically deauthorizes and reauthorizes only Nubert.
It refuses to touch an existing node (including a suspended one). This is not
a physical USB power cycle and has not been validated on a live failure.
Normal exceptions/interrupts attempt to restore authorization; see the report
for race and interruption limits. It does not restart audio services or alter
global settings. `setup.sh` does not install or schedule this optional helper.

## Check from the desktop terminal — no audio

```sh
cd ~/Projects/nubert-keepalive
export NUBERT_NODE_NAME='alsa_output.usb-A-125_Pro_A-125_Pro_A-125_Pro-00.analog-stereo'
python3 nubert-keepalive.py --watch-session --check
python3 nubert-keepalive.py --keepalive-wav --check
python3 -m unittest -v
```

The first command should report a session ID and exit zero when unlocked, and
`none` with a nonzero exit status while locked/inactive. Incomplete session
properties are reported as an error. If it reports an error or `none` while unlocked, do not enable
this version: inspect the desktop session/DBus response first. Neither check
plays a sound. `--test-wav` plays one five-second WAV for an explicit hardware
test, bypassing session and music gating; keep other playback paused for it.

## Install and supervise

Sandbox restrictions prevent the agent from writing these installation paths
or controlling the desktop buses. Run from the desktop terminal after the
checks pass. Back up pre-existing files before replacing them.

```sh
systemctl --user disable --now nubert-keepalive.timer
systemctl --user stop nubert-keepalive.service
install -Dm755 nubert-keepalive.py ~/.local/bin/nubert-keepalive.py
install -Dm644 nubert-keepalive.service ~/.config/systemd/user/nubert-keepalive.service
systemd-analyze --user verify ~/.config/systemd/user/nubert-keepalive.service
```

An absent old timer is harmless. Continue only after verification succeeds:

```sh
systemctl --user daemon-reload
systemctl --user is-active graphical-session.target
systemctl --user start nubert-keepalive.service
journalctl --user -u nubert-keepalive.service -f
```

The graphical target must be active. Observe the 30-second delay, actual
Nubert-only routing, hardware LED and audibility. Lock/unlock and suspend/resume
must cancel/rearm the delay, without changing other playback. Test with Spotify
or mpv playing (skip) and with the desktop idle beyond the usual standby time.
Check USB unplug/reconnect, resource usage and clean stop/start. A process or
active PipeWire node is not proof of hardware wakefulness. Only after these
checks pass, enable startup with the graphical session:

```sh
systemctl --user enable nubert-keepalive.service
```

Do not re-enable the old timer. It is no longer included in the project.

## Status, disable and uninstall

```sh
systemctl --user status nubert-keepalive.service --no-pager
journalctl --user -u nubert-keepalive.service -n 40 --no-pager
systemctl --user show nubert-keepalive.service -p MemoryCurrent -p CPUUsageNSec
systemctl --user disable --now nubert-keepalive.service
```

For uninstall, also disable any legacy timer, then remove only this project's
installed files and any overrides created for them:

```sh
systemctl --user disable --now nubert-keepalive.timer
rm -f ~/.local/bin/nubert-keepalive.py
rm -f ~/.config/systemd/user/nubert-keepalive.service
rm -f ~/.config/systemd/user/nubert-keepalive.timer
systemctl --user daemon-reload
```

Restore backed-up files if these names existed previously. No global audio
settings need restoring. Never restart PipeWire/WirePlumber automatically.

## Evidence and limits

- Arch Linux; installed PipeWire tools 1.6.9. USB/sysfs/ALSA confirm A-125 Pro,
  vendor/product 2fc6:f801, path `usb-0000:00:14.0-4.4`. The model-like serial
  is not a unique physical-unit serial. Observed sink volume was 20%, unmuted;
  the script never applies that value.
- Continuous silence failed. One-second −60/−50 dBFS signals failed to wake.
  Five seconds at −50 dBFS woke the speaker but was audible. Two seconds at
  −60 dBFS seemed successful initially, then failed. The user explicitly
  confirmed five seconds at −60 dBFS woke it with nothing audible.
- On October 11, the old raw-PCM service completed signals through 15:29:47.
  At 15:41:17 PipeWire failed to open `front:0` with `Device or resource busy`;
  WirePlumber then failed to recreate the Nubert sink. Later ticks correctly
  refused playback. Only `auto_null` remained despite a valid USB card/profile.
  The first error was 11m30s after playback ended, not during a timer invocation.
- Later `fuser` showed no playback PCM holder; it cannot identify the earlier
  transient cause. The timer stopped at 19:26:36; a WirePlumber error persisted
  at 19:36:33. Kernel logs confirm USB reconnect at 19:42:30–32; the user reports
  normal Spotify wake-up returned. Direct causation by keepalive is unproven;
  an indirect PipeWire/driver interaction cannot be excluded.
- The WAV/paplay path is a controlled alternative, not a proven repair or an
  exact reproduction of Spotify. Its hardware outcome has not been reported.
- The session service started at 22:27:40 but logged no armed delay or playback.
  Its `loginctl show-session` call incorrectly used a comma-separated property
  list. Unlike the assumed syntax, loginctl requires repeated `--property`
  options; the empty response was silently interpreted as no eligible session.
  The corrected script repeats the options, rejects incomplete responses and
  logs an ineligible session at startup. The dry run now exits nonzero when no
  eligible session exists. Regression tests model actual property selection.
- **19 offline tests pass**, covering signal format/level/fades, target guards,
  Firefox exception and other players, WAV cleanup including interruption,
  session eligibility, lock cancellation, 30-second and 14-minute deadlines,
  resume rearming, and dry-run suppression. Session/playback orchestration is
  mocked; live behavior and resource use remain unverified. The installer test
  uses a redirected test copy and mocked desktop commands: preflight failure
  and check-only mode leave files untouched; installation and update preserve
  backups, including when the extracted package path contains spaces.
  Five additional tests validate the optional USB recovery guards and ordinary
  interruption cleanup against temporary sysfs fixtures, without real resets.
- Live session dry-run and `systemd-analyze --user verify` were attempted but
  blocked by sandbox bus/socket restrictions. The user subsequently installed
  the session service and reported apparent success after the session-detection
  correction on October 12. No audio was emitted by the agent. This report is
  not a measured test beyond the hardware standby interval.

The [manufacturer manual, January 2023, page 9](https://www.nubert.de/down/ea/c9/33/1656334419/nuboxx-a-125-pro-manual.pdf)
explains automatic standby and remote-selected standby. The user explicitly
wants automatic standby retained after the desktop session ends; the available
hardware option to disable it is not used.
