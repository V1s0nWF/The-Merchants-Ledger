"""The app's window messages: late answers for an older copy are dropped, the current one is shown and remembered."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["POE2_APPRAISER_HOME"] = tempfile.mkdtemp(prefix="poe2-appraiser-tests-")   # never the player's data
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import poe2_appraiser  # noqa: E402


class FakePopup:
    def __init__(self):
        self.shown = []

    def show_result(self, result, *callbacks):
        self.shown.append(result["item"]["name"])


def result(name):
    return {"item": {"name": name, "base": "b", "rarity": "Rare"}, "money": "1 ex", "verdict": ("vendor", "x"),
            "link": "L"}


class Messages(unittest.TestCase):
    def test_late_answers_are_dropped_and_shown_ones_remembered(self):
        app = poe2_appraiser.App()
        app.popup = FakePopup()
        app.current = ("text of B", {})
        self.assertTrue(app.handle("result", ("text of A", None, result("A"))))    # A was copied first: too late
        self.assertTrue(app.handle("result", ("text of B", None, result("B"))))
        self.assertEqual(app.popup.shown, ["B"])
        self.assertEqual([e["name"] for e in app.recent], ["B"])
        for name in "CDEFGHIJK":
            app.current = ("text of " + name, {})
            app.handle("result", ("text of " + name, None, result(name)))
        self.assertEqual(len(app.recent), 8)                                    # the newest eight
        self.assertEqual(app.recent[0]["name"], "K")


    def test_an_older_search_for_the_same_item_is_dropped(self):
        app = poe2_appraiser.App()
        app.popup = FakePopup()
        app.current = ("text", {})
        app.chosen_now = {1, 2}                                          # the player has since ticked a second mod
        app.handle("result", ("text", {1}, result("old ticks")))
        app.pending = "waiting"                                          # and a tick's search is still waiting
        app.handle("result", ("text", {1, 2}, result("waiting")))
        app.pending = None
        app.handle("result", ("text", {1, 2}, result("current")))
        self.assertEqual(app.popup.shown, ["current"])

    def test_start_with_windows_command(self):
        from appraiser import winapi
        self.assertEqual(winapi.autostart_command(True, "C:/Apps/PoE2 Appraiser.exe", "x"),
                         '"C:/Apps/PoE2 Appraiser.exe"')
        cmd = winapi.autostart_command(False, "C:/Python/python.exe", "C:/src/poe2_appraiser.py")
        self.assertTrue(cmd.endswith('pythonw.exe" "C:/src/poe2_appraiser.py"'), cmd)


if __name__ == "__main__":
    unittest.main()
