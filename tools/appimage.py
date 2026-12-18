"""Build type-2 AppImages from a frozen executable and uruntime."""

import hashlib
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / 'dist-gui' / 'cache'
RUNTIMES = {
    'x86_64': '95fcae18298788ee08e8fc29c4e33ac85dcd2b01fb631dda33d60b8ab8e5b4a5',
    'aarch64': '48dbb5d7ff4bdfdbfbfaf675e6ab21fa6646df693915c066a7443576967045e1',
}


def download(url, digest):
    """Cache build inputs. Never run a download with a mismatched checksum."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / url.rsplit('/', 1)[1]
    if not path.exists():
        request = urllib.request.Request(url, headers={
            'User-Agent': '1ScreenHGSS (https://github.com/yabi4/1ScreenHGSS)'
        })
        with urllib.request.urlopen(request, timeout=90) as source:
            data = source.read()
    else:
        data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f'Unexpected SHA-256 for {url}. Check the release and {path}.')
    if not path.exists():
        path.write_bytes(data)
    return path


def appimage(executable, output, arch, title):
    arch = 'aarch64' if arch == 'arm64' else arch
    runtime = download('https://github.com/VHSgunzo/uruntime/releases/download/'
                       f'v0.8.5/uruntime-appimage-squashfs-lite-{arch}', RUNTIMES[arch])
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / 'AppDir'
        root.mkdir()
        shutil.copyfile(executable, root / 'AppRun')
        (root / 'AppRun').chmod(0o755)
        shutil.copyfile(ROOT / 'assets/1screenhgss.png', root / '1screenhgss.png')
        (root / '.DirIcon').symlink_to('1screenhgss.png')
        (root / '1screenhgss.desktop').write_text(
            f'[Desktop Entry]\nType=Application\nName={title}\nExec=AppRun\n'
            'Icon=1screenhgss\nTerminal=false\nCategories=Game;\n', encoding='utf-8')
        image = Path(tmp) / 'app.squashfs'
        subprocess.run(['mksquashfs', root, image, '-all-root', '-noappend',
                        '-no-progress', '-no-xattrs', '-comp', 'gzip'], check=True)
        with output.open('wb') as dest, image.open('rb') as src:
            dest.write(runtime.read_bytes())
            shutil.copyfileobj(src, dest)
        output.chmod(0o755)
