# PPT 生成技能（教学-PPT生成）

把 HTML 或用户内容整理成演示文稿。支持两条路径：

- **HTML → PPT**：提取章节、要点、数据、表格、图片，重排为演示页；不做网页像素级复刻。
- **内容 → PPT**：用户给主题、提纲、材料或附件，先规划叙事与逐页内容，再交给本地 `pptx` 技能生成。

## 目录

```text
教学-PPT生成/
├── SKILL.md                     # 入口：路径判断、页面规划、交接与回退
├── README.md                    # 维护说明与已验证范围
├── references/
│   ├── html-to-ppt.md           # HTML 提取、章节到页面、内容取舍
│   ├── content-to-ppt.md        # 直接做 PPT 的主线、页面、内容底线
│   ├── slides-brief-spec.md     # brief 结构、字段、密度、校验
│   ├── pptx-handoff.md          # pptx 调用、验收、命名
│   └── quality-checklist.md     # 交付前检查
├── assets/
│   └── slides-brief-template.md # 逐页方案模板
└── scripts/
    ├── html_to_slides.py        # HTML→大纲 JSON/Markdown
    ├── prepare_slide_images.py  # 大纲图片落地与路径改写
    └── validate_slides_brief.py # brief 结构校验
```

## 使用

frontmatter 中 `name`/`description` 是加载入口；`name-cn`/`tags`/`version` 是检索与维护字段，不参与加载，可保留。

把整个目录放到技能安装目录的 `skills/user/` 下，或按宿主方式导入。触发示例：

- “把这个 HTML 页面转成一份汇报 PPT。”
- “把 article.html 的内容整理成 10 页演示文稿。”
- “根据这份提纲和数据，做一份项目复盘 PPT。”

## 关键边界

- HTML 是内容来源，不是版式模板；不做像素级复刻。
- 每页一个结论，2–4 个支撑点；不把整页文档搬上 slide。
- 页数由内容量决定；用户指定页数时按指定，但内容不足不注水。
- `slides-brief.md` 只写内容和视觉建议，不写像素坐标/配色值；版式由 `pptx` 决定。
- 生成必须走本地 `pptx` 技能，完成 XML/结构/视觉校验。

## 已验证与未验证

已验证（开发试跑）：

- `html_to_slides.py` 能从含标题、段落、列表、表格的 HTML 提取章节大纲与 JSON；`prepare_slide_images.py` 能做本地复制、data URI 解码、远程下载与小图拦截。
- `validate_slides_brief.py` 能检查页数、标题、核心信息、支撑点、出处、备注和占位符。
- brief 模板结构完整，能被校验器识别。
- HTML 路径生成 5 页项目复盘 PPT，`xml_lint` 0 error，`validate_output.py` 5 页全部 pass。
- 内容直写路径生成 4 页信息安全培训 PPT，`xml_lint` 0 error，`validate_output.py` 4 页全部 pass。

未验证：

- 复杂网页（JS 渲染、登录、反爬）需要浏览器保存 DOM。
- 超大表格、复杂图表、视频/动画不做自动转换。
- 不同版式/模板下的最终视觉效果需要按 `pptx` 的视觉校验复核。

## 维护注意

- 修改 `html_to_slides.py` 后，用含 h2/h3、列表、表格、图片的 HTML 回归。
- 修改 `validate_slides_brief.py` 后，用一份合格 brief 和一份缺字段 brief 各测一次。
- 不要把版式指令写进 brief；用户品牌/模板要求只写进生成参数和约束条件。
- HTML 转换不生成 PPTX；渲染由 `pptx` 负责。