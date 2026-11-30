# 图谱数据结构（JSON）

`scripts/kg.py` 只读取这一种格式。字段名、取值范围按本文写，写错会被校验拦住。

## 一、顶层结构

```json
{
  "meta":       { ... },          // 必填，图谱基本信息
  "categories": [ ... ],          // A/B/C/F 用：分类（分栏、分层、配色）
  "nodes":      [ ... ],          // 必填（E 版式可省略）：知识点
  "edges":      [ ... ],          // C 用，其他版式可选
  "phases":     [ ... ],          // 仅 D：时间阶段
  "grid":       { ... }           // 仅 E：对照网格
}
```

版式与数据块的对应关系：

| 版式 | 必填块 | 说明 |
| --- | --- | --- |
| A 分组卡片 | `categories` + `nodes` | 每个分类一栏，栏内列节点 |
| B 树形层级 | `nodes`（用 `parent` 建树） | `categories` 只用于配色 |
| C 依赖图 | `nodes` + `edges` | `categories` 只用于配色 |
| D 时间线 | `nodes` + `phases` | 节点通过 `phases[].nodes` 挂到阶段 |
| E 对照网格 | `grid` | `nodes`、`edges` 都不参与渲染 |
| F 空间层级 | `categories` + `nodes` | 每个分类一层 |

## 二、meta

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `title` | string | 是 | 图谱标题，取自课题 / 单元名 / 课文标题，≤20 字 |
| `subtitle` | string | 否 | 副标题，写学段、教材版本、单元 |
| `summary` | string | 建议 | 一句话教学主线，≤60 字，显示在图顶虚线框内 |
| `basis` | string | 建议 | 选这个版式的一句依据，≤60 字，显示在图脚 |
| `layout` | `A`/`B`/`C`/`D`/`E`/`F`/`auto` | 是 | 用 `auto` 时按数据结构自动判断 |
| `mode` | `matrix`/`duo`/`triple` | E 必填 | 矩阵（2-4 列）/ 双栏（2 列）/ 三栏（3 列） |
| `palette` | `academic`/`warm`/`tech`/`human`/`mono`/`dark` | 否 | 默认 `academic`，见 layout-patterns.md |
| `depth` | `skim`/`guided`/`deep` | 是 | 决定校验的篇幅区间 |
| `source` | string | 建议 | 教材版本 + 章节 / 文件路径，写在图脚 |
| `audience` | string | 否 | 适用对象，如"七年级学生" |
| `inferred` | boolean | 否 | 整图均为 AI 推断时设 `true`，图脚会加提示 |

## 三、categories

```json
{"id": "c1", "name": "实验证据", "note": "同一过程的证据侧面"}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 是 | 被 `nodes[].cat` 引用，短且唯一 |
| `name` | 是 | 分类名，≤10 字；A 版式为栏头，F 版式为层名 |
| `note` | 否 | 一句话定位，≤20 字；A 显示在栏头，F 显示在层头右侧 |

## 四、nodes

```json
{"id": "n3", "name": "水的光解", "cat": "c2", "parent": "n2",
 "importance": "core", "type": "过程", "difficulty": "进阶",
 "explain": "光能驱动水分解，产生 O₂ 与 NADPH。", "source": "第 4 节"}
```

| 字段 | 必填 | 取值 | 说明 |
| --- | --- | --- | --- |
| `id` | 是 | 短字符串 | 唯一；`edges`、`phases` 靠它引用 |
| `name` | 是 | ≤12 字（硬上限 20） | 图内只显示名称，超长会被截断 |
| `cat` | A/F 必填 | 分类 id | 决定颜色；B/C/D 可省略 |
| `parent` | B 必填 | 父节点 id 或 `null` | 建树；`null` 为根。A 版式中子节点会缩进 |
| `importance` | 是 | `core`/`key`/`extra` | `core` ≤25%；`extra` 图内只显示名称 |
| `type` | 否 | 概念/原理/方法/事实/作品/人物/案例 等 | 显示在 HTML 节点详情里 |
| `difficulty` | 否 | `基础`/`进阶`/`高级` | 只标有区分度的节点；进阶显示 ◆，高级显示 ★ |
| `explain` | core/key 必填 | core ≤30 字，key ≤18 字 | 写"是什么 / 为什么 / 怎么用" |
| `source` | 建议 | 段落、页码、实验名 | 材料驱动时必填，无出处写 `"AI 推断"` |
| `inferred` | 否 | boolean | 该节点为推断内容，图脚会提示 |
| `focal` | 否 | boolean | 全图最多 2 个，用于强调核心命题 |

## 五、edges（C 必填，其他版式可选）

```json
{"from": "n1", "to": "n2", "rel": "前置", "confidence": "高", "why": "不会求导无法判断单调性"}
```

| 字段 | 必填 | 取值 | 说明 |
| --- | --- | --- | --- |
| `from` | 是 | 节点 id | 起点 |
| `to` | 是 | 节点 id | 终点，不能与 `from` 相同 |
| `rel` | 是 | `前置`/`归纳`/`细化`/`对比`/`应用`/`工具` | 六类关系，见 content-rules.md |
| `confidence` | 建议 | `高`/`中`/`低` | `高` 画实线，其他画虚线 |
| `why` | 否 | ≤30 字 | 判断理由，写进 Markdown 导出 |

依赖必须**有向无环**，回指与循环不会被渲染，校验会直接报错。

## 六、phases（仅 D）

```json
"phases": [
  {"name": "光反应", "range": "类囊体薄膜", "nodes": ["n3", "n4"]},
  {"name": "碳反应", "range": "叶绿体基质", "nodes": ["n5", "n6"]}
]
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `name` | 是 | 阶段名，≤10 字 |
| `range` | 否 | 阶段的时间/位置/范围标签，≤12 字 |
| `nodes` | 是 | 该阶段的节点 id 数组，按教学顺序排列 |

节点顺序决定图上的先后，乱序会让时间线失去意义。

## 七、grid（仅 E）

```json
"grid": {
  "columns": [{"label": "实验证据"}, {"label": "结构过程"}, {"label": "物质能量"}],
  "rows": [
    {"label": "在哪里发生",
     "cells": [
       {"t": "恩格尔曼水绵实验", "n": "好氧细菌聚集在受光处", "core": true},
       {"t": "类囊体薄膜与基质", "n": "光反应在薄膜，碳反应在基质"},
       {"t": "叶绿体", "n": "把光能转化为化学能的细胞器"}
     ]}
  ]
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `columns` | 是 | 2-4 列；`label` ≤10 字，显示为彩色列头 |
| `rows[].label` | 是 | 行头，≤8 字，说明这一行比较的是哪个维度 |
| `rows[].cells` | 是 | 单元格数组，长度必须等于列数 |
| `cells[].t` | 是 | 单元格标题，≤14 字 |
| `cells[].n` | 否 | 一行辅文，≤22 字，超长会被截断 |
| `cells[].core` | 否 | 该格是本图最关键的一处对应，标红并加底纹 |
| `cells[].node` | 否 | 想与 nodes 联动时填节点 id（可省略） |

`mode` 与列数必须一致：`duo` 2 列、`triple` 3 列、`matrix` 2-4 列。同一行各列必须真能对应，不能为凑格子硬填。

## 八、最小示例（B 树形，可直接运行）

```json
{
  "meta": {
    "title": "一次函数",
    "subtitle": "八年级数学 · 第十九章",
    "summary": "从定义到图象再到应用，理解 k、b 对图象的影响。",
    "basis": "知识点是层层分解关系，按内容结构选树形层级。",
    "layout": "B", "palette": "tech", "depth": "skim",
    "source": "人教版数学八年级下册"
  },
  "categories": [{"id": "c1", "name": "概念"}, {"id": "c2", "name": "图象"}],
  "nodes": [
    {"id": "n1", "name": "一次函数", "cat": "c1", "parent": null, "importance": "core",
     "explain": "形如 y=kx+b（k≠0）的函数。", "source": "19.2"},
    {"id": "n2", "name": "解析式", "cat": "c1", "parent": "n1", "importance": "key",
     "explain": "k 决定倾斜方向，b 决定截距。", "source": "19.2"},
    {"id": "n3", "name": "图象", "cat": "c2", "parent": "n1", "importance": "core",
     "explain": "一条直线，两点即可确定。", "source": "19.2"},
    {"id": "n4", "name": "斜率 k", "cat": "c2", "parent": "n3", "importance": "key",
     "explain": "k>0 上升，k<0 下降。", "source": "19.2"},
    {"id": "n5", "name": "截距 b", "cat": "c2", "parent": "n3", "importance": "key",
     "explain": "b 是与 y 轴交点的纵坐标。", "source": "19.2"}
  ]
}
```

## 九、常见错误

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `JSON 解析失败` | 尾逗号、中文引号、缺逗号 | 用 JSON 校验器逐行看报错位置 |
| `终点 nX 不存在` | id 拼写与 nodes 不一致 | 统一用 n1、n2… 这种短 id |
| `说明超过上限` | 把教案段落塞进 explain | 图内留一句，长内容写进 Markdown 或讲解稿 |
| `依赖关系存在环` | A→B→A | 拆成单向：先修后学，回指只写进 `why` |
| `分类下没有节点` | `cat` 写错或漏写 | 每个节点都要落到一个分类 |
| `版式 A 至少需要 2 个分类` | 只写了一个分类 | 补分类，或改用 B 树形 |
| 图里大片空白 | 节点过少或分类过多 | 提高深度档，或合并分类 |