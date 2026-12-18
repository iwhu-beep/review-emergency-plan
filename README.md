# review-emergency-plan

审核企业事业单位突发环境事件应急预案，并把审核结果填写到《突发环境事件应急预案评审意见表》Word 模板中。

## 能力

1. **文本提取**：docx / pdf / txt / md → Markdown（PDF 自动扫描件预检）。
2. **自动初筛**：法规时效（含 2026-08-15《生态环境法典》施行后 10 部法律废止、国办发〔2024〕5 号、苏政办发〔2024〕44 号等替代关系）、Q 值复算（对照 HJ 941-2018 附录 A 392 项）、关键口径扫描、结构完整性。
3. **逐项审核**：按 8 项不予通过项 + 风险评估报告 / 资源调查报告 / 应急预案 / 现场处置预案与处置卡 / 编制说明 / 一图两单两卡 / 附图附件逐项核查，强制交叉一致性核对与防误报红线。
4. **结构化输出**：`review.json`（Schema 校验、结论与不予通过项一致性门禁）。
5. **自动填表**：把结论、勾选项、评审过程、总体评价、修改意见和建议写入评审意见表模板，保留原表格样式与合并单元格；不覆盖模板。

## 安装

```bash
git clone https://github.com/iwhu-beep/review-emergency-plan.git ~/.workbuddy-ai/skills/review-emergency-plan
```

也可下载仓库压缩包，解压后放到 `~/.workbuddy-ai/skills/review-emergency-plan/`（确保 `SKILL.md` 位于该目录根下）。

## 快速开始

```bash
# 1) 提取文本
python scripts/extract_text.py "预案送审稿.docx" --out extracted.md

# 2) 自动初筛
python scripts/precheck.py extracted.md --date 2026-12-18 --out precheck.md

# 3) 按 SKILL.md 逐项审核，写出 review.json 后校验
python scripts/validate_review.py review.json

# 4) 填表（默认内置低风险企业评审意见表模板）
python scripts/fill_review_form.py --review review.json --out "XX公司突发环境事件应急预案评审意见表.docx"

# 用用户自己的同结构模板（如上善样例）
python scripts/fill_review_form.py --template "上善评审意见(1).docx" --review review.json --out out.docx

# 回归自检
python scripts/selftest.py
```

## 目录

```
review-emergency-plan/
├── SKILL.md                     # 工作流程（Agent 入口）
├── checklist.md                 # 审核检查清单
├── regulations.md               # 法规标准时效库与替代对照
├── cases.md                     # 常见问题案例与意见表述对照
├── schema/review_output.schema.json
├── data/
│   ├── hj941_substances.json    # HJ 941-2018 附录 A（392 项）
│   └── regulation_status.json   # 法规时效机读库
├── assets/
│   └── 低风险企业预案评审意见表-模板.docx   # 由上善样例清理生成的空白模板
├── scripts/
│   ├── extract_text.py
│   ├── precheck.py
│   ├── validate_review.py
│   ├── fill_review_form.py
│   ├── make_blank_template.py
│   └── selftest.py
└── tests/golden/                # 黄金样例（上善评审意见 + 合成预案文本）
```

## 依赖

- Python 3.9+
- `python-docx`（docx 提取与填表）
- `pymupdf`（仅 PDF 提取需要）

## 说明

- 默认模板为江苏省《低环境风险（Q 值小于 1）企业突发环境事件应急预案评审意见表》（省生态环境厅 2024-01-02 通知附件 2），适用 Q<1 企业简化评审、不再定量打分。Q≥1 或省外企业请阅读 SKILL.md 第 0 步，按属地要求调整表式与意见。
- 法规标准时效截至 2026-12-18；审核日期更晚时请先联网复核。
- 本工具输出仅供技术审查参考，不替代评审专家判断、现场核查与法定程序。
