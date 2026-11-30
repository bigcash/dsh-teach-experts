# Word 文档生成技能（教学-Word文档生成）

把 HTML 或用户内容变成可编辑 Word 文档。支持两条路径：

- **HTML → Word**：保留标题、段落、列表、表格、链接、图片，丢弃网页视觉布局。
- **内容 → Word**：用户给主题、提纲、材料或附件，先组织内容，再用本地 `docx` 技能生成 Word。

## 目录

```text
教学-Word文档生成/
├── SKILL.md                     # 入口：路径判断、两步流程、交接与回退
├── README.md                    # 维护说明与已验证范围
├── references/
│   ├── html-to-word.md          # HTML 转换规则、元素映射、图片/表格处理
│   ├── content-to-word.md       # 直接写 Word 的文档类型、提纲、内容底线
│   ├── docx-handoff.md          # docx 技能调用、profile、校验
│   └── quality-checklist.md     # 交付前检查
├── assets/
│   └── word-content-template.md # 内容直写的 Markdown 骨架
└── scripts/
    ├── html_to_markdown.py      # 通用 HTML→Markdown
    └── prepare_images.py        # 复制/下载图片并改写路径
```

## 使用

frontmatter 中 `name`/`description` 是加载入口；`name-cn`/`tags`/`version` 是检索与维护字段，不参与加载，可保留。

把整个目录放到技能安装目录的 `skills/user/` 下，或按宿主方式导入。触发示例：

- “把这个 HTML 页面转成 Word。”
- “把 article.html 里的正文提取出来，生成一份 Word 报告。”
- “根据这份提纲和附件，写一份项目总结 Word。”

## 关键边界

- Word 是内容文档，不是网页截图；CSS 多栏、浮动、交互组件不做像素复刻。
- 嵌套列表压平、表格最多 4 列；宽表拆表/减列/改分条。
- 图片必须落地为工作目录内的相对路径；远程图片下载失败保留 alt 与链接。
- 生成必须走本地 `docx` 技能，不能用 `python-docx`/手写 OOXML 替代。
- 内容直写先提纲后正文；事实有来源，查不到标“待核对”，不注水。

## 已验证与未验证

已验证（开发试跑）：

- 通用 HTML→Markdown 能保留标题、段落、列表、表格、链接；站点导航可通过选择器排除；嵌套列表压平后内容不丢。
- 中文行动清单被误写成 `<pre>` 时，转换器按正文段落处理，不套 Code 样式；真正代码/命令仍保留代码块。
- `prepare_images.py` 能把本地图片复制到工作目录并改写路径；本地相对 `src` 会先按 HTML 所在目录转绝对路径，避免换工作目录后丢图；远程失败会记录；1×1 或过小的无效图片会被拦截，改为 alt 说明。
- HTML 转换稿与内容直写稿都能经本地 `docx` 技能生成 Word，静态校验通过；短文档目录已关闭，图片与图注可通过换页保持同页。
- 文件命名、`--strict` 预检、页面转图检查链路可用。

未验证：

- 各站点复杂的 JS 渲染页、登录页、反爬页；需要浏览器保存 DOM。
- 超大表格、复杂合并单元格、公式/图表；需要按 docx 技能的能力另行处理。
- 不同 Word/WPS 版本的最终打印效果。

## 维护注意

- 修改 `html_to_markdown.py` 后，用一份含标题、列表、表格、链接、图片的 HTML 回归。
- 修改 `prepare_images.py` 后，检查本地图片、远程图片、data URI 三类路径。
- 不要把网页视觉复刻写成 Word 目标；需要保真时走 PDF/截图。
- 不要让转换器直接生成 DOCX；它只负责 HTML→Markdown。