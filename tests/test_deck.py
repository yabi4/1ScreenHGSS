"""Exercise installation without touching a real Steam account or cartridge."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import vdf

from standalone import deck, package
from standalone.storage import Storage


class DeckInstallTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / 'Deck User'
        self.config = self.home / '.local/share/Steam/userdata/1234/config'
        self.config.mkdir(parents=True)
        self.path = self.config / 'shortcuts.vdf'
        self.icon = self.home / 'ball.png'
        self.icon.write_bytes(b'icon')
        self.folder = self.home / 'Games/1ScreenHGSS/HeartGold'
        self.exe = self.folder / package.GAME

        def build(folder, rom):
            folder.mkdir()
            (folder / package.GAME).write_bytes(rom)
            Storage(folder)

        for target, name, replacement in ((package, 'build', build),
                                           (deck, 'check_steam_closed', lambda: None)):
            context = patch.object(target, name, replacement)
            context.start()
            self.addCleanup(context.stop)

    def install(self, data=b'IPKF'):
        return deck.install(self.home, self.path, bytes(12) + data, self.icon)

    def test_profiles_and_first_install(self):
        self.assertEqual(deck.profiles(self.home), {'1234': self.path.resolve()})
        title = self.install()
        entry = vdf.binary_loads(self.path.read_bytes())['shortcuts']['0']
        self.assertEqual(entry['AppName'], title)
        self.assertEqual(entry['Exe'], f'"{self.exe}"')
        self.assertEqual(entry['StartDir'], f'"{self.folder}"')
        self.assertEqual(Path(entry['icon']).read_bytes(), b'icon')
        self.assertLess(entry['appid'], 0)
        s = Storage(self.folder)
        self.assertTrue(s.fullscreen and s.widescreen)
        self.assertEqual(s.resolution, (1280, 800))
        self.install(b'IPGE')
        self.assertEqual(len(vdf.binary_loads(self.path.read_bytes())['shortcuts']), 2)

    def test_backup_preserve_and_update(self):
        other = dict(AppName='Other', Exe='"/other"', appid=-77, tags={'0': 'Favorites'})
        original = vdf.binary_dumps({'shortcuts': {'0': other}})
        self.path.write_bytes(original)
        self.install()
        self.assertEqual((self.config / 'shortcuts.vdf.1screenhgss.bak').read_bytes(), original)
        saved = self.path.read_bytes()
        self.assertEqual(vdf.binary_loads(saved)['shortcuts']['0'], other)
        s = Storage(self.folder)
        s.volume = 25
        s.persist()
        s.flush(bytes(len(s.previous)))
        self.install(b'IPKFupdated')
        self.assertTrue(self.exe.read_bytes().endswith(b'updated'))
        self.assertEqual(self.path.read_bytes(), saved)
        self.assertEqual(Storage(self.folder).previous, bytes(len(s.previous)))
        self.assertEqual(Storage(self.folder).volume, 25)
        with self.assertRaises(FileExistsError):
            self.install(b'IPKE')

    def test_refuse_bad_shortcuts_or_running_steam(self):
        with patch.object(deck, 'check_steam_closed', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.install()
        self.path.write_bytes(b'bad')
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(self.path.read_bytes(), b'bad')
        self.assertFalse(self.folder.exists())

    def test_failure_rolls_back_new_game_and_update(self):
        with patch.object(deck, 'replace', side_effect=OSError):
            with self.assertRaises(OSError):
                self.install()
        self.assertFalse(self.folder.exists())
        self.install()
        previous = self.exe.read_bytes()
        self.path.unlink()
        with patch.object(deck, 'replace', side_effect=OSError):
            with self.assertRaises(OSError):
                self.install(b'IPKFupdated')
        self.assertEqual(self.exe.read_bytes(), previous)
