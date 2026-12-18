"""Install a local AppImage and register it with a single Steam profile."""

from contextlib import ExitStack
import hashlib
import json
import os
import sys
import shutil
import tempfile
import zlib
from pathlib import Path

import vdf

from standalone import package
from standalone.storage import Storage, replace


def profiles(home):
    """Deduplicate the SteamOS symlinks to the same userdata directory."""
    found = {}
    for root in (home / '.local/share/Steam', home / '.steam/root', home / '.steam/steam'):
        for config in (root / 'userdata').glob('*/config'):
            account = config.parent.name
            if account.isdecimal() and int(account) and config.is_dir():
                found.setdefault(account, config.resolve() / 'shortcuts.vdf')
    return found


def check_steam_closed():
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            running = proc.stat().st_uid == os.getuid() and (proc / 'comm').read_bytes().strip() == b'steam'
        except OSError:
            continue
        if running:
            raise RuntimeError('Choose Steam → Exit in Desktop Mode. Once Steam has closed, press Install again.')


def shortcut_bytes(original, folder, title):
    """Return the shortcuts file and the unsigned ID Steam uses for artwork."""
    exe = folder / package.GAME
    try:
        doc = vdf.binary_loads(original) if original is not None else {'shortcuts': {}}
        entries = doc['shortcuts']
        if not isinstance(entries, dict) or (original is not None and vdf.binary_dumps(doc) != original):
            raise ValueError
        if any(not key.isdecimal() or not isinstance(item, dict) for key, item in entries.items()):
            raise ValueError
    except (KeyError, TypeError, ValueError, SyntaxError) as exc:
        raise ValueError('Steam shortcuts could not be read safely. The original file was left intact.') from exc
    quoted = f'"{exe}"'
    # Steam stores the high-bit-set shortcut ID as a signed 32-bit integer.
    appid = (zlib.crc32((quoted + title).encode()) | 0x80000000) - (1 << 32)
    for entry in entries.values():
        fields = {k.lower(): value for k, value in entry.items()}
        if fields.get('exe', '').strip('"') == str(exe):
            # Steam may have assigned another ID or the user renamed the game.
            if not isinstance(fields.get('appid'), int):
                raise ValueError('The existing Steam shortcut has no valid app ID.')
            return original, fields['appid'] & 0xffffffff
        if fields.get('appid') == appid:
            raise ValueError('Another Steam shortcut already uses this ID. No shortcuts were changed.')
    index = max(map(int, entries), default=-1) + 1
    entries[str(index)] = dict(
        appid=appid, AppName=title, Exe=quoted, StartDir=f'"{folder}"',
        icon=str(folder / '1screenhgss.png'), ShortcutPath='', LaunchOptions='',
        IsHidden=0, AllowDesktopConfig=1, AllowOverlay=1, OpenVR=0,
        Devkit=0, DevkitGameID='', DevkitOverrideAppID=0, LastPlayTime=0,
        FlatpakAppID='', sortas='', tags={})
    return vdf.binary_dumps(doc), appid & 0xffffffff


MANIFEST = json.loads(Path(__file__).with_name('artwork.json').read_text())
ARTWORK = (Path(__file__).with_name('artwork') if getattr(sys, 'frozen', False)
           else Path(__file__).resolve().parents[1] / 'dist-gui/artwork')
SLOTS = {'portrait': 'p', 'landscape': '', 'hero': '_hero', 'logo': '_logo', 'icon': '_icon'}


def upgrade_image(destination, source, previous, rollback, shared_icon=None):
    """Only replace exact copies of the artwork shipped by previous installers."""
    if destination.is_symlink() or not destination.is_file():
        return
    old = destination.read_bytes()
    if hashlib.sha256(old).hexdigest() == previous or old == shared_icon:
        replace(destination, source.read_bytes())
        rollback.callback(replace, destination, old)


def add_artwork(grid, appid, game, rollback):
    """A custom image in any supported format takes precedence."""
    grid.mkdir(exist_ok=True)
    occupied = {}
    for path in grid.iterdir():
        if path.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp', '.ico', '.tga'):
            occupied.setdefault(path.stem.lower(), []).append(path)
    for name, suffix in SLOTS.items():
        stem = f'{appid}{suffix}'
        destination = grid / (stem + '.png')
        source = ARTWORK / game / (name + '.png')
        if stem in occupied:
            if occupied[stem] == [destination]:
                upgrade_image(destination, source, MANIFEST[game][name]['previous'], rollback)
            continue
        with source.open('rb') as src, destination.open('xb') as dst:
            rollback.callback(destination.unlink, missing_ok=True)
            shutil.copyfileobj(src, dst)


def read_shortcuts(path):
    if path.is_symlink():
        raise ValueError('Cannot safely update a linked shortcuts.vdf.')
    return path.read_bytes() if path.exists() else None


def install(home, shortcuts, rom, icon):
    """Stage the game before changing Steam. Keep existing settings and saves."""
    check_steam_closed()
    code = rom[12:16]
    game = {b'IPK': 'HeartGold', b'IPG': 'SoulSilver'}[code[:3]]
    title = f'Pokémon {game} (1ScreenHGSS)'
    folder = home / 'Games' / '1ScreenHGSS' / game
    exe = folder / package.GAME
    marker = folder / '.1screenhgss'
    original = read_shortcuts(shortcuts)
    updated, appid = shortcut_bytes(original, folder, title)
    folder.parent.mkdir(parents=True, exist_ok=True)
    existing = folder.exists()
    if folder.is_symlink() or (existing and (
            not marker.is_file() or marker.read_bytes() != code or exe.is_symlink())):
        raise FileExistsError(f'Move the existing {folder} folder first to keep its saves safe.')
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp) / game
        package.build(stage, rom)
        settings = Storage(stage)
        settings.resolution = (1280, 800)
        settings.widescreen = settings.fullscreen = True
        settings.persist()
        (stage / marker.name).write_bytes(code)
        shortcut_icon = folder / '1screenhgss.png'
        artwork_icon = ARTWORK / game / 'icon.png'
        shutil.copyfile(artwork_icon, stage / shortcut_icon.name)
        check_steam_closed()
        if read_shortcuts(shortcuts) != original:
            raise RuntimeError('Steam shortcuts changed. Please press Install again.')
        if updated != original and original is not None:
            replace(shortcuts.with_name('shortcuts.vdf.1screenhgss.bak'), original)
        with ExitStack() as rollback:
            add_artwork(shortcuts.parent / 'grid', appid, game, rollback)
            if existing:
                upgrade_image(shortcut_icon, artwork_icon, MANIFEST[game]['icon']['previous'],
                              rollback, icon.read_bytes())
                previous = Path(tmp) / 'previous.AppImage'
                if exe.exists():
                    os.link(exe, previous)
                (stage / package.GAME).replace(exe)
                if previous.exists():
                    rollback.callback(previous.replace, exe)
                else:
                    rollback.callback(exe.unlink)
            else:
                stage.rename(folder)
                rollback.callback(folder.rename, stage)
            if updated != original:
                replace(shortcuts, updated)
            rollback.pop_all()
    return title
