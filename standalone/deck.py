"""Install a local AppImage and register it with a single Steam profile."""

import os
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
    """Keep existing entries byte-for-byte, including users' launch options."""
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
            return original
        if fields.get('appid') == appid:
            raise ValueError('Another Steam shortcut already uses this ID. No shortcuts were changed.')
    index = max(map(int, entries), default=-1) + 1
    entries[str(index)] = dict(
        appid=appid, AppName=title, Exe=quoted, StartDir=f'"{folder}"',
        icon=str(folder / '1screenhgss.png'), ShortcutPath='', LaunchOptions='',
        IsHidden=0, AllowDesktopConfig=1, AllowOverlay=1, OpenVR=0,
        Devkit=0, DevkitGameID='', DevkitOverrideAppID=0, LastPlayTime=0,
        FlatpakAppID='', sortas='', tags={})
    return vdf.binary_dumps(doc)


def read_shortcuts(path):
    if path.is_symlink():
        raise ValueError('Cannot safely update a linked shortcuts.vdf.')
    return path.read_bytes() if path.exists() else None


def install(home, shortcuts, rom, icon):
    """Stage the game before changing Steam. Updates replace only the AppImage."""
    check_steam_closed()
    code = rom[12:16]
    game = {b'IPK': 'HeartGold', b'IPG': 'SoulSilver'}[code[:3]]
    title = f'Pokémon {game} (1ScreenHGSS)'
    folder = home / 'Games' / '1ScreenHGSS' / game
    exe = folder / package.GAME
    marker = folder / '.1screenhgss'
    original = read_shortcuts(shortcuts)
    updated = shortcut_bytes(original, folder, title)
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
        shutil.copyfile(icon, stage / '1screenhgss.png')
        check_steam_closed()
        if read_shortcuts(shortcuts) != original:
            raise RuntimeError('Steam shortcuts changed. Please press Install again.')
        if updated != original and original is not None:
            replace(shortcuts.with_name('shortcuts.vdf.1screenhgss.bak'), original)
        previous = Path(tmp) / 'previous.AppImage'
        if existing:
            if exe.exists():
                os.link(exe, previous)
            (stage / package.GAME).replace(exe)
        else:
            stage.rename(folder)
        try:
            if updated != original:
                replace(shortcuts, updated)
        except OSError:
            if not existing:
                folder.rename(stage)
            elif previous.exists():
                previous.replace(exe)
            else:
                exe.unlink()
            raise
    return title
