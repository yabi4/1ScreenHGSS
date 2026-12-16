"""Wrap exactly the bytes returned by onescreen.rom.patch in a local player."""

import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from standalone.storage import Storage

SUFFIX = {'win32': '.exe', 'darwin': '.app'}.get(sys.platform, '.AppImage')
GAME = '1ScreenHGSS' + SUFFIX
TRAILER = struct.Struct('<8sQQ')
MAGIC = b'1SGAME01'


def template():
    base = Path(sys._MEIPASS) if getattr(sys, 'frozen', False) else (
        Path(__file__).resolve().parents[1] / 'dist-gui')
    path = base / 'player' / 'template.zip'
    if not path.is_file():
        raise FileNotFoundError('Missing player. Run python tools/build_exe.py first.')
    return path


def embed(player, dest, rom, windows):
    # Keep the Windows PyInstaller archive at the end of the file so its
    # bootloader never searches the game data for its own archive signature.
    with player.open('rb') as src, dest.open('wb') as out:
        if windows:
            src.seek(-88, os.SEEK_END)  # PyInstaller 6 CArchive cookie
            magic, size = struct.unpack('!8sI', src.read(12))
            offset = player.stat().st_size - size
            if magic != b'MEI\014\013\012\013\016' or offset <= 0:
                raise ValueError('Invalid Windows player archive.')
            src.seek(0)
            out.write(src.read(offset))
        else:
            # The Linux runtime mounts only the SquashFS portion.
            shutil.copyfileobj(src, out)
        offset = out.tell()
        out.write(rom)
        if windows:
            shutil.copyfileobj(src, out)
        out.write(TRAILER.pack(MAGIC, offset, len(rom)))
    dest.chmod(0o755)


def read_embedded(exe):
    with exe.open('rb') as f:
        end = f.seek(-TRAILER.size, os.SEEK_END)
        marker, offset, size = TRAILER.unpack(f.read())
        if marker != MAGIC or offset + size > end:
            raise ValueError('Missing or damaged game. Rebuild with Standalone.')
        f.seek(offset)
        return f.read(size)


def game_data():
    if sys.platform == 'darwin':
        bundle = Path(sys.executable).parents[2]
        return bundle.parent, (bundle / 'Contents/Resources/game.nds').read_bytes()
    exe = Path(os.environ['APPIMAGE'] if sys.platform == 'linux' else sys.executable)
    return exe.parent, read_embedded(exe)


def build(folder, rom):
    player = template()
    if folder.exists():
        raise FileExistsError(f'{folder.name} already exists. Move it first to keep its saves.')
    with tempfile.TemporaryDirectory(dir=folder.parent) as work:
        stage = Path(work) / 'game'
        stage.mkdir()
        dest = stage / GAME
        if sys.platform == 'darwin':
            subprocess.run(['ditto', '-x', '-k', player, stage], check=True)
            (dest / 'Contents/Resources/game.nds').write_bytes(rom)
            subprocess.run(['codesign', '--force', '--sign', '-', dest], check=True)
        else:
            with ZipFile(player) as archive:
                binary = Path(archive.extract('player', work))
            embed(binary, dest, rom, sys.platform == 'win32')
        Storage(stage)
        stage.rename(folder)
