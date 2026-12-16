/* Preview host: mounts the Optic panel the way Hermes Desktop does, against the real backend. */
import { createRoot } from 'react-dom/client'
import { jsx, jsxs } from 'react/jsx-runtime'
import plugin from '../plugin.js'

const API = '/api/plugins/optic'

async function rest(path, init = {}) {
  const opts = { method: init.method || 'GET', headers: { Accept: 'application/json' } }
  if (init.body !== undefined) {
    opts.headers['Content-Type'] = 'application/json'
    opts.body = typeof init.body === 'string' ? init.body : JSON.stringify(init.body)
  }
  const res = await fetch(API + path, opts)
  const text = await res.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = text
  }
  if (!res.ok) {
    const detail = data && typeof data === 'object' ? data.detail || data.error : data
    throw new Error(typeof detail === 'string' && detail ? detail : `${res.status} ${res.statusText}`)
  }
  return data
}

const slots = []
plugin.register({ register: s => slots.push(s), rest })
const page = slots.find(s => s.area === 'routes')
const nav = slots.filter(s => s.area === 'sidebar-nav')

function Frame() {
  return jsxs('div', {
    className: 'pv-frame',
    children: [
      jsxs('aside', {
        className: 'pv-side',
        children: [
          jsx('div', { className: 'pv-host', children: 'Hermes (preview)' }),
          jsx('div', { className: 'pv-item', children: 'Chats' }),
          jsx('div', { className: 'pv-item', children: 'Agents' }),
          ...nav.map(n => jsx('div', { className: 'pv-item is-on', children: n.data.label }, n.id))
        ]
      }),
      jsx('main', { className: 'pv-main', children: page ? page.render() : 'No page registered.' })
    ]
  })
}

createRoot(document.getElementById('root')).render(jsx(Frame, {}))
