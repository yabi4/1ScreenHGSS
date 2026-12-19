"""Exercise a freshly patched overlay 12 with Unicorn.

    python tools/check_battle_grid.py path/to/patched.nds

Uses the cartridge's cursor callbacks, templates and input dispatch. Stub only
the battler lookup, sprite placement and sound. No ROM data is saved.
"""

import struct
import sys

import ndspy.rom

from emu_hook import Hook, signed


def check(path):
    rom = ndspy.rom.NintendoDSRom.fromFile(path)
    ov = rom.loadArm9Overlays([12])[12]
    h = Hook()
    # Use the payload as installed, including the ROM's addresses and labels.
    start = rom.arm9.index(struct.pack("<4sI", b"1SGS", h.meta["payload_version"]))
    h.write(h.load, rom.arm9[start:start + h.meta["size"]])
    h.write(ov.ramAddress, ov.data)
    poll = ov.ramAddress + ov.data.index(bytes.fromhex("70b5184e051c321c513aaa56"))
    system = h.r32(poll + 0x6C)
    bi = h.alloc(0x6F8)
    cursor = bi + 0x6DC
    saved = h.alloc(4)
    sounds = []

    def target(offset):
        site = poll + offset
        disp = ((h.r16(site) & 0x7FF) << 12) | ((h.r16(site + 2) & 0x7FF) << 1)
        return site + 4 + (disp ^ 0x400000) - 0x400000

    assert target(0x22) == h.var("OneScreen_BattleActivate")
    assert target(0x11E) == h.var("OneScreen_BattleGrid")
    for offset in (0x98, 0xA0, 0xF0):
        h.stub(target(offset), lambda *_: 0)
    h.stub(target(0xA4), lambda *_: saved)
    h.stub(target(0x164), lambda _, sound, *args: sounds.append(sound))

    def press(key):
        h.w32(system + 0x48, key)
        return signed(h.call(poll, bi))

    def reset(menu, x, y):
        h.w8(bi + 0x68B, menu)
        h.write(cursor, bytes(5))
        h.write(saved, bytes([x, y]))
        sounds.clear()

    # Fresh key on the very first poll, including every FIGHT alias.
    coords = [(1, 0), (0, 1), (2, 1), (1, 1)]
    for menu in (1, 2, 3, 4, 7, 8, 19, 20):
        for x in range(3):
            reset(menu, x, 0)
            assert press(1) == 0
        for cmd, (x, y) in enumerate(coords):
            for key, dest in zip((32, 16, 64, 128), (
                    (0, 1, 0, 2), (0, 1, 1, 3), (2, 3, 0, 2), (2, 3, 1, 3))[cmd]):
                reset(menu, x, y)
                assert press(key) == -1
                assert len(sounds) == int(cmd != dest)
                assert press(1) == dest, (menu, cmd, key, dest)

    reset(1, 2, 1)
    h.w32(system + 0x38, 1)  # held from dialogue, no fresh A
    assert press(0) == -1 and h.r8(cursor) == 1 and not sounds
    assert press(2) == -1
    assert press(1) == 2
    reset(2, 1, 0)
    h.w8(bi + 0x68F, 1)
    assert press(2) == 3  # second battler can cancel
    reset(5, 0, 0)
    assert press(16) == -1 and press(1) == 0
    reset(11, 0, 0)
    assert press(0) == -1 and h.r8(cursor) == 0  # move menu retains retail logic
    # French Safari asks about the Trainer on one line. Draw every command
    # and wipe it, checking the prompt tiles survive even under BALL's band.
    if bytes(rom.idCode) in (b"IPGF", b"IPKF"):
        rows = [0x06004000 + (31 + 27 * i) * 32 for i in range(4)]
        prompt = b"\x55" * (17 * 32)
        for row in rows:
            h.write(row, prompt + bytes(10 * 32))
        for choice in range(5):
            h.call("OneScreen_BattleMenu", 0x60 | choice)
            for row in rows:
                assert h.read(row, len(prompt)) == prompt, (choice, hex(row))
            menu = b"".join(h.read(row + len(prompt), 10 * 32) for row in rows)
            assert menu != bytes(len(menu))
            assert (menu == b"\xff" * len(menu)) == (choice == 4)
    print("Battle grid passed on", bytes(rom.idCode).decode())


if __name__ == "__main__":
    check(sys.argv[1])
