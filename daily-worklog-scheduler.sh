#!/bin/bash
#=================================================
# 每日工作日志调度器 (09:00)
# 由 launchd 触发 → 收集数据 → Claude 生成 → 保存 Obsidian → 推飞书
#=================================================
set -euo pipefail

export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"

LOG_DIR="$HOME/.claude/scheduler-logs"
mkdir -p "$LOG_DIR"

YESTERDAY=$(date -v-1d +%Y-%m-%d)
TODAY=$(date +%Y-%m-%d)
TIMESTAMP=$(date +%Y%m%d-%H%M%S)
LOG_FILE="$LOG_DIR/worklog-$YESTERDAY-$TIMESTAMP.log"

# 写入日志
exec > "$LOG_FILE" 2>&1

echo "=========================================="
echo "Worklog Scheduler | $TODAY"
echo "=========================================="

# Step 1: 收集数据
echo "[1/3] Collecting Claude Code usage data..."
if python3 "$HOME/.claude/bin/daily-work-report.py" --json > /tmp/claude-scheduler-worklog.json 2>/dev/null; then
    DATA_OK=true
    echo "Data collected OK ($(wc -c < /tmp/claude-scheduler-worklog.json) bytes)"
else
    DATA_OK=false
    python3 "$HOME/.claude/bin/daily-work-report.py" --json 2>&1 || true
fi

# Step 2: 生成工作日志并推送
echo "[2/3] Generating work log via Claude Code..."

OBSIDIAN_DIR="$HOME/Library/Mobile Documents/iCloud~md~obsidian/Documents/强哥的知识库/05-复盘总结/日报"
mkdir -p "$OBSIDIAN_DIR"

# 用 cat + pipe 方式避免 heredoc 转义问题
printf '%s\n' \
  "今天日期: $TODAY" \
  "需要生成报告的日期: $YESTERDAY" \
  "" \
  "## 任务：生成昨天 Claude Code 工作日志并推送到飞书" \
  "" \
  "按以下步骤执行：" \
  "" \
  "### 1. 读取数据" \
  "数据文件: /tmp/claude-scheduler-worklog.json" \
  "用 Read 工具读取该文件" \
  "" \
  "### 2. 生成工作日志" \
  "基于数据写工作日志，格式要求：" \
  "- 标题：# $YESTERDAY Claude Code 复盘总结日报" \
  "- 概况表格（日期、会话数、消息数等）" \
  "- 工作内容（按会话归纳主题，不要逐条罗列）" \
  "- 经验与教训（反思沉淀）" \
  "- 末尾注明"由 Claude Code 定时任务自动生成"" \
  "" \
  "### 3. 保存到 Obsidian" \
  "路径: $OBSIDIAN_DIR/${YESTERDAY}-ClaudeCode复盘总结日报.md" \
  "" \
  "### 4. 推送到飞书" \
  "运行: cat \"$OBSIDIAN_DIR/${YESTERDAY}-ClaudeCode复盘总结日报.md\" | python3 \"$HOME/.claude/bin/feishu_push.py\" \"📋 Claude Code 工作日志 $YESTERDAY\" -" \
  "" \
  "### 5. 完成确认" \
  "全部完成后输出: ✅ $YESTERDAY 工作日志已生成" \
  "" \
  "注意：中文撰写，技术词用英文，有洞察而非流水账" |
claude --print --dangerously-skip-permissions \
  --model claude-sonnet-4-5 --no-session-persistence --max-budget-usd 0.3

echo "[3/3] Scheduler completed"

# 写完成标记
mkdir -p "$HOME/.claude/scheduler-status"
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$HOME/.claude/scheduler-status/worklog-$YESTERDAY.done"

echo "=========================================="
