/**
 * 浏览器半边的渲染自检：把「我的」这一页真的渲染一遍。
 *
 * 用 jsdom 提供 DOM，用 react-dom 把插件注册的那个组件挂上去，接口用假的
 * fetch 应答——检查「我的」页面里既有个人信息，也有学情档案那一节。
 */
import { createRequire } from 'node:module'
import { readFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import vm from 'node:vm'

const projectRoot = dirname(fileURLToPath(import.meta.url))
const require = createRequire('/home/lingbao/.dsh/profiles/node_modules/react/package.json')
const React = require('react')
const { createRoot } = require('react-dom/client')
const { act } = require('react')
const { JSDOM } = await import('/home/lingbao/code/deepseek-harness/node_modules/jsdom/lib/api.js')

const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', { url: 'http://127.0.0.1:3080/' })
const { window } = dom
// react-dom 要全局的 window/document/navigator（jsdom 的那一份）。
for (const key of ['window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'Event', 'CustomEvent', 'requestAnimationFrame', 'cancelAnimationFrame', 'getComputedStyle', 'MutationObserver']) {
  try {
    globalThis[key] = window[key]
  } catch {
    Object.defineProperty(globalThis, key, { value: window[key], configurable: true, writable: true })
  }
}
globalThis.IS_REACT_ACT_ENVIRONMENT = true

// ── 把浏览器端 bundle 装起来 ──
const code = await readFile(join(projectRoot, 'lib/client.js'), 'utf8')
let registration = null
const sandbox = {
  window: { ...window, __ModuleLoader__: { load(entry) { registration = entry } } },
  document: window.document,
  require: (id) => {
    if (id === 'react') return React
    throw new Error(`unexpected require: ${id}`)
  },
  fetch: async (url) => ({
    json: async () => String(url).includes('xueqing')
      ? {
          ok: true,
          value: {
            path: '/home/teacher/.dsh/profiles/web/user-profile/xueqing.md',
            exists: true,
            updatedAt: '2026-11-30T08:00:00.000Z',
            text: '# 学情档案\n\n## 三、当前基线\n\n- 完形填空连续三次得分率低于 60%\n',
          },
        }
      : {
          ok: true,
          value: { stage: '初中', grade: '八年级', subject: '英语', textbook: '浙教版', semester: 'first', system: '五四' },
        },
  }),
  console,
  setTimeout,
  clearTimeout,
  AbortController,
  AbortSignal,
  queueMicrotask,
  URL,
  URLSearchParams,
}
sandbox.globalThis = sandbox
vm.createContext(sandbox)
vm.runInContext(code, sandbox)

const plugin = registration.factory(sandbox.require)

// ── 假的 cordis 上下文，把组件抓出来 ──
const dicts = {}
let section = null
const ctx = {
  locale: {
    register(ns, dict) { dicts[ns] = dict; return () => {} },
    bind(ns) { return (key) => dicts[ns]?.zh?.[key] ?? key },
  },
  slots: {
    entriesOfSlot() { return [] },
    register(options, component) {
      if (options.id === 'profile') section = component
      return () => {}
    },
    inject(name, factory) { factory() },
  },
  logger: { warn() {}, error() {} },
  effect(fn) { fn(); return () => {} },
}
plugin.apply(ctx)
if (section === undefined) throw new Error('「我的」组件没有注册上')

// ── 渲染 ──
globalThis.IS_REACT_ACT_ENVIRONMENT = true
const container = window.document.getElementById('root')
const root = createRoot(container)
await act(async () => {
  root.render(React.createElement(section, { t: (key) => dicts.teachExpertsProfile?.zh?.[key] ?? key }))
})
await act(async () => { await new Promise((resolve) => setTimeout(resolve, 50)) })

const html = container.innerHTML
const checks = [
  ['学段字段在', html.includes('学段')],
  ['读到了学段值', html.includes('初中')],
  ['读到了教材版本', html.includes('浙教版')],
  ['学情档案一节在', html.includes('学情档案')],
  ['显示了档案路径', html.includes('user-profile/xueqing.md')],
  ['显示了档案正文', html.includes('完形填空')],
]
for (const [label, ok] of checks) {
  process.stdout.write(`${ok ? 'OK  ' : 'FAIL'} ${label}\n`)
  if (!ok) process.exitCode = 1
}
await act(async () => { root.unmount() })
process.stdout.write(process.exitCode === 1 ? '\n渲染自检未通过\n' : '\nOK: 「我的」页面渲染正常。\n')
