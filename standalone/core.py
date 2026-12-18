"""Single-console interface to the bundled FullDex/ssrecomp melonDS renderer."""

import ctypes as c
import struct
import sys
from pathlib import Path

from standalone.storage import SAVE_BYTES

FPS = 59.82609828808083
AUDIO_RATE = 48000
# Existing controller order (B Y Select Start Up Down Left Right A X L R)
# mapped to hardware keypad bit numbers.
KEY_BITS = (1, 11, 2, 3, 6, 7, 5, 4, 0, 10, 9, 8)


def library():
    suffix = {'win32': '.dll', 'darwin': '.dylib'}.get(sys.platform, '.so')
    return Path(sys._MEIPASS) / ('onescreen_nds' + suffix)


def field_addresses(rom):
    """Read the region-specific vBlank pair already recorded by the ROM patch.

    OneScreen_Config follows OneScreen_Signature. The first three words are
    pad_held, app_callback and field_callback (onescreen.inject.CONFIG_FIELDS).
    The static --no-hook output lacks that block and uses the GPU layer test.
    """
    pos = rom.find(b'1SGS')
    if pos < 0 or pos + 20 > len(rom):
        return 0, 0
    callback, field = struct.unpack_from('<II', rom, pos + 12)
    if (0x02000000 <= callback <= 0x023ffffc and callback % 4 == 0 and
            0x02000000 <= field < 0x02400000 and field & 1):
        return callback, field
    return 0, 0


class Core:
    def __init__(self, binary, rom):
        lib = self.lib = c.CDLL(str(binary))
        lib.player_start.argtypes = [c.c_char_p, c.c_uint, c.c_char_p, c.c_uint, c.c_uint]
        lib.player_start.restype = c.c_bool
        lib.player_close.argtypes = []
        lib.player_close.restype = None
        lib.player_gpu.argtypes = []
        lib.player_gpu.restype = c.c_bool
        lib.player_save.argtypes = []
        lib.player_save.restype = c.c_void_p
        lib.player_frame.argtypes = [c.c_uint, c.c_int, c.c_int,
                                     c.POINTER(c.c_int), c.POINTER(c.c_int)]
        lib.player_frame.restype = c.c_void_p
        lib.player_audio.argtypes = [c.POINTER(c.c_int16), c.c_int]
        lib.player_audio.restype = c.c_int
        self.native_sdl = hasattr(lib, 'player_display')
        if self.native_sdl:
            lib.player_graphics_status.argtypes = []
            lib.player_graphics_status.restype = c.c_char_p
            lib.player_display.argtypes = [c.c_uint]
            lib.player_display.restype = c.c_bool
            lib.player_draw.argtypes = [c.c_int] * 4 + [c.c_bool, c.c_void_p, c.c_int, c.c_int]
            lib.player_draw.restype = c.c_bool
            lib.player_overlay.argtypes = [c.c_void_p, c.c_int, c.c_int, c.c_int]
            lib.player_overlay.restype = None
            lib.player_audio_open.argtypes = []
            lib.player_audio_open.restype = c.c_bool
            lib.player_audio_stop.argtypes = [c.c_bool]
            lib.player_audio_stop.restype = None
            lib.player_queue.argtypes = [c.POINTER(c.c_int16), c.c_int, c.c_int]
            lib.player_queue.restype = c.c_bool
        self.rom = rom
        self.addresses = field_addresses(rom)
        self.loaded = False
        self.frame = None
        self.samples = (c.c_int16 * 4096)()
        self.audio = bytearray()

    def start(self, save):
        if self.loaded or len(save) != SAVE_BYTES:
            raise ValueError('A new session needs a 512 KiB cartridge save.')
        self.audio.clear()
        self.loaded = self.lib.player_start(self.rom, len(self.rom), save, *self.addresses)
        if not self.loaded:
            raise RuntimeError('melonDS could not start this game.')
        self.gpu = self.lib.player_gpu()

    def snapshot(self):
        return c.string_at(self.lib.player_save(), SAVE_BYTES)

    def draw(self, view, capture=None):
        ds, target, _ = view
        buffer = (capture._pixels_address, capture.get_pitch(), capture.get_height()) if capture else (None, 0, 0)
        return self.lib.player_draw(*ds, ds != target, *buffer)

    def run(self, buttons, pointer, size, volume=None):
        keys = sum(1 << bit for i, bit in enumerate(KEY_BITS) if buttons & (1 << i))
        width, height = map(c.c_int, size)
        pixels = self.lib.player_frame(keys, *pointer, c.byref(width), c.byref(height))
        if not pixels:
            raise RuntimeError('melonDS stopped while rendering a frame.')
        # Borrow the native buffer only until the next frame. Copying the full
        # image through Python would add half a GB/s at 1080p.
        shape = width.value, height.value
        self.frame = ((c.c_ubyte * (shape[0] * shape[1] * 4)).from_address(pixels), shape)
        count = self.lib.player_audio(self.samples, len(self.samples) // 2)
        if volume is not None:
            return self.lib.player_queue(self.samples, count, volume)
        self.audio.extend(c.string_at(self.samples, count * 4))

    def close(self):
        if self.loaded:
            self.frame = None
            self.lib.player_close()
            self.loaded = False
