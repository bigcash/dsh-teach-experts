/**
 * 「我的」设置页 —— 浏览器端实现。
 *
 * 这一页挂在设置对话框的左侧导航里（settings.section，id `profile`），
 * 表单里的内容（学段、年级、学科、教材版本、学期、地区、学制）
 * 通过宿主半边读写：GET /api/dsh-teach-experts/profile 读，
 * POST 同一个路径写。
 *
 * 文件是一段「没有 import/export 的普通脚本」，由 build.mjs 包进
 * `window.__ModuleLoader__.load(...)` 的工厂体；`require` 由工厂注入。
 */

/* eslint-disable no-undef */

/**
 * 这页的 locale 命名空间。
 *
 * 用插件自己的名字（而不是合并前的 `userProfile`）：locale 服务对同一个命名
 * 空间只允许注册一次，宿主热更新期间浏览器里可能还挂着旧插件的那半边，它
 * 占着 `userProfile`——两边用同一个名字就会有一边注册失败，整个 web boot
 * 都会失败（「Failed to load plugins」）。
 */
const USER_PROFILE_NS = 'teachExpertsProfile'
/** 宿主读写接口。 */
const USER_PROFILE_API = '/api/dsh-teach-experts/profile'
/** 宿主读学情档案的接口。 */
const XUEQING_API = '/api/dsh-teach-experts/xueqing'

/** 文案（中英各一套）。 */
const USER_PROFILE_DICT = {
  zh: {
    nav: '我的',
    title: '我的',
    intro: '填写你自己的教学信息。',
    hint: '填好之后，用教学专家（教学- 开头的技能）时会自动带上这些信息，不用每次再说一遍。',
    stage: '学段',
    grade: '年级',
    subject: '学科',
    textbook: '教材版本',
    textbookToggle: '选择教材版本',
    textbookList: '教材版本列表',
    noMatch: '没有匹配的教材版本',
    semester: '学期',
    province: '省份',
    city: '城市',
    district: '区',
    system: '学制',
    unset: '（未设置）',
    pickStage: '先选学段',
    loading: '正在读取…',
    loadFailed: '读取个人信息失败。',
    save: '保存',
    saving: '保存中…',
    saved: '已保存',
    failed: '保存失败',
    saveFailed: '保存失败，请重试。',
    semesterFirst: '上学期',
    semesterSecond: '下学期',
    xueqingTitle: '学情档案',
    xueqingHint: '教学专家（教学- 开头的技能）用到学情时，会把这份档案一起带进上下文；档案由「教学-学情分析」写回，跨会话保留。',
    xueqingPath: '文件位置',
    xueqingMissing: '还没有学情档案：让「教学-学情分析」跑一次就会生成。',
    xueqingUpdated: '最后更新',
    xueqingRefresh: '刷新',
    xueqingFailed: '读取学情档案失败。',
  },
  en: {
    nav: 'Me',
    title: 'Me',
    intro: 'Fill in your own teaching details.',
    hint: 'These details are added automatically whenever a teaching expert (a skill named 教学-…) runs.',
    stage: 'School stage',
    grade: 'Grade',
    subject: 'Subject',
    textbook: 'Textbook',
    textbookToggle: 'Choose a textbook',
    textbookList: 'Textbook versions',
    noMatch: 'No matching textbook version',
    semester: 'Semester',
    province: 'Province',
    city: 'City',
    district: 'District',
    system: 'School system',
    unset: '(not set)',
    pickStage: 'Pick a stage first',
    loading: 'Loading…',
    loadFailed: 'Could not load your profile.',
    save: 'Save',
    saving: 'Saving…',
    saved: 'Saved',
    failed: 'Save failed',
    saveFailed: 'Could not save — try again.',
    semesterFirst: 'First semester',
    semesterSecond: 'Second semester',
    xueqingTitle: 'Learning profile',
    xueqingHint: 'Whenever a teaching expert (a skill named 教学-…) needs the learning situation, this archive is added to the context. The 「教学-学情分析」 skill writes it back, and it survives across sessions.',
    xueqingPath: 'File',
    xueqingMissing: 'No archive yet — run 「教学-学情分析」 once and it will be created.',
    xueqingUpdated: 'Last updated',
    xueqingRefresh: 'Refresh',
    xueqingFailed: 'Could not load the learning profile.',
  },
}

/** 学段。 */
const USER_PROFILE_STAGES = ['小学', '初中', '高中']
/** 各学段的年级。 */
const USER_PROFILE_GRADES = {
  小学: ['一年级', '二年级', '三年级', '四年级', '五年级', '六年级'],
  初中: ['七年级', '八年级', '九年级'],
  高中: ['高一', '高二', '高三'],
}
/** 学科。 */
const USER_PROFILE_SUBJECTS = [
  '语文', '数学', '英语', '道德与法治', '科学', '物理', '化学', '生物',
  '历史', '地理', '信息技术', '美术', '音乐', '体育与健康', '综合实践',
]
/** 常见教材版本（输入框里还可以自己填别的）。 */
const USER_PROFILE_TEXTBOOKS = [
  '统编版', '人教版', '苏教版', '北师大版', '沪教版', '鲁教版', '教科版', '冀教版',
  '浙教版', '粤教版', '外研版', '译林版', '人音版', '湘教版', '青岛版',
]
/** 学制。 */
const USER_PROFILE_SYSTEMS = ['六三', '五四']

/** 一个「标签 + 控件」的表单项。 */
function userProfileField(React, label, control, key) {
  return React.createElement('label', { className: 'dsh-user-profile__field', key },
    React.createElement('span', { className: 'dsh-user-profile__label' }, label),
    control,
  )
}

/** 一个下拉框。 */
function userProfileSelect(React, options, value, onChange, key, disabled) {
  return React.createElement('select', {
    className: 'dsh-user-profile__control',
    key,
    value,
    disabled: disabled === true,
    onChange: (event) => { onChange(event.target.value) },
  }, options.map((option) => React.createElement('option', {
    key: option.value,
    value: option.value,
  }, option.label)))
}

/**
 * 组装年级选项：跟随学段，学段为空时只有「先选学段」。
 * @param {string} stage - 当前学段。
 * @param {string} grade - 当前年级（学段换了也不丢）。
 * @param {string} unsetLabel - 未设置时的文案。
 * @param {string} pickLabel - 未选学段时的文案。
 * @returns {Array<{value: string, label: string}>} 选项列表。
 */
function userProfileGradeOptions(stage, grade, unsetLabel, pickLabel) {
  if (stage === '') return [{ value: '', label: pickLabel }]
  const grades = USER_PROFILE_GRADES[stage] ?? []
  const options = grades.map((name) => ({ value: name, label: name }))
  if (grade !== '' && !grades.includes(grade)) options.unshift({ value: grade, label: grade })
  if (grade === '') options.unshift({ value: '', label: unsetLabel })
  return options
}

/**
 * 教材版本组合框：一个可以自由填写的输入框 + 一个下拉按钮。
 *
 * 这里没有用原生 `<datalist>`：Chrome 会把输入框里的文字当成 datalist 的筛选条件，
 * 从下拉里选过一次版本之后，再点下拉箭头就只剩当前那一个选项，必须手动把字删掉
 * 才能重新看到全部版本。这个组合框自己画下拉层：
 * - 点下拉按钮 —— 永远列出全部版本（不受当前值影响）；
 * - 在输入框里打字 —— 按打出来的字过滤，方便找版本；
 * - 选中一项 —— 写回输入框并收起下拉层。
 *
 * 下拉层用 `position: fixed` 按视口坐标摆：设置面板里 `.options` 是带滚动的
 * 容器，绝对定位的下拉层会被它裁掉，fixed 则能躲开。
 *
 * @param {object} props - `options` 常见版本、`value` 当前值、`onChange` 变更回调、`t` 本地化函数。
 * @returns {object} React 元素。
 */
function userProfileTextbookCombo(props) {
  const React = require('react')
  const { options, value, onChange, t } = props
  const [open, setOpen] = React.useState(false)
  const [filter, setFilter] = React.useState('')
  const [active, setActive] = React.useState(-1)
  const [placement, setPlacement] = React.useState(null)
  const rootRef = React.useRef(null)
  const inputRef = React.useRef(null)

  const close = React.useCallback(() => {
    setOpen(false)
    setFilter('')
    setActive(-1)
  }, [])

  /** 量一次输入框的位置：下拉层按视口坐标摆，避开设置面板的滚动裁剪。 */
  const measure = React.useCallback(() => {
    const node = inputRef.current
    if (node === null) return
    const box = node.getBoundingClientRect()
    const viewport = window.innerHeight || document.documentElement.clientHeight
    const spaceBelow = viewport - box.bottom - 12
    const spaceAbove = box.top - 12
    const below = spaceBelow >= 160
    const maxHeight = Math.max(80, Math.min(240, below ? spaceBelow : spaceAbove))
    setPlacement({
      left: `${box.left}px`,
      width: `${box.width}px`,
      maxHeight: `${maxHeight}px`,
      ...(below
        ? { top: `${box.bottom + 4}px` }
        : { bottom: `${viewport - box.top + 4}px` }),
    })
  }, [])

  /** 打开下拉层，并且清掉筛选条件 —— 按钮这条路永远看到全部版本。 */
  const openAll = React.useCallback(() => {
    setFilter('')
    setActive(-1)
    measure()
    setOpen(true)
  }, [measure])

  /** 选中一个版本。 */
  const pick = React.useCallback((name) => {
    onChange(name)
    close()
    if (inputRef.current !== null) inputRef.current.focus()
  }, [close, onChange])

  // 当前值不在常见列表里（自己填的版本）时，把它也放进列表，免得下拉层里看不到。
  const custom = typeof value === 'string' && value !== '' && !options.includes(value) ? value : ''
  const keyword = filter.trim()
  // 打字过滤时只拿常见版本去匹配：当前值这时就是刚打进去的那几个字，
  // 把它算进去只会匹配到自己，等于白过滤一条。
  const shown = keyword === ''
    ? (custom === '' ? options : [custom, ...options])
    : options.filter((name) => name.includes(keyword))

  // 点到外面就收起。
  React.useEffect(() => {
    if (!open) return undefined
    const onDown = (event) => {
      const root = rootRef.current
      if (root !== null && !root.contains(event.target)) close()
    }
    document.addEventListener('mousedown', onDown)
    return () => { document.removeEventListener('mousedown', onDown) }
  }, [open, close])

  // 面板滚动或窗口大小变化时，下拉层跟着重新定位。
  React.useEffect(() => {
    if (!open) return undefined
    const onReflow = () => { measure() }
    window.addEventListener('resize', onReflow)
    window.addEventListener('scroll', onReflow, true)
    return () => {
      window.removeEventListener('resize', onReflow)
      window.removeEventListener('scroll', onReflow, true)
    }
  }, [open, measure])

  const handleInput = (event) => {
    const next = event.target.value
    onChange(next)
    setFilter(next)
    setActive(-1)
    measure()
    setOpen(true)
  }

  const handleKeyDown = (event) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      if (!open) { openAll(); return }
      setActive((current) => (shown.length === 0 ? -1 : (current + 1) % shown.length))
      return
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault()
      setActive((current) => (shown.length === 0 ? -1 : (current <= 0 ? shown.length - 1 : current - 1)))
      return
    }
    if (event.key === 'Enter') {
      if (open && active >= 0 && active < shown.length) {
        event.preventDefault()
        pick(shown[active])
      } else if (open) {
        close()
      }
      return
    }
    if (event.key === 'Escape' && open) {
      event.preventDefault()
      close()
    }
  }

  const listId = 'dsh-user-profile-textbook-list'
  const panel = open
    ? React.createElement('div', {
      className: 'dsh-user-profile__combo-panel',
      role: 'listbox',
      id: listId,
      'aria-label': t('textbookList'),
      style: placement ?? undefined,
      // 按下鼠标时别把焦点从输入框抢走。
      onMouseDown: (event) => { event.preventDefault() },
    }, shown.length === 0
      ? React.createElement('div', { className: 'dsh-user-profile__combo-empty', key: 'empty' }, t('noMatch'))
      : shown.map((name, index) => React.createElement('div', {
        key: name,
        id: `${listId}-${index}`,
        role: 'option',
        'aria-selected': name === value,
        className: 'dsh-user-profile__combo-item'
          + (index === active ? ' dsh-user-profile__combo-item--active' : '')
          + (name === value ? ' dsh-user-profile__combo-item--selected' : ''),
        onMouseEnter: () => { setActive(index) },
        onMouseDown: (event) => { event.preventDefault(); pick(name) },
      }, name)))
    : null

  return React.createElement('div', { className: 'dsh-user-profile__combo', ref: rootRef },
    React.createElement('input', {
      className: 'dsh-user-profile__combo-input',
      type: 'text',
      role: 'combobox',
      'aria-expanded': open,
      'aria-autocomplete': 'list',
      'aria-haspopup': 'listbox',
      'aria-controls': open ? listId : undefined,
      'aria-activedescendant': open && active >= 0 ? `${listId}-${active}` : undefined,
      placeholder: t('unset'),
      value: value ?? '',
      ref: inputRef,
      onChange: handleInput,
      onKeyDown: handleKeyDown,
    }),
    React.createElement('button', {
      type: 'button',
      className: 'dsh-user-profile__combo-toggle',
      'aria-label': t('textbookToggle'),
      'aria-haspopup': 'listbox',
      'aria-expanded': open,
      title: t('textbookToggle'),
      onClick: () => {
        if (open) { close(); return }
        openAll()
        if (inputRef.current !== null) inputRef.current.focus()
      },
    }, '▾'),
    panel)
}

/**
 * 「我的」设置页。
 * @param {object} props - 槽位给的属性：`t` 是本地化函数。
 * @returns {object} React 元素。
 */
function userProfileSection(props) {
  const React = require('react')
  const t = props.t
  const [value, setValue] = React.useState(null)
  const [status, setStatus] = React.useState('loading')
  const [saving, setSaving] = React.useState(false)
  const [notice, setNotice] = React.useState(null)
  const [xueqing, setXueqing] = React.useState(null)

  /** 读一次学情档案（路径、更新时间、正文）。 */
  const loadXueqing = React.useCallback(() => {
    const controller = new AbortController()
    fetch(XUEQING_API, { credentials: 'same-origin', signal: controller.signal })
      .then((response) => response.json())
      .then((payload) => {
        if (payload && payload.ok === true) setXueqing(payload.value)
        else setXueqing({ exists: false, path: '', text: '' })
      })
      .catch((error) => {
        if (error?.name === 'AbortError') return
        setXueqing({ exists: false, path: '', text: '', failed: true })
      })
    return () => controller.abort()
  }, [])

  React.useEffect(loadXueqing, [loadXueqing])

  React.useEffect(() => {
    let alive = true
    const controller = new AbortController()
    fetch(USER_PROFILE_API, { credentials: 'same-origin', signal: controller.signal })
      .then((response) => response.json())
      .then((payload) => {
        if (!alive) return
        if (payload && payload.ok === true) {
          setValue(payload.value)
          setStatus('ready')
        } else {
          setStatus('failed')
        }
      })
      .catch((error) => {
        if (!alive || error?.name === 'AbortError') return
        setStatus('failed')
      })
    return () => {
      alive = false
      controller.abort()
    }
  }, [])

  const update = React.useCallback((field, next) => {
    setValue((current) => (current === null ? current : { ...current, [field]: next }))
    setNotice(null)
  }, [])

  const save = React.useCallback(() => {
    if (value === null) return
    setSaving(true)
    setNotice(null)
    fetch(USER_PROFILE_API, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(value),
    })
      .then((response) => response.json())
      .then((payload) => {
        if (payload && payload.ok === true) {
          setValue(payload.value)
          setNotice('saved')
        } else {
          setNotice('failed')
        }
      })
      .catch(() => { setNotice('failed') })
      .then(() => { setSaving(false) })
  }, [value])

  const children = []
  children.push(React.createElement('header', { className: 'dsh-user-profile__head', key: 'head' },
    React.createElement('h2', { className: 'dsh-user-profile__title' }, t('title')),
    React.createElement('p', { className: 'dsh-user-profile__intro' }, t('intro')),
  ))
  children.push(React.createElement('p', { className: 'dsh-user-profile__hint', key: 'hint' }, t('hint')))

  if (status === 'loading') {
    children.push(React.createElement('p', { className: 'dsh-user-profile__hint', key: 'loading' }, t('loading')))
    return React.createElement('div', { className: 'dsh-user-profile' }, children)
  }
  if (status === 'failed' || value === null) {
    children.push(React.createElement('p', { className: 'dsh-user-profile__error', role: 'alert', key: 'error' }, t('loadFailed')))
    return React.createElement('div', { className: 'dsh-user-profile' }, children)
  }

  const stage = value.stage ?? ''
  const grade = value.grade ?? ''
  // 学期存的是 first/second，显示时才按语言翻。
  const semesters = [
    { value: 'first', label: t('semesterFirst') },
    { value: 'second', label: t('semesterSecond') },
  ]
  const semester = semesters.some((item) => item.value === value.semester) ? value.semester : semesters[0].value
  const unset = { value: '', label: t('unset') }

  const fields = []
  fields.push(userProfileField(React, t('stage'), userProfileSelect(React,
    [unset, ...USER_PROFILE_STAGES.map((name) => ({ value: name, label: name }))],
    stage,
    (next) => { update('stage', next) },
    'stage'), 'stage'))
  fields.push(userProfileField(React, t('grade'), userProfileSelect(React,
    userProfileGradeOptions(stage, grade, t('unset'), t('pickStage')),
    grade,
    (next) => { update('grade', next) },
    'grade', stage === ''), 'grade'))
  fields.push(userProfileField(React, t('subject'), userProfileSelect(React,
    [unset, ...USER_PROFILE_SUBJECTS.map((name) => ({ value: name, label: name }))],
    value.subject ?? '',
    (next) => { update('subject', next) },
    'subject'), 'subject'))
  fields.push(userProfileField(React, t('textbook'), React.createElement(userProfileTextbookCombo, {
    key: 'textbook',
    options: USER_PROFILE_TEXTBOOKS,
    value: value.textbook ?? '',
    onChange: (next) => { update('textbook', next) },
    t,
  }), 'textbook'))
  fields.push(userProfileField(React, t('semester'), userProfileSelect(React,
    semesters,
    semester,
    (next) => { update('semester', next) },
    'semester'), 'semester'))
  fields.push(userProfileField(React, t('province'), React.createElement('input', {
    className: 'dsh-user-profile__control',
    key: 'province',
    type: 'text',
    value: value.province ?? '',
    placeholder: t('unset'),
    onChange: (event) => { update('province', event.target.value) },
  }), 'province'))
  fields.push(userProfileField(React, t('city'), React.createElement('input', {
    className: 'dsh-user-profile__control',
    key: 'city',
    type: 'text',
    value: value.city ?? '',
    placeholder: t('unset'),
    onChange: (event) => { update('city', event.target.value) },
  }), 'city'))
  fields.push(userProfileField(React, t('district'), React.createElement('input', {
    className: 'dsh-user-profile__control',
    key: 'district',
    type: 'text',
    value: value.district ?? '',
    placeholder: t('unset'),
    onChange: (event) => { update('district', event.target.value) },
  }), 'district'))
  fields.push(userProfileField(React, t('system'), userProfileSelect(React,
    [unset, ...USER_PROFILE_SYSTEMS.map((name) => ({ value: name, label: name }))],
    value.system ?? '',
    (next) => { update('system', next) },
    'system'), 'system'))

  children.push(React.createElement('div', { className: 'dsh-user-profile__grid', key: 'grid' }, fields))

  // ── 学情档案：跨会话保留的本班学情，由「教学-学情分析」写回 ──
  const xueqingChildren = []
  xueqingChildren.push(React.createElement('div', { className: 'dsh-user-profile__xueqingHead', key: 'xqHead' },
    React.createElement('h3', { className: 'dsh-user-profile__xueqingTitle' }, t('xueqingTitle')),
    React.createElement('button', {
      type: 'button',
      className: 'dsh-user-profile__xueqingRefresh',
      onClick: () => { loadXueqing() },
    }, t('xueqingRefresh')),
  ))
  xueqingChildren.push(React.createElement('p', { className: 'dsh-user-profile__hint', key: 'xqHint' }, t('xueqingHint')))
  if (xueqing === null) {
    xueqingChildren.push(React.createElement('p', { className: 'dsh-user-profile__hint', key: 'xqLoading' }, t('loading')))
  } else if (xueqing.failed === true) {
    xueqingChildren.push(React.createElement('p', { className: 'dsh-user-profile__error', role: 'alert', key: 'xqError' }, t('xueqingFailed')))
  } else {
    xueqingChildren.push(React.createElement('p', { className: 'dsh-user-profile__xueqingPath', key: 'xqPath' },
      React.createElement('span', { className: 'dsh-user-profile__xueqingLabel' }, `${t('xueqingPath')}：`),
      React.createElement('code', { className: 'dsh-user-profile__xueqingCode' }, xueqing.path ?? ''),
    ))
    if (xueqing.exists !== true) {
      xueqingChildren.push(React.createElement('p', { className: 'dsh-user-profile__hint', key: 'xqMissing' }, t('xueqingMissing')))
    } else {
      const updated = xueqing.updatedAt === undefined ? '' : new Date(xueqing.updatedAt).toLocaleString()
      xueqingChildren.push(React.createElement('p', { className: 'dsh-user-profile__xueqingMeta', key: 'xqMeta' },
        `${t('xueqingUpdated')}：${updated}`))
      const preview = (xueqing.text ?? '').trim().slice(0, 600)
      if (preview !== '') {
        xueqingChildren.push(React.createElement('pre', { className: 'dsh-user-profile__xueqingPreview', key: 'xqPreview' }, preview))
      }
    }
  }
  children.push(React.createElement('section', { className: 'dsh-user-profile__xueqing', key: 'xueqing' }, xueqingChildren))
  children.push(React.createElement('div', { className: 'dsh-user-profile__foot', key: 'foot' },
    notice === null
      ? null
      : React.createElement('span', {
        className: notice === 'saved' ? 'dsh-user-profile__notice' : 'dsh-user-profile__notice dsh-user-profile__notice--error',
        role: 'status',
      }, notice === 'saved' ? t('saved') : t('saveFailed')),
    React.createElement('button', {
      type: 'button',
      className: 'dsh-user-profile__save',
      disabled: saving,
      onClick: save,
    }, saving ? t('saving') : t('save')),
  ))

  return React.createElement('div', { className: 'dsh-user-profile' }, children)
}

/**
 * 把样式挂到页面上（只挂一次）。
 * @param {string} css - 打包进来的 CSS 文本。
 */
function installUserProfileStyles(css) {
  if (typeof document === 'undefined') return
  const id = 'dsh-user-profile-styles'
  if (document.getElementById(id) !== null) return
  const style = document.createElement('style')
  style.id = id
  style.textContent = css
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
function userProfileRegisterDictionary(ctx, ns, dict) {
  try {
    return ctx.locale.register(ns, dict)
  } catch (error) {
    // 命名空间已经被占（多半是旧插件还挂着）：沿用已有的那份。
    return () => {}
  }
}

/**
 * 注册「我的」所在的槽位。
 *
 * 同一个槽位里同一个 id、同一个优先级只能有一个（内核会抛）。合并期间浏览器
 * 里可能还挂着合并前那个插件占着这一格，这时换一个优先级再注册：优先级低的
 * 先渲染，所以这一格最后渲染的仍然是本插件的「我的」。
 * @param {object} ctx - 浏览器端 cordis 上下文。
 * @returns {() => void} 卸载函数。
 */
function userProfileRegisterSlot(ctx) {
  const t = ctx.locale.bind(USER_PROFILE_NS)
  const options = {
    name: 'settings.section',
    id: 'profile',
    order: -9,
    label: () => t('nav'),
    locale: USER_PROFILE_NS,
  }
  try {
    return ctx.slots.register(options, userProfileSection)
  } catch (error) {
    return ctx.slots.register({ ...options, priority: -1 }, userProfileSection)
  }
}

/**
 * 装上「我的」设置页。
 *
 * 注册的是设置页左侧导航里的「我的」：排在「账号与余额」（order -10）后面。
 * @param {object} ctx - 浏览器端 cordis 上下文。
 * @returns {() => void} 卸载函数。
 */
function installUserProfile(ctx) {
  installUserProfileStyles(USER_PROFILE_CSS)

  ctx.effect(() => userProfileRegisterDictionary(ctx, USER_PROFILE_NS, USER_PROFILE_DICT), 'user-profile: dictionaries')

  ctx.slots.inject('settings.section', () => userProfileRegisterSlot(ctx))

  return () => {}
}
