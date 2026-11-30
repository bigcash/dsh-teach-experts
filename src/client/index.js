/**
 * dsh-teach-experts 的浏览器端插件入口。
 *
 * 这一层只声明插件身份和它需要的宿主服务，两半本体分别在：
 *
 * - `picker.js`：教学专家快捷条（新会话页「探索未至之境」标题下方那一排）；
 * - `profile.js`：「我的」设置页（设置对话框左侧导航里的那一页）。
 *
 * 插件身份是中文的（`ui-教学专家`，与宿主半边的 `教学专家` 对应）；包名
 * `dsh-teach-experts` 保持 ASCII 是 npm 对依赖名的硬性要求。
 */

/* eslint-disable no-undef */

/**
 * 插件主体。
 *
 * 两半都是「挂一个槽位 + 注册一份文案」，所以按顺序装上即可。
 * @param {object} ctx - 浏览器端 cordis 上下文。
 * @returns {() => void} 卸载函数。
 */
function apply(ctx) {
  installTeachingExperts(ctx)
  installUserProfile(ctx)
  return () => {}
}

exports.name = 'ui-教学专家'
exports.inject = [
  'locale',
  'slots',
]
exports.apply = apply
