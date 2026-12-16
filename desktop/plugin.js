/**
 * Optic for Hermes — Local-First Personal Footprint Mirror (React95 / Win95-98 UI)
 *
 * Authentic React95 visual primitives inside Hermes Desktop's `@hermes/plugin-sdk`
 * + `react` ESM sandbox:
 * - Raised 3D bevel Window + classic Win95 gradient title bar
 * - Transparent 3-step privacy flow:
 *     1. Local Read (Offline) -> 2. Local Cleanup (Verified) -> 3. Public Check
 * - Four audience lenses: Career, Founder, Visa, Privacy
 * - Local audience perspective engine runs automatically behind the scenes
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
    label: 'Career',
    subtitle: 'How a technical recruiter or hiring manager reads your footprint',
    readHeading: "Recruiter's First Read"
  },
  {
    id: 'founder',
    label: 'Founder',
    subtitle: 'How an early-stage investor or enterprise buyer reads your footprint',
    readHeading: "Investor's First Read"
  },
  {
    id: 'visa',
    label: 'Visa',
    subtitle: 'Factual timeline consistency & 5-year public handle check',
    readHeading: "Consistency Reviewer's Read"
  },
  {
    id: 'shadow',
    label: 'Privacy',
    subtitle: 'What an uninvited stranger can link or piece together publicly',
    readHeading: "Stranger's First Read"
  }
]

const LENS_BY_ID = Object.fromEntries(LENS_TABS.map(t => [t.id, t]))

const TOPOLOGY_LANES = [
  { id: 'identity', title: 'IDENTITIES & ACCOUNTS', x: 16, w: 214, accent: '#55ffff', fill: '#0b2230' },
  { id: 'surface', title: 'SURFACES & PROOF', x: 254, w: 214, accent: '#82b1ff', fill: '#101d36' },
  { id: 'signal', title: 'DEMONSTRATED SIGNAL', x: 492, w: 214, accent: '#55ff88', fill: '#0d2618' },
  { id: 'exposure', title: 'EXPOSURES & FRICTION', x: 730, w: 214, accent: '#ff6b6b', fill: '#2c1115' }
]

const REL_LABELS = {
  owns: 'owns',
  same_handle: 'reuses username with',
  links_to: 'links directly to',
  authored_by: 'authored by',
  claims: 'asserts claim',
  demonstrates: 'demonstrates skill',
  supports: 'backs positioning',
  contradicts: 'contradicts',
  exposes: 'exposes',
  evidences: 'triggers finding'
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
  const [filterMode, setFilterMode] = useState('all') // 'all' | 'risk' | 'proof'

  const rawNodes = (sketch && sketch.nodes) || []
  const rawEdges = (sketch && sketch.edges) || []

  // Client-side cleanup & edge-bridging so even previously saved reports render clean & deduplicated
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

  // Filter by mode
  const modeFiltered = baseNodes.filter(n => {
    if (filterMode === 'risk') return n.lane === 'identity' || n.lane === 'surface' || n.lane === 'exposure'
    if (filterMode === 'proof') return n.lane === 'identity' || n.lane === 'surface' || n.lane === 'signal'
    return true
  })

  // Cap per lane so columns remain balanced & readable
  const byLane = { identity: [], surface: [], signal: [], exposure: [] }
  for (const n of modeFiltered) {
    if (byLane[n.lane] && byLane[n.lane].length < 9) byLane[n.lane].push(n)
  }

  const keptNodes = [
    ...byLane.identity,
    ...byLane.surface,
    ...byLane.signal,
    ...byLane.exposure
  ]
  const keptSet = new Set(keptNodes.map(n => n.id))

  // Build direct + 1-hop bridged edges across dropped plumbing nodes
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
  const rowH = 38
  const topPad = 48
  const svgW = 960
  const svgH = Math.max(230, topPad + maxRows * rowH + 22)

  // Assign exact non-overlapping coordinates per lane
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
        boxH: 30,
        accent: lane.accent,
        fill: lane.fill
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
          const verb = REL_LABELS[e.rel] || e.rel
          return {
            dir: e.src === selectedNode.id ? 'out' : 'in',
            verb,
            other
          }
        })
        .filter(Boolean)
    : []

  return jsxs('fieldset', {
    className: 'r95-group',
    children: [
      jsx('legend', { children: `Footprint Topology (${placed.length} nodes · ${edges.length} links)` }),
      jsxs('div', {
        style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6, marginBottom: 6 },
        children: [
          jsxs('div', {
            style: { display: 'flex', gap: 4, flexWrap: 'wrap' },
            children: [
              [
                ['all', 'All Topology'],
                ['risk', 'Exposures & Linkage'],
                ['proof', 'Proof & Skills']
              ].map(([mId, mLabel]) =>
                jsx(
                  'button',
                  {
                    type: 'button',
                    className: 'r95-btn',
                    style: {
                      minHeight: 22,
                      padding: '1px 8px',
                      fontSize: 11,
                      background: filterMode === mId ? '#060084' : undefined,
                      color: filterMode === mId ? '#fff' : undefined
                    },
                    onClick: () => {
                      setFilterMode(mId)
                      setSelectedId(null)
                    },
                    children: mLabel
                  },
                  mId
                )
              )
            ]
          }),
          jsxs('div', {
            style: { display: 'flex', gap: 8, alignItems: 'center', fontSize: 11, color: '#333' },
            children: [
              jsx('span', { children: 'Hover or click any node to trace how identities connect to proof & exposures.' }),
              selectedNode &&
                jsx('button', {
                  type: 'button',
                  className: 'r95-btn',
                  style: { minHeight: 20, padding: '0 6px', fontSize: 10 },
                  onClick: () => setSelectedId(null),
                  children: 'Clear Focus'
                })
            ]
          })
        ]
      }),

      /* ── High-Contrast 4-Lane CRT Topology Board ── */
      jsx('div', {
        className: 'r95-crt',
        style: { padding: 8, overflowX: 'auto' },
        children: jsx('svg', {
          viewBox: `0 0 ${svgW} ${svgH}`,
          width: '100%',
          style: { minWidth: 680, display: 'block' },
          role: 'img',
          'aria-label': 'Footprint topology map',
          children: [
            /* Column headers & subtle lane guides */
            ...TOPOLOGY_LANES.map(lane =>
              jsxs(
                'g',
                {
                  children: [
                    jsx('rect', {
                      x: lane.x - 4,
                      y: 8,
                      width: lane.w + 8,
                      height: svgH - 16,
                      fill: 'rgba(255,255,255,0.025)',
                      stroke: 'rgba(255,255,255,0.08)',
                      strokeWidth: 1
                    }),
                    jsx('text', {
                      x: lane.x + 6,
                      y: 26,
                      fill: lane.accent,
                      fontSize: 10,
                      fontWeight: 700,
                      fontFamily: 'var(--r95-mono)',
                      children: `${lane.title} (${(byLane[lane.id] || []).length})`
                    }),
                    jsx('line', {
                      x1: lane.x,
                      y1: 34,
                      x2: lane.x + lane.w,
                      y2: 34,
                      stroke: lane.accent,
                      strokeOpacity: 0.35,
                      strokeWidth: 1
                    })
                  ]
                },
                `lane-${lane.id}`
              )
            ),

            /* Smooth Bezier Edges */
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
                const arcOffset = a.colIndex <= 1 ? -22 : 22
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
                  ? '#ff6b6b'
                  : '#55ffff'
                : riskEdge
                  ? 'rgba(255,107,107,0.42)'
                  : 'rgba(130,177,255,0.34)'
              return jsx(
                'path',
                {
                  d: dPath,
                  fill: 'none',
                  stroke: strokeColor,
                  strokeWidth: isHot ? 2.2 : 1.15,
                  strokeOpacity: isDim ? 0.12 : 1
                },
                `edge-${i}`
              )
            }),

            /* Clean Non-Overlapping Pill Nodes */
            ...placed.map(node => {
              const isSelected = selectedId === node.id
              const isConnected = !focusId || connectedIds.has(node.id)
              const shortText =
                node.cleanLabel.length > 26 ? `${node.cleanLabel.slice(0, 25)}\u2026` : node.cleanLabel
              return jsxs(
                'g',
                {
                  style: { cursor: 'pointer', opacity: isConnected ? 1 : 0.24 },
                  onMouseEnter: () => setHoveredId(node.id),
                  onMouseLeave: () => setHoveredId(prev => (prev === node.id ? null : prev)),
                  onClick: () => setSelectedId(prev => (prev === node.id ? null : node.id)),
                  children: [
                    jsx('title', { children: `${node.type}: ${node.cleanLabel}` }),
                    jsx('rect', {
                      x: node.boxX,
                      y: node.boxY,
                      width: node.boxW,
                      height: node.boxH,
                      fill: isSelected ? '#1a3568' : node.fill,
                      stroke: isSelected ? '#ffff55' : node.accent,
                      strokeWidth: isSelected ? 2 : 1.1
                    }),
                    jsx('circle', {
                      cx: node.boxX + 11,
                      cy: node.boxY + node.boxH / 2,
                      r: 3.5,
                      fill: isSelected ? '#ffff55' : node.accent
                    }),
                    jsx('text', {
                      x: node.boxX + 20,
                      y: node.boxY + 19,
                      fill: isSelected ? '#ffff55' : '#f2f5ff',
                      fontSize: 11,
                      fontFamily: 'var(--r95-mono)',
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

      /* ── Selected Node Inspector Drawer ── */
      selectedNode &&
        jsxs('div', {
          className: 'r95-well',
          style: { marginTop: 6, fontSize: 12, display: 'grid', gap: 6, background: '#f5f8ff' },
          children: [
            jsxs('div', {
              style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 },
              children: [
                jsxs('div', {
                  children: [
                    jsx('span', {
                      className: 'r95-badge',
                      style: {
                        background: selectedNode.lane === 'exposure' ? '#990000' : '#060084',
                        color: '#fff',
                        marginRight: 6
                      },
                      children: selectedNode.type
                    }),
                    jsx('strong', { children: selectedNode.cleanLabel })
                  ]
                }),
                onDispatchPrompt &&
                  jsx('button', {
                    type: 'button',
                    className: 'r95-btn r95-btn--primary',
                    style: { minHeight: 22, padding: '1px 8px', fontSize: 11 },
                    onClick: () =>
                      onDispatchPrompt(
                        `Optic Topology · ${selectedNode.cleanLabel.slice(0, 42)}`,
                        `In my Optic footprint topology, inspect "${selectedNode.cleanLabel}" (${selectedNode.type}) and its connected surfaces (${selectedConnections
                          .map(c => `${c.verb} ${c.other.cleanLabel}`)
                          .join('; ')}). Tell me what an external reviewer infers from this chain and help me clean up or strengthen it.`
                      ),
                    children:
                      selectedNode.lane === 'exposure'
                        ? '\u26A1 Fix This Exposure in Hermes'
                        : '\u26A1 Inspect Chain in Hermes'
                  })
              ]
            }),
            selectedConnections.length === 0
              ? jsx('div', { style: { color: '#555', fontSize: 11 }, children: 'Standalone signal node (no cross-surface links in current filter).' })
              : jsx('div', {
                  style: { display: 'flex', flexWrap: 'wrap', gap: 6, fontSize: 11 },
                  children: selectedConnections.map((c, idx) =>
                    jsx(
                      'button',
                      {
                        type: 'button',
                        className: 'r95-btn',
                        style: { minHeight: 20, padding: '1px 7px', fontSize: 11 },
                        onClick: () => setSelectedId(c.other.id),
                        children:
                          c.dir === 'out'
                            ? `\u2192 ${c.verb}: ${c.other.cleanLabel}`
                            : `\u2190 ${c.other.cleanLabel} (${c.verb})`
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

function RemediationBlock({ remediation, lens, onDispatchPrompt, onCopy }) {
  const rem = remediation || {}
  const isPrivacyLens = lens === 'shadow' || lens === 'privacy'
  const closings = isPrivacyLens ? rem.accountDeletion || [] : []
  const brokers = isPrivacyLens ? rem.dataBrokers || [] : []
  const hasSecretIssue = Boolean(rem.history)
  if (!hasSecretIssue && !closings.length && !brokers.length) return null

  return jsxs('fieldset', {
    className: 'r95-group',
    children: [
      jsx('legend', {
        children: hasSecretIssue && !isPrivacyLens ? 'Credential & Repo Cleanup Actions' : 'Privacy & Exposure Actions'
      }),
      jsxs('div', {
        className: 'r95-well',
        style: { fontSize: 12, display: 'grid', gap: 10 },
        children: [
          hasSecretIssue &&
            jsxs('div', {
              style: {
                padding: 8,
                background: '#fff6f6',
                border: '1px solid #d49a9a',
                display: 'grid',
                gap: 6
              },
              children: [
                jsx('div', {
                  style: { fontWeight: 700, color: '#7a0000' },
                  children: 'Exposed Credential Detected — Rotate First, Then Scrub History'
                }),
                jsx('div', {
                  style: { fontSize: 11, color: '#333' },
                  children:
                    'Deleting a file in a new commit leaves the key readable in git history. Have Hermes locate the commit, move secrets to .env + .gitignore, and prepare the exact history-scrub commands for your approval.'
                }),
                jsxs('div', {
                  style: { display: 'flex', flexWrap: 'wrap', gap: 6 },
                  children: [
                    onDispatchPrompt &&
                      jsx('button', {
                        type: 'button',
                        className: 'r95-btn r95-btn--primary',
                        onClick: () =>
                          onDispatchPrompt(
                            'Optic Secret Cleanup',
                            'Optic flagged a leaked credential in my local workspace/git history. Inspect my latest Optic report via optic_report(), locate the exact file and commit without printing the raw secret, move any config secrets to .env + .gitignore, and give me the exact rotation + git-filter-repo commands to run with my confirmation.'
                          ),
                        children: '\u26A1 Dispatch Hermes: Locate & Scrub Secret'
                      }),
                    onCopy &&
                      jsx('button', {
                        type: 'button',
                        className: 'r95-btn',
                        onClick: () =>
                          onCopy(
                            'git filter-repo --invert-paths --path <PATH_WITH_SECRET>',
                            'git-filter-repo command template'
                          ),
                        children: 'Copy git-filter-repo Template'
                      })
                  ]
                })
              ]
            }),

          brokers.length > 0 &&
            jsxs('div', {
              style: { display: 'grid', gap: 6 },
              children: [
                jsxs('div', {
                  style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6 },
                  children: [
                    jsx('strong', { children: `High-Priority Data Broker Opt-Outs (${brokers.length})` }),
                    onDispatchPrompt &&
                      jsx('button', {
                        type: 'button',
                        className: 'r95-btn',
                        style: { minHeight: 22, padding: '1px 8px' },
                        onClick: () =>
                          onDispatchPrompt(
                            'Optic Data-Broker Opt-Out Plan',
                            `Help me step through opting out of these priority data brokers one by one and tracking completion: ${brokers
                              .map(b => `${b.name} (${b.url})`)
                              .join(', ')}.`
                          ),
                        children: '\u26A1 Have Hermes Guide My Opt-Outs'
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
                        className: 'r95-btn',
                        style: { textDecoration: 'none', color: '#0a0a0a', minHeight: 22, padding: '2px 8px', fontSize: 11 },
                        children: `${item.name} Opt-Out \u2197`
                      },
                      `b${i}`
                    )
                  )
                })
              ]
            }),

          closings.length > 0 &&
            jsxs('div', {
              style: { display: 'grid', gap: 6 },
              children: [
                jsx('strong', { children: 'Direct Account Deactivation Links (Only for Dormant Accounts You Want Gone)' }),
                jsx('div', {
                  style: { display: 'flex', flexWrap: 'wrap', gap: 6 },
                  children: closings.map((item, i) =>
                    jsx(
                      'a',
                      {
                        href: item.url,
                        target: '_blank',
                        rel: 'noopener noreferrer',
                        className: 'r95-btn',
                        style: { textDecoration: 'none', color: '#0a0a0a', minHeight: 22, padding: '2px 8px', fontSize: 11 },
                        title: item.difficulty ? `Deletion difficulty: ${item.difficulty}` : undefined,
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
    ]
  })
}

const REACT95_CSS = `
#optic-r95 {
  --r95-canvas: #c6c6c6;
  --r95-material: #c6c6c6;
  --r95-lightest: #fefefe;
  --r95-light: #dfdfdf;
  --r95-dark: #848584;
  --r95-darkest: #0a0a0a;
  --r95-header-a: #060084;
  --r95-header-b: #1084d0;
  --r95-progress: #060084;
  --r95-green: #008000;
  --r95-desk-optic: #a5a5d3;
  --r95-font: "MS Sans Serif", "IBM Plex Mono", Tahoma, ui-sans-serif, system-ui, sans-serif;
  --r95-mono: "IBM Plex Mono", ui-monospace, Menlo, Consolas, monospace;

  min-height: 100%;
  padding: 18px 20px 28px;
  font-family: var(--r95-font);
  font-size: 13px;
  color: #0a0a0a;
  line-height: 1.45;
  box-sizing: border-box;
}
#optic-r95.r95-desk-optic { background: var(--r95-desk-optic); }
#optic-r95 *, #optic-r95 *::before, #optic-r95 *::after {
  box-sizing: border-box;
  border-radius: 0 !important;
}

/* React95 Window */
#optic-r95 .r95-window {
  max-width: 1100px;
  margin: 0 auto;
  background: var(--r95-material);
  padding: 3px;
  box-shadow:
    inset 1px 1px 0 var(--r95-lightest),
    inset -1px -1px 0 var(--r95-darkest),
    inset 2px 2px 0 var(--r95-light),
    inset -2px -2px 0 var(--r95-dark),
    8px 8px 0 rgba(0, 0, 0, 0.35);
}
#optic-r95 .r95-titlebar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  height: 28px;
  padding: 0 4px 0 8px;
  background: linear-gradient(90deg, var(--r95-header-a) 0%, var(--r95-header-b) 100%);
  color: #ffffff;
  font-weight: 700;
  font-size: 13px;
  letter-spacing: 0.01em;
  user-select: none;
}
#optic-r95 .r95-title-controls {
  display: flex;
  gap: 2px;
}
#optic-r95 .r95-win-ctrl {
  width: 20px;
  height: 18px;
  padding: 0;
  background: var(--r95-material);
  color: #0a0a0a;
  border: 0;
  font-weight: 700;
  font-size: 11px;
  line-height: 16px;
  cursor: pointer;
  box-shadow:
    inset 1px 1px 0 var(--r95-lightest),
    inset -1px -1px 0 var(--r95-darkest),
    inset 2px 2px 0 var(--r95-light),
    inset -2px -2px 0 var(--r95-dark);
}
#optic-r95 .r95-win-ctrl:active {
  box-shadow: inset 1px 1px 0 var(--r95-darkest), inset -1px -1px 0 var(--r95-lightest);
}

/* React95 Toolbar */
#optic-r95 .r95-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 8px;
  border-bottom: 1px solid var(--r95-dark);
  box-shadow: 0 1px 0 var(--r95-lightest);
}

/* React95 Button */
#optic-r95 .r95-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 28px;
  padding: 3px 12px;
  background: var(--r95-material);
  color: #0a0a0a;
  border: 0;
  font-family: var(--r95-font);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  user-select: none;
  box-shadow:
    inset 1px 1px 0 var(--r95-lightest),
    inset -1px -1px 0 var(--r95-darkest),
    inset 2px 2px 0 var(--r95-light),
    inset -2px -2px 0 var(--r95-dark);
}
#optic-r95 .r95-btn:active:not(:disabled) {
  padding: 4px 11px 2px 13px;
  box-shadow:
    inset 1px 1px 0 var(--r95-darkest),
    inset -1px -1px 0 var(--r95-lightest),
    inset 2px 2px 0 var(--r95-dark);
}
#optic-r95 .r95-btn:disabled {
  color: var(--r95-dark);
  text-shadow: 1px 1px 0 var(--r95-lightest);
  cursor: not-allowed;
}
#optic-r95 .r95-btn--primary {
  background: var(--r95-header-a);
  color: #ffffff;
  font-weight: 700;
  padding: 4px 16px;
  min-height: 32px;
  box-shadow:
    inset 1px 1px 0 #5b78ff,
    inset -1px -1px 0 #000033,
    inset 2px 2px 0 #2b44cc,
    inset -2px -2px 0 #000055;
}
#optic-r95 .r95-btn--primary:hover:not(:disabled) {
  background: #0c14a8;
  color: #ffff55;
}
#optic-r95 .r95-btn--green {
  background: var(--r95-green);
  color: #ffffff;
  font-weight: 700;
  padding: 4px 18px;
  min-height: 32px;
  box-shadow:
    inset 1px 1px 0 #66cc66,
    inset -1px -1px 0 #003300,
    inset 2px 2px 0 #00a000,
    inset -2px -2px 0 #005500;
}
#optic-r95 .r95-btn--green:hover:not(:disabled) {
  color: #ffff55;
}
#optic-r95 .r95-btn--danger {
  background: #990000;
  color: #ffffff;
  font-weight: 700;
  box-shadow:
    inset 1px 1px 0 #ff6666,
    inset -1px -1px 0 #330000,
    inset 2px 2px 0 #cc2222,
    inset -2px -2px 0 #550000;
}

/* React95 GroupBox */
#optic-r95 .r95-group {
  border: 2px groove var(--r95-lightest);
  padding: 12px 12px 10px;
  margin: 0;
  min-width: 0;
}
#optic-r95 .r95-group > legend {
  padding: 0 6px;
  font-weight: 700;
  font-size: 12px;
  color: #0a0a0a;
}

/* React95 Sunken Frame / Field */
#optic-r95 .r95-well {
  background: #ffffff;
  color: #0a0a0a;
  padding: 8px 10px;
  box-shadow:
    inset 1px 1px 0 var(--r95-dark),
    inset -1px -1px 0 var(--r95-lightest),
    inset 2px 2px 0 var(--r95-darkest),
    inset -2px -2px 0 var(--r95-light);
}
#optic-r95 .r95-crt {
  background: #000000;
  color: #55ff55;
  font-family: var(--r95-mono);
  font-size: 12px;
  padding: 10px 12px;
  box-shadow:
    inset 1px 1px 0 var(--r95-dark),
    inset -1px -1px 0 var(--r95-lightest),
    inset 2px 2px 0 var(--r95-darkest);
}

/* Three-Step Privacy Flow */
#optic-r95 .r95-phase-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 8px;
}
#optic-r95 .r95-phase-card {
  background: #ffffff;
  padding: 8px 10px;
  box-shadow:
    inset 1px 1px 0 var(--r95-dark),
    inset -1px -1px 0 var(--r95-lightest),
    inset 2px 2px 0 var(--r95-darkest);
  border-left: 5px solid #848584;
}
#optic-r95 .r95-phase-card.done { border-left-color: #008000; background: #f6fff6; }
#optic-r95 .r95-phase-card.running { border-left-color: #060084; background: #f3f6ff; }
#optic-r95 .r95-phase-card.skipped { border-left-color: #848584; background: #f4f4f4; }
#optic-r95 .r95-phase-card.error { border-left-color: #990000; background: #fff2f2; }

#optic-r95 .r95-badge {
  display: inline-block;
  padding: 1px 6px;
  font-size: 10px;
  font-weight: 700;
  font-family: var(--r95-mono);
  text-transform: uppercase;
}

/* React95 Segmented ProgressBar */
#optic-r95 .r95-progress-track {
  height: 22px;
  padding: 3px;
  background: var(--r95-material);
  display: flex;
  gap: 2px;
  align-items: stretch;
  box-shadow:
    inset 1px 1px 0 var(--r95-dark),
    inset -1px -1px 0 var(--r95-lightest),
    inset 2px 2px 0 var(--r95-darkest);
}
#optic-r95 .r95-progress-seg {
  flex: 1 1 0;
  background: transparent;
}
#optic-r95 .r95-progress-seg.filled {
  background: var(--r95-progress);
}

/* React95 Overlapping Folder Tabs */
#optic-r95 .r95-tabs {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  padding-left: 4px;
  position: relative;
  z-index: 2;
}
#optic-r95 .r95-tab {
  position: relative;
  top: 2px;
  padding: 5px 12px 6px;
  margin-right: 2px;
  background: var(--r95-material);
  color: #0a0a0a;
  border: 0;
  font-family: var(--r95-font);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  box-shadow:
    inset 1px 1px 0 var(--r95-lightest),
    inset -1px 0 0 var(--r95-darkest),
    inset 2px 2px 0 var(--r95-light),
    inset -2px 0 0 var(--r95-dark);
}
#optic-r95 .r95-tab[aria-selected="true"] {
  top: 0;
  padding: 7px 14px 8px;
  font-weight: 700;
  z-index: 3;
  box-shadow:
    inset 1px 1px 0 var(--r95-lightest),
    inset -1px 0 0 var(--r95-darkest),
    inset 2px 2px 0 var(--r95-light),
    inset -2px 0 0 var(--r95-dark),
    0 3px 0 var(--r95-material);
}
#optic-r95 .r95-tab-body {
  position: relative;
  z-index: 1;
  background: var(--r95-material);
  padding: 14px;
  box-shadow:
    inset 1px 1px 0 var(--r95-lightest),
    inset -1px -1px 0 var(--r95-darkest),
    inset 2px 2px 0 var(--r95-light),
    inset -2px -2px 0 var(--r95-dark);
}

/* React95 TextInput */
#optic-r95 .r95-input {
  width: 100%;
  padding: 5px 8px;
  background: #ffffff;
  color: #0a0a0a;
  border: 0;
  font-family: var(--r95-mono);
  font-size: 12px;
  box-shadow:
    inset 1px 1px 0 var(--r95-dark),
    inset -1px -1px 0 var(--r95-lightest),
    inset 2px 2px 0 var(--r95-darkest);
}
#optic-r95 .r95-input:focus {
  outline: 1px dotted #0a0a0a;
  outline-offset: -3px;
}

/* React95 Table */
#optic-r95 .r95-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
  background: #ffffff;
}
#optic-r95 .r95-table th {
  text-align: left;
  padding: 5px 8px;
  background: var(--r95-material);
  font-weight: 700;
  box-shadow:
    inset 1px 1px 0 var(--r95-lightest),
    inset -1px -1px 0 var(--r95-dark);
}
#optic-r95 .r95-table td {
  padding: 5px 8px;
  border-bottom: 1px solid #e0e0e0;
  vertical-align: top;
}

/* React95 StatusBar */
#optic-r95 .r95-statusbar {
  display: grid;
  grid-template-columns: 1.1fr 1.3fr 1fr;
  gap: 4px;
  padding: 4px 2px 1px;
  font-size: 11px;
}
#optic-r95 .r95-status-pane {
  padding: 3px 6px;
  background: var(--r95-material);
  box-shadow: inset 1px 1px 0 var(--r95-dark), inset -1px -1px 0 var(--r95-lightest);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* React95 Checkbox */
#optic-r95 .r95-check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  cursor: pointer;
  user-select: none;
}
#optic-r95 .r95-checkbox-box {
  width: 15px;
  height: 15px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: #ffffff;
  font-weight: 700;
  font-size: 11px;
  box-shadow:
    inset 1px 1px 0 var(--r95-dark),
    inset -1px -1px 0 var(--r95-lightest),
    inset 2px 2px 0 var(--r95-darkest);
}
`

function SegmentedBar({ value }) {
  const n = Math.max(0, Math.min(100, Math.round(Number(value) || 0)))
  const segs = 20
  const filled = Math.round((n / 100) * segs)
  return jsx('div', {
    className: 'r95-progress-track',
    title: `${n}%`,
    children: Array.from({ length: segs }, (_, i) =>
      jsx('div', { className: `r95-progress-seg${i < filled ? ' filled' : ''}` }, i)
    )
  })
}

function ScoreMeter({ label, score }) {
  const n = Math.max(0, Math.min(100, Math.round(Number(score) || 0)))
  const color = n >= 80 ? '#006400' : n >= 60 ? '#996600' : '#990000'
  return jsxs('div', {
    className: 'r95-well',
    children: [
      jsxs('div', {
        style: { display: 'flex', justifyContent: 'space-between', fontSize: 11, fontWeight: 700, marginBottom: 4 },
        children: [
          jsx('span', { children: label }),
          jsx('span', { style: { color }, children: `${n}/100` })
        ]
      }),
      jsx(SegmentedBar, { value: n })
    ]
  })
}

function verdictBadgeStyle(verdict) {
  if (verdict === 'Keep / Safe') return { background: '#006400', color: '#fff' }
  if (verdict === 'Escalate to Licensed Professional') return { background: '#990000', color: '#fff' }
  if (verdict === 'Fix Fact / Date Mismatch' || verdict === 'Gradual Review / Archive') {
    return { background: '#060084', color: '#ffff55' }
  }
  return { background: '#3465a4', color: '#fff' }
}

function phaseBadgeStyle(status) {
  if (status === 'done') return { background: '#008000', color: '#fff' }
  if (status === 'running') return { background: '#060084', color: '#ffff55' }
  if (status === 'error') return { background: '#990000', color: '#fff' }
  return { background: '#848584', color: '#fff' }
}

function phaseBadgeLabel(status, fallback) {
  if (status === 'done') return 'Done'
  if (status === 'running') return 'Running'
  if (status === 'skipped') return 'Offline'
  if (status === 'error') return 'Error'
  return fallback || 'Ready'
}

function sourceStatusStyle(status) {
  if (status === 'ok') return { background: '#006400', color: '#fff' }
  if (status === 'not_found') return { background: '#555555', color: '#fff' }
  return { background: '#996600', color: '#fff' }
}

function sourceStatusLabel(status) {
  if (status === 'ok') return 'Found'
  if (status === 'not_found') return 'Not found'
  return 'Unavailable'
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
  const title = `Optic · ${String(report.lens).toUpperCase()} Action Plan · ${report.scanId}`
  const toolLens = report.lens === 'shadow' ? 'privacy' : report.lens
  await dispatchHermesSession(
    title,
    `Optic completed a footprint audit (${report.scanId}, lens=${toolLens}). ` +
      `Fetch the saved report with optic_report(lens="${toolLens}") ` +
      `and help me execute the highest-priority fixes right now with concrete rewrites and file edits.`
  )
}

function findingKeyFor(item) {
  const base = String(item?.id || item?.title || item?.excerpt || '').trim().toLowerCase()
  return base.replace(/^(hyg-|ev-)/, '')
}

function OpticReact95App({ ctx }) {
  const qc = useQueryClient()
  const rest = ctx && typeof ctx.rest === 'function' ? ctx.rest : null

  const [activeTab, setActiveTab] = useState('career') // career | founder | visa | shadow | privacy_sources | activity | folders
  const [region, setRegion] = useState('global')
  const [regionTouched, setRegionTouched] = useState(false)
  const [age18, setAge18] = useState(true)
  const [firstParty, setFirstParty] = useState(true)
  const [runExternal, setRunExternal] = useState(true)
  const [runHostLlm, setRunHostLlm] = useState(false)

  const [showOptions, setShowOptions] = useState(false)
  const [extraHandles, setExtraHandles] = useState('')
  const [extraWebsite, setExtraWebsite] = useState('')
  const [extraEmails, setExtraEmails] = useState('')
  const [checkBreaches, setCheckBreaches] = useState(false)
  const [newScopePath, setNewScopePath] = useState('')
  const [confirmClear, setConfirmClear] = useState(false)
  const [answered, setAnswered] = useState({})
  const [showResolved, setShowResolved] = useState(false)
  const [showSimulator, setShowSimulator] = useState(false)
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

  // Poll active background audit job until complete
  useEffect(() => {
    if (!activeJobId || !rest) return
    let stopped = false
    let timer = null
    const tick = async () => {
      try {
        const res = await rest(`/jobs/${encodeURIComponent(activeJobId)}`)
        if (stopped) return
        const job = res?.job
        if (job) {
          setJobState(job)
          if (job.status === 'completed' || job.status === 'failed') {
            setActiveJobId(null)
            await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
            if (job.status === 'completed') {
              const count = Object.keys(job.reportIds || {}).length
              const pr = job.purgeReceipt
              setNotice(
                `Audit complete across ${count} lens${count === 1 ? '' : 'es'}.` +
                  (pr?.verified
                    ? ` Local temporary copies were cleared before checking public sources.`
                    : '')
              )
            } else {
              setErrorMsg(job.error || 'Audit could not complete. Please try again.')
            }
            return
          }
        }
      } catch (e) {
        if (!stopped) setErrorMsg(e?.message || String(e))
      }
      if (!stopped) timer = setTimeout(tick, 450)
    }
    timer = setTimeout(tick, 150)
    return () => {
      stopped = true
      if (timer) clearTimeout(timer)
    }
  }, [activeJobId, rest, qc])

  // Resolve latest report for each lens (savedReports is newest-first)
  const latestByLens = {}
  for (const r of savedReports) {
    if (!r?.lens) continue
    if (
      !latestByLens[r.lens] ||
      (latestByLens[r.lens].phase === 'local' &&
        r.phase === 'final' &&
        r.localScanId === latestByLens[r.lens].scanId)
    ) {
      latestByLens[r.lens] = r
    }
  }
  const jobReportsByLens = effectiveJob?.reportsByLens || {}
  const jobMarkdownByLens = effectiveJob?.markdownByLens || {}
  const activeLensId = LENS_BY_ID[activeTab] ? activeTab : 'career'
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
  const liveTrace = effectiveJob?.trace || []
  const phaseStates = effectiveJob?.phaseStates || {
    local: {
      status: currentReport ? 'done' : 'pending',
      detail: currentReport
        ? 'Local workspace & files checked offline'
        : 'Reads your local notes, repos & resumes privately on this device'
    },
    purge: {
      status: effectiveJob?.purgeReceipt?.verified ? 'done' : 'pending',
      detail: 'Clears temporary copies before going online; keeps only public handles & links'
    },
    external: runExternal
      ? {
          status: effectiveJob?.coverage ? 'done' : 'pending',
          detail: 'Checks open public web sources & drafts audience first-impression reads'
        }
      : {
          status: 'skipped',
          detail: 'Skipped (offline mode — only local files will be checked)'
        }
  }
  const displayExternalPhase =
    !isRunning && !runExternal
      ? {
          status: 'skipped',
          detail: 'Skipped (offline mode — only local files will be checked)'
        }
      : phaseStates.external
  const purgeReceipt = effectiveJob?.purgeReceipt || null
  const coverage = effectiveJob?.coverage || null
  const ontologyFacts = effectiveJob?.ontologyFacts || null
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
      handles: savedConfirmedHandles.length ? savedConfirmedHandles : (scope?.identity?.handles || []),
      websites: savedWebsites.length ? savedWebsites : (scope?.identity?.websites || []),
      links: []
    }

  // Pull the behind-the-scenes local audience perspective seamlessly for the active lens
  const activeAudienceRead =
    (effectiveJob?.steeredPerspectives?.perspectives &&
      effectiveJob.steeredPerspectives.perspectives[activeLensId]) ||
    currentReport?.steeredPerspectives?.perspective ||
    (currentReport?.steeredPerspectives?.perspectives &&
      currentReport.steeredPerspectives.perspectives[activeLensId]) ||
    null

  async function handleStartAudit() {
    if (!rest) {
      setErrorMsg('Optic backend is unavailable. Restart Hermes Desktop and try again.')
      return
    }
    if (!age18 || !firstParty) {
      setErrorMsg('Please confirm that you are 18+ and auditing only yourself.')
      return
    }
    setErrorMsg('')
    setConfirmClear(false)
    setNotice(
      runExternal
        ? 'Starting audit: Local read (offline) → Cleanup → Public check...'
        : 'Starting offline audit on this device...'
    )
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
      setNotice('')
    }
  }

  async function handleAddScopeFolder() {
    if (!rest || !newScopePath.trim()) return
    setErrorMsg('')
    try {
      await rest('/scope', { method: 'POST', body: { action: 'add', path: newScopePath.trim() } })
      setNewScopePath('')
      await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
      setNotice('Added folder to Optic allowed list.')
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
      setNotice(
        status === 'fixed'
          ? 'Marked finding as fixed.'
          : status === 'ignored'
            ? 'Hidden finding from active list.'
            : 'Reopened finding.'
      )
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
        setNotice('Updated What-If simulation preview.')
      }
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    } finally {
      setSimRunning(false)
    }
  }

  function handleDispatchFindingToHermes(item, sourcePlatform) {
    const title = item?.title || item?.excerpt || 'Footprint Finding'
    const detail = item?.rationale || item?.inferenceNote || ''
    const toolLens = activeLensId === 'shadow' ? 'privacy' : activeLensId
    dispatchHermesSession(
      `Optic Fix · ${String(title).slice(0, 48)}`,
      `Help me fix this specific Optic finding right now (lens=${toolLens}${sourcePlatform ? `, source=${sourcePlatform}` : ''}):\n\n` +
        `Issue: ${title}\n` +
        (detail ? `Details: ${detail}\n\n` : '\n') +
        `Inspect any relevant local files/repos or draft the exact copy-paste update I need, and walk me through applying it cleanly.`
    ).catch(e => setErrorMsg(e?.message || String(e)))
  }

  async function answerProfile(platform, target, mine) {
    if (!rest) return
    const handle = String(target || '').replace(/^@/, '')
    const key = `${platform}:${handle}`.toLowerCase()
    try {
      await rest('/profile', { method: 'POST', body: { action: mine ? 'confirm' : 'reject', platform, handle } })
      setAnswered(prev => ({ ...prev, [key]: mine ? 'yes' : 'no' }))
      await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
      setNotice(mine ? `Saved: ${platform} @${handle} is yours. It will be checked next time.` : `Saved: Optic will never check ${platform} @${handle} again.`)
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    }
  }

  async function handleRemoveScopeFolder(path) {
    if (!rest || !path) return
    setErrorMsg('')
    try {
      await rest('/scope', { method: 'POST', body: { action: 'remove', path } })
      await qc.invalidateQueries({ queryKey: OVERVIEW_KEY })
      setNotice('Removed folder from Optic allowed list.')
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
      const res = await rest('/wipe', { method: 'POST', body: {} })
      setJobState(null)
      setActiveJobId(null)
      await qc.invalidateQueries({ queryKey: ['plugin-optic'] })
      setNotice(
        `Cleared ${res.reportsRemoved || 0} saved report(s) and ${res.sessionsRemoved || 0} session(s). Your own files were never touched.`
      )
    } catch (e) {
      setErrorMsg(e?.message || String(e))
    }
  }

  async function copyToClipboard(text, label) {
    try {
      if (ctx?.os?.copyText) await ctx.os.copyText(text)
      else if (navigator?.clipboard?.writeText) await navigator.clipboard.writeText(text)
      setNotice(`Copied ${label} to clipboard.`)
    } catch {
      setErrorMsg(`Could not copy ${label}.`)
    }
  }

  const detectedHandles = publicFootprint?.handles || []
  const detectedWebsites = publicFootprint?.websites || []
  const detectedLinks = publicFootprint?.links || []
  const detectedRepos = scope?.localRepos || []
  const detectedMem = scope?.hermesMemoryFiles || []
  const detectedResumes = scope?.resumes || []
  const extraScopeSet = new Set(scope?.extraRoots || [])

  const queryErrorText = overviewQuery.isError
    ? overviewQuery.error?.message || 'Could not reach Optic backend.'
    : ''
  const displayedError = errorMsg || queryErrorText

  return jsxs('div', {
    id: 'optic-r95',
    className: 'r95-desk-optic',
    children: [
      jsx('style', { children: REACT95_CSS }),

      jsxs('div', {
        className: 'r95-window',
        children: [
          /* ── React95 Title Bar ── */
          jsxs('div', {
            className: 'r95-titlebar',
            children: [
              jsx('span', {
                children: '\u25CE Optic — Personal Footprint Mirror'
              }),
              jsxs('div', {
                className: 'r95-title-controls',
                children: [
                  jsx('button', {
                    type: 'button',
                    className: 'r95-win-ctrl',
                    title: 'Refresh',
                    onClick: () => qc.invalidateQueries({ queryKey: OVERVIEW_KEY }),
                    children: '\u25A1'
                  }),
                  jsx('button', {
                    type: 'button',
                    className: 'r95-win-ctrl',
                    title: 'View Activity Log',
                    onClick: () => setActiveTab('activity'),
                    children: '\u00D7'
                  })
                ]
              })
            ]
          }),

          /* ── Action Toolbar ── */
          jsxs('div', {
            className: 'r95-toolbar',
            children: [
              jsxs('div', {
                style: { display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' },
                children: [
                  jsx('button', {
                    type: 'button',
                    className: 'r95-btn r95-btn--green',
                    disabled: isRunning || !age18 || !firstParty,
                    title:
                      !age18 || !firstParty
                        ? 'Confirm both "I am 18+" and "Auditing myself only" to run an audit'
                        : runExternal
                          ? 'Run local + public web audit'
                          : 'Run offline local-only audit',
                    onClick: handleStartAudit,
                    children: isRunning
                      ? `Auditing (${jobState?.progress || 10}%)...`
                      : runExternal
                        ? '\u25B6 Run Audit'
                        : '\u25B6 Run Offline Audit'
                  }),
                  jsx('button', {
                    type: 'button',
                    className: 'r95-btn',
                    onClick: () => setShowOptions(!showOptions),
                    children: showOptions ? 'Hide Options' : 'Options...'
                  }),
                  jsx('button', {
                    type: 'button',
                    className: 'r95-btn',
                    onClick: () => qc.invalidateQueries({ queryKey: OVERVIEW_KEY }),
                    children: 'Refresh'
                  })
                ]
              }),
              jsxs('div', {
                style: { display: 'flex', gap: 6, alignItems: 'center' },
                children: [
                  jsx('button', {
                    type: 'button',
                    className: confirmClear ? 'r95-btn r95-btn--danger' : 'r95-btn',
                    disabled: isRunning,
                    onClick: handleWipe,
                    children: confirmClear ? 'Confirm Clear?' : 'Clear Saved Data'
                  })
                ]
              })
            ]
          }),

          /* ── Main Window Body ── */
          jsxs('div', {
            style: { padding: '12px 10px 8px', display: 'flex', flexDirection: 'column', gap: 12 },
            children: [
              /* ── 3-Step Privacy Flow ── */
              jsxs('fieldset', {
                className: 'r95-group',
                children: [
                  jsx('legend', { children: 'How Optic Protects Your Privacy' }),
                  jsxs('div', {
                    className: 'r95-phase-grid',
                    children: [
                      jsxs('div', {
                        className: `r95-phase-card ${phaseStates.local?.status || 'pending'}`,
                        children: [
                          jsxs('div', {
                            style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 3 },
                            children: [
                              jsx('strong', { style: { fontSize: 12 }, children: '1. Local Read (Offline)' }),
                              jsx('span', {
                                className: 'r95-badge',
                                style: phaseBadgeStyle(phaseStates.local?.status),
                                children: phaseBadgeLabel(phaseStates.local?.status, 'Ready')
                              })
                            ]
                          }),
                          jsx('div', {
                            style: { fontSize: 11, color: '#333' },
                            children: phaseStates.local?.detail || 'Reads your local notes, repos & resumes with no network.'
                          })
                        ]
                      }),
                      jsxs('div', {
                        className: `r95-phase-card ${phaseStates.purge?.status || 'pending'}`,
                        children: [
                          jsxs('div', {
                            style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 3 },
                            children: [
                              jsx('strong', { style: { fontSize: 12 }, children: '2. Local Cleanup' }),
                              jsx('span', {
                                className: 'r95-badge',
                                style: phaseBadgeStyle(phaseStates.purge?.status),
                                children: purgeReceipt?.verified ? 'Verified' : phaseBadgeLabel(phaseStates.purge?.status, 'Next')
                              })
                            ]
                          }),
                          jsx('div', {
                            style: { fontSize: 11, color: '#333' },
                            children:
                              phaseStates.purge?.detail ||
                              'Clears temporary copies before going online; keeps only public handles & links.'
                          })
                        ]
                      }),
                      jsxs('div', {
                        className: `r95-phase-card ${displayExternalPhase?.status || 'pending'}`,
                        children: [
                          jsxs('div', {
                            style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 3 },
                            children: [
                              jsx('strong', { style: { fontSize: 12 }, children: '3. Public Check' }),
                              jsx('span', {
                                className: 'r95-badge',
                                style: phaseBadgeStyle(displayExternalPhase?.status),
                                children: phaseBadgeLabel(displayExternalPhase?.status, 'Next')
                              })
                            ]
                          }),
                          jsx('div', {
                            style: { fontSize: 11, color: '#333' },
                            children:
                              displayExternalPhase?.detail ||
                              'Checks open public sources and summarizes how each audience reads you.'
                          })
                        ]
                      })
                    ]
                  })
                ]
              }),

              /* ── Detected Footprint + Quick Settings ── */
              jsxs('fieldset', {
                className: 'r95-group',
                children: [
                  jsx('legend', { children: 'Your Footprint Scope (Automatic · Nothing Private Sent Out)' }),
                  jsxs('div', {
                    style: {
                      display: 'grid',
                      gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))',
                      gap: 8,
                      marginBottom: 8
                    },
                    children: [
                      jsxs('div', {
                        className: 'r95-well',
                        children: [
                          jsx('div', { style: { fontSize: 10, color: '#555' }, children: 'PUBLIC HANDLES' }),
                          jsx('strong', {
                            children:
                              detectedHandles.length > 0
                                ? `${detectedHandles.length} (${detectedHandles.slice(0, 2).map(h => `@${h.handle}`).join(', ')})`
                                : 'Auto-detected on run'
                          })
                        ]
                      }),
                      jsxs('div', {
                        className: 'r95-well',
                        children: [
                          jsx('div', { style: { fontSize: 10, color: '#555' }, children: 'WEBSITES & LINKS' }),
                          jsx('strong', {
                            children: `${detectedWebsites.length} site${detectedWebsites.length === 1 ? '' : 's'} · ${detectedLinks.length} link${detectedLinks.length === 1 ? '' : 's'}`
                          })
                        ]
                      }),
                      jsxs('div', {
                        className: 'r95-well',
                        children: [
                          jsx('div', { style: { fontSize: 10, color: '#555' }, children: 'LOCAL CONTEXT' }),
                          jsx('strong', {
                            children: `${detectedMem.length} note${detectedMem.length === 1 ? '' : 's'} · ${detectedRepos.length} repo${detectedRepos.length === 1 ? '' : 's'} · ${detectedResumes.length} resume${detectedResumes.length === 1 ? '' : 's'}`
                          })
                        ]
                      })
                    ]
                  }),

                  /* Consent + Region Controls */
                  jsxs('div', {
                    style: { display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', justifyContent: 'space-between' },
                    children: [
                      jsxs('div', {
                        style: { display: 'flex', flexWrap: 'wrap', gap: 14 },
                        children: [
                          jsxs('label', {
                            className: 'r95-check',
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
                              jsx('span', { className: 'r95-checkbox-box', children: age18 ? '\u2713' : '' }),
                              jsx('span', { children: 'I am 18+' })
                            ]
                          }),
                          jsxs('label', {
                            className: 'r95-check',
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
                              jsx('span', { className: 'r95-checkbox-box', children: firstParty ? '\u2713' : '' }),
                              jsx('span', { children: 'Auditing myself only' })
                            ]
                          }),
                          jsxs('label', {
                            className: 'r95-check',
                            role: 'checkbox',
                            tabIndex: 0,
                            'aria-checked': runExternal,
                            title: 'When checked, Optic checks your confirmed public profiles on open web sources after local cleanup. Uncheck for 100% offline local-only audit.',
                            onClick: () => setRunExternal(v => !v),
                            onKeyDown: e => {
                              if (e.key === ' ' || e.key === 'Enter') {
                                e.preventDefault()
                                setRunExternal(v => !v)
                              }
                            },
                            children: [
                              jsx('span', { className: 'r95-checkbox-box', children: runExternal ? '\u2713' : '' }),
                              jsx('span', { children: 'Check public web sources' })
                            ]
                          })
                        ]
                      }),
                      jsxs('div', {
                        style: { display: 'flex', gap: 4, alignItems: 'center', fontSize: 11 },
                        children: [
                          jsx('span', { children: 'Context:' }),
                          [
                            ['global', 'Global', 'Cross-border English & international audience calibration'],
                            ['us', 'US', 'U.S. recruiter/ATS expectations & American idiom calibration'],
                            ['india', 'India', 'Indian English/Hinglish banter & India-to-US corridor calibration']
                          ].map(([rId, rLabel, rTip]) =>
                            jsx(
                              'button',
                              {
                                type: 'button',
                                className: 'r95-btn',
                                'aria-pressed': region === rId,
                                title: rTip,
                                style: {
                                  minHeight: 22,
                                  padding: '1px 8px',
                                  background: region === rId ? '#060084' : undefined,
                                  color: region === rId ? '#fff' : undefined
                                },
                                onClick: () => {
                                  setRegionTouched(true)
                                  setRegion(rId)
                                },
                                children: rLabel
                              },
                              rId
                            )
                          )
                        ]
                      })
                    ]
                  }),
                  (!age18 || !firstParty) &&
                    jsx('div', {
                      style: {
                        marginTop: 6,
                        fontSize: 11,
                        color: '#7a0000',
                        fontWeight: 700
                      },
                      children: 'Optic is strictly 18+ and first-party self-audit only. Check both boxes above to run an audit.'
                    }),

                  /* Optional inputs drawer (collapsed by default) */
                  showOptions &&
                    jsxs('div', {
                      style: {
                        marginTop: 10,
                        paddingTop: 10,
                        borderTop: '1px dashed #848584',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 10
                      },
                      children: [
                        jsxs('div', {
                          style: {
                            display: 'grid',
                            gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))',
                            gap: 8
                          },
                          children: [
                            jsxs('div', {
                              children: [
                                jsx('div', { style: { fontSize: 11, fontWeight: 700, marginBottom: 3 }, children: 'Additional Handles (optional):' }),
                                jsx('input', {
                                  className: 'r95-input',
                                  value: extraHandles,
                                  onChange: e => setExtraHandles(e.target.value),
                                  placeholder: 'github:myhandle, bluesky:me.bsky.social'
                                })
                              ]
                            }),
                            jsxs('div', {
                              children: [
                                jsx('div', { style: { fontSize: 11, fontWeight: 700, marginBottom: 3 }, children: 'Personal Website URL (optional):' }),
                                jsx('input', {
                                  className: 'r95-input',
                                  value: extraWebsite,
                                  onChange: e => setExtraWebsite(e.target.value),
                                  placeholder: 'https://yoursite.dev'
                                })
                              ]
                            }),
                            jsxs('div', {
                              children: [
                                jsx('div', { style: { fontSize: 11, fontWeight: 700, marginBottom: 3 }, children: 'Email for Gravatar / Breach Check (optional):' }),
                                jsx('input', {
                                  className: 'r95-input',
                                  value: extraEmails,
                                  onChange: e => setExtraEmails(e.target.value),
                                  placeholder: 'you@domain.com (only used if entered here)'
                                }),
                                jsxs('label', {
                                  className: 'r95-check',
                                  style: { marginTop: 4 },
                                  onClick: () => setCheckBreaches(!checkBreaches),
                                  children: [
                                    jsx('span', { className: 'r95-checkbox-box', children: checkBreaches ? '\u2713' : '' }),
                                    jsx('span', { style: { fontSize: 11 }, children: 'Also check public breach index (sends email)' })
                                  ]
                                })
                              ]
                            })
                          ]
                        }),
                        jsxs('label', {
                          className: 'r95-check',
                          onClick: () => setRunHostLlm(!runHostLlm),
                          children: [
                            jsx('span', { className: 'r95-checkbox-box', children: runHostLlm ? '\u2713' : '' }),
                            jsx('span', {
                              style: { fontSize: 11 },
                              children: 'Use Hermes AI for deeper report synthesis (shares public summary only, never private files)'
                            })
                          ]
                        })
                      ]
                    })
                ]
              }),

              /* Live Segmented Progress Bar during audit */
              isRunning &&
                jsxs('div', {
                  style: { display: 'flex', flexDirection: 'column', gap: 4 },
                  children: [
                    jsxs('div', {
                      style: { display: 'flex', justifyContent: 'space-between', fontSize: 11, fontWeight: 700 },
                      children: [
                        jsx('span', { children: jobState?.phase || 'Running audit...' }),
                        jsx('span', { children: `${jobState?.progress || 10}%` })
                      ]
                    }),
                    jsx(SegmentedBar, { value: jobState?.progress || 10 })
                  ]
                }),

              /* Status / Error Well */
              (notice || displayedError) &&
                jsx('div', {
                  className: 'r95-well',
                  style: {
                    fontSize: 12,
                    fontWeight: 700,
                    color: displayedError ? '#990000' : '#060084',
                    background: displayedError ? '#fff0f0' : '#fffff0'
                  },
                  children: displayedError || notice
                }),

              /* ── Folder Tabs ── */
              jsxs('div', {
                children: [
                  jsxs('div', {
                    className: 'r95-tabs',
                    role: 'tablist',
                    children: [
                      ...LENS_TABS.map(t =>
                        jsx(
                          'button',
                          {
                            type: 'button',
                            className: 'r95-tab',
                            'aria-selected': activeTab === t.id,
                            onClick: () => setActiveTab(t.id),
                            children: `${t.label}${latestByLens[t.id] || jobReportsByLens[t.id] ? ' \u2713' : ''}`
                          },
                          t.id
                        )
                      ),
                      jsx('button', {
                        type: 'button',
                        className: 'r95-tab',
                        'aria-selected': activeTab === 'privacy_sources',
                        onClick: () => setActiveTab('privacy_sources'),
                        children: `Sources & Privacy${purgeReceipt?.verified ? ' \u2713' : ''}`
                      }),
                      jsx('button', {
                        type: 'button',
                        className: 'r95-tab',
                        'aria-selected': activeTab === 'activity',
                        onClick: () => setActiveTab('activity'),
                        children: `Activity Log (${liveTrace.length})`
                      }),
                      jsx('button', {
                        type: 'button',
                        className: 'r95-tab',
                        'aria-selected': activeTab === 'folders',
                        onClick: () => setActiveTab('folders'),
                        children: `Folders (${(scope?.allowedRoots || []).length})`
                      })
                    ]
                  }),

                  /* ── Tab Body ── */
                  jsxs('div', {
                    className: 'r95-tab-body',
                    children: [
                      /* ══ LENS REPORT VIEW ══ */
                      Boolean(LENS_BY_ID[activeTab]) &&
                        (!currentReport
                          ? jsxs('div', {
                              className: 'r95-well',
                              style: { padding: 20, textAlign: 'center' },
                              children: [
                                jsx('div', {
                                  style: { fontWeight: 700, fontSize: 14, marginBottom: 4 },
                                  children: `${activeLensMeta.label} Lens — Ready to Run`
                                }),
                                jsx('div', {
                                  style: { fontSize: 12, color: '#444', marginBottom: 10 },
                                  children: activeLensMeta.subtitle
                                }),
                                jsx('div', {
                                  style: { fontSize: 12, marginBottom: 14, maxWidth: 580, margin: '0 auto 14px' },
                                  children:
                                    'Click "Run Audit" to see how your digital footprint reads across all four lenses. Optic checks your local files offline first, clears its temporary copies, and then checks your public web presence.'
                                }),
                                jsx('button', {
                                  type: 'button',
                                  className: 'r95-btn r95-btn--green',
                                  disabled: isRunning,
                                  onClick: handleStartAudit,
                                  children: isRunning ? 'Auditing...' : '\u25B6 Run Audit Now'
                                })
                              ]
                            })
                          : jsxs('div', {
                              style: { display: 'flex', flexDirection: 'column', gap: 14 },
                              children: [
                                /* Audience Subtitle + Drift Banner */
                                jsxs('div', {
                                  style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6 },
                                  children: [
                                    jsx('strong', { style: { fontSize: 13 }, children: activeLensMeta.subtitle }),
                                    jsxs('div', {
                                      style: { display: 'flex', gap: 6, alignItems: 'center' },
                                      children: [
                                        jsx('button', {
                                          type: 'button',
                                          className: 'r95-btn',
                                          style: {
                                            minHeight: 22,
                                            padding: '1px 8px',
                                            background: showSimulator ? '#060084' : undefined,
                                            color: showSimulator ? '#fff' : undefined
                                          },
                                          onClick: () => setShowSimulator(v => !v),
                                          children: showSimulator ? 'Hide What-If Simulator' : '\u26A1 What-If Simulator'
                                        }),
                                        jsx('span', {
                                          style: { fontSize: 11, color: '#444', fontFamily: 'var(--r95-mono)' },
                                          children: currentReport.phase === 'local' ? 'Offline preview' : 'Full audit'
                                        })
                                      ]
                                    })
                                  ]
                                }),

                                /* Run-over-Run Drift Strip */
                                (() => {
                                  const drift = driftByLens[activeLensId]
                                  if (!drift) return null
                                  const nonZeroDeltas = Object.entries(drift.scoreDeltas || {}).filter(([, d]) => d !== 0)
                                  const newList = drift.newFindings || []
                                  const resList = drift.resolvedFindings || []
                                  if (!nonZeroDeltas.length && !newList.length && !resList.length) return null
                                  const labelMap = {
                                    narrativeClarity: 'Narrative',
                                    crossSourceConsistency: 'Consistency',
                                    policyRiskExposure: 'Policy',
                                    privacyResidueHygiene: 'Privacy'
                                  }
                                  return jsxs('div', {
                                    className: 'r95-well',
                                    style: {
                                      background: '#f2f7f2',
                                      border: '1px solid #9bbb9b',
                                      fontSize: 11,
                                      display: 'flex',
                                      flexWrap: 'wrap',
                                      gap: 10,
                                      alignItems: 'center'
                                    },
                                    children: [
                                      jsx('strong', { style: { color: '#060084' }, children: 'Since previous audit:' }),
                                      resList.length > 0 &&
                                        jsx('span', {
                                          style: { color: '#006400', fontWeight: 700 },
                                          children: `\u2713 ${resList.length} resolved`
                                        }),
                                      newList.length > 0 &&
                                        jsx('span', {
                                          style: { color: '#990000', fontWeight: 700 },
                                          children: `+${newList.length} new`
                                        }),
                                      ...nonZeroDeltas.map(([k, d]) =>
                                        jsx(
                                          'span',
                                          {
                                            style: {
                                              fontFamily: 'var(--r95-mono)',
                                              fontWeight: 700,
                                              color: d > 0 ? '#006400' : '#990000'
                                            },
                                            children: `${labelMap[k] || k} ${d > 0 ? `+${d}` : d}`
                                          },
                                          k
                                        )
                                      )
                                    ]
                                  })
                                })(),

                                /* Intention vs Inference Mirror + Live What-If Sandbox */
                                jsxs('fieldset', {
                                  className: 'r95-group',
                                  children: [
                                    jsx('legend', { children: 'First-Impression Mirror' }),
                                    jsxs('div', {
                                      style: {
                                        display: 'grid',
                                        gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
                                        gap: 10,
                                        marginBottom: 10
                                      },
                                      children: [
                                        jsxs('div', {
                                          className: 'r95-well',
                                          children: [
                                            jsxs('div', {
                                              style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 },
                                              children: [
                                                jsx('span', {
                                                  style: { fontSize: 10, fontWeight: 700, color: '#060084' },
                                                  children: 'WHAT YOU WANT TO SIGNAL'
                                                }),
                                                jsx('button', {
                                                  type: 'button',
                                                  className: 'r95-btn',
                                                  style: { minHeight: 18, padding: '0 6px', fontSize: 10 },
                                                  onClick: () => setShowSimulator(true),
                                                  children: 'Edit / Test'
                                                })
                                              ]
                                            }),
                                            jsx('div', { children: currentReport.intendedSignal })
                                          ]
                                        }),
                                        jsxs('div', {
                                          className: 'r95-well',
                                          children: [
                                            jsx('div', {
                                              style: { fontSize: 10, fontWeight: 700, color: '#990000', marginBottom: 4 },
                                              children: 'HOW YOU CURRENTLY READ'
                                            }),
                                            jsx('div', { children: currentReport.inferredSummary })
                                          ]
                                        })
                                      ]
                                    }),

                                    /* Interactive What-If Simulator Sandbox */
                                    showSimulator &&
                                      (() => {
                                        const simVal =
                                          simSignalByLens[activeLensId] !== undefined
                                            ? simSignalByLens[activeLensId]
                                            : currentReport.intendedSignal || ''
                                        const draftVal = simDraftByLens[activeLensId] || ''
                                        const simRes = simResultByLens[activeLensId] || null
                                        const resolvedCount = Object.values(resolutions).filter(
                                          r => r && (r.status === 'fixed' || r.status === 'ignored')
                                        ).length
                                        return jsxs('div', {
                                          className: 'r95-well',
                                          style: {
                                            background: '#eef3ff',
                                            border: '1px solid #7a93c8',
                                            marginBottom: 10,
                                            display: 'grid',
                                            gap: 8
                                          },
                                          children: [
                                            jsxs('div', {
                                              style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 6 },
                                              children: [
                                                jsx('strong', {
                                                  style: { color: '#060084', fontSize: 12 },
                                                  children: '\u26A1 What-If Signal Simulator — Preview How Edits Shift Your Readout Before Publishing'
                                                }),
                                                jsx('span', {
                                                  style: { fontSize: 11, color: '#333' },
                                                  children: `${resolvedCount} marked fixed/ignored excluded automatically`
                                                })
                                              ]
                                            }),
                                            jsxs('div', {
                                              style: { display: 'grid', gap: 4 },
                                              children: [
                                                jsx('label', {
                                                  style: { fontSize: 11, fontWeight: 700 },
                                                  children: 'Target positioning (how you want this audience to read you):'
                                                }),
                                                jsx('input', {
                                                  className: 'r95-input',
                                                  value: simVal,
                                                  onChange: e =>
                                                    setSimSignalByLens(prev => ({ ...prev, [activeLensId]: e.target.value })),
                                                  placeholder: 'e.g. Staff distributed systems engineer shipping reliable Rust & Go infrastructure'
                                                })
                                              ]
                                            }),
                                            jsxs('div', {
                                              style: { display: 'grid', gap: 4 },
                                              children: [
                                                jsx('label', {
                                                  style: { fontSize: 11, fontWeight: 700 },
                                                  children: 'Draft bio / pinned README / updated experience blurb to test:'
                                                }),
                                                jsx('textarea', {
                                                  className: 'r95-input',
                                                  rows: 3,
                                                  style: { resize: 'vertical', fontFamily: 'inherit' },
                                                  value: draftVal,
                                                  onChange: e =>
                                                    setSimDraftByLens(prev => ({ ...prev, [activeLensId]: e.target.value })),
                                                  placeholder:
                                                    'Paste a draft GitHub/LinkedIn bio, flagship project summary, or reconciled role description to see how the scores and audience read respond...'
                                                })
                                              ]
                                            }),
                                            jsxs('div', {
                                              style: { display: 'flex', flexWrap: 'wrap', gap: 6 },
                                              children: [
                                                jsx('button', {
                                                  type: 'button',
                                                  className: 'r95-btn r95-btn--green',
                                                  disabled: simRunning,
                                                  onClick: handleRunSimulation,
                                                  children: simRunning ? 'Simulating...' : '\u26A1 Simulate Readout'
                                                }),
                                                jsx('button', {
                                                  type: 'button',
                                                  className: 'r95-btn',
                                                  disabled: isRunning,
                                                  onClick: handleStartAudit,
                                                  children: 'Re-Run Full Audit With This Positioning'
                                                }),
                                                draftVal.trim() &&
                                                  jsx('button', {
                                                    type: 'button',
                                                    className: 'r95-btn r95-btn--primary',
                                                    onClick: () =>
                                                      dispatchHermesSession(
                                                        `Optic · Ship ${activeLensMeta.label} Positioning`,
                                                        `Help me polish and apply this updated positioning across my resume/README/bio:\n\nTarget signal: ${simVal}\nDraft: ${draftVal}`
                                                      ).catch(e => setErrorMsg(e?.message || String(e))),
                                                    children: '\u26A1 Have Hermes Polish & Apply Draft'
                                                  })
                                              ]
                                            }),
                                            simRes?.simulatedReport &&
                                              jsxs('div', {
                                                className: 'r95-crt',
                                                style: { marginTop: 4, display: 'grid', gap: 6 },
                                                children: [
                                                  jsx('div', {
                                                    style: { color: '#55ff55', fontWeight: 700 },
                                                    children: `SIMULATED READOUT> ${simRes.simulatedReport.inferredSummary}`
                                                  }),
                                                  jsx('div', {
                                                    style: { display: 'flex', flexWrap: 'wrap', gap: 10 },
                                                    children: [
                                                      ['narrativeClarity', 'Narrative'],
                                                      ['crossSourceConsistency', 'Consistency'],
                                                      ['policyRiskExposure', 'Policy'],
                                                      ['privacyResidueHygiene', 'Privacy']
                                                    ].map(([k, lbl]) => {
                                                      const val = simRes.simulatedReport.categoryScores?.[k] ?? 0
                                                      const d = simRes.scoreDeltas?.[k] ?? 0
                                                      return jsx(
                                                        'span',
                                                        {
                                                          style: {
                                                            color: d > 0 ? '#55ff55' : d < 0 ? '#ff7777' : '#cccccc'
                                                          },
                                                          children: `${lbl}: ${val}/100 (${d > 0 ? `+${d}` : d})`
                                                        },
                                                        k
                                                      )
                                                    })
                                                  }),
                                                  simRes.audienceRead &&
                                                    (simRes.audienceRead.generous || simRes.audienceRead.skeptical) &&
                                                    jsxs('div', {
                                                      style: { color: '#55ffff', display: 'grid', gap: 4, marginTop: 2 },
                                                      children: [
                                                        simRes.audienceRead.generous &&
                                                          jsx('div', { children: `Good day: ${simRes.audienceRead.generous}` }),
                                                        simRes.audienceRead.skeptical &&
                                                          jsx('div', { children: `Skeptical day: ${simRes.audienceRead.skeptical}` })
                                                      ]
                                                    })
                                                ]
                                              })
                                          ]
                                        })
                                      })(),

                                    /* Seamless behind-the-scenes local audience perspective */
                                    activeAudienceRead?.text &&
                                      jsxs('div', {
                                        className: 'r95-well',
                                        style: { background: '#f7f8ff', marginBottom: 10 },
                                        children: [
                                          jsx('div', {
                                            style: { fontSize: 10, fontWeight: 700, color: '#060084', marginBottom: 4, textTransform: 'uppercase' },
                                            children: activeLensMeta.readHeading
                                          }),
                                          activeAudienceRead.generous || activeAudienceRead.skeptical
                                            ? jsxs('div', {
                                                style: { fontSize: 12, lineHeight: 1.55, display: 'grid', gap: 6 },
                                                children: [
                                                  activeAudienceRead.generous &&
                                                    jsxs('div', { children: [jsx('b', { children: 'On a good day: ' }), activeAudienceRead.generous] }),
                                                  activeAudienceRead.skeptical &&
                                                    jsxs('div', { children: [jsx('b', { children: 'On a skeptical day: ' }), activeAudienceRead.skeptical] }),
                                                  jsx('div', { style: { fontSize: 10, color: '#555' }, children: 'Written by a small model on your computer. A gut reaction, not a finding.' })
                                                ]
                                              })
                                            : jsx('div', {
                                                style: { fontSize: 12, whiteSpace: 'pre-wrap', lineHeight: 1.55 },
                                                children: activeAudienceRead.text
                                              })
                                        ]
                                      }),

                                    currentReport.primaryAccessRisk &&
                                      jsxs('div', {
                                        className: 'r95-crt',
                                        children: [
                                          jsx('span', { style: { color: '#ffff55', fontWeight: 700 }, children: 'KEY FRICTION> ' }),
                                          jsx('span', { style: { color: '#55ffff' }, children: currentReport.primaryAccessRisk })
                                        ]
                                      })
                                  ]
                                }),

                                /* 4 Calibrated Score Meters */
                                jsxs('div', {
                                  style: {
                                    display: 'grid',
                                    gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
                                    gap: 8
                                  },
                                  children: [
                                    jsx(ScoreMeter, {
                                      label: 'Narrative Clarity',
                                      score: currentReport.categoryScores?.narrativeClarity
                                    }),
                                    jsx(ScoreMeter, {
                                      label: 'Cross-Source Consistency',
                                      score: currentReport.categoryScores?.crossSourceConsistency
                                    }),
                                    jsx(ScoreMeter, {
                                      label: 'Policy & Tone',
                                      score: currentReport.categoryScores?.policyRiskExposure
                                    }),
                                    jsx(ScoreMeter, {
                                      label: 'Privacy Hygiene',
                                      score: currentReport.categoryScores?.privacyResidueHygiene
                                    })
                                  ]
                                }),

                                /* Evidence Cards Table (Active + Resolved Filter & Direct Hermes Fix Dispatch) */
                                (() => {
                                  const allCards = currentReport.evidenceCards || []
                                  const activeCards = allCards.filter(card => {
                                    const st = resolutions[findingKeyFor(card)]?.status
                                    return st !== 'fixed' && st !== 'ignored'
                                  })
                                  const resolvedCards = allCards.filter(card => {
                                    const st = resolutions[findingKeyFor(card)]?.status
                                    return st === 'fixed' || st === 'ignored'
                                  })
                                  return jsxs('fieldset', {
                                    className: 'r95-group',
                                    children: [
                                      jsx('legend', {
                                        children: `What We Found (${activeCards.length} active${resolvedCards.length ? ` · ${resolvedCards.length} resolved` : ''})`
                                      }),
                                      activeCards.length === 0
                                        ? jsx('div', {
                                            className: 'r95-well',
                                            children: resolvedCards.length
                                              ? `All ${resolvedCards.length} flagged item(s) marked resolved or ignored.`
                                              : 'No specific issues flagged in the reviewed sources.'
                                          })
                                        : jsx('div', {
                                            className: 'r95-well',
                                            style: { padding: 0, overflowX: 'auto' },
                                            children: jsxs('table', {
                                              className: 'r95-table',
                                              children: [
                                                jsx('thead', {
                                                  children: jsxs('tr', {
                                                    children: [
                                                      jsx('th', { children: 'Source' }),
                                                      jsx('th', { children: 'Recommendation' }),
                                                      jsx('th', { children: 'Details & Context' }),
                                                      jsx('th', { children: 'Actions' })
                                                    ]
                                                  })
                                                }),
                                                jsx('tbody', {
                                                  children: activeCards.map(card =>
                                                    jsxs(
                                                      'tr',
                                                      {
                                                        children: [
                                                          jsx('td', {
                                                            style: { whiteSpace: 'nowrap', fontWeight: 700 },
                                                            children: card.platform
                                                          }),
                                                          jsx('td', {
                                                            style: { whiteSpace: 'nowrap' },
                                                            children: jsx('span', {
                                                              style: {
                                                                ...verdictBadgeStyle(card.verdict),
                                                                padding: '2px 6px',
                                                                fontSize: 11,
                                                                fontWeight: 700
                                                              },
                                                              children: card.verdict
                                                            })
                                                          }),
                                                          jsxs('td', {
                                                            children: [
                                                              jsx('div', { style: { fontWeight: 600 }, children: card.excerpt }),
                                                              jsx('div', { style: { color: '#444', marginTop: 2 }, children: card.inferenceNote }),
                                                              card.culturalCalibrationNote &&
                                                                jsx('div', {
                                                                  style: { color: '#006400', marginTop: 2, fontWeight: 600 },
                                                                  children: `Cultural Context: ${card.culturalCalibrationNote}`
                                                                })
                                                            ]
                                                          }),
                                                          jsxs('td', {
                                                            style: { whiteSpace: 'nowrap' },
                                                            children: [
                                                              jsxs('div', {
                                                                style: { display: 'flex', gap: 4, flexWrap: 'wrap' },
                                                                children: [
                                                                  card.verdict !== 'Keep / Safe' &&
                                                                    jsx('button', {
                                                                      type: 'button',
                                                                      className: 'r95-btn r95-btn--primary',
                                                                      style: { minHeight: 22, padding: '1px 7px', fontSize: 11 },
                                                                      onClick: () => handleDispatchFindingToHermes(card, card.platform),
                                                                      children: '\u26A1 Fix with Hermes'
                                                                    }),
                                                                  jsx('button', {
                                                                    type: 'button',
                                                                    className: 'r95-btn',
                                                                    style: { minHeight: 22, padding: '1px 7px', fontSize: 11 },
                                                                    onClick: () => handleSetResolution(card, 'fixed'),
                                                                    children: '\u2713 Fixed'
                                                                  }),
                                                                  jsx('button', {
                                                                    type: 'button',
                                                                    className: 'r95-btn',
                                                                    style: { minHeight: 22, padding: '1px 7px', fontSize: 11 },
                                                                    onClick: () => handleSetResolution(card, 'ignored'),
                                                                    children: 'Ignore'
                                                                  })
                                                                ]
                                                              })
                                                            ]
                                                          })
                                                        ]
                                                      },
                                                      card.id
                                                    )
                                                  )
                                                })
                                              ]
                                            })
                                          }),
                                      resolvedCards.length > 0 &&
                                        jsxs('div', {
                                          style: { marginTop: 6 },
                                          children: [
                                            jsx('button', {
                                              type: 'button',
                                              className: 'r95-btn',
                                              style: { minHeight: 22, padding: '1px 8px', fontSize: 11 },
                                              onClick: () => setShowResolved(v => !v),
                                              children: showResolved
                                                ? `Hide Resolved / Ignored (${resolvedCards.length})`
                                                : `Show Resolved / Ignored (${resolvedCards.length})`
                                            }),
                                            showResolved &&
                                              jsx('div', {
                                                className: 'r95-well',
                                                style: { marginTop: 6, fontSize: 11, display: 'grid', gap: 4 },
                                                children: resolvedCards.map(card => {
                                                  const st = resolutions[findingKeyFor(card)]?.status
                                                  return jsxs(
                                                    'div',
                                                    {
                                                      style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 },
                                                      children: [
                                                        jsx('span', {
                                                          style: { color: '#555' },
                                                          children: `[${String(st).toUpperCase()}] ${card.platform}: ${card.excerpt}`
                                                        }),
                                                        jsx('button', {
                                                          type: 'button',
                                                          className: 'r95-btn',
                                                          style: { minHeight: 20, padding: '0 6px', fontSize: 10 },
                                                          onClick: () => handleSetResolution(card, 'open'),
                                                          children: 'Reopen'
                                                        })
                                                      ]
                                                    },
                                                    card.id
                                                  )
                                                })
                                              })
                                          ]
                                        })
                                    ]
                                  })
                                })(),

                                /* Action Plan */
                                jsxs('div', {
                                  style: {
                                    display: 'grid',
                                    gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
                                    gap: 10
                                  },
                                  children: [
                                    jsxs('fieldset', {
                                      className: 'r95-group',
                                      children: [
                                        jsx('legend', { children: 'Fix First · Risk Hygiene' }),
                                        jsx('div', {
                                          className: 'r95-well',
                                          style: { display: 'flex', flexDirection: 'column', gap: 10 },
                                          children: (() => {
                                            const activeHyg = (currentReport.hygieneChecklist || []).filter(item => {
                                              const st = resolutions[findingKeyFor(item)]?.status
                                              return st !== 'fixed' && st !== 'ignored'
                                            })
                                            if (activeHyg.length === 0) return jsx('div', { children: 'Nothing urgent.' })
                                            return activeHyg.map(item =>
                                              jsxs(
                                                'div',
                                                {
                                                  style: { paddingBottom: 8, borderBottom: '1px solid #e0e0e0' },
                                                  children: [
                                                    jsx('div', {
                                                      style: { fontWeight: 700 },
                                                      children: `[${String(item.priority || 'medium').toUpperCase()}] ${item.title}`
                                                    }),
                                                    jsx('div', { style: { fontSize: 12, color: '#333', marginTop: 2 }, children: item.rationale }),
                                                    jsxs('div', {
                                                      style: { display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 },
                                                      children: [
                                                        jsx('button', {
                                                          type: 'button',
                                                          className: 'r95-btn r95-btn--primary',
                                                          style: { minHeight: 22, padding: '1px 8px', fontSize: 11 },
                                                          onClick: () => handleDispatchFindingToHermes(item),
                                                          children: '\u26A1 Fix with Hermes'
                                                        }),
                                                        jsx('button', {
                                                          type: 'button',
                                                          className: 'r95-btn',
                                                          style: { minHeight: 22, padding: '1px 8px', fontSize: 11 },
                                                          onClick: () => handleSetResolution(item, 'fixed'),
                                                          children: '\u2713 Mark Fixed'
                                                        })
                                                      ]
                                                    })
                                                  ]
                                                },
                                                item.id
                                              )
                                            )
                                          })()
                                        })
                                      ]
                                    }),
                                    jsxs('fieldset', {
                                      className: 'r95-group',
                                      children: [
                                        jsx('legend', { children: 'Strengthen Your Signal' }),
                                        jsx('div', {
                                          className: 'r95-well',
                                          style: { display: 'flex', flexDirection: 'column', gap: 8 },
                                          children: (currentReport.signalUpgrades || []).map(item =>
                                            jsxs(
                                              'div',
                                              {
                                                children: [
                                                  jsx('div', {
                                                    style: { fontWeight: 700 },
                                                    children: `[${String(item.priority || 'medium').toUpperCase()}] ${item.title}`
                                                  }),
                                                  jsx('div', { style: { fontSize: 12, color: '#333' }, children: item.rationale }),
                                                  item.suggestedRewrite &&
                                                    jsxs('div', {
                                                      className: 'r95-crt',
                                                      style: { marginTop: 6 },
                                                      children: [
                                                        jsx('div', { style: { color: '#55ffff', marginBottom: 6 }, children: item.suggestedRewrite }),
                                                        jsx('button', {
                                                          type: 'button',
                                                          className: 'r95-btn',
                                                          onClick: () => copyToClipboard(item.suggestedRewrite, 'Suggested Rewrite'),
                                                          children: 'Copy Rewrite'
                                                        })
                                                      ]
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

                                /* Already working · What a stranger could connect · Accounts to list */
                                (() => {
                                  const ro = currentReport.readout || {}
                                  const blocks = []
                                  if ((ro.working || []).length)
                                    blocks.push(jsxs('fieldset', { className: 'r95-group', children: [
                                      jsx('legend', { children: 'Already Working' }),
                                      jsx('div', { className: 'r95-well', style: { fontSize: 12 }, children: ro.working.map((w, i) => jsx('div', { children: `• ${w}` }, i)) })
                                    ] }, 'working'))
                                  if ((ro.connectable || []).length)
                                    blocks.push(jsxs('fieldset', { className: 'r95-group', children: [
                                      jsx('legend', { children: 'What a Stranger Could Connect' }),
                                      jsx('div', { className: 'r95-well', style: { fontSize: 12, display: 'grid', gap: 6 },
                                        children: ro.connectable.map((c, i) => jsx('div', { children: (c.steps || []).join('  →  ') }, i)) })
                                    ] }, 'connect'))
                                  if ((ro.accountsToList || []).length)
                                    blocks.push(jsxs('fieldset', { className: 'r95-group', children: [
                                      jsx('legend', { children: 'Accounts You May Need to List' }),
                                      jsxs('div', { className: 'r95-well', style: { fontSize: 12 }, children: [
                                        ...ro.accountsToList.map((a, i) => jsx('div', { children: `• ${a.platform}: ${a.handle}` }, i)),
                                        jsx('div', { style: { marginTop: 6, color: '#555' }, children: 'Some visa forms ask for every social account from the last five years. Check this list is complete. Not legal advice.' })
                                      ] })
                                    ] }, 'accounts'))
                                  if ((ro.unchecked || []).length)
                                    blocks.push(jsxs('fieldset', { className: 'r95-group', children: [
                                      jsx('legend', { children: "Couldn't Check (Not Treated as Clean)" }),
                                      jsx('div', { className: 'r95-well', style: { fontSize: 12 }, children: ro.unchecked.map((u, i) => jsx('div', { children: `• ${u}` }, i)) })
                                    ] }, 'unchecked'))
                                  return blocks.length
                                    ? jsx('div', { style: { display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 10 }, children: blocks })
                                    : null
                                })(),

                                currentReport && currentReport.readout && currentReport.readout.remediation
                                  ? jsx(RemediationBlock, {
                                      remediation: currentReport.readout.remediation,
                                      lens: activeLensId,
                                      onDispatchPrompt: (t, p) =>
                                        dispatchHermesSession(t, p).catch(e => setErrorMsg(e?.message || String(e))),
                                      onCopy: copyToClipboard
                                    })
                                  : null,

                                currentReport && currentReport.footprintSketch && (currentReport.footprintSketch.nodes || []).length
                                  ? jsx(FootprintMap, {
                                      sketch: currentReport.footprintSketch,
                                      onDispatchPrompt: (t, p) =>
                                        dispatchHermesSession(t, p).catch(e => setErrorMsg(e?.message || String(e)))
                                    })
                                  : null,

                                /* Report Action Row */
                                jsxs('div', {
                                  style: { display: 'flex', flexWrap: 'wrap', gap: 8 },
                                  children: [
                                    jsx('button', {
                                      type: 'button',
                                      className: 'r95-btn r95-btn--primary',
                                      onClick: () =>
                                        openRepairChatInHermes(currentReport).catch(e => setErrorMsg(e?.message || String(e))),
                                      children: 'Open Fix Plan in Hermes Chat'
                                    }),
                                    currentMarkdown &&
                                      jsx('button', {
                                        type: 'button',
                                        className: 'r95-btn',
                                        onClick: () => copyToClipboard(currentMarkdown, 'Markdown Report'),
                                        children: 'Copy Markdown Report'
                                      }),
                                    jsx('button', {
                                      type: 'button',
                                      className: 'r95-btn',
                                      onClick: () =>
                                        copyToClipboard(
                                          JSON.stringify(
                                            {
                                              lens: currentReport.lens,
                                              intendedSignal: currentReport.intendedSignal,
                                              inferredSummary: currentReport.inferredSummary,
                                              categoryScores: currentReport.categoryScores
                                            },
                                            null,
                                            2
                                          ),
                                          'Shareable Summary'
                                        ),
                                      children: 'Copy Shareable Summary'
                                    })
                                  ]
                                })
                              ]
                            })),

                      /* ══ SOURCES & PRIVACY TAB ══ */
                      activeTab === 'privacy_sources' &&
                        jsxs('div', {
                          style: { display: 'flex', flexDirection: 'column', gap: 12 },
                          children: [
                            /* Privacy Cleanup Receipt */
                            jsxs('fieldset', {
                              className: 'r95-group',
                              children: [
                                jsx('legend', { children: 'Local Cleanup Verification' }),
                                !purgeReceipt
                                  ? jsx('div', {
                                      className: 'r95-well',
                                      children: 'Run an audit to see your privacy cleanup receipt.'
                                    })
                                  : jsxs('div', {
                                      className: 'r95-crt',
                                      children: [
                                        jsx('div', {
                                          style: { color: purgeReceipt.verified ? '#55ff55' : '#ff5555', fontWeight: 700, marginBottom: 4 },
                                          children: purgeReceipt.verified
                                            ? 'CLEANUP VERIFIED — Temporary local data cleared before going online'
                                            : 'CLEANUP PENDING'
                                        }),
                                        jsx('div', {
                                          children: `Cleared ${purgeReceipt.buffersCleared} temporary document buffer(s) and ${purgeReceipt.filesOverwritten} working file(s). Your own files were never modified.`
                                        }),
                                        jsx('div', {
                                          style: { color: '#55ffff', marginTop: 4 },
                                          children: `Public items carried into web check: ${purgeReceipt.preservedPublic?.handles ?? detectedHandles.length} handle(s), ${purgeReceipt.preservedPublic?.websites ?? detectedWebsites.length} website(s), ${purgeReceipt.preservedPublic?.links ?? detectedLinks.length} public link(s).`
                                        })
                                      ]
                                    })
                              ]
                            }),

                            /* Public Footprint Checked */
                            jsxs('fieldset', {
                              className: 'r95-group',
                              children: [
                                jsx('legend', { children: 'Public Footprint Checked (Handles, Websites & Links)' }),
                                jsxs('div', {
                                  className: 'r95-well',
                                  style: { display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12 },
                                  children: [
                                    jsxs('div', {
                                      children: [
                                        jsx('strong', { children: 'Handles: ' }),
                                        detectedHandles.length
                                          ? detectedHandles.map(h => `${h.platform}:@${h.handle}`).join(' · ')
                                          : 'None discovered yet'
                                      ]
                                    }),
                                    jsxs('div', {
                                      children: [
                                        jsx('strong', { children: 'Websites: ' }),
                                        detectedWebsites.length ? detectedWebsites.join(' · ') : 'None discovered'
                                      ]
                                    }),
                                    jsxs('div', {
                                      children: [
                                        jsx('strong', { children: 'Public Links: ' }),
                                        detectedLinks.length
                                          ? detectedLinks.slice(0, 10).map(l => l.url || l).join(' · ')
                                          : 'None extracted'
                                      ]
                                    })
                                  ]
                                })
                              ]
                            }),

                            /* Footprint Connections Summary */
                            ontologyFacts &&
                              jsxs('fieldset', {
                                className: 'r95-group',
                                children: [
                                  jsx('legend', { children: 'Cross-Source Summary' }),
                                  jsxs('div', {
                                    className: 'r95-well',
                                    style: { display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12 },
                                    children: [
                                      jsx('div', {
                                        children: `Roles & claims checked: ${ontologyFacts.claims} (${ontologyFacts.corroboratedClaims} backed by multiple sources) · Date/title mismatches: ${(ontologyFacts.contradictions || []).length}`
                                      }),
                                      jsx('div', {
                                        children: `Demonstrated topics: ${(ontologyFacts.signalSupport?.demonstratedTopics || []).join(', ') || 'None detected yet'}`
                                      }),
                                      (ontologyFacts.linkableIdentityClusters || []).length > 0 &&
                                        jsx('div', {
                                          children: `Reused handles across platforms: ${ontologyFacts.linkableIdentityClusters.map(c => c.join(' + ')).join(' ; ')}`
                                        })
                                    ]
                                  })
                                ]
                              }),

                            /* Public Source Coverage Table */
                            coverage &&
                              jsxs('fieldset', {
                                className: 'r95-group',
                                children: [
                                  jsx('legend', {
                                    children: `Public Web Coverage (${coverage.ok} found · ${coverage.notFound} not found · ${coverage.unavailable} unavailable · ${coverage.elapsedSeconds}s)`
                                  }),
                                  jsx('div', {
                                    className: 'r95-well',
                                    style: { padding: 0, overflowX: 'auto' },
                                    children: jsxs('table', {
                                      className: 'r95-table',
                                      children: [
                                        jsx('thead', {
                                          children: jsxs('tr', {
                                            children: [
                                              jsx('th', { children: 'Source' }),
                                              jsx('th', { children: 'Checked' }),
                                              jsx('th', { children: 'Result' }),
                                              jsx('th', { children: 'Note' })
                                            ]
                                          })
                                        }),
                                        jsx('tbody', {
                                          children: (coverage.sources || []).map((s, idx) =>
                                            jsxs(
                                              'tr',
                                              {
                                                children: [
                                                  jsx('td', { style: { fontWeight: 700 }, children: s.source }),
                                                  jsx('td', { style: { fontFamily: 'var(--r95-mono)' }, children: s.target }),
                                                  jsx('td', {
                                                    children: jsx('span', {
                                                      className: 'r95-badge',
                                                      style: sourceStatusStyle(s.status),
                                                      children: sourceStatusLabel(s.status)
                                                    })
                                                  }),
                                                  jsx('td', { children: s.detail || 'Checked' })
                                                ]
                                              },
                                              `${s.source}-${s.target}-${idx}`
                                            )
                                          )
                                        })
                                      ]
                                    })
                                  })
                                ]
                              }),

                            /* Possible Profiles (Never Scored Without Confirmation) */
                            possibleProfiles.length > 0 &&
                              jsxs('fieldset', {
                                className: 'r95-group',
                                children: [
                                  jsx('legend', { children: `Are These You? (${possibleProfiles.length})` }),
                                  jsx('div', {
                                    className: 'r95-well',
                                    style: { fontSize: 12, display: 'grid', gap: 6 },
                                    children: possibleProfiles.map((p, idx) => {
                                      const key = `${p.platform}:${String(p.target || '').replace(/^@/, '')}`.toLowerCase()
                                      const ans = answered[key]
                                      return jsxs(
                                        'div',
                                        {
                                          style: { display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' },
                                          children: [
                                            jsx('span', { style: { flex: 1, minWidth: 200 }, children: `${p.platform} ${p.target}${p.url ? ` — ${p.url}` : ''}` }),
                                            ans
                                              ? jsx('span', { style: { fontWeight: 700 }, children: ans === 'yes' ? 'Saved as yours' : 'Saved as not you' })
                                              : jsxs('span', { style: { display: 'flex', gap: 4 }, children: [
                                                  jsx('button', { type: 'button', className: 'r95-btn', onClick: () => answerProfile(p.platform, p.target, true), children: "Yes, it's me" }),
                                                  jsx('button', { type: 'button', className: 'r95-btn', onClick: () => answerProfile(p.platform, p.target, false), children: 'Not me' })
                                                ] })
                                          ]
                                        },
                                        `${p.platform}-${p.target}-${idx}`
                                      )
                                    })
                                  }),
                                  jsx('div', { style: { fontSize: 11, color: '#333', marginTop: 4 }, children: 'Same username as one of your accounts. Optic only checks accounts you confirm.' })
                                ]
                              })
                          ]
                        }),

                      /* ══ ACTIVITY LOG TAB ══ */
                      activeTab === 'activity' &&
                        jsxs('div', {
                          className: 'r95-crt',
                          style: { minHeight: 220 },
                          children: [
                            jsx('div', {
                              style: { color: '#ffff55', marginBottom: 8, fontWeight: 700 },
                              children: 'OPTIC ACTIVITY LOG'
                            }),
                            liveTrace.length === 0
                              ? jsx('div', {
                                  style: { color: '#aaaaaa' },
                                  children: 'Ready. Click "Run Audit" above to watch each step live.'
                                })
                              : liveTrace.map(st =>
                                  jsxs(
                                    'div',
                                    {
                                      style: { display: 'flex', gap: 10, marginBottom: 4, flexWrap: 'wrap' },
                                      children: [
                                        jsx('span', { style: { color: '#ffff55' }, children: `[${String(st.step).padStart(2, '0')}]` }),
                                        jsx('span', {
                                          style: { color: st.status === 'ok' ? '#55ff55' : '#ffaa55', minWidth: 150, fontWeight: 700 },
                                          children: st.code
                                        }),
                                        jsx('span', { style: { color: '#55ffff', flex: 1 }, children: st.detail }),
                                        jsx('span', { style: { color: '#888' }, children: `${st.elapsedMs}ms` })
                                      ]
                                    },
                                    st.step
                                  )
                                )
                          ]
                        }),

                      /* ══ ALLOWED FOLDERS TAB ══ */
                      activeTab === 'folders' &&
                        jsxs('div', {
                          style: { display: 'flex', flexDirection: 'column', gap: 12 },
                          children: [
                            jsx('div', {
                              style: { fontSize: 12 },
                              children:
                                'Optic reads only non-secret files inside these folders while offline, then clears its temporary copies before checking public websites. Keys, .env files, passwords, cookies, and DMs are strictly blocked.'
                            }),
                            jsx('div', {
                              className: 'r95-well',
                              style: { padding: 0, overflowX: 'auto' },
                              children: jsxs('table', {
                                className: 'r95-table',
                                children: [
                                  jsx('thead', {
                                    children: jsxs('tr', {
                                      children: [
                                        jsx('th', { children: 'Folder' }),
                                        jsx('th', { children: 'Type' }),
                                        jsx('th', { children: 'Path' }),
                                        jsx('th', { style: { width: 80 }, children: '' })
                                      ]
                                    })
                                  }),
                                  jsx('tbody', {
                                    children: (scope?.allowedRoots || []).map(r =>
                                      jsxs(
                                        'tr',
                                        {
                                          children: [
                                            jsx('td', { style: { fontWeight: 700 }, children: r.label }),
                                            jsx('td', { children: r.kind }),
                                            jsx('td', { style: { fontFamily: 'var(--r95-mono)' }, children: r.path }),
                                            jsx('td', {
                                              children: extraScopeSet.has(r.path)
                                                ? jsx('button', {
                                                    type: 'button',
                                                    className: 'r95-btn',
                                                    style: { minHeight: 22, padding: '1px 8px' },
                                                    onClick: () => handleRemoveScopeFolder(r.path),
                                                    children: 'Remove'
                                                  })
                                                : null
                                            })
                                          ]
                                        },
                                        r.path
                                      )
                                    )
                                  })
                                ]
                              })
                            }),
                            jsxs('div', {
                              style: { display: 'flex', gap: 8 },
                              children: [
                                jsx('input', {
                                  className: 'r95-input',
                                  value: newScopePath,
                                  onChange: e => setNewScopePath(e.target.value),
                                  onKeyDown: e => {
                                    if (e.key === 'Enter') handleAddScopeFolder()
                                  },
                                  placeholder: 'Add another folder path (e.g. ~/Documents/Career)'
                                }),
                                jsx('button', {
                                  type: 'button',
                                  className: 'r95-btn',
                                  onClick: handleAddScopeFolder,
                                  children: 'Add Folder'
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
          }),

          /* ── Classic Win95 3-Pane Status Bar ── */
          jsxs('div', {
            className: 'r95-statusbar',
            children: [
              jsx('div', {
                className: 'r95-status-pane',
                children: isRunning
                  ? `\u25CF Optic: ${jobState?.phase || 'Running'} (${jobState?.progress || 0}%)`
                  : '\u25CF Optic: Ready'
              }),
              jsx('div', {
                className: 'r95-status-pane',
                children: `Public footprint: ${detectedHandles.length} handle${detectedHandles.length === 1 ? '' : 's'} · ${detectedWebsites.length} site${detectedWebsites.length === 1 ? '' : 's'}`
              }),
              jsx('div', {
                className: 'r95-status-pane',
                children: `Context: ${region === 'us' ? 'US' : region === 'india' ? 'India' : 'Global'} · ${runExternal ? 'Local + Public' : 'Offline only'} · 18+ self-audit`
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
  description: 'Local-first personal footprint audit across Career, Founder, Visa, and Privacy lenses.',
  defaultEnabled: true,
  register(ctx) {
    ctx.register({
      id: 'page',
      area: ROUTES_AREA,
      data: { path: '/optic' },
      render: () => jsx(OpticReact95App, { ctx })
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
        label: 'Open Optic — Personal Footprint Audit',
        keywords: ['optic', 'footprint', 'audit', 'privacy', 'career', 'founder', 'visa'],
        run: () => host.navigate('/optic')
      }
    })
  }
}
