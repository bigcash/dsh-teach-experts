# dsh-teach-experts —— 教学专家 + 「我的」

给 DeepSeek Harness（DSH）Web 界面用的第三方插件，两件事装在一个包里：

1. **教学专家快捷条**：在**新会话界面**的「探索未至之境」标题下方、工作区选择和输入框
   上方，摆一排当前环境里的所有 `教学-*` 技能（教学专家）。**左键点一下**，这个专家就被
   加进当前对话的输入框。
2. **「我的」设置页**：在设置对话框左侧导航里（排在「账号与余额」后面）多一个「我的」
   页面，记录你自己的教学信息。**用到教学专家时，这些信息会自动注入上下文**，模型不用
   再反问您「您教几年级、什么学科」。

> English summary: a third-party DSH plugin that puts every loaded `教学-*` skill
> ("教学专家" / Teaching Experts) as a chip row in the New Session screen, and adds a
> "Me" page to the Settings dialog where the teacher fills in their own teaching
> details. Those details are injected into the conversation automatically whenever a
> 教学-* skill runs.

![教学专家快捷条](docs/hero-picker.png)

![设置 → 我的](docs/settings-me.png)

## 安装

它是 DSH 的 **profile bundle**：装到某个 profile 的 `node_modules` 里，并把包名写进
该 profile 的 `dsh.profile.bundles`。

```sh
# 1. 装进 profile（profile 名字按你自己的来）
cd ~/.dsh/profiles/web
pnpm add dsh-teach-experts

# 2. 在 profile 的 package.json 里把包名加进 bundles
#    "dsh": { "profile": { "bundles": ["dsh-teach-experts"] } }
```

也可以直接从源码目录链过去（开发时用这个）：

```sh
cd ~/.dsh/profiles/web
pnpm add link:/绝对路径/dsh-teach-experts
```

装完之后重启（或热更新）这个 profile 的 DSH，打开 Web 界面就能看到快捷条；
设置对话框左侧多一个「我的」。

## 装了什么

| 内容 | 说明 |
| --- | --- |
| 快捷条（浏览器半边） | 挂在 `conversation.input.dock` 槽位上，id `教学专家`——就是 composer 栈里输入框上方的那一块 |
| 技能清单接口（宿主半边） | `GET /api/dsh-teach-experts/skills` → 内核 skill 注册表里 `教学-*` 前缀的条目（按默认 preset 的作用域读） |
| 左键一点 | 把 `/<技能名> ` 插进**当前对话**的输入框，并把焦点还给输入框（**不自动发送**） |
| 「我的」设置页（浏览器半边） | 挂在 `settings.section` 槽位上，id `profile`，order `-9`（排在「账号与余额」后面） |
| 个人信息接口（宿主半边） | `GET /api/dsh-teach-experts/profile` 读、`POST` 同一个路径写 |
| 自动注入（宿主半边） | 对话里用到教学专家时，把「我的」里的信息一并注入这一轮的上下文 |

界面位置靠 CSS 完成：快捷条默认 `display: none`，只有新会话阶段
（content 根节点 `data-content-phase="hero"`）才显示，并用 flex `order` 把它排到
「探索未至之境」标题之后、工作区行之前：

```
探索未至之境                    ← 标题（order 0，DOM 在前）
教学专家 [创意教学][学生评语]…   ← 快捷条（order 0）
默认工作区  标准模式            ← 工作区行（order 1）
描述你想要构建的内容…           ← 输入卡（order 2）
```

## 「我的」页面

| 字段 | 说明 |
| --- | --- |
| 学段 | 小学 / 初中 / 高中，默认未设置 |
| 年级 | 跟随学段联动（小学 一~六年级、初中 七~九年级、高中 高一~高三），未选学段时不可选 |
| 学科 | 语文 / 数学 / 英语 / 物理 / 化学 / 生物 / 道德与法治 / 科学 / 信息技术 / 美术 / 音乐 / 体育与健康 / 综合实践 |
| 教材版本 | 自由填写，右侧下拉按钮列出全部常见版本（统编版、人教版、苏教版……） |
| 学期 | 上学期 / 下学期。**2~7 月默认下学期，其余时间默认上学期** |
| 地区 | 省份 / 城市 / 区，三个自由文本 |
| 学制 | 六三 / 五四，**默认留空** |

所有字段都可以随时改，改完点「保存」写回文件；提示「已保存」即落盘。

### 教材版本的下拉框

这一项用的是自己画的组合框（输入框 + 下拉按钮），不是浏览器原生的 `<datalist>`：

- **点下拉按钮，永远列出全部版本** —— 选过版本之后也一样，不会只剩当前那一个；
- 在输入框里打字时，下拉层按打出来的字过滤（找不到时提示「没有匹配的教材版本」）；
- 自己填的版本不在常见列表里时，展开后也会出现在列表第一行。

原来用的原生 `<datalist>` 在 Chrome 里会把输入框里的文字当成筛选条件：选过一次版本
之后，再点下拉箭头就只剩当前那一个选项，必须手动把字删掉才能重新看到全部版本。

### 自动带给教学专家

对话里用到 **教学-\* 开头的技能**（教学专家）时，这里的信息会自动注入到这次请求的上下文里，
模型不用再反问用户「您教几年级、什么学科」。

两条使用路径都会带上：

| 路径 | 例子 |
| --- | --- |
| 用户手动调用 | 新会话界面点一下教学专家（预置 `/教学-教学设计 `），或自己敲 `/教学-教学设计` |
| 模型自己调用 | 用户只说「帮我写份教案」，模型用 `skill` 工具加载教学-\* 技能 |

规则细节：

- 注入排在技能正文**之前**（背景在前、要执行的材料在后），模型和用户看到的是同一条上下文。
- 注入内容形如 `<user_profile>…</user_profile>`，列出已填的字段；**没填的字段不会列**，模型该问还是要问。
- 同一个会话里内容没变就不重复注入；改了「我的」之后文本变了，会补一条新的。
- 全部字段都空着的时候不注入。
- 这类注入和技能正文、时间上下文一样是**只给模型看的背景**，不会在聊天记录里显示成一条消息。

![自动注入](docs/auto-inject.png)

## 数据存放在哪里

存在 **profile 目录里、与配置文件同级的一个目录**中：

```
~/.dsh/profiles/web/cordis.patch.yml          ← 配置文件（设置页「打开配置文件」打开的就是它）
~/.dsh/profiles/web/user-profile/              ← 与配置文件同级的目录
~/.dsh/profiles/web/user-profile/user-profile.json   ← 数据文件
```

目录名沿用合并前的 `user-profile`（本插件由 `dsh-teach-experts` + `dsh-user-profile`
两个插件合并而来），所以老用户已经填好的信息不用搬家。

字段一律以字符串保存；学期存的是与语言无关的 `first` / `second`，显示时才按当前语言翻译。

## 加载交给内核，这个包只管清单

教学专家的技能名是中文（`教学-教学设计`、`教学-学生评语`……）。DSH 内核现在接受中文名：

- 注册时：`SKILL_NAME = /^[\p{L}\p{N}]+(?:-[\p{L}\p{N}]+)*$/u`——中文名会被正常登记，
  也就出现在 `skills.list` 里；
- 手势时：内核按名字在手势里解析技能——`/教学-xxx` 命中就绪的技能后，把它的正文按
  `<skill_content name="…"><skill_resources>…</skill_resources>
  <skill_instructions>…</skill_instructions></skill_content>` 形状注入这一轮。

所以这个包的宿主半边只做三件事：把内核注册表里 `教学-*` 的条目送到浏览器端的快捷条；
读写「我的」；在用到教学专家时把「我的」注入上下文。加载、手势、注入顺序（背景在前、
要执行的材料在后）都由内核负责，模型侧也能用 `skill` 工具自己挑起某个教学专家。

清单里的 `tags` 不在内核摘要里（内核只暴露 `metadata`），所以宿主半边会从技能自己的
SKILL.md frontmatter 读一次 `tags`，只为面板上的标签。

### 清单按作用域读

内核的 skill 注册表是分层的：随包分发的技能在宿主层；用户级技能（`~/.dsh/skills`）
在 **preset 自己的层**里——web 部署把宿主层的 `skill-filesystem` 关掉了，由 preset 负责
本地发现。于是：

- `ctx.skills.list({})`（宿主层）→ 只有随包分发的那十几个，**一条教学专家都没有**；
- `ctx.skills.list({ scope: <preset 作用域> })` → 用户自己的教学专家在这里。

所以宿主半边用 `ctx.get('agentPresets').acquireScope()` 拿默认 preset 的作用域再读清单
（新会话页面用的就是默认 preset，这正是用户发第一条消息时会看到的技能表）。拿不到
preset 时退回宿主层清单，不让接口整个挂掉。

### 点一下到底做了什么

1. 通过槽位的 `inputActions` 把 `/教学-xxx ` 插进当前输入框的光标处；
2. 把焦点抢回输入框，你可以接着直接打字；
3. **到此为止——不替用户发送任何东西。**

于是输入框里已经写着 `/教学-学生评语 `。你接着写自己的需求
（例：`/教学-学生评语 给班里同学写一条期末评语`），点「发送消息」，这一轮里宿主把该
技能的正文注入——**模型看到的就是「已经加载了这个专家的 skill」的那一轮**，
而且它同时拿到了你的真实需求和「我的」里的个人信息。

## 源码结构

```
dsh-teach-experts/
├── package.json          # dsh.client.platform=web；dsh.bundle.patch 指向下面的 patch
├── cordis.patch.yml      # 往 loader 里插一行 ui-教学专家
├── build.mjs             # 宿主半边抄进 lib/index.js，浏览器半边打成 lib/client.js
├── verify-merge.mjs      # 自检：宿主导出形状 + 浏览器两半都挂上（含过渡期）
├── verify-host.mjs       # 自检：清单接口、个人信息读写、两条自动注入路径
├── lib/
│   ├── index.js          # 宿主半边（生成物）：清单接口 + 个人信息接口 + 自动注入
│   └── client.js         # 浏览器端 bundle（生成物）
├── docs/                 # README 用的截图
└── src/
    ├── host/index.js     # 宿主半边源码（ESM）
    └── client/
        ├── index.js      # 插件入口：插件名、依赖的服务、apply（装上下面两半）
        ├── picker.js     # 教学专家快捷条（纯脚本，没有 import/export）
        ├── picker.css    # 快捷条样式（含位置规则；走 DSH 的 --dsw-* 主题 token）
        ├── profile.js    # 「我的」设置页（纯脚本，没有 import/export）
        └── profile.css   # 「我的」样式
```

`picker.js` / `profile.js` 刻意写成「没有 import/export 的普通脚本」，这样它们既能被
自己的 build.mjs 打成独立 bundle，也能被别的 bundle 内联。

## 怎么改

```sh
cd dsh-teach-experts
node build.mjs          # 重新生成 lib/client.js 和 lib/index.js
node verify-merge.mjs   # 浏览器半边：两个槽位 + 两份文案都挂上
node verify-host.mjs    # 宿主半边：清单、读写、两条注入路径
```

两个自检脚本不依赖 DSH 宿主，直接在 Node 里跑：浏览器半边用一个假的 cordis 上下文
把插件装一遍，宿主半边用假的连接层把三条路径走一遍。

## 现在是怎么上线的

它是一个**独立的 profile bundle**，装在 `~/.dsh/profiles/<profile>` 里：

- `~/.dsh/profiles/<profile>/package.json`
  - `dependencies`: `"dsh-teach-experts": "link:/绝对路径/dsh-teach-experts"`
    （从 npm 装的话就是 `"dsh-teach-experts": "^1.1.0"`）
  - `dsh.profile.bundles`: `[..., "dsh-teach-experts"]`
- `pnpm install` 把它链进 profile 的 `node_modules`；
- 包自己的 `cordis.patch.yml` 负责把 `ui-教学专家` 这一行插进 loader。

所以它和 `dsh-anime-skin`（皮肤）**互不依赖**：在「插件」面板里把皮肤关掉，
教学专家照样在；把皮肤打开也不会出现两个。

### 改完之后怎么上线

```sh
cd dsh-teach-experts
node build.mjs          # 重新生成 lib/client.js 和 lib/index.js
```

- **浏览器半边**：`lib/client.js` 一变，浏览器就会收到 `rebuilt` 帧并热更新，
  **不用重启 DSH**，刷新一下页面即可；
- **宿主半边**（改了 `lib/index.js`）：要让宿主重新组合这个插件，**动一下**
  `~/.dsh/profiles/<profile>/cordis.patch.yml`（比如加一行注释），宿主会立刻重新组合并把新的
  client bundle 推给浏览器。

## 依赖的宿主服务

- 浏览器半边：`slots`（槽位）、`locale`（中英文案）；
- 宿主半边：`connection`（共享 /api 通道）、`skills`（内核技能注册表，清单从这里读）、
  `profileContext`（配置文件的位置，「我的」的数据目录与它同级）。

清单取自**内核注册表**（默认 preset 的作用域），所以用户自己放在 `~/.dsh/skills`
下的 `教学-*` 技能都在快捷条上。工作区目录（`<项目>/.dsh/skills`）不在其中——
那份清单要按会话的工作目录读，而快捷条是全局的。

## 名字：为什么一半中文一半 ASCII

| 位置 | 名字 |
| --- | --- |
| 宿主半边插件名 | `教学专家` |
| 浏览器半边插件名 | `ui-教学专家` |
| 槽位 id | `教学专家`（快捷条）、`profile`（「我的」） |
| locale 命名空间 | `教学专家`、`teachExpertsProfile` |
| CSS 类前缀 | `dsh-教学专家__*`、`dsh-user-profile__*` |
| **包名** | `dsh-teach-experts` |
| **接口路径** | `/api/dsh-teach-experts/skills`、`/api/dsh-teach-experts/profile` |

包名和接口路径保持 ASCII 是硬性约束：npm 只接受 URL 友好的 ASCII 字符做依赖名
（`教学专家` 会被 pnpm 直接拒掉：`ERR_PNPM_INVALID_DEPENDENCY_NAME`），接口路径是
URL，中文要转义成百分号编码，两边都得对齐。其余都是这个插件自己的身份，
一律用中文。

「我的」那页的 locale 命名空间用 `teachExpertsProfile` 而不是合并前的 `userProfile`：
locale 服务对同一个命名空间只允许注册一次，重复注册内核会抛。合并期间浏览器里可能
还挂着合并前那个插件（它占着 `userProfile`），两边用同一个名字就会有一边注册失败，
整个 web boot 都会失败（「Failed to load plugins」）。CSS 类名不受这个限制，保持
`dsh-user-profile__*` 不变。

> 合并前的 `dsh-user-profile` 插件用的是 `/api/dsh-user-profile/profile`。合并后接口
> 统一到 `/api/dsh-teach-experts/profile`，插件内两端同时改好；「我的」的数据文件
> 位置没变，老数据直接接着用。
>
> 旧路径 `/api/dsh-user-profile/profile` **仍然保留**（指向同一个处理函数）：宿主热更新
> 不会卸载浏览器里已经挂载的旧插件那一半，旧的那半边靠这条别名继续读写同一份数据。
> 宿主重启后旧插件彻底消失，这条别名也可以随时删掉。
>
> 合并后的浏览器半边对「这一格已经有人占着」也是容错的：槽位里同一个 id、同一个优先级
> 只能有一个（内核会抛），插件会换一个优先级继续注册（优先级低的先渲染），所以无论谁
> 先挂上，本插件的快捷条和「我的」都会渲染出来。
