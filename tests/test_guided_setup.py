import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import guided_setup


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
        image = b"\xff" * 0x20000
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


if __name__ == "__main__":
    unittest.main()
