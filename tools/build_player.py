"""Build a ROM-free player template on the patcher's own platform."""

import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pygame
from appimage import ROOT, appimage
from build_renderer import build_renderer


def build_player(out, system, arch, icon):
    work = out / 'work' / 'game'
    work.mkdir(parents=True, exist_ok=True)
    template = out / 'player' / 'template.zip'
    template.parent.mkdir(exist_ok=True)
    core, source = build_renderer(work, system)
    # Check native dependencies and every player entry point on the target
    # OS before freezing. A separate process releases the DLL on Windows.
    subprocess.run([sys.executable, '-c',
                    'import pygame, sys; from standalone.core import Core; Core(sys.argv[1], b"")',
                    core], cwd=ROOT, check=True)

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
        '--add-data', f'{source}{sep}.',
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
