# Button-navigation audit

Touch is physically the **lower** LCD, so anything this patch moves to the top screen can
no longer be tapped. Every screen that ends up on top must therefore be fully navigable
with buttons. This document is the source-based half of that audit, done against
[pret/pokeheartgold](https://github.com/pret/pokeheartgold), plus the play-test checklist
for what source cannot answer.

It also records the most important structural discovery of the audit, which is not about
buttons at all.

## `gSystem`, and the game's own routing flag

The "state block" the hook has been reading since the beginning is pret's
`struct System gSystem` (`include/system.h`), at **`0x021D112C`** in the French ROMs. Every
address the hook derives from it is a named field, and the layout confirms each one that
was originally found by probing:

| offset | field | what the hook calls it |
|---|---|---|
| `+0x00` | `GFIntrCB vBlankIntr` | `app_callback` |
| `+0x38` | `int heldKeysRaw` | `pad_held` |
| `+0x48` | `int newKeys` | — (edges are derived in the hook instead) |
| `+0x69` | `u8 screensFlipped` | the flag name entry sets, at `0x021D1195` |

`app_callback` being `vBlankIntr` explains why it works as an app identity: **every
application installs its own VBlank callback**, so the pointer changes exactly when the
running app changes.

The important one is `screensFlipped`. The game routes its screens through a single
helper:

```c
void GfGfx_SwapDisplay(void) {                 // src/gf_gfx_planes.c
    if (gSystem.screensFlipped == 0) GX_SetDispSelect(GX_DISP_SELECT_MAIN_SUB);
    else                             GX_SetDispSelect(GX_DISP_SELECT_SUB_MAIN);
}
```

That is the shared helper at `0x02022D3C`, whose `POWCNT1` site (`0x02022D3E`) had to be
marked `KEEP` because flipping it inverted the overworld — now explained. And it explains the behaviour the hook works
around in two separate places: **any app that calls `GfGfx_SwapDisplay` stamps its own idea
of the routing back over ours**, which is why the battle sub-screens and the returning
field app undo a one-shot `POWCNT1` write and the hook has to re-apply it every frame.

**Setting `gSystem.screensFlipped` would be the game-native way to do all of this** and
would not need re-applying. Today the hook writes it in one place only, the PC box
(`OneScreen_SetFlipped`, called from `OneScreen_PcExec` / `OneScreen_PcHold`); everywhere
else it still re-applies `POWCNT1`, because that approach is tested and shipping. Using the
flag more widely is the first thing to consider in any rework — it could plausibly replace
much of the per-frame re-application logic, and possibly some of the 80 static site flips.

## Method

Two signals, per source file:

- **touch** — `gSystem.touch*`, `System_GetTouch*`, `TouchscreenHitbox*`
- **buttons** — `gSystem.newKeys`, `heldKeys`, `newAndRepeatedKeys`, `heldKeysRaw`

A file that reads touch and never reads keys is a candidate stylus-only screen. A file that
reads both is navigable, though it does not prove *every* control has a button path.

## Result: one genuinely touch-only app

Of everything the decomp covers, exactly one application reads touch and never reads keys:

| app | overlay | verdict |
|---|---|---|
| **Ruins of Alph sliding puzzle** (`alph_puzzle.c`) | 110 | touch-only — confirmed |

Everything else that touches the touchscreen also handles buttons, including the ones that
looked riskiest:

| app | touch refs | key refs |
|---|---|---|
| Pokégear (map / phone / radio / configure) | 187 | 109 |
| battle input | 77 | 65 |
| Voltorb Flip | 20 | 22 |
| main menu | 9 | 50 |
| party menu + context menu | 8 | 44 |
| options | 5 | 17 |
| naming screen | 4 | 18 |
| berry pots | 13 | 39 |

The remaining touch-heavy files are framework, not screens: `touchscreen.c`,
`touch_hitbox_controller.c`, `touchscreen_list_menu.c`.

This is consistent with what shipped: the screens the patch deliberately leaves on
the bottom are the trainer-card signature, the Alph puzzles and the Pokéathlon — all
genuinely stylus-driven, and moving them to the top alone would
make them visible but untappable on DS hardware.

## What this method cannot clear

**75 of 119 overlays were still raw assembly in pret** when this audit was done (34 fully
decompiled, 10 partly). The gap included several of the most-used screens:

| overlay | app | pret coverage |
|---|---|---|
| 14 | PC box storage | **asm only** |
| 15 | bag | **asm only** |
| 52 | trainer card signature | not in `main.lsf` as src |
| 12 | battle | partial |
| 18 | Pokédex | partial |
| 96 | Pokéathlon | partial |

This table first listed overlay 5 as the party menu. It is not: overlay 5 is the link
battle's party preview / VS / result screens (`link_battle_screen.c`), and the party menu
is ARM9 static code (`party_menu.c`). The audit result for it stands — it was cleared in
play.

So the source audit above is a *lower bound*: it proves the Alph puzzle is stylus-only and
clears the apps it covers, but it cannot vouch for the bag or the PC box.
**Those have since been play-tested and all pass** — see the checklist below.

Since then a full, byte-matching decompilation has appeared
([ctrl-cheeb-del/pokeheartgold](https://github.com/ctrl-cheeb-del/pokeheartgold), US only,
every overlay in C). It names everything this audit had to leave blank; see
[DECOMP.md](DECOMP.md). Re-running the touch/key census over it is the obvious next step for
the apps still marked untested below.

## The five ways this breaks

Every bug found in play so far falls into one of five classes. Knowing the classes is
worth more than any list of screens, because it tells you what to *look* for.

**1. A screen built during a fade, swapped after it.** Symptom: the right content arrives,
but you watch it appear on the wrong screen first. Cause: acting on the state where the
screen is *finished* rather than where it is *built*. The Pokédex area map took two
attempts for this reason — and the second failed because a state handler tail-called
another, so the state we keyed on was never written. **Swap during the game's own fade,
while both engines are black.**

**2. A latch outliving the thing it latched.** Symptom: the wrong screen sticks for a long
time, and something unrelated (walking, pressing B) fixes it. Cause: we raised a flag on an
event and nothing lowered it. Flying, Dig and Escape Rope all reach the world *through* the
menu, so the menu latch survived into gameplay.

**3. Assuming which engine an app draws on.** Symptom: the top screen shows the wrong half,
or goes blank. The touch UI is on engine B for most apps — but **not the PC box**, which
draws its grid on engine A. Two shipped attempts pushed it the wrong way before anyone
disassembled the app's own `POWCNT1` site, which answers it in one look.

**4. The app having the last word.** Symptom: our swap appears to do nothing at all. Cause:
the app re-routes after we do, sometimes from a VBlank callback, so *where in the frame* we
write decides who wins. `gSystem.screensFlipped` is the game-native lever when this happens.

**5. A sub-level inside an app.** Symptom: the app is on top, but one screen inside it is
not — battle item lists, the party list, the Pokédex map. Each needs its own rule.

## Where to look next

45 overlays are applications with an `OverlayManagerTemplate`. **26 set `POWCNT1`
themselves**, so the static flip already covers them. The other **19 set nothing and simply
inherit whatever routing is current** — historically exactly how the party screen ended up
stranded on the bottom. That makes them the risk list:

| overlay | what it is |
|---|---|
| 16 | berry pots - the outer app; it runs the UI in overlay 17 as a child |
| 43 | Pal Pad |
| 45 | Wi-Fi Plaza |
| 50 | trainer card (the outer app; the signature is 52) |
| 53 | Oak's speech (intro) |
| 55 | mail - a wrapper that runs the mail viewer (56) or Easy Chat (102) |
| 58 | apricorn box |
| 61 | choose starter |
| 69 | Geonet globe |
| 76 | credits |
| 78 | certificates |
| 91, 92, 93 | Wi-Fi Plaza games (Swalot Plop, Mime Jr. top, Wobbuffet Pop) |
| 95 | egg hatching |
| 96 | Pokéathlon course |
| 104 | a cutscene launched by the Magnet Train (the decomp's name is a guess) |
| 105 | ship departure cutscene |
| 121 | view rankings |

The names in the second half come from the full decompilation's `main.lsf`; pret left
them as overlay numbers. `onescreen/table.py` lists berry pots as overlay 17 and this table
as 16 — both are right, for different halves of the same app.

An inheriting app is not necessarily wrong — it is right whenever the routing it inherits
happens to suit it. But it is the population where a wrong screen is most likely, and it
has the worst record so far: **Oak's speech (53) was the first one played and it was
wrong**, and it is now handled explicitly. Three screens outside this table kept a routing
they should not have too - the evolution scene (ARM9 code), the fly map and the move
relearner (overlay 68, whose template is built on the stack) - and are handled as well. The
rest of the table remains untested.

### Each one, checked against the full decompilation (v0.3)

"Sets nothing" counted `POWCNT1` writes inside the overlay. That misses the commonest way
an app routes itself: `gSystem.screensFlipped = TRUE; GfGfx_SwapDisplay();`, which goes
through the shared ARM9 helper the static flips must never touch (`0x02022D3C`) and sends
**engine A to the touch screen**. So each overlay was read for three things - how it
routes, which engine its windows and backgrounds are on, and whether it takes buttons -
and, where it matters, what it inherits from the screen that opens it.

| overlay | what it is | how it routes | verdict |
|---|---|---|---|
| 16 / 17 | berry pots | 17 writes `POWCNT1` itself | covered by the static flip |
| 43 | Pal Pad | helper, flag set | app-table entry puts the list on top. Check friend details separately. |
| 45, 91-93 | Wi-Fi Plaza and its games | - | online only; not examined |
| 50 | trainer card (outer) | runs 51 and 52, which have sites | covered (52, the signature, stays on touch) |
| 53 | Oak's speech | - | handled explicitly |
| 55 | mail | runs the viewer (56) or Easy Chat (102), both with sites | covered by the static flip |
| 58 | apricorn box (outer) | its screens are overlay 59, with sites | covered by the static flip |
| 61 | choose starter | helper, flag set | left alone: the question and the Pokémon are on engine B, which ends up on top; Left/Right/A choose |
| 69 | Geonet globe | helper, flag set | left alone: the globe lands on the bottom, its text on top; offline it only shows your own entry |
| 76 | credits | scene changes call `FlipScreensCB` | recheck the selected engine at each flip |
| 78 | certificates | none | the certificate scrolls from the main to the sub engine |
| 95 | egg hatching | none | the question uses engine A and the nickname choices use B |
| 96 | Pokéathlon course | helper | stays on touch, with the rest of the Pokéathlon |
| 104, 105 | Magnet Train and ship cutscenes | helper, flag as the field left it | fine: 3D on engine A, which stays on top |
| 121 | view rankings | helper, flag set; every window on engine A | **was wrong - app-table entry, engine A on top** |

Two screens that *do* write `POWCNT1` were also reconsidered. Overlay 37 is the Union Room's
group drawing, a canvas drawn on with the stylus; the default flip put it on top, so it is
now `TOUCH` like the signature. Overlay 59 was labelled battle code in the patch log; it is
the apricorn box.

The app-table entries are matched on the VBlank callback each app installs, found by masked
search in its overlay. Both apps set the flag earlier in the same call that installs the
callback, so the hook's one-shot swap on the callback edge always comes after theirs - in
the Pal Pad's case also when it rebuilds its screens after the naming keyboard.

### Play-test checklist

For each screen: reach it, then try to do everything with the D-pad, A, B, L, R and
Start/Select only. Note anything that responds only to a tap.

**Cleared in play** — the ones source could not vouch for, now confirmed by hand:

- [x] **Bag** — every pocket, using an item, giving an item, sorting, TM/HM list
- [x] **Party menu** — switching order, summary pages, using an item on a Pokémon
- [x] **PC box** — the option list, moving Pokémon, item storage
- [x] **Pokégear** — map, radio tuning, phone call list, configuration
- [x] **Shops** — buy and sell, quantity selection

That closes the biggest gaps this method left open. The bag and the PC box were raw
assembly in pret when this audit was done, so nothing but play could have cleared them —
and the Pokégear was the largest touch surface in the whole audit at 187 references.

**Still open:**

- [ ] Move deletion and comparing known moves in the Move Relearner (the main list was play-tested)
- [ ] Mail writing (Easy Chat)
- [ ] Voltorb Flip
- [ ] Apricorn box, berry pots
- [ ] Pal Pad, view rankings (app-table entries added in v0.3, unplayed)
- [ ] Trainer card pages (the signature page is expected to fail)

A unique OverlayManager template gives the patcher a place to inspect the current state.
45 of 129 overlays expose exactly one template. Some transitions happen inside a task or
VBlank callback and need a more specific hook.

## v0.5 review of screens that change during use

Compared payload v39 with [ClickingMaster's single-screen fork][fork]. Payload v41 addresses three of these cases. A working list or animation can still hide the next input.
The checks below used the French SoulSilver dump (IPGF). Addresses identify
observations on that build only. Verify code and overlay identity before patching
another build, since several overlays reuse the same RAM.

### Implemented in v41 and remaining checks

1. **Egg nickname prompt, overlay 95.** Both [hatching scenes][egg] use a
   separate Yes/No menu. The question is on MAIN_1 at base tile 59, so the
   field icon fix for MAIN_3 cannot reach it. Message 187, entry 1 ends in
   `{YESNO 0}`. The buttons and cursor use the sub engine. In IPGF the
   menu enables layers 5 and 6 at `0x021E7254` and disables them at
   `0x021E72AA`. In CPU emulation the [input handler][egginput] at
   `0x021E7470` wrote 1 for Up and 2 for Down at menu offset `+0x19`.
   A confirmed the selection and B chose No. Touch, sprite and sound calls
   were stubbed. The cursor hook mirrors the localized labels beside
   the question and clears them when the cursor hides. The indicator guard
   checks the window's layer, position, dimensions, palette and tile.
   Test ordinary and Manaphy eggs, both answers, naming and return to the field.
2. **PC mailbox, overlay 103.** The [list and letter][mailtext] use different
   engines. The retail dispatcher at `0x021ED2F4` calls a state table. Read
   returns state 15 and closing goes through a sprite flash before state 16.
   Follow [the letter's lifetime][mail] so it stays visible during the flash.
   Check Read, Close, Give, Erase cancellation and return from the party.
   This is separate from composing mail in Easy Chat.
3. **Certificates, overlay 78.** [Both copies scroll][cert]. Starting in state
   2 with a zero timer, the retail handler at `0x021E5A0C` reached state 4
   on call 110. Intercepting the scroll requests in CPU emulation showed
   MAIN_0/1 at −192 and SUB_0/1 at 0. The patch keeps the initial main-screen
   position and advances directly to input after the wait. The fork instead
   starts at the final sub-screen position. Verify the Shiny Leaves sprites
   as well as the ordinary certificates.
4. **Credits, overlay 76.** The retail callback at `0x021E68FC` toggled
   the routing flag on three successive simulated scene changes with the
   display helper stubbed. [ClickingMaster preserves the visible engine][credits]
   across that call. We skip only the display call in the scene callback.
   The game still starts on the names and selects the main engine for
   The End. L + R changes the view between those two points. Test the first completion
   and a replay, including the final screen.

Run `python tools/check_scenes.py patched.nds` on IPGF with Unicorn.
The test runs the installed cursor, certificate state machine and credits
callback. It checks the choice tiles, input results, scroll position and
display register. In-game checks remain open. The PC mailbox is still pending.

### Other leads

- [Pokégear calls][phone] switch between speech and reply choices. Test a
  branching conversation separately from the contact list.
- Check the hidden details on the [Pal Pad][pal], [Apricorn Box][apricorn],
  [trainer card][card] and [Voltorb Flip][flip]. Try L+R first. A second
  shortcut is only useful if the current one is awkward or gets overridden.
  Avoid a global Select binding. The [Pokédex list][dex] already uses it
  to change language in the original game.
- The generic Trainer label in [our earlier notes](FINDINGS.md#the-trainer-card-row-cannot-show-your-name)
  could use the [live icon label][name]. The game already expands the player
  name and rasterizes it into a 72-pixel window. Check the source window's
  lifetime, fit the menu cell (64 pixels on IPGF) and remap its palette. Keep the
  generic label if the name cannot fit.
- The fork adds a view switch to the [Alph puzzle][alph] and the [Dowsing
  Machine][radar]. Tile manipulation and radar scanning still read touch.
  A controller-only solution would need additional input handling.

[fork]: https://github.com/ClickingMaster/pokeheartgold-single-screen/tree/6984a3d67592157195940049be2e4bbbf933f9ff
[egg]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/application/hatch_egg_app.c#L263-L289
[egginput]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/application/hatch_egg_app.c#L1006-L1054
[mailtext]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/application/mailbox_app_text.c#L36-L67
[mail]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/application/mailbox_app_states.c#L368-L423
[cert]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/certificates_app.c#L239-L286
[credits]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/credits/credits.c#L829-L847
[phone]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/application/pokegear/phone/phone_call.c#L287-L310
[pal]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/application/palpad/palpad.c#L88-L92
[apricorn]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/application/apricorn_box/apricorn_box_overlay.c#L80-L86
[card]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/application/trainer_card/overlay_trainer_card_main.c#L854-L858
[flip]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/voltorb_flip/voltorb_flip.c#L2395-L2398
[dex]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/application/pokedex/pokedex_main_seq.c#L596-L604
[name]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/field/touchscreen_menu.c#L1193-L1258
[alph]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/alph_puzzle.c#L603-L609
[radar]: https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/field/dowsing_mchn.c#L435-L452
