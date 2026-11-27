#!/usr/bin/env python3
"""Nubert USB keepalive and trials, restricted to a verified PipeWire sink."""
import argparse
import io
import json
import math
import os
import shlex
import signal
import subprocess
import struct
import sys
import tempfile
import time
import wave
from pathlib import Path


def active_session():
    """Return one active local, unlocked Plasma session, or None; errors fail closed."""
    def read(command):
        return subprocess.run(command, check=True, capture_output=True,
                              text=True, timeout=3).stdout.strip()

    sessions = read(["loginctl", "show-user", str(os.getuid()),
                     "--property=Sessions", "--value"]).split()
    eligible = []
    for session in sessions:
        required = ("User", "Active", "Remote", "State", "Class", "LockedHint")
        output = read(["loginctl", "show-session", session] +
                      [f"--property={name}" for name in required])
        props = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
        missing = set(required) - props.keys()
        if missing:
            raise ValueError(f"Incomplete session {session} response; missing: {', '.join(sorted(missing))}")
        if (props.get("User") == str(os.getuid()) and props.get("Active") == "yes"
                and props.get("Remote") == "no" and props.get("State") == "active"
                and props.get("Class") == "user" and props.get("LockedHint") == "no"):
            eligible.append(session)
    if len(eligible) != 1:
        return None
    # Plasma may run inside a tty login; don't require Type=wayland/x11.
    locked = read(["busctl", "--user", "--auto-start=no", "--timeout=3s", "call",
                   "org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
                   "org.freedesktop.ScreenSaver", "GetActive"])
    if locked == "b true":
        return None
    if locked != "b false":
        raise ValueError("Unrecognized screen-lock response; refusing playback")
    return eligible[0]


def schedule_step(state, session, now, sleep_offset):
    """Monotonic deadlines; boot-minus-monotonic detects suspend without wall time."""
    if session is None:
        return None, "inactive"
    if (state is None or state[0] != session or abs(state[1] - sleep_offset) > 0.5):
        return (session, sleep_offset, now + 30), "armed"
    if now >= state[2]:
        return (session, sleep_offset, now + 14 * 60), "play"
    return state, "wait"


def session_playback(target, session):
    """Watch lock/logout while the short-lived helper owns the audio process."""
    if active_session() != session:
        return False
    sleep_offset = time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()
    command = [sys.executable, str(Path(__file__).resolve()),
               "--target", target, "--keepalive-wav"]
    with subprocess.Popen(command, start_new_session=True) as child:
        try:
            deadline = time.monotonic() + 30
            while child.poll() is None:
                resumed = abs(time.clock_gettime(time.CLOCK_BOOTTIME)
                              - time.monotonic() - sleep_offset) > 0.5
                if resumed or active_session() != session:
                    print("nubert-keepalive: session changed/resumed; cancelling signal", flush=True)
                    return False
                if time.monotonic() >= deadline:
                    raise TimeoutError("Playback helper timed out")
                time.sleep(1)
            return child.returncode == 0
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait()


def watch_session(target):
    state = None
    last_error = None
    last_action = None
    print("nubert-keepalive: session watcher; delay 30s, interval 14min", flush=True)
    while True:
        try:
            session = active_session()
            now = time.monotonic()
            offset = time.clock_gettime(time.CLOCK_BOOTTIME) - now
            state, action = schedule_step(state, session, now, offset)
            last_error = None
            if action == "armed":
                print(f"nubert-keepalive: session {session} ready; waiting 30s", flush=True)
            elif action == "inactive" and last_action != "inactive":
                print("nubert-keepalive: no eligible unlocked local session; no playback", flush=True)
            elif action == "play":
                if not session_playback(target, session):
                    print("nubert-keepalive: signal skipped/failed or cancelled", flush=True)
                    state = None
            last_action = action
            time.sleep(5)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            state = None
            message = str(exc)
            if message != last_error:
                print(f"nubert-keepalive: session check failed; no playback: {message}",
                      file=sys.stderr, flush=True)
            last_error = message
            time.sleep(5)


def resolve(objects, name):
    nodes = [o for o in objects if o.get("type") == "PipeWire:Interface:Node"
             and o.get("info", {}).get("props", {}).get("node.name") == name
             and o["info"]["props"].get("media.class") == "Audio/Sink"]
    if len(nodes) != 1:
        raise ValueError("Verified sink absent or ambiguous; refusing playback")
    props = nodes[0]["info"]["props"]
    devices = [o for o in objects if o.get("type") == "PipeWire:Interface:Device"
               and str(o.get("id")) == str(props.get("device.id"))]
    if len(devices) != 1:
        raise ValueError("Cannot verify sink's USB device; refusing playback")
    device = devices[0]["info"]["props"]
    # IDs observed on this PC in /sys/bus/usb/devices/1-4.4/.
    if (device.get("device.bus") != "usb"
            or int(str(device.get("device.vendor.id", "0")), 0) != 0x2FC6
            or int(str(device.get("device.product.id", "0")), 0) != 0xF801):
        raise ValueError("Sink is not the observed A-125 Pro USB device (2fc6:f801)")
    serial = str(props.get("object.serial", ""))
    if not serial.isdecimal() or int(serial) <= 0:
        raise ValueError("Sink lacks a valid object.serial; refusing playback")
    return serial


def test_signal(dbfs=-60, seconds=1):
    """440 Hz at an approved level and duration, with 100 ms cosine fades."""
    if dbfs not in (-60, -50):
        raise ValueError("Only approved test levels -60 and -50 dBFS are supported")
    if seconds not in (1, 2, 3, 4, 5, 10, 15):
        raise ValueError("Unsupported test duration")
    amplitude = 10 ** (dbfs / 20)
    pcm = bytearray()
    frames = 48000 * seconds
    for i in range(frames):
        edge = min(i, frames - 1 - i, 4800) / 4800
        envelope = (1 - math.cos(math.pi * edge)) / 2
        sample = amplitude * envelope * math.sin(2 * math.pi * 440 * i / 48000)
        pcm.extend(struct.pack("=ff", sample, sample))
    return bytes(pcm)


def playback_command(serial, signal=False):
    return ["pw-play", "--target", serial, "--raw", "--format", "f32" if signal else "s16",
            "--rate", "48000", "--channels", "2", "--channel-map", "FL,FR",
            "--properties", "{ node.name = nubert-keepalive "
            'application.name = "Nubert keepalive" '
            "node.dont-fallback = true node.dont-reconnect = true "
            "node.dont-move = true state.restore-props = false "
            "state.restore-target = false }",
            "-" if signal else "/dev/zero"]


def wav_signal():
    """The approved five-second signal as 32-bit signed PCM WAV."""
    pcm = bytearray()
    for left, right in struct.iter_unpack("=ff", test_signal(-60, 5)):
        pcm.extend(struct.pack("<ii", round(left * 2147483647), round(right * 2147483647)))
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((2, 4, 48000, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return output.getvalue()


def wav_command(name, filename):
    # Pin the local, previously observed PipeWire-Pulse socket, not PULSE_SERVER.
    return ["paplay", f"--server=unix:/run/user/{os.getuid()}/pulse/native",
            f"--device={name}", "--client-name=Nubert WAV trial",
            "--stream-name=Nubert 5s -60dBFS WAV",
            "--property=node.name=nubert-wav-test",
            "--property=node.dont-fallback=true",
            "--property=node.dont-reconnect=true", "--property=node.dont-move=true",
            "--property=state.restore-props=false", "--property=state.restore-target=false",
            str(filename)]


def sink_busy(objects, name):
    """Skip active feeds except Firefox, as explicitly requested by the user."""
    firefox_ids = {str(o["id"]) for o in objects
                   if o.get("type") == "PipeWire:Interface:Node"
                   and o.get("info", {}).get("props", {}).get(
                       "application.process.binary") == "firefox"}
    ids = {str(o["id"]) for o in objects
           if o.get("type") == "PipeWire:Interface:Node"
           and o.get("info", {}).get("props", {}).get("node.name") == name}
    return any(o.get("type") == "PipeWire:Interface:Link"
               and str(o.get("info", {}).get("input-node-id")) in ids
               and str(o.get("info", {}).get("output-node-id")) not in firefox_ids
               and o["info"].get("state") in ("active", "allocating", "negotiating", "init")
               for o in objects)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default=os.environ.get("NUBERT_NODE_NAME"),
                        help="verified stable node.name (or NUBERT_NODE_NAME)")
    parser.add_argument("--check", action="store_true", help="resolve only; no audio")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--test-signal", nargs="?", type=int, choices=(-60, -50),
                        const=-60, metavar="DBFS",
                        help="play one approved faded tone (-60 or -50 dBFS); default -60")
    parser.add_argument("--seconds", type=int, choices=(1, 2, 3, 4, 5, 10, 15),
                        help="duration for --test-signal only (default 1 second)")
    mode.add_argument("--test-sequence", action="store_true",
                      help="play 2, 3, 4 seconds at -60 dBFS, with 30-second gaps, then exit")
    mode.add_argument("--keepalive", action="store_true",
                      help="play 5 seconds at -60 dBFS once; skip active non-Firefox feeds")
    mode.add_argument("--test-wav", action="store_true",
                      help="play one 5-second -60 dBFS WAV through local paplay")
    mode.add_argument("--keepalive-wav", action="store_true",
                      help="play the WAV once, skipping active non-Firefox feeds")
    mode.add_argument("--watch-session", action="store_true",
                      help="delay 30s after login/unlock/resume; check every 14min while unlocked")
    args = parser.parse_args()
    if args.seconds is not None and args.test_signal is None:
        parser.error("--seconds requires --test-signal")
    if not args.target or args.target in {"auto", "0"} or args.target.isdecimal():
        print("nubert-keepalive: set a verified stable node.name; no default allowed",
              file=sys.stderr)
        return 78
    try:
        if args.watch_session:
            if args.check:
                session = active_session()
                print(f"nubert-keepalive: eligible session: {session or 'none'}; no audio")
                return 0 if session is not None else 1
            return watch_session(args.target)
        durations = (2, 3, 4) if args.test_sequence else (args.seconds or 1,)
        if args.keepalive:
            durations = (5,)
        dbfs = -60 if args.test_sequence or args.keepalive else args.test_signal
        for index, seconds in enumerate(durations):
            if index and not args.check:
                print("nubert-keepalive: 30-second silent gap; Ctrl-C stops remaining tests",
                      flush=True)
                time.sleep(30)
            # Re-resolve before every signal, including after an unplug during a gap.
            result = subprocess.run(["pw-dump"], check=True, capture_output=True,
                                    text=True, timeout=10)
            objects = json.loads(result.stdout)
            serial = resolve(objects, args.target)
            if (args.keepalive or args.keepalive_wav) and sink_busy(objects, args.target):
                print("nubert-keepalive: skipping; Nubert has an active or starting non-Firefox stream",
                      flush=True)
                return 0
            if args.test_wav or args.keepalive_wav:
                print(f"nubert-keepalive: verified {args.target}, serial={serial}; WAV trial",
                      flush=True)
                if args.check:
                    print(shlex.join(wav_command(args.target, "generated-5s.wav")))
                    return 0
                with tempfile.TemporaryDirectory(prefix="nubert-wav-") as directory:
                    filename = Path(directory) / "signal.wav"
                    filename.write_bytes(wav_signal())
                    subprocess.run(wav_command(args.target, filename), check=True, timeout=15)
                print("nubert-keepalive: WAV playback completed", flush=True)
                return 0
            command = playback_command(serial, dbfs is not None)
            print(f"nubert-keepalive: {args.target} -> object.serial={serial}", flush=True)
            if dbfs is not None:
                pcm = b"" if args.check else test_signal(dbfs, seconds)
                print(f"nubert-keepalive: test {index + 1}/{len(durations)}: "
                      f"{seconds} seconds, 440 Hz, {dbfs} dBFS peak", flush=True)
            if args.check:
                print(shlex.join(command))
                continue
            if dbfs is not None:
                subprocess.run(command, input=pcm, check=True, timeout=seconds + 10)
                print("nubert-keepalive: signal playback completed", flush=True)
            else:
                # exec leaves one process: systemd stop / Ctrl-C stops pw-play.
                # /dev/zero supplies signed PCM silence; PipeWire paces consumption.
                os.execvp(command[0], command)
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"nubert-keepalive: refusing playback: {exc}", file=sys.stderr)
        if isinstance(exc, subprocess.CalledProcessError) and exc.stderr:
            print(exc.stderr.strip(), file=sys.stderr)
        return 1


if __name__ == "__main__":
    def stop(signum, frame):
        # Let finally blocks remove WAV files and terminate playback children.
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    sys.exit(main())
