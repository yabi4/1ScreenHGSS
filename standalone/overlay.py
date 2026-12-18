"""Monochrome pause window using the current cartridge's menu typeface."""

import struct
from functools import lru_cache

import pygame as pg
from ndspy import fnt

from onescreen import labels
from standalone.storage import VOLUMES


# HGSS character codes. Names outside this alphabet use a fallback glyph.
CODES = {ch: i for i, ch in enumerate(
    '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
    'ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖ×ØÙÚÛÜÝÞß'
    'àáâãäåæçèéêëìíîïðñòóôõö÷øùúûüýþÿ', 289)}
CODES.update({' ': 478, '.': 430, ',': 429, '?': 428, '!': 427, '/': 433,
              '(': 441, ')': 442, '-': 446, '_': 490, '+': 445, "'": 435,
              '…': 431, '←': 283, '→': 286, '▶': 287, '◉': 281, '>': 286})


def cartridge_font(rom):
    # Only read the file tables and the font archive. Loading the entire
    # cartridge through ndspy.rom here would duplicate it in memory.
    start, length, fat = struct.unpack_from('<III', rom, 0x40)
    index = fnt.load(rom[start:start + length]).idOf(labels.FONT_NARC)
    lo, hi = struct.unpack_from('<II', rom, fat + 8 * index)
    return labels.Font(labels._narc_files(rom[lo:hi])[labels.FONT_FILE])


def draw_volume(panel, x, y, volume, selected):
    # 16 × 11 native pixels. Draw each wave separately so all three stay legible.
    ink = 'white' if selected else 'black'

    def line(points):
        pg.draw.lines(panel, ink, False, [(x + i, y + j) for i, j in points])

    line([(0, 3), (4, 3), (7, 0), (7, 10), (4, 7), (0, 7), (0, 3)])
    if volume == 0:
        line([(10, 3), (14, 7)])
        line([(10, 7), (14, 3)])
    waves = (((9, 3), (10, 4), (10, 6), (9, 7)),
             ((11, 2), (12, 3), (12, 7), (11, 8)),
             ((13, 0), (15, 2), (15, 8), (13, 10)))
    for wave in waves[:VOLUMES.index(volume)]:
        line(wave)


class Overlay:
    def __init__(self, rom):
        self.font = cartridge_font(rom)

    @lru_cache(maxsize=512)
    def glyph(self, ch, inverse):
        ink = 'white' if inverse else 'black'
        if ch not in CODES:
            return pg.font.Font(None, 15).render(ch, False, ink)
        code = CODES[ch]
        tile = pg.Surface((self.font.width(code), 16), pg.SRCALPHA)
        for y, row in enumerate(self.font.glyph(code)):
            for x, pixel in enumerate(row):
                if pixel == labels.FG:
                    tile.set_at((x, y), ink)
        return tile

    def panel(self, menu):
        rows = menu.rows()
        first = max(0, min(menu.index - 2, len(rows) - 5))
        visible = rows[first:first + 5]
        width = {'Options': 128, 'Graphics': 186, 'My Save': 120}.get(menu.page, 208)
        top = 62 if menu.page in ('New', 'RESET', 'EXIT', 'Switch') else 28
        if menu.page == 'Switch':
            top += 16
        height = top + 19 * max(1, len(visible)) + 28
        panel = pg.Surface((width + 3, height + 3), pg.SRCALPHA)
        for offset, fill in ((3, 'black'), (0, 'white')):
            rect = pg.Rect(offset, offset, width, height)
            pg.draw.rect(panel, fill, rect, border_radius=5)
            pg.draw.rect(panel, 'black', rect, 2, border_radius=5)
        pg.draw.rect(panel, 'black', (4, 4, width - 8, height - 8), 1, border_radius=2)

        def text(label, x, y, inverse=False, right=False, limit=None):
            tiles = [self.glyph(ch, inverse) for ch in label]
            length = sum(tile.get_width() for tile in tiles)
            if limit is not None and length > limit:
                dots = self.glyph('…', inverse)
                while tiles and length + dots.get_width() > limit:
                    length -= tiles.pop().get_width()
                tiles.append(dots)
            if right:
                x -= length
            for tile in tiles:
                panel.blit(tile, (x, y))
                x += tile.get_width()

        text('◉  ' + ('PAUSED' if menu.page == 'Options' else menu.page.upper()), 11, 7)
        if menu.page == 'Select' and rows:
            text(f'{menu.index + 1}/{len(rows)}', width - 11, 7, right=True)
        for y in (24, height - 25):
            pg.draw.line(panel, 'black', (10, y), (width - 11, y))
        if menu.page == 'New':
            text('Restart and create a new save?', 12, 27)
            text('Your current save will be kept.', 12, 43)
        elif menu.page == 'Switch':
            text('Switch to this save?', 12, 27)
            text(menu.pending_save, 12, 43, limit=width - 24)
            text('Unsaved progress will be lost.', 12, 59)
        elif menu.page in ('RESET', 'EXIT'):
            text('Exit the game?' if menu.page == 'EXIT' else 'Restart the game?', 12, 27)
            text('Unsaved progress will be lost.', 12, 43)
        if not rows:
            text('No 512 KiB saves found.', 12, top)
        for i, (name, value) in enumerate(visible):
            y = top + 19 * i
            selected = first + i == menu.index
            if selected:
                pg.draw.rect(panel, 'black', (8, y, width - 16, 18), border_radius=2)
                text('▶', 11, y + 1, True)
            if menu.page == 'Options' and name == 'Volume':
                draw_volume(panel, width - 30, y + 3, menu.storage.volume, selected)
                text(name, 23, y + 1, selected)
                continue
            value_width = sum(self.glyph(ch, selected).get_width() for ch in value)
            text(name, 23, y + 1, selected, limit=width - 42 - value_width)
            text(value, width - 13, y + 1, selected, right=True)
        adjust = menu.page == 'Graphics' or (
            menu.page == 'Options' and rows[menu.index][0] == 'Volume')
        text('← → Change' if adjust else 'A OK', 12, height - 23)
        text('B Back', width - 12, height - 23, right=True)
        return panel

    def draw(self, screen, menu):
        # Whole-number scaling keeps the glyphs and frame crisp.
        width, height = screen.get_size()
        scale = max(1, min(width // 256, height // 192))
        panel = pg.transform.scale_by(self.panel(menu), scale)
        screen.blit(panel, panel.get_rect(center=screen.get_rect().center))
