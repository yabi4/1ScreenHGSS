"""Portable settings and raw HGSS cartridge saves, always beside the game."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

SAVE_BYTES = 512 * 1024
ORIGINAL = (256, 192)
VOLUMES = (0, 25, 50, 100)


def replace(path, data):
    f = NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(f.name)
    try:
        with f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


class Storage:
    def __init__(self, folder):
        self.directory = folder / 'saves'
        self.directory.mkdir(exist_ok=True)
        self.file = folder / 'settings.json'
        try:
            values = json.loads(self.file.read_text(encoding='utf-8'))
        except (FileNotFoundError, ValueError):
            values = {}
        if not isinstance(values, dict):
            values = {}
        volume = values.get('volume')
        # Keep the two-wave setting from the first 0.5 preview without raising the volume.
        if volume == 75:
            volume = 50
        self.volume = volume if type(volume) is int and volume in VOLUMES else 100
        self.dynamic = values.get('dynamic') is not False
        self.fullscreen = values.get('fullscreen') is True
        self.widescreen = values.get('widescreen') is True
        resolution = values.get('resolution')
        self.resolution = tuple(resolution) if (
            isinstance(resolution, list) and len(resolution) == 2 and
            all(type(n) is int and n > 0 for n in resolution)) else ORIGINAL
        names = self.names()
        self.active = values.get('save')
        if self.active not in names:
            self.active = names[0] if names else self.create()
        self.previous = self.read(self.active)
        self.persist()

    def names(self):
        return sorted((p.name for p in self.directory.iterdir()
                       if p.suffix.lower() == '.sav' and not p.is_symlink()
                       and p.is_file() and p.stat().st_size == SAVE_BYTES), key=str.casefold)

    def create(self):
        slot = 1
        while True:
            path = self.directory / f'Save {slot:02d}.sav'
            try:
                with path.open('xb') as f:
                    f.write(b'\xff' * SAVE_BYTES)
                return path.name
            except FileExistsError:
                slot += 1

    def read(self, name):
        if name not in self.names():
            raise ValueError('Choose a 512 KiB .sav from the saves folder.')
        return (self.directory / name).read_bytes()

    def persist(self):
        values = dict(save=self.active, resolution=self.resolution, volume=self.volume,
                      widescreen=self.widescreen, fullscreen=self.fullscreen, dynamic=self.dynamic)
        replace(self.file, (json.dumps(values, indent=2) + '\n').encode())

    def flush(self, data):
        if data == self.previous:
            return
        if len(data) != SAVE_BYTES or self.read(self.active) != self.previous:
            raise ValueError('Save changed outside the game. Refusing to overwrite it.')
        replace(self.directory / self.active, data)
        self.previous = data
