"""Freeze the Linux player without overriding the host graphics driver's runtime."""
import sys
from pathlib import Path

root = Path(SPECPATH).parent
core, source, font = sys.argv[1:]
a = Analysis(
    [str(root / 'standalone/game.py')],
    pathex=[str(root)],
    binaries=[(core, '.')],
    datas=[(source, '.'), (str(root / 'docs/STANDALONE.md'), '.'),
           (str(root / 'assets/1screenhgss.png'), '.'), (font, 'pygame')],
)
# Mesa and its shader compiler load in this same process. A libstdc++ from
# the build machine can lack the GLIBCXX symbols the installed driver needs.
host_runtime = {'libstdc++.so.6', 'libgcc_s.so.1'}
a.binaries = [entry for entry in a.binaries if Path(entry[0]).name not in host_runtime]
exe = EXE(PYZ(a.pure), a.scripts, a.binaries, a.datas, [], name='1ScreenHGSS', console=True)
