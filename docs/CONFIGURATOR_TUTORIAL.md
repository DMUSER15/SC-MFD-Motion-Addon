# SC MFD2 configurator — a short tutorial

The configurator (`sc-mfd2-config`, or **MFD2 configurator** on the MFD2 card of the SC Motion
control window) edits `mfd2.json`. Open it on your main monitor while MFD2 runs on the touch
screen: every **Save** (Ctrl+S) shows on the running MFD2 within about a second. Motion is never
touched.

What applies at once: layouts, pages, keys, looks, functions and logic, profiles, key binds,
drawer programs. What needs **Restart MFD2** (control window): screens, Stream Decks, ports, key
output, frame rate. Restart MFD2 makes its virtual keyboard again, so do it when you are not
seated with motion running.

---

## 1. Find your way around

Tabs along the top: **Layouts** (the page editor, where you spend most time), Functions,
Profiles, Screens & decks, Hotkeys & HOTAS, Game keys, Drawer apps, Boot screen, Problems.

The Layouts tab has three parts:

- **Layout** and **Pages** bars at the top: pick the layout (one per manufacturer, plus
  *nominal* for everything else) and the page you are editing.
- The **preview** in the middle: the real MFD picture, drawn by the same code as the MFD.
- The **inspector** (the selected key) and the **function library** on the right.

The preview runs **demo telemetry**: a demo ship flies, values move and the ship changes every
minute. Pick a ship with the ship box to see that ship's layout.

## 2. Put a key on the page

1. Find the function in the library (type in *search*, e.g. `gear`).
2. Drag it onto a free cell of the preview. It lands with a sensible size.
   Or click an empty cell first and double-click the function.
3. The inspector on the right now shows it: change the **Label**, **Border**, **Colour**, **Text
   size**, fonts, or give it a picture / GIF.

Colours of the tier tags in the library: **STATE** (read back from the game), **DISPLAY**
(a value or lamp), **ACTION** (sends a key; the game does not say what happened), **≈** (worked
out from other values), **5.0** (needs Star Citizen 5.0 telemetry).

## 3. Move, swap, resize

- **Move**: drag a key to a free place.
- **Swap**: drag a key onto another key. When the other one fits where yours was, the two swap
  places (two keys side by side simply change places).
- **No room to swap**: your key takes the place and the keys it covers go to the
  **pieces board** under the preview — like the letter rack in Scrabble. Drag a piece from the
  board back onto the page whenever you like; whatever it lands on goes to the board in turn.
  The board is saved with the page; the MFD does not show it. ✕ deletes a piece.
  **⇩ Park** in the inspector sends the selected key to the board by hand.
- **Resize**: drag the small square at the bottom-right corner of the selected key, or change
  *wide* / *high* in the inspector. A key grows into the free cells to its right (below) first,
  then to its left (above). When there is not enough room it grows as far as it can and the
  status line says so — move or park the neighbours to make room.
- Arrow keys nudge the selected key one cell; Delete removes it.

## 4. Test it like in the game

Two switches above the preview:

- **Demo telemetry**: on = values move; off = values hold still at one moment, so you can look
  at a state in peace.
- **▶ Test presses**: clicks now press keys like your finger on the MFD. Nothing is sent to the
  game.
  - Page arrows and tabs change pages; **APPS** opens the drawer; the **keyboard** and the
    **calculator** open and work (their keys show what would be typed).
  - A key with states shows its **next state** with each press, as if the game had answered:
    **MODE** goes SCM → STEALTH → NAV, **GEAR** up → down, lights on → off … so you can check
    every look and colour. Display-only lamps cycle too.
  - Hold-to-confirm keys (DANGER tray) fill their ring while you hold the mouse button.
  - The status line says what a press would send: `test: state → NAV · would send B`.
  - **reset states** forgets the picked states (keys follow the telemetry again).
  - Turn **▶ Test presses** off to edit again; the page you ended on stays open.

## 5. Pages and navigation

- **+ page**, **✎ rename**, **copy**, **◂ earlier / later ▸** (page order), 🗑 in the Pages bar.
- New layouts and new pages start with **APPS** in the top-left cell and the page control next to
  it. Every built-in page keeps APPS in that cell; please keep it there on your own pages too, so
  the drawer is always under the same finger.
- *Layout look and page navigation* (above the preview): skin, fonts, accent colour, grid size,
  and how pages change (◂ arrows ▸, tabs, or a ☰ drawer).

## 6. Use a layout for a ship

**Use for…** in the Layout bar adds a rule for the preview ship: just this ship, its family, its
manufacturer, or every ship of its class (Small, Medium, Large, Gravlev, Ground, On foot). The
**Profiles** tab lists the rules; the first matching rule wins.

## 7. Keys that do something in the game

A key with an ACTION needs a game key. **Game keys** reads your Star Citizen `actionmaps.xml`
(point it at the file once) or lets you type a bind. A key with no bind shows **NO KEY** on the
MFD and refuses presses (nothing is ever sent blind). **Hotkeys & HOTAS** lets you move between
pages and keys with a joystick button or a keyboard key (learn mode reads the device; it never
grabs it).

## 8. Drawer, keyboard and calculator

The drawer (APPS) always starts with the MFD's own **keyboard** and **calculator**; both are drawn
on the touch screen only and type into the game through MFD2's virtual keyboard (the game keeps
focus). The keyboard has F1–F12, ⇧ SHIFT (double tap = CAPS LOCK), CTRL and ALT for the next key.
The calculator's **TYPE** types the result into the focused window. **Drawer apps** adds your own
programs after them.

## 9. Save, undo, problems

- **Save** (Ctrl+S) writes `mfd2.json` and keeps the previous file as `mfd2.json.bak`.
- Closing with unsaved changes asks first.
- **Problems** lists anything the MFD would skip (unknown functions, overlapping keys, keys
  outside the grid, bad pictures or fonts). Overlapping or outside keys are also outlined red on
  the preview.

## 10. Updating the built-in layouts

Your file keeps the layouts it was written with. After an MFD2 update with new built-in layouts,
`sc-mfd2 init --layouts` replaces only the built-in layouts (nominal, aegis, anvil, drake, origin,
misc, rsi, crusader) and keeps everything else. Edit a copy (**Duplicate**) if you want to keep
your own version of a built-in layout through such updates.
