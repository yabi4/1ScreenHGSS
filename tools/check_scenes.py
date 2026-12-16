"""Run the patched IPGF scene routines with Unicorn.

    python tools/check_scenes.py path/to/patched.nds

Offsets below are relative to the French overlays. Stub graphics, audio,
touch sampling and animation timing. Read the actual installed label tiles.
"""
import struct
import sys

import ndspy.rom

from emu_hook import Hook


def egg(h, base):
    menu = h.alloc(0x60)
    h.w32(menu + 16, h.alloc(4))
    system = h.r32(base + 0x1C10)
    touch = -1
    for addr in (base + 0x1A28, 0x0201BC28, 0x02022CC8, 0x0200DCE8,
                 0x0200DDB8, 0x0200604C, 0x0200DC4C):
        h.stub(addr, lambda *_: 0)
    h.stub(0x02025224, lambda *_: touch)
    h.stub(base + 0x1C14, lambda *_: 1)

    window = h.alloc(16)
    printer = h.alloc(16)
    h.w32(printer + 4, window)
    h.write(window + 4, bytes([1, 2, 19, 27, 4, 14, 59, 0]))
    draws = []
    h.stub(0x020204FC, lambda _, *args: draws.append(args))
    h.call("OneScreen_EggFocus", printer, 8, 16, 0)
    assert not draws
    h.call("OneScreen_EggFocus", printer, 8, 16, 1)
    h.w8(window + 10, 60)
    h.call("OneScreen_EggFocus", printer, 8, 16, 0)
    assert draws == [(printer, 8, 16, 1), (printer, 8, 16, 0)]

    def pixels():
        return b"".join(h.read(0x06004000 + (59 + 24 + row * 27) * 32, 96)
                        for row in range(4))

    def poll(key):
        h.w32(system + 0x48, key)
        return h.call(base + 0x1958, menu)

    for key, expected in ((1, 1), (2, 2), (0, 2)):
        h.call(base + 0x1908, menu, 2, 3)
        yes = pixels()
        assert len(set(yes)) > 2
        assert poll(128) == 0
        no = pixels()
        assert yes != no and h.r8(menu + 25) == 2
        assert poll(64) == 0 and pixels() == yes
        touch = -1 if key else 1
        assert poll(key) == 0
        assert pixels() == (yes if expected == 1 else no)
        assert poll(0) == expected
        assert pixels() == b"\xff" * 384


def certificates(h, base):
    work, state = h.alloc(0x100), h.alloc(4)
    h.stub(0x02007290, lambda *_: work)
    h.stub(0x0200FA24, lambda *_: 0)
    system = h.r32(base + 0x21C)
    for button in (1, 2):
        h.w32(system + 0x48, 0)
        h.w32(work + 0x40, 0)
        h.w32(state, 2)
        for _ in range(61):
            h.call(base + 0xEC, 0, state)
            assert h.r32(state) != 3
        assert h.r32(state) == 4 and h.r16(work + 0x40) == 0
        h.w32(system + 0x48, button)
        h.call(base + 0xEC, 0, state)
        assert h.r32(state) == 5


def credits(h, base):
    request = h.alloc(4)
    system = h.r32(base + 0x1000)
    power = 0x04000304
    h.w16(power, 0x203)
    h.w8(system + 9, 1)
    for i in range(6):
        if i in (1, 4):
            h.call("OneScreen_Toggle")
        h.w16(request, 1)
        h.call(base + 0xFDC, 0, request)
        assert h.r16(request) == 0 and h.r8(system + 9) == i % 2
        assert h.r16(power) == (0x8203 if 1 <= i < 4 else 0x203)


POWER = 0x04000304


def mailbox(h, base):
    # Run the real dispatcher, replacing handlers with their observed returns.
    dispatch = base + 0x994
    table = h.r32(dispatch + 0x3C)
    app, state = h.alloc(16), h.alloc(4)
    h.w16(POWER, 0x8203)
    for old, new, power in ((14, 17, 0x8203), (14, 9, 0x8203), (14, 15, 0x203),
                            (15, 15, 0x203), (15, 4, 0x203), (4, 16, 0x203),
                            (16, 9, 0x8203), (9, 25, 0x8203)):
        h.w32(state, old)
        handler = h.alloc(4)
        h.w32(table + old * 4, handler + 1)
        h.write(handler, struct.pack("<HH", 0x2000 + new, 0x4770))
        assert h.call(dispatch, app, state) == (new != 25)
        assert h.r32(state) == new and h.r16(POWER) == power


def call_target(h, addr):
    hi, lo = h.r16(addr), h.r16(addr + 2)
    assert hi >> 11 == 30 and lo >> 11 == 31
    offset = (hi & 2047) << 12 | (lo & 2047) << 1
    return addr + 4 + (offset ^ 0x400000) - 0x400000


def phone(h, base):
    sprites = []
    h.stub(0x02024830, lambda _, obj, show, *_args: sprites.append((obj, show)))
    # Dim for speech, show replies, resume speech, return to contacts.
    for offset, visible in ((0x8D30, 1), (0xABF0, 0), (0xAC2E, 1), (0x8D30, 0)):
        h.call(call_target(h, base + offset), 123, visible)
        assert sprites[-1] == (123, visible)
        assert h.r16(POWER) == (0 if visible else 0x8000)


def detail(h, base, offset, active=None):
    keys = h.r32(h.var("OneScreen_Config"))
    state = h.alloc(4)
    h.stub(0x02007290, lambda _, manager, *_args: manager + 1)
    hook = call_target(h, base + offset)
    h.w16(POWER, 0x8203)
    h.w32(keys + 0x10, 4)
    if active is not None:
        h.call(hook, 10, state)
        assert h.r16(POWER) == 0x8203
        h.w32(state, active)
    for key, power in ((4, 0x203), (0, 0x203), (1, 0x203), (4, 0x8203)):
        h.w32(keys + 0x10, key)
        assert h.call(hook, 10, state) == 11
        assert h.r16(POWER) == power


def pal_pad(h, base):
    keys = h.r32(h.var("OneScreen_Config"))
    hook = call_target(h, base + 0xDA)
    state, work = h.alloc(4), h.alloc(4)
    h.stub(0x02007290, lambda *_: work)
    h.w16(POWER, 0x8203)
    h.w32(keys + 0x10, 4)
    for screen, transition, power in ((1, 0, 0x8203), (4, 0, 0x203), (1, 1, 0x8203)):
        h.w32(work, screen)
        h.w32(state, transition)
        assert h.call(hook, 10, state) == work
        assert h.r16(POWER) == power


def radar(h, base):
    keys = h.r32(h.var("OneScreen_Config"))
    hook = call_target(h, base + 0x758)
    h.stub(0x02050590, lambda _, busy, *_args: busy)
    h.stub(0x0203E13C, lambda *_: 1)
    h.stub(0x02007234, lambda _, task, *_args: task)
    h.w16(POWER, 0x8203)
    h.w32(keys + 0x10, 4)
    assert h.call(hook, 1) == 1 and h.r16(POWER) == 0x8203
    assert h.call(hook, 0) == 0 and h.r16(POWER) == 0x203
    h.w32(keys + 0x10, 0x20)
    assert h.call(hook, 0) == 0 and h.r16(POWER) == 0x8203
    h.w16(POWER, 0x203)
    assert h.call(call_target(h, base + 0xF6), 77) == 77
    assert h.r16(POWER) == 0x8203


def check(path):
    rom = ndspy.rom.NintendoDSRom.fromFile(path)
    cases = [(95, egg), (78, certificates), (76, credits), (103, mailbox),
             (101, phone), (28, radar), (51, detail, 0x2D6, 1),
             (122, detail, 0x2A62), (43, pal_pad),
             (58, detail, 0x68, 2), (110, detail, 0x78)]
    overlays = rom.loadArm9Overlays([case[0] for case in cases])
    for oid, test, *args in cases:
        h = Hook()
        start = rom.arm9.index(struct.pack("<4sI", b"1SGS", h.meta["payload_version"]))
        h.write(h.load, rom.arm9[start:start + h.meta["size"]])
        ov = overlays[oid]
        h.write(ov.ramAddress, ov.data)
        test(h, ov.ramAddress, *args)
        print(oid, test.__name__, "passed")


if __name__ == "__main__":
    check(sys.argv[1])
