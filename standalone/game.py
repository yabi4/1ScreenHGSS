"""Single-game SDL window. Only the selected cartridge's top screen is shown."""

import os
import tempfile
import time
from pathlib import Path

os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
import pygame as pg
from pygame import _sdl2 as sdl
from pygame._sdl2 import controller

from standalone.core import Core, library
from standalone.menu import Menu
from standalone.package import game_data
from standalone.storage import ORIGINAL, Storage

# libretro joypad bit order: B, Y, Select, Start, Up, Down, Left, Right, A, X, L, R.
KEYS = (pg.K_x, pg.K_s, pg.K_RSHIFT, pg.K_RETURN, pg.K_UP, pg.K_DOWN,
        pg.K_LEFT, pg.K_RIGHT, pg.K_z, pg.K_a, pg.K_q, pg.K_w)
PAD = (pg.CONTROLLER_BUTTON_B, pg.CONTROLLER_BUTTON_Y, pg.CONTROLLER_BUTTON_BACK,
       pg.CONTROLLER_BUTTON_START, pg.CONTROLLER_BUTTON_DPAD_UP, pg.CONTROLLER_BUTTON_DPAD_DOWN,
       pg.CONTROLLER_BUTTON_DPAD_LEFT, pg.CONTROLLER_BUTTON_DPAD_RIGHT, pg.CONTROLLER_BUTTON_A,
       pg.CONTROLLER_BUTTON_X, pg.CONTROLLER_BUTTON_LEFTSHOULDER, pg.CONTROLLER_BUTTON_RIGHTSHOULDER)
CHORD = (1 << 10) | (1 << 8) | (1 << 5)
ACTIONS = {0: 'back', 4: 'up', 5: 'down', 6: 'left', 7: 'right', 8: 'accept'}


class Controls:
    def __init__(self):
        controller.init()
        self.pad = None
        self.previous = self.blocked = 0
        self.connect()

    def connect(self):
        self.pad = next((controller.Controller(i) for i in range(controller.get_count())
                         if controller.is_controller(i)), None)

    def poll(self, paused):
        action = None
        for event in pg.event.get():
            if event.type == pg.QUIT:
                return 'quit', 0
            if event.type in (pg.CONTROLLERDEVICEADDED, pg.CONTROLLERDEVICEREMOVED):
                self.connect()
            if event.type == pg.KEYDOWN:
                if event.key == pg.K_F10:
                    action = 'menu'
                elif paused and event.key in (pg.K_ESCAPE, pg.K_RETURN):
                    action = 'back' if event.key == pg.K_ESCAPE else 'accept'
                elif paused and event.key in KEYS:
                    action = ACTIONS.get(KEYS.index(event.key), action)
        keys = pg.key.get_pressed()
        buttons = sum(1 << i for i, key in enumerate(KEYS) if keys[key])
        pad = self.pad
        held = 0
        if pad and pad.attached():
            held = sum(1 << i for i, key in enumerate(PAD) if pad.get_button(key))
            for axis, low, high in ((0, 6, 7), (1, 4, 5)):
                value = pad.get_axis(axis)
                if abs(value) > 16000:
                    held |= 1 << (low if value < 0 else high)
        if held & CHORD == CHORD:
            if self.previous & CHORD != CHORD:
                action = 'menu'
        elif paused and not action:
            action = next((v for i, v in ACTIONS.items() if (held & ~self.previous) >> i & 1), None)
        self.previous = held
        buttons |= held
        # Never pass the buttons used to dismiss the menu into the game.
        if paused or action == 'menu':
            self.blocked = buttons
        self.blocked &= buttons
        return action, buttons & ~self.blocked


def audio_output(core):
    def fill(device, stream):
        n = min(len(stream), len(core.audio))
        stream[:] = bytes(core.audio[:n]).ljust(len(stream), b'\0')
        del core.audio[:n]

    try:
        sdl.init_subsystem(sdl.INIT_AUDIO)
        device = sdl.AudioDevice(sdl.get_audio_device_names()[0], False, round(core.av.rate), sdl.AUDIO_S16,
                                 2, 1024, 0, fill)
        device.pause(0)
        return device
    except (pg.error, sdl.error, IndexError):
        return None  # allow play without an audio device


def draw_menu(screen, menu):
    w, h = screen.get_size()
    scale = min(w / 256, h / 192)
    width, height = round(256 * scale), round(192 * scale)
    panel = pg.Surface((width, height))
    panel.fill('#142337')
    rows = menu.rows()
    first = max(0, min(menu.index - 2, len(rows) - 5))
    font = pg.font.Font(None, round(17 * scale))
    small = pg.font.Font(None, round(13 * scale))

    def text(label, x, y, color='#f2f6ff', face=font, right=False, limit=222):
        while len(label) > 3 and face.size(label)[0] > limit * scale:
            label = label[:-4] + '...'
        line = face.render(label, True, color)
        panel.blit(line, (round(x*scale) - (line.get_width() if right else 0),
                          round(y*scale - line.get_height()/2)))

    text(menu.page, 14, 17, '#7ee5d4')
    if menu.page == 'Select' and rows:
        text(f'{menu.index + 1} / {len(rows)}', 241, 17, face=small, right=True)
    if menu.page == 'New':
        text('Restart the game and create a new save?', 14, 49, face=small)
        text('Your current save will be kept.', 14, 64, face=small)
    if not rows:
        text('No 512 KiB saves found.', 14, 62)
    for i, (name, value) in enumerate(rows[first:first + 5], first):
        y = (94 if menu.page == 'New' else 45) + (i - first) * 25
        selected = i == menu.index
        if selected:
            pg.draw.rect(panel, '#7ee5d4', (9*scale, (y-11)*scale, 238*scale, 22*scale),
                         border_radius=round(4*scale))
        color = '#102538' if selected else '#f2f6ff'
        text(name, 16, y, color, limit=166 if value else 222)
        text(value, 240, y, color, right=True)
    hint = 'Left / Right   Change' if menu.page == 'Graphics' else 'A / Enter   Select'
    text(hint, 14, 175, '#b4c6df', small)
    text('B / Esc   Back', 242, 175, '#b4c6df', small, right=True)
    screen.blit(panel, ((w-width)//2, (h-height)//2))


def display(settings):
    size = settings.resolution
    if size == ORIGINAL:
        if settings.fullscreen:
            size = pg.display.get_desktop_sizes()[0]
        elif settings.widescreen:
            size = (341, 192)
    screen = pg.display.set_mode(size, pg.FULLSCREEN if settings.fullscreen else 0)
    if not settings.fullscreen:
        # SDL otherwise keeps the small window's old top-left corner.
        desktop = pg.display.get_desktop_sizes()[0]
        pg.display.set_window_position(tuple(max(0, (d - n) // 2) for d, n in zip(desktop, size)))
    bounds = screen.get_rect()
    target = bounds if settings.widescreen else pg.Rect(0, 0, *ORIGINAL).fit(bounds)
    settings.persist()
    return screen, target


def pointer(rect):
    x, y = pg.mouse.get_pos()
    return (round((x - rect.centerx) * 65534 / rect.width),
            round((y - rect.centery) * 65534 / rect.height), 1) if (
        pg.mouse.get_pressed()[0] and rect.collidepoint(x, y)) else (0, 0, 0)


def play(core, storage):
    pg.display.init()
    pg.font.init()
    pg.display.set_caption('1ScreenHGSS')
    pg.display.set_icon(pg.image.load(str(Path(__file__).resolve().parent / '1screenhgss.png')))
    modes = pg.display.list_modes()
    menu = Menu(storage, pg.display.get_desktop_sizes()[:1] + (modes if isinstance(modes, list) else []))
    screen, target = display(storage)
    controls = Controls()
    core.start(storage.previous)
    device = audio_output(core)
    try:
        deadline = saved = time.monotonic()
        while not core.stopped:
            action, buttons = controls.poll(menu.page)
            if action == 'quit':
                break
            change = menu.press(action) if action else None
            if change == 'display':
                screen, target = display(storage)
            elif change in ('switch', 'new'):
                storage.flush(core.snapshot())
                name = storage.create() if change == 'new' else menu.names[menu.index]
                data = storage.read(name)
                core.close()
                core.start(data)
                storage.active, storage.previous = name, data
                storage.persist()
                menu.open(None)
            if not menu.page:
                core.run(buttons, pointer(target))
                if not device or len(core.audio) > 32768:
                    core.audio.clear()
                if time.monotonic() - saved >= 1:
                    storage.flush(core.snapshot())
                    saved = time.monotonic()
            screen.fill('black')
            if core.frame:
                picture = pg.image.frombuffer(*core.frame, 'BGRA')
                picture.set_alpha(None)
                screen.blit(pg.transform.scale(picture, target.size), target)
            if menu.page:
                draw_menu(screen, menu)
            pg.display.flip()
            deadline += 1 / core.av.fps
            now = time.monotonic()
            if deadline < now - 0.05:
                deadline = now
            time.sleep(max(0, deadline - now))
    finally:
        if device:
            device.close()
        if core.loaded:
            storage.flush(core.snapshot())


def main():
    try:
        folder, rom = game_data()
        storage = Storage(folder)
        with tempfile.TemporaryDirectory() as scratch:
            core = Core(library(), scratch, rom)
            try:
                play(core, storage)
            finally:
                core.close()
    except Exception as exc:
        pg.display.init()
        sdl.messagebox('1ScreenHGSS', str(exc), error=True)
        raise
    finally:
        pg.quit()


if __name__ == '__main__':
    main()
