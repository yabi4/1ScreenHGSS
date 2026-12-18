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
        self.menu = Menu(self.storage, [(1920, 1080), (1280, 800), (1280, 800)])

    def test_graphics(self):
        menu = self.menu
        menu.press('menu')
        menu.press('accept')
        self.assertEqual(menu.rows(), [('Resolution', 'Original'),
                                       ('Widescreen', 'OFF'), ('Fullscreen', 'OFF'), ('Dynamic resolution', 'OFF')])
        self.assertIsNone(menu.press('left'))
        for size in [(1280, 800), (1920, 1080)]:
            self.assertEqual(menu.press('right'), 'display')
            self.assertEqual(self.storage.resolution, size)
            self.assertIsNone(menu.press('accept'))
            self.assertEqual(self.storage.resolution, size)
        self.assertIsNone(menu.press('right'))
        self.assertEqual(menu.press('left'), 'display')
        self.assertEqual(self.storage.resolution, (1280, 800))
        for key in ('right', 'down', 'accept', 'down', 'right'):
            menu.press(key)
        self.storage.persist()
        loaded = Storage(self.folder)
        self.assertTrue(loaded.widescreen and loaded.fullscreen)
        self.assertEqual(loaded.resolution, (1920, 1080))
        Menu(loaded, [(1280, 800)])
        self.assertEqual(loaded.resolution, ORIGINAL)

    def test_performance_log_requires_marker_and_reports_frame_costs(self):
        from standalone.game import PerformanceLog
        path = self.folder / 'performance.log'
        self.assertIsNone(PerformanceLog(path).file)
        self.assertFalse(path.exists())
        path.touch()
        timings = PerformanceLog(path)
        for i in range(180):
            t = i / 60
            timings.record(t, t + 0.008, t + 0.011, (1280, 800), i < 3, i < 5)
        timings.close()
        self.assertEqual(path.read_text().strip(),
                         '1280x800 emulated_fps=60.0 core_p95_ms=8.0 '
                         'display_p95_ms=3.0 skipped=3 audio_low=5')

    def test_dynamic_resolution(self):
        from standalone import game
        self.menu.open('Graphics', 3)
        self.assertEqual(self.menu.press('accept'), 'display')
        budget = game.RenderBudget()
        s = self.storage
        s.resolution = (1920, 1080)
        s.widescreen = True
        bounds = game.pg.Rect(0, 0, 1280, 720)
        original = game.viewport(s, bounds)
        budget.record(0.05, 1080)
        self.assertEqual(game.viewport(s, bounds, budget), original)
        for _ in range(3):
            budget.record(0.02, 1080)
        reduced = game.viewport(s, bounds, budget)
        self.assertEqual(reduced[:2], original[:2])
        self.assertEqual(reduced[2], (1440, 810))
        self.assertEqual(budget.height(192), 192)
        self.menu.open('Graphics', 3)
        self.assertEqual(self.menu.press('accept'), 'display')
        s.persist()
        self.assertFalse(Storage(self.folder).dynamic)
        self.assertEqual(game.viewport(s, bounds, budget), original)
        for _ in range(300):
            budget.record(0.007, 1080)
        self.assertEqual(budget.height(1080), 1080)

    def test_volume_steps_and_navigation(self):
        menu = self.menu
        menu.press('menu')
        menu.press('down')
        self.assertEqual(self.storage.volume, 100)
        self.assertIsNone(menu.press('right'))
        for key, levels in [('left', (50, 25, 0)), ('right', (25, 50, 100))]:
            for level in levels:
                self.assertEqual(menu.press(key), 'volume')
                self.assertIsNone(menu.press('accept'))
                self.assertEqual((menu.page, menu.index), ('Options', 1))
                self.storage.persist()
                self.assertEqual(Storage(self.folder).volume, level)
            self.assertIsNone(menu.press(key))
        menu.press('down')
        menu.press('accept')
        self.assertEqual(menu.page, 'My Save')
        menu.press('back')
        self.assertEqual((menu.page, menu.index), ('Options', 2))

    def test_previous_two_wave_setting(self):
        self.storage.file.write_text(json.dumps({'volume': 75}))
        self.assertEqual(Storage(self.folder).volume, 50)
        self.assertEqual(json.loads(self.storage.file.read_text())['volume'], 50)

    def test_volume_icon(self):
        from standalone.overlay import draw_volume, pg
        for selected in (True, False):
            ink = pg.Color('white' if selected else 'black')
            for volume, waves in ((0, 0), (25, 1), (50, 2), (100, 3)):
                panel = pg.Surface((20, 16), pg.SRCALPHA)
                draw_volume(panel, 0, 0, volume, selected)
                self.assertTrue(pg.Rect(0, 0, 16, 11).contains(panel.get_bounding_rect()))
                self.assertEqual(panel.get_at((7, 5)), ink)
                self.assertEqual(panel.get_at((10, 3)) == ink, volume == 0)
                if volume:
                    self.assertEqual(sum(panel.get_at((x, 5)) == ink for x in (10, 12, 15)), waves)

    def test_invalid_volume_falls_back_to_full(self):
        for value in (False, None, 30, -25, 125, '50'):
            self.storage.file.write_text(json.dumps({'volume': value}))
            self.assertEqual(Storage(self.folder).volume, 100)

    def test_native_audio_continues_across_x_menu(self):
        import ctypes as c
        from unittest.mock import Mock
        from standalone.core import Core
        lib = Mock()
        pixels = (c.c_uint32 * (256 * 192))()
        lib.player_frame.return_value = c.addressof(pixels)
        lib.player_audio.return_value = 802
        lib.player_queue.return_value = False
        with patch('standalone.core.c.CDLL', return_value=lib):
            core = Core('test', b'')
        for buttons in (0, 1 << 9, 0, 1, 0):
            self.assertFalse(core.run(buttons, (-1, -1), ORIGINAL, 50))
            lib.player_queue.assert_called_with(core.samples, 802, 50)
        self.assertEqual(lib.player_queue.call_count, 5)
        lib.player_audio_stop.assert_not_called()
        self.assertFalse(core.audio)

    def test_audio_volume_and_mute(self):
        from standalone import game
        from unittest.mock import Mock
        channel = Mock()
        channel.get_queue.return_value = None
        with patch.object(game.pg.mixer, 'Sound') as sound:
            samples = bytearray(8192)
            game.play_audio(channel, samples, 0)
            self.assertFalse(samples)
            sound.assert_not_called()
            channel.queue.assert_not_called()
            for volume in (25, 50, 100):
                game.play_audio(channel, bytearray(8192), volume)
                sound.return_value.set_volume.assert_called_with(volume / 100)
                channel.queue.assert_called_with(sound.return_value)

    def test_menu_is_centered(self):
        from standalone.game import Overlay, pg
        overlay = Overlay.__new__(Overlay)
        panel = pg.Surface((115, 135))
        panel.fill('white')
        for size in ((256, 192), (951, 601), (1920, 1080)):
            screen = pg.Surface(size)
            with patch.object(overlay, 'panel', return_value=panel):
                overlay.draw(screen, self.menu)
            screen.set_colorkey('black')
            self.assertEqual(screen.get_bounding_rect().center, screen.get_rect().center)

    def test_default_audio_and_stalled_queue(self):
        from standalone import game
        with patch.object(game.pg.mixer, 'init') as init, patch.object(game.pg.mixer, 'Channel'), \
             patch.object(game.pg.mixer, 'Sound') as sound:
            channel = game.audio_output()
            self.assertNotIn('devicename', init.call_args.kwargs)
            samples = bytearray(32768)
            game.play_audio(channel, samples)
            channel.stop.assert_not_called()
            channel.queue.assert_not_called()
            self.assertEqual(len(samples), 16384)

    def test_audio_primes_both_slots_and_preserves_remainder(self):
        from standalone import game
        from unittest.mock import Mock
        channel = Mock()
        channel.get_busy.return_value = False
        channel.get_queue.side_effect = [None, None, object()]
        samples = bytearray(8192)
        with patch.object(game.pg.mixer, 'Sound') as sound:
            game.play_audio(channel, samples)
            channel.queue.assert_not_called()
            samples.extend(b'a' * 12288 + b'tail')
            self.assertFalse(game.play_audio(channel, samples))
            self.assertEqual(channel.queue.call_count, 2)
            self.assertEqual([c.kwargs['buffer'] for c in sound.call_args_list],
                             [bytes(8192), b'a' * 8192])
            self.assertEqual(samples, b'a' * 4096 + b'tail')
            channel.get_busy.return_value = True
            channel.get_queue.side_effect = None
            channel.get_queue.return_value = None
            self.assertTrue(game.play_audio(channel, samples))
            self.assertEqual(channel.queue.call_count, 2)

    def test_world_and_touch_viewports(self):
        from standalone import game
        bounds = game.pg.Rect(0, 0, 1920, 1080)
        self.storage.resolution = bounds.size
        ds, target, render = game.viewport(self.storage, bounds)
        self.assertEqual(ds, (240, 0, 1440, 1080))
        self.assertEqual(target, ds)
        self.assertEqual(render, (1440, 1080))
        self.storage.widescreen = True
        self.assertEqual(game.viewport(self.storage, bounds), (ds, bounds, bounds.size))
        with patch.object(game.pg.mouse, 'get_pressed', return_value=(True, False, False)), \
             patch.object(game.pg.mouse, 'get_pos', side_effect=[(239, 540), (960, 540)]):
            self.assertEqual(game.pointer(ds), (-1, -1))
            self.assertEqual(game.pointer(ds), (128, 96))
        self.storage.resolution = ORIGINAL
        self.assertEqual(game.viewport(self.storage, bounds)[2], (341, 192))
        for size in [(1280, 800), (1680, 1050), (1280, 720), (960, 720)]:
            self.storage.resolution = size
            self.assertEqual(game.viewport(self.storage, game.pg.Rect((0, 0), size))[2], size)

    def test_native_layers_keep_their_aspect(self):
        from standalone import game
        screen = game.pg.Surface((480, 270))
        self.storage.resolution = screen.get_size()
        self.storage.widescreen = True
        view = game.viewport(self.storage, screen.get_rect())
        for size, edge in [(screen.get_size(), 'white'), (ORIGINAL, 'black')]:
            frame = bytes([255]) * (size[0] * size[1] * 4)
            game.present(screen, (frame, size), view)
            self.assertEqual(screen.get_at((59, 135)), game.pg.Color(edge))
            self.assertEqual(screen.get_at((60, 135)), game.pg.Color('white'))

    def test_resolution_changes_density_only(self):
        from standalone import game
        bounds = game.pg.Rect(0, 0, 960, 540)
        self.storage.widescreen = True
        for mode, expected in [(ORIGINAL, (341, 192)), ((1280, 800), (1422, 800)),
                               ((1920, 1080), (1920, 1080))]:
            self.storage.resolution = mode
            ds, target, size = game.viewport(self.storage, bounds)
            self.assertEqual(ds, (120, 0, 720, 540))
            self.assertEqual(target, bounds)
            self.assertEqual(size, expected)

    def test_only_fullscreen_changes_the_window(self):
        from standalone import game
        from unittest.mock import Mock
        window = Mock()
        self.storage.resolution = (1280, 800)
        self.storage.widescreen = True
        game.apply_display(window, self.storage, False)
        self.assertEqual(window.mock_calls, [])
        self.storage.fullscreen = True
        game.apply_display(window, self.storage, False)
        window.set_fullscreen.assert_called_once_with(desktop=True)
        self.storage.fullscreen = False
        game.apply_display(window, self.storage, True)
        window.set_windowed.assert_called_once_with()
        self.assertEqual(Storage(self.folder).resolution, (1280, 800))

    def test_reset_reboots_the_current_cartridge_and_exit_quits(self):
        from standalone import game
        from unittest.mock import Mock, call
        menu, s = self.menu, self.storage
        menu.press('menu')
        self.assertEqual([name for name, _ in menu.rows()], ['Graphics', 'Volume', 'My Save', 'RESET', 'EXIT'])
        core = Mock()
        data = b'r' * SAVE_BYTES
        core.snapshot.return_value = data
        for key in ('down', 'down', 'down'):
            menu.press(key)
        for cancel in ('accept', 'back'):
            self.assertIsNone(menu.press('accept'))
            self.assertEqual((menu.page, menu.index), ('RESET', 0))
            self.assertEqual(menu.rows()[0][0], 'Cancel')
            self.assertIsNone(menu.press(cancel))
            self.assertEqual((menu.page, menu.index), ('Options', 3))
        menu.press('accept')
        menu.press('down')
        action = menu.press('accept')
        self.assertEqual(action, 'reset')
        game.restart(core, s, menu, action)
        self.assertEqual(core.mock_calls, [call.snapshot(), call.close(), call.start(data)])
        self.assertIsNone(menu.page)
        self.assertEqual(s.names(), ['Save 01.sav'])
        self.assertEqual(Storage(self.folder).previous, data)
        menu.press('menu')
        menu.press('up')
        for cancel in ('accept', 'back'):
            self.assertIsNone(menu.press('accept'))
            self.assertEqual((menu.page, menu.index), ('EXIT', 0))
            self.assertIsNone(menu.press(cancel))
            self.assertEqual((menu.page, menu.index), ('Options', 4))
        menu.press('accept')
        menu.press('down')
        self.assertEqual(menu.press('accept'), 'quit')

    def test_field_addresses(self):
        from standalone.core import field_addresses
        header = b'1SGS' + bytes(8)
        pair = 0x021D112C, 0x021E5921
        self.assertEqual(field_addresses(header + struct.pack('<II', *pair)), pair)
        for invalid in (b'', header, header + bytes(8),
                        header + struct.pack('<II', 0x02400000, pair[1])):
            self.assertEqual(field_addresses(invalid), (0, 0))

    def test_confirmation_and_switch(self):
        s = self.storage
        menu = self.menu
        for key in ('menu', 'down', 'down', 'accept', 'accept', 'accept'):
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
        from standalone import game
        from unittest.mock import Mock
        third = s.create()
        menu.open('Select')
        menu.press('up')
        for cancel in ('back', 'accept'):
            self.assertIsNone(menu.press('accept'))
            self.assertEqual((menu.page, menu.index), ('Switch', 0))
            self.assertEqual(menu.pending_save, third)
            self.assertIsNone(menu.press(cancel))
            self.assertEqual((menu.page, menu.index), ('Select', 2))
            self.assertEqual(s.active, 'Save 01.sav')
        menu.press('accept')
        menu.press('down')
        action = menu.press('accept')
        self.assertEqual(action, 'switch')
        core = Mock()
        core.snapshot.return_value = b'p' * SAVE_BYTES
        game.restart(core, s, menu, action)
        self.assertEqual(Storage(self.folder).active, third)
        menu.open('Select')
        self.assertIsNone(menu.press('accept'))
        self.assertIsNone(menu.page)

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
        pressed = {game.PAD[i] for i in (3, 10)}
        pad.get_button.side_effect = pressed.__contains__
        with patch.object(game.controller, 'init'), patch.object(game.Controls, 'connect'), \
             patch.object(game.pg.event, 'get', return_value=[]), \
             patch.object(game.pg.key, 'get_pressed', return_value=dict.fromkeys(game.KEYS, False)):
            controls = game.Controls()
            controls.pad = pad
            old = {game.PAD[i] for i in (5, 8, 10)}
            pad.get_button.side_effect = old.__contains__
            self.assertEqual(controls.poll(False), (None, (1 << 5) | (1 << 8) | (1 << 10)))
            pad.get_button.side_effect = pressed.__contains__
            self.assertEqual(controls.poll(False), ('menu', 0))
            self.assertEqual(controls.poll(True), (None, 0))
            pressed.remove(game.PAD[3])
            self.assertEqual(controls.poll(True), (None, 0))
            pressed.add(game.PAD[3])
            self.assertEqual(controls.poll(True), ('menu', 0))
            self.assertEqual(controls.poll(False), (None, 0))
            pressed.clear()
            controls.poll(True)
            pressed.add(game.PAD[8])
            self.assertEqual(controls.poll(True), ('accept', 0))
            self.assertEqual(controls.poll(False), (None, 0))


if __name__ == '__main__':
    unittest.main()
