# A controller-first battle menu for 1ScreenHGSS

Source review of [ClickingMaster's fork at 6984a3d](https://github.com/ClickingMaster/pokeheartgold-single-screen/tree/6984a3d67592157195940049be2e4bbbf933f9ff) against 1ScreenHGSS at 0385959. The v0.5 beta implements the grid below. The French SoulSilver overlay passed
the emulated input checks. Other builds and live play still need verification.

After patching, run `python tools/check_battle_grid.py path/to/patched.nds`
with ndspy and Unicorn installed. It runs the patched cursor code directly,
with stubs for graphics, sound and battler lookup.

## What the player sees

Keep the battle scene and the prompt. Use the existing 112 × 32 pixel command area for two rows of two commands. Highlight the active cell with the patcher's theme. Restore each battler's last valid choice, defaulting to Fight.

```text
 What will                ▶ FIGHT       BAG
 Ampharos do?               POKéMON     RUN
```

The arrow illustrates focus. The existing highlight band can carry that information without taking space from the words. Measure both columns using the cartridge font. Start at 56 pixels per column, then adjust the shared divider if either column needs more room. Check CANCEL and the special battle labels too.

## Why the first press disappears

[BattleInput_CheckCursorInput](https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/battle/battle_input.c#L3767-L3800) shows both code paths. With the cursor disabled, the original waits for a key unless the previous input already primed it. It then enables the cursor, clears the pending flag, restores the saved position through the menu callback and returns no selection. Meanwhile [OneScreen_BattleCursor](../src/hook.s#L1639) draws a choice from the coordinates even when the cursor is disabled.

The fork initializes on the first eligible poll automatically. It still returns no selection on that poll. Test a fresh press on that exact frame. Aim to handle it once, while ignoring a held A from the preceding dialogue. Never inject a synthetic A or just force the enabled byte, which would skip the saved-position callback.

## Keep the game's command IDs

[The fork's layout](https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/battle/battle_input.c#L4917-L4945) uses the same image order as [our cursor table](../src/hook.s#L993). Use that order for navigation. Each cell below gives the result of one press.

| ID | Command | Native (X,Y) | Left | Right | Up | Down |
|---|---|---|---|---|---|---|
| 0 | Fight | (1,0) | stay | Bag | stay | Pokémon |
| 1 | Bag | (0,1) | Fight | stay | stay | Run |
| 2 | Pokémon | (2,1) | stay | Run | Fight | stay |
| 3 | Run or Cancel | (1,1) | Pokémon | stay | Bag | stay |

All three native top-row X positions decode to Fight. Write the canonical coordinate only after a move. [The fork's horizontal logic](https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/battle/battle_input.c#L5250-L5294) steps through IDs linearly, so Right from Bag lands on Pokémon and Left from Pokémon lands on Bag. The table above deliberately removes those jumps. Play the movement sound only on a change.

## Patch sequence

1. Locate the cursor initialization branch in retail overlay 12. Check its instructions and callback targets for each supported build in [inject.py](../onescreen/inject.py). Keep the original input-disabled and catching-tutorial gates. First test automatic activation with the existing layout.
2. Replace the directional branch of the main command handler, including its special Left and Right shortcuts from Fight. Keep native A, B, touch handling, feedback and saving. Check [the fork's save adjustment](https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/battle/battle_input.c#L1759-L1784) against doubles. Saving Cancel as the next default would bypass the original exception.
3. Change [_layout](../onescreen/labels.py#L667) together with navigation. Keep the sparse layouts for the rival and Pal Park. Use the four-cell layout for Safari and Bug Contest with their existing labels. If a ROM cannot be matched confidently, keep the original layout and navigation together. Preserve the graphics-mode guard because Bag and Party free BattleInput.
4. Rebuild the resident payload if changed. Extend [the hook tests](../tools/test_hook.py#L221) with all 16 transitions, all three Fight aliases and input timing. In an emulator check initial A, Right and Down separately, held A through dialogue, returning with B, Bag and Party transitions, two battlers with separate choices, Cancel, tutorial and special battles. Check both output modes and long localized labels.

## Other ideas worth borrowing

| Priority | Reference | Application |
|---|---|---|
| Next battle feature | [Move controls](https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/battle/battle_input.c#L3958-L3996) and [move rendering](https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/battle/battle_input.c#L4979-L5045) | Keep the scene visible for four moves, type and PP. Skip empty slots and use B to return. This needs live text and PP updates beyond the static command labels. |
| Small field improvement | [Dowsing Machine](https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/field/dowsing_mchn.c) | Show the radar on request and restore the map when walking resumes. Check registered-item bindings before assigning Select. |
| Useful comparisons | [Move Relearner](https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/application/move_relearner/move_relearner_app.c#L605-L625) and [PC boxes](https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/application/pc_box/pc_box.c#L99-L110) | Offer a contextual view of learned moves or boxed Pokémon details. Keep L+R available as a universal override. |
| Standalone | [Shared display state](https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/src/gf_gfx_planes.c#L10-L42) | A small versioned record of menu kind, selection and visible engine could help the player lay out widescreen menus. Keep the ROM independently playable. |

The fork builds from C. Its added fields and function addresses cannot be assumed to exist in retail overlays. Its [README](https://github.com/ClickingMaster/pokeheartgold-single-screen/blob/6984a3d67592157195940049be2e4bbbf933f9ff/README.md#license) requests credit to ClickingMaster for derivative work.
