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


class BoardHealthTests(unittest.TestCase):
    def test_decodes_build_and_network_headers(self):
        self.assertEqual(firmware_update.decode_build("Dec 12 2026 22:40:01"), "Dec 12 2026 22:40:01")
        self.assertEqual(firmware_update.decode_build("Dec  2 2026 09:05:00"), "Dec 2 2026 09:05:00")
        self.assertIsNone(firmware_update.decode_build("<script>"))
        self.assertEqual(firmware_update.decode_net("120,2,3600,118"),
                         {"polls": 120, "handshakes": 2, "uptime": 3600, "heapKb": 118})
        self.assertIsNone(firmware_update.decode_net("1,2,3"))
        self.assertIsNone(firmware_update.decode_net(None))


class UntitledChatTests(unittest.TestCase):
    def test_labels_untitled_chats_with_their_start_time(self):
        import bridge
        import time
        at = time.mktime((2026, 12, 12, 15, 4, 0, 0, 0, -1))
        self.assertEqual(bridge.untitled(at), "새 채팅 · 12/12 15:04")
        self.assertEqual(bridge.untitled(at * 1000), "새 채팅 · 12/12 15:04")
        self.assertEqual(bridge.untitled(None), "새 채팅")
        self.assertEqual(bridge.untitled(0), "새 채팅")

    def test_local_chats_fill_missing_titles(self):
        import bridge
        import sqlite3
        import time
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            db = sqlite3.connect(root / "state_1.sqlite")
            db.execute("CREATE TABLE threads (id TEXT, title TEXT, archived INT, source TEXT, updated_at INT, created_at INT)")
            now = int(time.time())
            db.executemany("INSERT INTO threads VALUES (?,?,?,?,?,?)", [
                ("a", "Named", 0, "cli", now, now - 10), ("b", "", 0, "cli", now - 5, now - 20)])
            db.commit()
            db.close()
            chats = dict(bridge.local_chats(root, include_titles=True))
            self.assertEqual(chats[bridge.identifier("a")], "Named")
            self.assertTrue(chats[bridge.identifier("b")].startswith("새 채팅 · "))


class FirmwareUploadTests(unittest.TestCase):
    def setUp(self):
        import threading
        import remote
        self.directory = tempfile.TemporaryDirectory()
        state_dir = Path(self.directory.name)
        self.state = remote.State(state_dir, state_dir / "codex", False)
        self.server = remote.Server(0, remote.Admin, self.state)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.origin = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.directory.cleanup()

    def post(self, path, body, content_type="application/octet-stream", origin=None):
        import http.client
        import json
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        connection.request("POST", path, body=body, headers={
            "Content-Type": content_type, "Origin": origin or self.origin,
            "Host": f"127.0.0.1:{self.server.server_port}"})
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, json.loads(data or b"{}")

    def test_upload_stages_and_clear_removes(self):
        status, data = self.post("/api/firmware/square", image())
        self.assertEqual(status, 200)
        self.assertEqual(data["firmware"]["staged"], hashlib.md5(image()).hexdigest()[:8])
        self.assertIsNotNone(firmware_update.staged(self.state.state_dir, "square"))
        status, _ = self.post("/api/firmware-clear/square", b"{}", "application/json")
        self.assertEqual(status, 200)
        self.assertIsNone(firmware_update.staged(self.state.state_dir, "square"))

    def test_upload_rejects_wrong_model_type_and_origin(self):
        self.assertEqual(self.post("/api/firmware/round", image())[0], 400)
        self.assertEqual(self.post("/api/firmware/square", image(), "application/json")[0], 400)
        self.assertEqual(self.post("/api/firmware/square", image(), origin="https://evil.example")[0], 403)
        self.assertIsNone(firmware_update.staged(self.state.state_dir, "square"))
