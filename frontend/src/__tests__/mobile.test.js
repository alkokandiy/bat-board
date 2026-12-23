/**
 * The phone rules that nothing else can catch.
 *
 * jsdom applies no Tailwind, so a CSS conflict is invisible to a rendering
 * test — and the worst bug in this phase was exactly that: `.px-safe` and
 * `p-4` set the same two properties, mine landed later in the stylesheet,
 * and the whole app rendered with zero horizontal padding. It looked
 * deliberate. These read the source instead.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const SRC = join(dirname(fileURLToPath(import.meta.url)), '..');
const ROOT = join(SRC, '..');

const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
  const full = join(dir, e.name);
  if (e.isDirectory()) return e.name === '__tests__' ? [] : walk(full);
  return /\.jsx?$/.test(e.name) ? [full] : [];
});

const FILES = walk(SRC).map((f) => [f.replace(`${SRC}/`, ''), readFileSync(f, 'utf8')]);
const html = readFileSync(join(ROOT, 'index.html'), 'utf8');
const css = readFileSync(join(SRC, 'index.css'), 'utf8');

/** Every class list in the source, however it is written. */
const classLists = (source) =>
  [...source.matchAll(/className=(?:"([^"]*)"|\{`([^`]*)`\})/g)]
    // Keep what is INSIDE an interpolation, stripped of its syntax. The
    // padding that `px-safe` clobbered lived in a ternary — throwing
    // `${...}` away made the one real instance invisible to this check.
    .map((m) => (m[1] ?? m[2])
      .replace(/\$\{([^}]*)\}/g, (_, inner) => inner.replace(/[^\w\s:[\]/.%-]/g, ' '))
      .replace(/\s+/g, ' '));

describe('the shell', () => {
  it('asks for the safe areas, or env() reads as zero everywhere', () => {
    // Must be the meta tag, not any mention: the first version of this
    // test passed on the HTML comment that explains the meta tag.
    const meta = html.match(/<meta name="viewport" content="([^"]*)"/);
    expect(meta?.[1]).toContain('viewport-fit=cover');
  });

  it('declares a theme colour matching the page', () => {
    // Safari tints the status bar from what is near the top. A mismatch
    // shows as a bright strip above the header.
    expect(html).toMatch(/name="theme-color" content="#0b0b0f"/);
  });

  it('ships a manifest and an icon, so it can be added to a home screen', () => {
    expect(html).toMatch(/rel="manifest"/);
    expect(html).toMatch(/rel="apple-touch-icon"/);
  });

  it('loads its fonts in one request', () => {
    // Four render-blocking stylesheets, one of which was never applied.
    const requests = html.match(/fonts\.googleapis\.com\/css2/g) || [];
    expect(requests.length).toBe(1);
  });
});

describe('no viewport unit that lies about its height', () => {
  it('uses dvh rather than vh for anything full-height', () => {
    // iOS counts the URL bar towards `vh` but not towards what you can
    // see, so a 100vh shell hangs ~60px off the bottom of the screen.
    const offenders = FILES
      .filter(([, src]) => /h-screen(?![a-z-])|100vh/.test(src))
      .map(([name]) => name);
    expect(offenders).toEqual([]);
  });
});

describe('the safe-area utilities', () => {
  const SAFE = /\b(p[btlrxy]?-safe)\b/;
  // They SET padding. Anything that also sets the same side wins or loses
  // by stylesheet order, which is not a thing to leave to chance.
  const CLASHES = {
    'pt-safe': /\b(p-\d|py-\d|pt-\d)/,
    'pb-safe': /\b(p-\d|py-\d|pb-\d)/,
    'pl-safe': /\b(p-\d|px-\d|pl-\d)/,
    'pr-safe': /\b(p-\d|px-\d|pr-\d)/,
    'px-safe': /\b(p-\d|px-\d|pl-\d|pr-\d)/,
  };

  it('never sits on an element that also sets that padding', () => {
    const offenders = [];
    for (const [name, src] of FILES) {
      for (const list of classLists(src)) {
        const safe = list.match(SAFE)?.[1];
        if (!safe) continue;
        // Responsive overrides are fine: they are a different breakpoint.
        const bare = list.replace(/\b\w+:[^\s]+/g, ' ');
        if (CLASHES[safe]?.test(bare)) offenders.push(`${name}: ${list.trim()}`);
      }
    }
    expect(offenders).toEqual([]);
  });

  it('is defined for every side the source uses', () => {
    const used = new Set(FILES.flatMap(([, src]) =>
      [...src.matchAll(/\b(p[btlrxy]?-safe|mb-safe)\b/g)].map((m) => m[1])));
    for (const name of used) expect(css).toContain(`.${name} {`);
  });
});

describe('touch', () => {
  it('hides nothing behind hover alone', () => {
    // There is no hover on a touchscreen: such a control is invisible, or
    // needs a first tap that does nothing but reveal it. The delete button
    // on a money row was one of eight.
    const offenders = FILES
      .filter(([, src]) => /(?<!can-hover:)opacity-0 group-hover:opacity-100/.test(src))
      .map(([name]) => name);
    expect(offenders).toEqual([]);
  });

  it('pins inputs at 16px, because Safari zooms below that and stays zoomed', () => {
    expect(css).toMatch(/input,\s*\n?\s*select,\s*\n?\s*textarea\s*\{[^}]*font-size:\s*16px/);
  });

  it('kills the grey tap flash', () => {
    expect(css).toMatch(/-webkit-tap-highlight-color:\s*transparent/);
  });

  it('stops the page rubber-banding behind a sheet', () => {
    expect(css).toMatch(/overscroll-behavior-y:\s*none/);
  });
});

describe('the face', () => {
  const read = (rel) => readFileSync(join(ROOT, rel), 'utf8');

  it('keeps an editable source for the mark', () => {
    // The icon shipped as four PNGs made by a script in a temp folder, so
    // nobody could change it — which is the one thing the phase that asked
    // for it said not to do. The SVG is the source AND the favicon.
    const svg = read('public/icons/bat.svg');
    expect(svg).toContain('<svg');
    expect(html).toContain('type="image/svg+xml" href="/icons/bat.svg"');
  });

  it('draws the PNGs from that source and not from a second copy', () => {
    // Two copies of a drawing drift the first time one is edited. The
    // script parses the SVG rather than holding the numbers again.
    const script = read('scripts/make_icons.py');
    expect(script).toMatch(/bat\.svg/);
    expect(script).toMatch(/ET\.parse/);
  });
});

describe('the bottom edge', () => {
  it('leaves the tab bar alone', () => {
    // The soundtrack bar sat at `bottom-0` over `z-[999]`, which on a phone
    // is exactly where the tab bar is. Playing a track hid every way out of
    // the screen, and the only escape was a full reload.
    const offenders = [];
    for (const [name, src] of FILES) {
      if (name.endsWith('DashboardLayout.jsx')) continue;   // it IS the bar
      for (const list of classLists(src)) {
        if (!/\bfixed\b/.test(list)) continue;
        if (!/(^|\s)bottom-0(\s|$)/.test(list)) continue;
        // Fine if it only sits there once there is no tab bar to cover.
        if (!/sm:bottom-0/.test(list)) offenders.push(`${name}: ${list.trim()}`);
      }
    }
    expect(offenders).toEqual([]);
  });

  it('keeps a permanent bar below the overlays', () => {
    // A modal backdrop and the Picker's portal are MEANT to outrank
    // everything — that is what an overlay is for. The rule is about bars
    // that are on screen the whole time: one of those at z-999 covers the
    // dialog you just opened, and the tab bar underneath it.
    const offenders = [];
    for (const [name, src] of FILES) {
      for (const list of classLists(src)) {
        if (!/\bfixed\b/.test(list) || /\binset-0\b/.test(list)) continue;
        const z = list.match(/z-\[(\d+)\]/);
        if (z && Number(z[1]) >= 100) offenders.push(`${name}: z-[${z[1]}]`);
      }
    }
    expect(offenders).toEqual([]);
  });
});

describe('what a phone sees first', () => {
  it('shows the habits before the form for adding one', () => {
    // Stacked, the form came first, so opening Habits meant looking at an
    // empty form and scrolling past all of it to reach your own habits.
    const src = FILES.find(([n]) => n.endsWith('HabitsPanel.jsx'))[1];
    expect(src).toMatch(/order-2 lg:order-1/);
    expect(src).toMatch(/order-1 lg:order-2/);
  });

  it('shows one pane at a time in Notes', () => {
    // Two panes side by side need two panes' worth of width. The 320px
    // list ate the screen and the editor was off the right edge, so
    // tapping a note highlighted it and nothing else happened.
    const src = FILES.find(([n]) => n.endsWith('NotesPanel.jsx'))[1];
    // The LIST pane specifically. A looser check passed on the editor
    // pane's own `hidden sm:flex` and missed the list going back to
    // permanently visible.
    const list = classLists(src).find((c) => /sm:w-80/.test(c));
    expect(list).toBeDefined();
    expect(list).toMatch(/hidden sm:flex/);
    // And a way back out of a note once you are in one.
    expect(src).toMatch(/All notes/);
  });
});

describe('dialogs', () => {
  it('are bottom sheets on a phone and centred above it', () => {
    // A centred card on a 375px screen is a desktop dialog that happens to
    // fit. A sheet is what the thumb expects and where the thumb already is.
    const offenders = [];
    for (const [name, src] of FILES) {
      for (const list of classLists(src)) {
        if (!/\bfixed\b/.test(list) || !/\binset-0\b/.test(list)) continue;
        if (!/\bitems-center\b/.test(list)) continue;
        if (!/items-end/.test(list)) offenders.push(`${name}: ${list.trim()}`);
      }
    }
    expect(offenders).toEqual([]);
  });
});

describe('cards that carry a picture', () => {
  it('are wider than tall on a phone, so a list is a list', () => {
    // A 4:3 cover on a 375px screen made one library card fill the whole
    // viewport: a shelf you have to scroll to see two things on is not a
    // shelf. jsdom applies no Tailwind, so this reads the source — the only
    // way to notice a ratio that silently went back to square.
    const [, src] = FILES.find(([name]) => name.endsWith('LibraryPanel.jsx'));
    // "Wider than tall" is too weak a bar: 4:3 passes it and is exactly the
    // ratio that made one card fill a phone. The phone value has to be
    // properly letterboxed, and the wider screens' no worse than 16:9.
    const found = [...src.matchAll(/(sm:)?aspect-\[(\d+)\/(\d+)\]/g)]
      .map(([, wide, w, h]) => ({ wide: Boolean(wide), r: Number(w) / Number(h) }));
    expect(found.length).toBeGreaterThan(0);
    for (const { wide, r } of found) expect(r).toBeGreaterThanOrEqual(wide ? 16 / 9 : 2);
  });
});
