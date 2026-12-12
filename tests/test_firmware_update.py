import base64
import hashlib
import tempfile
import unittest
from pathlib import Path

import custom_art
import firmware_update


def image(model=b"square", size=300 * 1024):
    body = b"\xe9" + b"\x00" * 64 + firmware_update.MARKER + model + b"\x00"
    return body + b"\x55" * (size - len(body))


class FirmwareUpdateTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.directory.name)
        self.source = self.state_dir / "build.bin"

    def tearDown(self):
        self.directory.cleanup()

    def test_stages_an_image_for_the_matching_model(self):
        self.source.write_bytes(image())
        info = firmware_update.stage(self.state_dir, "square", self.source)
        self.assertEqual(info, {"md5": hashlib.md5(image()).hexdigest(), "size": 300 * 1024})
        self.assertEqual(firmware_update.staged(self.state_dir, "square"), info)
        self.assertIsNone(firmware_update.staged(self.state_dir, "round"))

    def test_rejects_other_models_and_non_images(self):
        for board, data in (("round", image()), ("square", image(b"round")), ("square", b"\x00" + image()[1:]),
                            ("square", image()[:1000]), ("square", image(size=0x300001)),
                            ("square", image().replace(firmware_update.MARKER, b"x" * 18))):
            self.source.write_bytes(data)
            with self.assertRaises(ValueError):
                firmware_update.stage(self.state_dir, board, self.source)
        self.assertIsNone(firmware_update.staged(self.state_dir, "square"))

    def test_offers_only_to_boards_that_report_a_different_image(self):
        self.source.write_bytes(image())
        info = firmware_update.stage(self.state_dir, "square", self.source)
        self.assertEqual(firmware_update.offer(self.state_dir, "square", "-"), f'{info["md5"]},{info["size"]}')
        self.assertIsNotNone(firmware_update.offer(self.state_dir, "square", "0" * 32))
        self.assertIsNone(firmware_update.offer(self.state_dir, "square", info["md5"]))
        self.assertIsNone(firmware_update.offer(self.state_dir, "square", None))  # Older firmware.
        self.assertIsNone(firmware_update.offer(self.state_dir, "round", "-"))
        firmware_update.clear(self.state_dir, "square")
        self.assertIsNone(firmware_update.offer(self.state_dir, "square", "-"))

    def test_status_reports_progress_and_restart_reason(self):
        self.source.write_bytes(image())
        info = firmware_update.stage(self.state_dir, "square", self.source)
        waiting = firmware_update.status(self.state_dir, "square", {})
        self.assertEqual((waiting["staged"], waiting["supported"], waiting["installed"], waiting["restart"]),
                         (info["md5"][:8], False, False, None))
        done = firmware_update.status(self.state_dir, "square", {"firmware": info["md5"], "link": {"reset": 4}})
        self.assertEqual((done["supported"], done["installed"], done["restart"]), (True, True, "crash"))


class PortraitUndoTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.directory.name)
        self.first = base64.b64encode(b"\x01" * custom_art.PIXEL_BYTES).decode()
        self.second = base64.b64encode(b"\x02" * custom_art.PIXEL_BYTES).decode()

    def tearDown(self):
        self.directory.cleanup()

    def save(self, **request):
        return custom_art.save(self.state_dir, "square", {"name": "rodi", **request})

    def test_undo_swaps_with_the_previous_image(self):
        with self.assertRaises(ValueError):
            self.save(undo=True)
        self.save(pixels=self.first)
        self.save(pixels=self.second)
        self.assertEqual(self.save(undo=True)["rodi"], self.first)
        self.assertEqual(self.save(undo=True)["rodi"], self.second)

    def test_undo_restores_the_built_in_image_and_a_reset(self):
        self.save(pixels=self.first)
        self.assertNotIn("rodi", self.save(undo=True))
        self.assertEqual(self.save(undo=True)["rodi"], self.first)
        self.save(pixels=None)
        self.assertEqual(self.save(undo=True)["rodi"], self.first)

    def test_saving_the_same_image_keeps_history(self):
        self.save(pixels=self.first)
        self.save(pixels=self.second)
        self.save(pixels=self.second)
        self.assertEqual(custom_art.history(self.state_dir, "square"), {"rodi": self.first})
        self.assertEqual(custom_art.history(self.state_dir, "round"), {})


if __name__ == "__main__":
    unittest.main()
