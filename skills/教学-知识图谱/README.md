# 教学知识图谱技能（教学-知识图谱）

给教师用的知识图谱生成器：把课文、教材章节、单元内容或备课主题写成一份 JSON，一次生成三件套——可投屏交互的 HTML、可插Word/PPT 的 PNG、可二次编辑的 SVG。

## 目录

```
教学-知识图谱/
├── SKILL.md                       # 工作流：判断输入 → 拆层级 → 选版式 → 写数据 → 生成 → 交付
├── references/
│   ├── graph-schema.md            # JSON 字段规范（写数据前必读）
│   ├── layout-patterns.md         # 六种版式的选型条件与配色
│   ├── content-rules.md           # 节点粒度、重要度、说明句、关系、溯源口径
│   └── quality-checklist.md       # 交付前自检清单
├── scripts/
│   ├── kg.py                      # 单一入口：check / build
│   ├── kg_layout.py               # 六种版式的几何布局
│   └── kg_render.py               # 绘制指令 → SVG / 交互 HTML
└── assets/
    ├── 示例-光合作用.json          # E 对照网格·三栏（初中生物）
    └── 示例-春.json                # B 树形层级（初中语文）
```

## 快速开始

```bash
# 1. 校验数据（报错会指出字段与原因）
python scripts/kg.py check assets/示例-春.json

# 2. 生成三件套
python scripts/kg.py build assets/示例-春.json -o 我的输出

# 3. 顺带导出可并入教案的 Markdown
python scripts/kg.py build assets/示例-春.json -o 我的输出 --md
```

生成文件：`春-知识图谱.html`、`春-知识图谱.svg`、`春-知识图谱.png`。

## 依赖

- Python 3.9+（只用标准库；有 Pillow 时额外校验 PNG 尺寸）
- 导出 PNG 需要本机 Chrome / Edge / Chromium；找不到浏览器时跳过 PNG 并提示，其余文件照常生成
- 也可用环境变量 `KG_BROWSER` 指定浏览器可执行文件路径

## 版式一览

| 代码 | 版式 | 用在 |
| --- | --- | --- |
| A | 分组卡片网格 | 并列大类、单元总览 |
| B | 树形层级 | 课文结构、单章分解 |
| C | 有向依赖图 | 学习路径、先修关系 |
| D | 时间线 | 历史脉络、步骤流程 |
| E | 对照网格（矩阵/双栏/三栏） | 概念对照、多重表征 |
| F | 空间层级 | 尺度递进、体系分层 |

配色六套：`academic` / `warm` / `tech` / `human` / `mono` / `dark`。

## 换学科怎么办

不用改代码，只改 JSON：`layout` 换版式、`palette` 换配色、`nodes/edges/grid/phases` 换内容。版式选错时改一个字段重跑即可，图和文件会整体重排。

## 常见问题

**校验报"说明超过上限"**：图里一句话讲不完的内容，说明这个节点该拆，或把长内容移到 Markdown 与讲解稿。

**PNG 没生成**：机器上没找到 Chrome/Edge。用浏览器打开 HTML 后截图，或设 `KG_BROWSER` 指向浏览器。

**想改图上的字**：直接改 SVG（文字是文本节点），或改 JSON 后重跑，推荐后者——改完 PNG 与 HTML 会同步更新。