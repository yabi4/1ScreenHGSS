"""Single-game SDL window. Only the selected cartridge's top screen is shown."""

import os
import sys
import time
from pathlib import Path

os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
import pygame as pg
from pygame import _sdl2 as sdl
from pygame._sdl2 import controller

from standalone.core import AUDIO_RATE, FPS, Core, library
from standalone.menu import Menu
from standalone.overlay import Overlay
from standalone.package import game_data
from standalone.storage import ORIGINAL, Storage

# Button order shared with standalone.core.KEY_BITS: B, Y, Select, Start, Up, Down, Left, Right, A, X, L, R.
KEYS = (pg.K_x, pg.K_s, pg.K_RSHIFT, pg.K_RETURN, pg.K_UP, pg.K_DOWN,
        pg.K_LEFT, pg.K_RIGHT, pg.K_z, pg.K_a, pg.K_q, pg.K_w)
PAD = (pg.CONTROLLER_BUTTON_B, pg.CONTROLLER_BUTTON_Y, pg.CONTROLLER_BUTTON_BACK,
       pg.CONTROLLER_BUTTON_START, pg.CONTROLLER_BUTTON_DPAD_UP, pg.CONTROLLER_BUTTON_DPAD_DOWN,
       pg.CONTROLLER_BUTTON_DPAD_LEFT, pg.CONTROLLER_BUTTON_DPAD_RIGHT, pg.CONTROLLER_BUTTON_A,
       pg.CONTROLLER_BUTTON_X, pg.CONTROLLER_BUTTON_LEFTSHOULDER, pg.CONTROLLER_BUTTON_RIGHTSHOULDER)
CHORD = (1 << 10) | (1 << 3)  # L + Start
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
            if event.type in (pg.QUIT, pg.WINDOWCLOSE):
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


MIXER_FRAMES = 1024


def audio_output():
    # SDL's first enumerated device can be an unused HDMI port. Let the
    # mixer open the system default and convert to the hardware sample rate.
    try:
        pg.mixer.init(frequency=AUDIO_RATE, size=-16, channels=2, buffer=MIXER_FRAMES, allowedchanges=0)
        return pg.mixer.Channel(0)
    except pg.error as exc:
        print(f'Audio unavailable: {exc}', file=sys.stderr)
        return None


def play_audio(channel, samples, volume=100):
    if channel is None or volume == 0:
        samples.clear()
        return False
    # Prime five callbacks (~107 ms) after startup, pause or underrun.
    # Keep blocks aligned to the mixer and retain partial PCM for next time.
    callback = MIXER_FRAMES * 4  # stereo int16
    if not channel.get_busy() and len(samples) < 5 * callback:
        return False
    while len(samples) >= 2 * callback and channel.get_queue() is None:
        count = 2 * callback
        sound = pg.mixer.Sound(buffer=bytes(samples[:count]))
        sound.set_volume(volume / 100)
        channel.queue(sound)
        del samples[:count]
    # Bound latency if the device stalls without cutting off playing audio.
    if len(samples) > 4 * callback:
        del samples[:-4 * callback]
    # If the device clock gets ahead, start the next frame without sleeping.
    return channel.get_queue() is None


def create_window(desktop, fullscreen):
    # The window and its SDL ID live for the whole session. Keep its shape
    # independent of the current render setting, including Original.
    w, h = desktop
    width = min(1280, w * 4 // 5)
    size = width, round(width * h / w)
    window = pg.Window('1ScreenHGSS', size=size, position=pg.WINDOWPOS_CENTERED,
                       resizable=True, fullscreen_desktop=fullscreen)
    window.minimum_size = ORIGINAL
    icon = Path(__file__).resolve().parent / '1screenhgss.png'
    if not icon.is_file():
        icon = icon.parent.parent / 'assets' / icon.name
    window.set_icon(pg.image.load(str(icon)))
    return window


def apply_display(window, settings, was_fullscreen):
    if settings.fullscreen != was_fullscreen:
        if settings.fullscreen:
            window.set_fullscreen(desktop=True)
        else:
            window.set_windowed()
    settings.persist()


class PerformanceLog:
    """Optional local frame timings. Only enabled by a file beside the game."""

    def __init__(self, path):
        self.file = None
        if path.is_file() and not path.is_symlink():
            try:
                self.file = path.open('w', encoding='utf-8', buffering=1)
            except OSError:
                pass
        self.frames = []

    def write(self, line):
        if self.file:
            try:
                self.file.write(line + '\n')
            except OSError:
                self.close()

    def close(self):
        if self.file:
            try:
                self.file.close()
            except OSError:
                pass
            self.file = None

    def record(self, start, emulated, end, size, skipped, low):
        self.frames.append((start, emulated - start, end - emulated, skipped, low))
        if len(self.frames) < 180:
            return
        times, core, draw, skips, audio = zip(*self.frames)
        fps = 179 / max(0.001, times[-1] - times[0])
        self.write(f'{size[0]}x{size[1]} emulated_fps={fps:.1f} '
                   f'core_p95_ms={sorted(core)[170]*1000:.1f} '
                   f'display_p95_ms={sorted(draw)[170]*1000:.1f} '
                   f'skipped={sum(skips)} audio_low={sum(audio)}')
        self.frames.clear()


class RenderBudget:
    """Reduce 3D work under sustained load and recover cautiously."""

    def __init__(self):
        self.level = self.slow = self.fast = 0

    def height(self, maximum):
        return max(min(256, maximum), round(maximum * 0.75 ** self.level))

    def record(self, elapsed, maximum):
        # Count repeated expensive frames, ignoring isolated loading spikes.
        # A step up costs about 1.8x the pixels, so require ample headroom.
        self.slow = min(8, max(0, self.slow + (2 if elapsed * FPS > 0.92 else -1)))
        self.fast = max(0, self.fast + (1 if elapsed * FPS < 0.62 else -4))
        if self.slow >= 8 and self.height(maximum) > 256:
            self.level += 1
        elif self.level and self.fast >= 300:
            self.level -= 1
        else:
            return
        self.slow = self.fast = 0


def viewport(settings, bounds, budget=None):
    """The extra scenery lies outside the original touchscreen coordinates."""
    # Rect.fit can lose a line to floating-point rounding (e.g. at 720p).
    ds = pg.Rect(0, 0, min(bounds.width, bounds.height * 4 // 3),
                 min(bounds.height, bounds.width * 3 // 4))
    ds.center = bounds.center
    target = bounds if settings.widescreen and bounds.width > ds.width else ds
    # Resolution controls pixel density. Use the window aspect for the
    # camera so cycling modes cannot change the field of view.
    height = settings.resolution[1]
    if budget and settings.dynamic:
        height = budget.height(height)
    width = height * 4 // 3 if target == ds else round(height * target.w / target.h)
    return ds, target, (width, height)


def pointer(rect):
    x, y = pg.mouse.get_pos()
    if pg.mouse.get_pressed()[0] and rect.collidepoint(x, y):
        return (x - rect.left) * 256 // rect.width, (y - rect.top) * 192 // rect.height
    return -1, -1


def present(screen, frame, view):
    ds, target, requested = view
    pixels, size = frame
    picture = pg.image.frombuffer(pixels, size, 'BGRA')
    picture.set_alpha(None)
    # The native LCD is used when a 2D menu replaces the world. Preserve
    # its aspect ratio and keep it aligned with touch input.
    dest = target if size == requested else ds
    # Clear only the bars and scale straight into the window when SDL's
    # channel order matches. Avoid a full-size allocation and second blit.
    if dest.left or dest.right < screen.get_width():
        screen.fill('black', (0, 0, dest.left, screen.get_height()))
        screen.fill('black', (dest.right, 0, screen.get_width() - dest.right, screen.get_height()))
    if dest.top or dest.bottom < screen.get_height():
        screen.fill('black', (0, 0, screen.get_width(), dest.top))
        screen.fill('black', (0, dest.bottom, screen.get_width(), screen.get_height() - dest.bottom))
    if size != dest.size:
        if screen.get_bytesize() == 4 and screen.get_masks()[:3] == picture.get_masks()[:3]:
            pg.transform.scale(picture, dest.size, screen.subsurface(dest))
            return
        picture = pg.transform.scale(picture, dest.size)
    screen.blit(picture, dest)


def restart(core, storage, menu, action):
    # Reset is a fresh boot of the same cartridge, including its latest
    # battery-backed data. Never allocate or change slots on reset.
    storage.flush(core.snapshot())
    if action == 'reset':
        name = storage.active
    elif action == 'new':
        name = storage.create()
    else:
        name = menu.pending_save
    data = storage.read(name)
    core.close()
    core.start(data)
    storage.active, storage.previous = name, data
    storage.persist()
    menu.open(None)


def play(core, storage):
    pg.display.init()
    pg.font.init()
    desktop = pg.display.get_desktop_sizes()[0]
    modes = pg.display.list_modes()
    menu = Menu(storage, [desktop] + (modes if isinstance(modes, list) else []))
    overlay = Overlay(core.rom)
    window = create_window(desktop, storage.fullscreen)
    storage.persist()
    budget = RenderBudget()
    controls = Controls()
    core.start(storage.previous)
    accelerated = core.native_sdl and core.lib.player_display(window.id)
    queued = core.native_sdl and core.lib.player_audio_open()
    channel = None if queued else audio_output()
    timings = PerformanceLog(storage.file.with_name('performance.log'))
    timings.write(f'driver={pg.display.get_driver()} world_gpu={core.gpu} '
                  f'gpu_compositor={accelerated} queued_audio={queued}')
    if timings.file and core.native_sdl:
        status = core.lib.player_graphics_status().decode('utf-8', errors='replace')
        timings.write('graphics=' + ' '.join(status.splitlines()))
    paused_frame = pause_view = None
    try:
        skipped = False
        deadline = saved = time.monotonic()
        while True:
            action, buttons = controls.poll(menu.page)
            was_fullscreen = storage.fullscreen
            change = menu.press(action) if action else None
            if action == 'quit' or change == 'quit':
                break
            if change == 'display':
                apply_display(window, storage, was_fullscreen)
                budget = RenderBudget()
            elif change == 'volume':
                storage.persist()
            elif change in ('switch', 'new', 'reset'):
                restart(core, storage, menu, change)
                accelerated = core.native_sdl and core.lib.player_display(window.id)
                deadline = time.monotonic()

            # A resize or borderless toggle can invalidate SDL's old surface.
            screen = None if accelerated else window.get_surface()
            bounds = pg.Rect((0, 0), window.size) if accelerated else screen.get_rect()
            rendered_3d = False
            audio_low = False
            if menu.page:
                skipped = False
                if paused_frame is None:
                    timings.frames.clear()
                    core.audio.clear()
                    if queued:
                        core.lib.player_audio_stop(False)
                    elif channel is not None:
                        channel.stop()
                    # The surface may already have been invalidated by a
                    # resize. Recover the last frame from the paused core.
                    paused_frame = pg.Surface(bounds.size, depth=32)
                    if core.frame:
                        view = viewport(storage, bounds, budget)
                        if accelerated:
                            core.draw(view, paused_frame)
                        else:
                            present(paused_frame, core.frame, view)
                    paused_frame.fill((166, 166, 166), special_flags=pg.BLEND_RGB_MULT)
                # Always use the original frozen image, even after several
                # settings changes. No emulation or input reaches the game.
                redraw = action or pause_view is None or pause_view.get_size() != bounds.size
                if redraw:
                    pause_view = pg.Surface(bounds.size, depth=32)
                    dest = paused_frame.get_rect().fit(bounds)
                    if dest.size == paused_frame.get_size():
                        pause_view.blit(paused_frame, dest)
                    else:
                        pg.transform.scale(paused_frame, dest.size, pause_view.subsurface(dest))
                    overlay.draw(pause_view, menu)
                if accelerated:
                    core.lib.player_overlay(pause_view._pixels_address if redraw else None,
                                            *bounds.size, pause_view.get_pitch())
                else:
                    screen.blit(pause_view, (0, 0))
            else:
                paused_frame = pause_view = None
                view = viewport(storage, bounds, budget)
                started = time.monotonic()
                audio_low = core.run(buttons, pointer(view[0]), view[2], storage.volume if queued else None)
                if not queued:
                    audio_low = play_audio(channel, core.audio, storage.volume)
                emulated = time.monotonic()
                if emulated - saved >= 1:
                    storage.flush(core.snapshot())
                    saved = time.monotonic()
                # Catch up on emulation and audio after a slow frame. Skip
                # at most one consecutive scale/blit/flip, never game input.
                skipped = not skipped and time.monotonic() >= deadline + 1 / FPS
                if not skipped:
                    if accelerated:
                        rendered_3d = core.draw(view)
                    else:
                        present(screen, core.frame, view)
                        rendered_3d = core.frame[1] != ORIGINAL
            if not skipped and not accelerated:
                window.flip()
            deadline += 1 / FPS
            now = time.monotonic()
            if timings.file and not menu.page:
                timings.record(started, emulated, now, view[2], skipped, audio_low)
            if storage.dynamic and rendered_3d:
                budget.record(now - started, storage.resolution[1])
            if deadline < now - 0.05 or (audio_low and deadline > now):
                deadline = now
            time.sleep(max(0, deadline - now))
    finally:
        timings.close()
        if queued:
            core.lib.player_audio_stop(True)
        elif channel is not None:
            pg.mixer.quit()
        if core.loaded:
            try:
                storage.flush(core.snapshot())
            finally:
                # Destroy SDL renderer resources while the window still exists.
                core.close()


def main():
    try:
        folder, rom = game_data()
        storage = Storage(folder)
        core = Core(library(), rom)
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
