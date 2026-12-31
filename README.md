# offerradar

在开源项目 **jobradar**（`jobsearchradar`）的岗位数据之上，加一层「求职画像 → 匹配理由 → 截止提醒 → 批量投递队列」的本地工具。

- 数据与检索底座：`jobsearchradar` 4.1.0（本地 SQLite，无需自己写爬虫）
- 本层：画像匹配打分、可解释的匹配理由 / 待核实项、ICS 截止提醒、投递队列与记录
- 全部本地运行；`profile.json`、`config.json`、数据库都在你自己的机器上

## 安装

需要 Python 3.10+。

### 从 PyPI 安装（推荐）

```powershell
pip install offerradar
```

会同时装上底座 `jobsearchradar`（提供 `jobradar` 命令）。首次使用先下载岗位数据（约 1 GB，含 JD 原文库）：

```powershell
$env:JOBRADAR_HOME = "$HOME\.offerradar\data"
jobradar update --no-index
```

> `jobradar update` 成功时会一并下载 JD 原文库（`jd_text.db`，约 600 MB）。如果连不上 github.com，可以用仓库自带的备用下载脚本经 GitHub API 获取：
>
> ```powershell
> python scripts\fetch_jd_text.py --home "$HOME\.offerradar\data"
> ```
>
> 下载后 `scan` 会把 JD 正文一起纳入技能匹配（理由里显示「JD 提到：…」）。JD 里的技能词权重低于标题命中，命中后仍建议打开原链接核对 JD。

### 从源码安装（想改代码 / 用仓库里的 .cmd 脚本时）

```powershell
git clone https://github.com/yin37/offerradar.git
cd offerradar
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
$env:JOBRADAR_HOME = "$PWD\data"
.venv\Scripts\jobradar.exe update --no-index
```

> `or.cmd`、`start-panel.cmd`、`daily.cmd`、`update-data.cmd`、`scripts\fetch_jd_text.py` 只随仓库提供，不包含在 PyPI 分发包里。

## 快速开始

```powershell
offerradar init
# 编辑 profile.json：姓名、学校、专业、城市、技能、届次（默认在 ~/.offerradar/profile.json，可用 OFFERRADAR_HOME 改）
offerradar scan --fresh --limit 200
offerradar list --min-score 55
offerradar show <job_id>
offerradar remind --days 14 --ics deadlines.ics
offerradar apply --top 5 --min-score 55                    # 预演，不真投
offerradar apply --top 5 --min-score 55 --channel browser --yes
offerradar web --port 8765                                # 本地面板
```

## 筛选

`list` 与 `apply --top` 通用：

| 参数 | 作用 |
|---|---|
| `--min-score N` | 最低匹配分 |
| `--city 广州` | 城市包含该值 |
| `--skill Python` | 命中该技能词 |
| `--type intern` | `intern` 实习 / `campus` 校招 / `social` 社招 |
| `--keyword 前端` | 标题包含该关键词 |
| `--company 字节` / `--exclude-company 字节` | 公司名包含 / 排除 |
| `--days N` | 截止日 ≤ N 天（未写截止日的会被排除） |
| `--require-skill` | 只看至少命中一个技能词的 |
| `--grad-year-known` | 只看明确写了届次的 |
| `--deadline-known` | 只看明确写了截止日的 |
| `--major 地理信息科学` | 按专业筛选（内置 30 个专业的「核心词 + 相关方向」映射） |
| `--major-core` | 专业筛选只看核心词（如 GIS / 遥感 / 测绘），不看开发/数据等相关方向 |

```powershell
offerradar majors                                              # 列出内置专业
offerradar list --min-score 0 --major 地理信息科学 --major-core
offerradar list --min-score 55 --city 广州 --skill Python
offerradar list --min-score 55 --type intern --deadline-known --days 30
offerradar apply --top 5 --min-score 55 --city 深圳 --skill 数据分析 --require-skill --major 地理信息科学
offerradar list --min-score 55 --city 广州 --csv jobs.csv         # 导出 CSV（UTF-8 带 BOM，Excel 直接打开）
```

Web 面板顶部有对应的筛选条：最低分、城市、类型、专业（下拉，默认选中画像里的专业）、技能、标题关键词、截止≤N天，以及「只看专业核心词」「只看技能命中」「只看届次明确」「只看有截止日」四个勾选项。面板右上角有「岗位列表 / 投递记录」两个标签页，页头显示你的届次与当前求职阶段（2028 届 → 准备期 / 暑期实习期 / 秋招期 / 春招补录期）。

## 投递记录

投递记录在 `offerradar.db` 的 `applications` 表，面板「投递记录」页可以改状态（下拉即保存），命令行也可以：

```powershell
offerradar apps                                   # 查看投递记录
offerradar status <job_id> interview --note 一面  # 更新状态
```

状态：`opened` 已打开（待人工提交）、`sent` 已发送、`submitted` 已提交、`written_test` 笔试、`interview` 面试、`offer`、`rejected` 未通过、`withdrawn` 已撤回。除 `error` / `skipped` / `dry-run` 外，都算「已投过」，下次 `apply` 会跳过。

## 每日自动扫描（Windows）

`daily.cmd`：跑一次 `scan --fresh`，再导出 60 天内的截止提醒到 `deadlines.ics`，输出追加到 `logs\daily-YYYYMMDD.log`。

`start-panel.cmd`：双击启动面板并自动打开浏览器（等价于 `offerradar web --open`）。

注册每天 08:00 的计划任务（普通用户权限即可）：

```powershell
schtasks /Create /F /SC DAILY /ST 08:00 /TN "offerradar-daily-scan" /TR "D:\工作区\offerradar\daily.cmd"
```

取消：`schtasks /Delete /TN "offerradar-daily-scan" /F`。

## 画像字段（profile.json）

| 字段 | 说明 |
|---|---|
| `name` / `school` / `major` / `degree` / `grad_year` | 用于匹配学历、届次，以及生成求职信 |
| `cities` | 期望城市（并集） |
| `types` | `intern` 实习 / `campus` 校招 / `social` 社招 |
| `skills` | 技能词，用于标题/职类匹配 |
| `search_keywords` | 传给 jobradar `--title-any` 的检索词，补足通用池漏掉的相关岗位 |
| `avoid_keywords` | 标题命中则扣分（如销售、房产、保险） |
| `min_score` | 默认最低分（列表 / 提醒 / 投递） |
| `remind_days` | 默认提前提醒天数 |
| `resume` | 简历文件路径（邮件渠道作为附件） |
| `email` / `phone` | 求职信与表单填写用 |
| `note` | 追加到求职信里的一段话（可选） |

## 匹配打分

| 项 | 分值 |
|---|---|
| 城市命中 | +25（不在偏好 −10） |
| 类型符合 | +5 |
| 学历符合 | +5（要求高于你 −15） |
| 届次命中 | +5（不符 −15；未标注只记待核实） |
| 技能命中（标题/职类/公司名） | 每项 +25，最高 +50 |
| 技能命中（仅 JD 正文） | 每项 +5，最高 +10 |
| 一个技能都没命中 | −20 |
| 命中排除词 | −40 |
| 截止 ≤3 天 / ≤7 天 / 其它 | +10 / +5 / +2；已截止 −30 |
| 48 小时内新收录 | +3 |

总分限制在 0–100。每条结果都会附 `reasons`（为什么推给你）和 `gaps`（哪些条件还没核实，例如届次未标注、截止日未标注）。

## 批量投递

默认 **预演（dry-run）**，加 `--yes` 才真正执行；已投过的岗位会被 `applications` 表跳过，并受 `daily_limit`、`sleep_seconds` 限制。

| 渠道 | 行为 |
|---|---|
| `browser` | 逐个用默认浏览器打开岗位链接，记录 `opened`；最终提交由你人工完成 |
| `email` | 用 `config.json` 的 SMTP 发送求职信 + 简历附件，记录 `sent`；要求岗位有邮箱或 `smtp.to` |
| `playwright` | 按 `apply.adapters.<source_id>` 的选择器自动填表；`auto_submit=true` 时自动提交，否则停留等待人工确认 |

Playwright 适配器示例（写在 `config.json` 的 `apply.adapters` 里）：

```json
{
  "some-source-id": {
    "fields": {"name": "#name", "email": "#email", "cover_letter": "textarea#cover"},
    "resume_input": "input[type=file]",
    "submit": "button[type=submit]",
    "auto_submit": false,
    "review_ms": 30000
  }
}
```

说明：`browser` 与 `email` 是开箱即用的；`playwright` 需要 `pip install playwright && playwright install chromium`，并且每个招聘来源都要自己配选择器，否则会跳过并记录原因。

## 命令

| 命令 | 作用 |
|---|---|
| `offerradar init` | 生成默认 `profile.json` / `config.json` |
| `offerradar scan [--fresh] [--limit N]` | 调用 jobradar 搜索（通用池 + 技能关键词）并打分入库；有 JD 原文库时一并匹配 JD |
| `offerradar list [--min-score N] [--days N] [--json] [--csv FILE]` | 列出已扫描岗位，可导出 CSV |
| `offerradar show <id>` | 岗位详情 + 匹配理由 + 求职信草稿 |
| `offerradar remind [--days N] [--ics FILE] [--email]` | 截止提醒、ICS 导出、邮件摘要 |
| `offerradar apply --top N / --ids ... --channel ... [--yes]` | 批量投递（默认预演） |
| `offerradar apps [--json]` | 查看投递记录 |
| `offerradar status <id> <status> [--note ...]` | 手动更新投递状态 |
| `offerradar web [--port 8765] [--open]` | 本地 Web 面板：岗位列表、理由、待核实、投递记录 |

## 已知限制

- JD 原文库已可用（2026-12-31 快照，378,276 条 JD）；但技能词是字面匹配，JD 里提到 ≠ 岗位要求；**投递前必须打开原链接核对 JD**。
- 届次、每周到岗天数、实习时长等字段很多岗位没写，统一进「待核实」。
- 数据快照时间见 `scan` 输出（本次为 2026-12-31T00:27:48Z）。
- 批量投递不绕过登录/验证码；`browser` 渠道只负责打开链接，不代替你点最终提交；`opened` 状态只是「已打开」，不代表已提交，投完要自己在投递记录里改成「已提交」。
- 邮件渠道需要在 `config.json` 填 SMTP；仓库与示例里都不含任何密钥。

## 目录

```
offerradar/
  offerradar/            Python 包（cli / matcher / store / apply / reminders / web / majors）
  scripts/fetch_jd_text.py  备用下载 JD 原文库（GitHub API）
  tests/                 单元测试（13 个）
  or.cmd / update-data.cmd / daily.cmd / start-panel.cmd   Windows 便捷脚本
  profile.json           求职画像（本地，含个人信息，不要提交）
  config.json            路径与 SMTP 配置（本地，不要提交）
  data/                  jobradar 数据快照（本地，约 1 GB，含 JD 原文库）
  offerradar.db          本地存储（岗位 + 投递记录）
```

## 许可证

MIT
