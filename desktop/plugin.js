/**
 * Optic for Hermes — Human-First Personal Footprint Mirror
 *
 * Calm, editorial design inspired by tryoptic.cc:
 * - Story-first readout ("A mirror, not a score") with plain-English action cards
 * - Progressive disclosure: Readout · What-If Signal Simulator · Connection Map · Accounts & Privacy
 * - Direct one-click "Fix with Hermes" agent dispatch & persistent "Mark done" tracking
 * - Strict 3-step privacy guarantee: 1. Offline local read -> 2. Encrypted temp cleanup -> 3. Public check
 */
import { useEffect, useState } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'
import {
  PALETTE_AREA,
  ROUTES_AREA,
  SIDEBAR_NAV_AREA,
  host,
  useQuery,
  useQueryClient
} from '@hermes/plugin-sdk'

const OVERVIEW_KEY = ['plugin-optic', 'overview']

const LENS_TABS = [
  {
    id: 'career',
    label: 'Recruiter',
    who: 'Recruiters & hiring managers',
    subtitle: 'Does your story hold together from resume to public profiles?',
    readHeading: 'How a recruiter reads you at a glance'
  },
  {
    id: 'founder',
    label: 'Investor',
    who: 'Investors, clients & partners',
    subtitle: 'Do you project one clear narrative backed by shipped work?',
    readHeading: 'How an investor or buyer reads you at a glance'
  },
  {
    id: 'visa',
    label: 'Visa Review',
    who: 'Application & consistency reviewers',
    subtitle: 'Do your dates align and is your 5-year account list complete?',
    readHeading: 'How a consistency reviewer reads your timeline'
  },
  {
    id: 'shadow',
    label: 'Anyone Online',
    who: 'A stranger with a search bar',
    subtitle: 'What personal details or separate accounts can someone connect?',
    readHeading: 'What a stranger can piece together quickly'
  }
]

const LENS_BY_ID = Object.fromEntries(LENS_TABS.map(t => [t.id, t]))

const OPTIC_HUMAN_CSS = `
#optic-human {
  --op-bg: #F4F3EF;
  --op-surface: #FFFFFF;
  --op-surface-subtle: #ECEAE3;
  --op-ink: #161618;
  --op-ink-muted: #5C5C63;
  --op-ink-soft: #85858D;
  --op-border: rgba(22, 22, 24, 0.10);
  --op-border-strong: rgba(22, 22, 24, 0.18);
  --op-obsidian: #141416;
  --op-sage-bg: #EBF4F0;
  --op-sage-ink: #235B46;
  --op-sage-border: #BFE0D2;
  --op-amber-bg: #FDF5E6;
  --op-amber-ink: #82520F;
  --op-amber-border: #EDD4A4;
  --op-rose-bg: #FDF0EF;
  --op-rose-ink: #9A2721;
  --op-rose-border: #F0C2BF;
  --op-font: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif;
  --op-mono: "SF Mono", "IBM Plex Mono", ui-monospace, Menlo, monospace;

  min-height: 100%;
  background: var(--op-bg);
  color: var(--op-ink);
  font-family: var(--op-font);
  font-size: 14px;
  line-height: 1.55;
  padding: 28px 24px 56px;
  box-sizing: border-box;
  -webkit-font-smoothing: antialiased;
}
#optic-human *, #optic-human *::before, #optic-human *::after {
  box-sizing: border-box;
}
#optic-human .op-shell {
  max-width: 920px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 20px;
}
#optic-human .op-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
#optic-human .op-brand {
  display: flex;
  align-items: center;
  gap: 10px;
}
#optic-human .op-logo-mark {
  width: 30px;
  height: 30px;
  border-radius: 9px;
  background: var(--op-obsidian);
  color: #F4F3EF;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
  font-weight: 700;
}
#optic-human .op-card {
  background: var(--op-surface);
  border: 1px solid var(--op-border);
  border-radius: 16px;
  padding: 22px 24px;
  box-shadow: 0 1px 3px rgba(20, 20, 22, 0.03);
}
#optic-human .op-card-subtle {
  background: var(--op-surface-subtle);
  border: 1px solid var(--op-border);
  border-radius: 14px;
  padding: 16px 18px;
}
#optic-human .op-btn {
  appearance: none;
  border: 1px solid var(--op-border-strong);
  background: var(--op-surface);
  color: var(--op-ink);
  font-family: var(--op-font);
  font-size: 13px;
  font-weight: 600;
  padding: 8px 14px;
  border-radius: 10px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  transition: background 0.14s ease, border-color 0.14s ease, transform 0.08s ease;
  text-decoration: none;
}
#optic-human .op-btn:hover:not(:disabled) {
  background: #F7F6F3;
  border-color: rgba(22, 22, 24, 0.30);
}
#optic-human .op-btn:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}
#optic-human .op-btn-primary {
  background: var(--op-obsidian);
  border-color: var(--op-obsidian);
  color: #FFFFFF;
}
#optic-human .op-btn-primary:hover:not(:disabled) {
  background: #27272B;
  border-color: #27272B;
}
#optic-human .op-btn-sage {
  background: var(--op-sage-bg);
  border-color: var(--op-sage-border);
  color: var(--op-sage-ink);
}
#optic-human .op-btn-danger {
  background: var(--op-rose-bg);
  border-color: var(--op-rose-border);
  color: var(--op-rose-ink);
}
#optic-human .op-btn-sm {
  font-size: 12px;
  padding: 5px 11px;
  border-radius: 8px;
}
#optic-human .op-pill-bar {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  background: var(--op-surface-subtle);
  padding: 4px;
  border-radius: 12px;
  border: 1px solid var(--op-border);
}
#optic-human .op-pill-tab {
  appearance: none;
  border: none;
  background: transparent;
  color: var(--op-ink-muted);
  font-family: var(--op-font);
  font-size: 13px;
  font-weight: 600;
  padding: 7px 14px;
  border-radius: 9px;
  cursor: pointer;
  transition: all 0.14s ease;
}
#optic-human .op-pill-tab:hover {
  color: var(--op-ink);
}
#optic-human .op-pill-tab[aria-selected="true"] {
  background: var(--op-surface);
  color: var(--op-ink);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.06);
}
#optic-human .op-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  font-weight: 600;
  padding: 3px 9px;
  border-radius: 999px;
  letter-spacing: 0.01em;
}
#optic-human .op-badge-rose {
  background: var(--op-rose-bg);
  color: var(--op-rose-ink);
  border: 1px solid var(--op-rose-border);
}
#optic-human .op-badge-amber {
  background: var(--op-amber-bg);
  color: var(--op-amber-ink);
  border: 1px solid var(--op-amber-border);
}
#optic-human .op-badge-sage {
  background: var(--op-sage-bg);
  color: var(--op-sage-ink);
  border: 1px solid var(--op-sage-border);
}
#optic-human .op-badge-neutral {
  background: var(--op-surface-subtle);
  color: var(--op-ink-muted);
  border: 1px solid var(--op-border);
}
#optic-human .op-input {
  width: 100%;
  border: 1px solid var(--op-border-strong);
  background: var(--op-surface);
  color: var(--op-ink);
  font-family: var(--op-font);
  font-size: 13px;
  padding: 9px 12px;
  border-radius: 10px;
  outline: none;
}
#optic-human .op-input:focus {
  border-color: var(--op-obsidian);
  box-shadow: 0 0 0 3px rgba(20, 20, 22, 0.07);
}
#optic-human .op-check {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--op-ink);
  cursor: pointer;
  user-select: none;
}
#optic-human .op-check-box {
  width: 18px;
  height: 18px;
  border-radius: 5px;
  border: 1.5px solid var(--op-border-strong);
  background: var(--op-surface);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  color: #FFFFFF;
  transition: all 0.12s ease;
}
#optic-human .op-check[aria-checked="true"] .op-check-box {
  background: var(--op-obsidian);
  border-color: var(--op-obsidian);
}
#optic-human .op-section-title {
  font-size: 12px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--op-ink-muted);
  margin: 0 0 10px;
}
#optic-human .op-progress-track {
  width: 100%;
  height: 7px;
  background: var(--op-surface-subtle);
  border-radius: 999px;
  overflow: hidden;
}
#optic-human .op-progress-fill {
  height: 100%;
  background: var(--op-obsidian);
  border-radius: 999px;
  transition: width 0.3s ease;
}
`

/* ── Topology Map Helpers (Warm Human-First 4-Column Connection Map) ── */
const TOPOLOGY_LANES = [
  { id: 'identity', title: 'Your Accounts', x: 16, w: 208, accent: '#1F5F8B', fill: '#F0F6FA', ink: '#143D59' },
  { id: 'surface', title: 'Projects & Profiles', x: 248, w: 208, accent: '#3D5A80', fill: '#F2F4F8', ink: '#253852' },
  { id: 'signal', title: 'What Shines Through', x: 480, w: 208, accent: '#235B46', fill: '#EBF4F0', ink: '#1B4736' },
  { id: 'exposure', title: 'Worth Fixing', x: 712, w: 208, accent: '#9A2721', fill: '#FDF0EF', ink: '#7A1E19' }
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

function FootprintMap({ sketch, onDispatchPrompt }) {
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

  const maxRows = Math.max(
    1,
    byLane.identity.length,
    byLane.surface.length,
    byLane.signal.length,
    byLane.exposure.length
  )
  const rowH = 42
  const topPad = 48
  const svgW = 936
  const svgH = Math.max(220, topPad + maxRows * rowH + 20)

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
        boxH: 32,
        accent: lane.accent,
        fill: lane.fill,
        ink: lane.ink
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
          return {
            dir: e.src === selectedNode.id ? 'out' : 'in',
            verb: REL_LABELS[e.rel] || e.rel,
            other
          }
        })
        .filter(Boolean)
    : []

  return jsxs('div', {
    className: 'op-card',
    style: { display: 'grid', gap: 14 },
    children: [
      jsxs('div', {
        style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 },
        children: [
          jsxs('div', {
            children: [
              jsx('div', { style: { fontWeight: 700, fontSize: 16 }, children: 'How your footprint connects' }),
              jsx('div', {
                style: { fontSize: 13, color: 'var(--op-ink-muted)' },
                children: 'Hover or click any item to trace how your public accounts link to your work and any exposures.'
              })
            ]
          }),
          jsx('div', {
            className: 'op-pill-bar',
            children: [
              ['all', 'Everything'],
              ['proof', 'Work & Strengths'],
              ['risk', 'Exposures Only']
            ].map(([mId, mLabel]) =>
              jsx(
                'button',
                {
                  type: 'button',
                  className: 'op-pill-tab',
                  'aria-selected': filterMode === mId,
                  onClick: () => {
                    setFilterMode(mId)
                    setSelectedId(null)
                  },
                  children: mLabel
                },
                mId
              )
            )
          })
        ]
      }),

      jsx('div', {
        style: {
          background: '#FAF9F6',
          border: '1px solid var(--op-border)',
          borderRadius: 12,
          padding: 10,
          overflowX: 'auto'
        },
        children: jsx('svg', {
          viewBox: `0 0 ${svgW} ${svgH}`,
          width: '100%',
          style: { minWidth: 680, display: 'block' },
          role: 'img',
          'aria-label': 'How your accounts and work connect',
          children: [
            ...TOPOLOGY_LANES.map(lane =>
              jsxs(
                'g',
                {
                  children: [
                    jsx('text', {
                      x: lane.x + 4,
                      y: 24,
                      fill: lane.ink,
                      fontSize: 11,
                      fontWeight: 700,
                      children: `${lane.title} (${(byLane[lane.id] || []).length})`
                    }),
                    jsx('line', {
                      x1: lane.x,
                      y1: 33,
                      x2: lane.x + lane.w,
                      y2: 33,
                      stroke: lane.accent,
                      strokeOpacity: 0.25,
                      strokeWidth: 1
                    })
                  ]
                },
                `lane-${lane.id}`
              )
            ),

            ...edges.map((edge, i) => {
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
                const arcOffset = a.colIndex <= 1 ? -20 : 20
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
              const strokeColor = isHot
                ? riskEdge
                  ? '#9A2721'
                  : '#141416'
                : riskEdge
                  ? 'rgba(154, 39, 33, 0.30)'
                  : 'rgba(22, 22, 24, 0.16)'
              return jsx(
                'path',
                {
                  d: dPath,
                  fill: 'none',
                  stroke: strokeColor,
                  strokeWidth: isHot ? 2 : 1.2,
                  strokeOpacity: isDim ? 0.12 : 1
                },
                `edge-${i}`
              )
            }),

            ...placed.map(node => {
              const isSelected = selectedId === node.id
              const isConnected = !focusId || connectedIds.has(node.id)
              const shortText =
                node.cleanLabel.length > 26 ? `${node.cleanLabel.slice(0, 25)}\u2026` : node.cleanLabel
              return jsxs(
                'g',
                {
                  style: { cursor: 'pointer', opacity: isConnected ? 1 : 0.25 },
                  onMouseEnter: () => setHoveredId(node.id),
                  onMouseLeave: () => setHoveredId(prev => (prev === node.id ? null : prev)),
                  onClick: () => setSelectedId(prev => (prev === node.id ? null : node.id)),
                  children: [
                    jsx('title', { children: node.cleanLabel }),
                    jsx('rect', {
                      x: node.boxX,
                      y: node.boxY,
                      width: node.boxW,
                      height: node.boxH,
                      rx: 8,
                      ry: 8,
                      fill: node.fill,
                      stroke: isSelected ? '#141416' : node.accent,
                      strokeOpacity: isSelected ? 1 : 0.45,
                      strokeWidth: isSelected ? 2 : 1
                    }),
                    jsx('circle', {
                      cx: node.boxX + 12,
                      cy: node.boxY + node.boxH / 2,
                      r: 3.5,
                      fill: node.accent
                    }),
                    jsx('text', {
                      x: node.boxX + 22,
                      y: node.boxY + 20,
                      fill: node.ink,
                      fontSize: 11.5,
                      fontWeight: isSelected ? 700 : 500,
                      children: shortText
                    })
                  ]
                },
                node.id
              )
            })
          ]
        })
      }),

      selectedNode &&
        jsxs('div', {
          className: 'op-card-subtle',
          style: { display: 'grid', gap: 10 },
          children: [
            jsxs('div', {
              style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 },
              children: [
                jsxs('div', {
                  style: { display: 'flex', alignItems: 'center', gap: 8 },
                  children: [
                    jsx('strong', { style: { fontSize: 14 }, children: selectedNode.cleanLabel }),
                    jsx('button', {
                      type: 'button',
                      className: 'op-btn op-btn-sm',
                      onClick: () => setSelectedId(null),
                      children: 'Close'
                    })
                  ]
                }),
                onDispatchPrompt &&
                  jsx('button', {
                    type: 'button',
                    className: 'op-btn op-btn-primary op-btn-sm',
                    onClick: () =>
                      onDispatchPrompt(
                        `Optic · ${selectedNode.cleanLabel.slice(0, 42)}`,
                        `Look at "${selectedNode.cleanLabel}" in my Optic footprint and its connections (${selectedConnections
                          .map(c => `${c.verb} ${c.other.cleanLabel}`)
                          .join('; ')}). Explain how this comes across and help me fix or strengthen it.`
                      ),
                    children:
                      selectedNode.lane === 'exposure' ? 'Fix with Hermes' : 'Ask Hermes about this'
                  })
              ]
            }),
            selectedConnections.length > 0 &&
              jsx('div', {
                style: { display: 'flex', flexWrap: 'wrap', gap: 6 },
                children: selectedConnections.map((c, idx) =>
                  jsx(
                    'button',
                    {
                      type: 'button',
                      className: 'op-btn op-btn-sm',
                      onClick: () => setSelectedId(c.other.id),
                      children:
                        c.dir === 'out'
                          ? `${c.verb} \u2192 ${c.other.cleanLabel}`
                          : `${c.other.cleanLabel} \u2192 ${c.verb}`
                    },
                    `${c.other.id}-${idx}`
                  )
                )
              })
          ]
        })
    ]
  })
}

function PrivacyOptOutPanel({ remediation, lens, onDispatchPrompt, onCopy }) {
  const rem = remediation || {}
  const isPrivacyLens = lens === 'shadow' || lens === 'privacy'
  const closings = isPrivacyLens ? rem.accountDeletion || [] : []
  const brokers = isPrivacyLens ? rem.dataBrokers || [] : []
  const hasSecretIssue = Boolean(rem.history)
  if (!hasSecretIssue && !closings.length && !brokers.length) return null

  return jsxs('div', {
    className: 'op-card',
    style: { display: 'grid', gap: 14 },
    children: [
      hasSecretIssue &&
        jsxs('div', {
          style: {
            padding: 14,
            borderRadius: 12,
            background: 'var(--op-rose-bg)',
            border: '1px solid var(--op-rose-border)',
            display: 'grid',
            gap: 8
          },
          children: [
            jsx('div', {
              style: { fontWeight: 700, color: 'var(--op-rose-ink)' },
              children: 'An API key or secret appeared in your local files'
            }),
            jsx('div', {
              style: { fontSize: 13, color: 'var(--op-ink)' },
              children:
                'Rotate the key first so nobody can use it. If it was committed to git, deleting the file alone still leaves it in older commits — Hermes can locate it and walk you through cleaning it safely.'
            }),
            jsxs('div', {
              style: { display: 'flex', flexWrap: 'wrap', gap: 8 },
              children: [
                onDispatchPrompt &&
                  jsx('button', {
                    type: 'button',
                    className: 'op-btn op-btn-primary op-btn-sm',
                    onClick: () =>
                      onDispatchPrompt(
                        'Optic · Clean Up Leaked Key',
                        'Optic noticed a leaked key in my local files or git history. Check my latest Optic report via optic_report(), find where it lives without printing the raw key, move config secrets into .env + .gitignore, and walk me through rotating and scrubbing it safely.'
                      ),
                    children: 'Fix with Hermes'
                  }),
                onCopy &&
                  jsx('button', {
                    type: 'button',
                    className: 'op-btn op-btn-sm',
                    onClick: () =>
                      onCopy('git filter-repo --invert-paths --path <FILE_PATH>', 'git-filter-repo command'),
                    children: 'Copy git cleanup command'
                  })
              ]
            })
          ]
        }),

      brokers.length > 0 &&
        jsxs('div', {
          style: { display: 'grid', gap: 8 },
          children: [
            jsxs('div', {
              style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 },
              children: [
                jsx('strong', { style: { fontSize: 14 }, children: 'Remove yourself from major people-search sites' }),
                onDispatchPrompt &&
                  jsx('button', {
                    type: 'button',
                    className: 'op-btn op-btn-sm',
                    onClick: () =>
                      onDispatchPrompt(
                        'Optic · Data Broker Opt-Outs',
                        `Walk me through opting out of these people-search sites step by step: ${brokers
                          .map(b => `${b.name} (${b.url})`)
                          .join(', ')}.`
                      ),
                    children: 'Walk me through with Hermes'
                  })
              ]
            }),
            jsx('div', {
              style: { display: 'flex', flexWrap: 'wrap', gap: 6 },
              children: brokers.map((item, i) =>
                jsx(
                  'a',
                  {
                    href: item.url,
                    target: '_blank',
                    rel: 'noopener noreferrer',
                    className: 'op-btn op-btn-sm',
                    children: `${item.name} opt-out \u2197`
                  },
                  `b${i}`
                )
              )
            })
          ]
        }),

      closings.length > 0 &&
        jsxs('div', {
          style: { display: 'grid', gap: 8 },
          children: [
            jsx('strong', {
              style: { fontSize: 14 },
              children: 'Deactivate old accounts you no longer want public'
            }),
            jsx('div', {
              style: { display: 'flex', flexWrap: 'wrap', gap: 6 },
              children: closings.map((item, i) =>
                jsx(
                  'a',
                  {
                    href: item.url,
                    target: '_blank',
                    rel: 'noopener noreferrer',
                    className: 'op-btn op-btn-sm',
                    children: `Deactivate ${item.name} \u2197`
                  },
                  `c${i}`
                )
              )
            })
          ]
        })
    ]
  })
}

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

async function openRepairChatInHermes(report) {
  const title = `Optic · ${String(report.lens).toUpperCase()} Fix Plan`
  const toolLens = report.lens === 'shadow' ? 'privacy' : report.lens
  await dispatchHermesSession(
    title,
    `Optic completed a footprint check (${report.scanId}, lens=${toolLens}). ` +
      `Fetch the saved report with optic_report(lens="${toolLens}") ` +
      `and help me fix the top items step by step in plain language.`
  )
}

function findingKeyFor(item) {
  const base = String(item?.id || item?.title || item?.excerpt || '').trim().toLowerCase()
  return base.replace(/^(hyg-|ev-)/, '')
}

function OpticHumanApp({ ctx }) {
  const qc = useQueryClient()
  const rest = ctx && typeof ctx.rest === 'function' ? ctx.rest : null

  const [activeLensId, setActiveLensId] = useState('career')
  const [subView, setSubView] = useState('readout') // 'readout' | 'simulator' | 'map' | 'privacy'
  const [region, setRegion] = useState('global')
  const [regionTouched, setRegionTouched] = useState(false)
  const [age18, setAge18] = useState(true)
  const [firstParty, setFirstParty] = useState(true)
  const [runExternal, setRunExternal] = useState(true)
  const [runHostLlm, setRunHostLlm] = useState(false)

  const [showSetupOptions, setShowSetupOptions] = useState(false)
  const [extraHandles, setExtraHandles] = useState('')
  const [extraWebsite, setExtraWebsite] = useState('')
  const [extraEmails, setExtraEmails] = useState('')
  const [checkBreaches, setCheckBreaches] = useState(false)
  const [newScopePath, setNewScopePath] = useState('')
  const [confirmClear, setConfirmClear] = useState(false)
  const [answered, setAnswered] = useState({})
  const [showResolved, setShowResolved] = useState(false)

  const [simSignalByLens, setSimSignalByLens] = useState({})
  const [simDraftByLens, setSimDraftByLens] = useState({})
  const [simRunning, setSimRunning] = useState(false)
  const [simResultByLens, setSimResultByLens] = useState({})

  const [activeJobId, setActiveJobId] = useState(null)
  const [jobState, setJobState] = useState(null)
  const [notice, setNotice] = useState('')
  const [errorMsg, setErrorMsg] = useState('')

  const overviewQuery = useQuery({
    queryKey: OVERVIEW_KEY,
    queryFn: async () => (rest ? rest('/overview') : { scope: null, reports: [], jobs: [] }),
    retry: 1,
    staleTime: 10000
  })

  useEffect(() => {
    if (!confirmClear) return
    const t = setTimeout(() => setConfirmClear(false), 4500)
    return () => clearTimeout(t)
  }, [confirmClear])

  const scope = overviewQuery.data?.scope || null
  const savedProfile = overviewQuery.data?.profile || null
  const resolutions = overviewQuery.data?.resolutions || {}
  const driftByLens = overviewQuery.data?.driftByLens || {}
  const savedReports = overviewQuery.data?.reports || []
  const latestSavedJob = overviewQuery.data?.latestJob || null
  const effectiveJob = jobState || latestSavedJob || null

  useEffect(() => {
    if (regionTouched) return
    const savedRegion = latestSavedJob?.region
    if (savedRegion === 'global' || savedRegion === 'us' || savedRegion === 'india') {
      setRegion(savedRegion)
    }
  }, [latestSavedJob?.region, regionTouched])

  useEffect(() => {
    if (!activeJobId || !rest) return
    let cancelled = false
    const timer = setInterval(async () => {
      try {
        const res = await rest(`/jobs/${encodeURIComponent(activeJobId)}`)
        if (cancelled || !res?.job) return
        setJobState(res.job)
        if (res.job.status === 'completed' || res.job.status === 'failed') {
          clearInterval(timer)
          setActiveJobId(null)
          await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
          if (res.job.status === 'completed') {
            setNotice('Your readout is ready.')
            setSubView('readout')
          } else {
            setErrorMsg(res.job.error || 'Check failed.')
          }
        }
      } catch (e) {
        if (!cancelled) setErrorMsg(e?.message || String(e))
      }
    }, 1000)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [activeJobId, rest, qc])

  useEffect(() => {
    if (!notice) return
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
    (jobReportsByLens[activeLensId] && jobReportsByLens[activeLensId].scanId) ||
    (activeSavedSummary && activeSavedSummary.scanId) ||
    null

  const reportDetailQuery = useQuery({
    queryKey: ['plugin-optic', 'report', activeScanId],
    enabled: Boolean(activeScanId && rest && (!jobReportsByLens[activeLensId] || !jobMarkdownByLens[activeLensId])),
    queryFn: async () => rest(`/reports/${encodeURIComponent(activeScanId)}`),
    retry: 1
  })

  const currentReport = jobReportsByLens[activeLensId] || reportDetailQuery.data?.report || null
  const currentMarkdown = jobMarkdownByLens[activeLensId] || reportDetailQuery.data?.markdown || ''
  const isRunning = Boolean(activeJobId) || jobState?.status === 'running'
  const purgeReceipt = effectiveJob?.purgeReceipt || null
  const coverage = effectiveJob?.coverage || null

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
    .map(a => ({ platform: a.platform, handle: a.handle, url: a.url }))
  const savedWebsites = (savedProfile?.websites || []).map(w => w.url).filter(Boolean)
  const publicFootprint =
    effectiveJob?.publicFootprint ||
    currentReport?.publicFootprint || {
      handles: savedConfirmedHandles.length ? savedConfirmedHandles : scope?.identity?.handles || [],
      websites: savedWebsites.length ? savedWebsites : scope?.identity?.websites || [],
      links: []
    }
  const detectedHandles = publicFootprint.handles || []
  const detectedWebsites = publicFootprint.websites || []
  const extraScopeSet = new Set(scope?.extraRoots || [])

  const activeAudienceRead =
    (effectiveJob?.steeredPerspectives?.perspectives &&
      effectiveJob.steeredPerspectives.perspectives[activeLensId]) ||
    currentReport?.steeredPerspectives?.perspective ||
    (currentReport?.steeredPerspectives?.perspectives &&
      currentReport.steeredPerspectives.perspectives[activeLensId]) ||
    currentReport?.readout?.audienceRead ||
    null

  async function handleStartAudit() {
    if (!rest) {
      setErrorMsg('Optic backend is unavailable. Restart Hermes Desktop and try again.')
      return
    }
    if (!age18 || !firstParty) {
      setErrorMsg('Please confirm that you are 18+ and checking only yourself.')
      return
    }
    setErrorMsg('')
    setConfirmClear(false)
    try {
      const res = await rest('/jobs/auto', {
        method: 'POST',
        body: {
          region,
          age_18_affirmed: age18,
          first_party_consent: firstParty,
          handles: extraHandles.trim() || undefined,
          website_url: extraWebsite.trim() || undefined,
          emails: extraEmails.trim() || undefined,
          check_breaches: Boolean(checkBreaches && extraEmails.trim()),
          external: runExternal,
          probe_public_urls: runExternal,
          signal_overrides: Object.keys(simSignalByLens).length ? simSignalByLens : undefined,
          use_llm: runHostLlm,
          use_steering: true
        }
      })
      if (res?.job?.jobId) {
        setJobState(res.job)
        setActiveJobId(res.job.jobId)
      }
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    }
  }

  async function handleAddScopeFolder() {
    if (!rest || !newScopePath.trim()) return
    setErrorMsg('')
    try {
      await rest('/scope', { method: 'POST', body: { action: 'add', path: newScopePath.trim() } })
      setNewScopePath('')
      await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
      setNotice('Folder added.')
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    }
  }

  async function handleRemoveScopeFolder(path) {
    if (!rest) return
    setErrorMsg('')
    try {
      await rest('/scope', { method: 'POST', body: { action: 'remove', path } })
      await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
      setNotice('Folder removed.')
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    }
  }

  async function handleSetResolution(item, status) {
    if (!rest) return
    const fkey = findingKeyFor(item)
    if (!fkey) return
    try {
      await rest('/resolutions', {
        method: 'POST',
        body: {
          finding_key: fkey,
          status,
          title: item?.title || item?.excerpt || ''
        }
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
    setErrorMsg('')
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
      if (res?.simulatedReport) {
        setSimResultByLens(prev => ({ ...prev, [activeLensId]: res }))
      }
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    } finally {
      setSimRunning(false)
    }
  }

  function handleDispatchFindingToHermes(item, sourcePlatform) {
    const title = item?.title || item?.excerpt || 'Footprint item'
    const detail = item?.why || item?.fix || item?.rationale || item?.inferenceNote || ''
    const toolLens = activeLensId === 'shadow' ? 'privacy' : activeLensId
    dispatchHermesSession(
      `Optic · ${String(title).slice(0, 48)}`,
      `Help me fix this item from my Optic check (lens=${toolLens}${sourcePlatform ? `, source=${sourcePlatform}` : ''}):\n\n` +
        `What showed up: ${title}\n` +
        (detail ? `Context: ${detail}\n\n` : '\n') +
        `Check any relevant local files or draft the exact wording I should paste, and walk me through it simply.`
    ).catch(e => setErrorMsg(e?.message || String(e)))
  }

  async function answerProfile(platform, target, mine) {
    if (!rest) return
    const handle = String(target || '').replace(/^@/, '')
    const key = `${platform}:${handle}`.toLowerCase()
    try {
      await rest('/profile', {
        method: 'POST',
        body: { action: mine ? 'confirm' : 'reject', platform, handle }
      })
      setAnswered(prev => ({ ...prev, [key]: mine ? 'yes' : 'no' }))
      await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
      setNotice(mine ? `Added @${handle} (${platform}) to your accounts.` : `Noted — won't ask about @${handle} on ${platform} again.`)
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    }
  }

  async function handleWipe() {
    if (!rest) return
    if (!confirmClear) {
      setConfirmClear(true)
      return
    }
    setConfirmClear(false)
    setErrorMsg('')
    try {
      await rest('/wipe', { method: 'POST', body: {} })
      setJobState(null)
      setActiveJobId(null)
      setSimResultByLens({})
      await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
      setNotice('Cleared all saved Optic reports and account history.')
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    }
  }

  async function copyToClipboard(text, label) {
    try {
      await navigator.clipboard.writeText(text)
      setNotice(`Copied ${label}.`)
    } catch {
      setErrorMsg(`Could not copy ${label}.`)
    }
  }

  const queryErrorText = overviewQuery.isError
    ? `Could not reach Optic backend: ${overviewQuery.error?.message || 'check Hermes Desktop'}`
    : ''
  const displayedError = errorMsg || queryErrorText

  /* Build unified, human-readable action cards (prefer readout.fixFirst, supplement with non-safe evidenceCards) */
  const ro = currentReport?.readout || {}
  const rawFixItems = []
  const seenFixTitles = new Set()
  for (const fx of ro.fixFirst || []) {
    const k = String(fx.title || '').trim().toLowerCase()
    if (!k || seenFixTitles.has(k)) continue
    seenFixTitles.add(k)
    rawFixItems.push({
      id: fx.id || k,
      title: fx.title,
      why: fx.why || '',
      how: fx.fix || '',
      platform: fx.platform || '',
      priority: fx.priority || 'medium'
    })
  }
  for (const card of currentReport?.evidenceCards || []) {
    if (card.verdict === 'Keep / Safe') continue
    const k = String(card.excerpt || '').trim().toLowerCase()
    if (!k || seenFixTitles.has(k)) continue
    seenFixTitles.add(k)
    rawFixItems.push({
      id: card.id || k,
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

  function renderConsentControls() {
    return jsxs('div', {
      style: { display: 'flex', flexDirection: 'column', gap: 10 },
      children: [
        jsxs('div', {
          style: { display: 'flex', flexWrap: 'wrap', gap: 18, alignItems: 'center', justifyContent: 'space-between' },
          children: [
            jsxs('div', {
              style: { display: 'flex', flexWrap: 'wrap', gap: 16 },
              children: [
                jsxs('label', {
                  className: 'op-check',
                  role: 'checkbox',
                  tabIndex: 0,
                  'aria-checked': age18,
                  onClick: () => setAge18(v => !v),
                  onKeyDown: e => {
                    if (e.key === ' ' || e.key === 'Enter') {
                      e.preventDefault()
                      setAge18(v => !v)
                    }
                  },
                  children: [
                    jsx('span', { className: 'op-check-box', children: age18 ? '\u2713' : '' }),
                    jsx('span', { children: 'I am 18+' })
                  ]
                }),
                jsxs('label', {
                  className: 'op-check',
                  role: 'checkbox',
                  tabIndex: 0,
                  'aria-checked': firstParty,
                  onClick: () => setFirstParty(v => !v),
                  onKeyDown: e => {
                    if (e.key === ' ' || e.key === 'Enter') {
                      e.preventDefault()
                      setFirstParty(v => !v)
                    }
                  },
                  children: [
                    jsx('span', { className: 'op-check-box', children: firstParty ? '\u2713' : '' }),
                    jsx('span', { children: 'Checking myself only' })
                  ]
                }),
                jsxs('label', {
                  className: 'op-check',
                  role: 'checkbox',
                  tabIndex: 0,
                  'aria-checked': runExternal,
                  onClick: () => setRunExternal(v => !v),
                  onKeyDown: e => {
                    if (e.key === ' ' || e.key === 'Enter') {
                      e.preventDefault()
                      setRunExternal(v => !v)
                    }
                  },
                  children: [
                    jsx('span', { className: 'op-check-box', children: runExternal ? '\u2713' : '' }),
                    jsx('span', { children: 'Check public web sources' })
                  ]
                })
              ]
            }),

            jsxs('div', {
              style: { display: 'flex', alignItems: 'center', gap: 6 },
              children: [
                jsx('span', { style: { fontSize: 12, color: 'var(--op-ink-muted)' }, children: 'Reader context:' }),
                jsx('div', {
                  className: 'op-pill-bar',
                  children: [
                    ['global', 'Global'],
                    ['us', 'US'],
                    ['india', 'India']
                  ].map(([rId, rLabel]) =>
                    jsx(
                      'button',
                      {
                        type: 'button',
                        className: 'op-pill-tab',
                        style: { padding: '4px 10px', fontSize: 12 },
                        'aria-selected': region === rId,
                        onClick: () => {
                          setRegionTouched(true)
                          setRegion(rId)
                        },
                        children: rLabel
                      },
                      rId
                    )
                  )
                })
              ]
            })
          ]
        }),
        (!age18 || !firstParty) &&
          jsx('div', {
            style: { fontSize: 12, color: 'var(--op-rose-ink)', fontWeight: 600 },
            children: 'Optic is strictly for adults (18+) checking their own footprint. Check both boxes above to run.'
          })
      ]
    })
  }

  return jsxs('div', {
    id: 'optic-human',
    children: [
      jsx('style', { children: OPTIC_HUMAN_CSS }),

      jsxs('div', {
        className: 'op-shell',
        children: [
          /* ── Minimal, Calm Top Bar ── */
          jsxs('header', {
            className: 'op-header',
            children: [
              jsxs('div', {
                className: 'op-brand',
                children: [
                  jsx('span', { className: 'op-logo-mark', children: '\u25CE' }),
                  jsxs('div', {
                    children: [
                      jsx('div', { style: { fontWeight: 700, fontSize: 16, letterSpacing: '-0.02em', lineHeight: 1.2 }, children: 'Optic' }),
                      jsx('div', { style: { fontSize: 12, color: 'var(--op-ink-muted)' }, children: 'See how you come across online' })
                    ]
                  })
                ]
              }),

              jsxs('div', {
                style: { display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' },
                children: [
                  currentReport &&
                    jsx('button', {
                      type: 'button',
                      className: 'op-btn',
                      onClick: () => setSubView(subView === 'privacy' ? 'readout' : 'privacy'),
                      children: subView === 'privacy' ? 'Back to Readout' : 'Accounts & Privacy'
                    }),
                  currentReport &&
                    jsx('button', {
                      type: 'button',
                      className: 'op-btn op-btn-primary',
                      disabled: isRunning || !age18 || !firstParty,
                      onClick: handleStartAudit,
                      children: isRunning
                        ? `Checking (${jobState?.progress || 10}%)...`
                        : runExternal
                          ? 'Run fresh check'
                          : 'Run offline check'
                    })
                ]
              })
            ]
          }),

          /* ── Feedback Banners ── */
          displayedError &&
            jsx('div', {
              style: {
                padding: '12px 16px',
                borderRadius: 12,
                background: 'var(--op-rose-bg)',
                border: '1px solid var(--op-rose-border)',
                color: 'var(--op-rose-ink)',
                fontSize: 13,
                fontWeight: 500
              },
              children: displayedError
            }),

          notice &&
            jsx('div', {
              style: {
                padding: '10px 16px',
                borderRadius: 12,
                background: 'var(--op-sage-bg)',
                border: '1px solid var(--op-sage-border)',
                color: 'var(--op-sage-ink)',
                fontSize: 13,
                fontWeight: 500
              },
              children: notice
            }),

          /* ── Calm Live Running Card ── */
          isRunning &&
            jsxs('div', {
              className: 'op-card',
              style: { display: 'grid', gap: 14 },
              children: [
                jsxs('div', {
                  style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center' },
                  children: [
                    jsx('strong', { style: { fontSize: 15 }, children: 'Reading how you come across...' }),
                    jsx('span', {
                      style: { fontSize: 12, fontFamily: 'var(--op-mono)', color: 'var(--op-ink-muted)' },
                      children: `${jobState?.progress || 10}%`
                    })
                  ]
                }),
                jsx('div', {
                  className: 'op-progress-track',
                  children: jsx('div', {
                    className: 'op-progress-fill',
                    style: { width: `${Math.max(8, Number(jobState?.progress) || 10)}%` }
                  })
                }),
                jsxs('div', {
                  style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 10, fontSize: 12 },
                  children: [
                    jsxs('div', {
                      className: 'op-card-subtle',
                      children: [
                        jsx('div', { style: { fontWeight: 700 }, children: '1. Private local read' }),
                        jsx('div', { style: { color: 'var(--op-ink-muted)' }, children: 'Checks your resume & projects offline' })
                      ]
                    }),
                    jsxs('div', {
                      className: 'op-card-subtle',
                      children: [
                        jsx('div', { style: { fontWeight: 700 }, children: '2. Working copies erased' }),
                        jsx('div', { style: { color: 'var(--op-ink-muted)' }, children: 'Encrypted temp data destroyed' })
                      ]
                    }),
                    jsxs('div', {
                      className: 'op-card-subtle',
                      children: [
                        jsx('div', { style: { fontWeight: 700 }, children: '3. Public profile check' }),
                        jsx('div', {
                          style: { color: 'var(--op-ink-muted)' },
                          children: runExternal ? 'Reads your public profiles like an outsider' : 'Skipped (offline-only check)'
                        })
                      ]
                    })
                  ]
                })
              ]
            }),

          /* ══ STATE 1: FIRST-TIME WELCOME (Zero Overwhelm) ══ */
          !currentReport &&
            !isRunning &&
            jsxs('div', {
              className: 'op-card',
              style: { padding: '32px 30px', display: 'grid', gap: 22 },
              children: [
                jsxs('div', {
                  style: { maxWidth: 620, display: 'grid', gap: 8 },
                  children: [
                    jsx('h1', {
                      style: { margin: 0, fontSize: 26, fontWeight: 700, letterSpacing: '-0.03em', lineHeight: 1.2 },
                      children: 'Know how you\u2019re read \u2014 before someone else decides.'
                    }),
                    jsx('p', {
                      style: { margin: 0, fontSize: 15, color: 'var(--op-ink-muted)' },
                      children:
                        'Everyone who looks you up pieces together a story from your public profiles and resume. Optic lets you read that story first, see the evidence behind every line, and fix what feels off.'
                    })
                  ]
                }),

                /* Who is looking? */
                jsxs('div', {
                  style: { display: 'grid', gap: 10 },
                  children: [
                    jsx('div', { style: { fontSize: 13, fontWeight: 600 }, children: 'Who are you preparing for?' }),
                    jsx('div', {
                      style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(185px, 1fr))', gap: 10 },
                      children: LENS_TABS.map(t => {
                        const selected = activeLensId === t.id
                        return jsxs(
                          'button',
                          {
                            type: 'button',
                            onClick: () => setActiveLensId(t.id),
                            style: {
                              textAlign: 'left',
                              padding: '14px 16px',
                              borderRadius: 12,
                              border: selected ? '2px solid var(--op-obsidian)' : '1px solid var(--op-border-strong)',
                              background: selected ? '#FAF9F5' : 'var(--op-surface)',
                              cursor: 'pointer',
                              display: 'grid',
                              gap: 4
                            },
                            children: [
                              jsx('div', { style: { fontWeight: 700, fontSize: 14, color: 'var(--op-ink)' }, children: t.label }),
                              jsx('div', { style: { fontSize: 12, color: 'var(--op-ink-muted)', lineHeight: 1.4 }, children: t.who })
                            ]
                          },
                          t.id
                        )
                      })
                    })
                  ]
                }),

                /* Quiet privacy summary */
                jsxs('div', {
                  className: 'op-card-subtle',
                  style: { fontSize: 13, color: 'var(--op-ink-muted)', display: 'flex', flexWrap: 'wrap', gap: 14 },
                  children: [
                    jsx('span', { children: '\u2022 Reads local resumes & repos offline' }),
                    jsx('span', { children: '\u2022 Erases temporary copies before going online' }),
                    jsx('span', { children: '\u2022 Never asks for passwords or reads private messages' })
                  ]
                }),

                renderConsentControls(),

                jsxs('div', {
                  style: { display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' },
                  children: [
                    jsx('button', {
                      type: 'button',
                      className: 'op-btn op-btn-primary',
                      style: { fontSize: 15, padding: '11px 22px', borderRadius: 12 },
                      disabled: !age18 || !firstParty,
                      onClick: handleStartAudit,
                      children: runExternal ? 'See how I come across' : 'Run offline check'
                    }),
                    jsx('button', {
                      type: 'button',
                      className: 'op-btn',
                      onClick: () => setShowSetupOptions(v => !v),
                      children: showSetupOptions ? 'Hide extra accounts' : 'Add extra handles or website (optional)'
                    }),
                    detectedHandles.length > 0 &&
                      jsx('span', {
                        style: { fontSize: 12, color: 'var(--op-ink-muted)' },
                        children: `Found ${detectedHandles.length} account${detectedHandles.length === 1 ? '' : 's'} automatically`
                      })
                  ]
                }),

                showSetupOptions &&
                  jsxs('div', {
                    className: 'op-card-subtle',
                    style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 },
                    children: [
                      jsx('input', {
                        className: 'op-input',
                        value: extraHandles,
                        onChange: e => setExtraHandles(e.target.value),
                        placeholder: 'Handles (e.g. github:you, reddit:you)'
                      }),
                      jsx('input', {
                        className: 'op-input',
                        value: extraWebsite,
                        onChange: e => setExtraWebsite(e.target.value),
                        placeholder: 'Personal website (e.g. https://you.dev)'
                      }),
                      jsx('input', {
                        className: 'op-input',
                        value: extraEmails,
                        onChange: e => setExtraEmails(e.target.value),
                        placeholder: 'Email to check on Gravatar (optional)'
                      })
                    ]
                  })
              ]
            }),

          /* ══ STATE 2: HUMAN-FIRST MIRROR READOUT ══ */
          currentReport &&
            jsxs('div', {
              style: { display: 'flex', flexDirection: 'column', gap: 18 },
              children: [
                /* Reader Switcher + Sub-View Switcher */
                jsxs('div', {
                  style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 },
                  children: [
                    jsxs('div', {
                      style: { display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' },
                      children: [
                        jsx('span', { style: { fontSize: 12, fontWeight: 600, color: 'var(--op-ink-muted)' }, children: 'Reader:' }),
                        jsx('div', {
                          className: 'op-pill-bar',
                          children: LENS_TABS.map(t =>
                            jsx(
                              'button',
                              {
                                type: 'button',
                                className: 'op-pill-tab',
                                'aria-selected': activeLensId === t.id,
                                onClick: () => setActiveLensId(t.id),
                                children: t.label
                              },
                              t.id
                            )
                          )
                        })
                      ]
                    }),

                    jsx('div', {
                      className: 'op-pill-bar',
                      children: [
                        ['readout', 'Readout'],
                        ['simulator', 'Test a Draft'],
                        ['map', 'Connection Map'],
                        ['privacy', 'Accounts & Privacy']
                      ].map(([vId, vLabel]) =>
                        jsx(
                          'button',
                          {
                            type: 'button',
                            className: 'op-pill-tab',
                            'aria-selected': subView === vId,
                            onClick: () => setSubView(vId),
                            children: vLabel
                          },
                          vId
                        )
                      )
                    })
                  ]
                }),

                /* ── SUBVIEW A: THE STORY READOUT (Default) ── */
                subView === 'readout' &&
                  jsxs('div', {
                    style: { display: 'flex', flexDirection: 'column', gap: 18 },
                    children: [
                      /* Drift Strip (if anything changed since last run) */
                      (() => {
                        const drift = driftByLens[activeLensId]
                        if (!drift) return null
                        const newList = drift.newFindings || []
                        const resList = drift.resolvedFindings || []
                        if (!newList.length && !resList.length) return null
                        return jsxs('div', {
                          style: {
                            padding: '10px 16px',
                            borderRadius: 12,
                            background: 'var(--op-sage-bg)',
                            border: '1px solid var(--op-sage-border)',
                            fontSize: 13,
                            display: 'flex',
                            flexWrap: 'wrap',
                            gap: 12,
                            alignItems: 'center'
                          },
                          children: [
                            jsx('strong', { style: { color: 'var(--op-sage-ink)' }, children: 'Since your last check:' }),
                            resList.length > 0 &&
                              jsx('span', {
                                style: { color: 'var(--op-sage-ink)', fontWeight: 600 },
                                children: `\u2713 ${resList.length} item${resList.length === 1 ? '' : 's'} resolved`
                              }),
                            newList.length > 0 &&
                              jsx('span', {
                                style: { color: 'var(--op-amber-ink)', fontWeight: 600 },
                                children: `${newList.length} new item${newList.length === 1 ? '' : 's'} spotted`
                              })
                          ]
                        })
                      })(),

                      /* Hero Takeaway Card ("A mirror, not a score") */
                      jsxs('div', {
                        className: 'op-card',
                        style: { display: 'grid', gap: 18 },
                        children: [
                          jsxs('div', {
                            style: { display: 'grid', gap: 6 },
                            children: [
                              jsxs('div', {
                                style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 },
                                children: [
                                  jsx('span', {
                                    className: 'op-badge op-badge-neutral',
                                    children: `${activeLensMeta.who} \u00B7 ${currentReport.phase === 'local' ? 'Offline check' : 'Local + public web'}`
                                  }),
                                  ro.knownFor && ro.knownFor.length > 0 &&
                                    jsx('span', {
                                      style: { fontSize: 12, color: 'var(--op-ink-muted)' },
                                      children: `Comes across strongest in: ${ro.knownFor.slice(0, 4).join(', ')}`
                                    })
                                ]
                              }),
                              jsx('h2', {
                                style: { margin: '4px 0 0', fontSize: 22, fontWeight: 700, letterSpacing: '-0.025em', lineHeight: 1.3 },
                                children: currentReport.inferredSummary
                              })
                            ]
                          }),

                          /* How you want to come across */
                          jsxs('div', {
                            className: 'op-card-subtle',
                            style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 },
                            children: [
                              jsxs('div', {
                                style: { fontSize: 13 },
                                children: [
                                  jsx('span', { style: { color: 'var(--op-ink-muted)' }, children: 'Your goal: ' }),
                                  jsx('strong', { children: currentReport.intendedSignal })
                                ]
                              }),
                              jsx('button', {
                                type: 'button',
                                className: 'op-btn op-btn-sm',
                                onClick: () => setSubView('simulator'),
                                children: 'Change goal or test a bio draft'
                              })
                            ]
                          }),

                          /* First-Impression Gut Reads (Generous vs Skeptical) */
                          activeAudienceRead &&
                            (activeAudienceRead.generous || activeAudienceRead.skeptical || activeAudienceRead.text) &&
                            jsxs('div', {
                              style: { display: 'grid', gap: 10 },
                              children: [
                                jsx('div', {
                                  style: { fontSize: 12, fontWeight: 600, color: 'var(--op-ink-muted)' },
                                  children: activeLensMeta.readHeading
                                }),
                                activeAudienceRead.generous || activeAudienceRead.skeptical
                                  ? jsxs('div', {
                                      style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 12 },
                                      children: [
                                        activeAudienceRead.generous &&
                                          jsxs('div', {
                                            style: {
                                              padding: 16,
                                              borderRadius: 12,
                                              background: 'var(--op-sage-bg)',
                                              border: '1px solid var(--op-sage-border)',
                                              display: 'grid',
                                              gap: 6
                                            },
                                            children: [
                                              jsx('div', {
                                                style: { fontSize: 11, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.05em', color: 'var(--op-sage-ink)' },
                                                children: 'On a generous read'
                                              }),
                                              jsx('div', { style: { fontSize: 13.5, color: 'var(--op-ink)' }, children: activeAudienceRead.generous })
                                            ]
                                          }),
                                        activeAudienceRead.skeptical &&
                                          jsxs('div', {
                                            style: {
                                              padding: 16,
                                              borderRadius: 12,
                                              background: 'var(--op-amber-bg)',
                                              border: '1px solid var(--op-amber-border)',
                                              display: 'grid',
                                              gap: 6
                                            },
                                            children: [
                                              jsx('div', {
                                                style: { fontSize: 11, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.05em', color: 'var(--op-amber-ink)' },
                                                children: 'On a rushed or skeptical read'
                                              }),
                                              jsx('div', { style: { fontSize: 13.5, color: 'var(--op-ink)' }, children: activeAudienceRead.skeptical })
                                            ]
                                          })
                                      ]
                                    })
                                  : jsx('div', {
                                      className: 'op-card-subtle',
                                      style: { fontSize: 13.5 },
                                      children: activeAudienceRead.text
                                    })
                              ]
                            })
                        ]
                      }),

                      /* Are these you? (Friendly inline prompt when matching usernames appear) */
                      possibleProfiles.length > 0 &&
                        jsxs('div', {
                          className: 'op-card',
                          style: { display: 'grid', gap: 12 },
                          children: [
                            jsxs('div', {
                              children: [
                                jsx('div', { style: { fontWeight: 700, fontSize: 15 }, children: 'Are any of these accounts yours?' }),
                                jsx('div', {
                                  style: { fontSize: 13, color: 'var(--op-ink-muted)' },
                                  children: 'They share a username with you. Optic never includes an account unless you confirm it.'
                                })
                              ]
                            }),
                            jsx('div', {
                              style: { display: 'grid', gap: 8 },
                              children: possibleProfiles.slice(0, 6).map((p, idx) => {
                                const key = `${p.platform}:${String(p.target || '').replace(/^@/, '')}`.toLowerCase()
                                const ans = answered[key]
                                return jsxs(
                                  'div',
                                  {
                                    className: 'op-card-subtle',
                                    style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, padding: '10px 14px' },
                                    children: [
                                      jsxs('div', {
                                        style: { fontSize: 13 },
                                        children: [
                                          jsx('strong', { children: `${p.platform} ${p.target}` }),
                                          p.url &&
                                            jsx('a', {
                                              href: p.url,
                                              target: '_blank',
                                              rel: 'noopener noreferrer',
                                              style: { marginLeft: 8, color: 'var(--op-ink-muted)', fontSize: 12 },
                                              children: 'View profile \u2197'
                                            })
                                        ]
                                      }),
                                      ans
                                        ? jsx('span', {
                                            className: 'op-badge op-badge-sage',
                                            children: ans === 'yes' ? 'Confirmed yours' : 'Skipped'
                                          })
                                        : jsxs('div', {
                                            style: { display: 'flex', gap: 6 },
                                            children: [
                                              jsx('button', {
                                                type: 'button',
                                                className: 'op-btn op-btn-sm',
                                                onClick: () => answerProfile(p.platform, p.target, true),
                                                children: 'Yes, mine'
                                              }),
                                              jsx('button', {
                                                type: 'button',
                                                className: 'op-btn op-btn-sm',
                                                onClick: () => answerProfile(p.platform, p.target, false),
                                                children: 'Not me'
                                              })
                                            ]
                                          })
                                    ]
                                  },
                                  `${p.platform}-${p.target}-${idx}`
                                )
                              })
                            })
                          ]
                        }),

                      /* ── WHAT TO FIX FIRST (Human Action Cards, zero spreadsheet tables!) ── */
                      jsxs('div', {
                        style: { display: 'grid', gap: 10 },
                        children: [
                          jsx('h3', {
                            className: 'op-section-title',
                            children:
                              activeFixItems.length > 0
                                ? `What to fix first (${activeFixItems.length})`
                                : 'What to fix first'
                          }),

                          activeFixItems.length === 0
                            ? jsx('div', {
                                className: 'op-card',
                                style: { color: 'var(--op-sage-ink)', background: 'var(--op-sage-bg)', borderColor: 'var(--op-sage-border)', fontWeight: 500 },
                                children: completedFixItems.length
                                  ? `All ${completedFixItems.length} item${completedFixItems.length === 1 ? '' : 's'} handled. Run a fresh check anytime to verify your updates.`
                                  : 'Nothing urgent stood out in the places Optic checked.'
                              })
                            : activeFixItems.map(item =>
                                jsxs(
                                  'div',
                                  {
                                    className: 'op-card',
                                    style: { display: 'grid', gap: 10, padding: '18px 20px' },
                                    children: [
                                      jsxs('div', {
                                        style: { display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' },
                                        children: [
                                          jsx('span', {
                                            className: `op-badge ${item.priority === 'high' ? 'op-badge-rose' : 'op-badge-amber'}`,
                                            children: item.priority === 'high' ? 'Fix first' : 'Worth a look'
                                          }),
                                          item.platform &&
                                            jsx('span', {
                                              style: { fontSize: 12, color: 'var(--op-ink-muted)', fontWeight: 500 },
                                              children: item.platform
                                            })
                                        ]
                                      }),
                                      jsx('div', { style: { fontWeight: 700, fontSize: 15.5 }, children: item.title }),
                                      item.why &&
                                        jsx('div', { style: { fontSize: 13.5, color: 'var(--op-ink-muted)' }, children: item.why }),
                                      item.how &&
                                        jsxs('div', {
                                          style: { fontSize: 13, color: 'var(--op-ink)', background: '#FAF9F6', padding: '9px 12px', borderRadius: 9, border: '1px solid var(--op-border)' },
                                          children: [jsx('strong', { children: 'Next step: ' }), item.how]
                                        }),
                                      jsxs('div', {
                                        style: { display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginTop: 2 },
                                        children: [
                                          jsx('button', {
                                            type: 'button',
                                            className: 'op-btn op-btn-primary op-btn-sm',
                                            onClick: () => handleDispatchFindingToHermes(item, item.platform),
                                            children: 'Fix with Hermes'
                                          }),
                                          jsx('button', {
                                            type: 'button',
                                            className: 'op-btn op-btn-sage op-btn-sm',
                                            onClick: () => handleSetResolution(item, 'fixed'),
                                            children: '\u2713 Mark done'
                                          }),
                                          jsx('button', {
                                            type: 'button',
                                            className: 'op-btn op-btn-sm',
                                            style: { color: 'var(--op-ink-muted)' },
                                            onClick: () => handleSetResolution(item, 'ignored'),
                                            children: 'Dismiss'
                                          })
                                        ]
                                      })
                                    ]
                                  },
                                  item.id
                                )
                              ),

                          completedFixItems.length > 0 &&
                            jsxs('div', {
                              children: [
                                jsx('button', {
                                  type: 'button',
                                  className: 'op-btn op-btn-sm',
                                  onClick: () => setShowResolved(v => !v),
                                  children: showResolved
                                    ? `Hide completed (${completedFixItems.length})`
                                    : `Show completed or dismissed (${completedFixItems.length})`
                                }),
                                showResolved &&
                                  jsx('div', {
                                    className: 'op-card-subtle',
                                    style: { marginTop: 8, display: 'grid', gap: 6 },
                                    children: completedFixItems.map(item =>
                                      jsxs(
                                        'div',
                                        {
                                          style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, fontSize: 13 },
                                          children: [
                                            jsx('span', { style: { color: 'var(--op-ink-muted)', textDecoration: 'line-through' }, children: item.title }),
                                            jsx('button', {
                                              type: 'button',
                                              className: 'op-btn op-btn-sm',
                                              onClick: () => handleSetResolution(item, 'open'),
                                              children: 'Undo'
                                            })
                                          ]
                                        },
                                        item.id
                                      )
                                    )
                                  })
                              ]
                            })
                        ]
                      }),

                      /* ── TWO-COLUMN ENCOURAGEMENT: What's Working + Ways to Strengthen ── */
                      ((ro.working || []).length > 0 || (currentReport.signalUpgrades || []).length > 0) &&
                        jsxs('div', {
                          style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(290px, 1fr))', gap: 14 },
                          children: [
                            (ro.working || []).length > 0 &&
                              jsxs('div', {
                                className: 'op-card',
                                style: { display: 'grid', gap: 10, alignContent: 'start' },
                                children: [
                                  jsx('div', { style: { fontWeight: 700, fontSize: 15, color: 'var(--op-sage-ink)' }, children: 'Already working in your favor' }),
                                  ...ro.working.map((w, i) =>
                                    jsxs(
                                      'div',
                                      {
                                        style: { display: 'flex', gap: 8, fontSize: 13.5 },
                                        children: [
                                          jsx('span', { style: { color: 'var(--op-sage-ink)', fontWeight: 700 }, children: '\u2713' }),
                                          jsx('span', { children: w })
                                        ]
                                      },
                                      i
                                    )
                                  )
                                ]
                              }),

                            (currentReport.signalUpgrades || []).length > 0 &&
                              jsxs('div', {
                                className: 'op-card',
                                style: { display: 'grid', gap: 12, alignContent: 'start' },
                                children: [
                                  jsx('div', { style: { fontWeight: 700, fontSize: 15 }, children: 'Easy ways to strengthen your story' }),
                                  ...(currentReport.signalUpgrades || []).map(item =>
                                    jsxs(
                                      'div',
                                      {
                                        style: { display: 'grid', gap: 4 },
                                        children: [
                                          jsx('div', { style: { fontWeight: 600, fontSize: 13.5 }, children: item.title }),
                                          jsx('div', { style: { fontSize: 13, color: 'var(--op-ink-muted)' }, children: item.rationale }),
                                          item.suggestedRewrite &&
                                            jsxs('div', {
                                              className: 'op-card-subtle',
                                              style: { marginTop: 4, fontSize: 12.5, display: 'grid', gap: 6 },
                                              children: [
                                                jsx('div', { children: item.suggestedRewrite }),
                                                jsx('div', {
                                                  children: jsx('button', {
                                                    type: 'button',
                                                    className: 'op-btn op-btn-sm',
                                                    onClick: () => copyToClipboard(item.suggestedRewrite, 'draft wording'),
                                                    children: 'Copy wording'
                                                  })
                                                })
                                              ]
                                            })
                                        ]
                                      },
                                      item.id
                                    )
                                  )
                                ]
                              })
                          ]
                        }),

                      /* What a stranger can chain together (when relevant) */
                      (ro.connectable || []).length > 0 &&
                        jsxs('div', {
                          className: 'op-card',
                          style: { display: 'grid', gap: 8 },
                          children: [
                            jsx('div', { style: { fontWeight: 700, fontSize: 15 }, children: 'How someone could connect the dots' }),
                            ...(ro.connectable || []).map((c, i) =>
                              jsx(
                                'div',
                                {
                                  className: 'op-card-subtle',
                                  style: { fontSize: 13, padding: '10px 14px' },
                                  children: (c.steps || []).join('  \u2192  ')
                                },
                                i
                              )
                            )
                          ]
                        }),

                      /* Visa 5-year account checklist (Visa lens only) */
                      (ro.accountsToList || []).length > 0 &&
                        jsxs('div', {
                          className: 'op-card',
                          style: { display: 'grid', gap: 10 },
                          children: [
                            jsxs('div', {
                              style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 },
                              children: [
                                jsx('div', { style: { fontWeight: 700, fontSize: 15 }, children: 'Accounts Optic found for your 5-year checklist' }),
                                jsx('button', {
                                  type: 'button',
                                  className: 'op-btn op-btn-sm',
                                  onClick: () =>
                                    copyToClipboard(
                                      ro.accountsToList.map(a => `${a.platform}: ${a.handle}`).join('\n'),
                                      'account list'
                                    ),
                                  children: 'Copy list'
                                })
                              ]
                            }),
                            jsx('div', {
                              style: { display: 'flex', flexWrap: 'wrap', gap: 8 },
                              children: ro.accountsToList.map((a, i) =>
                                jsx(
                                  'span',
                                  { className: 'op-badge op-badge-neutral', style: { fontSize: 12.5, padding: '5px 11px' }, children: `${a.platform}: ${a.handle}` },
                                  i
                                )
                              )
                            }),
                            jsx('div', {
                              style: { fontSize: 12, color: 'var(--op-ink-muted)' },
                              children: 'Forms like DS-160 ask for every social handle used in the past 5 years. Double-check this list is complete (informational only, not legal advice).'
                            })
                          ]
                        }),

                      /* Secret / Data-Broker Opt-Out Actions */
                      ro.remediation &&
                        jsx(PrivacyOptOutPanel, {
                          remediation: ro.remediation,
                          lens: activeLensId,
                          onDispatchPrompt: (t, p) => dispatchHermesSession(t, p).catch(e => setErrorMsg(e?.message || String(e))),
                          onCopy: copyToClipboard
                        }),

                      /* Quiet Bottom Actions */
                      jsxs('div', {
                        style: { display: 'flex', flexWrap: 'wrap', gap: 10, paddingTop: 4 },
                        children: [
                          jsx('button', {
                            type: 'button',
                            className: 'op-btn op-btn-primary',
                            onClick: () => openRepairChatInHermes(currentReport).catch(e => setErrorMsg(e?.message || String(e))),
                            children: 'Work through fixes in Hermes Chat'
                          }),
                          currentMarkdown &&
                            jsx('button', {
                              type: 'button',
                              className: 'op-btn',
                              onClick: () => copyToClipboard(currentMarkdown, 'readout'),
                              children: 'Copy readout as text'
                            })
                        ]
                      })
                    ]
                  }),

                /* ── SUBVIEW B: WHAT-IF SIGNAL SIMULATOR (Test a Draft) ── */
                subView === 'simulator' &&
                  (() => {
                    const simVal =
                      simSignalByLens[activeLensId] !== undefined
                        ? simSignalByLens[activeLensId]
                        : currentReport.intendedSignal || ''
                    const draftVal = simDraftByLens[activeLensId] || ''
                    const simRes = simResultByLens[activeLensId] || null
                    return jsxs('div', {
                      className: 'op-card',
                      style: { display: 'grid', gap: 16 },
                      children: [
                        jsxs('div', {
                          children: [
                            jsx('div', { style: { fontWeight: 700, fontSize: 17 }, children: 'What-If Signal Simulator' }),
                            jsx('div', {
                              style: { fontSize: 13.5, color: 'var(--op-ink-muted)' },
                              children:
                                'Test a new headline, bio, or project blurb privately here to see how your readout shifts before you change your real profiles.'
                            })
                          ]
                        }),

                        jsxs('div', {
                          style: { display: 'grid', gap: 6 },
                          children: [
                            jsx('label', { style: { fontSize: 13, fontWeight: 600 }, children: 'How do you want to come across?' }),
                            jsx('input', {
                              className: 'op-input',
                              value: simVal,
                              onChange: e => setSimSignalByLens(prev => ({ ...prev, [activeLensId]: e.target.value })),
                              placeholder: 'e.g. Senior product engineer who ships fast, reliable web apps'
                            })
                          ]
                        }),

                        jsxs('div', {
                          style: { display: 'grid', gap: 6 },
                          children: [
                            jsx('label', {
                              style: { fontSize: 13, fontWeight: 600 },
                              children: 'Draft bio, headline, or updated project summary to test:'
                            }),
                            jsx('textarea', {
                              className: 'op-input',
                              rows: 4,
                              style: { resize: 'vertical' },
                              value: draftVal,
                              onChange: e => setSimDraftByLens(prev => ({ ...prev, [activeLensId]: e.target.value })),
                              placeholder: 'Paste a new LinkedIn headline, GitHub bio, or project README summary...'
                            })
                          ]
                        }),

                        jsxs('div', {
                          style: { display: 'flex', flexWrap: 'wrap', gap: 10 },
                          children: [
                            jsx('button', {
                              type: 'button',
                              className: 'op-btn op-btn-primary',
                              disabled: simRunning,
                              onClick: handleRunSimulation,
                              children: simRunning ? 'Previewing...' : 'Preview how this reads'
                            }),
                            draftVal.trim() &&
                              jsx('button', {
                                type: 'button',
                                className: 'op-btn',
                                onClick: () =>
                                  dispatchHermesSession(
                                    `Optic · Polish ${activeLensMeta.label} Bio`,
                                    `Help me refine and apply this draft across my profiles:\n\nGoal: ${simVal}\nDraft:\n${draftVal}`
                                  ).catch(e => setErrorMsg(e?.message || String(e))),
                                children: 'Polish & apply with Hermes'
                              })
                          ]
                        }),

                        simRes?.simulatedReport &&
                          jsxs('div', {
                            className: 'op-card-subtle',
                            style: { display: 'grid', gap: 10, padding: 18 },
                            children: [
                              jsx('div', {
                                style: { fontSize: 11, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.05em', color: 'var(--op-sage-ink)' },
                                children: 'Preview with your draft & completed fixes'
                              }),
                              jsx('div', {
                                style: { fontSize: 17, fontWeight: 700 },
                                children: simRes.simulatedReport.inferredSummary
                              }),
                              simRes.audienceRead &&
                                (simRes.audienceRead.generous || simRes.audienceRead.skeptical) &&
                                jsxs('div', {
                                  style: { display: 'grid', gap: 6, fontSize: 13.5 },
                                  children: [
                                    simRes.audienceRead.generous &&
                                      jsxs('div', { children: [jsx('strong', { children: 'Generous read: ' }), simRes.audienceRead.generous] }),
                                    simRes.audienceRead.skeptical &&
                                      jsxs('div', { children: [jsx('strong', { children: 'Skeptical read: ' }), simRes.audienceRead.skeptical] })
                                  ]
                                })
                            ]
                          })
                      ]
                    })
                  })(),

                /* ── SUBVIEW C: CONNECTION MAP ── */
                subView === 'map' &&
                  (currentReport.footprintSketch && (currentReport.footprintSketch.nodes || []).length > 0
                    ? jsx(FootprintMap, {
                        sketch: currentReport.footprintSketch,
                        onDispatchPrompt: (t, p) => dispatchHermesSession(t, p).catch(e => setErrorMsg(e?.message || String(e)))
                      })
                    : jsx('div', {
                        className: 'op-card',
                        children: 'Run a check to see how your accounts, projects, and findings connect.'
                      })),

                /* ── SUBVIEW D: ACCOUNTS, FOLDERS & PRIVACY ── */
                subView === 'privacy' &&
                  jsxs('div', {
                    style: { display: 'grid', gap: 16 },
                    children: [
                      /* Check Settings */
                      jsxs('div', {
                        className: 'op-card',
                        style: { display: 'grid', gap: 14 },
                        children: [
                          jsx('div', { style: { fontWeight: 700, fontSize: 16 }, children: 'Check settings' }),
                          renderConsentControls(),
                          jsxs('div', {
                            style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10 },
                            children: [
                              jsx('input', {
                                className: 'op-input',
                                value: extraHandles,
                                onChange: e => setExtraHandles(e.target.value),
                                placeholder: 'Extra handles (e.g. github:you, reddit:you)'
                              }),
                              jsx('input', {
                                className: 'op-input',
                                value: extraWebsite,
                                onChange: e => setExtraWebsite(e.target.value),
                                placeholder: 'Personal website (e.g. https://you.dev)'
                              }),
                              jsx('input', {
                                className: 'op-input',
                                value: extraEmails,
                                onChange: e => setExtraEmails(e.target.value),
                                placeholder: 'Email to check on Gravatar (optional)'
                              })
                            ]
                          }),
                          extraEmails.trim() &&
                            jsxs('label', {
                              className: 'op-check',
                              role: 'checkbox',
                              tabIndex: 0,
                              'aria-checked': checkBreaches,
                              onClick: () => setCheckBreaches(v => !v),
                              children: [
                                jsx('span', { className: 'op-check-box', children: checkBreaches ? '\u2713' : '' }),
                                jsx('span', { children: 'Also check public breach lists for this email (XposedOrNot)' })
                              ]
                            })
                        ]
                      }),

                      /* Privacy Receipt & Checked Accounts */
                      jsxs('div', {
                        className: 'op-card',
                        style: { display: 'grid', gap: 12 },
                        children: [
                          jsx('div', { style: { fontWeight: 700, fontSize: 16 }, children: 'Privacy guarantee & accounts checked' }),
                          purgeReceipt &&
                            jsx('div', {
                              style: {
                                padding: '12px 14px',
                                borderRadius: 10,
                                background: 'var(--op-sage-bg)',
                                border: '1px solid var(--op-sage-border)',
                                color: 'var(--op-sage-ink)',
                                fontSize: 13
                              },
                              children:
                                'Verified local cleanup: temporary working copies of your local files were encrypted and their one-time key was destroyed before checking public websites. Your own files were never modified.'
                            }),
                          jsxs('div', {
                            style: { fontSize: 13, display: 'grid', gap: 6 },
                            children: [
                              jsxs('div', {
                                children: [
                                  jsx('strong', { children: 'Confirmed accounts: ' }),
                                  detectedHandles.length
                                    ? detectedHandles.map(h => `${h.platform} @${h.handle}`).join(' \u00B7 ')
                                    : 'None confirmed yet'
                                ]
                              }),
                              jsxs('div', {
                                children: [
                                  jsx('strong', { children: 'Websites: ' }),
                                  detectedWebsites.length ? detectedWebsites.join(' \u00B7 ') : 'None added'
                                ]
                              }),
                              coverage &&
                                jsx('div', {
                                  style: { color: 'var(--op-ink-muted)' },
                                  children: `Last public check: ${coverage.ok} source(s) answered, ${coverage.notFound} not found, ${coverage.unavailable} unavailable.`
                                })
                            ]
                          })
                        ]
                      }),

                      /* Local Folders */
                      jsxs('div', {
                        className: 'op-card',
                        style: { display: 'grid', gap: 12 },
                        children: [
                          jsxs('div', {
                            children: [
                              jsx('div', { style: { fontWeight: 700, fontSize: 16 }, children: 'Folders Optic reads offline' }),
                              jsx('div', {
                                style: { fontSize: 13, color: 'var(--op-ink-muted)' },
                                children: 'Drop a resume, LinkedIn export, or social archive ZIP into one of these folders — or add another folder below.'
                              })
                            ]
                          }),
                          jsx('div', {
                            style: { display: 'grid', gap: 6 },
                            children: (scope?.allowedRoots || []).map(r =>
                              jsxs(
                                'div',
                                {
                                  className: 'op-card-subtle',
                                  style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, padding: '10px 14px', fontSize: 13 },
                                  children: [
                                    jsxs('div', {
                                      children: [
                                        jsx('strong', { children: r.label }),
                                        jsx('span', { style: { marginLeft: 10, fontFamily: 'var(--op-mono)', fontSize: 12, color: 'var(--op-ink-muted)' }, children: r.path })
                                      ]
                                    }),
                                    extraScopeSet.has(r.path) &&
                                      jsx('button', {
                                        type: 'button',
                                        className: 'op-btn op-btn-sm',
                                        onClick: () => handleRemoveScopeFolder(r.path),
                                        children: 'Remove'
                                      })
                                  ]
                                },
                                r.path
                              )
                            )
                          }),
                          jsxs('div', {
                            style: { display: 'flex', gap: 8 },
                            children: [
                              jsx('input', {
                                className: 'op-input',
                                value: newScopePath,
                                onChange: e => setNewScopePath(e.target.value),
                                onKeyDown: e => {
                                  if (e.key === 'Enter') handleAddScopeFolder()
                                },
                                placeholder: 'Add folder path (e.g. ~/Documents/Career)'
                              }),
                              jsx('button', {
                                type: 'button',
                                className: 'op-btn',
                                style: { whiteSpace: 'nowrap' },
                                onClick: handleAddScopeFolder,
                                children: 'Add folder'
                              })
                            ]
                          })
                        ]
                      }),

                      /* Start Fresh / Delete Saved Data */
                      jsxs('div', {
                        className: 'op-card',
                        style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 },
                        children: [
                          jsxs('div', {
                            children: [
                              jsx('div', { style: { fontWeight: 700, fontSize: 15 }, children: 'Delete saved Optic data' }),
                              jsx('div', { style: { fontSize: 13, color: 'var(--op-ink-muted)' }, children: 'Erases saved readouts, remembered accounts, and completed-item history from this computer.' })
                            ]
                          }),
                          jsx('button', {
                            type: 'button',
                            className: confirmClear ? 'op-btn op-btn-danger' : 'op-btn',
                            disabled: isRunning,
                            onClick: handleWipe,
                            children: confirmClear ? 'Click again to erase everything' : 'Erase saved data'
                          })
                        ]
                      })
                    ]
                  })
              ]
            })
        ]
      })
    ]
  })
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
      render: () => jsx(OpticHumanApp, { ctx })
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
