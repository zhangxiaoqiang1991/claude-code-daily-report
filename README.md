# Claude Code 工作日志自动化

自动提取 Claude Code 对话记录，生成结构化工作日报。

## 为什么需要这个

Claude Code 每天产生大量对话，但：
- 你不知道「今天到底聊了什么」
- 重要结论散落在各个 session 里，想找找不到
- 面试复盘的关键洞察，第二天就忘了

这个系统把你所有的 Claude Code 对话提取成一份**每日工作日志**——做了哪些、解决了什么问题、经验教训、待办事项。

## 工作原理

```
~/.claude/projects/*/<sessionId>.jsonl    ← Claude Code 对话原始数据
                ↓
        daily-work-report.py               ← 这个脚本
                ↓
        结构化日报 (JSON / 人类可读)        ← 输出
                ↓
    ┌───────┴────────┐
    ↓                 ↓
Obsidian 日报目录   飞书消息推送
```

## 数据源

脚本自动扫描三个数据源，按优先级合并：

| 优先级 | 数据源 | 说明 |
|-------|--------|------|
| 1 | `~/.claude/projects/*/<id>.jsonl` | 完整对话（含用户提问 + Claude 回复） |
| 2 | `~/.claude/history.jsonl` | 旧版全局历史（fallback） |
| 3 | `~/.claude/file-history/<id>/` | Claude 实际输出的文件内容 |

**智能时间归属：** 凌晨 00:00-04:59 的工作归入前一天。

## 快速开始

### 1. 运行日报

```bash
# 生成昨天的日报（人类可读）
python3 daily-work-report.py

# 生成指定日期的日报
python3 daily-work-report.py --date 2026-05-01

# JSON 输出（供其他程序消费）
python3 daily-work-report.py --json
```

### 2. 每天自动推送

#### 方式 A：Claude Code 定时任务

在 Claude Code 中配置定时任务：
```
每天 9:00 执行：python3 ~/path/to/daily-work-report.py --json > /tmp/daily.json
```

#### 方式 B：macOS launchd 定时任务

复制 `daily-worklog-scheduler.sh` 到你的本地脚本目录，然后：

```bash
cp com.andy.claude.worklog.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.andy.claude.worklog.plist
```

### 3. 集成飞书推送（可选）

```bash
# 配置环境变量
export FEISHU_APP_ID="cli_xxx"
export FEISHU_APP_SECRET="xxx"
export FEISHU_OPEN_ID="ou_xxx"

# 生成日报并推送到飞书
python3 daily-work-report.py --json | python3 -c "
import json, sys, subprocess
content = json.dumps(json.load(sys.stdin), ensure_ascii=False, indent=2)
subprocess.run(['python3', 'feishu_push.py', 'Claude Code 日报', content])
"
```

## 输出示例

```
# 2026-05-12 Claude Code 复盘总结日报

## 概况
| 指标 | 数值 |
|------|------|
| 日期 | 2026-05-12 |
| 会话数 | 9 |
| 消息数 | 79 |
| 时间跨度 | 10:32 - 21:02 |

## 工作内容

### 1. 赛力斯面试全流程（核心主线，耗时 ~50%）
...
```

## 文件说明

```
.
├── daily-work-report.py         # 主脚本：提取对话生成日报
├── feishu_push.py               # 飞书消息推送
├── daily-worklog-scheduler.sh   # launchd 定时任务配置
└── README.md
```

## 注意事项

1. **只能提取 Claude Code 对话** — 面试、浏览器、其他应用的活动不在覆盖范围内。建议搭配 Screenpipe 等全时段录屏工具互补。
2. **JSONL 文件可能会很大** — 长时间会话的 JSONL 文件可能达数 MB。脚本有大小保护。
3. **隐私** — 所有数据在本地处理，不上传任何内容。

## 许可

MIT
