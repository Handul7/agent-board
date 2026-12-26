import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import firmware_update
import guided_setup
import install
import remote_setup
import terminal


def released():
    """A bootloader, saved settings and an application, laid out like the released file."""
    image = bytearray(b"\xff" * 0x20000)
    image[0] = image[0x10000] = 0xE9
    image[0x10020:0x10024] = firmware_update.APP_DESCRIPTION
    return bytes(image)


class GuidedSetupTests(unittest.TestCase):
    def test_model_comes_from_the_flash_size(self):
        text = "Chip is ESP32-S3 (QFN56)\nDetected flash size: {}\n"
        self.assertEqual(guided_setup.detect_board(text.format("16MB")), "square")
        self.assertEqual(guided_setup.detect_board(text.format("32MB")), "round")
        self.assertIsNone(guided_setup.detect_board(text.format("8MB")))
        self.assertIsNone(guided_setup.detect_board("Chip is ESP32\nDetected flash size: 16MB"))

    def test_flashing_leaves_saved_settings_alone(self):
        image = bytes(range(256)) * 512
        (first, head), (second, rest) = guided_setup.parts(image)
        self.assertEqual((first, len(head), second), (0, 0x9000, 0xE000))
        self.assertEqual(head + image[0x9000:0xE000] + rest, image)

    def test_a_damaged_download_is_refused(self):
        image = released()
        files = {"agent-board-square.bin": image, "SHA256SUMS": b"0" * 64 + b"  agent-board-square.bin\n"}
        with mock.patch.object(guided_setup, "download", files.get), \
                mock.patch.object(guided_setup.firmware_update, "check") as check:
            with self.assertRaises(RuntimeError):
                guided_setup.firmware("square")
            check.assert_not_called()
            files["SHA256SUMS"] = hashlib.sha256(image).hexdigest().encode() + b"  agent-board-square.bin\n"
            self.assertEqual(guided_setup.firmware("square"), image)
            check.assert_called_once_with("square", image[0x10000:])

    def test_agents_are_connected_only_after_a_yes(self):
        with tempfile.TemporaryDirectory() as folder:
            source = mock.Mock(product="Claude Code", settings=Path(folder) / "settings.json")
            source.registered.return_value = 0
            connect = mock.Mock()
            with mock.patch.object(guided_setup.agent_sources, "HOOK_SOURCES", (source,)):
                for answer in ("n", EOFError):
                    with mock.patch("builtins.input", side_effect=[answer]):
                        guided_setup.connect_agents(connect)
                connect.assert_not_called()
                with mock.patch("builtins.input", return_value=""):
                    guided_setup.connect_agents(connect)
            connect.assert_called_once_with(source)

    def test_a_declined_board_is_not_written_and_its_bridge_resumes(self):
        probe = mock.Mock(stdout="ESP32-S3\nDetected flash size: 16MB")
        with mock.patch.multiple(guided_setup, tools_python=mock.DEFAULT, find_port=mock.DEFAULT, flash=mock.DEFAULT,
                                 release_port=mock.Mock(return_value=["bridge"]), resume=mock.DEFAULT,
                                 ask=mock.Mock(return_value=False)) as mocks, \
                mock.patch.object(guided_setup.subprocess, "run", return_value=probe):
            self.assertFalse(guided_setup.setup_board())
            mocks["flash"].assert_not_called()
            mocks["resume"].assert_called_once_with(["bridge"])

    def test_a_released_image_loses_its_bootloader_before_wifi_delivery(self):
        image = released()
        self.assertEqual(firmware_update.application(image), image[0x10000:])
        self.assertEqual(firmware_update.application(image[0x10000:]), image[0x10000:])

    def test_only_wifi_boards_with_other_firmware_are_offered_the_release(self):
        image = released()
        current = {"md5": hashlib.md5(image[0x10000:]).hexdigest()}
        wifi = {"lastMethod": "wifi", "firmware": {"supported": True}}
        for boards, staged, offered in (({"round": wifi}, None, 1), ({"round": wifi}, current, 0),
                                        ({"round": {**wifi, "lastMethod": "usb"}}, None, 0),
                                        ({"round": {"lastMethod": "wifi", "firmware": {"supported": False}}}, None, 0)):
            with mock.patch.multiple(guided_setup, console_status=mock.Mock(return_value={"boards": boards}),
                                     firmware=mock.Mock(return_value=image), ask=mock.Mock(return_value=True),
                                     stage_latest=mock.DEFAULT, say=mock.DEFAULT) as mocks, \
                    mock.patch.object(guided_setup.firmware_update, "staged", return_value=staged):
                guided_setup.update_wifi_boards()
                self.assertEqual(mocks["stage_latest"].call_count, offered)

    def test_a_board_problem_does_not_hide_the_installed_dashboard(self):
        with mock.patch.multiple(guided_setup, setup_board=mock.Mock(side_effect=RuntimeError("no release")),
                                 connect_agents=mock.DEFAULT, say=mock.DEFAULT) as mocks, \
                mock.patch.object(guided_setup.subprocess, "run") as run, mock.patch("sys.stderr"):
            guided_setup.start(mock.Mock(), mock.Mock())
        run.assert_called_once_with(["/usr/bin/open", "http://127.0.0.1:8787/"], check=False)
        self.assertIn("8787", mocks["say"].call_args[0][1])


class TerminalTests(unittest.TestCase):
    def test_shared_errors_are_shown_in_english(self):
        with mock.patch.object(terminal, "korean", return_value=False):
            self.assertRegex(terminal.explain(ValueError("보드 모델을 확인해 주세요.")), r"^[ -~]+$")
            self.assertEqual(terminal.explain(ValueError("something else")), "something else")

    def test_enter_takes_the_default_and_no_terminal_means_no(self):
        for answer, default, expected in (("", True, True), ("", False, False), ("y", False, True), ("n", True, False)):
            with mock.patch("builtins.input", return_value=answer):
                self.assertEqual(terminal.ask("?", "?", default), expected)
        with mock.patch("builtins.input", side_effect=EOFError):
            self.assertFalse(terminal.ask("?", "?"))

    def test_a_problem_is_one_message_without_a_traceback(self):
        with self.assertRaises(SystemExit) as caught:
            terminal.run(mock.Mock(side_effect=RuntimeError("Connect a board.")))
        self.assertEqual(caught.exception.code, "Connect a board.")


class UninstallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.app = self.home / "app"
        self.state = self.app / "state"
        self.state.mkdir(parents=True)
        (self.app / "dashboard").mkdir()
        (self.app / "remote.py").write_text("")
        (self.app / "someone.txt").write_text("keep")
        self.hooks = self.home / "hooks.json"
        self.run = mock.Mock()
        for patch in (mock.patch.multiple(install, INSTALL_DIR=self.app, STATE_DIR=self.state,
                                          config_path=lambda: self.hooks),
                      mock.patch.object(remote_setup, "CONFIG", self.state / "remote.json"),
                      mock.patch.object(remote_setup.Path, "home", return_value=self.home),
                      mock.patch.object(remote_setup.agent_sources, "HOOK_SOURCES", ()),
                      mock.patch.object(remote_setup.subprocess, "run", self.run),
                      mock.patch.object(remote_setup, "say")):
            patch.start()
            self.addCleanup(patch.stop)
        mine = {"type": "command", "command": f"python3 '{self.app / 'bridge.py'}' --state-dir x hook"}
        self.other = {"type": "command", "command": "python3 /elsewhere/bridge.py hook"}
        self.hooks.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [mine, self.other]}],
                                                    "SessionStart": [{"hooks": [mine]}]}, "extra": 1}))

    def test_removes_only_its_own_files_and_hooks(self):
        with mock.patch.object(terminal, "ask", return_value=True):
            remote_setup.uninstall()
        self.assertEqual(json.loads(self.hooks.read_text()), {"hooks": {"Stop": [{"hooks": [self.other]}]}, "extra": 1})
        self.assertEqual({path.name for path in self.app.iterdir()}, {"state", "someone.txt"})
        self.assertEqual(self.run.call_count, 3)
        with mock.patch.object(terminal, "ask", return_value=True):
            remote_setup.uninstall(everything=True)
        self.assertFalse(self.state.exists())

    def test_nothing_changes_without_a_yes(self):
        before = self.hooks.read_text()
        with mock.patch.object(terminal, "ask", return_value=False):
            remote_setup.uninstall(everything=True)
        self.assertEqual(self.hooks.read_text(), before)
        self.assertTrue(self.state.exists())
        self.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
