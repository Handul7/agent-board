import tempfile
import unittest
from pathlib import Path
from unittest import mock

import bridge
import remote


class BoardViewTests(unittest.TestCase):
    def test_usb_focus_hint_only_applies_to_home(self):
        for reply, expected in [
            ([b"VIEW home"], "home"),
            ([b"FOCUS 1", b"VIEW home"], "focus"),
            ([b"FOCUS 1", b"VIEW alerts"], "alerts"),
            ([b"VIEW unknown"], "agent"),
        ]:
            with self.subTest(reply=reply):
                connection = mock.Mock()
                connection.readline.side_effect = reply
                self.assertEqual(bridge.read_board_view(connection), expected)
                connection.write.assert_called_once_with(b":?")

    def test_wifi_focus_does_not_change_the_legacy_view(self):
        with tempfile.TemporaryDirectory() as directory:
            state = remote.State(Path(directory), Path(directory) / "codex", False)
            state.config = mock.Mock(return_value={"tokens": {"square": "a" * 64}})
            state.packet = mock.Mock(return_value=("revision", b""))
            request = remote.Device.__new__(remote.Device)
            request.server = mock.Mock(state=state)
            request.path = "/v1/board/square"
            request.send = mock.Mock()
            request.headers = {"Authorization": "Bearer " + "a" * 64,
                               "X-Board-Views": "1", "X-Board-View": "home"}
            for view, hint, expected in [("home", "", "home"), ("home", "1", "focus"),
                                         ("agent", "1", "agent"), ("home", "", "home")]:
                request.headers.update({"X-Board-View": view, "X-Board-Focus": hint})
                request.do_GET()
                self.assertEqual(state.heartbeats["square"]["view"], expected)

    def test_offline_preview_cards_are_not_tasks(self):
        with tempfile.TemporaryDirectory() as directory:
            state = remote.State(Path(directory), Path(directory) / "codex", False)
            state.cards = mock.Mock(return_value=([], {}, [], 0, {}))
            state.hub = mock.Mock(return_value={"enabled": False})
            board = state.status()["boards"]["round"]
            self.assertEqual(board["cards"], remote.PREVIEW_CARDS)
            self.assertFalse(board["hasTasks"])
            state.cards.return_value = ([], {}, [{"badge": 7, "state": "WORKING"}], 0, {})
            board = state.status()["boards"]["round"]
            self.assertTrue(board["hasTasks"])
            self.assertEqual(board["cards"][0]["badge"], 7)
