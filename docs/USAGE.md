# Using 1ScreenHGSS

## Patching your ROM

### The easy way

Download the patcher for your system, drop your ROM on the window (or click to browse) and
choose **Rom hack** for the usual patched `.nds` or **Standalone** for a playable app.
Press **Patch**. Nothing else to install — no Python, no ndspy. The patched file appears
next to your original, which is never modified.

| system | the window | the command line |
|---|---|---|
| Windows | `1ScreenHGSS-<version>.exe` | `1screenhgss-cli-<version>-windows-x86_64.exe` |
| macOS, Apple silicon | `1ScreenHGSS-<version>-macos-arm64.zip` | `1screenhgss-cli-<version>-macos-arm64.tar.gz` |
| macOS, Intel | `1ScreenHGSS-<version>-macos-x86_64.zip` | `1screenhgss-cli-<version>-macos-x86_64.tar.gz` |
| Linux | `1ScreenHGSS-<version>-linux-x86_64.AppImage` | `1screenhgss-cli-<version>-linux-x86_64.tar.gz` |

On Linux, enable **Allow executing file as program** in the AppImage's file properties.
The `.tar.gz` download also includes a plain patcher. Standalone on Linux needs
glibc 2.38 or newer. Both AppImages can extract themselves automatically
when FUSE is unavailable.

On macOS, unzip it and move `1ScreenHGSS-<version>.app` wherever you like. It is not
signed with an Apple developer ID, so the first time, Control-click it and choose **Open**;
on macOS 15, try to open it once, then click **Open Anyway** in System Settings → Privacy &
Security (or run `xattr -dr com.apple.quarantine 1ScreenHGSS-<version>.app`). The same goes for the
command-line build. The command line takes exactly the arguments `patch.py` does, below:

```bash
./1screenhgss-cli-0.5-macos-arm64 mygame.nds --theme soulsilver
```

The theme is chosen for you from the game — HeartGold or SoulSilver — and you can pick a
different one before pressing Patch.

### Steam Deck installer

1. Switch to Desktop Mode. Sign in to Steam at least once, then choose **Steam → Exit**.
2. Download the separate **SteamDeck.AppImage**. In Dolphin, open its
   **Properties → Permissions** and allow execution. Launch it directly.
3. Choose your own HeartGold or SoulSilver ROM and a theme. If multiple
   Steam accounts are present, select the account to receive the shortcut.
4. Press **Install**. Once installation finishes, reopen Steam or return to
   Gaming Mode. Find **Pokémon HeartGold (1ScreenHGSS)** or **Pokémon SoulSilver
   (1ScreenHGSS)** under **Non-Steam**. Leave Proton compatibility off.

The installer adds a cover, wide tile, banner, logo and icon from
[SteamGridDB](STEAM_ARTWORK.md) to Steam.
It uses the ROM's game code even if you choose another menu theme. All images
are bundled for offline use. Run **Install** again to fill missing slots and replace the earlier
installer’s generated artwork. Existing custom Steam images are kept.

The installer creates a native Linux AppImage in
`~/Games/1ScreenHGSS/HeartGold/` or `~/Games/1ScreenHGSS/SoulSilver/`.
New installations use 1280 × 800, widescreen and fullscreen. To bring over
an existing save, copy your 512 KiB `.sav` into the game's `saves/` folder
and select it under **My Save**. Reinstalling the same game code replaces
the AppImage and keeps your saves and settings. The installer backs up an
existing Steam shortcut file as `shortcuts.vdf.1screenhgss.bak` before
adding a shortcut. Remove the shortcut through Steam to uninstall, then
back up your saves before deleting the game folder.

### Standalone

The patcher creates a **new** folder named `<ROM name>-1screen` next to your
dump. Move the whole folder together and keep it somewhere writable. Move an
existing folder before rebuilding. Each folder contains just three items.

- Launch **1ScreenHGSS.AppImage** on Linux, **1ScreenHGSS.exe** on Windows or
  **1ScreenHGSS.app** on macOS. The built-in melonDS player starts the game
  directly, with no launcher, BIOS setup or separate emulator installation.
- **saves/** contains raw 512 KiB cartridge saves. Copy your own `.sav` here to
  import it. The patcher leaves existing saves next to your ROM untouched.
- **settings.json** remembers graphics and the active save by filename.

Press **F10** or **L + Start** on the controller to pause. A black and white
window appears over the frozen game using the font from your own cartridge.
Repeat the shortcut to resume. Navigate with the D-pad or arrows, choose with
A or Enter, and go back with B or Esc.

In **Graphics**, press **Left** to lower the resolution or **Right** to raise
it. A and Enter only toggle Widescreen and Fullscreen. Drag the window edges
to resize it. Changes to the rendering take effect when you resume.

- **Resolution** changes pixel density while keeping the window size and
  field of view. Original uses 192 lines. The selected mode sets the 3D render
  height and the width follows the view. In a 16:9 window at 1080p the field
  renders at 1440 × 1080 in 4:3 or 1920 × 1080 with Widescreen on.
- **Widescreen** shows extra scenery to the sides when the window is wider
  than 4:3. At map boundaries you may see empty space. Sprites, textures and
  2D menus retain their original detail. The title and full-screen menus keep
  their 4:3 framing. Touch input stays in the central DS area.
- **Fullscreen** switches the same window to borderless desktop fullscreen.
  Switch it off to return to the window.

On **Volume**, press **Left** to turn the game down or **Right** to turn it up.
Three waves mean 100%, two mean 50% and one means 25%.
An X means mute. A and Enter leave the volume unchanged. The
setting applies when you resume and is saved in `settings.json` across slots.

**RESET** asks before rebooting the game with your current save slot.
**Cancel** is selected by default. **EXIT** closes the player immediately.
Save in the game first to keep your progress.

**My Save → New** asks before restarting into the next unused numbered slot.
**Select** shows valid saves, marks the active file and restarts when you choose
another. Save in the game's own menu before switching or closing. Unsaved
progress is lost on restart. These files are ordinary cartridge saves.

To upgrade Standalone, build the same game in a fresh folder. Close the game
and copy the new executable or app into your old folder. Keep your existing
`saves/` and `settings.json`.

| DS control | Keyboard |
|---|---|
| D-pad | Arrow keys |
| A / B | Z / X |
| X / Y | A / S |
| L / R | Q / W |
| Start / Select | Enter / Right Shift |

Controllers use SDL button names and also support the left stick. L + R still
swaps screens. Click or tap the game for touch input.

### From source

You need [Python 3.9+](https://www.python.org/) and ndspy:

```bash
pip install ndspy
```

Then, from the repository folder:

```bash
python patch.py "Pokemon - Version Argent SoulSilver.nds"
```

This writes `…-1screen.nds` alongside your file. The original is never modified.

For Standalone from source, [build the player template](DEVELOPMENT.md#standalone-builds)
once with `python tools/build_exe.py`. Packaged patchers already include it.

Useful flags:

```bash
python patch.py mygame.nds --standalone              # -o sets a new game folder
python patch.py mygame.nds -o soulsilver-1screen.nds   # choose the output name
python patch.py mygame.nds --theme heartgold           # colour scheme (below)
python patch.py mygame.nds --identify                  # just report what the ROM is
python patch.py mygame.nds --no-hook                   # static flips only, no toggle
```

`python patch-gui.py` opens the same window as the standalone builds, if you would rather
run it from source.

## Colour themes

Everything this patch draws — the menus on the world, and the band behind whichever
choice is selected — takes its colours from one of three themes:

| `--theme` | menus | selected choice |
|---|---|---|
| `classic` | white, like the game's own dialogue box | grey |
| `heartgold` | white with a gold tint and frame | gold |
| `soulsilver` | white with a silver tint and frame | silver |

The theme changes colour and nothing else: no menu moves, and no text changes.

`--no-hook` skips the resident code entirely: you get the screen flips for menus but no
automatic battle swapping, no X-menu handling and no L+R toggle. Only useful for
debugging.


### Save files

Save files are ordinary battery saves and are **not** touched by the patch. Name your
`.sav` to match the patched ROM (`soulsilver-1screen.sav`), and it will work on the
unpatched ROM too — you can switch back and forth whenever you like.

## Controls

| button | what it does |
|---|---|
| **X** | opens the overworld menu **as a panel on the world**; press again to close |
| **B** | closes it |
| **L + R** | swaps the screens manually, any time — except inside the PC box, which holds its own routing every frame; press B to leave first. The game never sees these two keys, so the swap does not also turn a page or, with the *L=A* button mode, press A. A lone L or R still works, a tenth of a second late, while the patch waits to see whether the other one follows. |

Everything else plays normally. You should rarely need L+R: the patch follows the game
rather than your button presses, so pressing X somewhere the menu cannot open (on a
ladder, mid-cutscene) does nothing, and using Dig or an Escape Rope from the menu hands
the screen back to the world by itself.

## What ends up on the top screen

**Automatically, all the time:**

| screen | on top |
|---|---|
| Overworld | the world (unchanged — as it should be) |
| Overworld menu (**X**) | the world, with the menu drawn in the top-right corner (below) |
| Bag | pocket tabs and item grid |
| Party | the Pokémon list |
| Pokédex — species grid | the grid |
| Pokédex — a Pokémon's detail level | **the area map** |
| PC box | the option list **and** the box itself — Pokémon and item storage |
| Field binary questions | the world, with `Yes / No` or `Oui / Non` beside the question |
| Field lists | the world: shops and the PC drawn on it, other NPC lists in the game's own top-screen window |
| Pokégear, main menu, trainer card, options | their UI |
| PC mailbox | the list, then the letter while reading, then the list again |
| Pokégear phone | speech during calls, reply choices when available, contacts after hangup |
| Name entry | the keyboard |
| New game — Oak's speech | his text, with his questions answered beside it (below) |
| Egg hatching | nickname choices beside the question. Use Up/Down, A to confirm or B for No |
| Certificates | the full certificate stays in place. Press A or B after a second to close |
| Credits | names by default. L + R switches to the walking trainers and back. The selected view stays until the finale |
| Flying | the flight animation, from the moment you confirm the destination |
| Dig, Escape Rope, Teleport | the world, not the menu you set off from |
| Evolution, and any move it teaches | the Pokémon, the narration and compact `Yes / No` choices |

**Select** (Right Shift in the standalone player) swaps the following views.
Press it again to return. L + R still works.

| Where | Second view |
|---|---|
| Trainer card | badge case. Left and Right still turn the card |
| Voltorb Flip | level and coin totals |
| Pal Pad, while viewing a friend | trainer details. Closing returns to the roster |
| Apricorn Box | descriptions |
| Ruins of Alph puzzle | reference picture |
| Dowsing Machine | radar. Walking or pressing A, X, Y or Start brings the field back |

The shortcut changes the view only. Moving puzzle tiles, scanning with the
radar and signing the Trainer card still require touch.

**In battle**, the scene stays up while you choose. The commands are drawn onto it:

| what is happening | on top |
|---|---|
| a turn is resolving | the battle scene |
| `Que doit faire …?` appears | the scene, with `ATTAQUE / SAC / POKéMON / FUITE` on it |
| you move the **D-pad** | the scene; the highlight moves with you |
| a yes/no question is asked | the scene, with a small `Oui / Non` box |
| you pick `ATTAQUE` | the move list |
| you pick `SAC` or `POKéMON` | the bag or the party |
| you confirm a move | the scene, immediately |

In **v0.5**, the first press works as soon as the game accepts commands.
Press **A** to choose the highlighted command. From **Fight**, press **Right**
for Bag or **Down** for Pokémon. Either path takes two presses to reach Run.
The cursor stops at the edges and remembers each battler's choice.

```
FIGHT     BAG
POKéMON   RUN
```

The second battler in a double battle gets Cancel in place of Run. The Safari
Zone and Bug Contest use the same grid with their own commands. Pal Park and
the first rival battle keep their smaller menus.

If the patcher cannot verify the game's input routines or fit the translated
labels, the patch log reports `keeping retail layout`. Fight then spans the
top row, with Bag, Run and Pokémon below. The first press may activate the
cursor on these builds.

**Binary questions in the overworld** stay on the world too. When Nurse Joy asks whether
to heal your Pokémon, `Oui / Non` or `Yes / No` appears at the right-hand end of her
dialogue. Use **Up / Down** to choose, **A** to confirm, or **B** to decline, exactly as in
the unpatched game. This applies to every field prompt that uses the same two-button
controller. Longer choices are covered below.

**After an evolution**, the questions about forgetting a move and giving up on teaching
it also stay beside the Pokémon. The small `Oui / Non` or `Yes / No` labels follow the
native selection. Use **Up / Down**, **A** and **B** exactly as before; the game still owns
the input and decides which branch to take.

**The overworld menu** is drawn on the world rather than swapped in:

| what is happening | on top |
|---|---|
| you press **X** | the world, with the menu in the top-right corner |
| you move the **D-pad** | the world; the highlight moves with you |
| you pick `SAC`, `POKéMON`, `POKéDEX`… | that screen, exactly as before |
| you come back from one | the world, with the menu still up |
| you press **B** or **X** | the world, menu gone |

It is laid out two columns by four, because that is the grid the game's own cursor walks:
up and down wrap **within a column**, and left and right jump between them. A single list
would have looked like the D-pad was broken, since DOWN only ever reaches four entries.

Entries you have not earned yet leave their slot **empty**, exactly as they do on the touch
screen — early in the game `SAC` sits alone in the left column with your name, `SAUVER` and
`OPTIONS` down the right, and `POKéDEX`, `POKéMON` and `POKéMATOS` appear in their own
places as you unlock them. The list never shuffles.

**The Safari Zone, the Bug Contest, Pal Park and the Union Room** have their own menus, with
`ABANDON` first, or `CHAT` and `LOG` added, and it is drawn the way each of them arranges
it. The ball counts and the contest Pokémon that the touch screen shows beside it are not
drawn; they are not choices.

The Trainer card row uses your name from the game's live menu. If the name
does not fit or the menu is still loading, it shows the localized Trainer
label (such as `DRESSEUR`) instead.

**Shops and the PC** draw their menus in the top-right corner instead of taking the screen:

| where | on top |
|---|---|
| a shop clerk | the shop, with `ACHETER / VENDRE / QUITTER` on it |
| the PC, choosing which | `PC DE LEO / MON PC / PANTHEON / DECONNEXION` |
| your own PC | `BOITE AUX LETTRES / CAPSULES BALL / ALBUM PHOTO / ETEINDRE` |
| the storage system | `DEPOSER` / `RETIRER` / `DEPLACER POKéMON`, `DEPLACER OBJETS`, `SALUT!` |
| you pick any of them | that screen, exactly as before |

The storage menu is drawn as the 2×3 grid it actually is, two lines to an entry, so the
D-pad moves through it the way it looks.

`MON PC` is the one place the patch supplies a word of its own: the touch screen shows your
name there, and the game only builds that at runtime, long after the labels are rasterised.

**Most other list menus** — fossil revival, the apricorn juice stand, the Pokéathlon
Dome's counters and the many one-off NPC choices — open in the **game's own top-screen
list window** over the world, with its own cursor, scrolling and help text. HGSS still has
the window Diamond and Pearl used for these, and it reads the same menu the touch screen
does, so the words are always the game's. **B** behaves as on the touch screen.

Lists laid out over two lines or in columns on the touch screen open there too. The
top-screen window draws one line per entry, so a two-line entry is folded onto one. An
indented second line, as in the move tutors' lists, becomes a column shared by the whole
list, so the prices line up; any other second line is joined with a space (*DEPOSIT
POKéMON*, the Pokéathlon courses, *PROTEIN 1 BP* in the Battle Frontier shops). Price
columns that are already on one line (the drink machines, the Game Corner's coins, the
day-care's levels) keep their column, and the window is made wide enough for it. The **Battle Frontier move tutors'** list opens the same way, moves on the
left and BP on the right; **B** is *QUIT*, as on the touch screen.

Some lists still swap to the touch screen:

- a list that would land on a box the script already has up, such as Mom's savings;
- an entry with formatting the patch does not know, more than one line break, or a column
  its own text runs past (possible in a translation, since the top window's text starts
  further right than the touch screen's).

**Starting a new game**, Oak's questions are answered on his own screen:

| what is happening | on top |
|---|---|
| Oak talking | Oak, as always |
| the tutorial menu (three options) | the menu — this one still swaps |
| `Es-tu un garçon?` | Oak, with `GARÇON` and `FILLE` beside the text, left/right |
| confirming your gender | Oak, with `OUI / NON` stacked, up/down |
| entering your name | the keyboard — the one deliberate swap |
| confirming your name | Oak, with `OUI / NON` |

The gender options sit side by side and the confirmations stack, because that is how the
game reads them: the gender question moves on left and right, the confirmations on up and
down. The highlight follows whichever the game's own cursor is on. Its selected band takes
the theme's colour (grey, gold or silver), like every other choice the patch draws. The
small "look at the bottom screen" indicator embedded in Oak's question text is suppressed,
so it does not flash immediately before the custom choices appear.

**L + R** still works during a battle. It holds until the menu you are on changes, so
backing out of the move list hands control back to the patch.

## Emulator setup (melonDS)

- `Config → Screen sizing → **Top only**`
- Turn integer scaling **off** so the single screen fills the panel
- Map **L** and **R** somewhere reachable — you should rarely need them, but they are the
  manual override
- Optionally bind melonDS's own `HK_SwapScreens` to a spare button as a second escape
  hatch; it works independently of the in-ROM toggle

On a Steam Deck, EmuDeck's melonDS works well with the same settings.

## Known limitations

- **Touch is physically the lower LCD.** Anything shown on the top screen cannot be
  tapped, so everything must be done with buttons. That is fine for battles, bag, party
  and menus, which are all button-navigable.
- **Some screens deliberately stay on the bottom** because they genuinely need the
  stylus: the trainer-card signature, the Ruins of Alph sliding puzzles, the Pokéathlon
  and the Union Room's group drawing. Press L+R to reach them.
- A **source-level** audit against the decompilation found the Alph puzzle to be the only
  genuinely touch-only screen it covers, and cleared everything else it covers as
  button-navigable. But 75 of 119 code overlays were still raw assembly in pret when that
  audit was done, including the bag and the PC box, so it is a lower bound rather than a
  clearance — see [AUDIT.md](AUDIT.md).
- **19 applications set no display routing of their own** and simply inherit whatever is
  current. All of them have been checked against the decompilation; Oak's speech, the Pal
  Pad and the rankings viewer were wrong and are handled explicitly, as are three screens
  outside that list (the evolution scene, the fly map and the move relearner). The
  verdict for each is in [AUDIT.md](AUDIT.md). The ones not yet played are still the
  likeliest place for a remaining wrong screen.
- If a screen is on the wrong side, **L+R always works** as an escape hatch.

## Troubleshooting

**The patcher says my ROM is unrecognised.** Only French SoulSilver/HeartGold and US
HeartGold have been tested. The
patch still applies — it locates code by instruction shape, not fixed offsets — but please
report whether it worked.

**A screen is on the wrong side.** Press L+R, then please open an issue. Two things make
it far quicker to fix, and both are cheap:

1. a **screenshot** of both screens at the bad moment;
2. a **melonDS savestate** taken there.

With a savestate the cause is usually identifiable without guessing:

```bash
python tools/savestate.py hook mystate.mln
```

That prints the patch's own variables — which latch is set, what the game's task manager
is running — and it is how most of the awkward bugs in this project were actually found.
Reasoning without it produced several confident wrong answers.

**The game does not boot.** Check you patched a clean, un-trimmed dump — run
`python patch.py yourrom.nds --identify` and compare the SHA-1 with the tested dumps
listed in `onescreen/rom.py` (a patch run also says `Verified`, or prints a `WARNING` when
the SHA-1 does not match).
