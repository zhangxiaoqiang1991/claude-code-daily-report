#!/usr/bin/env python3
"""
Claude Code 工作日志数据提取脚本 v2

数据源（按优先级）：
  1. ~/.claude/projects/*/<sessionId>.jsonl  —— 完整对话（含用户提问 + Claude 回复）
  2. ~/.claude/history.jsonl                  —— 旧版全局历史（fallback）
  3. ~/.claude/file-history/<sessionId>/      —— Claude 实际输出的文件内容
  4. ~/.claude/stats-cache.json               —— 聚合统计

凌晨 00:00-04:59 的工作归属于前一天。

用法:
  python3 daily-work-report.py               # 人类可读输出
  python3 daily-work-report.py --json        # JSON 输出（供 Claude 消费）
  python3 daily-work-report.py --date 2026-05-04
"""

import json
import os
import re
import sys
import glob
from datetime import datetime, timedelta, timezone
from collections import defaultdict

CST = timezone(timedelta(hours=8))
HOME = os.path.expanduser("~")
PROJECTS_DIR = os.path.join(HOME, ".claude", "projects")
HISTORY_FILE = os.path.join(HOME, ".claude", "history.jsonl")
STATS_CACHE = os.path.join(HOME, ".claude", "stats-cache.json")
FILE_HISTORY_DIR = os.path.join(HOME, ".claude", "file-history")


# ── 时间工具 ──────────────────────────────────────────────────────

def parse_iso(ts: str):
    """ISO 时间戳 -> datetime"""
    try:
        ts = ts.replace("Z", "+00:00")
        return datetime.fromisoformat(ts).astimezone(CST)
    except (ValueError, TypeError):
        return None


def parse_ms(ts: int):
    """毫秒时间戳 -> datetime"""
    try:
        return datetime.fromtimestamp(ts / 1000, tz=CST)
    except (ValueError, TypeError, OSError):
        return None


def logical_date(dt):
    """凌晨 00:00-04:59 归属于前一天"""
    if dt.hour < 5:
        return (dt - timedelta(days=1)).date()
    return dt.date()


# ── 数据加载 ──────────────────────────────────────────────────────

def load_history_jsonl():
    """加载旧版全局 history.jsonl"""
    entries = []
    if not os.path.exists(HISTORY_FILE):
        return entries
    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            e = json.loads(line)
            ts = e.get("timestamp", 0)
            if ts:
                dt = parse_ms(ts)
                if dt:
                    e["_dt"] = dt
                    e["_date"] = logical_date(dt)
                    entries.append(e)
    return entries


def load_project_sessions():
    """
    加载所有项目目录下所有 session 的 JSONL 文件。
    返回: [(session_id, entries_list), ...]
    """
    all_sessions = []
    if not os.path.isdir(PROJECTS_DIR):
        return all_sessions

    for proj_dir in os.listdir(PROJECTS_DIR):
        proj_path = os.path.join(PROJECTS_DIR, proj_dir)
        if not os.path.isdir(proj_path):
            continue
        for fname in os.listdir(proj_path):
            if not fname.endswith(".jsonl"):
                continue
            fpath = os.path.join(proj_path, fname)
            entries = _load_session_jsonl(fpath)
            if entries:
                all_sessions.append((fname.replace(".jsonl", ""), entries))

    return all_sessions


def _load_session_jsonl(filepath):
    """加载单个 session JSONL 文件"""
    entries = []
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                e = json.loads(line)
                ts = e.get("timestamp", "")
                dt = parse_iso(ts) if ts else None
                if dt:
                    e["_dt"] = dt
                    e["_date"] = logical_date(dt)
                entries.append(e)
    except (OSError, json.JSONDecodeError):
        return []
    return entries


def load_stats():
    if not os.path.exists(STATS_CACHE):
        return {}
    try:
        with open(STATS_CACHE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def load_file_history(session_id: str) -> list:
    """读取 file-history 中某个 session 的 Claude 输出文件"""
    sess_dir = os.path.join(FILE_HISTORY_DIR, session_id)
    if not os.path.isdir(sess_dir):
        return []

    outputs = []
    for fpath in sorted(glob.glob(os.path.join(sess_dir, "*"))):
        if not os.path.isfile(fpath):
            continue
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                content = f.read(3000)
        except (OSError, UnicodeDecodeError):
            continue

        size = os.path.getsize(fpath)
        title = ""
        for line in content.split("\n"):
            m = re.match(r"^#{1,3}\s+(.*)", line.strip())
            if m:
                title = m.group(1)
                break
        if not title:
            for line in content.split("\n"):
                line = line.strip()
                if line and not line.startswith("<!") and len(line) > 5:
                    title = line[:80]
                    break

        lines = content.split("\n")
        body_start = 0
        for i, line in enumerate(lines):
            if line.strip() and not line.strip().startswith("#"):
                body_start = i
                break
        body = "\n".join(lines[body_start:body_start + 20]).strip()[:500]

        outputs.append({
            "title": title or "(无标题)",
            "size": size,
            "preview": body or content.strip()[:200],
        })

    return outputs


# ── 消息分类 ──────────────────────────────────────────────────────

def classify_text(text: str):
    """给用户消息打标签"""
    t = text.strip()
    if not t or t == "/status":
        return "system"
    if t.startswith("/"):
        return "skill"
    if t.startswith("[Pasted text"):
        return "pasted"
    if t.startswith(("npx ", "npm ", "pip ", "git ", "cd ", "ls ", "mkdir ",
                      "cp ", "mv ", "rm ", "touch ", "curl ", "wget ",
                      "brew ", "which ", "cat ", "echo ", "source ",
                      "export ", "chmod ")):
        return "shell"
    if t.startswith(("http://", "https://")):
        return "link"
    return "talk"


def extract_user_content(user_entry: dict) -> str:
    """从 user entry 提取文本内容"""
    msg = user_entry.get("message", {})
    content = msg.get("content", "")
    if isinstance(content, list):
        texts = [p.get("text", "") for p in content if p.get("type") == "text"]
        return " ".join(texts)
    return str(content) if content else ""


def extract_assistant_text(entry: dict) -> str:
    """从 assistant entry 提取 Claude 的文本回复（不含 thinking）"""
    msg = entry.get("message", {})
    content = msg.get("content", "")
    if isinstance(content, list):
        parts = []
        for block in content:
            if block.get("type") == "text":
                parts.append(block.get("text", ""))
            elif block.get("type") == "tool_use":
                parts.append(f"[工具调用: {block.get('name', '?')}]")
        return " ".join(parts)
    return str(content)[:500] if content else ""


# ── Session 构建 ──────────────────────────────────────────────────

def build_session(sid: str, entries: list) -> dict:
    """
    从 session 的所有 entry 中提取结构化摘要：
    - 用户消息（type=user） -> 消息列表
    - Claude 回复（type=assistant） -> 关键输出摘要
    - Skills 使用
    """
    entries.sort(key=lambda e: e.get("_dt", datetime.min.replace(tzinfo=CST)))

    user_entries = [e for e in entries if e.get("type") == "user"]
    asst_entries = [e for e in entries if e.get("type") == "assistant"]
    title_entries = [e for e in entries if e.get("type") == "custom-title"]

    # 提取 session 标题
    session_title = ""
    if title_entries:
        t = title_entries[-1].get("title", "")
        if t:
            session_title = t[:100]

    # 提取用户消息
    msgs = []
    skills = set()
    for e in user_entries:
        text = extract_user_content(e)
        if not text:
            continue
        # 过滤系统消息（local-command, command-name 等 XML 标签）
        if text.strip().startswith("<") and any(
            tag in text for tag in ["<local-command", "<command-name>", "<command-message>"]
        ):
            continue
        t = e["_dt"].strftime("%H:%M") if e.get("_dt") else "??:??"
        kind = classify_text(text)
        if kind == "skill":
            m = re.match(r"^(/[a-zA-Z0-9_\-.]+)", text)
            if m:
                skills.add(m.group(1))
        msgs.append({"time": t, "type": kind, "text": text[:600]})

    # 提取 Claude 回复摘要（取最后 3 条作为交付结果）
    claude_outputs = []
    for e in asst_entries[-3:]:
        text = extract_assistant_text(e)
        t = e["_dt"].strftime("%H:%M") if e.get("_dt") else ""
        if text:
            claude_outputs.append({"time": t, "text": text[:400]})

    # file-history 产出
    fh_outputs = load_file_history(sid)

    time_range = (
        msgs[0]["time"] if msgs else
        (asst_entries[0]["_dt"].strftime("%H:%M") if asst_entries and asst_entries[0].get("_dt") else None),
        msgs[-1]["time"] if msgs else
        (asst_entries[-1]["_dt"].strftime("%H:%M") if asst_entries and asst_entries[-1].get("_dt") else None),
    )

    return {
        "session_id": sid[:12],
        "title": session_title,
        "n_msgs": len(msgs),
        "time_start": time_range[0],
        "time_end": time_range[1],
        "skills": sorted(skills),
        "has_code": any(m["type"] == "pasted" for m in msgs),
        "has_shell": any(m["type"] == "shell" for m in msgs),
        "messages": msgs,
        "claude_replies": claude_outputs,
        "outputs": fh_outputs,
    }


# ── 主逻辑 ────────────────────────────────────────────────────────

def generate(target_date=None):
    if target_date is None:
        now = datetime.now(tz=CST)
        target_date = (now - timedelta(days=1)).date()
    elif isinstance(target_date, str):
        target_date = datetime.strptime(target_date, "%Y-%m-%d").date()

    date_str = str(target_date)

    # 收集当天所有 session 的 entry
    all_session_entries = {}  # session_id -> [entries]

    # 来源 1: 项目级 session 文件（主要来源）
    for sid, entries in load_project_sessions():
        day_entries = [e for e in entries if e.get("_date") == target_date]
        if day_entries:
            if sid in all_session_entries:
                all_session_entries[sid].extend(day_entries)
            else:
                all_session_entries[sid] = day_entries

    # 来源 2: 全局 history.jsonl（补充老数据）
    for e in load_history_jsonl():
        if e.get("_date") == target_date:
            sid = e.get("sessionId", "unknown")
            if sid not in all_session_entries:
                # 只对 history.jsonl 独有的 session 构建（避免重复）
                e["type"] = "user"
                e["message"] = {"content": e.get("display", "")}
                all_session_entries[sid] = [e]
            else:
                # session 已在项目文件中，用 history 补充可能遗漏的用户消息
                display = e.get("display", "")
                already = any(
                    extract_user_content(ue) == display
                    for ue in all_session_entries[sid]
                    if ue.get("type") == "user"
                )
                if not already:
                    e["type"] = "user"
                    e["message"] = {"content": display}
                    all_session_entries[sid].append(e)

    if not all_session_entries:
        return {"date": date_str, "has_data": False}

    # 构建 session 摘要
    sessions = [
        build_session(sid, entries)
        for sid, entries in all_session_entries.items()
    ]
    sessions.sort(key=lambda s: s["time_start"] or "00:00")

    # 聚合统计
    stats = load_stats()
    day_stats = {}
    token_stats = {}
    if "dailyActivity" in stats:
        for d in stats["dailyActivity"]:
            if d["date"] == date_str:
                day_stats = d
                break
    if "dailyModelTokens" in stats:
        for d in stats["dailyModelTokens"]:
            if d["date"] == date_str:
                token_stats = d.get("tokensByModel", {})
                break

    total_msgs = sum(s["n_msgs"] for s in sessions)
    total_outputs = sum(len(s["outputs"]) for s in sessions)
    all_skills = sorted({sk for s in sessions for sk in s["skills"]})

    return {
        "date": date_str,
        "has_data": True,
        "range": {
            "start": min(s["time_start"] for s in sessions if s["time_start"]) or "?",
            "end": max(s["time_end"] for s in sessions if s["time_end"]) or "?",
        },
        "total_msgs": total_msgs,
        "n_sessions": len(sessions),
        "total_outputs": total_outputs,
        "stats": {
            "msg_count": day_stats.get("messageCount", total_msgs),
            "session_count": day_stats.get("sessionCount", len(sessions)),
            "tool_calls": day_stats.get("toolCallCount", 0),
        },
        "token_usage": token_stats,
        "all_skills": all_skills,
        "sessions": sessions,
    }


# ── CLI 输出 ──────────────────────────────────────────────────────

def fmt_human(r: dict):
    if not r["has_data"]:
        print(f"📭 {r['date']} 没有 Claude Code 活动记录")
        return
    print(f"# {r['date']} Claude Code 工作日志\n")
    print(f"⏰ 时段: {r['range']['start']} — {r['range']['end']}")
    print(f"💬 消息: {r['total_msgs']}  |  🔄 会话: {r['n_sessions']}"
          f"  |  📄 产出文件: {r.get('total_outputs', 0)}")
    if r["token_usage"]:
        print(f"📊 Token:")
        for m, v in r["token_usage"].items():
            print(f"    {m}: {v:,}")
    if r["all_skills"]:
        print(f"🔧 技能: {'  '.join(r['all_skills'])}\n")

    for i, s in enumerate(r["sessions"], 1):
        title = f" — {s['title']}" if s.get("title") else ""
        print(f"## 会话 {i}{title}")
        print(f"   {s['time_start']}-{s['time_end']}  ({s['n_msgs']} 条)")
        if s["skills"]:
            print(f"   技能: {' '.join(s['skills'])}")

        for m in s["messages"][:20]:
            icon = {"skill": "  ⚡", "talk": "  💬", "pasted": "  📎",
                    "shell": "  💻", "link": "  🔗", "system": ""}.get(m["type"], "  •")
            txt = m["text"][:140]
            print(f"{icon} [{m['time']}] {txt}")
        if len(s["messages"]) > 20:
            print(f"   … 还有 {len(s['messages']) - 20} 条")

        if s.get("outputs"):
            print(f"\n   📄 输出文件:")
            for o in s["outputs"]:
                preview = o.get("preview", "")[:100].replace("\n", " ")
                print(f"      📝 {o['title']} ({o['size']:,}B)")
                if preview:
                    print(f"         {preview}...")
        if s.get("claude_replies"):
            print(f"\n   🤖 Claude 关键回复:")
            for cr in s["claude_replies"][:2]:
                txt = cr["text"][:150].replace("\n", " ")
                print(f"      [{cr['time']}] {txt}...")
        print()


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Claude Code 工作日志提取 v2")
    ap.add_argument("--date", help="目标日期 YYYY-MM-DD（默认昨天）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    report = generate(args.date)

    if args.json:
        json.dump(report, sys.stdout, ensure_ascii=False, indent=2, default=str)
        print()
    else:
        fmt_human(report)


if __name__ == "__main__":
    main()
