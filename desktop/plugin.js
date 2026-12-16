/**
 * Optic for Hermes — compact desktop panel (Windows 95 chrome, rust accents).
 *
 * Laid out from what the panel is for, not from decoration:
 *  - One window. Menu bar for rare actions, toolbar for frequent ones, status bar for state.
 *  - Readout: a one-line summary, first impressions, and a fix list with a details pane.
 *  - Tabs: Readout · Test a Draft (What-If Signal Simulator) · Connection Map · Accounts & Privacy.
 *  - "Fix with Hermes" dispatch and persistent "Mark done" tracking.
 *  - A slow, deliberate Setup wizard: one decision per page, nothing runs until the last page.
 *  - Privacy order is unchanged: 1. Offline local read -> 2. Encrypted temp cleanup -> 3. Public check.
 */
import { useEffect, useRef, useState } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'
import {
  PALETTE_AREA,
  ROUTES_AREA,
  SIDEBAR_NAV_AREA,
  host,
  useQuery,
  useQueryClient
} from '@hermes/plugin-sdk'

/* h(type, props, ...children): a small wrapper over the JSX runtime. */
function h(type, props, ...children) {
  const p = props ? { ...props } : {}
  const key = p.key
  if (key !== undefined) delete p.key
  if (children.length === 1) p.children = children[0]
  else if (children.length > 1) p.children = children
  return children.length > 1 ? jsxs(type, p, key) : jsx(type, p, key)
}
const kids = c => (Array.isArray(c) ? c : [c])
const plural = (n, one, many) => `${n} ${n === 1 ? one : many || `${one}s`}`
const lowerFirst = t => {
  const first = String(t || '').split(' ')[0]
  return /^[A-Z][a-z]/.test(first) && !/[A-Z]/.test(first.slice(1)) ? t[0].toLowerCase() + t.slice(1) : t
}

/* The saved headline is written at check time. Once items are marked done it can point
   at something already handled, so rebuild its first sentence from what is still open. */
function liveHeadline(headline, active, doneCount) {
  const m = String(headline || '').match(
    /^(?:\d+ things? could hurt how (.+?) reads you\. Start with: .+?\.|Mostly solid\. \d+ things? worth fixing before (.+?) looks\.)((?: \(Only your local files were checked\.\)| Couldn't check .+)?)$/
  )
  if (!m || !doneCount) return headline
  const who = m[1] || m[2]
  const high = active.filter(i => i.priority === 'high')
  const lead = high.length
    ? `${plural(high.length, 'thing')} could hurt how ${who} reads you. Start with: ${lowerFirst(high[0].title)}.`
    : active.length
      ? `Mostly solid. ${plural(active.length, 'thing')} worth fixing before ${who} looks.`
      : `Nothing left to fix before ${who} looks.`
  return lead + (m[3] || '')
}

const OVERVIEW_KEY = ['plugin-optic', 'overview']
const SETUP_KEY = 'optic.setup.v1'

const LENS_TABS = [
  {
    id: 'career',
    label: 'Recruiter',
    who: 'Recruiters & hiring managers',
    subtitle: 'Does your story hold together from resume to public profiles?',
    readHeading: 'How a recruiter reads you at a glance',
    goalHint: 'e.g. Backend engineer who ships reliable systems'
  },
  {
    id: 'founder',
    label: 'Investor',
    who: 'Investors, clients & partners',
    subtitle: 'Do you project one clear narrative backed by shipped work?',
    readHeading: 'How an investor or buyer reads you at a glance',
    goalHint: 'e.g. Founder with a clear product and real users'
  },
  {
    id: 'visa',
    label: 'Visa Review',
    who: 'Application & consistency reviewers',
    subtitle: 'Do your dates align and is your 5-year account list complete?',
    readHeading: 'How a consistency reviewer reads your timeline',
    goalHint: 'e.g. One consistent timeline, every account listed'
  },
  {
    id: 'shadow',
    label: 'Anyone Online',
    who: 'A stranger with a search bar',
    subtitle: 'What personal details or separate accounts can someone connect?',
    readHeading: 'What a stranger can piece together quickly',
    goalHint: 'e.g. Work is easy to find, private life is not'
  }
]
const LENS_BY_ID = Object.fromEntries(LENS_TABS.map(t => [t.id, t]))
const REGIONS = [
  ['global', 'Global'],
  ['us', 'US'],
  ['india', 'India']
]
const REGION_IDS = REGIONS.map(r => r[0])
const VIEWS = [
  ['readout', 'Readout'],
  ['simulator', 'Test a Draft'],
  ['map', 'Connection Map'],
  ['privacy', 'Accounts & Privacy']
]
const PHASES = [
  ['local', 'Read on this Mac (offline)'],
  ['purge', 'Erase working copies'],
  ['external', 'Check what’s public']
]

const SETUP_STEPS = [
  { id: 'welcome', nav: 'Welcome', glyph: 'eye', title: 'Welcome to Optic Setup' },
  { id: 'promise', nav: 'How it works', glyph: 'lock', title: 'How it works' },
  { id: 'consent', nav: 'Consent', glyph: 'check', title: 'Before you start' },
  { id: 'reader', nav: 'Reader', glyph: 'people', title: 'Who are you preparing for?' },
  { id: 'accounts', nav: 'Accounts', glyph: 'card', title: 'Your accounts' },
  { id: 'folders', nav: 'Folders', glyph: 'folder', title: 'Folders to read' },
  { id: 'web', nav: 'Public check', glyph: 'globe', title: 'Public check' },
  { id: 'review', nav: 'Review', glyph: 'list', title: 'Ready to run' }
]
const RUN_STEP = SETUP_STEPS.length

function loadSetup() {
  try {
    const raw = globalThis.localStorage && globalThis.localStorage.getItem(SETUP_KEY)
    const v = raw ? JSON.parse(raw) : null
    return v && typeof v === 'object' ? v : {}
  } catch {
    return {}
  }
}

function saveSetup(patch) {
  try {
    const next = { ...loadSetup(), ...patch, v: 1 }
    globalThis.localStorage && globalThis.localStorage.setItem(SETUP_KEY, JSON.stringify(next))
  } catch {
    /* storage can be unavailable; setup still works for this session */
  }
}

function prefersReducedMotion() {
  try {
    return Boolean(globalThis.matchMedia && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches)
  } catch {
    return false
  }
}

/* 10x7 screen glyphs for the little CRT icon ('#' = lit pixel). */
const GLYPHS = {
  eye: ['..........', '..######..', '.#..##..#.', '#..####..#', '.#..##..#.', '..######..', '..........'],
  lock: ['...####...', '..#....#..', '..#....#..', '.########.', '.###..###.', '.########.', '..........'],
  check: ['.........#', '........#.', '.#.....#..', '..#...#...', '...#.#....', '....#.....', '..........'],
  people: ['.##....##.', '.##....##.', '..........', '####..####', '####..####', '####..####', '..........'],
  card: ['##########', '#.##.....#', '#.##.###.#', '#....###.#', '#.##.....#', '##########', '..........'],
  folder: ['.###......', '#...#####.', '#........#', '#........#', '#........#', '##########', '..........'],
  globe: ['...####...', '..#.##.#..', '.#..##..#.', '.########.', '.#..##..#.', '..#.##.#..', '...####...'],
  list: ['#.######..', '..........', '#.#######.', '..........', '#.#####...', '..........', '#.######..'],
  hourglass: ['.########.', '..#....#..', '...#..#...', '....##....', '...#..#...', '..#....#..', '.########.'],
  cross: ['.#......#.', '..#....#..', '...#..#...', '....##....', '...#..#...', '..#....#..', '.#......#.']
}

const SVG_URI = s => `url("data:image/svg+xml;utf8,${s.replace(/#/g, '%23')}")`
const CHECK_SVG = SVG_URI(
  "<svg xmlns='http://www.w3.org/2000/svg' width='7' height='7' shape-rendering='crispEdges'><path fill='black' d='M6 0h1v1h-1zM5 1h2v1h-2zM0 2h1v1h-1zM4 2h3v1h-3zM0 3h2v1h-2zM3 3h3v1h-3zM0 4h5v1h-5zM1 5h3v1h-3zM2 6h1v1h-1z'/></svg>"
)
const BTN_FRAME =
  "<rect width='16' height='16' fill='#c0c0c0'/><rect width='15' height='1' fill='#fff'/><rect width='1' height='15' fill='#fff'/><rect x='1' y='1' width='13' height='1' fill='#dfdfdf'/><rect x='1' y='1' width='1' height='13' fill='#dfdfdf'/><rect x='15' width='1' height='16' fill='#000'/><rect y='15' width='16' height='1' fill='#000'/><rect x='14' y='1' width='1' height='14' fill='#808080'/><rect x='1' y='14' width='14' height='1' fill='#808080'/>"
const arrowSvg = d =>
  SVG_URI(
    `<svg xmlns='http://www.w3.org/2000/svg' width='16' height='16' shape-rendering='crispEdges'>${BTN_FRAME}<path fill='#000' d='${d}'/></svg>`
  )
const ARROW_DOWN = arrowSvg('M4 6h7v1h-7zM5 7h5v1h-5zM6 8h3v1h-3zM7 9h1v1h-1z')
const ARROW_UP = arrowSvg('M7 6h1v1h-1zM6 7h3v1h-3zM5 8h5v1h-5zM4 9h7v1h-7z')
const ARROW_LEFT = arrowSvg('M6 7h1v1h-1zM7 6h1v3h-1zM8 5h1v5h-1zM9 4h1v7h-1z')
const ARROW_RIGHT = arrowSvg('M6 4h1v7h-1zM7 5h1v5h-1zM8 6h1v3h-1zM9 7h1v1h-1z')

const OX_CSS = `
#optic-ox {
  --ox-face: #c0c0c0;
  --ox-rust: #8b3a12;
  --ox-rust-ink: #7a2e0e;
  --ox-dim: #404040;
  --ox-tip: #ffffe1;
  --ox-font: Tahoma, "MS Sans Serif", "Microsoft Sans Serif", Geneva, Verdana, sans-serif;
  --ox-mono: "Lucida Console", Monaco, "Courier New", monospace;
  --ox-serif: "Times New Roman", Times, Georgia, serif;
  --ox-raised: inset -1px -1px #000, inset 1px 1px #dfdfdf, inset -2px -2px #808080, inset 2px 2px #fff;
  --ox-btn: inset -1px -1px #000, inset 1px 1px #fff, inset -2px -2px #808080, inset 2px 2px #dfdfdf;
  --ox-pressed: inset -1px -1px #fff, inset 1px 1px #000, inset -2px -2px #dfdfdf, inset 2px 2px #808080;
  --ox-sunken: inset -1px -1px #fff, inset 1px 1px #808080, inset -2px -2px #dfdfdf, inset 2px 2px #000;
  --ox-well: inset -1px -1px #fff, inset 1px 1px #808080;
  --ox-dither: conic-gradient(#fff 25%, #c0c0c0 0 50%, #fff 0 75%, #c0c0c0 0);

  position: relative;
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 520px;
  background: var(--ox-face);
  color: #000;
  color-scheme: light;
  font-family: var(--ox-font);
  font-size: 11px;
  line-height: 1.32;
  text-align: left;
  box-sizing: border-box;
  cursor: default;
}
#optic-ox *, #optic-ox *::before, #optic-ox *::after { box-sizing: border-box; }
#optic-ox, #optic-ox * { scrollbar-width: auto; scrollbar-color: auto; }
#optic-ox p { margin: 0; }
#optic-ox ::selection { background: var(--ox-rust); color: #fff; }
#optic-ox .ox-dim { color: var(--ox-dim); }
#optic-ox .ox-grow { flex: 1 1 auto; min-width: 0; }
#optic-ox .ox-row { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; min-width: 0; }
#optic-ox .ox-between { justify-content: space-between; }
#optic-ox .ox-stack { display: flex; flex-direction: column; gap: 5px; min-width: 0; }
#optic-ox .ox-mono { font-family: var(--ox-mono); }

/* Scrollbars */
#optic-ox ::-webkit-scrollbar { width: 16px; height: 16px; }
#optic-ox ::-webkit-scrollbar-track { background-color: #dfdfdf; background-image: conic-gradient(#c0c0c0 25%, #fff 0 50%, #c0c0c0 0 75%, #fff 0); background-size: 2px 2px; }
#optic-ox ::-webkit-scrollbar-thumb { background: #c0c0c0; box-shadow: inset -1px -1px #000, inset 1px 1px #fff, inset -2px -2px #808080, inset 2px 2px #dfdfdf; }
#optic-ox ::-webkit-scrollbar-corner { background: #c0c0c0; }
#optic-ox ::-webkit-scrollbar-button:single-button { display: block; width: 16px; height: 16px; background-color: #c0c0c0; background-repeat: no-repeat; }
#optic-ox ::-webkit-scrollbar-button:single-button:vertical:decrement { background-image: ${ARROW_UP}; }
#optic-ox ::-webkit-scrollbar-button:single-button:vertical:increment { background-image: ${ARROW_DOWN}; }
#optic-ox ::-webkit-scrollbar-button:single-button:horizontal:decrement { background-image: ${ARROW_LEFT}; }
#optic-ox ::-webkit-scrollbar-button:single-button:horizontal:increment { background-image: ${ARROW_RIGHT}; }

/* Window frame */
#optic-ox .ox-window { flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column; padding: 3px; box-shadow: var(--ox-raised); container-type: inline-size; }
#optic-ox .ox-title { flex: none; display: flex; align-items: center; gap: 4px; height: 18px; padding: 0 2px 0 3px; background: var(--ox-rust); color: #fff; font-weight: bold; -webkit-font-smoothing: none; }
#optic-ox .ox-title-text { flex: 1 1 auto; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
#optic-ox .ox-title-btn { appearance: none; border: 0; border-radius: 0; margin: 0; width: 16px; height: 14px; padding: 0; background: var(--ox-face); color: #000; box-shadow: var(--ox-btn); font: bold 11px/1 var(--ox-font); display: inline-grid; place-items: center; }
#optic-ox .ox-title-btn:active { box-shadow: var(--ox-pressed); }
#optic-ox .ox-title-btn:focus-visible { outline: 1px dotted #000; outline-offset: -3px; }

/* Menus */
#optic-ox .ox-menubar { flex: none; position: relative; z-index: 30; display: flex; padding: 1px 0 2px; border-bottom: 1px solid #808080; box-shadow: 0 1px 0 #fff; margin-bottom: 1px; -webkit-font-smoothing: none; }
#optic-ox .ox-menubar-item { position: relative; }
#optic-ox .ox-menubar-btn { appearance: none; border: 0; border-radius: 0; margin: 0; background: transparent; color: #000; font: inherit; padding: 2px 7px; line-height: 14px; }
#optic-ox .ox-menubar-btn[aria-expanded="true"], #optic-ox .ox-menubar-btn:focus-visible { background: var(--ox-rust); color: #fff; outline: none; }
#optic-ox .ox-menu { position: absolute; left: 0; top: 100%; z-index: 40; min-width: 190px; padding: 2px; display: flex; flex-direction: column; background: var(--ox-face); box-shadow: var(--ox-raised); }
#optic-ox .ox-menu-item { appearance: none; border: 0; border-radius: 0; margin: 0; background: transparent; color: #000; font: inherit; text-align: left; display: grid; grid-template-columns: 18px 1fr; align-items: center; padding: 3px 18px 3px 2px; white-space: nowrap; }
#optic-ox .ox-menu-item:hover, #optic-ox .ox-menu-item:focus { background: var(--ox-rust); color: #fff; outline: none; }
#optic-ox .ox-menu-item:disabled { color: #808080; text-shadow: 1px 1px 0 #fff; }
#optic-ox .ox-menu-item:disabled:hover, #optic-ox .ox-menu-item:disabled:focus { background: var(--ox-rust); color: #808080; text-shadow: none; }
#optic-ox .ox-menu-mark { text-align: center; font-size: 9px; }
#optic-ox .ox-menu-sep { height: 2px; margin: 3px 1px; border-top: 1px solid #808080; border-bottom: 1px solid #fff; }
#optic-ox .ox-menu-head { padding: 3px 4px 1px 20px; color: var(--ox-dim); }

/* Toolbar */
#optic-ox .ox-toolbar { flex: none; display: flex; align-items: center; gap: 4px; flex-wrap: wrap; padding: 3px 2px 4px; border-bottom: 1px solid #808080; box-shadow: 0 1px 0 #fff; margin-bottom: 1px; }
#optic-ox .ox-tool-sep { align-self: stretch; width: 2px; margin: 1px 2px; border-left: 1px solid #808080; border-right: 1px solid #fff; }
#optic-ox .ox-toolbar label { display: inline-flex; align-items: center; gap: 4px; }
#optic-ox .ox-toolbar .ox-select { width: auto; min-width: 112px; }

/* Buttons */
#optic-ox .ox-btn { appearance: none; border: 0; border-radius: 0; margin: 0; background: var(--ox-face); color: #000; font: inherit; min-width: 75px; height: 23px; padding: 0 10px; box-shadow: var(--ox-btn); display: inline-flex; align-items: center; justify-content: center; gap: 5px; white-space: nowrap; text-decoration: none; -webkit-font-smoothing: none; }
#optic-ox .ox-btn:active:not(:disabled) { box-shadow: var(--ox-pressed); padding: 1px 9px 0 11px; }
#optic-ox .ox-btn:focus-visible { outline: 1px dotted #000; outline-offset: -4px; }
#optic-ox .ox-btn:disabled { color: #808080; text-shadow: 1px 1px 0 #fff; }
#optic-ox .ox-btn-default { box-shadow: 0 0 0 1px #000, var(--ox-btn); margin: 1px; }
#optic-ox .ox-btn-default:active:not(:disabled) { box-shadow: 0 0 0 1px #000, var(--ox-pressed); }
#optic-ox .ox-btn-sm { min-width: 0; height: 19px; padding: 0 7px; }
#optic-ox .ox-btn-sm:active:not(:disabled) { padding: 1px 6px 0 8px; }
#optic-ox .ox-btn[aria-pressed="true"] { box-shadow: var(--ox-pressed); background-image: var(--ox-dither); background-size: 2px 2px; padding: 1px 6px 0 8px; }
#optic-ox .ox-link { color: var(--ox-rust-ink); text-decoration: underline; cursor: pointer; }
#optic-ox .ox-link:focus-visible { outline: 1px dotted #000; }

/* Fields */
#optic-ox .ox-input, #optic-ox .ox-select, #optic-ox .ox-textarea { appearance: none; border: 0; border-radius: 0; margin: 0; width: 100%; min-width: 0; height: 21px; padding: 3px 5px; background: #fff; color: #000; font: inherit; box-shadow: var(--ox-sunken); outline: none; }
#optic-ox .ox-textarea { height: auto; resize: vertical; line-height: 1.35; padding: 4px 5px; }
#optic-ox .ox-select { padding-right: 22px; background-image: ${ARROW_DOWN}; background-repeat: no-repeat; background-position: right 2px center; }
#optic-ox .ox-input::placeholder, #optic-ox .ox-textarea::placeholder { color: #808080; }
#optic-ox .ox-input:disabled { background: var(--ox-face); color: #808080; }
#optic-ox .ox-check, #optic-ox .ox-radio { display: inline-flex; align-items: flex-start; gap: 6px; min-width: 0; }
#optic-ox .ox-check input, #optic-ox .ox-radio input { appearance: none; margin: 0; flex: none; width: 13px; height: 13px; background: #fff; box-shadow: var(--ox-sunken); }
#optic-ox .ox-check input:checked { background-image: ${CHECK_SVG}; background-repeat: no-repeat; background-position: center; }
#optic-ox .ox-check input:disabled { background-color: var(--ox-face); }
#optic-ox .ox-check.is-disabled { color: #808080; text-shadow: 1px 1px 0 #fff; }
#optic-ox .ox-radio input { width: 12px; height: 12px; border-radius: 50%; margin-top: 1px; }
#optic-ox .ox-radio input:checked { background-image: radial-gradient(circle, #000 0 2px, transparent 2.6px); }
#optic-ox .ox-check input:focus-visible + span, #optic-ox .ox-radio input:focus-visible + span { outline: 1px dotted #000; outline-offset: 1px; }
#optic-ox .ox-form { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 5px 8px; align-items: center; }
#optic-ox .ox-label { display: block; margin-bottom: 2px; }

/* Tabs */
#optic-ox .ox-body { flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column; padding: 5px 3px 2px; }
#optic-ox .ox-tabs { flex: none; position: relative; z-index: 2; display: flex; align-items: flex-end; padding-left: 3px; margin-bottom: -2px; }
#optic-ox .ox-tab { appearance: none; border: 0; margin: 2px 0 2px; background: var(--ox-face); color: #000; font: inherit; padding: 3px 9px 2px; border-radius: 3px 3px 0 0; box-shadow: inset 1px 1px 0 #fff, inset -1px 0 0 #000, inset -2px 0 0 #808080, inset 2px 2px 0 #dfdfdf; -webkit-font-smoothing: none; white-space: nowrap; }
#optic-ox .ox-tab[aria-selected="true"] { position: relative; z-index: 3; margin: 0 -2px 0; padding: 4px 11px 5px; }
#optic-ox .ox-tab:focus-visible { outline: 1px dotted #000; outline-offset: -4px; }
#optic-ox .ox-tabpanel { position: relative; z-index: 1; flex: 1 1 auto; min-height: 0; display: flex; padding: 3px; background: var(--ox-face); box-shadow: var(--ox-raised); }
#optic-ox .ox-scroll { flex: 1 1 auto; min-height: 0; min-width: 0; overflow: auto; padding: 7px 8px 10px; display: flex; flex-direction: column; gap: 8px; }

/* Group boxes */
#optic-ox .ox-group { position: relative; min-width: 0; margin: 6px 0 0; padding: 12px 8px 8px; border: 1px solid #808080; box-shadow: inset 1px 1px 0 #fff, 1px 1px 0 #fff; display: flex; flex-direction: column; gap: 6px; }
#optic-ox .ox-group-label { position: absolute; top: -7px; left: 7px; max-width: calc(100% - 14px); padding: 0 3px; background: var(--ox-face); line-height: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
#optic-ox .ox-group-right { position: absolute; top: -10px; right: 7px; padding: 0 2px; background: var(--ox-face); }
#optic-ox .ox-cols { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; align-items: start; }
#optic-ox .ox-col { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
@container (min-width: 840px) {
  #optic-ox .ox-cols { grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); }
}

/* Content pieces */
#optic-ox .ox-headline { font-size: 12px; font-weight: bold; line-height: 1.35; }
#optic-ox .ox-chip { display: inline-block; padding: 0 5px; background: #fff; box-shadow: var(--ox-well); line-height: 15px; }
#optic-ox .ox-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; }
#optic-ox .ox-goal { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 6px; align-items: center; padding-top: 5px; border-top: 1px solid #808080; box-shadow: inset 0 1px 0 #fff; }
#optic-ox .ox-tip { background: var(--ox-tip); border: 1px solid #000; padding: 3px 6px; }
#optic-ox .ox-alert { display: flex; gap: 8px; align-items: flex-start; }
#optic-ox .ox-sunk-note { background: #fff; box-shadow: var(--ox-sunken); padding: 5px 7px; display: flex; flex-direction: column; gap: 4px; }
#optic-ox .ox-reads { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 6px; }
#optic-ox .ox-read { background: #fff; box-shadow: var(--ox-sunken); padding: 5px 7px; display: flex; flex-direction: column; gap: 3px; }
#optic-ox .ox-read-h { font-weight: bold; display: flex; align-items: center; gap: 5px; }
#optic-ox .ox-led { display: inline-block; flex: none; width: 7px; height: 7px; outline: 1px solid #000; background: #808080; }
#optic-ox .ox-led.is-high { background: #c0280c; }
#optic-ox .ox-led.is-med { background: #d8a800; }
#optic-ox .ox-led.is-good { background: #008000; }
#optic-ox .ox-checks { list-style: none; margin: 2px 0 0; padding: 0; display: flex; flex-direction: column; gap: 3px; }
#optic-ox .ox-checks li { display: flex; align-items: baseline; gap: 6px; }
#optic-ox .ox-checks li.is-info { color: #404040; }
#optic-ox .ox-checks li .ox-led { transform: translateY(-1px); }
#optic-ox .ox-details { background: #fff; box-shadow: var(--ox-sunken); padding: 6px 8px 7px; display: flex; flex-direction: column; gap: 5px; }
#optic-ox .ox-details-title { font-weight: bold; }
#optic-ox .ox-list-items { display: flex; flex-direction: column; gap: 3px; margin: 0; padding: 0; list-style: none; }
#optic-ox .ox-list-items > li { display: grid; grid-template-columns: 12px minmax(0, 1fr); gap: 4px; }
#optic-ox .ox-links { display: flex; flex-wrap: wrap; gap: 3px 12px; }
#optic-ox .ox-sub { display: flex; flex-direction: column; gap: 4px; padding-top: 6px; border-top: 1px solid #808080; box-shadow: inset 0 1px 0 #fff; }
#optic-ox .ox-code { font-family: var(--ox-mono); background: #fff; box-shadow: var(--ox-well); padding: 2px 6px; }
#optic-ox .ox-empty { display: flex; gap: 12px; align-items: flex-start; }
#optic-ox .ox-chain { background: #fff; box-shadow: var(--ox-well); padding: 3px 6px; }

/* List view */
#optic-ox .ox-list { background: #fff; box-shadow: var(--ox-sunken); padding: 2px; overflow: auto; min-height: 0; }
#optic-ox .ox-list table { width: 100%; border-collapse: collapse; table-layout: fixed; }
#optic-ox .ox-list th { position: sticky; top: 0; z-index: 1; height: 18px; padding: 1px 6px; background: var(--ox-face); box-shadow: inset -1px -1px #000, inset 1px 1px #fff, inset -2px -2px #808080; font-weight: normal; text-align: left; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; -webkit-font-smoothing: none; }
#optic-ox .ox-list td { height: 18px; padding: 1px 6px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
#optic-ox .ox-list tbody tr[aria-selected="true"] td { background: var(--ox-rust); color: #fff; }
#optic-ox .ox-list tbody tr[aria-selected="true"] .ox-led { outline-color: #fff; }
#optic-ox .ox-list tbody tr:focus { outline: none; }
#optic-ox .ox-list tbody tr:focus-visible td { box-shadow: inset 0 1px 0 #000, inset 0 -1px 0 #000; }
#optic-ox .ox-list td .ox-btn { height: 16px; }
#optic-ox .ox-cell-lead { display: inline-flex; align-items: center; gap: 5px; }

/* Progress and phases */
#optic-ox .ox-progress { height: 16px; padding: 2px; background: var(--ox-face); box-shadow: var(--ox-well); }
#optic-ox .ox-progress > i { display: block; height: 100%; background: repeating-linear-gradient(90deg, var(--ox-rust) 0 8px, transparent 8px 10px); transition: width .4s steps(6, end); }
#optic-ox .ox-phases { display: grid; gap: 3px; }
#optic-ox .ox-phase { display: grid; grid-template-columns: 14px minmax(140px, max-content) minmax(0, 1fr); gap: 6px; align-items: baseline; }
#optic-ox .ox-phase-mark { font-weight: bold; text-align: center; }
#optic-ox .ox-phase.is-running .ox-phase-mark { color: var(--ox-rust); animation: ox-blink 1s steps(2, start) infinite; }
#optic-ox .ox-phase.is-running .ox-phase-label { font-weight: bold; }
#optic-ox .ox-phase.is-pending, #optic-ox .ox-phase.is-skipped { color: var(--ox-dim); }
#optic-ox .ox-phase-detail { color: var(--ox-dim); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
#optic-ox .ox-now { font-family: var(--ox-mono); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
#optic-ox .ox-caret { animation: ox-blink 1s steps(2, start) infinite; }
@keyframes ox-blink { to { visibility: hidden; } }

/* Status bar */
#optic-ox .ox-status { flex: none; display: flex; gap: 2px; margin-top: 2px; }
#optic-ox .ox-status > div { height: 19px; padding: 0 6px; box-shadow: var(--ox-well); display: flex; align-items: center; gap: 6px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; -webkit-font-smoothing: none; }
#optic-ox .ox-status > .ox-grow { flex: 1 1 auto; }
#optic-ox .ox-status .ox-progress { width: 130px; height: 13px; flex: none; }
@container (max-width: 680px) {
  #optic-ox .ox-status > .ox-opt { display: none; }
}

/* Map */
#optic-ox .ox-map { display: flex; flex-direction: column; gap: 6px; }
#optic-ox .ox-map-canvas { background: #fff; box-shadow: var(--ox-sunken); padding: 4px; overflow: auto; }
#optic-ox .ox-map-canvas svg { display: block; min-width: 680px; font-family: var(--ox-font); }
#optic-ox .ox-map-legend { display: inline-flex; flex-wrap: wrap; gap: 4px 10px; margin-left: auto; }
#optic-ox .ox-map-legend i { display: inline-block; width: 7px; height: 7px; margin-right: 4px; outline: 1px solid #000; }
#optic-ox .ox-node { cursor: pointer; outline: none; }
#optic-ox .ox-node:focus-visible rect:first-of-type { stroke: #000; stroke-dasharray: 1 1; }

/* Dialogs */
#optic-ox .ox-modal { position: absolute; inset: 0; z-index: 100; display: flex; align-items: center; justify-content: center; padding: 16px; }
#optic-ox .ox-dialog { display: flex; flex-direction: column; max-width: 100%; padding: 3px; background: var(--ox-face); box-shadow: var(--ox-raised); }
#optic-ox .ox-msgbox { width: min(430px, 100%); }
#optic-ox .ox-msg-body { display: flex; gap: 12px; align-items: flex-start; padding: 14px 12px 10px; }
#optic-ox .ox-msg-text { display: flex; flex-direction: column; gap: 6px; padding-top: 2px; min-width: 0; }
#optic-ox .ox-msg-actions { display: flex; justify-content: center; gap: 6px; padding: 2px 10px 10px; }

/* Setup */
#optic-ox .ox-setup { flex: 1 1 auto; min-height: 0; overflow: auto; display: flex; flex-direction: column; padding: 14px 18px 10px; background: linear-gradient(180deg, #b4521f 0%, #7a2e0e 36%, #2e1005 78%, #160702 100%); container-type: inline-size; }
#optic-ox .ox-setup-brand { color: #fff; font: italic bold 30px/1.1 var(--ox-serif); letter-spacing: .3px; text-shadow: 3px 3px 0 #000; }
#optic-ox .ox-setup-stage { flex: 1 1 auto; display: flex; align-items: center; justify-content: center; padding: 14px 0; }
#optic-ox .ox-wizard { width: min(720px, 100%); }
#optic-ox .ox-wizard-main { display: grid; grid-template-columns: 168px minmax(0, 1fr); min-height: 340px; }
#optic-ox .ox-wizard-art { margin: 8px 0 8px 8px; padding: 14px 10px; display: flex; flex-direction: column; align-items: center; gap: 14px; background: linear-gradient(180deg, #8b3a12 0%, #4a1907 100%); box-shadow: var(--ox-well); color: #f6e2d4; }
#optic-ox .ox-wizard-steps { list-style: none; margin: 0; padding: 0; width: 100%; display: grid; gap: 3px; }
#optic-ox .ox-wizard-steps li { display: grid; grid-template-columns: 12px minmax(0, 1fr); gap: 3px; opacity: .62; }
#optic-ox .ox-wizard-steps li.is-done { opacity: .9; }
#optic-ox .ox-wizard-steps li.is-current { opacity: 1; color: #fff; font-weight: bold; }
#optic-ox .ox-wizard-page { min-width: 0; padding: 12px 14px 8px; display: flex; flex-direction: column; gap: 8px; outline: none; }
#optic-ox .ox-wizard-title { margin: 0 0 2px; font-size: 13px; font-weight: bold; }
#optic-ox .ox-lede { font-size: 12px; }
#optic-ox .ox-wizard-nav { display: flex; align-items: center; gap: 6px; padding: 8px 10px 10px; }
#optic-ox .ox-sep { height: 2px; margin: 0 8px; border-top: 1px solid #808080; border-bottom: 1px solid #fff; }
#optic-ox .ox-gap-left { margin-left: 8px; }
#optic-ox .ox-promise { display: grid; grid-template-columns: 18px minmax(0, 1fr); gap: 7px; align-items: start; }
#optic-ox .ox-num { width: 17px; height: 17px; display: grid; place-items: center; background: var(--ox-rust); color: #fff; font-weight: bold; box-shadow: inset -1px -1px #000, inset 1px 1px #d27a4a; }
#optic-ox .ox-radios { display: grid; gap: 5px; padding: 2px 0; }
#optic-ox .ox-indent { padding-left: 19px; }
#optic-ox .ox-review { background: #fff; box-shadow: var(--ox-sunken); padding: 4px 7px; }
#optic-ox .ox-review table { border-collapse: collapse; width: 100%; }
#optic-ox .ox-review th { width: 1%; padding: 1px 12px 1px 0; color: var(--ox-dim); font-weight: normal; text-align: left; white-space: nowrap; vertical-align: top; }
#optic-ox .ox-review td { padding: 1px 0; }
#optic-ox .ox-drop { position: relative; }
#optic-ox .ox-drop.is-over { outline: 2px dashed var(--ox-rust); outline-offset: 2px; }
#optic-ox .ox-drop-hint { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; background: rgba(255, 255, 225, 0.92); font-weight: bold; pointer-events: none; }
#optic-ox .ox-note { line-height: 15px; }
#optic-ox .ox-note.is-err { color: #a00000; }
#optic-ox .ox-pending { display: flex; flex-direction: column; gap: 3px; padding: 4px 6px; background: var(--ox-tip); border: 1px solid #000; }
#optic-ox .ox-pending .ox-row { flex-wrap: nowrap; }
#optic-ox .ox-pending .ox-select { width: 132px; flex: 0 0 auto; }
#optic-ox .ox-suggest { flex-wrap: nowrap; align-items: baseline; margin-top: 3px; }
#optic-ox .ox-suggest q { font-style: italic; }
#optic-ox .ox-suggest > .ox-dim { flex: 0 0 auto; white-space: nowrap; }
#optic-ox .ox-reveal { opacity: 0; animation: ox-reveal .36s steps(4, end) forwards; }
@keyframes ox-reveal { from { opacity: 0; transform: translateY(3px); } to { opacity: 1; transform: none; } }
@container (max-width: 440px) {
  #optic-ox .ox-wizard-main { grid-template-columns: minmax(0, 1fr); }
  #optic-ox .ox-wizard-art { display: none; }
}
#optic-ox .ox-crt-busy { animation: ox-crt-busy 1.3s steps(1) infinite; }
@keyframes ox-crt-busy { 0%, 18%, 40%, 52% { opacity: 1; } 10%, 30%, 46%, 100% { opacity: .2; } }
@media (prefers-reduced-motion: reduce) {
  #optic-ox .ox-reveal { animation: none; opacity: 1; }
  #optic-ox .ox-crt-busy { animation: none; }
  #optic-ox .ox-caret, #optic-ox .ox-phase.is-running .ox-phase-mark { animation: none; }
  #optic-ox .ox-progress > i { transition: none; }
}
`

/* ── Small Windows 95 kit ─────────────────────────────────────────────── */

function Crt({ size = 16, glyph = 'eye' }) {
  if (size >= 64) return h(CrtLarge, { key: glyph, size, glyph })
  const rows = GLYPHS[glyph] || GLYPHS.eye
  const px = []
  rows.forEach((row, y) => {
    for (let x = 0; x < row.length; x++) {
      if (row[x] === '#') px.push(h('rect', { key: `${x}-${y}`, x: 3 + x, y: 3 + y, width: 1, height: 1, fill: '#fff' }))
    }
  })
  return h(
    'svg',
    {
      width: size,
      height: size,
      viewBox: '0 0 16 16',
      shapeRendering: 'crispEdges',
      'aria-hidden': true,
      style: { display: 'block', flex: 'none' }
    },
    h('rect', { x: 1, y: 0, width: 14, height: 12, fill: '#c0c0c0' }),
    h('rect', { x: 1, y: 0, width: 14, height: 1, fill: '#fff' }),
    h('rect', { x: 1, y: 0, width: 1, height: 12, fill: '#fff' }),
    h('rect', { x: 14, y: 0, width: 1, height: 12, fill: '#000' }),
    h('rect', { x: 1, y: 11, width: 14, height: 1, fill: '#000' }),
    h('rect', { x: 13, y: 1, width: 1, height: 10, fill: '#808080' }),
    h('rect', { x: 2, y: 10, width: 11, height: 1, fill: '#808080' }),
    h('rect', { x: 2, y: 2, width: 12, height: 8, fill: '#808080' }),
    h('rect', { x: 3, y: 3, width: 10, height: 7, fill: '#8b3a12' }),
    ...px,
    h('rect', { x: 6, y: 12, width: 4, height: 1, fill: '#808080' }),
    h('rect', { x: 3, y: 13, width: 10, height: 2, fill: '#c0c0c0' }),
    h('rect', { x: 3, y: 13, width: 10, height: 1, fill: '#fff' }),
    h('rect', { x: 3, y: 15, width: 10, height: 1, fill: '#000' })
  )
}

/* ── The setup wizard's monitor ───────────────────────────────────────────
   From 64 px up the CRT is drawn from 32x32 pixels, and each step's screen has a
   little life: the eye looks around and blinks, the lock clicks shut, the globe
   turns, sand runs. With reduced motion it holds the first frame. */
const CRT_PAL = {
  W: '#fff', L: '#dfdfdf', F: '#c0c0c0', S: '#808080', K: '#000',
  R: '#8b3a12', r: '#7d3410', c: '#3d1707', B: '#b4521f', G: '#3cdc3c', g: '#127812',
  '#': '#fff1d6', o: '#f2b45a', p: '#2b0f05', '*': '#fff', '+': '#a8481a', '~': '#5e2208',
  s: 'rgba(0,0,0,.28)'
}
const CRT_CASE = [
  '..WWWWWWWWWWWWWWWWWWWWWWWWWWWW..',
  '.WLLLLLLLLLLLLLLLLLLLLLLLLLLLSK.',
  '.WLSSSSSSSSSSSSSSSSSSSSSSSSSWSK.',
  '.WLSKKKKKKKKKKKKKKKKKKKKKKKLWSK.',
  '.WLSKcRRRRRRRRRRRRRRRRRRRRcLWSK.',
  '.WLSKrrrrrrrrrrrrrrrrrrrrrrLWSK.',
  '.WLSKRRRRRRRRRRRRRRRRRRRRRRLWSK.',
  '.WLSKrrrrrrrrrrrrrrrrrrrrrrLWSK.',
  '.WLSKRRRRRRRRRRRRRRRRRRRRRRLWSK.',
  '.WLSKrrrrrrrrrrrrrrrrrrrrrrLWSK.',
  '.WLSKRRRRRRRRRRRRRRRRRRRRRRLWSK.',
  '.WLSKrrrrrrrrrrrrrrrrrrrrrrLWSK.',
  '.WLSKRRRRRRRRRRRRRRRRRRRRRRLWSK.',
  '.WLSKrrrrrrrrrrrrrrrrrrrrrrLWSK.',
  '.WLSKRRRRRRRRRRRRRRRRRRRRRRLWSK.',
  '.WLSKrrrrrrrrrrrrrrrrrrrrrrLWSK.',
  '.WLSKRRRRRRRRRRRRRRRRRRRRRRLWSK.',
  '.WLSKrrrrrrrrrrrrrrrrrrrrrrLWSK.',
  '.WLSKRRRRRRRRRRRRRRRRRRRRRRLWSK.',
  '.WLSKcrrrrrrrrrrrrrrrrrrrrcLWSK.',
  '.WLSLLLLLLLLLLLLLLLLLLLLLLLLWSK.',
  '.WLWWWWWWWWWWWWWWWWWWWWWWWWWWSK.',
  '.WLFFBBBBFFFFFFFFFFSFSFSFFGFFSK.',
  '.WLFFSSSSFFFFFFFFFFFFFFFFFgFFSK.',
  '.WSSSSSSSSSSSSSSSSSSSSSSSSSSSSK.',
  '..KKKKKKKKKKKKKKKKKKKKKKKKKKKK..',
  '............LFFFFFFSK...........',
  '............LFFFFFFSK...........',
  '......WWWWWWWWWWWWWWWWWWWWK.....',
  '......WFFFFFFFFFFFFFFFFFFSK.....',
  '.......KKKKKKKKKKKKKKKKKKKK.....',
  '........ssssssssssssssssssss....'
]
const CRT_GW = 20
const CRT_GH = 14

const crtGrid = () => Array.from({ length: CRT_GH }, () => Array(CRT_GW).fill('.'))

/* hand-drawn rows, centred on the glass */
function crtRows(rows) {
  const g = crtGrid()
  const top = Math.floor((CRT_GH - rows.length) / 2)
  rows.forEach((row, y) => {
    for (let x = 0; x < CRT_GW; x++) g[top + y][x] = row[x] || '.'
  })
  return g
}

function crtSet(g, cells) {
  const out = g.map(row => row.slice())
  for (const [x, y, c] of cells) out[y][x] = c
  return out
}

function crtEye(cx = 9.5, lid = 0, closed = false) {
  const g = crtGrid()
  const curve = x => Math.round(1.6 * Math.sin((Math.PI * x) / (CRT_GW - 1)))
  if (closed) {
    for (let x = 1; x < CRT_GW - 1; x++) g[7 + curve(x)][x] = '#'
    for (const x of [4, 7, 10, 13, 16]) g[Math.min(CRT_GH - 1, 8 + curve(x))][x] = '#'
    return g
  }
  const arc = x => Math.sqrt(Math.max(0, 12.4 ** 2 - (x + 0.5 - 10) ** 2))
  const inside = (x, y) =>
    x >= 0 && x < CRT_GW && y >= 0 && y < CRT_GH && 13.4 - arc(x) + lid * 5.2 < y + 0.5 && y + 0.5 < arc(x) - 0.4
  for (let y = 0; y < CRT_GH; y++) {
    for (let x = 0; x < CRT_GW; x++) {
      if (!inside(x, y)) continue
      const d = Math.hypot(x - cx, (y + 0.5 - 7) * 1.05)
      if (d < 1.7) g[y][x] = 'p'
      else if (d < 3.9) g[y][x] = 'o'
    }
  }
  for (let y = 0; y < CRT_GH; y++) {
    for (let x = 0; x < CRT_GW; x++) {
      if (inside(x, y) && (!inside(x + 1, y) || !inside(x - 1, y) || !inside(x, y + 1) || !inside(x, y - 1))) g[y][x] = '#'
    }
  }
  const hx = Math.floor(cx + 1)
  if (inside(hx, 5) && 'po'.includes(g[5][hx])) g[5][hx] = '*'
  return g
}

const CRT_LAND = [
  '........................',
  '..##.....###.....###....',
  '.####...#####...#####...',
  '.###.....####....####...',
  '..##......##......#.....',
  '...#......#......##.....',
  '...##.....#.......#.....',
  '....#.............#.....'
]

function crtGlobe(phase) {
  const g = crtGrid()
  const R = 6.5
  for (let y = 0; y < CRT_GH; y++) {
    for (let x = 0; x < CRT_GW; x++) {
      const dx = x - 9.5
      const dy = y - 6.5
      const d = Math.hypot(dx, dy)
      if (d > R) continue
      if (d > R - 1) {
        g[y][x] = '#'
        continue
      }
      const phi = Math.asin(Math.max(-1, Math.min(1, dy / R)))
      const w = R * Math.cos(phi)
      const lam = w > 0.3 ? Math.asin(Math.max(-1, Math.min(1, dx / w))) : 0
      const row = Math.min(7, Math.max(0, Math.floor((phi / Math.PI + 0.5) * 8)))
      const col = Math.floor((lam / Math.PI) * 12 + 24 + phase * 24) % 24
      g[y][x] = CRT_LAND[row][col] === '#' ? 'o' : '~'
    }
  }
  return g
}

const CRT_GLASS = [
  '....############....',
  '.....#........#.....',
  '.....#........#.....',
  '......#......#......',
  '.......#....#.......',
  '........#..#........',
  '.........##.........',
  '.........##.........',
  '........#..#........',
  '.......#....#.......',
  '......#......#......',
  '.....#........#.....',
  '.....#........#.....',
  '....############....'
]

function crtHourglass(t) {
  const g = crtRows(CRT_GLASS)
  const within = (x, y) => g[y].slice(0, x).includes('#') && g[y].slice(x + 1).includes('#')
  const top = []
  const bottom = []
  for (let y = 1; y < 6; y++) for (let x = 0; x < CRT_GW; x++) if (g[y][x] === '.' && within(x, y)) top.push([x, y])
  for (let y = 12; y > 7; y--) for (let x = 0; x < CRT_GW; x++) if (g[y][x] === '.' && within(x, y)) bottom.push([x, y])
  top.sort((a, b) => b[1] - a[1])
  top.slice(0, Math.round(top.length * (1 - t))).forEach(([x, y]) => (g[y][x] = 'o'))
  bottom.slice(0, Math.round(bottom.length * t)).forEach(([x, y]) => (g[y][x] = 'o'))
  if (t > 0 && t < 1) for (let y = 6; y < 12; y++) if (g[y][9] === '.') g[y][9] = 'o'
  return g
}

/* a quarter turn clockwise, for the hourglass flipping over */
function crtTurn(g) {
  let x0 = CRT_GW
  let y0 = CRT_GH
  let x1 = -1
  let y1 = -1
  g.forEach((row, y) =>
    row.forEach((c, x) => {
      if (c === '.') return
      x0 = Math.min(x0, x)
      x1 = Math.max(x1, x)
      y0 = Math.min(y0, y)
      y1 = Math.max(y1, y)
    })
  )
  const bw = x1 - x0 + 1
  const bh = y1 - y0 + 1
  const out = crtGrid()
  const ox = Math.floor((CRT_GW - bh) / 2)
  const oy = Math.floor((CRT_GH - bw) / 2)
  for (let y = 0; y < bh; y++) for (let x = 0; x < bw; x++) out[oy + x][ox + bh - 1 - y] = g[y0 + y][x0 + x]
  return out
}

const CRT_LOCK_BODY = [
  '...##############...',
  '...#ooo*oooooooo#...',
  '...#oooooppooooo#...',
  '...#oooooppooooo#...',
  '...#ooooooppoooo#...',
  '...#oooooooooooo#...',
  '...##############...'
]
const CRT_LOCKED = crtRows([
  '',
  '.......######.......',
  '......#......#......',
  '.....#..####..#.....',
  '.....#.#....#.#.....',
  '.....#.#....#.#.....',
  ...CRT_LOCK_BODY.slice(0, 6),
  CRT_LOCK_BODY[6],
  ''
])
const CRT_UNLOCKED = crtRows([
  '.......######.......',
  '......#......#......',
  '.....#..####..#.....',
  '.....#.#....#.#.....',
  '.....#.#.....#......',
  '.....#.#............',
  ...CRT_LOCK_BODY,
  ''
])

const CRT_BOX = crtRows([
  '',
  '.....##########.....',
  '.....#........#.....',
  '.....#........#.....',
  '.....#........#.....',
  '.....#........#.....',
  '.....#........#.....',
  '.....#........#.....',
  '.....#........#.....',
  '.....#........#.....',
  '.....#........#.....',
  '.....##########.....',
  '',
  ''
])
const CRT_TICK = [[7, 6], [8, 7], [9, 8], [10, 7], [11, 6], [12, 5], [13, 4], [14, 3], [15, 2], [16, 1]]
const crtTick = n => crtSet(CRT_BOX, CRT_TICK.slice(0, n).flatMap(([x, y]) => [[x, y, '*'], [x, y + 1, 'o']]))

const CRT_PEOPLE = crtRows([
  '....###.............',
  '...#####.......###..',
  '...#####......#####.',
  '....###.......#####.',
  '...#####.......###..',
  '..#######.....#####.',
  '..#.###.#....#######',
  '..#.###.#....#.###.#',
  '....#.#......#.###.#',
  '....#.#........#.#..',
  '....#.#........#.#..',
  '...##.##......##.##.'
])
const CRT_WAVE = crtRows([
  '....###.......#.....',
  '...#####......####..',
  '...#####.....######.',
  '....###......######.',
  '...#####.......###..',
  '..#######.....#####.',
  '..#.###.#....#####..',
  '..#.###.#....#.###..',
  '....#.#......#.###..',
  '....#.#........#.#..',
  '....#.#........#.#..',
  '...##.##......##.##.'
])

const CRT_CARD = crtRows([
  '.##################.',
  '#oooooooooooooooooo#',
  '#..................#',
  '#.#####............#',
  '#.#.o.#..######....#',
  '#.#ooo#............#',
  '#.#.o.#..#########.#',
  '#.#ooo#............#',
  '#.#####..#####.....#',
  '#..................#',
  '.##################.'
])

const CRT_FOLDER = crtRows([
  '.#####..............',
  '#ooooo#.............',
  '#oooooo##########...',
  '#oooooooooooooooo#..',
  '#oooooooooooooooo#..',
  '#oooooooooooooooo#..',
  '#oooooooooooooooo#..',
  '#oooooooooooooooo#..',
  '#oooooooooooooooo#..',
  '.################...'
])
/* a sheet of paper rising out of the folder */
function crtPaper(lift) {
  const cells = []
  const top = 4 - lift
  for (let y = top; y < 6; y++) {
    for (let x = 5; x < 14; x++) {
      cells.push([x, y, y === top || x === 5 || x === 13 ? '#' : y - top === 2 && x >= 7 && x <= 11 ? '*' : '.'])
    }
  }
  return crtSet(CRT_FOLDER, cells)
}

const CRT_CLIPBOARD = crtRows([
  '........####........',
  '...#####oooo#####...',
  '...#............#...',
  '...#.##.#######.#...',
  '...#............#...',
  '...#.##.#####...#...',
  '...#............#...',
  '...#.##.######..#...',
  '...#............#...',
  '...#.##.####....#...',
  '...#............#...',
  '...##############...'
])
const crtChecked = n =>
  crtSet(CRT_CLIPBOARD, Array.from({ length: n }, (_, i) => [[5, 4 + 2 * i, '*'], [6, 4 + 2 * i, 'o']]).flat())

const CRT_CROSS = [
  '.....##......##.....',
  '......##....##......',
  '.......##..##.......',
  '........####........',
  '.........##.........',
  '........####........',
  '.......##..##.......',
  '......##....##......',
  '.....##......##.....'
]

/* frames, a sequence of [frame, ms] to play them in, and the frame to rest on without motion */
const CRT_ART = (() => {
  const hourglass = [0, 0.25, 0.5, 0.75, 1].map(crtHourglass)
  const art = {
    eye: {
      frames: [crtEye(), crtEye(6.5), crtEye(12.5), crtEye(9.5, 0.55), crtEye(9.5, 0, true)],
      seq: [[0, 2600], [1, 700], [0, 450], [2, 700], [0, 1900], [3, 70], [4, 120], [3, 70]]
    },
    lock: { frames: [CRT_UNLOCKED, CRT_LOCKED], seq: [[0, 900], [1, 3400]], still: 1 },
    check: { frames: [CRT_BOX, crtTick(3), crtTick(6), crtTick(10)], seq: [[0, 600], [1, 110], [2, 110], [3, 3600]], still: 3 },
    people: { frames: [CRT_PEOPLE, CRT_WAVE], seq: [[0, 2200], [1, 240], [0, 240], [1, 240], [0, 240], [1, 240]] },
    card: { frames: [CRT_CARD, crtSet(CRT_CARD, [[15, 9, '*']])], seq: [[0, 530], [1, 530]] },
    folder: { frames: [crtPaper(0), crtPaper(2), crtPaper(3)], seq: [[0, 1600], [1, 140], [2, 1300], [1, 140]] },
    globe: { frames: Array.from({ length: 12 }, (_, i) => crtGlobe(i / 12)), seq: Array.from({ length: 12 }, (_, i) => [i, 220]) },
    list: { frames: [0, 1, 2, 3, 4].map(crtChecked), seq: [[0, 700], [1, 420], [2, 420], [3, 420], [4, 2600]], still: 4 },
    hourglass: {
      frames: [...hourglass, crtTurn(hourglass[4])],
      seq: [[0, 650], [1, 650], [2, 650], [3, 650], [4, 450], [5, 170]]
    },
    cross: {
      frames: [crtRows(CRT_CROSS), crtRows(CRT_CROSS.map(r => '.' + r.slice(0, -1)))],
      seq: [[0, 2400], [1, 70], [0, 70], [1, 70]]
    }
  }
  // phosphor bloom: dark glass beside a lit pixel glows a little
  for (const a of Object.values(art)) {
    a.frames = a.frames.map(f =>
      f.map((row, y) =>
        row.map((c, x) =>
          c === '.' && [[1, 0], [-1, 0], [0, 1], [0, -1]].some(([dx, dy]) => '#*o'.includes((f[y + dy] || [])[x + dx] || '.'))
            ? '+'
            : c
        )
      )
    )
  }
  return art
})()

/* rows of pixels to rects, merging runs of one colour */
function crtRects(rows, ox, oy, prefix) {
  const out = []
  rows.forEach((row, y) => {
    let x = 0
    while (x < row.length) {
      const c = row[x]
      let n = 1
      while (x + n < row.length && row[x + n] === c) n++
      if (c !== '.' && CRT_PAL[c]) {
        out.push(h('rect', { key: `${prefix}${x}-${y}`, x: ox + x, y: oy + y, width: n, height: 1, fill: CRT_PAL[c] }))
      }
      x += n
    }
  })
  return out
}

let crtCaseRects = null

function CrtLarge({ size, glyph }) {
  const art = CRT_ART[glyph] || CRT_ART.eye
  const [calm] = useState(prefersReducedMotion)
  const [k, setK] = useState(0)
  useEffect(() => {
    if (calm || art.seq.length < 2) return undefined
    let i = 0
    let timer = setTimeout(function next() {
      i = (i + 1) % art.seq.length
      setK(i)
      timer = setTimeout(next, art.seq[i][1])
    }, art.seq[0][1])
    return () => clearTimeout(timer)
  }, [art, calm])
  crtCaseRects = crtCaseRects || crtRects(CRT_CASE, 0, 0, 'c')
  const frame = art.frames[calm ? art.still ?? art.seq[0][0] : (art.seq[k] || art.seq[0])[0]]
  return h(
    'svg',
    {
      width: size,
      height: size,
      viewBox: '0 0 32 32',
      shapeRendering: 'crispEdges',
      'aria-hidden': true,
      style: { display: 'block', flex: 'none' }
    },
    ...crtCaseRects,
    ...crtRects(frame, 6, 5, 'g'),
    // glare on the glass
    h('path', { key: 'glare', d: 'M7 5h2v1h-2zM6 6h1v2h-1z', fill: 'rgba(255,255,255,.35)' }),
    glyph === 'hourglass' ? h('rect', { key: 'busy', className: 'ox-crt-busy', x: 24, y: 22, width: 1, height: 1, fill: '#ffb020' }) : null
  )
}

function MsgIcon({ kind = 'info', size = 32 }) {
  if (kind === 'info') return h(Crt, { size, glyph: 'eye' })
  const common = { width: size, height: size, viewBox: '0 0 32 32', 'aria-hidden': true, style: { display: 'block', flex: 'none' } }
  if (kind === 'warn') {
    return h(
      'svg',
      common,
      h('path', { d: 'M16 2.5 L30 29 H2 Z', fill: '#ffd800', stroke: '#000', strokeWidth: 1.5, strokeLinejoin: 'round' }),
      h('rect', { x: 14.5, y: 10, width: 3, height: 11, fill: '#000' }),
      h('rect', { x: 14.5, y: 23, width: 3, height: 3, fill: '#000' })
    )
  }
  if (kind === 'error') {
    return h(
      'svg',
      common,
      h('circle', { cx: 16, cy: 16, r: 14, fill: '#c00000', stroke: '#000', strokeWidth: 1 }),
      h('path', { d: 'M10.5 10.5 L21.5 21.5 M21.5 10.5 L10.5 21.5', stroke: '#fff', strokeWidth: 3.5, strokeLinecap: 'square' })
    )
  }
  return h(
    'svg',
    common,
    h('circle', { cx: 16, cy: 16, r: 14, fill: '#fff', stroke: '#000', strokeWidth: 1 }),
    h('text', { x: 16, y: 23, textAnchor: 'middle', fontSize: 20, fontWeight: 'bold', fontFamily: 'Times New Roman, serif', fill: '#8b3a12' }, '?')
  )
}

function PlayGlyph() {
  return h(
    'svg',
    { width: 9, height: 9, viewBox: '0 0 9 9', shapeRendering: 'crispEdges', 'aria-hidden': true },
    h('path', { d: 'M1 0h1v9h-1zM2 1h1v7h-1zM3 2h1v5h-1zM4 3h1v3h-1zM5 4h1v1h-1z', fill: 'currentColor' })
  )
}

function Btn({ children, onClick, disabled, primary, small, title, pressed, className = '', id, label, keys }) {
  return h(
    'button',
    {
      type: 'button',
      id,
      className: `ox-btn${primary ? ' ox-btn-default' : ''}${small ? ' ox-btn-sm' : ''}${className ? ` ${className}` : ''}`,
      onClick,
      disabled,
      title,
      'aria-label': label,
      'aria-keyshortcuts': keys,
      'aria-pressed': pressed === undefined ? undefined : Boolean(pressed)
    },
    children
  )
}

function Check({ checked, onChange, label, disabled }) {
  return h(
    'label',
    { className: `ox-check${disabled ? ' is-disabled' : ''}` },
    h('input', { type: 'checkbox', checked: Boolean(checked), disabled, onChange: e => onChange(e.target.checked) }),
    h('span', null, label)
  )
}

function Radio({ name, checked, onChange, label, sub }) {
  return h(
    'label',
    { className: 'ox-radio' },
    h('input', { type: 'radio', name, checked: Boolean(checked), onChange: () => onChange() }),
    h('span', null, h('span', null, label), sub ? h('span', { className: 'ox-dim' }, ` — ${sub}`) : null)
  )
}

function Group({ label, right, children, className = '' }) {
  return h(
    'section',
    { className: `ox-group${className ? ` ${className}` : ''}`, 'aria-label': typeof label === 'string' ? label : undefined },
    label ? h('div', { className: 'ox-group-label' }, label) : null,
    right ? h('div', { className: 'ox-group-right' }, right) : null,
    ...kids(children)
  )
}

function Select({ id, value, onChange, options, label }) {
  return h(
    'select',
    { id, className: 'ox-select', value, onChange: e => onChange(e.target.value), 'aria-label': label },
    options.map(([v, text]) => h('option', { key: v, value: v }, text))
  )
}

function TitleBar({ title, glyph = 'eye', onHelp, onClose }) {
  return h(
    'div',
    { className: 'ox-title' },
    h(Crt, { size: 16, glyph }),
    h('span', { className: 'ox-title-text' }, title),
    onHelp ? h('button', { type: 'button', className: 'ox-title-btn', onClick: onHelp, title: 'About Optic', 'aria-label': 'About Optic' }, '?') : null,
    onClose ? h('button', { type: 'button', className: 'ox-title-btn', onClick: onClose, title: 'Close', 'aria-label': 'Close' }, '×') : null
  )
}

function Progress({ value }) {
  const v = Math.max(0, Math.min(100, Number(value) || 0))
  return h(
    'div',
    { className: 'ox-progress', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': v },
    h('i', { style: { width: `${v}%` } })
  )
}

function PhaseList({ phaseStates, runExternal }) {
  const ps = phaseStates || {}
  return h(
    'div',
    { className: 'ox-phases' },
    PHASES.map(([id, label], i) => {
      const st = (ps[id] && ps[id].status) || (id === 'external' && !runExternal ? 'skipped' : 'pending')
      const mark =
        st === 'done' ? '✓' : st === 'running' ? '►' : st === 'skipped' ? '–' : st === 'failed' ? '✕' : '·'
      const detail = (ps[id] && ps[id].detail) || (st === 'skipped' ? 'Skipped (offline check)' : 'Waiting')
      return h(
        'div',
        { key: id, className: `ox-phase is-${st}` },
        h('span', { className: 'ox-phase-mark', 'aria-hidden': true }, mark),
        h('span', { className: 'ox-phase-label' }, `${i + 1}. ${label}`),
        h('span', { className: 'ox-phase-detail', title: detail }, detail)
      )
    })
  )
}

function ListView({ columns, rows, selectedKey, onSelect, empty, maxHeight, label }) {
  const focusRow = (el, j) => {
    const tbody = el && el.parentElement
    const row = tbody && tbody.children[j]
    if (row) row.focus()
  }
  return h(
    'div',
    { className: 'ox-list', style: maxHeight ? { maxHeight } : undefined },
    h(
      'table',
      { 'aria-label': label },
      h('colgroup', null, columns.map(c => h('col', { key: c.key, style: c.width ? { width: c.width } : undefined }))),
      h('thead', null, h('tr', null, columns.map(c => h('th', { key: c.key, scope: 'col' }, c.label)))),
      h(
        'tbody',
        null,
        rows.length === 0
          ? h('tr', null, h('td', { colSpan: columns.length, className: 'ox-dim' }, empty || 'Nothing here.'))
          : rows.map((r, i) => {
              const selected = onSelect ? selectedKey === r.key : undefined
              return h(
                'tr',
                {
                  key: r.key,
                  'aria-selected': selected,
                  tabIndex: onSelect ? (selected || (!selectedKey && i === 0) ? 0 : -1) : undefined,
                  onClick: onSelect ? () => onSelect(r.key) : undefined,
                  onKeyDown: onSelect
                    ? e => {
                        if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
                        e.preventDefault()
                        const j = Math.min(rows.length - 1, Math.max(0, i + (e.key === 'ArrowDown' ? 1 : -1)))
                        onSelect(rows[j].key)
                        focusRow(e.currentTarget, j)
                      }
                    : undefined
                },
                columns.map(c =>
                  h('td', { key: c.key, title: c.title ? c.title(r) : undefined }, c.render ? c.render(r) : r[c.key])
                )
              )
            })
      )
    )
  )
}

function MenuBar({ menus }) {
  const [open, setOpen] = useState(null)
  const rootRef = useRef(null)
  const focusFirst = useRef(false)

  useEffect(() => {
    if (!open) return undefined
    if (focusFirst.current) {
      focusFirst.current = false
      const first = rootRef.current && rootRef.current.querySelector('.ox-menu .ox-menu-item:not(:disabled)')
      if (first) first.focus()
    }
    const onDown = e => {
      if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(null)
    }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [open])

  function items() {
    return Array.from((rootRef.current && rootRef.current.querySelectorAll('.ox-menu .ox-menu-item:not(:disabled)')) || [])
  }
  function move(dir) {
    const list = items()
    if (!list.length) return
    const idx = list.indexOf(document.activeElement)
    list[(idx + dir + list.length) % list.length].focus()
  }
  function switchMenu(dir) {
    const i = menus.findIndex(m => m.id === open)
    focusFirst.current = true
    setOpen(menus[(i + dir + menus.length) % menus.length].id)
  }
  function closeTo(id) {
    setOpen(null)
    const btn = rootRef.current && rootRef.current.querySelector(`[data-menu="${id}"]`)
    if (btn) btn.focus()
  }

  return h(
    'div',
    { className: 'ox-menubar', role: 'menubar', ref: rootRef },
    menus.map(m =>
      h(
        'div',
        { key: m.id, className: 'ox-menubar-item' },
        h(
          'button',
          {
            type: 'button',
            className: 'ox-menubar-btn',
            'data-menu': m.id,
            'aria-haspopup': 'menu',
            'aria-expanded': open === m.id,
            onClick: () => setOpen(open === m.id ? null : m.id),
            onMouseEnter: () => {
              if (open && open !== m.id) setOpen(m.id)
            },
            onKeyDown: e => {
              if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') {
                e.preventDefault()
                if (open === m.id) {
                  const first = items()[0]
                  if (first) first.focus()
                } else {
                  focusFirst.current = true
                  setOpen(m.id)
                }
              } else if (e.key === 'Escape') {
                setOpen(null)
              }
            }
          },
          m.label
        ),
        open === m.id
          ? h(
              'div',
              {
                className: 'ox-menu',
                role: 'menu',
                'aria-label': m.label,
                onKeyDown: e => {
                  if (e.key === 'ArrowDown') {
                    e.preventDefault()
                    move(1)
                  } else if (e.key === 'ArrowUp') {
                    e.preventDefault()
                    move(-1)
                  } else if (e.key === 'ArrowRight') {
                    e.preventDefault()
                    switchMenu(1)
                  } else if (e.key === 'ArrowLeft') {
                    e.preventDefault()
                    switchMenu(-1)
                  } else if (e.key === 'Escape' || e.key === 'Tab') {
                    e.preventDefault()
                    closeTo(m.id)
                  }
                }
              },
              m.items.map((it, i) => {
                if (it === '-') return h('div', { key: `s${i}`, className: 'ox-menu-sep', role: 'separator' })
                if (it.header) return h('div', { key: `h${i}`, className: 'ox-menu-head', role: 'presentation' }, it.header)
                const role = it.radio ? 'menuitemradio' : it.checkbox ? 'menuitemcheckbox' : 'menuitem'
                return h(
                  'button',
                  {
                    key: `i${i}`,
                    type: 'button',
                    role,
                    className: 'ox-menu-item',
                    disabled: it.disabled,
                    'aria-checked': it.radio || it.checkbox ? Boolean(it.checked) : undefined,
                    onClick: () => {
                      setOpen(null)
                      if (it.onSelect) it.onSelect()
                    }
                  },
                  h('span', { className: 'ox-menu-mark', 'aria-hidden': true }, it.checked ? (it.radio ? '●' : '✔') : ''),
                  h('span', null, it.label)
                )
              })
            )
          : null
      )
    )
  )
}

function Tabs({ tabs, active, onChange, panelId }) {
  return h(
    'div',
    { className: 'ox-tabs', role: 'tablist', 'aria-label': 'Optic views' },
    tabs.map(([id, label], i) =>
      h(
        'button',
        {
          key: id,
          type: 'button',
          role: 'tab',
          id: `ox-tab-${id}`,
          className: 'ox-tab',
          'aria-selected': active === id,
          'aria-controls': panelId,
          tabIndex: active === id ? 0 : -1,
          onClick: () => onChange(id),
          onKeyDown: e => {
            if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return
            e.preventDefault()
            const j = (i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length
            onChange(tabs[j][0])
            const next = e.currentTarget.parentElement && e.currentTarget.parentElement.children[j]
            if (next) next.focus()
          }
        },
        label
      )
    )
  )
}

function MsgBox({ title = 'Optic', icon = 'info', children, buttons, onClose, defaultIndex = 0 }) {
  const ref = useRef(null)
  useEffect(() => {
    const el = ref.current
    const b = el && (el.querySelector('.ox-msg-actions .ox-btn-default') || el.querySelector('.ox-msg-actions .ox-btn'))
    if (b) b.focus()
  }, [])
  return h(
    'div',
    {
      className: 'ox-modal',
      onKeyDown: e => {
        if (e.key === 'Escape') {
          e.stopPropagation()
          onClose()
        }
      }
    },
    h(
      'div',
      { className: 'ox-dialog ox-msgbox', role: 'alertdialog', 'aria-modal': true, 'aria-label': title, ref },
      h(TitleBar, { title, onClose }),
      h('div', { className: 'ox-msg-body' }, h(MsgIcon, { kind: icon }), h('div', { className: 'ox-msg-text' }, ...kids(children))),
      h(
        'div',
        { className: 'ox-msg-actions' },
        buttons.map((b, i) => h(Btn, { key: b.label, primary: i === defaultIndex, onClick: b.onClick }, b.label))
      )
    )
  )
}

/* ── Inline status line under an input ─────────────────────────────── */
function Note({ msg }) {
  if (!msg) return null
  const good = msg.good !== undefined ? msg.good : msg.ok ? msg.text : ''
  const bad = msg.bad !== undefined ? msg.bad : msg.ok ? '' : msg.text
  if (!good && !bad) return null
  return h(
    'div',
    { className: 'ox-stack', style: { gap: 1 } },
    good ? h('div', { className: 'ox-note', role: 'status' }, good) : null,
    bad ? h('div', { className: 'ox-note is-err', role: 'alert' }, bad) : null
  )
}

/* ── Accounts & links: paste anything, Optic sorts it ─────────────────── */
function AccountsEditor({ idPrefix, rows, onAdd, onRemove, hasEmail, checkBreaches, setCheckBreaches, listHeight = 96, footer }) {
  const [text, setText] = useState('')
  const [pending, setPending] = useState([]) // bare usernames waiting for a site
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)

  async function submit(entries, notes = [], problems = []) {
    setBusy(true)
    try {
      const res = await onAdd(entries)
      const n = res.added.length
      const good = [n === 0 ? '' : n <= 2 ? `Added ${res.added.join(' and ')}.` : `Added ${n}.`, ...notes].filter(Boolean).join(' ')
      const bad = [...problems, ...res.failed].join(' ')
      setMsg(good || bad ? { good, bad } : null)
      return res
    } finally {
      setBusy(false)
    }
  }

  async function addTyped() {
    const parsed = parseEntries(text)
    const usable = parsed.accounts.length + parsed.websites.length + parsed.emails.length + parsed.names.length
    if (!usable) {
      setMsg({ bad: parsed.bad.length ? `Couldn’t read “${parsed.bad[0]}”. Paste a profile link, a website or an email.` : 'Paste a profile link, a website or an email first.' })
      return
    }
    setText('')
    const fresh = parsed.names.filter(n => !pending.some(p => p.name.toLowerCase() === n.toLowerCase()))
    if (fresh.length) setPending(prev => [...prev, ...fresh.map(name => ({ name, site: '' }))])
    const notes = parsed.names.length ? [parsed.names.length === 1 ? `Pick a site for “${parsed.names[0]}”.` : 'Pick a site for each name.'] : []
    const problems = parsed.bad.length ? [`Skipped ${parsed.bad.map(b => `“${b}”`).join(', ')} — not a link, site or email.`] : []
    await submit({ accounts: parsed.accounts, websites: parsed.websites, emails: parsed.emails }, notes, problems)
  }

  async function addPending(p) {
    if (!p.site) return
    const res = await submit({ accounts: [{ platform: p.site, handle: p.name }], websites: [], emails: [] })
    if (res.added.length) setPending(prev => prev.filter(x => x.name !== p.name))
  }

  return h(
    'div',
    { className: 'ox-stack' },
    h(
      'div',
      { className: 'ox-row', style: { flexWrap: 'nowrap' } },
      h('input', {
        id: `${idPrefix}-links`,
        className: 'ox-input',
        'aria-label': 'Profile links, websites or emails',
        value: text,
        onChange: e => setText(e.target.value),
        onKeyDown: e => {
          if (e.key === 'Enter') {
            e.preventDefault()
            e.stopPropagation()
            if (!busy) addTyped()
          }
        },
        placeholder: 'Paste any number of links, sites or emails'
      }),
      h(Btn, { onClick: addTyped, disabled: busy || !text.trim() }, 'Add')
    ),
    pending.length
      ? h(
          'div',
          { className: 'ox-pending' },
          pending.map(p =>
            h(
              'div',
              { key: p.name, className: 'ox-row' },
              h('span', { className: 'ox-grow' }, `“${p.name}” is on`),
              h(Select, {
                label: `Site for ${p.name}`,
                value: p.site,
                options: SITE_CHOICES,
                onChange: v => setPending(prev => prev.map(x => (x.name === p.name ? { ...x, site: v } : x)))
              }),
              h(Btn, { small: true, disabled: busy || !p.site, onClick: () => addPending(p) }, 'Add'),
              h(Btn, { small: true, onClick: () => setPending(prev => prev.filter(x => x.name !== p.name)) }, 'Skip')
            )
          )
        )
      : null,
    h(Note, { msg }),
    h(ListView, {
      label: 'Your accounts and links',
      maxHeight: listHeight,
      empty: 'Nothing added yet.',
      columns: [
        { key: 'site', label: 'Site', width: 92 },
        { key: 'value', label: 'Account or address', title: r => r.value },
        { key: 'from', label: 'From', width: 90 },
        {
          key: 'act',
          label: '',
          width: 66,
          render: r =>
            r.removable
              ? h(
                  Btn,
                  {
                    small: true,
                    label: `Remove ${r.site ? `${r.site} ` : ''}${r.value}`,
                    onClick: async () => {
                      const err = await onRemove(r)
                      setMsg(err ? { bad: err } : { good: `Removed ${r.value}.` })
                    }
                  },
                  'Remove'
                )
              : null
        }
      ],
      rows
    }),
    h(Check, {
      checked: Boolean(checkBreaches && hasEmail),
      disabled: !hasEmail,
      onChange: setCheckBreaches,
      label: 'Also check breach lists'
    }),
    footer || null
  )
}

/* ── Folders: Browse… (the system picker), drag from Finder, or type ──── */
function FoldersEditor({ idPrefix, roots, extraSet, onAddPaths, onRemove, defaultPath, listHeight = 104, footer }) {
  const [text, setText] = useState('')
  const [msg, setMsg] = useState(null)
  const [over, setOver] = useState(false)
  const [busy, setBusy] = useState(false)
  const browseOk = canPickFolders()

  async function add(paths, typed) {
    const list = paths.map(p => String(p || '').trim()).filter(Boolean)
    if (!list.length) return
    const known = new Set((roots || []).map(r => r.path))
    const already = list.filter(p => known.has(p))
    const todo = list.filter(p => !known.has(p))
    setBusy(true)
    try {
      const res = todo.length ? await onAddPaths(todo) : { added: [], failed: [] }
      const lines = []
      if (res.added.length) lines.push(res.added.length === 1 ? `Added ${baseName(res.added[0])}.` : `Added ${res.added.length} folders.`)
      if (already.length) lines.push(`Already reading ${already.map(baseName).join(', ')}.`)
      lines.push(...res.failed)
      setMsg({ ok: !res.failed.length, text: lines.join(' ') })
      if (typed && (res.added.length || already.length)) setText('')
    } finally {
      setBusy(false)
    }
  }

  async function browse() {
    try {
      const picked = await pickFolders(defaultPath)
      if (picked.length) await add(picked, false)
    } catch (e) {
      setMsg({ ok: false, text: `Couldn’t open the folder picker: ${errText(e)}` })
    }
  }

  return h(
    'div',
    { className: 'ox-stack' },
    h(
      'div',
      {
        className: `ox-drop${over ? ' is-over' : ''}`,
        onDragOver: e => {
          if (!draggingFiles(e)) return
          e.preventDefault()
          e.stopPropagation()
          e.dataTransfer.dropEffect = 'copy'
          if (!over) setOver(true)
        },
        onDragLeave: e => {
          if (!e.currentTarget.contains(e.relatedTarget)) setOver(false)
        },
        onDrop: e => {
          if (!draggingFiles(e)) return
          e.preventDefault()
          e.stopPropagation()
          setOver(false)
          const paths = droppedPaths(e.dataTransfer)
          if (paths.length) add(paths, false)
          else setMsg({ ok: false, text: 'Couldn’t read where that folder is. Use Browse… or type its path.' })
        }
      },
      h(ListView, {
        label: 'Folders read offline',
        maxHeight: listHeight,
        empty: 'No folders yet.',
        columns: [
          { key: 'label', label: 'Folder', width: 140 },
          { key: 'path', label: 'Path', title: r => r.path, render: r => h('span', { className: 'ox-mono' }, tildePath(r.path)) },
          {
            key: 'act',
            label: '',
            width: 66,
            render: r =>
              extraSet.has(r.path)
                ? h(
                    Btn,
                    {
                      small: true,
                      label: `Remove ${r.label}`,
                      onClick: async () => {
                        const err = await onRemove(r.path)
                        setMsg(err ? { ok: false, text: err } : { ok: true, text: `Removed ${baseName(r.path)}.` })
                      }
                    },
                    'Remove'
                  )
                : null
          }
        ],
        rows: (roots || []).map(r => ({ key: r.path, label: r.label, path: r.path }))
      }),
      over ? h('div', { className: 'ox-drop-hint' }, 'Drop folders to add them') : null
    ),
    h(
      'div',
      { className: 'ox-row', style: { flexWrap: 'nowrap' } },
      browseOk ? h(Btn, { onClick: browse, disabled: busy, title: 'Or drag folders here from Finder' }, 'Browse…') : null,
      h('input', {
        id: `${idPrefix}-folder-path`,
        className: 'ox-input',
        'aria-label': 'Folder path',
        value: text,
        onChange: e => setText(e.target.value),
        onKeyDown: e => {
          if (e.key === 'Enter') {
            e.preventDefault()
            e.stopPropagation()
            if (!busy) add([normalizeTypedPath(text)], true)
          }
        },
        placeholder: browseOk ? 'or type a path, e.g. ~/Documents/Career' : 'Type a folder path, e.g. ~/Documents/Career'
      }),
      h(Btn, { onClick: () => add([normalizeTypedPath(text)], true), disabled: busy || !text.trim() }, 'Add')
    ),
    h(Note, { msg }),
    footer || null
  )
}

/* ── Connection map (4 lanes) ─────────────────────────────────────────── */
const TOPOLOGY_LANES = [
  { id: 'identity', title: 'Your Accounts', x: 6, w: 204, accent: '#008080' },
  { id: 'surface', title: 'Projects & Profiles', x: 234, w: 204, accent: '#808000' },
  { id: 'signal', title: 'What Shines Through', x: 462, w: 204, accent: '#008000' },
  { id: 'exposure', title: 'Worth Fixing', x: 690, w: 204, accent: '#b7410e' }
]

const REL_LABELS = {
  owns: 'connected to',
  same_handle: 'shares username with',
  links_to: 'links to',
  authored_by: 'created by',
  claims: 'mentions role',
  demonstrates: 'shows skill in',
  supports: 'backs up',
  contradicts: 'disagrees with',
  exposes: 'exposes',
  evidences: 'flagged'
}

function classifyMapLane(node) {
  if (node.lane && TOPOLOGY_LANES.some(l => l.id === node.lane)) return node.lane
  const t = String(node.type || '')
  if (t === 'Person' || t === 'Identity' || t === 'ContactPoint' || t === 'Location') return 'identity'
  if (t === 'Surface' || t === 'Artifact' || t === 'Claim' || t === 'Organization') return 'surface'
  if (t === 'Topic') return 'signal'
  return 'exposure'
}

function isNoisyMapNode(node) {
  if (!node) return true
  if (node.type === 'Credential' || node.type === 'Audience' || node.type === 'Signal') return true
  const lbl = String(node.label || '').trim()
  if (!lbl) return true
  if (/^Local Git Workspace item\b/i.test(lbl)) return true
  if (/^Hermes Memory \(Local\)$/i.test(lbl)) return true
  if (/\[REDACTED\] in [^\s]*\/tests?\b/i.test(lbl) || /in optic-hermes\/t/i.test(lbl)) return true
  return false
}

function cleanMapLabel(raw) {
  return String(raw || '')
    .replace(/\s+\(local\)$/i, '')
    .replace(/^Detected a /i, '')
    .replace(/,\s*$/, '')
    .trim()
}

function FootprintMap({ sketch, onDispatchPrompt, doneTitles }) {
  const [selectedId, setSelectedId] = useState(null)
  const [hoveredId, setHoveredId] = useState(null)
  const [filterMode, setFilterMode] = useState('all')

  const rawNodes = (sketch && sketch.nodes) || []
  const rawEdges = (sketch && sketch.edges) || []

  const droppedIds = new Set()
  const seenKeys = new Set()
  const baseNodes = []
  for (const n of rawNodes) {
    if (isNoisyMapNode(n)) {
      droppedIds.add(n.id)
      continue
    }
    const lane = classifyMapLane(n)
    const label = cleanMapLabel(n.label || n.type)
    if (lane === 'exposure' && doneTitles && doneTitles.has(label.trim().toLowerCase())) {
      droppedIds.add(n.id) // marked done in the readout
      continue
    }
    const dedupeKey = `${lane}:${label.toLowerCase()}`
    if (seenKeys.has(dedupeKey)) {
      droppedIds.add(n.id)
      continue
    }
    seenKeys.add(dedupeKey)
    baseNodes.push({ ...n, lane, cleanLabel: label })
  }

  const modeFiltered = baseNodes.filter(n => {
    if (filterMode === 'risk') return n.lane === 'identity' || n.lane === 'surface' || n.lane === 'exposure'
    if (filterMode === 'proof') return n.lane === 'identity' || n.lane === 'surface' || n.lane === 'signal'
    return true
  })

  const byLane = { identity: [], surface: [], signal: [], exposure: [] }
  for (const n of modeFiltered) {
    if (byLane[n.lane] && byLane[n.lane].length < 9) byLane[n.lane].push(n)
  }

  const keptNodes = [...byLane.identity, ...byLane.surface, ...byLane.signal, ...byLane.exposure]
  const keptSet = new Set(keptNodes.map(n => n.id))

  const inMap = {}
  const outMap = {}
  for (const e of rawEdges) {
    if (!outMap[e.src]) outMap[e.src] = []
    if (!inMap[e.dst]) inMap[e.dst] = []
    outMap[e.src].push(e)
    inMap[e.dst].push(e)
  }
  const edgeKeys = new Set()
  const edges = []
  for (const e of rawEdges) {
    if (keptSet.has(e.src) && keptSet.has(e.dst) && e.src !== e.dst) {
      const k = `${e.src}|${e.dst}|${e.rel}`
      if (!edgeKeys.has(k)) {
        edgeKeys.add(k)
        edges.push(e)
      }
    }
  }
  for (const mid of droppedIds) {
    const parents = (inMap[mid] || []).filter(e => keptSet.has(e.src))
    const children = (outMap[mid] || []).filter(e => keptSet.has(e.dst))
    for (const pe of parents.slice(0, 3)) {
      for (const ce of children.slice(0, 4)) {
        if (pe.src !== ce.dst) {
          const k = `${pe.src}|${ce.dst}|${ce.rel}`
          if (!edgeKeys.has(k)) {
            edgeKeys.add(k)
            edges.push({ src: pe.src, dst: ce.dst, rel: ce.rel })
          }
        }
      }
    }
  }

  const maxRows = Math.max(1, byLane.identity.length, byLane.surface.length, byLane.signal.length, byLane.exposure.length)
  const rowH = 24
  const topPad = 28
  const boxH = 18
  const svgW = 900
  const svgH = Math.max(140, topPad + maxRows * rowH + 6)

  const laneMetaById = Object.fromEntries(TOPOLOGY_LANES.map((l, idx) => [l.id, { ...l, colIndex: idx }]))
  const placed = []
  for (const lane of TOPOLOGY_LANES) {
    const list = byLane[lane.id] || []
    list.forEach((n, rowIdx) => {
      placed.push({
        ...n,
        colIndex: laneMetaById[lane.id].colIndex,
        boxX: lane.x,
        boxY: topPad + rowIdx * rowH,
        boxW: lane.w,
        boxH,
        accent: lane.accent
      })
    })
  }
  const byId = Object.fromEntries(placed.map(n => [n.id, n]))

  const focusId = hoveredId || selectedId
  const connectedIds = new Set()
  if (focusId) {
    connectedIds.add(focusId)
    for (const e of edges) {
      if (e.src === focusId) connectedIds.add(e.dst)
      if (e.dst === focusId) connectedIds.add(e.src)
    }
  }

  const selectedNode = selectedId ? byId[selectedId] || null : null
  const selectedConnections = selectedNode
    ? edges
        .filter(e => e.src === selectedNode.id || e.dst === selectedNode.id)
        .map(e => {
          const otherId = e.src === selectedNode.id ? e.dst : e.src
          const other = byId[otherId]
          if (!other) return null
          return { dir: e.src === selectedNode.id ? 'out' : 'in', verb: REL_LABELS[e.rel] || e.rel, other }
        })
        .filter(Boolean)
    : []

  const edgeEls = edges.map((edge, i) => {
    const a = byId[edge.src]
    const b = byId[edge.dst]
    if (!a || !b) return null
    const isHot = focusId && (edge.src === focusId || edge.dst === focusId)
    const isDim = focusId && !isHot
    const y1 = a.boxY + a.boxH / 2
    const y2 = b.boxY + b.boxH / 2
    let dPath = ''
    if (a.colIndex === b.colIndex) {
      const xEdge = a.colIndex <= 1 ? a.boxX : a.boxX + a.boxW
      const arcOffset = a.colIndex <= 1 ? -14 : 14
      dPath = `M ${xEdge} ${y1} C ${xEdge + arcOffset} ${y1}, ${xEdge + arcOffset} ${y2}, ${xEdge} ${y2}`
    } else {
      const left = a.colIndex < b.colIndex ? a : b
      const right = a.colIndex < b.colIndex ? b : a
      const x1 = left.boxX + left.boxW
      const ly1 = left.boxY + left.boxH / 2
      const x2 = right.boxX
      const ry2 = right.boxY + right.boxH / 2
      const midX = (x1 + x2) / 2
      dPath = `M ${x1} ${ly1} C ${midX} ${ly1}, ${midX} ${ry2}, ${x2} ${ry2}`
    }
    const riskEdge = a.lane === 'exposure' || b.lane === 'exposure' || edge.rel === 'contradicts'
    const stroke = isHot ? (riskEdge ? '#b7410e' : '#000') : riskEdge ? '#d9a48a' : '#a0a0a0'
    return h('path', {
      key: `edge-${i}`,
      d: dPath,
      fill: 'none',
      stroke,
      strokeWidth: isHot ? 1.6 : 1,
      strokeOpacity: isDim ? 0.18 : 1
    })
  })

  const nodeEls = placed.map(node => {
    const isSelected = selectedId === node.id
    const isConnected = !focusId || connectedIds.has(node.id)
    const shortText = node.cleanLabel.length > 31 ? `${node.cleanLabel.slice(0, 30)}…` : node.cleanLabel
    const toggle = () => setSelectedId(prev => (prev === node.id ? null : node.id))
    return h(
      'g',
      {
        key: node.id,
        className: 'ox-node',
        tabIndex: 0,
        role: 'button',
        'aria-pressed': isSelected,
        'aria-label': node.cleanLabel,
        style: { opacity: isConnected ? 1 : 0.28 },
        onMouseEnter: () => setHoveredId(node.id),
        onMouseLeave: () => setHoveredId(prev => (prev === node.id ? null : prev)),
        onFocus: () => setHoveredId(node.id),
        onBlur: () => setHoveredId(prev => (prev === node.id ? null : prev)),
        onClick: toggle,
        onKeyDown: e => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            toggle()
          }
        }
      },
      h('title', null, node.cleanLabel),
      h('rect', {
        x: node.boxX + 0.5,
        y: node.boxY + 0.5,
        width: node.boxW - 1,
        height: node.boxH - 1,
        fill: isSelected ? '#8b3a12' : '#fff',
        stroke: isSelected ? '#000' : node.accent,
        strokeWidth: 1,
        shapeRendering: 'crispEdges'
      }),
      h('rect', {
        x: node.boxX + 5,
        y: node.boxY + 6,
        width: 6,
        height: 6,
        fill: isSelected ? '#fff' : node.accent,
        shapeRendering: 'crispEdges'
      }),
      h(
        'text',
        { x: node.boxX + 16, y: node.boxY + 13, fill: isSelected ? '#fff' : '#000', fontSize: 11, fontWeight: isSelected ? 'bold' : 'normal' },
        shortText
      )
    )
  })

  const laneEls = TOPOLOGY_LANES.map(lane =>
    h(
      'g',
      { key: `lane-${lane.id}` },
      h('text', { x: lane.x + 1, y: 13, fill: '#000', fontSize: 11, fontWeight: 'bold' }, `${lane.title} (${(byLane[lane.id] || []).length})`),
      h('line', { x1: lane.x, y1: 19.5, x2: lane.x + lane.w, y2: 19.5, stroke: lane.accent, strokeWidth: 1, shapeRendering: 'crispEdges' })
    )
  )

  return h(
    'div',
    { className: 'ox-map' },
    h(
      'div',
      { className: 'ox-row' },
      h('span', { className: 'ox-dim' }, 'Show:'),
      [
        ['all', 'Everything'],
        ['proof', 'Work & Strengths'],
        ['risk', 'Exposures Only']
      ].map(([mId, mLabel]) =>
        h(
          Btn,
          {
            key: mId,
            small: true,
            pressed: filterMode === mId,
            onClick: () => {
              setFilterMode(mId)
              setSelectedId(null)
            }
          },
          mLabel
        )
      ),
      h(
        'span',
        { className: 'ox-map-legend ox-dim' },
        TOPOLOGY_LANES.map(l => h('span', { key: l.id }, h('i', { style: { background: l.accent } }), l.title))
      )
    ),
    h(
      'div',
      { className: 'ox-map-canvas' },
      h(
        'svg',
        { viewBox: `0 0 ${svgW} ${svgH}`, width: '100%', role: 'img', 'aria-label': 'How your accounts and work connect' },
        ...laneEls,
        ...edgeEls,
        ...nodeEls
      )
    ),
    h('p', { className: 'ox-dim' }, 'Click an item to trace its links.'),
    selectedNode
      ? h(
          Group,
          {
            label: `Selected: ${selectedNode.cleanLabel}`,
            right: h(Btn, { small: true, onClick: () => setSelectedId(null) }, 'Close')
          },
          selectedConnections.length > 0
            ? h(
                'div',
                { className: 'ox-row' },
                selectedConnections.map((c, idx) =>
                  h(
                    Btn,
                    { key: `${c.other.id}-${idx}`, small: true, onClick: () => setSelectedId(c.other.id) },
                    c.dir === 'out' ? `${c.verb} → ${c.other.cleanLabel}` : `${c.other.cleanLabel} → ${c.verb}`
                  )
                )
              )
            : h('p', { className: 'ox-dim' }, 'No connections shown for this item.'),
          onDispatchPrompt
            ? h(
                'div',
                { className: 'ox-row' },
                h(
                  Btn,
                  {
                    primary: true,
                    small: true,
                    onClick: () =>
                      onDispatchPrompt(
                        `Optic · ${selectedNode.cleanLabel.slice(0, 42)}`,
                        `Look at "${selectedNode.cleanLabel}" in my Optic footprint and its connections (${selectedConnections
                          .map(c => `${c.verb} ${c.other.cleanLabel}`)
                          .join('; ')}). Explain how this comes across and help me fix or strengthen it.`
                      )
                  },
                  selectedNode.lane === 'exposure' ? 'Fix with Hermes' : 'Ask Hermes about this'
                )
              )
            : null
        )
      : null
  )
}

function RemediationPanel({ remediation, lens, onDispatchPrompt }) {
  const rem = remediation || {}
  const isPrivacyLens = lens === 'shadow' || lens === 'privacy'
  const closings = isPrivacyLens ? rem.accountDeletion || [] : []
  const brokers = isPrivacyLens ? rem.dataBrokers || [] : []
  if (!closings.length && !brokers.length) return null

  return h(
    Group,
    { label: 'Clean-up actions' },
    brokers.length > 0
      ? h(
          'div',
          { className: 'ox-stack' },
          h(
            'div',
            { className: 'ox-row ox-between' },
            h('b', null, 'Remove yourself from people-search sites'),
            onDispatchPrompt
              ? h(
                  Btn,
                  {
                    small: true,
                    onClick: () =>
                      onDispatchPrompt(
                        'Optic · Data Broker Opt-Outs',
                        `Walk me through opting out of these people-search sites step by step: ${brokers
                          .map(b => `${b.name} (${b.url})`)
                          .join(', ')}.`
                      )
                  },
                  'Walk me through with Hermes'
                )
              : null
          ),
          h(
            'div',
            { className: 'ox-links' },
            brokers.map((item, i) =>
              h('a', { key: `b${i}`, href: item.url, target: '_blank', rel: 'noopener noreferrer', className: 'ox-link' }, `${item.name} opt-out ↗`)
            )
          )
        )
      : null,
    closings.length > 0
      ? h(
          'div',
          { className: 'ox-sub' },
          h('b', null, 'Deactivate old accounts you no longer want public'),
          h(
            'div',
            { className: 'ox-links' },
            closings.map((item, i) =>
              h('a', { key: `c${i}`, href: item.url, target: '_blank', rel: 'noopener noreferrer', className: 'ox-link' }, `Deactivate ${item.name} ↗`)
            )
          )
        )
      : null
  )
}

/* ── Hermes dispatch ──────────────────────────────────────────────────── */
/* ── Accounts, links and folders: the user never has to format anything ── */
const SITE_LABELS = {
  github: 'GitHub',
  gitlab: 'GitLab',
  codeberg: 'Codeberg',
  x: 'X (Twitter)',
  linkedin: 'LinkedIn',
  bluesky: 'Bluesky',
  mastodon: 'Mastodon',
  reddit: 'Reddit',
  hackernews: 'Hacker News',
  instagram: 'Instagram',
  threads: 'Threads',
  tiktok: 'TikTok',
  youtube: 'YouTube',
  medium: 'Medium',
  substack: 'Substack',
  devto: 'DEV',
  keybase: 'Keybase',
  pypi: 'PyPI',
  npm: 'npm',
  huggingface: 'Hugging Face'
}
// A bare username can't be Mastodon (that needs name@server), so it isn't offered there.
const SITE_CHOICES = [['', 'Pick a site…'], ...Object.entries(SITE_LABELS).filter(([id]) => id !== 'mastodon')]
const SITE_ALIASES = {
  ...Object.fromEntries(Object.keys(SITE_LABELS).map(id => [id, id])),
  gh: 'github',
  twitter: 'x',
  hn: 'hackernews',
  ycombinator: 'hackernews',
  bsky: 'bluesky',
  li: 'linkedin',
  ig: 'instagram',
  'dev.to': 'devto'
}
const COMMON_TLDS = new Set(
  'com net org io dev app me co ai xyz info blog site tech page sh so gg tv fm us uk ca de fr in au nl eu ch se no es it jp br mx ie nz za be at dk fi pl pt cz kr sg hk tw il ar cl id ph vn ng ke edu gov biz online store cloud design studio art codes systems works email link live life world one pro name social digital media news ly to is la cc ws im'.split(
    ' '
  )
)
const NOT_A_USER = new Set(
  'home explore search settings login signup about privacy terms help intent share i topics features orgs sponsors marketplace pricing enterprise hashtag notifications messages models datasets spaces docs blog watch channel c user users r p reel in company'.split(
    ' '
  )
)
const HANDLE_RX = /^[A-Za-z0-9_.-]{1,80}$/
const HOST_RX = /^[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,24}$/
const atName = seg => (String(seg || '').startsWith('@') ? String(seg).slice(1) : '')
const URL_RULES = {
  'github.com': ['github', s => s[0]],
  'gitlab.com': ['gitlab', s => s[0]],
  'codeberg.org': ['codeberg', s => s[0]],
  'x.com': ['x', s => s[0]],
  'twitter.com': ['x', s => s[0]],
  'linkedin.com': ['linkedin', s => (s[0] === 'in' ? s[1] : '')],
  'reddit.com': ['reddit', s => (s[0] === 'user' || s[0] === 'u' ? s[1] : '')],
  'instagram.com': ['instagram', s => s[0]],
  'threads.net': ['threads', s => atName(s[0])],
  'threads.com': ['threads', s => atName(s[0])],
  'tiktok.com': ['tiktok', s => atName(s[0])],
  'youtube.com': ['youtube', s => atName(s[0])],
  'medium.com': ['medium', s => atName(s[0])],
  'bsky.app': ['bluesky', s => (s[0] === 'profile' ? s[1] : '')],
  'dev.to': ['devto', s => s[0]],
  'keybase.io': ['keybase', s => s[0]],
  'pypi.org': ['pypi', s => (s[0] === 'user' ? s[1] : '')],
  'npmjs.com': ['npm', s => (String(s[0] || '').startsWith('~') ? s[0].slice(1) : '')],
  'huggingface.co': ['huggingface', s => s[0]]
}

function linkFromUrl(raw) {
  let u
  try {
    u = new URL(/^https?:\/\//i.test(raw) ? raw : `https://${raw}`)
  } catch {
    return null
  }
  const host = u.hostname.toLowerCase().replace(/^(www|m|mobile|old)\./, '')
  if (!HOST_RX.test(host)) return null
  const segs = u.pathname.split('/').filter(Boolean)
  const account = (platform, name) => {
    const handle = String(name || '').replace(/^@/, '')
    return handle && HANDLE_RX.test(handle) && !NOT_A_USER.has(handle.toLowerCase()) ? { kind: 'account', platform, handle } : null
  }
  let found = null
  if (URL_RULES[host]) found = account(URL_RULES[host][0], URL_RULES[host][1](segs))
  else if (host === 'news.ycombinator.com') found = account('hackernews', u.searchParams.get('id'))
  else if (/\.substack\.com$/.test(host)) found = account('substack', host.split('.')[0])
  else if (/\.medium\.com$/.test(host)) found = account('medium', host.split('.')[0])
  else if (segs.length === 1 && HANDLE_RX.test(atName(segs[0]))) found = { kind: 'account', platform: 'mastodon', handle: `${atName(segs[0])}@${host}`.toLowerCase() }
  if (found) return found
  if (URL_RULES[host] || host === 'news.ycombinator.com') {
    const ownPage = host === 'youtube.com' && ['channel', 'c', 'user'].includes(segs[0]) && segs[1]
    if (!ownPage) return null
  }
  return { kind: 'website', url: `${u.protocol}//${u.host.toLowerCase()}${u.pathname.replace(/\/+$/, '')}` }
}

function looksLikeDomain(tok) {
  const m = tok.match(/^(?:www\.)?[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.([A-Za-z]{2,24})(?:[/?#]\S*)?$/)
  return Boolean(m && (COMMON_TLDS.has(m[1].toLowerCase()) || /[/?#]/.test(tok)))
}

function classifyEntry(raw) {
  const tok = raw.replace(/^mailto:/i, '')
  if (/^@[A-Za-z0-9_.-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$/.test(tok)) return { kind: 'account', platform: 'mastodon', handle: tok.slice(1).toLowerCase() }
  if (/^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$/.test(tok)) return { kind: 'email', email: tok.toLowerCase() }
  const labelled = tok.match(/^([A-Za-z][A-Za-z.]{0,15}):(?!\/\/)@?(.+)$/)
  if (labelled && SITE_ALIASES[labelled[1].toLowerCase()]) {
    const platform = SITE_ALIASES[labelled[1].toLowerCase()]
    const handle = labelled[2]
    if (/^https?:\/\//i.test(handle) || /^www\./i.test(handle)) return linkFromUrl(handle) || { kind: 'bad' }
    if (platform === 'mastodon') {
      return /^[A-Za-z0-9_.-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/.test(handle) ? { kind: 'account', platform, handle: handle.toLowerCase() } : { kind: 'bad' }
    }
    return HANDLE_RX.test(handle) ? { kind: 'account', platform, handle } : { kind: 'bad' }
  }
  if (/^https?:\/\//i.test(tok) || /^www\./i.test(tok) || looksLikeDomain(tok)) return linkFromUrl(tok) || { kind: 'bad' }
  if (/^@?[A-Za-z0-9_.-]{1,80}$/.test(tok) && /[A-Za-z0-9]/.test(tok)) return { kind: 'name', name: tok.replace(/^@/, '') }
  return { kind: 'bad' }
}

/* Any mix, any separator (or none): profile links, websites, "site: name", @name@server, emails, bare usernames. */
function parseEntries(text) {
  const out = { accounts: [], websites: [], emails: [], names: [], bad: [] }
  const seen = new Set()
  const once = (key, list, value) => {
    if (seen.has(key)) return
    seen.add(key)
    list.push(value)
  }
  // "GitHub: octocat" stays one entry.
  const glued = String(text || '').replace(/\b([A-Za-z][A-Za-z.]{0,15})\s*:\s+(?=[@A-Za-z0-9])(?![A-Za-z][A-Za-z0-9+.-]*:\/\/|www\.)/g, (m, label) => (SITE_ALIASES[label.toLowerCase()] ? `${label}:` : m))
  for (const piece of glued.split(/[\s,;|<>()[\]{}"'`]+/)) {
    if (/^[A-Za-z][\w./ -]{0,20}:$/.test(piece)) continue // a label such as "Website:"
    const tok = piece.replace(/^[.:]+/, '').replace(/[.,:;!?]+$/, '')
    if (!tok || !/[A-Za-z0-9]/.test(tok)) continue // bullets and punctuation
    const c = classifyEntry(tok)
    if (c.kind === 'account') once(`a:${c.platform}:${c.handle.toLowerCase()}`, out.accounts, { platform: c.platform, handle: c.handle })
    else if (c.kind === 'website') once(`w:${c.url.toLowerCase()}`, out.websites, c.url)
    else if (c.kind === 'email') once(`e:${c.email}`, out.emails, c.email)
    else if (c.kind === 'name') once(`n:${c.name.toLowerCase()}`, out.names, c.name)
    else out.bad.push(tok)
  }
  return out
}

function sourceLabel(src) {
  const v = String(src || '').trim()
  if (!v || /^you$/i.test(v)) return 'You'
  if (/^local/i.test(v)) return 'Your files'
  if (v === 'discovered') return 'Found by Optic'
  return v
}

function baseName(p) {
  return (
    String(p || '')
      .replace(/[\\/]+$/, '')
      .split(/[\\/]/)
      .pop() || String(p || '')
  )
}

function errText(e) {
  const m = String((e && e.message) || e || 'Something went wrong.')
  const detail = m.match(/"detail"\s*:\s*"([^"]+)"/)
  return (detail ? detail[1] : m).replace(/^Error:\s*/, '')
}

/* Hermes Desktop's own bridge: the native folder picker and real paths for dropped folders. */
function desktopBridge() {
  return (typeof window !== 'undefined' && window.hermesDesktop) || null
}
function canPickFolders() {
  const d = desktopBridge()
  return Boolean(d && typeof d.selectPaths === 'function')
}
async function pickFolders(defaultPath) {
  const picked = await desktopBridge().selectPaths({
    title: 'Choose folders for Optic to read',
    directories: true,
    multiple: true,
    defaultPath: defaultPath || undefined
  })
  return Array.isArray(picked) ? picked.filter(Boolean) : []
}
function droppedPaths(dataTransfer) {
  const d = desktopBridge()
  return Array.from((dataTransfer && dataTransfer.files) || [])
    .map(f => {
      try {
        return (d && typeof d.getPathForFile === 'function' ? d.getPathForFile(f) : '') || f.path || ''
      } catch {
        return ''
      }
    })
    .filter(Boolean)
}
function normalizeTypedPath(raw) {
  let p = String(raw || '').trim().replace(/^["']+|["']+$/g, '')
  if (/^file:\/\//i.test(p)) {
    try {
      p = decodeURIComponent(new URL(p).pathname)
    } catch {
      /* keep what was typed */
    }
  }
  if (!p) return ''
  if (p === '~' || /^(~[\\/]|\/|[A-Za-z]:[\\/]|\\\\)/.test(p)) return p
  return `~/${p.replace(/^\.[\\/]/, '')}`
}
const tildePath = p => String(p || '').replace(/^(?:\/private)?\/(?:Users|home)\/[^/]+(?=\/|$)/, '~')
const draggingFiles = e => Array.from((e.dataTransfer && e.dataTransfer.types) || []).includes('Files')

async function dispatchHermesSession(title, promptText) {
  const profile = host.state.profile.get()
  const connectionId = host.state.connectionId?.get() || 'local'
  const routes = await host.profileRoutes()
  const match = routes.find(r => r.profile === profile && r.connectionId === connectionId)
  if (!match) throw new Error('Select a connected Hermes profile first.')
  const created = await host.requestProfile(match, 'session.create', {
    profile: match.targetProfile,
    title
  })
  if (!created?.session_id || !created?.stored_session_id) throw new Error('Could not open a Hermes chat session.')
  await host.requestProfile(match, 'session.title', { session_id: created.session_id, title })
  await host.requestProfile(match, 'prompt.submit', {
    session_id: created.session_id,
    text: promptText
  })
  await host.openSession(created.stored_session_id, {
    profile: match.profile,
    route: match,
    intent: 'main'
  })
}

async function openRepairChatInHermes(report, openItems = [], doneItems = []) {
  const label = (LENS_BY_ID[report.lens] || LENS_TABS[0]).label
  const toolLens = report.lens === 'shadow' ? 'privacy' : report.lens
  const list = items => items.map((f, i) => `${i + 1}. ${f.title}`).join('\n')
  await dispatchHermesSession(
    `Optic · ${label} fixes`,
    `Optic finished a footprint check (${report.scanId}, lens=${toolLens}). ` +
      `Fetch the saved report with optic_report(lens="${toolLens}") ` +
      `and help me fix what's still open, one step at a time, in plain language.` +
      (openItems.length ? `\n\nStill open:\n${list(openItems)}` : '') +
      (doneItems.length ? `\n\nAlready done, skip these:\n${list(doneItems)}` : '')
  )
}

function findingKeyFor(item) {
  const base = String(item?.id || item?.title || item?.excerpt || '').trim().toLowerCase()
  return base.replace(/^(hyg-|ev-)/, '')
}

function cleanSignals(map) {
  const out = {}
  for (const [k, v] of Object.entries(map || {})) {
    const s = String(v || '').trim()
    if (s) out[k] = s
  }
  return Object.keys(out).length ? out : undefined
}

function formatWhen(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return d.toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

function latestTraceLine(job) {
  const trace = (job && job.trace) || []
  const last = trace.length ? trace[trace.length - 1] : null
  return (last && last.detail) || (job && job.phase) || ''
}

/* ── Setup wizard ─────────────────────────────────────────────────────── */
function SetupWizard({ s }) {
  const step = s.step
  const isRun = step >= RUN_STEP
  const page = isRun ? null : SETUP_STEPS[step]
  const runState = s.runState
  const [ready, setReady] = useState(false)
  const pageRef = useRef(null)
  const keyRef = useRef(null)
  useEffect(() => {
    const onWindowKey = e => {
      if (!e.defaultPrevented && e.target === document.body && keyRef.current) keyRef.current(e)
    }
    window.addEventListener('keydown', onWindowKey)
    return () => window.removeEventListener('keydown', onWindowKey)
  }, [])
  const lens = LENS_BY_ID[s.lens] || LENS_TABS[0]

  const blocks = (() => {
    if (isRun && runState === 'done') {
      return [
        h('p', { className: 'ox-lede' }, 'Your readout is ready.'),
        s.summary
          ? h('div', { className: 'ox-sunk-note' }, h('span', { className: 'ox-dim' }, `${lens.readHeading}:`), h('b', null, s.summary))
          : null,
        h('p', null, s.fixCount ? `${plural(s.fixCount, 'thing')} to fix.` : 'Nothing urgent.')
      ]
    }
    if (isRun && runState === 'failed') {
      return [
        h('p', { className: 'ox-lede' }, 'The check didn’t finish.'),
        h('div', { className: 'ox-sunk-note' }, s.runError || 'Something went wrong.')
      ]
    }
    if (isRun) {
      return [
        h('div', { className: 'ox-now' }, h('span', { className: 'ox-dim' }, 'Now: '), s.nowLine || 'Starting…', h('span', { className: 'ox-caret', 'aria-hidden': true }, '_')),
        h(Progress, { value: s.progress }),
        h(PhaseList, { phaseStates: s.phaseStates, runExternal: s.runExternal })
      ]
    }
    switch (page.id) {
      case 'welcome':
        return [
          h('p', { className: 'ox-lede' }, 'See how you come across to a recruiter, an investor, a visa reviewer or a stranger.'),
          h('p', null, 'Click Next to continue.')
        ]
      case 'promise':
        return [
          h('div', { className: 'ox-promise' }, h('span', { className: 'ox-num' }, '1'), h('p', null, h('b', null, 'Read offline.'), ' The folders you pick, on this Mac.')),
          h('div', { className: 'ox-promise' }, h('span', { className: 'ox-num' }, '2'), h('p', null, h('b', null, 'Erase working copies.'), ' Before anything goes online.')),
          h('div', { className: 'ox-promise' }, h('span', { className: 'ox-num' }, '3'), h('p', null, h('b', null, 'Check what’s public.'), ' If you turn it on.'))
        ]
      case 'consent':
        return [
          h(Check, { checked: s.age18, onChange: s.setAge18, label: 'I am 18 or older.' }),
          h(Check, { checked: s.firstParty, onChange: s.setFirstParty, label: 'I am checking only myself.' })
        ]
      case 'reader':
        return [
          h(
            'div',
            { className: 'ox-radios', role: 'radiogroup', 'aria-label': 'Reader' },
            LENS_TABS.map(t =>
              h(Radio, { key: t.id, name: 'ox-setup-lens', checked: s.lensPicked && s.lens === t.id, onChange: () => s.pickLens(t.id), label: t.label, sub: t.who })
            )
          ),
          h(
            'div',
            null,
            h('label', { className: 'ox-label', htmlFor: 'ox-setup-goal' }, 'How should they see you? (optional)'),
            h('input', { id: 'ox-setup-goal', className: 'ox-input', value: s.goal, onChange: e => s.setGoal(e.target.value), placeholder: lens.goalHint }),
            s.goalSuggestion && s.goalSuggestion !== s.goal.trim()
              ? h(
                  'div',
                  { className: 'ox-row ox-suggest' },
                  h('span', { className: 'ox-dim' }, 'Suggested:'),
                  h('q', { className: 'ox-grow' }, s.goalSuggestion),
                  h(
                    Btn,
                    {
                      small: true,
                      onClick: () => {
                        s.setGoal(s.goalSuggestion)
                        setTimeout(() => document.getElementById('ox-setup-goal')?.focus(), 0)
                      }
                    },
                    'Use this'
                  )
                )
              : null
          )
        ]
      case 'accounts':
        return [
          s.candidates.length > 0
            ? h(
                'div',
                { className: 'ox-stack' },
                h('div', null, 'Are these yours?'),
                s.candidates.slice(0, 4).map(p => {
                  const key = `${p.platform}:${String(p.target || '').replace(/^@/, '')}`.toLowerCase()
                  const ans = s.answered[key]
                  return h(
                    'div',
                    { key, className: 'ox-row ox-between' },
                    h(
                      'span',
                      null,
                      `${SITE_LABELS[p.platform] || p.platform} ${p.target} `,
                      p.url ? h('a', { href: p.url, target: '_blank', rel: 'noopener noreferrer', className: 'ox-link' }, 'view ↗') : null
                    ),
                    ans
                      ? h('span', { className: 'ox-chip' }, ans === 'yes' ? 'Yours' : 'Not you')
                      : h(
                          'span',
                          { className: 'ox-row' },
                          h(Btn, { small: true, onClick: () => s.answerProfile(p.platform, p.target, true) }, 'Yes, mine'),
                          h(Btn, { small: true, onClick: () => s.answerProfile(p.platform, p.target, false) }, 'Not me')
                        )
                  )
                })
              )
            : null,
          h(AccountsEditor, {
            idPrefix: 'ox-s',
            rows: s.linkRows,
            onAdd: s.addLinks,
            onRemove: s.removeLink,
            hasEmail: s.hasEmail,
            checkBreaches: s.checkBreaches,
            setCheckBreaches: s.setCheckBreaches,
            listHeight: 104
          })
        ]
      case 'folders': {
        const sc = s.scope || {}
        return [
          h('p', null, 'Add folders with your resume, LinkedIn export or social archives.'),
          h(FoldersEditor, {
            idPrefix: 'ox-s',
            roots: s.roots,
            extraSet: s.extraScopeSet,
            onAddPaths: s.addFolders,
            onRemove: s.onRemoveFolder,
            defaultPath: s.folderStart,
            listHeight: 108
          }),
          h(
            'p',
            { className: 'ox-dim' },
            (() => {
              const found = [
                [(sc.resumes || []).length, 'resume'],
                [(sc.localRepos || []).length, 'git repo'],
                [(sc.hermesMemoryFiles || []).length, 'Hermes note']
              ]
                .filter(([n]) => n > 0)
                .map(([n, w]) => plural(n, w))
              return found.length ? `Found: ${found.join(' · ')}` : 'Nothing found in these folders yet.'
            })()
          )
        ]
      }
      case 'web':
        return [
          h(Check, { checked: s.runExternal, onChange: s.setRunExternal, label: 'Also check public sources' }),
          h('div', { className: 'ox-form' }, h('label', { htmlFor: 'ox-s-region' }, 'Reader context:'), h(Select, { id: 'ox-s-region', value: s.region, onChange: s.setRegion, options: REGIONS })),
          s.steeringReady
            ? null
            : h(
                'div',
                { className: 'ox-sunk-note' },
                h('p', null, 'First impressions need a small model:'),
                h('div', { className: 'ox-row' }, h('code', { className: 'ox-code' }, 'hermes optic setup'), h(Btn, { small: true, onClick: () => s.copy('hermes optic setup', 'setup command') }, 'Copy'))
              ),
          h(Check, { checked: s.runHostLlm, onChange: s.setRunHostLlm, label: 'Let Hermes polish the wording' })
        ]
      case 'review': {
        const accounts = s.linkRows.filter(r => r.kind === 'account').map(r => `${r.site} ${r.value}`)
        const sites = s.linkRows.filter(r => r.kind === 'website').map(r => r.value)
        const emails = s.linkRows.filter(r => r.kind === 'email').map(r => r.value)
        const rows = [
          ['Reader', `${lens.label} — ${lens.who}`],
          ['Goal', s.goal.trim() || 'Not set'],
          ['Accounts', accounts.length ? accounts.join(', ') : 'None'],
          ['Websites', sites.length ? sites.join(', ') : 'None'],
          ['Email', emails.length ? `${plural(emails.length, 'address', 'addresses')}${s.checkBreaches ? ' + breach lists' : ''}` : 'None'],
          ['Folders', plural(s.roots.length, 'folder')],
          ['Public check', s.runExternal ? 'Yes' : 'No'],
          ['Context', (REGIONS.find(r => r[0] === s.region) || REGIONS[0])[1]],
          ['Wording', s.runHostLlm ? 'Hermes' : 'This Mac']
        ]
        return [
          h(
            'div',
            { className: 'ox-review' },
            h('table', null, h('tbody', null, rows.map(([k, v]) => h('tr', { key: k }, h('th', { scope: 'row' }, k), h('td', null, v)))))
          ),
          s.canRun ? null : h('div', { className: 'ox-tip' }, 'Tick both boxes on Consent first.')
        ]
      }
      default:
        return []
    }
  })().filter(Boolean)

  const blockCount = blocks.length
  useEffect(() => {
    if (prefersReducedMotion()) {
      setReady(true)
      return undefined
    }
    setReady(false)
    const t = setTimeout(() => setReady(true), 220 + blockCount * 160)
    return () => clearTimeout(t)
  }, [step, runState])

  useEffect(() => {
    if (pageRef.current) pageRef.current.focus({ preventScroll: true })
  }, [step, runState])

  const gate = page ? (page.id === 'consent' ? s.age18 && s.firstParty : page.id === 'reader' ? s.lensPicked : true) : false
  const canNext = ready && gate
  const backDisabled = step === 0 || (isRun && runState !== 'failed')
  const cancelDisabled = isRun && (runState === 'running' || runState === 'done')
  const onBack = () => s.setStep(isRun ? RUN_STEP - 1 : Math.max(0, step - 1))
  let primary
  if (isRun) {
    primary = { label: 'Finish', disabled: runState !== 'done', onClick: s.onFinish }
  } else if (page.id === 'review') {
    primary = { label: 'Run my first check', disabled: !canNext || !s.canRun, onClick: s.onRun }
  } else {
    primary = { label: h('span', null, h('u', null, 'N'), 'ext >'), name: 'Next', keys: 'Alt+N', disabled: !canNext, onClick: () => s.setStep(step + 1) }
  }

  const title = isRun
    ? runState === 'done'
      ? 'Optic Setup is complete'
      : runState === 'failed'
        ? 'Setup needs another try'
        : 'Checking your footprint'
    : page.title
  const glyph = isRun ? (runState === 'done' ? 'check' : runState === 'failed' ? 'cross' : 'hourglass') : page.glyph

  keyRef.current = onKeyDown
  function onKeyDown(e) {
    const tag = (e.target && e.target.tagName) || ''
    if (e.key === 'Escape' && !cancelDisabled) {
      e.preventDefault()
      s.onCancel()
    } else if (e.key === 'Enter' && tag !== 'BUTTON' && tag !== 'TEXTAREA' && tag !== 'A' && !primary.disabled) {
      e.preventDefault()
      primary.onClick()
    } else if (e.altKey && e.code === 'KeyN' && !primary.disabled && !isRun && page.id !== 'review') {
      e.preventDefault()
      primary.onClick()
    } else if (e.altKey && e.code === 'KeyB' && !backDisabled) {
      e.preventDefault()
      onBack()
    }
  }

  return h(
    'div',
    { className: 'ox-setup' },
    h('div', { className: 'ox-setup-brand', 'aria-hidden': true }, 'Optic Setup'),
    h(
      'div',
      { className: 'ox-setup-stage' },
      h(
        'div',
        { className: 'ox-dialog ox-wizard', role: 'dialog', 'aria-labelledby': 'ox-wiz-title', onKeyDown },
        h(TitleBar, { title: 'Optic Setup', onClose: cancelDisabled ? undefined : s.onCancel }),
        h(
          'div',
          { className: 'ox-wizard-main' },
          h(
            'div',
            { className: 'ox-wizard-art', 'aria-hidden': true },
            h(Crt, { size: 96, glyph }),
            h(
              'ol',
              { className: 'ox-wizard-steps' },
              SETUP_STEPS.map((st, i) =>
                h(
                  'li',
                  { key: st.id, className: i < step ? 'is-done' : i === step ? 'is-current' : '' },
                  h('span', null, i < step ? '✓' : i === step ? '►' : ''),
                  h('span', null, st.nav)
                )
              )
            )
          ),
          h(
            'div',
            { key: `page-${step}-${runState}`, className: 'ox-wizard-page', ref: pageRef, tabIndex: -1 },
            h('h2', { id: 'ox-wiz-title', className: 'ox-wizard-title' }, title),
            ...blocks.map((b, i) => h('div', { key: `b${i}`, className: 'ox-reveal', style: { animationDelay: `${90 + i * 160}ms` } }, b))
          )
        ),
        h('div', { className: 'ox-sep' }),
        h(
          'div',
          { className: 'ox-wizard-nav' },
          h(
            'span',
            { className: 'ox-dim', 'aria-live': 'polite' },
            isRun ? (runState === 'running' ? `Checking… ${Math.round(Number(s.progress) || 0)}%` : '') : `Step ${step + 1} of ${SETUP_STEPS.length}`
          ),
          h('span', { className: 'ox-grow' }),
          h(Btn, { onClick: onBack, disabled: backDisabled, label: 'Back', keys: 'Alt+B' }, h('span', null, '< ', h('u', null, 'B'), 'ack')),
          h(Btn, { primary: true, disabled: primary.disabled, onClick: primary.onClick, label: primary.name, keys: primary.keys }, primary.label),
          h(Btn, { className: 'ox-gap-left', onClick: s.onCancel, disabled: cancelDisabled }, 'Cancel')
        )
      )
    )
  )
}

/* ── Main window ──────────────────────────────────────────────────────── */
function OpticApp({ ctx }) {
  const qc = useQueryClient()
  const rest = ctx && typeof ctx.rest === 'function' ? ctx.rest : null
  const [setupRec] = useState(() => loadSetup())

  const [activeLensId, setActiveLensId] = useState(LENS_BY_ID[setupRec.lens] ? setupRec.lens : 'career')
  const [subView, setSubView] = useState('readout') // 'readout' | 'simulator' | 'map' | 'privacy'
  const [region, setRegion] = useState(REGION_IDS.includes(setupRec.region) ? setupRec.region : 'global')
  const [regionTouched, setRegionTouched] = useState(REGION_IDS.includes(setupRec.region))
  const [age18, setAge18] = useState(setupRec.consented === true)
  const [firstParty, setFirstParty] = useState(setupRec.consented === true)
  const [runExternal, setRunExternal] = useState(setupRec.runExternal !== false)
  const [runHostLlm, setRunHostLlm] = useState(setupRec.runHostLlm === true)

  const [extraEmails, setExtraEmails] = useState([]) // this session only; never saved
  const [checkBreaches, setCheckBreaches] = useState(false)
  const [answered, setAnswered] = useState({})
  const [showResolved, setShowResolved] = useState(false)
  const [selectedFixId, setSelectedFixId] = useState(null)

  const [simSignalByLens, setSimSignalByLens] = useState({})
  const [simDraftByLens, setSimDraftByLens] = useState({})
  const [simRunning, setSimRunning] = useState(false)
  const [simResultByLens, setSimResultByLens] = useState({})

  const [activeJobId, setActiveJobId] = useState(null)
  const [jobState, setJobState] = useState(null)
  const [jobError, setJobError] = useState('')
  const [pollIssue, setPollIssue] = useState('')
  const [notice, setNotice] = useState('')
  const [errorMsg, setErrorMsg] = useState('')
  const [dialog, setDialog] = useState(null) // 'wipe' | 'about' | 'quitSetup'

  const [wizOpen, setWizOpen] = useState(false)
  const [wizStep, setWizStep] = useState(0)
  const [lensPicked, setLensPicked] = useState(Boolean(setupRec.done))
  const [setupGoal, setSetupGoal] = useState('')
  const [wizStarted, setWizStarted] = useState(false)
  const [wizError, setWizError] = useState('')
  const autoOpened = useRef(false)

  const overviewQuery = useQuery({
    queryKey: OVERVIEW_KEY,
    queryFn: async () => (rest ? rest('/overview') : { scope: null, reports: [], jobs: [] }),
    retry: 1,
    staleTime: 10000
  })

  const scope = overviewQuery.data?.scope || null
  const savedProfile = overviewQuery.data?.profile || null
  const resolutions = overviewQuery.data?.resolutions || {}
  const driftByLens = overviewQuery.data?.driftByLens || {}
  const savedReports = overviewQuery.data?.reports || []
  const steering = overviewQuery.data?.steering || null
  const latestSavedJob = overviewQuery.data?.latestJob || null
  const effectiveJob = jobState || latestSavedJob || null

  // First visit: open Setup when nothing has been checked yet. People who already
  // ran checks before Setup existed keep their consent and are not interrupted.
  useEffect(() => {
    if (autoOpened.current || !overviewQuery.isSuccess) return
    autoOpened.current = true
    const hasReports = (overviewQuery.data?.reports || []).length > 0
    if (hasReports) {
      if (setupRec.consented === undefined) {
        setAge18(true)
        setFirstParty(true)
      }
      return
    }
    if (!setupRec.done) {
      setWizStep(Math.min(Number(setupRec.step) || 0, RUN_STEP - 1))
      setWizOpen(true)
    }
  }, [overviewQuery.isSuccess])

  useEffect(() => {
    if (regionTouched) return
    const savedRegion = latestSavedJob?.region
    if (REGION_IDS.includes(savedRegion)) setRegion(savedRegion)
  }, [latestSavedJob?.region, regionTouched])

  useEffect(() => {
    if (!activeJobId || !rest) return undefined
    let cancelled = false
    const timer = setInterval(async () => {
      try {
        const res = await rest(`/jobs/${encodeURIComponent(activeJobId)}`)
        if (cancelled || !res?.job) return
        setPollIssue('')
        setJobState(res.job)
        if (res.job.status === 'completed' || res.job.status === 'failed') {
          clearInterval(timer)
          setActiveJobId(null)
          await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
          if (res.job.status === 'completed') {
            setJobError('')
            setNotice('Your readout is ready.')
            setSubView('readout')
          } else {
            setJobError(res.job.error || 'The check did not finish.')
          }
        }
      } catch (e) {
        if (!cancelled) setPollIssue(`Lost contact with Optic: ${e?.message || String(e)}`)
      }
    }, 1000)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [activeJobId, rest, qc])

  useEffect(() => {
    if (!notice) return undefined
    const t = setTimeout(() => setNotice(''), 4200)
    return () => clearTimeout(t)
  }, [notice])

  const latestByLens = {}
  for (const r of savedReports) {
    if (
      !latestByLens[r.lens] ||
      (latestByLens[r.lens].phase === 'local' && r.phase === 'final' && r.localScanId === latestByLens[r.lens].scanId)
    ) {
      latestByLens[r.lens] = r
    }
  }
  const jobReportsByLens = effectiveJob?.reportsByLens || {}
  const jobMarkdownByLens = effectiveJob?.markdownByLens || {}
  const activeLensMeta = LENS_BY_ID[activeLensId] || LENS_TABS[0]
  const activeSavedSummary = latestByLens[activeLensId] || null
  const activeScanId =
    (jobReportsByLens[activeLensId] && jobReportsByLens[activeLensId].scanId) || (activeSavedSummary && activeSavedSummary.scanId) || null

  const reportDetailQuery = useQuery({
    queryKey: ['plugin-optic', 'report', activeScanId],
    enabled: Boolean(activeScanId && rest && (!jobReportsByLens[activeLensId] || !jobMarkdownByLens[activeLensId])),
    queryFn: async () => rest(`/reports/${encodeURIComponent(activeScanId)}`),
    retry: 1
  })

  const currentReport = jobReportsByLens[activeLensId] || reportDetailQuery.data?.report || null
  const isRunning = Boolean(activeJobId) || jobState?.status === 'running'
  const purgeReceipt = effectiveJob?.purgeReceipt || null
  const coverage = effectiveJob?.coverage || null
  const progress = Math.max(4, Number(jobState?.progress) || 6)

  const savedProfileCandidates = (savedProfile?.accounts || [])
    .filter(a => a.status === 'candidate')
    .map(a => ({ platform: a.platform, target: `@${a.handle}`, url: a.url || '', reason: a.reason || '' }))
  const rawPossibleProfiles =
    (currentReport?.readout?.possibleProfiles && currentReport.readout.possibleProfiles.length
      ? currentReport.readout.possibleProfiles
      : effectiveJob?.possibleProfiles) || []
  const seenPossible = new Set()
  const possibleProfiles = [...rawPossibleProfiles, ...savedProfileCandidates].filter(p => {
    const k = `${String(p.platform || '').toLowerCase()}:${String(p.target || '').replace(/^@/, '').toLowerCase()}`
    if (!k || seenPossible.has(k)) return false
    seenPossible.add(k)
    return true
  })

  const savedConfirmedHandles = (savedProfile?.accounts || [])
    .filter(a => a.status === 'confirmed')
    .map(a => ({ platform: a.platform, handle: a.handle, url: a.url, source: a.source === 'you' ? 'You' : a.source || '' }))
  const savedWebsites = (savedProfile?.websites || []).map(w => w.url).filter(Boolean)
  const publicFootprint = effectiveJob?.publicFootprint ||
    currentReport?.publicFootprint || {
      handles: savedConfirmedHandles.length ? savedConfirmedHandles : scope?.identity?.handles || [],
      websites: savedWebsites.length ? savedWebsites : scope?.identity?.websites || [],
      links: []
    }
  const detectedHandles = publicFootprint.handles || []
  const detectedWebsites = publicFootprint.websites || []
  const extraScopeSet = new Set(scope?.extraRoots || [])
  const roots = scope?.allowedRoots || []

  const rejectedKeys = new Set(
    (savedProfile?.accounts || []).filter(a => a.status === 'rejected').map(a => `${String(a.platform || '').toLowerCase()}:${String(a.handle || '').toLowerCase()}`)
  )
  const foundAccounts = (() => {
    const seen = new Set()
    const out = []
    for (const a of [...savedConfirmedHandles, ...(scope?.identity?.handles || [])]) {
      const k = `${String(a.platform || '').toLowerCase()}:${String(a.handle || '').toLowerCase()}`
      if (!a.handle || seen.has(k) || rejectedKeys.has(k)) continue
      seen.add(k)
      out.push({ platform: a.platform, handle: a.handle, source: a.source || '' })
    }
    return out
  })()

  const savedWebsiteEntries = (savedProfile?.websites || []).filter(w => w && w.url)
  const linkRows = [
    ...foundAccounts.map(a => ({
      key: `a:${a.platform}:${a.handle}`,
      kind: 'account',
      platform: a.platform,
      handle: a.handle,
      site: SITE_LABELS[a.platform] || a.platform,
      value: `@${a.handle}`,
      from: sourceLabel(a.source),
      removable: true
    })),
    ...savedWebsiteEntries.map(w => ({ key: `w:${w.url}`, kind: 'website', site: 'Website', value: w.url, from: sourceLabel(w.source), removable: true })),
    ...(scope?.identity?.websites || [])
      .filter(url => typeof url === 'string' && !savedWebsiteEntries.some(w => w.url === url))
      .map(url => ({ key: `w:${url}`, kind: 'website', site: 'Website', value: url, from: 'Your files', removable: false })),
    ...extraEmails.map(e => ({ key: `e:${e}`, kind: 'email', site: 'Email', value: e, from: 'This session', removable: true }))
  ]
  const folderStart = (roots.find(r => /documents/i.test(String(r.label || ''))) || {}).path || ''

  const activeAudienceRead =
    (effectiveJob?.steeredPerspectives?.perspectives && effectiveJob.steeredPerspectives.perspectives[activeLensId]) ||
    currentReport?.steeredPerspectives?.perspective ||
    (currentReport?.steeredPerspectives?.perspectives && currentReport.steeredPerspectives.perspectives[activeLensId]) ||
    currentReport?.readout?.audienceRead ||
    null

  async function startAudit(extraSignals) {
    if (!rest) return 'Optic backend is unavailable. Restart Hermes Desktop and try again.'
    if (!age18 || !firstParty) return 'Please confirm that you are 18+ and checking only yourself.'
    setJobError('')
    setPollIssue('')
    try {
      const res = await rest('/jobs/auto', {
        method: 'POST',
        body: {
          region,
          age_18_affirmed: age18,
          first_party_consent: firstParty,
          emails: extraEmails.length ? extraEmails : undefined,
          check_breaches: Boolean(checkBreaches && extraEmails.length),
          external: runExternal,
          probe_public_urls: runExternal,
          signal_overrides: cleanSignals({ ...simSignalByLens, ...(extraSignals || {}) }),
          use_llm: runHostLlm,
          use_steering: true
        }
      })
      if (res?.job?.jobId) {
        setJobState(res.job)
        setActiveJobId(res.job.jobId)
        return ''
      }
      return 'Optic did not start the check.'
    } catch (e) {
      return e?.message || String(e)
    }
  }

  async function handleStartAudit() {
    const err = await startAudit()
    if (err) setErrorMsg(err)
  }

  async function addScopePaths(paths) {
    const added = []
    const failed = []
    if (!rest) return { added, failed: ['Optic backend is unavailable. Restart Hermes Desktop and try again.'] }
    for (const p of paths) {
      try {
        await rest('/scope', { method: 'POST', body: { action: 'add', path: p } })
        added.push(p)
      } catch (e) {
        failed.push(errText(e).replace(/(?:\/private)?\/(?:Users|home)\/[^/\s]+(?=\/)/g, '~'))
      }
    }
    if (added.length) await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
    return { added, failed }
  }

  async function removeScopePath(path) {
    if (!rest) return 'Optic backend is unavailable.'
    try {
      await rest('/scope', { method: 'POST', body: { action: 'remove', path } })
      await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
      return ''
    } catch (e) {
      return errText(e)
    }
  }

  /* Accounts and websites are saved to your Optic profile; emails stay in this session only. */
  async function addLinks({ accounts = [], websites = [], emails = [] }) {
    const added = []
    const failed = []
    if ((accounts.length || websites.length) && !rest) return { added, failed: ['Optic backend is unavailable. Restart Hermes Desktop and try again.'] }
    for (const a of accounts) {
      const name = `${SITE_LABELS[a.platform] || a.platform} @${a.handle}`
      try {
        await rest('/profile', { method: 'POST', body: { action: 'add', platform: a.platform, handle: a.handle } })
        added.push(name)
      } catch (e) {
        failed.push(`${name}: ${errText(e)}`)
      }
    }
    for (const url of websites) {
      try {
        await rest('/profile', { method: 'POST', body: { action: 'add_website', url } })
        added.push(url.replace(/^https?:\/\//, ''))
      } catch (e) {
        failed.push(`${url}: ${errText(e)}`)
      }
    }
    const newEmails = emails.filter(e => !extraEmails.includes(e))
    if (newEmails.length) {
      setExtraEmails(prev => [...prev, ...newEmails.filter(e => !prev.includes(e))])
      added.push(...newEmails)
    }
    if (accounts.length || websites.length) await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
    return { added, failed }
  }

  async function removeLink(row) {
    if (row.kind === 'email') {
      setExtraEmails(prev => prev.filter(e => e !== row.value))
      return ''
    }
    if (!rest) return 'Optic backend is unavailable.'
    try {
      if (row.kind === 'account') await rest('/profile', { method: 'POST', body: { action: 'reject', platform: row.platform, handle: row.handle } })
      else await rest('/profile', { method: 'POST', body: { action: 'remove_website', url: row.value } })
      await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
      return ''
    } catch (e) {
      return errText(e)
    }
  }

  async function addFoldersFromMenu() {
    setSubView('privacy')
    if (!canPickFolders()) {
      setTimeout(() => {
        const el = document.getElementById('ox-p-folder-path')
        if (el) el.focus()
      }, 0)
      return
    }
    try {
      const picked = await pickFolders(folderStart)
      if (!picked.length) return
      const res = await addScopePaths(picked)
      if (res.failed.length) setErrorMsg(res.failed.join(' '))
      else setNotice(res.added.length === 1 ? `Added ${baseName(res.added[0])}.` : `Added ${res.added.length} folders.`)
    } catch (e) {
      setErrorMsg(errText(e))
    }
  }

  async function installModelWithHermes() {
    try {
      await dispatchHermesSession(
        'Optic · Install first impressions',
        'Please run `hermes optic setup` in a terminal on this machine. It installs the small on-device model Optic uses to write first impressions (a one-time download). Tell me when it has finished.'
      )
    } catch (e) {
      setErrorMsg(errText(e))
    }
  }

  async function handleSetResolution(item, status) {
    if (!rest) return
    const fkey = findingKeyFor(item)
    if (!fkey) return
    try {
      await rest('/resolutions', {
        method: 'POST',
        body: { finding_key: fkey, status, title: item?.title || item?.excerpt || '' }
      })
      await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
      setNotice(status === 'fixed' ? 'Marked done.' : status === 'ignored' ? 'Dismissed.' : 'Moved back to your list.')
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    }
  }

  async function handleRunSimulation() {
    if (!rest || !currentReport || simRunning) return
    setSimRunning(true)
    const draftSignal =
      simSignalByLens[activeLensId] !== undefined ? simSignalByLens[activeLensId] : currentReport.intendedSignal || ''
    const draftText = simDraftByLens[activeLensId] || ''
    const resolvedKeys = Object.values(resolutions)
      .filter(r => r && (r.status === 'fixed' || r.status === 'ignored'))
      .flatMap(r => [r.key, r.title].filter(Boolean))
    try {
      const res = await rest('/simulate', {
        method: 'POST',
        body: {
          lens: activeLensId,
          region,
          base_scan_id: currentReport.scanId,
          intended_signal: draftSignal,
          draft_text: draftText,
          resolved_keys: resolvedKeys,
          use_steering: true
        }
      })
      if (res?.simulatedReport) setSimResultByLens(prev => ({ ...prev, [activeLensId]: { ...res, forDraft: draftText, forGoal: draftSignal } }))
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    } finally {
      setSimRunning(false)
    }
  }

  function dispatch(title, prompt) {
    dispatchHermesSession(title, prompt).catch(e => setErrorMsg(e?.message || String(e)))
  }

  function handleDispatchFindingToHermes(item, sourcePlatform) {
    const title = item?.title || item?.excerpt || 'Footprint item'
    const detail = item?.why || item?.fix || item?.rationale || item?.inferenceNote || ''
    const toolLens = activeLensId === 'shadow' ? 'privacy' : activeLensId
    dispatch(
      `Optic · ${String(title).slice(0, 48)}`,
      `Help me fix this item from my Optic check (lens=${toolLens}${sourcePlatform ? `, source=${sourcePlatform}` : ''}):\n\n` +
        `What showed up: ${title}\n` +
        (detail ? `Context: ${detail}\n\n` : '\n') +
        `Check any relevant local files or draft the exact wording I should paste, and walk me through it simply.`
    )
  }

  async function answerProfile(platform, target, mine) {
    if (!rest) return
    const handle = String(target || '').replace(/^@/, '')
    const key = `${platform}:${handle}`.toLowerCase()
    try {
      await rest('/profile', { method: 'POST', body: { action: mine ? 'confirm' : 'reject', platform, handle } })
      setAnswered(prev => ({ ...prev, [key]: mine ? 'yes' : 'no' }))
      await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
      setNotice(mine ? `Added @${handle} (${platform}) to your accounts.` : `Noted — won't ask about @${handle} on ${platform} again.`)
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    }
  }

  async function handleWipe() {
    setDialog(null)
    if (!rest) return
    try {
      await rest('/wipe', { method: 'POST', body: {} })
      setJobState(null)
      setActiveJobId(null)
      setSimResultByLens({})
      await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
      setNotice('Saved data erased.')
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    }
  }

  async function copyToClipboard(text, label) {
    try {
      const d = desktopBridge()
      if (d && typeof d.writeClipboard === 'function') await d.writeClipboard(String(text))
      else await navigator.clipboard.writeText(text)
      setNotice(`Copied ${label}.`)
    } catch {
      setErrorMsg(`Could not copy ${label}.`)
    }
  }

  function chooseLens(id) {
    setActiveLensId(id)
    saveSetup({ lens: id })
  }
  function chooseRegion(id) {
    setRegionTouched(true)
    setRegion(id)
    saveSetup({ region: id })
  }
  function toggleExternal(v) {
    setRunExternal(v)
    saveSetup({ runExternal: v })
  }
  function toggleHostLlm(v) {
    setRunHostLlm(v)
    saveSetup({ runHostLlm: v })
  }
  function setConsent(which, v) {
    const a = which === 'age' ? v : age18
    const f = which === 'self' ? v : firstParty
    if (which === 'age') setAge18(v)
    else setFirstParty(v)
    saveSetup({ consented: Boolean(a && f) })
  }

  function openSetup() {
    const rec = loadSetup()
    setWizError('')
    setWizStarted(false)
    setWizStep(rec.done ? 0 : Math.min(Number(rec.step) || 0, RUN_STEP - 1))
    setWizOpen(true)
  }
  function goSetupStep(n) {
    setWizStep(n)
    if (n < RUN_STEP) saveSetup({ step: n })
  }
  async function runFromSetup() {
    setWizError('')
    setWizStarted(true)
    setWizStep(RUN_STEP)
    saveSetup({ consented: true, lens: activeLensId, region, runExternal, runHostLlm, step: RUN_STEP - 1 })
    const goal = setupGoal.trim()
    if (goal) setSimSignalByLens(prev => ({ ...prev, [activeLensId]: goal }))
    const err = await startAudit(goal ? { [activeLensId]: goal } : undefined)
    if (err) setWizError(err)
  }
  function finishSetup() {
    saveSetup({ done: true, step: 0, consented: true, lens: activeLensId, region, runExternal, runHostLlm })
    setWizOpen(false)
    setWizStarted(false)
    setSubView('readout')
  }
  function quitSetup() {
    saveSetup({ step: Math.min(wizStep, RUN_STEP - 1) })
    setDialog(null)
    setWizOpen(false)
  }

  const wizRunState = wizError
    ? 'failed'
    : !wizStarted
      ? 'idle'
      : jobState?.status === 'failed'
        ? 'failed'
        : jobState?.status === 'completed' && !activeJobId
          ? 'done'
          : 'running'

  const queryErrorText = overviewQuery.isError ? overviewQuery.error?.message || 'Check that Hermes Desktop is running.' : ''

  /* Fix list: prefer readout.fixFirst, then non-safe evidence cards. A card whose id
     shares its stem with a fix item (ev-X / fix-X) repeats that fix, so it is folded in. */
  const ro = currentReport?.readout || {}
  const stemOf = (id, prefix) => String(id || '').replace(prefix, '')
  const cardByStem = {}
  for (const card of currentReport?.evidenceCards || []) cardByStem[stemOf(card.id, /^ev-/)] = card
  const fixStems = new Set()
  const rawFixItems = []
  const seenFixTitles = new Set()
  /* Older reports can repeat an id (one git-history scan per repo used the same prefix).
     Rows are keyed and marked done by id, so make each one unique. */
  const seenFixIds = new Set()
  const uniqueId = id => {
    let out = id
    for (let n = 2; seenFixIds.has(out); n++) out = `${id}~${n}`
    seenFixIds.add(out)
    return out
  }
  for (const fx of ro.fixFirst || []) {
    const k = String(fx.title || '').trim().toLowerCase()
    if (!k || seenFixTitles.has(k)) continue
    seenFixTitles.add(k)
    const stem = stemOf(fx.id, /^fix-/)
    if (stem) fixStems.add(stem)
    rawFixItems.push({
      id: uniqueId(fx.id || k),
      title: fx.title,
      why: fx.why || '',
      how: fx.fix || '',
      platform: fx.platform || fx.where || (cardByStem[stem] && cardByStem[stem].platform) || '',
      priority: fx.priority || 'medium'
    })
  }
  /* The consistency scan reports a date or title mismatch under its own id; when a fix
     already names the same employer it is the same problem. */
  const repeatsFix = card => {
    if (!/mismatch/i.test(String(card.verdict || ''))) return false
    const subject = (String(card.excerpt || '').match(/'([^']+)'/) || [])[1] || ''
    const org = subject.split(/\s+at\s+/i).pop().trim().toLowerCase()
    return org.length > 2 && rawFixItems.some(f => String(f.title || '').toLowerCase().includes(org))
  }
  for (const card of currentReport?.evidenceCards || []) {
    if (card.verdict === 'Keep / Safe') continue
    if (fixStems.has(stemOf(card.id, /^ev-/))) continue
    if (repeatsFix(card)) continue
    const k = String(card.excerpt || '').trim().toLowerCase()
    if (!k || seenFixTitles.has(k)) continue
    seenFixTitles.add(k)
    rawFixItems.push({
      id: uniqueId(card.id || k),
      title: card.excerpt,
      why: card.inferenceNote || '',
      how: '',
      platform: card.platform || '',
      priority: card.verdict === 'Escalate to Licensed Professional' ? 'high' : 'medium'
    })
  }
  const activeFixItems = rawFixItems.filter(item => {
    const st = resolutions[findingKeyFor(item)]?.status
    return st !== 'fixed' && st !== 'ignored'
  })
  const completedFixItems = rawFixItems.filter(item => {
    const st = resolutions[findingKeyFor(item)]?.status
    return st === 'fixed' || st === 'ignored'
  })
  const selectedFix = activeFixItems.find(i => i.id === selectedFixId) || activeFixItems[0] || null
  const canRun = Boolean(rest) && age18 && firstParty && !isRunning

  /* "Copy readout as text" copies what the Readout tab shows now, without items marked done. */
  function readoutText() {
    if (!currentReport) return ''
    const out = [`# Optic readout: ${activeLensMeta.label}`, '', liveHeadline(currentReport.inferredSummary, activeFixItems, completedFixItems.length)]
    if ((ro.knownFor || []).length) out.push('', `Comes across strongest in: ${ro.knownFor.slice(0, 4).join(', ')}.`)
    if (currentReport.intendedSignal) out.push(`Goal: ${currentReport.intendedSignal}`)
    out.push('', '## What to fix first')
    if (activeFixItems.length) {
      activeFixItems.forEach((f, i) => {
        out.push(`${i + 1}. ${f.title}`)
        if (f.why) out.push(`   ${f.why}`)
        if (f.how) out.push(`   Next step: ${f.how}`)
      })
    } else out.push(completedFixItems.length ? `All ${plural(completedFixItems.length, 'item')} done.` : 'Nothing urgent.')
    const section = (title, lines) => {
      if (lines.length) out.push('', `## ${title}`, ...lines)
    }
    const reads = activeAudienceRead || {}
    section(
      activeLensMeta.readHeading,
      reads.generous || reads.skeptical
        ? [reads.generous ? `- Generous read: ${reads.generous}` : '', reads.skeptical ? `- Skeptical read: ${reads.skeptical}` : ''].filter(Boolean)
        : reads.text ? [reads.text] : []
    )
    section('Already working in your favor', (ro.working || []).map(w => `- ${w}`))
    section('Easy ways to strengthen your story', (currentReport.signalUpgrades || []).map(u => `- ${String(u.title || '').replace(/\.$/, '')}. ${u.rationale || ''}`.trim()))
    section('How someone could connect the dots', (ro.connectable || []).map(c => `- ${(c.steps || []).join(' → ')}`))
    section('Accounts for your 5-year checklist', (ro.accountsToList || []).map(a => `- ${a.platform}: ${a.handle}`))
    section(`Couldn't check`, (ro.unchecked || []).map(u => `- ${u}`))
    return out.join('\n') + '\n'
  }

  /* ── Pieces ── */
  function renderRunning() {
    return h(
      Group,
      { label: 'Checking…' },
      h('div', { className: 'ox-now' }, h('span', { className: 'ox-dim' }, 'Now: '), latestTraceLine(jobState) || 'Starting…', h('span', { className: 'ox-caret', 'aria-hidden': true }, '_')),
      h(Progress, { value: progress }),
      h(PhaseList, { phaseStates: jobState?.phaseStates, runExternal })
    )
  }

  function renderEmpty() {
    return h(
      Group,
      { label: 'No readout yet' },
      h(
        'div',
        { className: 'ox-empty' },
        h(Crt, { size: 48, glyph: 'eye' }),
        h(
          'div',
          { className: 'ox-stack' },
          h('b', null, 'Run a check to see how you come across.'),
          h(
            'div',
            { className: 'ox-row' },
            h(Btn, { primary: true, disabled: !canRun, onClick: handleStartAudit }, runExternal ? 'Run check' : 'Run offline check'),
            h(Btn, { onClick: openSetup }, 'Run Setup…')
          ),
          !age18 || !firstParty ? h('div', { className: 'ox-tip' }, 'Tick both consent boxes under Accounts & Privacy.') : null
        )
      )
    )
  }

  function renderReadout() {
    if (overviewQuery.isLoading) return h('p', { className: 'ox-dim' }, 'Loading Optic…')
    const top = [
      queryErrorText
        ? h(
            'div',
            { key: 'qerr', className: 'ox-tip ox-alert' },
            h(MsgIcon, { kind: 'error', size: 16 }),
            h('span', null, `Can’t reach the Optic backend: ${queryErrorText}`)
          )
        : null,
      isRunning ? h('div', { key: 'run' }, renderRunning()) : null,
      jobError && !isRunning
        ? h('div', { key: 'jerr', className: 'ox-tip ox-alert' }, h(MsgIcon, { kind: 'error', size: 16 }), h('span', null, `The last check didn’t finish: ${jobError}`))
        : null
    ].filter(Boolean)
    if (!currentReport) {
      return h('div', { className: 'ox-stack' }, ...top, isRunning ? null : renderEmpty())
    }

    const drift = driftByLens[activeLensId]
    const newList = (drift && drift.newFindings) || []
    const resList = (drift && drift.resolvedFindings) || []
    const reads = activeAudienceRead
    const hasReads = reads && (reads.generous || reads.skeptical || reads.text)

    const fixColumns = [
      {
        key: 'pri',
        label: 'Priority',
        width: 92,
        render: r =>
          h(
            'span',
            { className: 'ox-cell-lead' },
            h('i', { className: `ox-led ${r.item.priority === 'high' ? 'is-high' : 'is-med'}` }),
            r.item.priority === 'high' ? 'Fix first' : 'Worth a look'
          )
      },
      { key: 'title', label: 'Item', render: r => r.item.title, title: r => r.item.title },
      { key: 'where', label: 'Where', width: 118, render: r => r.item.platform || '—', title: r => r.item.platform }
    ]

    return h(
      'div',
      { className: 'ox-stack', style: { gap: 8 } },
      ...top,
      newList.length || resList.length
        ? h(
            'div',
            { className: 'ox-tip' },
            h('b', null, 'Since your last check: '),
            [resList.length ? `✓ ${plural(resList.length, 'item')} resolved` : '', newList.length ? `${plural(newList.length, 'new item')} spotted` : '']
              .filter(Boolean)
              .join(' · ')
          )
        : null,
      h(
        'div',
        { className: 'ox-cols' },
        h(
          'div',
          { className: 'ox-col' },
          h(
            Group,
            { label: `Summary — ${activeLensMeta.who}` },
            h(
              'div',
              { className: 'ox-meta' },
              h('span', { className: 'ox-chip' }, currentReport.phase === 'local' ? 'Offline only' : 'Offline + public web'),
              ro.knownFor && ro.knownFor.length ? h('span', { className: 'ox-dim' }, `Comes across strongest in: ${ro.knownFor.slice(0, 4).join(', ')}`) : null
            ),
            h('p', { className: 'ox-headline' }, liveHeadline(currentReport.inferredSummary, activeFixItems, completedFixItems.length)),
            h(
              'div',
              { className: 'ox-goal' },
              h('span', { className: 'ox-dim' }, 'Your goal:'),
              h('span', null, currentReport.intendedSignal || '—'),
              h(Btn, { small: true, onClick: () => setSubView('simulator') }, 'Change…')
            )
          ),
          h(
            Group,
            {
              label: activeFixItems.length ? `What to fix first (${activeFixItems.length})` : 'What to fix first',
              right: completedFixItems.length
                ? h(Btn, { small: true, onClick: () => setShowResolved(v => !v) }, showResolved ? 'Hide completed' : `Completed (${completedFixItems.length})`)
                : null
            },
            activeFixItems.length === 0
              ? h(
                  'div',
                  { className: 'ox-tip' },
                  completedFixItems.length
                    ? `All ${plural(completedFixItems.length, 'item')} done.`
                    : 'Nothing urgent.'
                )
              : null,
            activeFixItems.length > 0
              ? h(ListView, {
                  label: 'Things to fix',
                  maxHeight: 168,
                  columns: fixColumns,
                  rows: activeFixItems.map(item => ({ key: item.id, item })),
                  selectedKey: selectedFix ? selectedFix.id : null,
                  onSelect: setSelectedFixId
                })
              : null,
            selectedFix
              ? h(
                  'div',
                  { className: 'ox-details', 'aria-live': 'polite' },
                  h('div', { className: 'ox-details-title' }, selectedFix.title),
                  selectedFix.why ? h('p', null, selectedFix.why) : null,
                  selectedFix.how ? h('p', null, h('b', null, 'Next step: '), selectedFix.how) : null,
                  h(
                    'div',
                    { className: 'ox-row' },
                    h(Btn, { small: true, primary: true, onClick: () => handleDispatchFindingToHermes(selectedFix, selectedFix.platform) }, 'Fix with Hermes'),
                    h(Btn, { small: true, onClick: () => handleSetResolution(selectedFix, 'fixed') }, '✓ Mark done'),
                    h(Btn, { small: true, onClick: () => handleSetResolution(selectedFix, 'ignored') }, 'Dismiss')
                  )
                )
              : null,
            showResolved && completedFixItems.length > 0
              ? h(ListView, {
                  label: 'Completed or dismissed',
                  maxHeight: 120,
                  columns: [
                    { key: 'title', label: 'Completed or dismissed', render: r => r.item.title, title: r => r.item.title },
                    { key: 'act', label: '', width: 62, render: r => h(Btn, { small: true, onClick: () => handleSetResolution(r.item, 'open') }, 'Undo') }
                  ],
                  rows: completedFixItems.map(item => ({ key: item.id, item }))
                })
              : null
          ),
          h(
            'div',
            { className: 'ox-row' },
            h(Btn, { primary: true, onClick: () => openRepairChatInHermes(currentReport, activeFixItems, completedFixItems).catch(e => setErrorMsg(e?.message || String(e))) }, 'Work through fixes in Hermes Chat'),
            h(Btn, { onClick: () => copyToClipboard(readoutText(), 'readout') }, 'Copy readout as text')
          )
        ),
        h(
          'div',
          { className: 'ox-col' },
          h(
            Group,
            { label: activeLensMeta.readHeading },
            hasReads && (reads.generous || reads.skeptical)
              ? h(
                  'div',
                  { className: 'ox-reads' },
                  reads.generous
                    ? h('div', { className: 'ox-read' }, h('div', { className: 'ox-read-h' }, h('i', { className: 'ox-led is-good' }), 'On a generous read'), h('p', null, reads.generous))
                    : null,
                  reads.skeptical
                    ? h('div', { className: 'ox-read' }, h('div', { className: 'ox-read-h' }, h('i', { className: 'ox-led is-med' }), 'On a rushed or skeptical read'), h('p', null, reads.skeptical))
                    : null
                )
              : hasReads
                ? h('div', { className: 'ox-read' }, h('p', null, reads.text))
                : steering && !steering.available
                  ? h(
                      'div',
                      { className: 'ox-stack' },
                      h('p', { className: 'ox-dim' }, 'First impressions need a small model.'),
                      h(
                        'div',
                        { className: 'ox-row' },
                        h(Btn, { small: true, onClick: installModelWithHermes }, 'Install with Hermes…'),
                        h(Btn, { small: true, onClick: () => copyToClipboard('hermes optic setup', 'setup command') }, 'Copy command')
                      )
                    )
                  : h('p', { className: 'ox-dim' }, 'No first impressions yet. Run a check.')
          ),
          possibleProfiles.length > 0
            ? h(
                Group,
                { label: 'Are any of these accounts yours?' },
                h(ListView, {
                  label: 'Possible accounts',
                  maxHeight: 140,
                  columns: [
                    {
                      key: 'acct',
                      label: 'Account',
                      render: r =>
                        h(
                          'span',
                          null,
                          `${r.p.platform} ${r.p.target}`,
                          r.p.url ? ' ' : null,
                          r.p.url ? h('a', { href: r.p.url, target: '_blank', rel: 'noopener noreferrer', className: 'ox-link' }, 'view ↗') : null
                        )
                    },
                    {
                      key: 'act',
                      label: '',
                      width: 132,
                      render: r =>
                        r.ans
                          ? h('span', { className: 'ox-dim' }, r.ans === 'yes' ? 'Confirmed yours' : 'Skipped')
                          : h(
                              'span',
                              { className: 'ox-row', style: { flexWrap: 'nowrap' } },
                              h(Btn, { small: true, onClick: () => answerProfile(r.p.platform, r.p.target, true) }, 'Yes, mine'),
                              h(Btn, { small: true, onClick: () => answerProfile(r.p.platform, r.p.target, false) }, 'Not me')
                            )
                    }
                  ],
                  rows: possibleProfiles.slice(0, 8).map((p, idx) => {
                    const key = `${p.platform}:${String(p.target || '').replace(/^@/, '')}`.toLowerCase()
                    return { key: `${key}-${idx}`, p, ans: answered[key] }
                  })
                })
              )
            : null,
          (ro.working || []).length > 0
            ? h(
                Group,
                { label: 'Already working in your favor' },
                h(
                  'ul',
                  { className: 'ox-list-items' },
                  ro.working.map((w, i) => h('li', { key: i }, h('span', { 'aria-hidden': true }, '✓'), h('span', null, w)))
                )
              )
            : null,
          (currentReport.signalUpgrades || []).length > 0
            ? h(
                Group,
                { label: 'Easy ways to strengthen your story' },
                ...(currentReport.signalUpgrades || []).map(item =>
                  h(
                    'div',
                    { key: item.id, className: 'ox-stack', style: { gap: 3 } },
                    h('b', null, item.title),
                    h('p', { className: 'ox-dim' }, item.rationale),
                    item.suggestedRewrite
                      ? h(
                          'div',
                          { className: 'ox-sunk-note' },
                          h('p', null, item.suggestedRewrite),
                          h('div', null, h(Btn, { small: true, onClick: () => copyToClipboard(item.suggestedRewrite, 'draft wording') }, 'Copy wording'))
                        )
                      : null
                  )
                )
              )
            : null,
          (ro.connectable || []).length > 0
            ? h(
                Group,
                { label: 'How someone could connect the dots' },
                ...(ro.connectable || []).map((c, i) => h('div', { key: i, className: 'ox-chain' }, (c.steps || []).join('  →  ')))
              )
            : null,
          (ro.accountsToList || []).length > 0
            ? h(
                Group,
                {
                  label: 'Accounts for your 5-year checklist',
                  right: h(
                    Btn,
                    { small: true, onClick: () => copyToClipboard(ro.accountsToList.map(a => `${a.platform}: ${a.handle}`).join('\n'), 'account list') },
                    'Copy list'
                  )
                },
                h('div', { className: 'ox-row' }, ro.accountsToList.map((a, i) => h('span', { key: i, className: 'ox-chip' }, `${a.platform}: ${a.handle}`))),
                h(
                  'p',
                  { className: 'ox-dim' },
                  'DS-160 asks for every handle you used in the last 5 years. Check this list is complete.'
                )
              )
            : null,
          ro.remediation
            ? h(RemediationPanel, { remediation: ro.remediation, lens: activeLensId, onDispatchPrompt: dispatch })
            : null
        )
      )
    )
  }

  function renderSimulator() {
    if (!currentReport) return h('div', { className: 'ox-stack' }, renderEmpty())
    const simVal = simSignalByLens[activeLensId] !== undefined ? simSignalByLens[activeLensId] : currentReport.intendedSignal || ''
    const draftVal = simDraftByLens[activeLensId] || ''
    const simRes = simResultByLens[activeLensId] || null
    const check = simRes?.draftCheck || null
    const modelRead = simRes?.audienceRead && (simRes.audienceRead.generous || simRes.audienceRead.skeptical) ? simRes.audienceRead : null
    const reads = modelRead || check?.reads || null
    const stale = Boolean(simRes) && (simRes.forDraft !== draftVal || simRes.forGoal !== simVal)
    const flagged = (check?.checks || []).filter(c => c.level === 'bad' || c.level === 'warn').map(c => `- ${c.text}`)
    const toolLens = activeLensId === 'shadow' ? 'privacy' : activeLensId
    const polishPrompt = [
      `Help me rewrite this draft so it reads well to ${LENS_BY_ID[activeLensId]?.who?.toLowerCase() || 'readers'} and matches my real work.`,
      `Goal: ${simVal || '(not set)'}`,
      `Draft:\n${draftVal}`,
      flagged.length ? `Optic flagged:\n${flagged.join('\n')}` : '',
      `Check what my files back up with optic_report(lens="${toolLens}"), then give me a headline under 160 characters and a short bio.`
    ]
      .filter(Boolean)
      .join('\n\n')
    const LED = { good: 'is-good', warn: 'is-med', bad: 'is-high' }
    return h(
      'div',
      { className: 'ox-stack', style: { gap: 8 } },
      h(
        Group,
        { label: 'What-If Signal Simulator' },
        h('p', { className: 'ox-dim' }, 'Try a headline or bio before you post it.'),
        h(
          'div',
          null,
          h('label', { className: 'ox-label', htmlFor: 'ox-sim-goal' }, 'How do you want to come across?'),
          h('input', {
            id: 'ox-sim-goal',
            className: 'ox-input',
            value: simVal,
            onChange: e => setSimSignalByLens(prev => ({ ...prev, [activeLensId]: e.target.value })),
            placeholder: activeLensMeta.goalHint
          })
        ),
        h(
          'div',
          null,
          h('label', { className: 'ox-label', htmlFor: 'ox-sim-draft' }, 'Draft:'),
          h('textarea', {
            id: 'ox-sim-draft',
            className: 'ox-textarea',
            rows: 4,
            value: draftVal,
            onChange: e => setSimDraftByLens(prev => ({ ...prev, [activeLensId]: e.target.value })),
            onKeyDown: e => {
              if (e.key === 'Enter' && (e.metaKey || e.ctrlKey) && draftVal.trim()) handleRunSimulation()
            },
            placeholder: 'Paste a headline, bio or summary…'
          })
        ),
        h(
          'div',
          { className: 'ox-row' },
          h(Btn, { primary: true, disabled: simRunning || !draftVal.trim(), onClick: handleRunSimulation, keys: 'Meta+Enter' }, simRunning ? 'Checking…' : 'Check draft'),
          draftVal.trim() ? h(Btn, { onClick: () => dispatch(`Optic · Polish ${activeLensMeta.label} draft`, polishPrompt) }, 'Polish with Hermes') : null
        )
      ),
      check
        ? h(
            Group,
            { label: stale ? 'Result (edited since — check again)' : 'Result' },
            h('p', { className: 'ox-headline' }, check.headline),
            reads && (reads.generous || reads.skeptical)
              ? h(
                  'div',
                  { className: 'ox-reads' },
                  reads.generous
                    ? h('div', { className: 'ox-read' }, h('div', { className: 'ox-read-h' }, h('i', { className: 'ox-led is-good' }), 'Generous read'), h('p', null, reads.generous))
                    : null,
                  reads.skeptical
                    ? h('div', { className: 'ox-read' }, h('div', { className: 'ox-read-h' }, h('i', { className: 'ox-led is-med' }), 'Skeptical read'), h('p', null, reads.skeptical))
                    : null
                )
              : null,
            (check.checks || []).length
              ? h(
                  'ul',
                  { className: 'ox-checks' },
                  check.checks.map((c, i) => h('li', { key: i, className: `is-${c.level}` }, h('i', { className: `ox-led ${LED[c.level] || ''}` }), h('span', null, c.text)))
                )
              : null
          )
        : null
    )
  }

  function renderMap() {
    if (currentReport?.footprintSketch && (currentReport.footprintSketch.nodes || []).length > 0) {
      return h(FootprintMap, {
        sketch: currentReport.footprintSketch,
        onDispatchPrompt: dispatch,
        doneTitles: new Set(completedFixItems.map(i => String(i.title || '').trim().toLowerCase()))
      })
    }
    return h(Group, { label: 'Connection Map' }, h('p', null, 'Run a check to see the map.'))
  }

  function renderPrivacy() {
    return h(
      'div',
      { className: 'ox-cols' },
      h(
        'div',
        { className: 'ox-col' },
        h(
          Group,
          { label: 'Check settings' },
          h(Check, { checked: age18, onChange: v => setConsent('age', v), label: 'I am 18 or older' }),
          h(Check, { checked: firstParty, onChange: v => setConsent('self', v), label: 'I am checking only myself' }),
          h(Check, { checked: runExternal, onChange: toggleExternal, label: 'Check public sources' }),
          h(Check, { checked: runHostLlm, onChange: toggleHostLlm, label: 'Let Hermes polish the wording' }),
          h('div', { className: 'ox-form' }, h('label', { htmlFor: 'ox-p-region' }, 'Reader context:'), h(Select, { id: 'ox-p-region', value: region, onChange: chooseRegion, options: REGIONS })),
          !age18 || !firstParty ? h('div', { className: 'ox-tip' }, 'Tick both to run a check.') : null
        ),
        h(
          Group,
          { label: 'Your accounts and links' },
          h(AccountsEditor, {
            idPrefix: 'ox-p',
            rows: linkRows,
            onAdd: addLinks,
            onRemove: removeLink,
            hasEmail: extraEmails.length > 0,
            checkBreaches,
            setCheckBreaches,
            listHeight: 130,
            footer: coverage
              ? h('p', { className: 'ox-dim' }, `Last check: ${coverage.ok} answered · ${coverage.notFound} not found · ${coverage.unavailable} unavailable`)
              : null
          })
        ),
        h(
          Group,
          { label: 'Saved data' },
          h('div', { className: 'ox-row' }, h(Btn, { disabled: isRunning, onClick: () => setDialog('wipe') }, 'Erase saved data…'), h(Btn, { disabled: isRunning, onClick: openSetup }, 'Run Setup…'))
        )
      ),
      h(
        'div',
        { className: 'ox-col' },
        h(
          Group,
          { label: 'Folders read offline' },
          h(FoldersEditor, {
            idPrefix: 'ox-p',
            roots,
            extraSet: extraScopeSet,
            onAddPaths: addScopePaths,
            onRemove: removeScopePath,
            defaultPath: folderStart,
            listHeight: 140,
            footer: h('p', { className: 'ox-dim' }, 'Add folders with your resume, LinkedIn export or social archives.')
          })
        ),
        h(
          Group,
          { label: 'Privacy receipt' },
          purgeReceipt
            ? h(
                'div',
                { className: 'ox-stack' },
                h('p', null, h('b', null, purgeReceipt.verified ? '✓ Working copies erased.' : 'Cleanup ran.')),
                h(
                  'p',
                  { className: 'ox-dim' },
                  [
                    purgeReceipt.keyDestroyed ? 'Key destroyed' : '',
                    purgeReceipt.purgedAt ? formatWhen(purgeReceipt.purgedAt) : ''
                  ]
                    .filter(Boolean)
                    .join(' · ')
                )
              )
            : h('p', { className: 'ox-dim' }, 'Appears after your first check.')
        )
      )
    )
  }

  const menus = [
    {
      id: 'file',
      label: 'File',
      items: [
        { label: runExternal ? 'Run check' : 'Run offline check', onSelect: handleStartAudit, disabled: !canRun },
        { label: 'Check public web sources', checkbox: true, checked: runExternal, onSelect: () => toggleExternal(!runExternal) },
        '-',
        { label: 'Copy readout as text', onSelect: () => copyToClipboard(readoutText(), 'readout'), disabled: !currentReport },
        '-',
        { label: 'Erase saved data…', onSelect: () => setDialog('wipe'), disabled: isRunning }
      ]
    },
    {
      id: 'view',
      label: 'View',
      items: [
        ...VIEWS.map(([id, label]) => ({ label, radio: true, checked: subView === id, onSelect: () => setSubView(id) })),
        '-',
        { label: 'Show completed items', checkbox: true, checked: showResolved, onSelect: () => setShowResolved(v => !v) }
      ]
    },
    {
      id: 'reader',
      label: 'Reader',
      items: [
        ...LENS_TABS.map(t => ({ label: t.label, radio: true, checked: activeLensId === t.id, onSelect: () => chooseLens(t.id) })),
        '-',
        { header: 'Reader context' },
        ...REGIONS.map(([id, label]) => ({ label, radio: true, checked: region === id, onSelect: () => chooseRegion(id) }))
      ]
    },
    {
      id: 'tools',
      label: 'Tools',
      items: [
        {
          label: 'Work through fixes in Hermes Chat',
          disabled: !currentReport,
          onSelect: () => openRepairChatInHermes(currentReport, activeFixItems, completedFixItems).catch(e => setErrorMsg(e?.message || String(e)))
        },
        { label: 'Test a draft…', disabled: !currentReport, onSelect: () => setSubView('simulator') },
        '-',
        { label: 'Add folders…', onSelect: addFoldersFromMenu },
        ...(steering && !steering.available ? [{ label: 'Install first impressions…', onSelect: installModelWithHermes }] : [])
      ]
    },
    {
      id: 'help',
      label: 'Help',
      items: [{ label: 'Run Setup…', onSelect: openSetup, disabled: isRunning }, '-', { label: 'About Optic', onSelect: () => setDialog('about') }]
    }
  ]

  const statusText = isRunning
    ? `Checking… ${Math.round(progress)}%`
    : notice || pollIssue || (overviewQuery.isLoading ? 'Loading…' : !age18 || !firstParty ? 'Consent needed to run a check' : 'Ready')
  const lastWhen = formatWhen(currentReport?.generatedAt)

  const wizard = wizOpen
    ? h(SetupWizard, {
        s: {
          step: wizStep,
          setStep: goSetupStep,
          runState: wizRunState,
          runError: wizError || jobError,
          progress,
          phaseStates: jobState?.phaseStates,
          nowLine: latestTraceLine(jobState),
          summary: currentReport?.inferredSummary || '',
          fixCount: activeFixItems.length,
          lens: activeLensId,
          lensPicked,
          pickLens: id => {
            setLensPicked(true)
            chooseLens(id)
          },
          goal: setupGoal,
          setGoal: setSetupGoal,
          age18,
          firstParty,
          setAge18: v => setConsent('age', v),
          setFirstParty: v => setConsent('self', v),
          foundAccounts,
          candidates: possibleProfiles,
          answered,
          answerProfile,
          linkRows,
          addLinks,
          removeLink,
          hasEmail: extraEmails.length > 0,
          checkBreaches,
          setCheckBreaches,
          scope,
          roots,
          extraScopeSet,
          folderStart,
          addFolders: addScopePaths,
          onRemoveFolder: removeScopePath,
          goalSuggestion: lensPicked ? scope?.inferredSignals?.[activeLensId] || '' : '',
          runExternal,
          setRunExternal: toggleExternal,
          region,
          setRegion: chooseRegion,
          runHostLlm,
          setRunHostLlm: toggleHostLlm,
          steeringReady: Boolean(steering && steering.available),
          copy: copyToClipboard,
          canRun: Boolean(rest) && age18 && firstParty,
          onRun: runFromSetup,
          onFinish: finishSetup,
          onCancel: () => setDialog('quitSetup')
        }
      })
    : null

  const panelId = 'ox-panel'
  const body = { readout: renderReadout, simulator: renderSimulator, map: renderMap, privacy: renderPrivacy }[subView] || renderReadout

  return h(
    'div',
    { id: 'optic-ox' },
    h('style', null, OX_CSS),
    wizard ||
      h(
        'div',
        { className: 'ox-window' },
        h(TitleBar, { title: `${activeLensMeta.label} - Optic`, onHelp: () => setDialog('about') }),
        h(MenuBar, { menus }),
        h(
          'div',
          { className: 'ox-toolbar' },
          h(Btn, { primary: true, disabled: !canRun, onClick: handleStartAudit, title: !age18 || !firstParty ? 'Confirm 18+ and self-check under Accounts & Privacy' : undefined }, h(PlayGlyph, null), isRunning ? `Checking ${Math.round(progress)}%` : runExternal ? 'Run check' : 'Run offline check'),
          h('span', { className: 'ox-tool-sep', 'aria-hidden': true }),
          h('label', null, h('span', null, 'Reader:'), h(Select, { value: activeLensId, onChange: chooseLens, options: LENS_TABS.map(t => [t.id, t.label]), label: 'Reader' })),
          h('label', null, h('span', null, 'Context:'), h(Select, { value: region, onChange: chooseRegion, options: REGIONS, label: 'Reader context' })),
          h('span', { className: 'ox-tool-sep', 'aria-hidden': true }),
          h(Check, { checked: runExternal, onChange: toggleExternal, label: 'Public web' })
        ),
        h(
          'div',
          { className: 'ox-body' },
          h(Tabs, { tabs: VIEWS, active: subView, onChange: setSubView, panelId }),
          h(
            'div',
            { className: 'ox-tabpanel', id: panelId, role: 'tabpanel', 'aria-labelledby': `ox-tab-${subView}` },
            h('div', { className: 'ox-scroll' }, body())
          )
        ),
        h(
          'div',
          { className: 'ox-status', role: 'status' },
          h('div', { className: 'ox-grow' }, isRunning ? h(Progress, { value: progress }) : null, h('span', null, statusText)),
          h('div', { className: 'ox-opt' }, activeLensMeta.label),
          h('div', { className: 'ox-opt' }, currentReport ? (currentReport.phase === 'local' ? 'Offline only' : 'Offline + web') : 'No readout'),
          lastWhen ? h('div', { className: 'ox-opt' }, lastWhen) : null,
          currentReport ? h('div', null, `${activeFixItems.length} open · ${completedFixItems.length} done`) : null
        )
      ),
    dialog === 'wipe'
      ? h(
          MsgBox,
          {
            title: 'Erase saved data',
            icon: 'warn',
            onClose: () => setDialog(null),
            defaultIndex: 1, // Enter cancels; erasing takes a deliberate click
            buttons: [
              { label: 'Erase', onClick: handleWipe },
              { label: 'Cancel', onClick: () => setDialog(null) }
            ]
          },
          h('b', null, 'Erase all saved Optic data?'),
          h('p', null, 'Readouts, accounts and history will be deleted. This can’t be undone.')
        )
      : null,
    dialog === 'quitSetup'
      ? h(
          MsgBox,
          {
            title: 'Optic Setup',
            icon: 'question',
            onClose: () => setDialog(null),
            buttons: [
              { label: 'Keep going', onClick: () => setDialog(null) },
              { label: 'Quit Setup', onClick: quitSetup }
            ]
          },
          h('b', null, 'Quit Setup now?'),
          h('p', null, 'Your answers are kept.')
        )
      : null,
    dialog === 'about'
      ? h(
          MsgBox,
          { title: 'About Optic', icon: 'info', onClose: () => setDialog(null), buttons: [{ label: 'OK', onClick: () => setDialog(null) }] },
          h('b', null, overviewQuery.data?.version ? `Optic ${overviewQuery.data.version}` : 'Optic'),
          h('p', null, 'How you read to recruiters, investors, visa reviewers and strangers.')
        )
      : null,
    errorMsg
      ? h(
          MsgBox,
          { title: 'Optic', icon: 'error', onClose: () => setErrorMsg(''), buttons: [{ label: 'OK', onClick: () => setErrorMsg('') }] },
          h('p', null, errorMsg)
        )
      : null
  )
}

export default {
  id: 'optic',
  name: 'Optic',
  description: 'See how your digital footprint reads to recruiters, investors, visa reviewers, and strangers.',
  defaultEnabled: true,
  register(ctx) {
    ctx.register({
      id: 'page',
      area: ROUTES_AREA,
      data: { path: '/optic' },
      render: () => jsx(OpticApp, { ctx })
    })
    ctx.register({
      id: 'navigation',
      area: SIDEBAR_NAV_AREA,
      data: { path: '/optic', label: 'Optic', codicon: 'eye' }
    })
    ctx.register({
      id: 'open',
      area: PALETTE_AREA,
      data: {
        id: 'optic.open',
        label: 'Open Optic — Personal Footprint Mirror',
        keywords: ['optic', 'footprint', 'audit', 'privacy', 'career', 'founder', 'visa'],
        run: () => host.navigate('/optic')
      }
    })
  }
}
