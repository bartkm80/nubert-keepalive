# AGENTS.md — Nubert USB Keepalive (Arch Linux)

## Mission
Implement a small, reliable, user-level keepalive for Nubert nuBoxx A-125 speakers connected to this Linux PC via USB. The goal is to prevent unwanted automatic standby without interrupting music, changing the desktop's default audio device, or altering global volume. Work on the actual PC: inspect its current state before choosing an implementation.

## System assumptions (verify, do not blindly assume)
- Arch Linux, KDE Plasma, PipeWire and WirePlumber.
- Nubert speakers connected over USB.
- User-level systemd services available.
- The precise Nubert model and its standby behavior must be verified; do not assume a silent USB stream resets its standby timer.

## Constraints
1. Never change master/device/application volume or the default output.
2. Never stop, restart, or reconfigure PipeWire, WirePlumber, or active playback merely to implement this.
3. Do not write to system-wide configuration unless necessary and explicitly approved.
4. Do not install dependencies unless necessary; prefer existing `pw-play`, `pactl`, `wpctl`, Python 3 and systemd tools.
5. No audible click, beep or tone during normal playback. A brief low-level signal is only a fallback after explicit testing and user approval.
6. Do not send audio to other devices (headphones, HDMI, Bluetooth); identify Nubert by a stable PipeWire sink/node identifier.
7. Do not automatically enable the timer before validating the device target and basic playback behavior.
8. All changes must be reversible with a documented uninstall procedure.

## Phase 1 — Inspect
Run and interpret the appropriate commands, allowing for missing utilities:
```bash
pactl info
pactl list short sinks
wpctl status
pw-play --help
systemctl --user status pipewire wireplumber --no-pager
```
Identify the Nubert sink and its `node.name` (e.g. inspect `pactl list sinks` or `pw-dump` if needed). Confirm the sink actually refers to the USB speakers. Check whether they are already suspended by PipeWire and distinguish PipeWire's node state from the speakers' hardware standby state. Ask the user to confirm ambiguous hardware mappings; never guess a sink ID.

## Phase 2 — Choose and validate the method
**Preferred trial:** test whether continuous zero-valued PCM routed exclusively to the Nubert sink prevents hardware standby. Keep it a separate stream that can be mixed with normal audio. Avoid changing stream routing for other apps. Generate silence with a tiny Python 3 producer or a pre-generated PCM/WAV file played in a loop; ensure cancellation and cleanup are clean. Verify actual PipeWire routing and resource usage.

**Important:** Digital silence may not count as activity to Nubert's hardware standby detector. Neither an open stream nor a PipeWire sink marked active proves that hardware standby has been prevented. Verify empirically after a period longer than the observed idle timeout.

If silence does not work, test a very quiet, smoothly faded short audio signal (e.g. 0.5–1 s every 8 minutes, beginning around -60 dBFS) **only with the user's approval**. Adjust only as needed to reliably trigger the detector; keep below audible levels where possible. If a reliably detected signal is audible or interferes with use, stop and report that a nonintrusive software workaround was not demonstrated. Do not claim that -45 or -60 dBFS must work: the detector threshold is unknown.

## Phase 3 — Implement
Once one method is proven:
- Create one simple script in `~/.local/bin/nubert-keepalive.sh` (or a compact Python script if streaming requires it).
- Resolve the Nubert target at startup using a verified stable identifier; fail safely with clear journal output if absent. Never silently fall back to the default sink.
- If implementing continuous silence, use a persistent `systemd --user` service with clean process termination and reasonable restart policy; do **not** create an unnecessary timer.
- If implementing periodic signals, use a `Type=oneshot` service and a user timer with an interval safely below the observed standby threshold; do not play sounds during active music if it can be avoided reliably.
- Keep files under `~/.local/bin`, `~/.config/systemd/user`, optionally `~/.local/share/nubert`. Avoid external dependencies and redundant scripts.
- Validate scripts with `bash -n` (when shell), relevant unit checks (`systemd-analyze --user verify` if supported), and a manual dry run before enabling.
- Use `systemctl --user daemon-reload` and enable/start **only after** checks pass.

## Phase 4 — Test
1. Confirm audio continues normally while the keepalive runs and other sound sources can still play.
2. Test with normal music playing and with desktop idle (without any music).
3. Wait longer than the actual hardware standby interval (for example, 20–30 minutes if the device typically sleeps after 15 minutes); get human confirmation of hardware LED/standby state.
4. Verify it targets only Nubert even if the default audio sink changes.
5. Unplug Nubert; verify graceful failure or idle behavior without playing on another output. Reconnect and retest.
6. Check `systemctl --user status ...`, `journalctl --user -u ...`, CPU/memory consumption, and clean stop/start.
7. Validate that normal audio is not paused, ducked, muted or rerouted.

## Deliverables
- Working script and applicable `systemd --user` unit(s).
- Short `README.md` with installation, test, status, logs, disable, and uninstall commands.
- Clear summary of identified hardware, method chosen, tests actually run, and any unverified assumptions.
- Do not report success solely because a software process is running; hardware standby must be checked.

## Definition of done
The USB Nubert remains awake past its usual idle interval; ongoing music is unaffected; no audible keepalive artifact is present; no settings affecting other playback devices are changed; disabling/uninstalling restores the prior state. If these conditions cannot be demonstrated, report the limitation rather than declaring success.
