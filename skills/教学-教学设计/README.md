# 教学设计技能（教学-教学设计）

面向教师的一节课教学设计技能：收集条件、查教材与课标、统一分析五类信息，产出 HTML 教学设计并生成 Word；用户明确要课件时，再交接给 `pptx`。

## 目录

```text
教学-教学设计/
├── SKILL.md                     # 技能入口与六步主流程
├── README.md                    # 维护说明、接口替换点、设计来源
├── references/
│   ├── intake.md                # 输入、关键条件、补问、证据状态
│   ├── tool-contracts.md        # 教材 MCP、联网回退、课标子代理的实现契约
│   ├── edu-criterion-subagent.md # 课标子代理任务说明与输出格式
│   ├── criterion/               # 11 门义务教育课程标准原文（按学科拆分）
│   ├── five-source-analysis.md  # 教材、课标、教研、学情、教学模式统一分析
│   ├── design-spec.md           # 教学设计章节、目标、过程、板书、学段/学科适配
│   ├── delivery.md              # HTML→Word→PPT 交付、命名、交接模板
│   └── quality-checklist.md     # 交付前检查
├── assets/
│   └── lesson-design-template.html  # 单文件 HTML 模板（含打印样式）
└── scripts/
    ├── textbook_tool.py         # 教材 MCP 调用 + 失败自动联网回退
    ├── edu_criterion_tool.py    # 课标文件定位、条目预扫描、子代理任务生成
    ├── validate_lesson_html.py  # 结构、占位符、五源、目标、环节、时间检查
    └── html_to_markdown.py      # HTML→Markdown（供 docx Skill 生成 Word）
```

## 使用

把整个目录放到技能安装目录的 `skills/user/` 下，或按当前宿主的技能安装方式导入。触发示例：

- “帮我设计人教版八年级物理《凸透镜成像的规律》这一课时。”
- “统编版七年级语文《春》第一课时，帮我写一份能直接上课的教学设计。”
- “这是学校教研组的进度和学情，帮我把这节课的教案补完整。”

## 主流程

1. 收集用户已有信息与材料。
2. 只问会改变设计的缺口，一次最多 3 个问题。
3. 运行 `scripts/textbook_tool.py` 查教材（MCP 优先，失败自动联网）；运行 `scripts/edu_criterion_tool.py --prompt` 生成课标子代理任务，交给子代理抽取课标要求。
4. 对教材、课标、教研、学情、教学模式做统一分析，先出“设计判断”。
5. 按模板写 HTML，运行 `validate_lesson_html.py`。
6. 运行 `html_to_markdown.py`，交给本地 `docx` Skill 生成 Word；用户明确要课件时，写课件内容素材并交给 `pptx`。

## 工具实现与维护

- **textbook-tool**：`scripts/textbook_tool.py`。JSON-RPC over HTTP 调本地 MCP（默认 `http://127.0.0.1:8080/mcp`）：`initialize` → `notifications/initialized` → `tools/call(get_textbook_content)`，参数 `stage/grade/subject/semester/chapter`。连接失败、超时、报错或未命中时自动转搜狗/Bing 检索，返回 `mode=web` 与检索摘录。
- **edu-criterion-tool**：`scripts/edu_criterion_tool.py`。按学科定位 `references/criterion/` 下的唯一文件，预扫描条目行号，`--prompt` 输出子代理任务；子代理局部读取原文并返回 ≤800 字结论。`--brief` 是子代理不可用时的降级摘录。
- 契约与字段见 `references/tool-contracts.md`，子代理输出格式见 `references/edu-criterion-subagent.md`。
- 保留调用顺序：教材 → 课标；保留状态：`ok` / `partial` / `not_found` / `error` / `not_covered`；保留引用边界：教材只取教学所需短句，课标给全称、年份、条目号与行号，查不到就写“未核对到具体条目号”。

## 设计来源与取舍

- **workbuddy `teaching-design-toolkit`**：保留“目标四步法、教材五问、学情三维、情境真实性四检验、环节—意图、板书三型、问题链”的可用内核，压缩为检查点和句式，不整段搬理论。
- **豆包 `doubao-lesson-plan`**：保留“少问、先读材料、教学过程要可执行、证据边界、先确认再成稿”的运行方式；把固定六列表格改成环节卡片，避免 Word 宽表挤压。
- **百度/edu-teaching-plugin 的教学方案实现**：借用输入分级、证据状态、五源对齐、交付拆分、DOCX/PPTX 交接与质量清单的方式；本技能保持独立，不依赖插件根目录的共享参考。
- **本技能的取舍**：一节课只抓 1 个核心问题、3–5 条目标、1–2 个难点、4–6 个环节；把“五源”做成设计约束，不做五段摘要；HTML 是唯一内容源，Word 只做格式转换。

## 已验证与未验证

已验证：

- 开发试跑样例（未随包提供）的五源卡片、3 目标、4 环节、时间合计通过 `validate_lesson_html.py`；模板本体保留 `{{...}}` 占位符，不参与过检。
- HTML→Markdown→本地 `docx` Skill 的链路跑通；生成的 Word 可打开，静态校验通过，标题/表格/环节字段可读。
- 试跑样例如实标注“待核对”，Word 中不出现方括号占位标记。
- 课件内容素材按 `courseware-content-spec` 的字段试写，结构完整。
- `textbook_tool.py` 用本地模拟 MCP 验证了 `initialize`、会话头、`tools/call` 与中文年级归一；MCP 断开时自动转搜狗/Bing 检索，能返回单元目录、电子课本和教材分析来源。
- `edu_criterion_tool.py` 对物理、道德与法治等学科完成文件定位与条目预扫描；“凸透镜成像”命中 2.3.5 与 4.2.8，高中请求正确返回 `not_covered`。

未验证：

- 用户真实教材 MCP 的内容格式与字段覆盖面未核（开发时服务未启动，用模拟服务验证协议）；首次接入需用真实响应校对 `data` 字段。
- 联网回退依赖公开搜索结果，命中质量随引擎和网络变化；页码与版本仍需教师核对。
- 课标子代理的实际输出需在目标运行环境用 `task` 跑通一次；`--brief` 仅作降级。
- 未在真实课堂使用；学情、教研要求、教材页码和课标条目仍需任课教师核对。
- `pptx` 的实际课件生成未在本技能内重复验证；由本地 `pptx` Skill 负责。
- Word 的最终打印效果、不同 Word/WPS 版本的避头尾表现需在目标机器上复核。

## 维护注意

- 不要把教材全文、课标全文或未核实的条目号写入技能包。
- 修改模板时同步检查 `data-total-minutes`、`data-minutes`、五源 `data-source`、目标 `data-id` 和五个环节字段，`validate_lesson_html.py` 依赖这些结构。
- 修改转换脚本后运行 `python -m py_compile scripts/*.py`，并用一个已填好的 HTML 试转一次。
- 交付文本用“待核对”标注缺口，集中在附录；不要用方括号包住状态词，这类写法容易被读成占位符。