"""Build FullDex's desktop renderer and our single-game host adapter."""

import hashlib
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path
from zipfile import ZipFile

import pygame
from appimage import CACHE, ROOT, download

REVISION = 'd13ee949642113e8871d70e11a21832c0d170e0e'
SOURCES = ('melonDS', 'frontend/merged.h', 'frontend/gpucompose.h', 'frontend/platform.cpp', 'frontend/host.h',
           'tools/switch/embed.cmake', 'LICENSE', 'NOTICE')
SOURCE_HASH = '33a54ba62b5e593074749423e4b8e9737846c494a3bb1f6438e1a8e8e79b8b8d'


def sources(tmp):
    """Materialize only the core, compositor and their build inputs."""
    archive = CACHE / f'fulldex-{REVISION}-gpu.zip'
    if not archive.exists():
        repo = tmp / 'repo'

        def git(*args):
            subprocess.run(['git', '-c', 'core.autocrlf=false', '-c', 'core.eol=lf', *args],
                           cwd=repo, check=True)

        repo.mkdir()
        git('init', '-q')
        git('remote', 'add', 'origin', 'https://github.com/mamesj/fulldex.git')
        git('fetch', '--depth=1', '--filter=blob:none', 'origin', REVISION)
        git('sparse-checkout', 'set', '--no-cone', *('/' + p for p in SOURCES))
        git('checkout', '--detach', REVISION)
        CACHE.mkdir(parents=True, exist_ok=True)
        # Sparse checkout batches the required blobs. Archive the commit
        # itself with LF endings (FullDex specifies text=auto) to keep the
        # source hash identical on Windows, macOS and Linux.
        git('archive', '--format=zip', '-o', str(archive), REVISION, '--', *SOURCES)

    # Hash the files themselves so ZIP timestamps and compression don't matter.
    with ZipFile(archive) as z:
        digest = hashlib.sha256()
        for name in sorted(z.namelist()):
            if not name.endswith('/'):
                digest.update(name.encode() + b'\0' + hashlib.sha256(z.read(name)).digest())
        if digest.hexdigest() != SOURCE_HASH:
            raise ValueError(f'Unexpected FullDex sources in {archive} ({digest.hexdigest()})')
        z.extractall(tmp / 'fulldex')
    return archive


def build_renderer(work, system):
    sdl = download('https://github.com/libsdl-org/SDL/releases/download/release-2.32.10/'
                   'SDL2-2.32.10.tar.gz',
                   '5f5993c530f084535c65a6879e9b26ad441169b3e25d789d83287040a9ca5165')
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        archive = sources(tmp)
        # SetThreaded wakes the worker before its first RenderFrame. Treat
        # that initial blank frame as identical, so a restarted console
        # never draws the static polygon list left by the previous session.
        header = tmp / 'fulldex/melonDS/src/GPU3D_Soft.h'
        source = header.read_text()
        if source.count('bool FrameIdentical;') != 1:
            raise ValueError('Check the initial threaded frame in GPU3D_Soft.h')
        header.write_text(source.replace('bool FrameIdentical;', 'bool FrameIdentical = true;'))
        with tarfile.open(sdl) as tar:
            headers = [m for m in tar if m.name.startswith('SDL2-2.32.10/include/')]
            tar.extractall(tmp, members=headers, filter='data')

        # Use the same SDL instance as pygame so the GL worker can share the
        # initialized video driver. macOS uses the CPU rasterizer.
        package = Path(pygame.__file__).parent
        options = []
        if system == 'windows':
            options = ['-DCMAKE_C_COMPILER=gcc', '-DCMAKE_CXX_COMPILER=g++',
                       '-DCMAKE_ASM_COMPILER=gcc', f'-DPYGAME_SDL={package.as_posix()}/SDL2.dll']
        elif system == 'linux':
            library = next((package.parent / 'pygame_ce.libs').glob('libSDL2-*.so*'))
            options = [f'-DPYGAME_SDL={library}']
        build = tmp / 'build'
        subprocess.run(['cmake', '-S', ROOT / 'standalone/native', '-B', build, '-G', 'Ninja',
                        '-DCMAKE_BUILD_TYPE=Release', f'-DFULLDEX={tmp.as_posix()}/fulldex',
                        f'-DSDL_HEADERS={tmp.as_posix()}/SDL2-2.32.10/include', *options], check=True)
        subprocess.run(['cmake', '--build', build, '--parallel', str(min(os.cpu_count() or 2, 8)),
                        '--target', 'onescreen_nds'], check=True)
        suffix = {'macos': '.dylib', 'windows': '.dll'}.get(system, '.so')
        binary = 'onescreen_nds' + suffix
        shutil.copyfile(build / binary, work / binary)
    return work / binary, archive
