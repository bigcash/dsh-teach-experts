/**
 * 教学专家快捷条 —— 浏览器端实现。
 *
 * 这个文件是一段「没有 import/export 的普通脚本」，可以被两种方式使用：
 * 1. 单独打成 DSH 浏览器插件（`dsh-teach-experts` 包，build.mjs 会把它包成
 *    `window.__ModuleLoader__.load(...)` 的工厂体）；
 * 2. 被别的 bundle 内联（例如 dsh-anime-skin），此时工厂体里已经有 `require`，
 *    本文件的 `require('react')` 依然可用。
 *
 * 快捷条做的事：
 * - 挂在 `conversation.input.dock` 槽位上（槽位 id 是 `教学专家`），也就是新会话
 *   （hero）界面里「探索未至之境」标题下方、输入框与工作区选择上方的那一块；
 * - 列出宿主半边从内核注册表读出来的所有 `教学-*` 技能（技能名本身就是中文，
 *   例如 `教学-教学设计`、`教学-学生评语`），显示去掉前缀后的中文名；
 * - 左键点一下专家，就把 `/教学-xxx ` 这个手势插进当前对话的输入框——
 *   内核认得这个手势，把该技能正文注入这一轮，于是模型看到的就是
 *   「已经加载了这个专家的 skill」的那一轮。
 *
 * 界面位置靠 CSS 完成：面板默认 `display: none`，只有 hero 阶段才显示，
 * 并用 flex `order` 把它排到标题之后、工作区行之前。
 */

/* eslint-disable no-undef */

/** 教学专家面板的 locale 命名空间。 */
const TEACH_EXPERTS_NS = '教学专家'
/** 只有这个前缀的技能算教学专家（技能目录名、frontmatter 的 name 都用它）。 */
const TEACH_EXPERTS_PREFIX = '教学-'
/**
 * 宿主半边提供的技能清单接口。
 *
 * 路径保持 ASCII：它是 URL 路径，中文要转义成百分号编码，浏览器端和服务端
 * 两边都要对齐，留在 ASCII 上省事。
 */
const TEACH_EXPERTS_API = '/api/dsh-teach-experts/skills'

/**
 * React。
 *
 * 它是平台单例（seed），由 bundle 工厂的 `require` 取到；放在模块级 `let` 里
 * 是为了不跟宿主脚本的变量名撞车——这份实现可能被内联进别的 bundle。
 */
let teachExpertsReact = null

/** 快捷条文案（中英各一套，locale 服务按当前语言取用）。 */
const TEACH_EXPERTS_DICT = {
  zh: {
    heading: '教学专家',
    hint: '点一下就加进这次对话',
    loading: '正在加载教学专家…',
    empty: '当前没有可用的教学专家（教学-* 技能）。',
    failed: '教学专家加载失败',
    added: '已加入',
    add: '加入对话',
  },
  en: {
    heading: 'Teaching Experts',
    hint: 'Click one to add it to this conversation',
    loading: 'Loading teaching experts…',
    empty: 'No 教学-* skill is available.',
    failed: 'Could not load the teaching experts',
    added: 'Added',
    add: 'Add to conversation',
  },
}

/**
 * 把技能名里的前缀去掉，只留中文名（`教学-教学设计` → `教学设计`）。
 * @param {string} name - 技能名。
 * @returns {string} 展示用的名字。
 */
function teachExpertsDisplayName(name) {
  return name.startsWith(TEACH_EXPERTS_PREFIX) ? name.slice(TEACH_EXPERTS_PREFIX.length) : name
}

/**
 * 读出所有教学专家（`教学-*` 技能）。
 *
 * 清单由宿主半边从内核的 skill 注册表读出（按默认 preset 的作用域，所以用户
 * 自己放在 `~/.dsh/skills` 下的教学专家都在里面）。中文技能名现在符合内核的
 * 技能名语法（`/^[\p{L}\p{N}]+(?:-[\p{L}\p{N}]+)*$/u`），内核会正常登记它们。
 * @param {AbortSignal} [signal] - 取消信号。
 * @returns {Promise<Array<{name: string, displayName: string, description: string, tags: string[]}>>} 教学专家列表。
 */
async function teachExpertsLoad(signal) {
  const response = await fetch(TEACH_EXPERTS_API, { credentials: 'same-origin', signal })
  if (!response.ok) throw new Error(`HTTP ${String(response.status)}`)
  const payload = await response.json()
  if (payload?.ok !== true || !Array.isArray(payload.value)) throw new Error('bad payload')
  return payload.value
    .filter((item) => typeof item?.name === 'string' && item.name.startsWith(TEACH_EXPERTS_PREFIX))
    .map((item) => ({
      name: item.name,
      displayName: teachExpertsDisplayName(item.name),
      description: typeof item.description === 'string' ? item.description : '',
      tags: Array.isArray(item.tags) ? item.tags.filter((tag) => typeof tag === 'string') : [],
    }))
}

/**
 * 把输入框的焦点抢回来：手势插进去之后，用户可以接着直接打字。
 */
function teachExpertsFocusComposer() {
  const seat = document.querySelector('[data-composer-seat]')
  if (seat === null) return
  const target = seat.querySelector('textarea, [contenteditable="true"]')
  if (target !== null && typeof target.focus === 'function') target.focus()
}

/**
 * 把专家加进当前对话：往输入框里插入 `/教学-xxx ` 手势。
 *
 * 这里**不替用户发送**：用户写完自己的需求、自己点「发送消息」，
 * 那一轮里宿主的 agent/pre-step 认得这个手势，会把技能正文注入。
 * @param {object} props - 槽位给到组件的属性（含 inputActions 与输入状态）。
 * @param {string} skillName - 技能名（中文，不带斜杠）。
 * @returns {boolean} 手势是否已经插进输入框。
 */
function teachExpertsAdd(props, skillName) {
  const gesture = `/${skillName} `
  const actions = props.inputActions
  if (actions !== undefined) {
    try {
      const span = actions.captureInsertion()
      if (actions.insertText(gesture, span)) {
        teachExpertsFocusComposer()
        return true
      }
    } catch (error) {
      // 拿不到插入点就退回整篇替换。
    }
    const draft = props.input?.draft ?? ''
    actions.setDraft(`${draft}${gesture}`)
    teachExpertsFocusComposer()
    return true
  }
  return false
}

/** 快捷条：标题 + 一排专家按钮。 */
function teachExpertsPicker(props) {
  const React = teachExpertsReact
  const t = props.t
  const [status, setStatus] = React.useState('loading')
  const [items, setItems] = React.useState([])
  const [added, setAdded] = React.useState(null)

  // 组件拿到的 props 每次渲染都是新对象，所以真正要用的东西放进 ref：
  // 这样 effect 只在挂载时跑一次，不会因为身份变化而反复重载。
  const api = React.useRef(props)
  api.current = props

  React.useEffect(() => {
    const controller = new AbortController()
    setStatus('loading')
    teachExpertsLoad(controller.signal).then(
      (loaded) => {
        if (controller.signal.aborted) return
        setItems(loaded)
        setStatus('ready')
      },
      () => {
        if (controller.signal.aborted) return
        setStatus('failed')
      },
    )
    return () => { controller.abort() }
  }, [])

  const add = React.useCallback((name) => {
    if (teachExpertsAdd(api.current, name)) {
      setAdded(name)
      window.setTimeout(() => { setAdded(current => (current === name ? null : current)) }, 1400)
    }
  }, [])

  const children = []
  children.push(React.createElement('span', { className: 'dsh-教学专家__label', key: 'label' }, t('heading')))
  if (status === 'loading') {
    children.push(React.createElement('span', { className: 'dsh-教学专家__hint', key: 'loading' }, t('loading')))
  }
  if (status === 'failed') {
    children.push(React.createElement('span', { className: 'dsh-教学专家__hint', key: 'error' }, t('failed')))
  }
  if (status === 'ready' && items.length === 0) {
    children.push(React.createElement('span', { className: 'dsh-教学专家__hint', key: 'empty' }, t('empty')))
  }
  if (items.length > 0) {
    children.push(React.createElement('div', { className: 'dsh-教学专家__chips', key: 'chips' },
      items.map((item) => React.createElement('button', {
        type: 'button',
        className: 'dsh-教学专家__chip',
        key: item.name,
        title: item.description === '' ? item.name : item.description,
        onClick: () => { add(item.name) },
      }, React.createElement('span', { className: 'dsh-教学专家__chipName' }, item.displayName),
        added === item.name
          ? React.createElement('span', { className: 'dsh-教学专家__chipDone' }, '✓')
          : null)),
    ))
  }

  return React.createElement('div', { className: 'dsh-教学专家__picker' }, children)
}

/**
 * 注入面板样式。
 *
 * 标记属性的**名字**保持 ASCII：CSS 属性选择器里的属性名必须是 ASCII 标识符，
 * `style[data-dsh-教学专家]` 这样的选择器是无效的（浏览器会抛 DOMException）。
 * 中文放在属性值里没问题。
 */
function installTeachingExpertsStyles() {
  if (document.querySelector('style[data-dsh-teach-experts]')) return
  const style = document.createElement('style')
  style.setAttribute('data-plugin', 'dsh-teach-experts')
  style.setAttribute('data-dsh-teach-experts', '教学专家')
  style.textContent = TEACH_EXPERTS_CSS
  document.head.appendChild(style)
}

/**
 * 注册一份文案；命名空间已经有人注册过时沿用已有的那份。
 *
 * locale 服务对同一个命名空间只允许注册一次（重复注册会抛）。合并期间
 * 浏览器里可能还挂着旧插件的那半边（它占着同一个命名空间），这时不能
 * 让它把整个插件带崩。
 * @param {object} ctx - 浏览器端 cordis 上下文。
 * @param {string} ns - locale 命名空间。
 * @param {object} dict - 文案（zh/en）。
 * @returns {() => void} 卸载函数。
 */
function teachExpertsRegisterDictionary(ctx, ns, dict) {
  try {
    return ctx.locale.register(ns, dict)
  } catch (error) {
    // 命名空间已经被占（多半是旧插件还挂着）：沿用已有的那份。
    return () => {}
  }
}

/**
 * 注册快捷条所在的槽位。
 *
 * 同一个槽位里同一个 id、同一个优先级只能有一个（内核会抛）。合并期间浏览器
 * 里可能还挂着别的插件占着这一格，这时换一个优先级再注册：优先级低的先渲染，
 * 所以这一格最后渲染的仍然是本插件的快捷条。
 * @param {object} ctx - 浏览器端 cordis 上下文。
 * @returns {() => void} 卸载函数。
 */
function teachExpertsRegisterSlot(ctx) {
  const options = {
    name: 'conversation.input.dock',
    id: '教学专家',
    // 排在最前面：CSS 靠「相邻兄弟」把工作区行认出来，所以这一条要贴着它。
    order: -1000,
    locale: TEACH_EXPERTS_NS,
  }
  try {
    return ctx.slots.register(options, teachExpertsPicker)
  } catch (error) {
    return ctx.slots.register({ ...options, priority: -1 }, teachExpertsPicker)
  }
}

/**
 * 装上「教学专家」快捷条。
 * @param {object} ctx - 浏览器端 cordis 上下文。
 * @returns {() => void} 卸载函数。
 */
function installTeachingExperts(ctx) {
  // 同一份实现可能被多个 bundle 内联，只装一次。
  try {
    const existing = ctx.slots.entriesOfSlot('conversation.input.dock')
      .find((entry) => entry.options.id === '教学专家')
    if (existing !== undefined) return () => {}
  } catch (error) {
    // 槽位还没准备好就照常注册。
  }

  teachExpertsReact = require('react')
  installTeachingExpertsStyles()

  ctx.effect(() => teachExpertsRegisterDictionary(ctx, TEACH_EXPERTS_NS, TEACH_EXPERTS_DICT), '教学专家: dictionaries')
  const t = ctx.locale.bind(TEACH_EXPERTS_NS)

  ctx.slots.inject('conversation.input.dock', () => teachExpertsRegisterSlot(ctx))

  return () => {}
}
