import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import saves


class Backup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name)
        self.base = self.top / "backups"
        self.user, self.cloud = self.top / "user", self.top / "cloud"
        self.game = saves.Game("42", 'A/B: "Game"', {"prefix/users/steamuser": self.user, "cloud": self.cloud})
        self.put(self.user / "Saved Games/G/slot1.sav", "one")
        self.put(self.cloud / "c.sav", "cloud")
        self.put(self.user / "AppData/Local/dxvk/x.dxvk.bin", "junk")
        self.put(self.user / "AppData/Local/Temp/t", "junk")
        self.put(self.user / "My Documents BACKUP/old.sav", "junk")

    @staticmethod
    def put(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def test_round_trip(self):
        slot = self.user / "Saved Games/G/slot1.sav"
        os.utime(slot, (1e9 + 0.5, 1e9 + 0.5))
        first = saves.back_up(self.base, self.game)
        self.assertEqual(first.parent.name, "A-B- -Game- (42)")
        with zipfile.ZipFile(first) as z:
            self.assertEqual(set(z.namelist()), {
                "prefix/users/steamuser/Saved Games/G/slot1.sav", "cloud/c.sav", saves.MANIFEST})
        self.put(slot, "two")
        self.put(self.user / "Saved Games/G/slot2.sav", "new")
        (self.cloud / "c.sav").unlink()

        safety = saves.restore(self.base, self.game, first)
        self.assertEqual(slot.read_text(), "one")
        self.assertEqual(slot.stat().st_mtime, 1e9 + 0.5)
        self.assertEqual((self.cloud / "c.sav").read_text(), "cloud")
        self.assertFalse((self.user / "Saved Games/G/slot2.sav").exists())
        self.assertTrue((self.user / "My Documents BACKUP/old.sav").exists())  # junk is left alone

        with mock.patch.object(saves, "back_up", return_value=None):
            saves.restore(self.base, self.game, safety)
        self.assertEqual(slot.read_text(), "two")
        self.assertEqual((self.user / "Saved Games/G/slot2.sav").read_text(), "new")
        self.assertEqual(list(self.base.rglob("*.part")), [])

    def test_no_saves(self):
        self.assertIsNone(saves.back_up(self.base, saves.Game("1", "x", {"cloud": self.top / "no"})))
        self.assertFalse(self.base.exists())

    def test_running_game_is_refused(self):
        with mock.patch.object(saves, "running", return_value=True):
            with self.assertRaises(saves.BackupError):
                saves.back_up(self.base, self.game)

    def make(self, name, appid="42"):
        path = self.top / "evil.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("cloud/c.sav", "changed")
            z.writestr(name, "x")
            z.writestr(saves.MANIFEST, json.dumps({"appid": appid, "modified": {}}))
        return path

    def test_unsafe_backups_change_nothing(self):
        (self.cloud / "link").symlink_to(self.top)
        cases = [("cloud/../../evil", "42"), ("/etc/x", "42"), ("other/x", "42"),
                 ("cloud/link/evil", "42"), ("cloud/ok", "43")]
        for name, appid in cases:
            with self.assertRaises(saves.BackupError, msg=name):
                saves.restore(self.base, self.game, self.make(name, appid))
            self.assertEqual((self.cloud / "c.sav").read_text(), "cloud")
        self.assertFalse((self.top / "evil").exists())

    def test_damaged_backup_changes_nothing(self):
        path = saves.back_up(self.base, self.game)
        data = bytearray(path.read_bytes())
        at = data.index(b"cloud/c.sav") + len("cloud/c.sav")
        data[at] ^= 0xFF
        path.write_bytes(data)
        self.put(self.cloud / "c.sav", "now")
        with self.assertRaises((saves.BackupError, zipfile.BadZipFile, Exception)):
            saves.restore(self.base, self.game, path)
        self.assertEqual((self.cloud / "c.sav").read_text(), "now")


if __name__ == "__main__":
    unittest.main()
