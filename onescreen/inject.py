"""Put resident code into the DS's unused ITCM.

HGSS's ARM9 autoload list has exactly two blocks:

    0x01FF8000 (ITCM) size 0x620    0x027E0000 (DTCM) size 0x60, bss 0x20

ITCM is 32 KB and the game uses 1568 bytes of it. The remaining ~31 KB is
resident from boot, never unloaded, outside the BSS clear, and reachable by a
Thumb BL from ARM9 (~173 KB away) and from every overlay (~2.5 MB) - both well
inside the +/-4 MB branch range.

We claim it by appending a third autoload entry: the code image goes after the
existing autoload images, the autoload list moves after it, and
`autoload_list` / `autoload_list_end` in MODULE_PARAMS are repointed. This is
safe because the existing ITCM/DTCM images already live at
`autoload_start == static_bss_start`, which proves the loader processes autoload
blocks *before* clearing BSS.
"""

import struct

ARM9_RAM = 0x02000000

ITCM_BASE = 0x01FF8000
ITCM_END = 0x02000000
ITCM_USED = 0x620
PAYLOAD_ADDR = ITCM_BASE + ITCM_USED          # 0x01FF8620

MODPARAMS_OFF = 0xBA0
AUTOLOAD_LIST = MODPARAMS_OFF + 0x00
AUTOLOAD_LIST_END = MODPARAMS_OFF + 0x04
COMPRESSED_STATIC_END = MODPARAMS_OFF + 0x14
NITROCODE_OFF = MODPARAMS_OFF + 0x1C
NITROCODE = 0xDEC00621

# The main loop's `bl 0x0200110C` at 0x02000DB0 (loop head; the back-edge is the
# `b` at 0x02000E46). We replace it with a call to OneScreen_Frame, which runs
# the original and then our per-frame work. The displaced call takes no
# arguments and its return value is unused by the loop.
MAIN_LOOP_SITE = 0x02000DB0
MAIN_LOOP_OFF = MAIN_LOOP_SITE - ARM9_RAM
ORIG_LOOP_FN = 0x0200110C

# The call after it, `bl ReadKeypadAndTouchpad` at 0x02000DB4. OneScreen_ReadKeys
# runs it and then keeps L+R, the manual swap, from reaching the game; it also
# re-runs ApplyButtonModeToInput, which ReadKeypadAndTouchpad calls from
# 0x0201A556 - checked too, since the hook calls it by address.
KEY_READ_SITE = 0x02000DB4
KEY_READ_OFF = KEY_READ_SITE - ARM9_RAM
ORIG_KEY_READ_FN = 0x0201A4DC
BUTTON_MODE_CALL = 0x0201A556
BUTTON_MODE_FN = 0x0201A5E8

# sub_02075A7C passes this literal to SysTask_CreateOnMainQueue. Replacing the
# verified callback pointer lets the resident wrapper run immediately after the
# native evolution task, when its binary selection and window are authoritative.
EVOLUTION_TASK_LITERAL = 0x02075D04
EVOLUTION_TASK_LITERAL_OFF = EVOLUTION_TASK_LITERAL - ARM9_RAM
EVOLUTION_TASK_ORIG = 0x02075D09


# Order must match OneScreen_Config in src/hook.s. The two are positional and
# only tools/test_hook.py checks them against each other, so append only, and
# append to both.
CONFIG_FIELDS = ("pad_held", "app_callback", "field_callback",
                 "ov12_lo", "ov12_hi", "battle_state", "dex_exec_orig",
                 "pc_exec_orig", "field_sys", "screens_flipped",
                 "map_exec_orig", "start_menu_task", "oak_exec_orig",
                 "battle_exec_orig", "intro_a_exec", "intro_b_exec",
                 "intro_c_exec", "intro_clock",
                 "theme_band", "menu_exec_orig", "open_list",
                 "string_width", "setup_native", "tutor_exec_orig")


def fill_config(payload: bytes, config_addr: int, load_addr: int,
                values: dict) -> bytes:
    """Write the resolved addresses into the payload's config block."""
    off = config_addr - load_addr
    if off < 0 or off + 4 * len(CONFIG_FIELDS) > len(payload):
        raise ValueError("config block lies outside the payload")
    buf = bytearray(payload)
    for i, name in enumerate(CONFIG_FIELDS):
        struct.pack_into("<I", buf, off + i * 4, values[name])
    return bytes(buf)


# Written for an app_table entry the patcher could not verify. Odd, so it reads
# as Thumb code, but no function lives at address 1: the current VBlank callback
# is never equal to it, while it is not 0, which would end the table.
NEVER_CALLBACK = 1


def fill_app_table(payload: bytes, table_addr: int, load_addr: int,
                   entries, table_end: int = 0) -> bytes:
    """Write validated {callback, swap} pairs into the payload's app_table.

    `entries` is what regions.check_app_table returned. An entry that failed its
    signature check is written with the callback NEVER_CALLBACK, which can never
    equal a live VBlank callback, so the hook leaves that app alone rather than
    acting on an address we cannot vouch for - and the entries after it, and the
    slots the hook reads by name (evolution_app), stay where they are. A zero
    callback would have ended the table there and taken every later app with it.
    """
    off = table_addr - load_addr
    need = 8 * (len(entries) + 1)          # every entry, plus the terminator
    if off < 0 or off + need > len(payload):
        raise ValueError("app_table lies outside the payload")
    # Bounded by the table's OWN end, not merely by the payload. Writing one
    # entry too many silently overwrote the code that follows - OneScreen_SetSwap
    # - and black-screened the game on boot, with nothing to show for it.
    if table_end and off + need > table_end - load_addr:
        raise ValueError(
            f"app_table holds {(table_end - table_addr) // 8 - 1} entries but "
            f"{len(entries)} were given; add a slot in src/hook.s")
    buf = bytearray(payload)
    # The assembled payload contains French defaults for development builds.
    # Clear every record first, the terminator included, so no default address
    # survives that the checks below did not vouch for.
    for i in range(len(entries) + 1):
        struct.pack_into("<II", buf, off + i * 8, 0, 0)
    for i, (_name, callback, swap, ok) in enumerate(entries):
        struct.pack_into("<II", buf, off + i * 8,
                         callback if ok else NEVER_CALLBACK, swap if ok else 0)
    return bytes(buf)


def fill_labels(payload: bytes, blob_addr: int, load_addr: int,
                blob: bytes) -> bytes:
    """Write the rasterised command labels into the payload's reserved space.

    The blob is built from the ROM being patched (see onescreen/labels.py), so
    unlike the rest of the payload it cannot be assembled ahead of time. The hook
    reserves a fixed `.space` for it and reads its geometry out of the blob's own
    header, which keeps the two from drifting apart.
    """
    off = blob_addr - load_addr
    if off < 0 or off + len(blob) > len(payload):
        raise ValueError(
            f"the label blob ({len(blob)} bytes) does not fit the space "
            f"reserved at {blob_addr:#010x}; raise LABEL_BLOB_SIZE in src/hook.s")
    buf = bytearray(payload)
    buf[off:off + len(blob)] = blob
    return bytes(buf)


def thumb_bl(site: int, target: int) -> bytes:
    off = (target & ~1) - (site + 4)
    if not -(1 << 22) <= off < (1 << 22):
        raise ValueError(f"BL out of range: {site:#x} -> {target:#x}")
    return struct.pack("<HH", 0xF000 | ((off >> 12) & 0x7FF),
                       0xF800 | ((off >> 1) & 0x7FF))


def check_module_params(arm9: bytes) -> None:
    magic = struct.unpack_from("<I", arm9, NITROCODE_OFF)[0]
    if magic != NITROCODE:
        raise ValueError(f"MODULE_PARAMS magic not found (got {magic:#x}) - "
                         "this does not look like an HGSS ARM9")


def set_uncompressed(arm9: bytearray) -> None:
    """Tell the loader the ARM9 is stored decompressed."""
    struct.pack_into("<I", arm9, COMPRESSED_STATIC_END, 0)


def patch_field_focus(arm9: bytearray, hook: int) -> bool:
    """Redirect only the indicator call in RenderText's 0x0200 case."""
    site = 0x02002482
    off = site - ARM9_RAM
    # Check the variant and coordinate loads, native target and post-call
    # text-speed test. Leave unfamiliar text printers alone.
    before = bytes.fromhex("0004 030c a189 e289 201c")
    after = bytes.fromhex("201c 2930 0078 0006 c00f")
    expected = before + thumb_bl(site, 0x020204FC) + after
    if arm9[off - len(before):off + 4 + len(after)] != expected:
        return False
    arm9[off:off + 4] = thumb_bl(site, hook)
    return True


def patch_main_loop(arm9: bytearray, frame_addr: int) -> None:
    expected = thumb_bl(MAIN_LOOP_SITE, ORIG_LOOP_FN)
    actual = bytes(arm9[MAIN_LOOP_OFF:MAIN_LOOP_OFF + 4])
    if actual != expected:
        raise ValueError(
            f"main loop hook site {MAIN_LOOP_SITE:#x} does not hold the expected "
            f"`bl {ORIG_LOOP_FN:#x}` (found {actual.hex()}, wanted {expected.hex()})")
    arm9[MAIN_LOOP_OFF:MAIN_LOOP_OFF + 4] = thumb_bl(MAIN_LOOP_SITE, frame_addr)


def patch_key_read(arm9: bytearray, read_keys_addr: int) -> None:
    """Route the main loop's keypad read through OneScreen_ReadKeys."""
    for site, target, what in ((KEY_READ_SITE, ORIG_KEY_READ_FN, "keypad read"),
                               (BUTTON_MODE_CALL, BUTTON_MODE_FN, "button-mode call")):
        off = site - ARM9_RAM
        expected = thumb_bl(site, target)
        actual = bytes(arm9[off:off + 4])
        if actual != expected:
            raise ValueError(
                f"{what} at {site:#x} does not hold the expected `bl {target:#x}` "
                f"(found {actual.hex()}, wanted {expected.hex()})")
    arm9[KEY_READ_OFF:KEY_READ_OFF + 4] = thumb_bl(KEY_READ_SITE, read_keys_addr)


def patch_evolution_task(arm9: bytearray, task_addr: int) -> None:
    """Wrap the post-evolution main-queue task at its checked pointer literal."""
    actual = struct.unpack_from("<I", arm9, EVOLUTION_TASK_LITERAL_OFF)[0]
    if actual != EVOLUTION_TASK_ORIG:
        raise ValueError(
            f"evolution task literal {EVOLUTION_TASK_LITERAL:#x} does not hold "
            f"the expected {EVOLUTION_TASK_ORIG:#x} (found {actual:#x})")
    struct.pack_into("<I", arm9, EVOLUTION_TASK_LITERAL_OFF, task_addr | 1)


def add_autoload_block(arm9: bytearray, payload: bytes,
                       dest: int = PAYLOAD_ADDR) -> bytearray:
    """Return a new ARM9 image with `payload` added as an extra autoload block."""
    list_addr = struct.unpack_from("<I", arm9, AUTOLOAD_LIST)[0]
    list_end = struct.unpack_from("<I", arm9, AUTOLOAD_LIST_END)[0]
    list_off, list_off_end = list_addr - ARM9_RAM, list_end - ARM9_RAM

    old_list = bytes(arm9[list_off:list_off_end])
    if len(old_list) % 12:
        raise ValueError("autoload list is not a whole number of entries")

    payload = payload + b"\0" * (-len(payload) % 4)
    if dest + len(payload) > ITCM_END:
        raise ValueError(f"payload of {len(payload)} bytes does not fit in free ITCM")

    head = bytes(arm9[:list_off])                 # static + existing images
    tail = bytes(arm9[list_off_end:])
    new_entry = struct.pack("<III", dest, len(payload), 0)

    out = bytearray(head + payload + old_list + new_entry + tail)
    new_list_addr = ARM9_RAM + len(head) + len(payload)
    struct.pack_into("<I", out, AUTOLOAD_LIST, new_list_addr)
    struct.pack_into("<I", out, AUTOLOAD_LIST_END, new_list_addr + len(old_list) + 12)
    return out


def battle_grid(data, base, system, symbols):
    """Return a patched overlay 12 copy, or None for the retail layout.

    Offsets are relative to BattleInput_CheckCursorInput. Verify the register
    contracts, template link, input source and branch destinations together.
    French SoulSilver has this function at 0x02269A44. The overlay can move.
    """
    start = bytes.fromhex("70b5184e051c321c513aaa5616493023141c5c430c19226a")
    pos = data.find(start)
    if pos < 0 or pos % 4 or data.count(start) != 1 or pos + 0x258 > len(data):
        return None
    code = memoryview(data)[pos:]
    checks = {
        0x018: "002a02d1313b181c70bda95d002919d1",  # null / enabled tests
        0x044: "01216e20a955002200012a54226a281c90470020c04370bd0021904770bd",
        0x078: "f8b584b002916e49061c0a1c513ab3567418",  # r4 = cursor
        0x0FC: "52483056052801d0062807d101214d4b",  # rival keeps 1x1
        0x114: "051c34e00120215648000a180220474920568918405c0390032804d14648816c",
        0x162: "3b48",      # load selection sound
        0x168: "20250ae0",  # set LEFT and branch to dispatch
        0x182: "202d0bd810d2022d05d8012d4ed32ad0022d33d0",
    }
    for offset, signature in checks.items():
        expected = bytes.fromhex(signature)
        if code[offset:offset + len(expected)] != expected:
            return None
    cursor, templates, keys = struct.unpack_from("<3I", code, 0x64)
    if (cursor, keys) != (0x6DC, system):
        return None
    cur, menus, coords, sprite, menu_id, pad = struct.unpack_from("<6I", code, 0x238)
    if (cur, menus, sprite, menu_id, pad) != (cursor, templates, 0x6D8, 0x68B, system):
        return None
    if coords < base or data[coords - base:coords - base + 6] != bytes([0, 0, 0, 1, 3, 2]):
        return None
    addr = base + pos
    for menu in range(1, 21):
        slot = templates - base + menu * 0x30 + 0x20
        if not 0 <= slot <= len(data) - 4:
            return None
        callback = struct.unpack_from("<I", data, slot)[0]
        if (callback == addr + 0x79) != (menu <= 8 or menu in (19, 20)):
            return None
    if code[0x164:0x168] != thumb_bl(addr + 0x164, 0x0200604C):
        return None

    out = bytearray(data)
    out[pos + 0x22:pos + 0x26] = thumb_bl(addr + 0x22, symbols["OneScreen_BattleActivate"])
    # Replace the 3x2 path. Preserve the rival branch and reuse the game's
    # sound call and key dispatch. r5 must retain the actual direction.
    block = (struct.pack("<3H", 0x1C20, 0x494C, 0x6C89)  # r0=r4, r1=gSystem.newKeys
             + thumb_bl(addr + 0x11E, symbols["OneScreen_BattleGrid"])
             + struct.pack("<4H", 0x1C05, 0x2D02, 0xD92C, 0xE01B))  # 0/A/B -> dispatch, else sound
    out[pos + 0x118:pos + 0x118 + len(block)] = block
    struct.pack_into("<H", out, pos + 0x168, 0x46C0)  # nop instead of movs r5, #LEFT
    return out


def _unique_thumb(data, pattern):
    offset = data.find(pattern)
    if offset < 0 or offset % 2 or data.find(pattern, offset + 1) >= 0:
        return None
    return offset


def certificates(data, _base):
    """After the timer, go straight to input (4) instead of scrolling (3)."""
    before = bytes.fromhex("201c 4230 0088 4234 401c 2080 39e0")
    scroll = bytes.fromhex("0320 2860 36e0 4021 625e 311c c039 8a42 05dd"
                           "111f 4034 2180 00f0 ccf9 2ae0 311c c039 4034"
                           "2180 00f0 c5f9 0420 2860 21e0")
    pos = _unique_thumb(data, before + scroll)
    if pos is None:
        return False
    data[pos + len(before)] = 4
    return True


def credits(data, base):
    """Consume scene requests and update screensFlipped, preserving POWCNT1."""
    callback = bytes.fromhex("08b5 0888 0028 0bd0 0648 0022 0a80 417a"
                             "0129 01d1 4272 01e0 0121 4172")
    pos = _unique_thumb(data, callback)
    if pos is None:
        return False
    site = pos + len(callback)
    if data[site:site + 6] != thumb_bl(base + site, 0x02022D3C) + b"\x08\xbd":
        return False
    # Only this scene-change BL. Entry and The End still swap normally.
    data[site:site + 4] = bytes.fromhex("c046 c046")
    return True


def egg_menu(data, base, symbols):
    """Verify both native sprite calls before redirecting either one."""
    cursor = bytes.fromhex("687e 0128 02d0 0228 02d0 03e0 0024 03e0 0124 01e0")
    # Both creation sites must still use the 27x4 window with tile 59,
    # palette 14. The row addresses in labels.build depend on this layout.
    window = bytes.fromhex("1320 0090 1b20 0190 0420 0290 3b20 0390 0e20 0490"
                           "211c 6068 1831 2a1c 0223")
    if data.count(window) != 2:
        return False
    pos = _unique_thumb(data, cursor)
    if pos is None:
        return False
    move = pos + 0x24
    close = move - 0x1A4
    # Run disables layers 5 and 6 before hiding the cursor.
    hide = (bytes.fromhex("0520 0021") + thumb_bl(base + close - 16, 0x0201BC28)
            + bytes.fromhex("0620 0021") + thumb_bl(base + close - 8, 0x0201BC28)
            + bytes.fromhex("2069 0021") + thumb_bl(base + close, 0x0200DCE8))
    position = (bytes.fromhex("0449 a300 044a c95e d25e 2869")
                + thumb_bl(base + move, 0x0200DDB8) + bytes.fromhex("38bd"))
    if (close < 20 or data[close - 20:close + 4] != hide
            or data[move - 12:move + 6] != position):
        return False
    data[move:move + 4] = thumb_bl(base + move, symbols["OneScreen_EggCursor"])
    data[close:close + 4] = thumb_bl(base + close, symbols["OneScreen_EggHide"])
    return True


# Each redirect must match exactly once, including the original ARM9 BL.
# Group the phone and radar calls so a partial match cannot strand the view.
# (prefix, original function, suffix, resident replacement)
SCENE_CALLS = {
    101: ("Pokégear phone", (
        ("38b5 84b0 051c bc30 0068 0c1c", 0x02024830, "281c 4830 0021", "Phone"),
        ("6861 286c 0021", 0x02024830, "281c 0121 00f0 28f8 38bd", "Phone"),
        ("206c 0121", 0x02024830, "201c 0021 00f0 09f8 10bd", "Phone"),
    )),
    51: ("Trainer card", (
        ("30b5 83b0 0d1c", 0x02007290, "2968 041c 0529 79d8 4918", "Card"),
    )),
    122: ("Voltorb Flip", (
        ("08b5", 0x02007290, "8f21 8900 4058 00f0 20f8 0028 01d0", "Detail"),
    )),
    43: ("Pal Pad", (
        ("78b5 81b0 0d1c", 0x02007290, "041c 2868 0028 02d0 0128 5cd0 65e0 2068 0528", "PalPad"),
    )),
    58: ("Apricorn Box", (
        ("10b5 0c1c", 0x02007290, "2168 0729 31d8 4918 7944 c988", "Apricorn"),
    )),
    110: ("Alph puzzle", (
        ("38b5 0c1c", 0x02007290, "2168 051c 0829 30d8 4918 7944", "Detail"),
    )),
    28: ("Dowsing Machine", (
        ("cf20 0121 8000 2150 a069", 0x02050590, "0128 0bd0 2648", "Dowsing"),
        ("2069 00f0 66f8 281c", 0x02007234, "0820", "RadarExit"),
    )),
}


def scene_calls(data, base, symbols, calls):
    edits = []
    for before, target, after, hook in calls:
        prefix = bytes.fromhex(before)
        # Short prologues repeat. Locate by the complete call and its context.
        suffix = bytes.fromhex(after)
        matches = []
        pos = data.find(prefix)
        while pos >= 0:
            site = pos + len(prefix)
            if site % 2 == 0 and data.startswith(thumb_bl(base + site, target) + suffix, site):
                matches.append(site)
            pos = data.find(prefix, pos + 1)
        if len(matches) != 1:
            return False
        site = matches[0]
        edits.append((site, thumb_bl(base + site, symbols["OneScreen_" + hook])))
    for site, replacement in edits:
        data[site:site + 4] = replacement
    return True


def mailbox(data, base, symbols):
    # Require the dispatcher, Read -> 15 and the start of Close (16).
    dispatch = bytes.fromhex("38b5 0c1c 2168 051c 8a00 0c49 8958 8847 2060 1928 01d1 0020 38bd")
    pos = _unique_thumb(data, dispatch)
    if pos is None or pos + 0x62C > len(data):
        return False
    table = struct.unpack_from("<I", data, pos + 0x3C)[0] - base
    if not 0 <= table <= len(data) - 25 * 4:
        return False
    states = struct.unpack_from("<3I", data, table + 14 * 4)
    if states != tuple(base + pos + offset for offset in (0x511, 0x5FD, 0x625)):
        return False
    if not data.startswith(bytes.fromhex("201c 00f0 b5f9 0f20 10bd"), pos + 0x56C):
        return False
    site = pos + 16
    data[site:site + 4] = thumb_bl(base + site, symbols["OneScreen_MailState"])
    return True
