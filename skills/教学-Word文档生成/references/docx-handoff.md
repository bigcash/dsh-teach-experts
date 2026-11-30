# DOCX 交接规范

本文件规定如何把 `input.md` 交给本地 `docx` 技能生成 Word。HTML 转换见 `html-to-word.md`，内容直写见 `content-to-word.md`。

## 一、先准备

```bash
export DOCX_SKILL_DIR="<docx 技能目录的绝对路径>"
export WORKDIR="<工作区>/.dumate/word-<name>-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$WORKDIR"
ENV_FIX="$(sh "$DOCX_SKILL_DIR/scripts/check_environment.sh")" && eval "$ENV_FIX"
```

预检未输出“0 个失败”时，按提示补依赖再重跑。不同 shell 按 docx 技能的入口切换命令；不要混用 PowerShell 与 bash 语法。

## 二、准备输入

- HTML 路径：`prepare_images.py` 已把 `$WORKDIR/input.md` 和 `$WORKDIR/images/` 准备好，直接使用；不要再复制或改写。
- 内容直写：把正文写入 `$WORKDIR/input.md`；如引用图片，复制到 `$WORKDIR/images/` 并使用相对路径。
- 原始用户材料保持不动；所有中间产物留在 `$WORKDIR`。
- `input.md` 必须是完整、可审阅的正文源；不要在生成阶段用脚本拼接或改写正文。

## 三、选 profile

| 文档类型 | profile |
|---|---|
| 报告、方案、总结、汇报 | `business-report` |
| 通知、制度、公文 | `government-doc` |
| 论文、研究报告 | `academic-thesis` |
| 会议纪要 | `meeting-minutes` |
| 合同 | `legal-contract` |
| 说明文档、文章、通用 | `general` |

用户提供 Word 模板时，走 docx 技能的模板/编辑流程，不套用本表的默认版式。用户要求特定字体、配色、页边距时，在 `input.md` 的 YAML `docx` 块覆盖；字段写法按 docx 技能的 `$DOCX_SKILL_DIR/references/create_docx/markdown-contract.md`。

**目录规则**：短文档（约 8 页以内）不默认加目录；`business-report` 等 profile 可能默认开目录，需在 YAML 覆盖：

```yaml
docx:
  toc: {enabled: false}
```

超过 8 页且需要目录时，先明确用户是否要页码：只要文字目录可用默认 `text`，但静态文字目录**不提供页码**；要可点击/带页码的目录用 `toc: {enabled: true, depth: 2, mode: native}`，native 才由 Word 生成页码字段。不能把静态文字目录当成带页码目录交付。

## 四、生成

```bash
python "$DOCX_SKILL_DIR/scripts/create_docx/render_docx.py" \
  "$WORKDIR/input.md" "$WORKDIR/output.docx" \
  --profile business-report --strict
```

示例 profile 为报告；按第三节的文档类型替换。`--strict` 只处理 Markdown/排版预检，不启用内容合同；需要内容检查时按 docx 技能加 `--content-check`。
- 出现预检错误，先修 `input.md`，不要用 `--no-normalize` 绕过。
- 表格缺分隔行、列数不一致、图片路径不在输入目录、标题跳级，都是阻断项。
- 不要用 `python-docx`、手写 OOXML、模板拼接或自写脚本替代 docx 技能。

## 五、校验

1. 静态校验：运行 docx 技能的 `$DOCX_SKILL_DIR/scripts/shared/validate_docx.py` 或等价检查，确认文件能打开、结构完整。
2. 转图：用 docx 技能的 `$DOCX_SKILL_DIR/scripts/shared/render_pages.py` 输出页面图，检查标题、表格、图片、分页、页脚。
3. 内容一致性：Word 的章节、表格、图片、数据与 `input.md` 一致；没有因转换丢失。
4. 排版：表格不溢出、图片不裁切主体、标题不孤行、正文不出现大片空白；图片与图注必须同页，跨页时在图片前加 `::: page-break` 或缩小图片/精简前文。
5. 交付前按 `quality-checklist.md` 复核。

无法转图时，明确记录“未做视觉核对”，不写成“已通过”。

## 六、命名与交付

- 默认文件名：`{主题}-{文档类型}.docx`；没有明确类型时 `{主题}.docx`。
- 用户指定路径时按用户路径；未指定时放当前工作目录。
- 宿主提供 `file_export` 时用它声明最终文件；没有该工具时在最终回复给出绝对路径。
- 交付说明写清：来源（HTML/用户材料）、实际使用的 profile、页数、已验证项、未验证项。

## 七、失败处理

| 情况 | 处理 |
|---|---|
| 环境预检失败 | 按 docx 技能提示安装依赖；不换库 |
| Markdown 预检失败 | 按行号修 `input.md`；不绕过 |
| 图片缺失 | 检查是否在 `$WORKDIR` 内；重新跑 `prepare_images.py` |
| 表格溢出 | 回 `input.md` 拆表/减列/改分条 |
| 标题跳级 | 调整 Markdown 标题级别；不改渲染器 |
| 文档打不开 | 检查生成命令和输出路径；重新生成，不手工改 OOXML |