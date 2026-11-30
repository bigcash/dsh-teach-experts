# PPTX 交接规范

本文件规定如何把 `slides-brief.md` 交给本地 `pptx` 技能生成 PPTX。内容规划见 `slides-brief-spec.md`，HTML 提取见 `html-to-ppt.md`。

## 一、定位

`slides-brief.md` 是**内容材料**，不是模板、不是版式文件、不是 Slides XML。`pptx` 负责：

- 选择设计系统/模板；
- 决定页数、页序、版式、配色、字体、图片位置；
- 生成 Slides XML 并渲染 PPTX；
- 做 XML/结构/视觉校验。

本技能负责：把 HTML 或用户内容整理成 brief，确保每页有结论、有证据、有来源，不注水。

## 二、准备

```bash
export PPTX_SKILL_DIR="<pptx 技能目录的绝对路径>"
export WORKDIR="<工作区>/.dumate/pptx-<name>-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$WORKDIR/build" "$WORKDIR/images"
ENV_FIX="$(sh "$PPTX_SKILL_DIR/scripts/check_environment.sh")" && eval "$ENV_FIX"
```

预检未输出“0 个失败”时，按提示补依赖再重跑。

本技能已把图片落到自己的 `$WORKDIR/images/`；交给 pptx 前，把 `images/` 复制到 pptx 的 `$WORKDIR/images/`，或直接让两边使用同一个 `$WORKDIR`。`slides-brief.md` 的“本地素材”保持 `images/...` 相对路径，pptx 从自己的工作目录解析。

## 三、交给 pptx 时说什么

把 `slides-brief.md` 路径和以下要求一起交给 `pptx`：

- 这是内容方案，按内容决定模板/设计系统/页数/版式；
- 用户指定模板/品牌/配色时，按用户要求；没有则按场景选择；
- 不要逐页复刻 HTML 或 brief 的排版；
- 保留 brief 中的数字、单位、口径、出处和专有名词；
- 生成后按 pptx 的校验流程完成结构检查与视觉检查。

不要给“主题 + 页数”就让它自己编内容；没有 brief 时先补。

最小交接顺序：

1. 设置 `PPTX_SKILL_DIR` 和 pptx 的 `WORKDIR`，运行环境预检。
2. 把 `$WORKDIR/slides-brief.md` 放进 pptx 工作目录；把 `images/` 复制到 pptx 的 `images/`。
3. 加载 `pptx` 技能，按它的新建流程执行 Step 1–8；把 brief 路径作为“内容材料”传入，不作为模板。
4. 生成后按 `pptx` 的 `xml_lint`、`thumbnail.py`、`validate_output.py` 完成校验。

## 四、pptx 侧流程（供核对）

| 步骤 | 要点 |
|---|---|
| 理解需求 | 目的、受众、页数、语言、画幅、内容范围、风格 |
| 设计系统 | 有模板/品牌按其要求；没有按场景选风格 |
| 模板召回 | 没有指定模板时可检索；空结果不等于失败，按已定风格自主设计 |
| 逐页大纲 | 每页读者任务、结论、层级、主视觉、制作方式 |
| 素材 | 优先用户附件；真实实体用真实图；失败用文字/表格 |
| 制作 | 自主设计用 Slides XML；模板页走槽位填充；不使用 python-pptx 直接画页 |
| 校验 | XML lint → 渲染 → 缩略图 → `validate_output.py`；修复遮挡/截断/缺字/错误数据 |
| 交付 | 确认后输出 `output.pptx`，说明页数与检查情况 |

本技能不重复实现这些步骤；只负责 brief 和验收。

## 五、验收

- 页数与 brief 一致；页序与叙事主线一致。
- 每页标题、核心信息、支撑点与 brief 一致；没有漏掉关键数据/来源。
- 没有空页、重复页、只有“谢谢”的结束页。
- 图表/表格口径、单位、时间与 brief 一致。
- 图片没有裁切主体、拉伸变形、破图；失败素材有替代说明。
- `pptx` 视觉报告中的 fix 已处理；warning 如实记录；未完成检查不写成通过。

## 六、命名与交付

- 默认文件名：`{主题}-{类型}.pptx`，如 `{主题}-汇报.pptx`、`{主题}-培训课件.pptx`；没有明确类型时 `{主题}.pptx`。
- 用户指定路径时按用户路径；未指定时放当前工作目录。
- 宿主提供 `file_export` 时用它声明最终文件；没有该工具时在最终回复给出绝对路径。
- 交付说明：页数、页面结构、数据来源、已验证项、未验证项。

## 七、失败处理

| 情况 | 处理 |
|---|---|
| pptx 环境预检失败 | 按提示补依赖；不换渲染库 |
| 模板召回空结果 | 按已定风格自主设计，不把空结果当失败 |
| XML lint 失败 | 按报告修 XML；不跳过 |
| 视觉报告有 fix | 集中修复后复查受影响页 |
| 无法转图 | 明确记录未做视觉核对，不写成通过 |
| brief 页数不匹配 | 先运行 `validate_slides_brief.py "$WORKDIR/slides-brief.md"`，修 brief，不让渲染层猜 |