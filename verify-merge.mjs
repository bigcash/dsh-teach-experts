/**
 * 合并后的自检脚本：确认宿主半边的导出形状、浏览器半边挂上的两个槽位，
 * 以及「旧插件还挂在浏览器里」时插件依然能装上（locale 命名空间被占时不能崩）。
 */
import { createRequire } from 'node:module'
import { readFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import vm from 'node:vm'

const root = dirname(fileURLToPath(import.meta.url))

// ── 1. 宿主半边 ──
const host = await import(join(root, 'lib/index.js'))
console.log('host name       :', host.name)
console.log('host inject     :', JSON.stringify(host.inject))
console.log('host apply      :', typeof host.apply)
console.log('host has default:', 'default' in host, '(必须为 false：default 导出会让 inject 失效)')
if (host.name !== '教学专家') throw new Error('bad host name')
if (!Array.isArray(host.inject) || !host.inject.includes('skills') || !host.inject.includes('profileContext')) {
  throw new Error('bad host inject')
}
if (typeof host.apply !== 'function' || 'default' in host) throw new Error('bad host shape')

// ── 2. 浏览器半边 ──
const code = await readFile(join(root, 'lib/client.js'), 'utf8')
let registration = null
const win = {
  __ModuleLoader__: {
    load(entry) { registration = entry },
  },
}
// React 是平台单例：从宿主的 node_modules 里取。
const react = createRequire('/home/lingbao/.dsh/profiles/node_modules/react/package.json')('react')

/**
 * 造一份浏览器端上下文。
 *
 * locale 服务对同一个命名空间只允许注册一次（重复注册会抛）——这里照抄内核
 * 的行为，好让「旧插件还挂着」的过渡期能被测出来。
 * @param {object} taken - 已经被别人占住的命名空间。
 * @returns {object} 上下文。
 */
function makeContext(taken = {}) {
  const ctx = {
    locale: {
      dicts: { ...taken },
      register(ns, dict) {
        if (ns in this.dicts) throw new Error(`locale namespace "${ns}" already has locale "zh"`)
        this.dicts[ns] = dict
        return () => {}
      },
      bind(ns) { return (key) => ctx.locale.dicts[ns]?.[key] ?? key },
    },
    slots: {
      entriesOfSlot() { return [] },
      register(options, component) {
        // 照抄内核：同一格（id）里同一个优先级只能有一个，重复会抛。
        const taken = ctx.slots.registered.find((row) => row.options.id === options.id && (row.options.priority ?? 0) === (options.priority ?? 0))
        if (taken !== undefined) {
          throw new Error(`list slot "${options.name}" already has an entry with id "${options.id}" at priority ${options.priority ?? 0}`)
        }
        ctx.slots.registered.push({ options, component })
        return () => {}
      },
      inject(name, factory) { ctx.slots.injected.push({ name, factory }); factory() },
      registered: [],
      injected: [],
    },
    logger: { warn() {}, error() {} },
    effect(fn) { fn(); return () => {} },
  }
  return ctx
}

const sandbox = {
  window: win,
  document: {
    head: { appendChild() {} },
    createElement: () => ({ setAttribute() {}, get style() { return {} } }),
    getElementById: () => null,
    querySelector: () => null,
  },
  require: (id) => {
    if (id === 'react') return react
    throw new Error(`unexpected require: ${id}`)
  },
  console,
}
sandbox.globalThis = sandbox
vm.createContext(sandbox)
vm.runInContext(code, sandbox)

console.log('bundle id       :', registration.id)
console.log('bundle exports  :', Object.keys(registration.factory(sandbox.require)).join(', '))
const plugin = registration.factory(sandbox.require)
console.log('plugin name     :', plugin.name)
console.log('plugin inject   :', JSON.stringify(plugin.inject))

// 场景一：干净的环境。
const ctx = makeContext()
plugin.apply(ctx)
console.log('slots injected  :', ctx.slots.injected.map((row) => row.name).join(', '))
console.log('slots registered:', ctx.slots.registered.map((row) => `${row.options.name}#${row.options.id}`).join(', '))
console.log('locale ns       :', Object.keys(ctx.locale.dicts).join(', '))
for (const ns of Object.keys(ctx.locale.dicts)) {
  const dict = ctx.locale.dicts[ns]
  console.log(`  ${ns}: zh=${Object.keys(dict.zh ?? {}).length} en=${Object.keys(dict.en ?? {}).length}`)
}
if (ctx.slots.injected.length !== 2) throw new Error('expected 2 slots')
if (!ctx.slots.registered.some((row) => row.options.id === '教学专家')) throw new Error('missing 教学专家 slot')
if (!ctx.slots.registered.some((row) => row.options.id === 'profile')) throw new Error('missing profile slot')
if (!('教学专家' in ctx.locale.dicts) || !('teachExpertsProfile' in ctx.locale.dicts)) throw new Error('missing locale ns')

// 场景二：旧插件还挂在浏览器里（`userProfile` 命名空间已经被占）。
const stale = makeContext({ teachExpertsProfile: { zh: { nav: '我的' }, en: { nav: 'Me' } } })
plugin.apply(stale)
console.log('\n旧插件还挂着时：')
console.log('  slots injected  :', stale.slots.injected.map((row) => row.name).join(', '))
console.log('  slots registered:', stale.slots.registered.map((row) => `${row.options.name}#${row.options.id}`).join(', '))
if (stale.slots.injected.length !== 2) throw new Error('stale scenario: expected 2 slots')
if (!stale.slots.registered.some((row) => row.options.id === '教学专家')) throw new Error('stale scenario: missing 教学专家 slot')
if (!stale.slots.registered.some((row) => row.options.id === 'profile')) throw new Error('stale scenario: missing profile slot')

// 场景三：合并前那个插件已经占了「我的」那一格（同一个 id、同一个优先级）。
// 这时内核会抛，插件必须换一个优先级继续注册（优先级低的先渲染）。
const taken = makeContext()
taken.slots.registered.push({ options: { name: 'settings.section', id: 'profile', order: -9, priority: 0 }, component: () => {} })
plugin.apply(taken)
console.log('\n格子已被占时：')
console.log('  slots registered:', taken.slots.registered.map((row) => `${row.options.name}#${row.options.id}(priority ${row.options.priority ?? 0})`).join(', '))
const mine = taken.slots.registered.filter((row) => row.options.id === 'profile')
if (mine.length !== 2) throw new Error('taken scenario: expected the merged entry plus the incumbent')
if ((mine[1].options.priority ?? 0) >= (mine[0].options.priority ?? 0)) throw new Error('taken scenario: merged entry must win the cell')

console.log('\nOK: 合并后的插件两半都正常。')
