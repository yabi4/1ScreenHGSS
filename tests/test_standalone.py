"""No commercial game, display, or firmware required."""

import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from standalone import package
from standalone.menu import Menu
from standalone.storage import ORIGINAL, SAVE_BYTES, Storage


class PortableTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.storage = Storage(self.folder)
        self.menu = Menu(self.storage, [(1280, 800), (1280, 800), (1920, 1080)])

    def test_graphics(self):
        menu = self.menu
        menu.press('menu')
        menu.press('accept')
        self.assertEqual(menu.rows(), [('Resolution', 'Original'),
                                       ('Widescreen', 'OFF'), ('Fullscreen', 'OFF')])
        for size in [(1280, 800), (1920, 1080), ORIGINAL]:
            self.assertEqual(menu.press('right'), 'display')
            self.assertEqual(self.storage.resolution, size)
        for key in ('left', 'down', 'accept', 'down', 'right'):
            menu.press(key)
        self.storage.persist()
        loaded = Storage(self.folder)
        self.assertTrue(loaded.widescreen and loaded.fullscreen)
        self.assertEqual(loaded.resolution, (1920, 1080))
        Menu(loaded, [(1280, 800)])
        self.assertEqual(loaded.resolution, ORIGINAL)

    def test_confirmation_and_switch(self):
        s = self.storage
        menu = self.menu
        for key in ('menu', 'down', 'accept', 'accept', 'accept'):
            menu.press(key)
        self.assertEqual(menu.page, 'My Save')
        self.assertEqual(s.names(), ['Save 01.sav'])
        s.flush(b'p' * SAVE_BYTES)
        menu.press('accept')
        menu.press('down')
        self.assertEqual(menu.press('accept'), 'new')
        second = s.create()
        self.assertEqual(s.read(second), b'\xff' * SAVE_BYTES)
        self.assertEqual(s.read(s.active), b'p' * SAVE_BYTES)
        menu.open('Select')
        menu.press('down')
        self.assertEqual(menu.press('accept'), 'switch')
        s.active = menu.names[menu.index]
        s.persist()
        self.assertEqual(Storage(self.folder).active, second)

    def test_foreign_or_modified_save(self):
        s = self.storage
        (s.directory / 'bad.sav').write_bytes(b'short')
        (s.directory / 'Imported.SAV').write_bytes(b'a' * SAVE_BYTES)
        self.assertEqual(s.names(), ['Imported.SAV', 'Save 01.sav'])
        s.file.write_text(json.dumps({'save': '../outside.sav'}))
        self.assertEqual(Storage(self.folder).active, 'Imported.SAV')
        (s.directory / s.active).write_bytes(b'c' * SAVE_BYTES)
        with self.assertRaises(ValueError):
            s.flush(b'x' * SAVE_BYTES)
        self.assertEqual(s.read(s.active), b'c' * SAVE_BYTES)

    def test_embedding(self):
        rom = bytes(range(256)) * 128
        template = self.folder / 'player'
        game = self.folder / 'game'
        for windows in (True, False):
            archive = struct.pack('!8sI76x', b'MEI\014\013\012\013\016', 88)
            template.write_bytes(b'PLAYER' + archive)
            package.embed(template, game, rom, windows)
            self.assertEqual(package.read_embedded(game), rom)
            if windows:
                self.assertIn(rom + archive, game.read_bytes())
            else:
                self.assertTrue(game.read_bytes().startswith(template.read_bytes()))
        game.write_bytes(b'X' * 40)
        with self.assertRaises(ValueError):
            package.read_embedded(game)

    def test_existing_game_folder_is_preserved(self):
        with patch.object(package, 'template', return_value=self.folder):
            with self.assertRaises(FileExistsError):
                package.build(self.folder, b'rom')
        self.assertEqual(self.storage.names(), ['Save 01.sav'])

    def test_controller_shortcut_is_edge_triggered(self):
        os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
        from standalone import game
        from unittest.mock import MagicMock
        pad = MagicMock()
        pad.get_axis.return_value = 0
        pressed = {game.PAD[i] for i in (5, 8, 10)}
        pad.get_button.side_effect = pressed.__contains__
        with patch.object(game.controller, 'init'), patch.object(game.Controls, 'connect'), \
             patch.object(game.pg.event, 'get', return_value=[]), \
             patch.object(game.pg.key, 'get_pressed', return_value=dict.fromkeys(game.KEYS, False)):
            controls = game.Controls()
            controls.pad = pad
            self.assertEqual(controls.poll(False), ('menu', 0))
            self.assertEqual(controls.poll(True), (None, 0))
            pressed.clear()
            controls.poll(True)
            pressed.add(game.PAD[8])
            self.assertEqual(controls.poll(True), ('accept', 0))
            self.assertEqual(controls.poll(False), (None, 0))


if __name__ == '__main__':
    unittest.main()
