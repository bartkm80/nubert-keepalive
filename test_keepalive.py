"""Offline routing guards; does not connect to audio or prove hardware behavior."""
import copy
import contextlib
import importlib.util
import io
import json
import struct
import subprocess
from pathlib import Path
import unittest
import wave
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "keepalive", Path(__file__).with_name("nubert-keepalive.py"))
keepalive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(keepalive)


class RoutingSafety(unittest.TestCase):
    def test_session_deadlines(self):
        state, action = keepalive.schedule_step(None, "1", 100, 0)
        self.assertEqual(action, "armed")
        self.assertEqual(state[2], 130)
        state, action = keepalive.schedule_step(state, "1", 129, 0)
        self.assertEqual(action, "wait")
        state, action = keepalive.schedule_step(state, "1", 130, 0)
        self.assertEqual(action, "play")
        self.assertEqual(state[2], 970)
        state, action = keepalive.schedule_step(state, "1", 969, 0)
        self.assertEqual(action, "wait")
        state, action = keepalive.schedule_step(state, None, 970, 0)
        self.assertEqual((state, action), (None, "inactive"))
        state, action = keepalive.schedule_step(state, "1", 980, 0)
        self.assertEqual(state[2], 1010)
        # Suspend at the deadline must reset the delay instead of playing.
        state, action = keepalive.schedule_step(state, "1", 1010, 3600)
        self.assertEqual((state[2], action), (1040, "armed"))
        state, action = keepalive.schedule_step(state, "3", 1020, 3600)
        self.assertEqual((state[2], action), (1050, "armed"))

    def test_session_detection(self):
        uid = str(keepalive.os.getuid())
        for remote, locked_hint, screen, expected in (
                ("no", "no", "b false", "1"),
                ("no", "yes", "b false", None),
                ("yes", "no", "b false", None),
                ("no", "no", "b true", None)):
            def run(command, **kwargs):
                if command[1] == "show-user":
                    output = "1 2"
                elif command[1] == "show-session":
                    # loginctl matches each requested property separately; a comma
                    # list is one nonexistent property and returns no values.
                    props = {"User": uid, "Active": "yes", "Remote": remote,
                             "State": "active", "LockedHint": locked_hint,
                             "Class": "user" if command[2] == "1" else "manager"}
                    requested = [arg.split("=", 1)[1] for arg in command[3:]
                                 if arg.startswith("--property=")]
                    output = "\n".join(f"{key}={props[key]}" for key in requested if key in props)
                else:
                    output = screen
                return subprocess.CompletedProcess(command, 0, stdout=output)
            with patch.object(keepalive.subprocess, "run", side_effect=run):
                self.assertEqual(keepalive.active_session(), expected)
        with patch.object(keepalive.subprocess, "run", side_effect=OSError("no bus")):
            with self.assertRaises(OSError):
                keepalive.active_session()
        with patch.object(keepalive.subprocess, "run", side_effect=[
                subprocess.CompletedProcess([], 0, stdout="1"),
                subprocess.CompletedProcess([], 0, stdout="")]):
            with self.assertRaisesRegex(ValueError, "Incomplete session"):
                keepalive.active_session()

    def test_session_check_requires_eligible_session(self):
        for session, expected in ((None, 1), ("1", 0)):
            with patch("sys.argv", ["keepalive", "--target", "verified",
                                    "--watch-session", "--check"]), \
                    patch.object(keepalive, "active_session", return_value=session), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(keepalive.main(), expected)

    def test_session_lock_cancels_player_group(self):
        with patch.object(keepalive, "active_session", side_effect=["1", None]), \
                patch.object(keepalive.subprocess, "Popen") as popen, \
                patch.object(keepalive.os, "killpg") as killpg, \
                contextlib.redirect_stdout(io.StringIO()):
            child = popen.return_value.__enter__.return_value
            child.pid = 123456
            child.poll.return_value = None
            self.assertFalse(keepalive.session_playback("verified", "1"))
            killpg.assert_called_once_with(123456, keepalive.signal.SIGTERM)
            child.wait.assert_called_once_with(timeout=3)
            self.assertTrue(popen.call_args.kwargs["start_new_session"])
            self.assertIn("--keepalive-wav", popen.call_args.args[0])

    def test_wav_keepalive_skips_busy_sink(self):
        with patch("sys.argv", ["keepalive", "--target", "verified", "--keepalive-wav"]), \
                patch.object(keepalive.subprocess, "run") as run, \
                patch.object(keepalive, "resolve", return_value="1234"), \
                patch.object(keepalive, "sink_busy", return_value=True), \
                contextlib.redirect_stdout(io.StringIO()):
            run.return_value.stdout = "[]"
            self.assertEqual(keepalive.main(), 0)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], ["pw-dump"])

    def test_wav_signal_and_command(self):
        with wave.open(io.BytesIO(keepalive.wav_signal()), "rb") as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate(),
                              wav.getnframes()), (2, 4, 48000, 240000))
            frames = list(struct.iter_unpack("<ii", wav.readframes(wav.getnframes())))
        self.assertEqual(frames[0], (0, 0))
        self.assertEqual(frames[-1], (0, 0))
        self.assertTrue(all(left == right for left, right in frames))
        peak = max(abs(left) for left, _ in frames) / 2147483647
        self.assertGreater(peak, 0.00099)
        self.assertLessEqual(peak, 0.001000001)
        command = keepalive.wav_command("verified-usb-sink", "test.wav")
        self.assertIn("--device=verified-usb-sink", command)
        for guard in ("dont-fallback", "dont-reconnect", "dont-move"):
            self.assertIn(f"--property=node.{guard}=true", command)
        self.assertFalse(any(arg.startswith("--volume") for arg in command))

    def test_wav_cli_cleanup_and_dry_run(self):
        for check, fail in ((False, False), (False, True), (False, "interrupt"), (True, False)):
            files = []

            def run(command, **kwargs):
                if command == ["pw-dump"]:
                    return subprocess.CompletedProcess(command, 0, stdout="[]")
                self.assertEqual(command[0], "paplay")
                files.append(Path(command[-1]))
                self.assertTrue(files[-1].is_file())
                if fail == "interrupt":
                    raise KeyboardInterrupt
                if fail:
                    raise subprocess.CalledProcessError(1, command)
                return subprocess.CompletedProcess(command, 0)

            argv = ["keepalive", "--target", "verified", "--test-wav"]
            if check:
                argv.append("--check")
            with patch("sys.argv", argv), \
                    patch.object(keepalive.subprocess, "run", side_effect=run), \
                    patch.object(keepalive, "resolve", return_value="1234"), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(keepalive.main(), 130 if fail == "interrupt" else (1 if fail else 0))
            self.assertEqual(len(files), 0 if check else 1)
            self.assertTrue(all(not path.exists() for path in files))

    def test_firefox_exception_preserves_other_players(self):
        sink = {"id": 52, "type": "PipeWire:Interface:Node",
                "info": {"props": {"node.name": "verified"}}}

        def feed(node_id, binary, state="active"):
            return [{"id": node_id, "type": "PipeWire:Interface:Node", "info": {
                "props": {"application.process.binary": binary, "application.name": "Firefox"}}},
                {"type": "PipeWire:Interface:Link", "info": {
                    "input-node-id": 52, "output-node-id": node_id, "state": state}}]

        firefox = [sink] + feed(65, "firefox")
        self.assertFalse(keepalive.sink_busy(firefox, "verified"))
        for binary in ("spotify", "mpv", "unknown", None):
            with self.subTest(binary=binary):
                self.assertTrue(keepalive.sink_busy(firefox + feed(70, binary), "verified"))
        self.assertFalse(keepalive.sink_busy(firefox + feed(70, "mpv", "paused"), "verified"))

    def test_three_second_cli(self):
        with patch("sys.argv", ["keepalive", "--target", "verified",
                                "--test-signal=-60", "--seconds=3"]), \
                patch.object(keepalive.subprocess, "run") as run, \
                patch.object(keepalive, "resolve", return_value="1234"), \
                contextlib.redirect_stdout(io.StringIO()):
            run.return_value.stdout = "[]"
            self.assertEqual(keepalive.main(), 0)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(len(run.call_args.kwargs["input"]), 3 * 48000 * 8)
        self.assertEqual(run.call_args.kwargs["timeout"], 13)

    def test_scheduled_playback_and_skip(self):
        node = {"id": 52, "type": "PipeWire:Interface:Node",
                "info": {"props": {"node.name": "verified"}}}
        for state, target, check, should_play in (
                ("active", 52, False, False),
                ("negotiating", 52, False, False),
                ("paused", 52, False, True),
                ("active", 99, False, True),
                ("paused", 52, True, False)):
            objects = [node, {"type": "PipeWire:Interface:Link", "info": {
                "input-node-id": target, "state": state}}]
            calls = []

            def run(command, **kwargs):
                calls.append(command)
                if command == ["pw-dump"]:
                    return subprocess.CompletedProcess(command, 0, stdout=json.dumps(objects))
                frames = list(struct.iter_unpack("=ff", kwargs["input"]))
                self.assertEqual(len(frames), 240000)
                self.assertLessEqual(max(abs(left) for left, _ in frames), 0.001000001)
                self.assertEqual(command[command.index("--target") + 1], "1234")
                return subprocess.CompletedProcess(command, 0)

            argv = ["keepalive", "--target", "verified", "--keepalive"]
            if check:
                argv.append("--check")
            with patch("sys.argv", argv), \
                    patch.object(keepalive.subprocess, "run", side_effect=run), \
                    patch.object(keepalive, "resolve", return_value="1234"), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(keepalive.main(), 0)
            self.assertEqual(len(calls), 2 if should_play else 1)

    def test_sequence_timing_and_failure(self):
        for fail in (False, True):
            events = []

            def run(command, **kwargs):
                if command == ["pw-dump"]:
                    events.append("resolve")
                    return subprocess.CompletedProcess(command, 0, stdout="[]")
                events.append(("play", len(kwargs["input"]) // (48000 * 8)))
                peak = max(abs(left) for left, _ in struct.iter_unpack("=ff", kwargs["input"]))
                self.assertLessEqual(peak, 0.001000001)
                self.assertGreater(peak, 0.00099)
                if fail:
                    raise subprocess.CalledProcessError(1, command)
                return subprocess.CompletedProcess(command, 0)

            with patch("sys.argv", ["keepalive", "--target", "verified", "--test-sequence"]), \
                    patch.object(keepalive.subprocess, "run", side_effect=run), \
                    patch.object(keepalive, "resolve", return_value="1234"), \
                    patch.object(keepalive.time, "sleep", side_effect=lambda n: events.append(("gap", n))), \
                    contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(keepalive.main(), 1 if fail else 0)
            expected = ["resolve", ("play", 2)]
            if not fail:
                expected += [("gap", 30), "resolve", ("play", 3),
                             ("gap", 30), "resolve", ("play", 4)]
            self.assertEqual(events, expected)

    def test_single_faded_signal(self):
        for dbfs, seconds in ((-60, 1), (-60, 2), (-60, 3), (-60, 4), (-60, 5),
                              (-50, 1), (-50, 5), (-50, 10), (-50, 15)):
            amplitude = 10 ** (dbfs / 20)
            frames = list(struct.iter_unpack("=ff", keepalive.test_signal(dbfs, seconds)))
            self.assertEqual(len(frames), 48000 * seconds)
            self.assertEqual(frames[0], (0.0, 0.0))
            self.assertEqual(frames[-1], (0.0, 0.0))
            self.assertTrue(all(left == right for left, right in frames))
            self.assertLessEqual(max(abs(left) for left, _ in frames), amplitude * 1.000001)
            self.assertGreater(max(abs(left) for left, _ in frames), amplitude * 0.99)
            self.assertLess(max(abs(left) for left, _ in frames[:480]), amplitude * 0.025)
        with self.assertRaises(ValueError):
            keepalive.test_signal(-40)
        command = keepalive.playback_command("1234", signal=True)
        self.assertEqual(command[-1], "-")
        self.assertEqual(command[command.index("--format") + 1], "f32")

    def test_resolution_and_rejections(self):
        node = {"id": 10, "type": "PipeWire:Interface:Node", "info": {"props": {
            "node.name": "verified-usb-sink", "media.class": "Audio/Sink",
            "device.id": 5, "object.serial": 1234}}}
        device = {"id": 5, "type": "PipeWire:Interface:Device", "info": {"props": {
            "device.bus": "usb", "device.vendor.id": "0x2fc6",
            "device.product.id": "0xf801"}}}
        objects = [node, device]
        self.assertEqual(keepalive.resolve(objects, "verified-usb-sink"), "1234")
        bad = [[], [node], objects + [node], objects + [device]]
        for index, key, value in [(0, "media.class", "Audio/Source"),
                                  (0, "object.serial", 0),
                                  (0, "device.id", 999),
                                  (1, "device.bus", "pci"),
                                  (1, "device.vendor.id", "0x1234"),
                                  (1, "device.product.id", "0x0001")]:
            changed = copy.deepcopy(objects)
            changed[index]["info"]["props"][key] = value
            bad.append(changed)
        for snapshot in bad:
            with self.subTest(snapshot=snapshot), self.assertRaises(ValueError):
                keepalive.resolve(snapshot, "verified-usb-sink")
        with self.assertRaises(ValueError):
            keepalive.resolve(objects, "unverified-name")
        command = keepalive.playback_command("1234")
        self.assertEqual(command[command.index("--target") + 1], "1234")
        self.assertEqual(command[-1], "/dev/zero")
        properties = command[command.index("--properties") + 1]
        for guard in ("dont-fallback", "dont-reconnect", "dont-move"):
            self.assertIn(f"node.{guard} = true", properties)
        for guard in ("restore-props", "restore-target"):
            self.assertIn(f"state.{guard} = false", properties)
        self.assertNotIn("--volume", command)


if __name__ == "__main__":
    unittest.main()
