"""Minimal libretro frontend for the bundled melonDS DS software renderer."""

import ctypes as c
import sys
from pathlib import Path

# libretro.h uses the C calling convention on all three targets.
Ptr, UInt, Size, String = c.c_void_p, c.c_uint, c.c_size_t, c.c_char_p


class GameInfo(c.Structure):
    _fields_ = [('path', String), ('data', String), ('size', Size), ('meta', String)]


class AVInfo(c.Structure):
    _fields_ = [('geometry', UInt * 4), ('aspect', c.c_float),
                ('fps', c.c_double), ('rate', c.c_double)]


OPTIONS = {
    b'melonds_render_mode': b'software',
    b'melonds_boot_mode': b'direct',
    b'melonds_sysfile_mode': b'builtin',
    b'melonds_screen_layout1': b'top',
    b'melonds_number_of_screen_layouts': b'1',
    b'melonds_show_cursor': b'disabled',
    b'melonds_touch_mode': b'touch',
    b'melonds_network_mode': b'disabled',
    b'melonds_jit_fast_memory': b'disabled',
}


def library():
    suffix = {'win32': '.dll', 'darwin': '.dylib'}.get(sys.platform, '.so')
    return Path(sys._MEIPASS) / ('melondsds_libretro' + suffix)


class Core:
    def __init__(self, binary, scratch, rom):
        self.lib = c.CDLL(str(binary))
        self.lib.retro_get_memory_data.restype = Ptr
        self.lib.retro_get_memory_size.restype = Size
        self.lib.retro_load_game.restype = c.c_bool
        self.directory = str(scratch).encode('utf-8')
        self.game = GameInfo(b'game.nds', rom, len(rom), None)
        self.av = AVInfo()
        self.callbacks = []
        self.loaded = False
        self.buttons = 0
        self.pointer = (0, 0, 0)
        self.frame = None
        self.audio = bytearray()
        self.stopped = False

    def _register(self, name, fn, result, *args):
        cb = c.CFUNCTYPE(result, *args)(fn)
        self.callbacks.append(cb)  # libretro retains these function pointers
        getattr(self.lib, 'retro_set_' + name)(cb)

    def _environment(self, cmd, data):
        if cmd == 3:  # GET_CAN_DUPE
            c.c_bool.from_address(data).value = True
        elif cmd in (9, 31):  # GET_SYSTEM_DIRECTORY, GET_SAVE_DIRECTORY
            c.cast(data, c.POINTER(String))[0] = self.directory
        elif cmd == 10:  # SET_PIXEL_FORMAT, XRGB8888
            return UInt.from_address(data).value == 1
        elif cmd == 15:  # GET_VARIABLE
            var = c.cast(data, c.POINTER(String))
            var[1] = OPTIONS.get(var[0])
            return bool(var[1])
        elif cmd == 17:  # GET_VARIABLE_UPDATE
            c.c_bool.from_address(data).value = False
        elif cmd == 7:  # SHUTDOWN
            self.stopped = True
        else:
            return cmd in (16, 37, 51 | 0x10000)  # options, geometry, bitmasks
        return True

    def _input(self, port, device, index, button):
        if device == 1:  # JOYPAD
            return self.buttons if button == 256 else (self.buttons >> button) & 1
        if device == 6 and button < 3:  # POINTER
            return self.pointer[button]
        return 0

    def _video(self, data, width, height, pitch):
        if data:
            self.frame = (c.string_at(data, pitch * height), (pitch // 4, height))

    def _audio(self, data, frames):
        self.audio.extend(c.string_at(data, frames * 4))
        return frames

    def start(self, save):
        self.frame = None
        self.stopped = False
        self.audio.clear()
        self.callbacks.clear()
        self._register('environment', self._environment, c.c_bool, UInt, Ptr)
        self._register('video_refresh', self._video, None, Ptr, UInt, UInt, Size)
        self._register('audio_sample_batch', self._audio, Size, Ptr, Size)
        self._register('input_poll', lambda: None, None)
        self._register('input_state', self._input, c.c_int16, UInt, UInt, UInt, UInt)
        self.lib.retro_init()
        self.loaded = self.lib.retro_load_game(c.byref(self.game))
        if not self.loaded:
            self.lib.retro_deinit()
            raise RuntimeError("melonDS could not start this game.")
        self.lib.retro_get_system_av_info(c.byref(self.av))
        # melonDS copies the SRAM into the cartridge on the first retro_run.
        memory = self.lib.retro_get_memory_data(0)
        if not memory or self.lib.retro_get_memory_size(0) != len(save):
            self.close()
            raise ValueError("The cartridge and save sizes do not match.")
        c.memmove(memory, save, len(save))

    def snapshot(self):
        return c.string_at(self.lib.retro_get_memory_data(0), self.lib.retro_get_memory_size(0))

    def run(self, buttons, pointer):
        self.buttons, self.pointer = buttons, pointer
        self.lib.retro_run()

    def close(self):
        if self.loaded:
            self.lib.retro_unload_game()
            self.lib.retro_deinit()
            self.loaded = False
