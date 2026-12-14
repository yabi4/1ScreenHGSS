"""Build a ROM-free player template on the patcher's own platform."""

import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pygame
from appimage import ROOT, appimage, download

VERSION = 'v1.4.0'
CORES = {
    'linux-x86_64': 'ca6b0be914a9d3f822a885547879b279e3fa25326e41d0dc9b8a670fc79df0d0',
    'linux-arm64': '54c45095e0798402971298ef3f80d38b1ab78431dd25e948cf97714cb0b91847',
    'macos-arm64': 'c02b8031408687091be8f86b2944ff6a29a4c65305828748d407a9daa7d18056',
    'macos-x86_64': 'cdc8497c8945f193ae2af620e954e305bff6d176bf50acc0b06a058fbfa5c9ac',
    'win32-x86_64': 'f03af0318fee91a83880f438b369a1368fea6b5c1524a09dde849ca8fa68603f',
}


def build_player(out, system, arch, icon):
    target = f'{"win32" if system == "windows" else system}-{arch}'
    name = f'melondsds_libretro-{target}-Release'
    archive = download(f'https://github.com/JesseTG/melonds-ds/releases/download/'
                       f'{VERSION}/{name}.zip', CORES[target])
    work = out / 'work' / 'game'
    work.mkdir(parents=True, exist_ok=True)
    template = out / 'player' / 'template.zip'
    template.parent.mkdir(exist_ok=True)
    suffix = {'macos': '.dylib', 'windows': '.dll'}.get(system, '.so')
    core = work / ('melondsds_libretro' + suffix)
    license_file = work / 'melondsds-LICENSE.txt'
    with ZipFile(archive) as z:
        for file in (core, license_file):
            file.write_bytes(z.read(f'{name}/cores/{file.name}'))

    flags = ['--onefile', '--windowed']
    if system == 'macos':
        flags = ['--onedir', '--windowed', '--osx-bundle-identifier', 'io.github.yabi4.onescreenhgss.game']
    font = Path(pygame.__file__).parent / pygame.font.get_default_font()
    sep = os.pathsep
    subprocess.run([
        sys.executable, '-m', 'PyInstaller', '--clean', '--noconfirm', *flags,
        '--name', '1ScreenHGSS', '--paths', ROOT,
        '--workpath', work / 'build', '--distpath', work, '--specpath', work,
        '--add-binary', f'{core}{sep}.',
        '--add-data', f'{license_file}{sep}.',
        '--add-data', f'{ROOT / "docs/STANDALONE.md"}{sep}.',
        '--add-data', f'{ROOT / "assets/1screenhgss.png"}{sep}.',
        '--add-data', f'{font}{sep}pygame',
        *(['--icon', icon] if icon else []),
        ROOT / 'standalone/game.py',
    ], cwd=ROOT, check=True)
    if system == 'linux':
        appimage(work / '1ScreenHGSS', work / '1ScreenHGSS.AppImage', arch, '1ScreenHGSS')
    if system == 'macos':
        template.unlink(missing_ok=True)
        subprocess.run(['ditto', '-c', '-k', '--keepParent', work / '1ScreenHGSS.app',
                        template], check=True)
    else:
        # Keep the outer PyInstaller build from treating an embedded PE or
        # ELF executable as one of the patcher's own dynamic libraries.
        with ZipFile(template, 'w') as z:
            z.write(work / ('1ScreenHGSS.exe' if system == 'windows' else '1ScreenHGSS.AppImage'),
                    'player')
    return template
