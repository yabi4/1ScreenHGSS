"""Exercise installation without touching a real Steam account or cartridge."""

import hashlib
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
        # The CI tests run before packaging and do not contact SteamGridDB.
        artwork = self.home / 'artwork'
        for game, slots in deck.MANIFEST.items():
            (artwork / game).mkdir(parents=True)
            for name in slots:
                (artwork / game / (name + '.png')).write_bytes(b'\x89PNG' + (game + name).encode())

        def build(folder, rom):
            folder.mkdir()
            (folder / package.GAME).write_bytes(rom)
            Storage(folder)

        for target, name, replacement in ((deck, 'ARTWORK', artwork), (package, 'build', build),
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
        self.assertEqual(Path(entry['icon']).read_bytes(), (deck.ARTWORK / 'HeartGold/icon.png').read_bytes())
        self.assertLess(entry['appid'], 0)
        s = Storage(self.folder)
        self.assertTrue(s.fullscreen and s.widescreen)
        self.assertEqual(s.resolution, (1280, 800))
        self.install(b'IPGE')
        self.assertEqual(len(vdf.binary_loads(self.path.read_bytes())['shortcuts']), 2)

    def test_artwork_matches_game_and_unsigned_shortcut_id(self):
        self.install(b'IPKJ')
        self.install(b'IPGF')
        entries = vdf.binary_loads(self.path.read_bytes())['shortcuts']
        grid = self.config / 'grid'
        for i, game in enumerate(('HeartGold', 'SoulSilver')):
            appid = entries[str(i)]['appid'] & 0xffffffff
            for name, suffix in [('portrait', 'p'), ('landscape', ''), ('hero', '_hero'),
                                 ('logo', '_logo'), ('icon', '_icon')]:
                art = (grid / f'{appid}{suffix}.png').read_bytes()
                self.assertEqual(art, (deck.ARTWORK / game / f'{name}.png').read_bytes())
                self.assertTrue(art.startswith(b'\x89PNG'))
        self.assertEqual(len(list(grid.iterdir())), 10)

    def test_upgrade_uses_saved_id_and_keeps_custom_art(self):
        self.install()
        doc = vdf.binary_loads(self.path.read_bytes())
        doc['shortcuts']['0'].update(appid=-42, AppName='Renamed')
        original = vdf.binary_dumps(doc)
        self.path.write_bytes(original)
        grid = self.config / 'grid'
        appid = 2**32 - 42
        custom = grid / f'{appid}p.JPG'
        custom.write_bytes(b'my cover')
        icon = self.folder / '1screenhgss.png'
        icon.write_bytes(self.icon.read_bytes())
        self.install()
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(custom.read_bytes(), b'my cover')
        self.assertFalse((grid / f'{appid}p.png').exists())
        self.assertEqual(icon.read_bytes(), (grid / f'{appid}_icon.png').read_bytes())
        hero = grid / f'{appid}_hero.png'
        hero.write_bytes(b'custom')
        icon.write_bytes(b'my icon')
        self.install()
        self.assertEqual(hero.read_bytes(), b'custom')
        self.assertEqual(icon.read_bytes(), b'my icon')

    def test_replace_only_known_generated_art_and_restore_on_failure(self):
        self.install()
        entry = vdf.binary_loads(self.path.read_bytes())['shortcuts']['0']
        grid = self.config / 'grid'
        appid = entry['appid'] & 0xffffffff
        logo = grid / f'{appid}_logo.png'
        icon = Path(entry['icon'])
        old = b'previous graphic'
        for file in (logo, icon):
            file.write_bytes(old)
        digest = hashlib.sha256(old).hexdigest()
        slots = deck.MANIFEST['HeartGold']
        with patch.dict(slots['logo'], previous=digest), patch.dict(slots['icon'], previous=digest):
            with patch.object(deck.os, 'link', side_effect=OSError):
                with self.assertRaises(OSError):
                    self.install()
            self.assertEqual(logo.read_bytes(), old)
            self.assertEqual(icon.read_bytes(), old)
            self.install()
        self.assertEqual(logo.read_bytes(), (deck.ARTWORK / 'HeartGold/logo.png').read_bytes())
        self.assertEqual(icon.read_bytes(), (deck.ARTWORK / 'HeartGold/icon.png').read_bytes())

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
        self.assertEqual(list((self.config / 'grid').iterdir()), [])
        self.install()
        previous = self.exe.read_bytes()
        self.path.unlink()
        with patch.object(deck, 'replace', side_effect=OSError):
            with self.assertRaises(OSError):
                self.install(b'IPKFupdated')
        self.assertEqual(self.exe.read_bytes(), previous)
