/**
 * 合并后的宿主半边自检（临时）：清单接口、读写接口、自动注入三条路径都过一遍。
 */
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

const host = await import(pathToFileURL(join(import.meta.dirname, 'lib/index.js')).href)

const dir = await mkdtemp(join(tmpdir(), 'dsh-teach-experts-'))
const routes = new Map()
const handlers = new Map()
const skills = [
  { name: '教学-教学设计', description: '写教案', path: join(dir, 'SKILL.md') },
  { name: '教学-学生评语', description: '写评语' },
  { name: 'demo-skill', description: '不该出现在清单里' },
]

const ctx = {
  profileContext: { patchPath: join(dir, 'cordis.patch.yml') },
  connection: {
    fetch: {
      register({ path, methods, fetch }) {
        routes.set(path, { methods, fetch })
        return () => {}
      },
    },
  },
  skills: { list: async () => skills },
  logger: { warn: console.warn, error: console.error },
  effect(fn) { fn(); return () => {} },
  on(name, handler) { handlers.set(name, handler) },
  get() { return undefined },
}

host.apply(ctx)
console.log('registered routes:', [...routes.keys()].join(', '))
if (!routes.has('/api/dsh-teach-experts/skills')) throw new Error('missing skills route')
if (!routes.has('/api/dsh-teach-experts/profile')) throw new Error('missing profile route')
if (!routes.has('/api/dsh-user-profile/profile')) throw new Error('missing legacy profile route')
if (!routes.has('/api/dsh-teach-experts/xueqing')) throw new Error('missing xueqing route')

// ── 清单接口 ──
const skillsRes = await routes.get('/api/dsh-teach-experts/skills').fetch(new Request('http://x'))
const skillsPayload = await skillsRes.json()
console.log('skills ok       :', skillsPayload.ok)
console.log('skills names    :', skillsPayload.value.map((row) => row.name).join(', '))
if (skillsPayload.value.length !== 2) throw new Error('skills list wrong')

// ── 个人信息：读（缺省） → 写 → 读 ──
const profileRoute = routes.get('/api/dsh-teach-experts/profile')
const readRes = await profileRoute.fetch(new Request('http://x'))
const readPayload = await readRes.json()
console.log('profile default :', JSON.stringify(readPayload.value))

const writeRes = await profileRoute.fetch(new Request('http://x', {
  method: 'POST',
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify({ stage: '初中', grade: '八年级', subject: '英语', textbook: '浙教版', semester: 'first', system: '五四', bogus: 'x' }),
}))
const writePayload = await writeRes.json()
console.log('profile write   :', JSON.stringify(writePayload.value))
if (writePayload.value.stage !== '初中' || 'bogus' in writePayload.value) throw new Error('profile write wrong')

const reread = await (await profileRoute.fetch(new Request('http://x'))).json()
if (reread.value.textbook !== '浙教版') throw new Error('profile roundtrip failed')
console.log('profile file    :', await readFile(join(dir, 'user-profile', 'user-profile.json'), 'utf8').then((t) => t.trim().replace(/\s+/g, ' ')))

// 旧插件的路径指向同一个处理函数（浏览器里还挂着旧的那半边时它照样能用）。
const legacyRoute = routes.get('/api/dsh-user-profile/profile')
const legacyPayload = await (await legacyRoute.fetch(new Request('http://x'))).json()
console.log('legacy route    :', JSON.stringify(legacyPayload.value).slice(0, 60))
if (legacyPayload.value.textbook !== '浙教版') throw new Error('legacy route wrong')

// ── 学情档案：读（还没有时为空） ──
const xueqingRoute = routes.get('/api/dsh-teach-experts/xueqing')
const emptyXueqing = await (await xueqingRoute.fetch(new Request('http://x'))).json()
console.log('xueqing empty   :', JSON.stringify(emptyXueqing.value))
if (emptyXueqing.value.exists !== false) throw new Error('xueqing should not exist yet')
if (!emptyXueqing.value.path.endsWith('user-profile/xueqing.md')) throw new Error('xueqing path wrong')

// 技能写回档案之后，接口能读到，注入里也会带上（跨会话）。
await mkdir(join(dir, 'user-profile'), { recursive: true })
await writeFile(join(dir, 'user-profile', 'xueqing.md'), '# 学情档案\n\n## 三、当前基线\n\n- 八年级英语：完形填空连续三次得分率低于 60%\n', 'utf8')
const xueqing = await (await xueqingRoute.fetch(new Request('http://x'))).json()
console.log('xueqing exists  :', xueqing.value.exists, '| updatedAt:', xueqing.value.updatedAt)
if (xueqing.value.exists !== true) throw new Error('xueqing not found')
if (!xueqing.value.text.includes('完形填空')) throw new Error('xueqing content wrong')

// ── 自动注入：用户消息里的 /教学-xxx 手势 ──
const preStep = handlers.get('agent/pre-step')
const agent = { id: 'agent-1' }
const decision = { kind: 'ok', messages: [{ id: 'm1', role: 'user', content: [{ type: 'text', text: '/教学-教学设计 帮我写份教案' }], source: { kind: 'user' } }] }
const out = await preStep({ agent, messages: decision.messages, signal: new AbortController().signal }, async () => decision)
console.log('injected msgs   :', out.messages.length)
console.log('injected text   :', out.messages.at(-1).content[0].text.replace(/\n/g, ' | '))
console.log('injected source :', out.messages.at(-1).source.kind, JSON.stringify(out.messages.at(-1).source.sections))
if (out.messages.length !== 2) throw new Error('profile not injected')
if (!out.messages.at(-1).content[0].text.includes('学段：初中')) throw new Error('profile text wrong')
if (!out.messages.at(-1).content[0].text.includes('<learning_profile>')) throw new Error('xueqing not injected')
if (!out.messages.at(-1).content[0].text.includes('完形填空')) throw new Error('xueqing text wrong')
if (!out.messages.at(-1).source.sections.some((row) => row.name === '学情档案')) throw new Error('xueqing section missing')

// 没有手势时不注入
const plain = await preStep({ agent: { id: 'agent-2' }, messages: [{ id: 'm', role: 'user', content: [{ type: 'text', text: '你好' }], source: { kind: 'user' } }], signal: new AbortController().signal }, async () => ({ kind: 'ok', messages: [] }))
if (plain.messages.length !== 0) throw new Error('should not inject without gesture')

// ── 自动注入：模型自己用 skill 工具加载教学-* 技能 ──
const toolsResult = handlers.get('tools/result')
const agent3 = { id: 'agent-3' }
toolsResult({ name: 'skill', agent: agent3 }, { isError: false, content: [{ type: 'text', text: '<skill_content name="教学-学生评语">…</skill_content>' }] })
const out3 = await preStep({ agent: agent3, messages: [], signal: new AbortController().signal }, async () => ({ kind: 'ok', messages: [] }))
console.log('tool-path inject:', out3.messages.length === 1 ? 'yes' : 'NO')
if (out3.messages.length !== 1) throw new Error('tool path injection failed')

await rm(dir, { recursive: true, force: true })
console.log('\nOK: 宿主半边三条路径都正常。')
