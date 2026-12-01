> The usage rules of nmcclure-ui 0.2.0 (NCMcClure/nmcclure-ui at v0.2.0), copied by the design area's adopt route. Change them in the system; an upgrade replaces this file.

# House style: everything here obeys it

- Every colour is a house token in `registry/core/css/house.css` (`--house-*`). No hex, rgb, hsl or oklch value anywhere else under `registry/` (`test/house-style.test.ts` sweeps for it), save an `import.lock.json`: it records what the transform removed and ships in no item. Its `:root` and `.dark` blocks stay flat, one block each with no nested rule, and colours in them stay hex: consumers parse them.
- Monochrome first: neutrals carry the page and it should read in greyscale. Every colour has a job (page, face, ink, quiet line, accent, hue); a colour with no job is decoration, and it goes.
- One orange accent, and it means "look here now". Nothing else is fully orange. Destructive is `--house-accent-ink`, never a new red.
- Hues (`--house-hue-*`: blue, green, violet, yellow, pink) only tell things apart, two to four at a time, and feed the charts. A hue never means good or bad and never does the accent's job.
- Dim by colour, not by opacity: a disabled or receded thing moves toward `--house-ink-3` or the page, with solid faces.
- No shadow, gradient, glow, blur or overshoot. Depth is a hairline and a face tone.
- Corners are square everywhere: no `border-radius`, no radius token (`--radius: 0`, not a knob). Only a dot is round, since a dot has no corner.
- Focus is one 2px outline in `--house-focus` (accent-ink in light, accent in dark), offset 2px, never removed; a component brings no focus style of its own. The one exception: a popup's own panel that script focused (a `dialog` or `menu` with `tabindex="-1"`) shows none; its items keep theirs.
- A ring that is not the focus ring (an edge, a state mark) is drawn as a hairline border in the ring's colour (owner ruling 2026-11-17).
- Motion is functional and always eases out (`--house-ease`, `--house-dur`). No bounce, no spring.
- Type: Manrope and DM Mono only. Headings Manrope 500 with tight tracking, from nmcclure.com's scale (`--house-text-*`, `--house-text-display` the largest); body at `--house-ink-2`. Labels and controls are small lowercase DM Mono 300 (`.label`): write their words as they are read and let CSS set the case.
- Content set in mono (an identifier, a command, a path) keeps its case; labels and controls are lowercase (owner ruling 2026-11-17).
- Upstream's `text-4xl` and up cap at the h2 (32px at most), so an imported component never draws at the fluid title sizes; big type is asked for as `text-title` or `text-display` (owner ruling 2026-11-17).
- A variable is defined in one place: `--house-*` in `house.css`; every theme name (`--color-*`, sizes, fonts, ease) and shadcn's bare names (`--background`, `--chart-1`) in `house-theme.css`, declared on `:root` always (`@theme static`); a component's own in the same file. Any other `var()` fails the used-is-defined gate (`test/support/class-gates.ts`) unless it is a library's, listed in `test/gate-allow.json` with a reason.
- Components are Tailwind v4 utilities over shadcn names mapped onto `var(--house-*)`, never a value. Join classes with `cn()`; add a variant to the component rather than restyling one at a call site.
- A Button with no variant is the filled primary, as upstream; outline is asked for by name (owner ruling 2026-11-17).
- A pressed Toggle (so a pressed ToggleGroupItem) is the lit one, as an on switch is: the ink face (`primary`) with `primary-foreground` on it and on all it holds, never the orange; disabled and pressed takes the third ink (owner ruling 2026-11-18).
- Button's default and lg sizes take the card-table Button's padding: 12px each side (16px on a coarse pointer), the icon side one step in (10px, 14px on a coarse pointer), an 8px gap; xs, sm and the icon sizes keep upstream's (owner ruling 2026-11-17).
- Contrast: text tokens 4.5:1 and the focus ring and line 3:1 on page, panel and sunk, in both themes (`test/contrast.test.ts`). `ink-3` is meta only, never body text. A pair below its floor goes to the owner to rule on; never change a colour or exempt a pair to make a test pass.
- Accent-ink (so destructive too) and the hues are never small text on the sunk face; on sunk they are marks at 3:1 (owner ruling 2026-11-17, `NOT_TEXT_ON`).
- Light and dark both ship. Check any visual change in both, and at phone width.
- Where sources disagree, the portfolio's card-table branch wins over picture-this and the live site.
