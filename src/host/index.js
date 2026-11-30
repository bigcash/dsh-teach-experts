/**
 * dsh-teach-experts 的宿主半边。
 *
 * 这个插件由原来的两个插件合并而来（`dsh-teach-experts` + `dsh-user-profile`），
 * 现在一个包里同时管着三件事：
 *
 * 1. **教学专家清单**：把内核注册表里 `教学-*` 前缀的条目送到浏览器端的快捷条
 *    （新会话页「教学专家」那一排）。
 * 2. **「我的」个人信息的读写**：学段、年级、学科、教材版本、学期、地区、学制。
 * 3. **自动注入**：对话里用到教学专家时，把「我的」里的信息一并注入上下文，
 *    模型不必再反问用户。
 *
 * ── 关于教学专家的加载 ──
 *
 * DSH 支持中文技能名：`教学-教学设计` 这类名字符合内核的技能名语法
 * （`/^[\p{L}\p{N}]+(?:-[\p{L}\p{N}]+)*$/u`），会被正常登记，也会出现在
 * `skills.list` 里；`/教学-xxx` 手势同样由内核的 pre-step 监听器处理——它按
 * 名字在手势里解析技能，并把技能正文按 `<skill_content>` 形状注入这一轮。
 *
 * 所以清单这一块只留一件事：**清单**。加载与手势注入都交给内核。
 *
 * 清单里的 `tags` 不在内核的摘要里（内核只暴露 `metadata`），所以这里从
 * 技能文件自己的 frontmatter 读一次，只为面板上的标签。
 */
import { randomUUID } from 'node:crypto'
import { mkdir, readFile, stat, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'

/**
 * 插件名。
 *
 * 插件自己的身份是中文的（`教学专家`）；包名 `dsh-teach-experts` 保持 ASCII
 * 是 npm 的硬性要求（依赖名只能是 URL 友好的 ASCII 字符），Loader 行用的是
 * `ui-教学专家`。
 */
export const name = '教学专家'
/**
 * 宿主服务依赖。
 *
 * - `connection`：共享 /api 通道（与浏览器同源、带登录态）；
 * - `skills`：内核的技能注册表（教学专家清单从这里读）；
 * - `profileContext`：配置文件所在的位置（「我的」的数据目录与它同级）。
 */
export const inject = ['connection', 'skills', 'profileContext']

/**
 * 浏览器端读取技能清单的接口路径。
 *
 * 路径保持 ASCII：它是 URL 路径，中文要转义成百分号编码，两边都要对齐。
 */
const SKILLS_API_PATH = '/api/dsh-teach-experts/skills'
/** 浏览器端读写个人信息的接口路径。 */
const PROFILE_API_PATH = '/api/dsh-teach-experts/profile'
/**
 * 合并前 `dsh-user-profile` 插件用的接口路径。
 *
 * 合并后浏览器端可能还挂着旧插件的那半边（宿主热更新不会卸载已经挂载的
 * 客户端插件），所以这里保留一条同名路由指向同一个处理函数：老的那半边
 * 读到的还是同一份数据，不会因为接口改名而变成「读取个人信息失败」。
 */
const LEGACY_PROFILE_API_PATH = '/api/dsh-user-profile/profile'
/** 浏览器端读学情档案的接口路径。 */
const XUEQING_API_PATH = '/api/dsh-teach-experts/xueqing'
/** 教学专家的前缀：技能名以它开头。 */
const TEACH_PREFIX = '教学-'
/** 管着学情档案的技能名（档案放在它旁边，或由它写回 profile 数据目录）。 */
const XUEQING_SKILL = '教学-学情分析'

/**
 * 与配置文件同级的目录名（「我的」的数据目录）。
 *
 * 目录名沿用合并前的 `user-profile`，这样老用户已经填好的信息不用搬家。
 */
const DATA_DIR_NAME = 'user-profile'
/** 数据文件名。 */
const DATA_FILE_NAME = 'user-profile.json'
/**
 * 学情档案的文件名。
 *
 * 它和「我的」的个人信息放在同一个目录里（profile 目录内、配置文件旁边）：
 * 落在磁盘上而不是会话里，所以换会话、换对话都还在（跨会话）。
 */
const XUEQING_FILE_NAME = 'xueqing.md'
/** 请求体上限（表单正文很小）。 */
const MAX_BODY_BYTES = 512 * 1024
/** 注入消息的来源标识：界面据此把它渲染成一行「上下文注入」。 */
const PROFILE_SOURCE_KIND = 'user-profile'
/** 注入给模型的学情正文上限（超出部分截断并注明）。 */
const MAX_XUEQING_CHARS = 4000

/**
 * `/name` 手势的语法：斜杠 + 名字串（Unicode 字母与数字，用连字符相连）。
 *
 * 内核现在也认中文技能名了，这里的语法与内核一致：左右边界另外判（见
 * `opensGesture` / `endsRun`），所以两边命中的是同一批手势。
 */
const SKILL_GESTURE = /\/([\p{L}\p{N}]+(?:-[\p{L}\p{N}]+)*)/gu

/**
 * 解析 SKILL.md 的 frontmatter，取出 tags。
 *
 * 只做浅解析：字段值按「第一个冒号」切分，tags 按空白分词——教学专家的
 * tags 都是单行文本，够用。
 * @param {string} path - SKILL.md 的路径。
 * @returns {Promise<string[]>} 标签。
 */
async function readTags(path) {
  let raw
  try {
    raw = await readFile(path, 'utf8')
  } catch (error) {
    return []
  }
  const normalized = raw.replace(/^\uFEFF/u, '')
  const match = /^---[ \t]*\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)/u.exec(normalized)
  if (match === null) return []
  for (const line of match[1].split(/\r?\n/u)) {
    const pair = /^([A-Za-z0-9_-]+)[ \t]*:[ \t]*(.*)$/u.exec(line)
    if (pair === null) continue
    if (pair[1] !== 'tags') continue
    const value = pair[2].trim()
    const unquoted = (value.startsWith('"') && value.endsWith('"') && value.length >= 2)
      || (value.startsWith("'") && value.endsWith("'") && value.length >= 2)
      ? value.slice(1, -1)
      : value
    return unquoted.split(/\s+/u).filter((tag) => tag !== '')
  }
  return []
}

/**
 * 内核注册表里的教学专家。
 *
 * 清单必须按 **作用域**读：内核的 skill 注册表是分层的——随包分发的技能在宿主
 * 层，用户级技能（`~/.dsh/skills`）在 preset 自己的层里（web 部署把宿主层的
 * `skill-filesystem` 关掉了，由 preset 负责本地发现）。不按作用域读就只能看见
 * 随包分发的那几个，用户自己的教学专家会一条都不出现。
 * @param {object} ctx - 宿主 cordis 上下文。
 * @returns {Promise<Array<{name: string, description: string, tags: string[]}>>} 教学专家列表。
 */
async function teachingExperts(ctx) {
  const registry = ctx.skills ?? ctx.get?.('skills')
  if (registry === undefined) return []
  const skills = await scopedSkills(ctx, registry)
  const experts = []
  for (const skill of skills) {
    if (typeof skill?.name !== 'string' || !skill.name.startsWith(TEACH_PREFIX)) continue
    experts.push({
      name: skill.name,
      description: typeof skill.description === 'string' ? skill.description : '',
      tags: typeof skill.path === 'string' ? await readTags(skill.path) : [],
    })
  }
  experts.sort((a, b) => a.name.localeCompare(b.name, 'zh-Hans-CN'))
  return experts
}

/**
 * 按默认 preset 的作用域读技能表。
 *
 * 默认 preset 就是新会话页面那套配置：用户发第一条消息时用的也是它，所以这里
 * 读到的技能清单与用户在对话里能用的技能一致。拿不到 preset（宿主没挂）时退回
 * 宿主层的清单。
 * @param {object} ctx - 宿主 cordis 上下文。
 * @param {{list: (options: object) => Promise<Array<{name: string, path?: string}>>}} registry - skill 注册表。
 * @returns {Promise<Array<{name: string, path?: string}>>} 技能摘要。
 */
async function scopedSkills(ctx, registry) {
  const presets = ctx.get?.('agentPresets')
  if (presets === undefined) return await registry.list({})
  try {
    await using lease = await presets.acquireScope()
    return await registry.list({ scope: lease.key })
  } catch (error) {
    return await registry.list({})
  }
}

/**
 * 学期缺省值：2~7 月是下学期，其余时间是上学期。
 *
 * 存的是 `first` / `second`（与语言无关），显示时才翻译。
 * @param {Date} now - 当前时间。
 * @returns {string} 'first' 或 'second'。
 */
function defaultSemester(now = new Date()) {
  const month = now.getMonth() + 1
  return month >= 2 && month <= 7 ? 'second' : 'first'
}

/** 缺省值：除学期按月份推算外，其余留空。 */
function defaults() {
  return {
    stage: '',
    grade: '',
    subject: '',
    textbook: '',
    semester: defaultSemester(),
    province: '',
    city: '',
    district: '',
    system: '',
  }
}

/** 只保留已知字段，缺省补齐。 */
function normalize(raw) {
  const value = defaults()
  if (raw === null || typeof raw !== 'object') return value
  for (const key of Object.keys(value)) {
    const incoming = Reflect.get(raw, key)
    if (typeof incoming === 'string') value[key] = incoming
  }
  if (value.semester !== 'first' && value.semester !== 'second') value.semester = defaultSemester()
  return value
}

/**
 * 把个人信息渲染成给模型看的正文与给界面看的分节。
 *
 * 空字段整条略过；地区由省份、城市、区拼成一条。
 * @param {object} profile - 个人信息。
 * @returns {{text: string, sections: Array<{name: string, text: string}>}|undefined} 渲染结果；什么都没填时为 undefined。
 */
function renderProfile(profile) {
  const semester = profile.semester === 'second' ? '下学期' : '上学期'
  const region = [profile.province, profile.city, profile.district].filter((part) => part !== '').join(' ')
  const values = [
    ['学段', profile.stage],
    ['年级', profile.grade],
    ['学科', profile.subject],
    ['教材版本', profile.textbook],
    ['学期', semester],
    ['地区', region],
    ['学制', profile.system],
  ].filter((pair) => pair[1] !== '')
  if (values.length === 0) return undefined
  const sections = values.map(([name, text]) => ({ name, text }))
  const text = [
    '<user_profile>',
    '以下是当前用户（「我的」设置页）填写的个人信息，可直接采用，不要重复询问；未填写的项目请按需询问用户。',
    ...values.map(([name, value]) => `${name}：${value}`),
    '</user_profile>',
  ].join('\n')
  return { text, sections }
}

/**
 * 斜杠左边能不能开手势：文本开头、空白之后，或者非 ASCII 字符之后。
 *
 * 中文句子里的名字面没有空格，所以非 ASCII 字符也算边界；而 ASCII 单词
 * 紧跟斜杠时那是路径（`foo/bar`），不算手势。
 * @param {string} text - 完整文本。
 * @param {number} index - 斜杠的位置。
 * @returns {boolean} 能不能开手势。
 */
function opensGesture(text, index) {
  if (index === 0) return true
  const before = text[index - 1]
  if (before === undefined) return true
  return /\s/u.test(before) || /[^\x00-\x7F]/u.test(before)
}

/**
 * 名字串右边是不是收尾：文本结尾、空白之后，或者（非 ASCII 名字 + 非 ASCII 字符）。
 *
 * 中文句子里的名字后面常常直接跟汉字，所以非 ASCII 字符也算收尾；但 ASCII
 * 名字后面跟 ASCII 字符时那是更长的一串（`/demo-x`），不算手势。
 * @param {string} run - 名字串。
 * @param {string | undefined} after - 名字串后面的字符；文本结尾时是 undefined。
 * @returns {boolean} 是不是收尾。
 */
function endsRun(run, after) {
  if (after === undefined) return true
  if (/\s/u.test(after)) return true
  return /[^\x00-\x7F]/u.test(run) && /[^\x00-\x7F]/u.test(after)
}

/**
 * 本步认领的消息里是否出现了 教学-* 的技能手势。
 *
 * 只扫用户自己发的消息，别的来源伪造不了这个手势。
 * @param {readonly object[]} messages - 本步认领的消息。
 * @returns {boolean} 是否命中。
 */
function hasTeachGesture(messages) {
  if (!Array.isArray(messages)) return false
  for (const message of messages) {
    if (message?.source?.kind !== 'user') continue
    const content = Array.isArray(message.content) ? message.content : []
    for (const block of content) {
      if (block?.type !== 'text') continue
      for (const match of block.text.matchAll(SKILL_GESTURE)) {
        const name = match[1]
        if (name === undefined || !name.startsWith(TEACH_PREFIX)) continue
        if (!opensGesture(block.text, match.index)) continue
        if (!endsRun(name, block.text[match.index + match[0].length])) continue
        return true
      }
    }
  }
  return false
}

/**
 * 把学情档案渲染成给模型看的正文。
 *
 * 档案是「教学-学情分析」等技能写回的本班学情结论，放在 profile 的数据目录里，
 * 跨会话保留；这里把它和「我的」一起注入，用到教学专家的每一轮都能接着上次的
 * 学情往下走。档案为空或读不出来时不注入这一段。
 * @param {string} text - 档案正文。
 * @returns {{text: string, section: {name: string, text: string}}|undefined} 渲染结果；档案为空时为 undefined。
 */
function renderXueqing(text) {
  const body = (text ?? '').trim()
  if (body === '') return undefined
  const clipped = body.length > MAX_XUEQING_CHARS
  const content = clipped ? `${body.slice(0, MAX_XUEQING_CHARS)}\n…（档案较长，已截断）` : body
  return {
    text: [
      '<learning_profile>',
      '以下是当前班级的最新学情档案（由「教学-学情分析」等技能写回，跨会话保留）。',
      '请优先采用这里的结论，不要重复询问已经记录过的问题；本轮了解到的新学情请写回该档案。',
      content,
      '</learning_profile>',
    ].join('\n'),
    section: { name: '学情档案', text: content },
  }
}

/**
 * 造一条承载个人信息的用户消息。
 *
 * 不引 DSH 的包：link 安装的插件解析不到它们，消息形状照着
 * `{id, role, content, source}` 手写即可（session 只校验这几项）。
 * @param {{text: string, sections: Array<{name: string, text: string}>}} rendered - 渲染结果。
 * @returns {object} 消息。
 */
function createProfileMessage(rendered) {
  return {
    id: randomUUID(),
    role: 'user',
    content: [{ type: 'text', text: rendered.text }],
    source: { kind: PROFILE_SOURCE_KIND, form: 'snapshot', sections: rendered.sections },
  }
}

/**
 * JSON 响应。
 * @param {number} status - 状态码。
 * @param {unknown} payload - 响应体。
 * @returns {Response} 响应。
 */
function json(status, payload) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' },
  })
}

/**
 * 收集 Node 请求的正文。
 * @param {object} req - Node 请求。
 * @returns {Promise<string>} 正文文本。
 */
async function collect(req) {
  const chunks = []
  for await (const chunk of req) chunks.push(chunk)
  return Buffer.concat(chunks).toString('utf8')
}

/**
 * 装上宿主半边：教学专家清单接口 + 「我的」读写接口 + 上下文自动注入。
 * @param {object} ctx - 宿主 cordis 上下文。
 */
export function apply(ctx) {
  // ── 「我的」个人信息的读写 ──
  //
  // 数据落在 profile 目录里、**与配置文件同级的一个目录**中：
  //
  //   <profile>/cordis.patch.yml                 ← 配置文件（设置页「打开配置文件」打开的就是它）
  //   <profile>/user-profile/                     ← 与配置文件同级的目录
  //   <profile>/user-profile/user-profile.json    ← 数据文件
  const profile = ctx.profileContext ?? ctx.get?.('profileContext')
  const configDir = dirname(profile.patchPath)
  const dataDir = join(configDir, DATA_DIR_NAME)
  const dataFile = join(dataDir, DATA_FILE_NAME)

  const read = async () => {
    try {
      const text = await readFile(dataFile, 'utf8')
      return normalize(JSON.parse(text))
    } catch (error) {
      // 文件不存在或读不出来时用缺省值，不打断设置页。
      if (error?.code !== 'ENOENT') ctx.logger.warn('教学专家: read failed: %s', error)
      return defaults()
    }
  }

  const write = async (payload) => {
    const value = normalize(payload)
    await mkdir(dataDir, { recursive: true })
    await writeFile(dataFile, `${JSON.stringify(value, null, 2)}\n`, 'utf8')
    return value
  }

  // ── 学情档案的读写 ──
  //
  // 档案是「教学-学情分析」等技能写回的本班学情结论（Markdown），和「我的」的
  // 个人信息同目录：<profile>/user-profile/xueqing.md。落在磁盘上，所以跨会话。
  //
  // 老版本把档案放在技能自己的目录里（<skill>/xueqing.md）；技能更新会覆盖那个
  // 目录，所以现在以 profile 数据目录为准，老位置只在档案还没迁移时兜底读一次。
  const xueqingFile = join(dataDir, XUEQING_FILE_NAME)

  /** 老位置：技能目录里的 xueqing.md（通过技能注册表找技能目录）。 */
  const legacyXueqingFile = async () => {
    try {
      const skills = await scopedSkills(ctx, ctx.skills ?? ctx.get?.('skills'))
      for (const skill of skills) {
        if (skill?.name !== XUEQING_SKILL) continue
        if (typeof skill.path !== 'string') continue
        return join(dirname(skill.path), XUEQING_FILE_NAME)
      }
    } catch (error) {
      ctx.logger.warn('教学专家: xueqing fallback lookup failed: %s', error)
    }
    return undefined
  }

  const readXueqing = async () => {
    const candidates = [xueqingFile]
    const legacy = await legacyXueqingFile()
    if (legacy !== undefined && legacy !== xueqingFile) candidates.push(legacy)
    for (const path of candidates) {
      try {
        const text = await readFile(path, 'utf8')
        const info = await stat(path)
        return { path, canonicalPath: xueqingFile, exists: true, updatedAt: info.mtime.toISOString(), text }
      } catch (error) {
        if (error?.code !== 'ENOENT') ctx.logger.warn('教学专家: xueqing read failed: %s', error)
      }
    }
    return { path: xueqingFile, canonicalPath: xueqingFile, exists: false, updatedAt: undefined, text: '' }
  }

  // ── 接口一：教学专家清单（GET） ──
  const skillsHandle = async () => {
    const experts = await teachingExperts(ctx)
    return json(200, { ok: true, value: experts })
  }

  // ── 接口二：「我的」个人信息（GET 读 / POST 写） ──
  const profileHandle = async (request) => {
    try {
      if (request.method === 'GET' || request.method === 'HEAD') {
        return json(200, { ok: true, value: await read() })
      }
      if (request.method === 'POST') {
        const text = await request.text()
        if (Buffer.byteLength(text) > MAX_BODY_BYTES) return json(413, { ok: false, error: 'payload-too-large' })
        let payload = {}
        try {
          payload = text.trim() === '' ? {} : JSON.parse(text)
        } catch (error) {
          return json(400, { ok: false, error: 'invalid-json' })
        }
        return json(200, { ok: true, value: await write(payload) })
      }
      return json(405, { ok: false, error: 'method-not-allowed' })
    } catch (error) {
      ctx.logger.error('教学专家: profile request failed: %s', error)
      return json(500, { ok: false, error: String(error?.message ?? error) })
    }
  }

  // ── 接口三：学情档案（GET 读） ──
  const xueqingHandle = async () => {
    try {
      return json(200, { ok: true, value: await readXueqing() })
    } catch (error) {
      ctx.logger.error('教学专家: xueqing request failed: %s', error)
      return json(500, { ok: false, error: String(error?.message ?? error) })
    }
  }

  /**
   * 在宿主的共享 /api 通道上注册一条精确路由。
   *
   * 没有这条通道时退回 webServer 的精确路由。
   * @param {string} path - 接口路径。
   * @param {string[]} methods - 允许的方法。
   * @param {(request: Request) => Promise<Response>} handle - 处理函数。
   * @param {string} label - effect 的标签。
   */
  const registerRoute = (path, methods, handle, label) => {
    ctx.effect(() => {
      // 首选宿主的共享 /api 通道（与浏览器同源、带登录态）。
      const register = ctx.connection?.fetch?.register
      if (typeof register === 'function') {
        return register({
          path,
          methods,
          requestBody: 'buffered',
          fetch: (request) => handle(request),
        })
      }
      // 没有这条通道时退回 webServer 的精确路由。
      const webServer = ctx.webServer ?? ctx.get?.('webServer')
      if (webServer?.register === undefined) {
        throw new Error(`教学专家: no HTTP route registry is available for ${path}`)
      }
      return webServer.register({
        kind: 'exact',
        path,
        handler: async (req, res) => {
          const request = new Request(`http://127.0.0.1${path}`, {
            method: req.method,
            headers: { 'content-type': 'application/json' },
            body: req.method === 'GET' || req.method === 'HEAD' ? undefined : await collect(req),
          })
          const response = await handle(request)
          res.statusCode = response.status
          res.setHeader('content-type', response.headers.get('content-type') ?? 'application/json')
          res.end(await response.text())
        },
      })
    }, label)
  }

  registerRoute(SKILLS_API_PATH, ['GET', 'HEAD'], skillsHandle, '教学专家: skills API')
  registerRoute(PROFILE_API_PATH, ['GET', 'HEAD', 'POST'], profileHandle, '教学专家: profile API')
  registerRoute(XUEQING_API_PATH, ['GET', 'HEAD'], xueqingHandle, '教学专家: xueqing API')
  // 旧插件的路径也留着（同一个处理函数），浏览器里还挂着旧的那半边时它照样能用。
  registerRoute(LEGACY_PROFILE_API_PATH, ['GET', 'HEAD', 'POST'], profileHandle, '教学专家: legacy profile API')

  // ── 自动注入：对话里用到教学专家（教学-* 技能）时带上这些信息 ──
  //
  // 两条路径都会命中：
  //   1. 用户敲 `/教学-xxx`（新会话界面点一下教学专家就是这个手势）；
  //   2. 模型自己用 skill 工具加载教学-* 技能（工具结果里带 <skill_content name="教学-…">）。
  //
  // 注入点在 agent/pre-step：宿主技能监听器注册更早，所以这一块会排在技能正文
  // 之前——背景在前、要执行的材料在后。
  const teachAgents = new WeakSet()
  const injectedProfiles = new WeakMap()

  ctx.on('tools/result', (exec, result) => {
    if (exec.name !== 'skill' || result.isError === true || exec.agent === undefined) return
    const blocks = Array.isArray(result.content) ? result.content : []
    const text = blocks
      .filter((block) => block?.type === 'text')
      .map((block) => block.text)
      .join('\n')
    if (!text.includes(`<skill_content name="${TEACH_PREFIX}`)) return
    teachAgents.add(exec.agent)
  })

  ctx.on('agent/pre-step', async ({ agent, messages, signal }, next) => {
    const decision = await next()
    if (decision.kind === 'reject') return decision
    signal.throwIfAborted()
    const viaTool = teachAgents.has(agent)
    if (!viaTool && !hasTeachGesture(messages)) return decision
    teachAgents.delete(agent)
    const profile = renderProfile(await read())
    const xueqing = renderXueqing((await readXueqing()).text)
    // 「我的」和学情档案都是空的时没什么可注入的。
    if (profile === undefined && xueqing === undefined) return decision
    const text = [profile?.text, xueqing?.text].filter((part) => part !== undefined).join('\n\n')
    // 同一会话里内容没变就不重复注入；用户改了「我的」或学情更新后文本会变，会补一条新的。
    if (injectedProfiles.get(agent) === text) return decision
    injectedProfiles.set(agent, text)
    const sections = [...(profile?.sections ?? []), ...(xueqing === undefined ? [] : [xueqing.section])]
    return {
      ...decision,
      messages: [...decision.messages, createProfileMessage({ text, sections })],
    }
  })
}

// 注意：这里不要写 `export default apply`。
// Loader 规范化导出时取 `exports.default ?? exports`：有默认导出就会把插件当成
// 那个函数本身，模块上的 `inject` 声明随之失效，插件拿不到宿主服务。
