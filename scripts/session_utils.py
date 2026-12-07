#!/usr/bin/env python3
"""Agent Session Browser — Unified local session browser & full-text search
for Claude Code, Codex, and Antigravity (AGY).

Zero third-party dependencies (Python 3.10+ standard library).
Directly scans local .jsonl session logs without relying on stale index files.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

CLAUDE_PROJECTS_DIR = Path.home() / ".claude" / "projects"
CODEX_SESSIONS_DIR = Path.home() / ".codex" / "sessions"
AGY_BRAIN_DIR = Path.home() / ".gemini" / "antigravity" / "brain"

AGENT_LABELS = {
    "claude": "Claude Code",
    "codex": "Codex",
    "antigravity": "Antigravity",
}


def normalize_agent(value: str | None) -> str:
    v = (value or "all").strip().lower()
    if v == "agy":
        return "antigravity"
    if v in ("all", "claude", "codex", "antigravity"):
        return v
    raise ValueError(f"Unsupported agent: {value}")


def _home_dir_prefix() -> str:
    """Construct Claude Code's encoded home directory prefix (e.g. '-Users-alice-' or '-home-alice-')."""
    parts = [p for p in Path.home().parts if p not in ("/", "\\")]
    return ("-" + "-".join(parts) + "-") if parts else ""


def parse_claude_project_path(dir_name: str) -> str:
    prefix = _home_dir_prefix()
    if prefix and dir_name.startswith(prefix):
        path = dir_name[len(prefix):].replace("-", "/")
    else:
        path = dir_name.replace("-", "/")
    path = re.sub(r"/+", "/", path)
    return path.strip("/") or "Root"


def short_project_name(project_path: str) -> str:
    if not project_path:
        return "General"
    parts = [p for p in project_path.replace("\\", "/").rstrip("/").split("/") if p and p != " "]
    return parts[-1] if parts else "General"


def format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes}B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f}KB"
    return f"{size_bytes / (1024 * 1024):.1f}MB"


def clean_preview(text: str, limit: int = 80) -> str:
    one_line = " ".join(text.split())
    if len(one_line) > limit:
        return one_line[: limit - 1] + "…"
    return one_line


def _is_boilerplate_user_text(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return True
    skip_prefixes = (
        "<local-command",
        "<command-name>",
        "[Request interrupted",
        "<environment_context>",
        "<permissions instructions>",
        "<AGENTS.md",
        "# AGENTS.md",
        "The following is a <SYSTEM_MESSAGE>",
    )
    return s.startswith(skip_prefixes)


def _extract_text_blocks(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                txt = item.get("text") or item.get("content") or ""
                if isinstance(txt, str) and txt.strip():
                    parts.append(txt)
        return " ".join(parts)
    if isinstance(content, dict):
        txt = content.get("text") or content.get("content") or ""
        return txt if isinstance(txt, str) else ""
    return ""


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _load_claude_index(project_dir: Path) -> dict[str, dict]:
    index_file = project_dir / "sessions-index.json"
    out: dict[str, dict] = {}
    if not index_file.is_file():
        return out
    try:
        data = json.loads(index_file.read_text(encoding="utf-8"))
        for entry in data.get("entries", []):
            sid = entry.get("sessionId")
            if sid:
                out[sid] = {
                    "customTitle": entry.get("customTitle", ""),
                    "summary": entry.get("summary", ""),
                }
    except Exception:
        pass
    return out


def _parse_claude_session(filepath: Path, project_dir: Path, idx_meta: dict[str, dict], max_lines: int = 40) -> dict | None:
    try:
        stat = filepath.stat()
        sid = filepath.stem
        modified_dt = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
        created_dt = None
        first_prompt = ""
        git_branch = ""
        cwd = ""

        with filepath.open("r", encoding="utf-8", errors="ignore") as f:
            for i, line in enumerate(f):
                if i >= max_lines:
                    break
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                if created_dt is None:
                    created_dt = _parse_iso_dt(obj.get("timestamp"))
                if not git_branch and isinstance(obj.get("gitBranch"), str):
                    git_branch = obj["gitBranch"]
                if not cwd and isinstance(obj.get("cwd"), str):
                    cwd = obj["cwd"]
                if not first_prompt and obj.get("type") == "user":
                    msg = obj.get("message")
                    raw = _extract_text_blocks(msg.get("content") if isinstance(msg, dict) else msg)
                    if not _is_boilerplate_user_text(raw):
                        first_prompt = clean_preview(raw, 100)

        meta = idx_meta.get(sid, {})
        title = meta.get("customTitle") or meta.get("summary") or first_prompt or "(no prompt)"
        project_path = cwd or parse_claude_project_path(project_dir.name)
        return {
            "agent": "claude",
            "session_id": sid,
            "session_id_short": sid[:8],
            "project": project_path,
            "project_short": short_project_name(project_path),
            "cwd": cwd,
            "git_branch": git_branch,
            "created": (created_dt or modified_dt).isoformat(),
            "modified": modified_dt.isoformat(),
            "mtime": stat.st_mtime,
            "date": modified_dt.astimezone().strftime("%Y-%m-%d"),
            "datetime_local": modified_dt.astimezone().strftime("%m-%d %H:%M"),
            "size_bytes": stat.st_size,
            "size_display": format_size(stat.st_size),
            "summary": clean_preview(title, 80),
            "file_path": str(filepath),
            "resume_cmd": f"claude --resume {sid}",
        }
    except OSError:
        return None


def _parse_codex_session(filepath: Path, max_lines: int = 50) -> dict | None:
    try:
        stat = filepath.stat()
        modified_dt = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
        created_dt = None
        sid = filepath.stem
        cwd = ""
        git_branch = ""
        first_prompt = ""

        # Fallback UUID extraction from rollout filename
        uuid_match = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", filepath.stem)
        if uuid_match:
            sid = uuid_match.group(1)

        with filepath.open("r", encoding="utf-8", errors="ignore") as f:
            for i, line in enumerate(f):
                if i >= max_lines:
                    break
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                if created_dt is None:
                    created_dt = _parse_iso_dt(obj.get("timestamp"))
                typ = obj.get("type")
                pl = obj.get("payload")
                if not isinstance(pl, dict):
                    continue
                if typ == "session_meta":
                    sid = str(pl.get("id") or pl.get("session_id") or sid)
                    cwd = str(pl.get("cwd") or cwd)
                    git_info = pl.get("git")
                    if isinstance(git_info, dict) and isinstance(git_info.get("branch"), str):
                        git_branch = git_info["branch"]
                elif typ == "turn_context" and not cwd:
                    cwd = str(pl.get("cwd") or "")
                elif not first_prompt:
                    if typ == "event_msg" and pl.get("type") == "user_message":
                        raw = _extract_text_blocks(pl.get("message"))
                        if not _is_boilerplate_user_text(raw):
                            first_prompt = clean_preview(raw, 100)
                    elif typ == "response_item" and pl.get("type") == "message" and pl.get("role") == "user":
                        raw = _extract_text_blocks(pl.get("content"))
                        if not _is_boilerplate_user_text(raw):
                            first_prompt = clean_preview(raw, 100)

        project_path = cwd or "Codex"
        return {
            "agent": "codex",
            "session_id": sid,
            "session_id_short": sid[:8],
            "project": project_path,
            "project_short": short_project_name(project_path),
            "cwd": cwd,
            "git_branch": git_branch,
            "created": (created_dt or modified_dt).isoformat(),
            "modified": modified_dt.isoformat(),
            "mtime": stat.st_mtime,
            "date": modified_dt.astimezone().strftime("%Y-%m-%d"),
            "datetime_local": modified_dt.astimezone().strftime("%m-%d %H:%M"),
            "size_bytes": stat.st_size,
            "size_display": format_size(stat.st_size),
            "summary": clean_preview(first_prompt or "(no prompt)", 80),
            "file_path": str(filepath),
            "resume_cmd": f"codex resume {sid}",
        }
    except OSError:
        return None


def _parse_antigravity_session(filepath: Path, max_lines: int = 35) -> dict | None:
    try:
        stat = filepath.stat()
        modified_dt = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
        # .../<brain>/<conversation-id>/.system_generated/logs/transcript.jsonl
        conv_id = filepath.parents[2].name
        created_dt = None
        first_prompt = ""

        with filepath.open("r", encoding="utf-8", errors="ignore") as f:
            for i, line in enumerate(f):
                if i >= max_lines:
                    break
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                if created_dt is None:
                    created_dt = _parse_iso_dt(obj.get("created_at") or obj.get("timestamp"))
                if not first_prompt and obj.get("type") == "USER_INPUT":
                    raw = _extract_text_blocks(obj.get("content"))
                    if not _is_boilerplate_user_text(raw):
                        first_prompt = clean_preview(raw, 100)

        return {
            "agent": "antigravity",
            "session_id": conv_id,
            "session_id_short": conv_id[:8],
            "project": "Antigravity",
            "project_short": "Antigravity",
            "cwd": "",
            "git_branch": "",
            "created": (created_dt or modified_dt).isoformat(),
            "modified": modified_dt.isoformat(),
            "mtime": stat.st_mtime,
            "date": modified_dt.astimezone().strftime("%Y-%m-%d"),
            "datetime_local": modified_dt.astimezone().strftime("%m-%d %H:%M"),
            "size_bytes": stat.st_size,
            "size_display": format_size(stat.st_size),
            "summary": clean_preview(first_prompt or "(no prompt)", 80),
            "file_path": str(filepath),
            "resume_cmd": f"agy --resume {conv_id}",
        }
    except OSError:
        return None


def discover_session_files(agent: str = "all", min_mtime: float | None = None) -> list[tuple[str, Path, Path | None]]:
    """Return list of (agent_id, jsonl_path, optional_project_dir)."""
    target = normalize_agent(agent)
    out: list[tuple[str, Path, Path | None]] = []

    if target in ("all", "claude") and CLAUDE_PROJECTS_DIR.is_dir():
        for proj_dir in CLAUDE_PROJECTS_DIR.iterdir():
            if not proj_dir.is_dir() or proj_dir.name.startswith("."):
                continue
            for p in proj_dir.glob("*.jsonl"):
                if p.name.startswith("agent-"):
                    continue
                if min_mtime is not None:
                    try:
                        if p.stat().st_mtime < min_mtime:
                            continue
                    except OSError:
                        continue
                out.append(("claude", p, proj_dir))

    if target in ("all", "codex") and CODEX_SESSIONS_DIR.is_dir():
        for p in CODEX_SESSIONS_DIR.rglob("*.jsonl"):
            if min_mtime is not None:
                try:
                    if p.stat().st_mtime < min_mtime:
                        continue
                except OSError:
                    continue
            out.append(("codex", p, None))

    if target in ("all", "antigravity") and AGY_BRAIN_DIR.is_dir():
        for conv_dir in AGY_BRAIN_DIR.iterdir():
            if not conv_dir.is_dir() or conv_dir.name.startswith("."):
                continue
            p = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
            if not p.is_file():
                continue
            if min_mtime is not None:
                try:
                    if p.stat().st_mtime < min_mtime:
                        continue
                except OSError:
                    continue
            out.append(("antigravity", p, None))

    return out


def get_all_sessions(agent: str = "all", min_mtime: float | None = None) -> list[dict]:
    files = discover_session_files(agent=agent, min_mtime=min_mtime)
    claude_idx_cache: dict[Path, dict[str, dict]] = {}
    sessions: list[dict] = []

    for ag, path, proj_dir in files:
        if ag == "claude" and proj_dir is not None:
            if proj_dir not in claude_idx_cache:
                claude_idx_cache[proj_dir] = _load_claude_index(proj_dir)
            item = _parse_claude_session(path, proj_dir, claude_idx_cache[proj_dir])
        elif ag == "codex":
            item = _parse_codex_session(path)
        else:
            item = _parse_antigravity_session(path)
        if item:
            sessions.append(item)

    sessions.sort(key=lambda x: x["mtime"], reverse=True)
    return sessions


def _extract_user_messages(session: dict, limit: int = 5) -> tuple[int, list[str]]:
    path = Path(session["file_path"])
    agent = session["agent"]
    total = 0
    msgs: list[str] = []
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                raw = ""
                if agent == "claude" and obj.get("type") == "user":
                    m = obj.get("message")
                    raw = _extract_text_blocks(m.get("content") if isinstance(m, dict) else m)
                elif agent == "codex":
                    pl = obj.get("payload")
                    if isinstance(pl, dict):
                        if obj.get("type") == "event_msg" and pl.get("type") == "user_message":
                            raw = _extract_text_blocks(pl.get("message"))
                        elif obj.get("type") == "response_item" and pl.get("type") == "message" and pl.get("role") == "user":
                            raw = _extract_text_blocks(pl.get("content"))
                elif agent == "antigravity" and obj.get("type") == "USER_INPUT":
                    raw = _extract_text_blocks(obj.get("content"))
                if raw and not _is_boilerplate_user_text(raw):
                    total += 1
                    if len(msgs) < limit:
                        msgs.append(clean_preview(raw, 120))
    except OSError:
        pass
    return total, msgs


def _grep_matching_paths(files: list[Path], keyword: str) -> list[Path]:
    if not files:
        return []
    matched: list[Path] = []
    # Also support JSON-escaped ASCII fallback for non-ASCII keywords if needed
    chunk_size = 200
    for start in range(0, len(files), chunk_size):
        chunk = [str(p) for p in files[start : start + chunk_size]]
        try:
            proc = subprocess.run(
                ["grep", "-l", "-F", "-i", "--", keyword, *chunk],
                capture_output=True,
                text=True,
                check=False,
            )
            for line in proc.stdout.splitlines():
                if line.strip():
                    matched.append(Path(line.strip()))
        except OSError:
            # Pure-Python fallback if grep is unavailable
            kw = keyword.lower()
            for p_str in chunk:
                p = Path(p_str)
                try:
                    if kw in p.read_text(encoding="utf-8", errors="ignore").lower():
                        matched.append(p)
                except OSError:
                    pass
    return matched


def _find_snippet(filepath: Path, keyword: str) -> str:
    kw = keyword.lower()
    try:
        with filepath.open("r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if kw not in line.lower():
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                text = ""
                if isinstance(obj, dict):
                    if "message" in obj:
                        m = obj["message"]
                        text = _extract_text_blocks(m.get("content") if isinstance(m, dict) else m)
                    elif "payload" in obj and isinstance(obj["payload"], dict):
                        pl = obj["payload"]
                        text = _extract_text_blocks(pl.get("content") or pl.get("message") or "")
                    elif "content" in obj:
                        text = _extract_text_blocks(obj.get("content"))
                if text and kw in text.lower():
                    pos = text.lower().find(kw)
                    lo = max(0, pos - 40)
                    hi = min(len(text), pos + len(keyword) + 70)
                    snippet = clean_preview(text[lo:hi], 120)
                    return ("…" if lo > 0 else "") + snippet + ("…" if hi < len(text) else "")
    except OSError:
        pass
    return ""


def cmd_overview(agent: str) -> None:
    sessions = get_all_sessions(agent=agent)
    by_agent: dict[str, list[dict]] = defaultdict(list)
    by_project: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for s in sessions:
        by_agent[s["agent"]].append(s)
        by_project[(s["agent"], s["project_short"])].append(s)

    total_size = sum(s["size_bytes"] for s in sessions)
    print(f"## Agent Sessions Overview ({len(sessions)} sessions, {format_size(total_size)})\n")
    print("| Agent | Sessions | Size | Last Active |")
    print("| --- | ---: | ---: | --- |")
    for ag in ("claude", "codex", "antigravity"):
        grp = by_agent.get(ag, [])
        if not grp:
            continue
        sz = sum(x["size_bytes"] for x in grp)
        print(f"| {AGENT_LABELS[ag]} | {len(grp)} | {format_size(sz)} | {grp[0]['date']} |")

    print("\n### Top Projects\n")
    print("| Agent | Project | Sessions | Last Active | Size |")
    print("| --- | --- | ---: | --- | ---: |")
    top = sorted(by_project.items(), key=lambda kv: (-len(kv[1]), -kv[1][0]["mtime"]))[:20]
    for (ag, proj), grp in top:
        sz = sum(x["size_bytes"] for x in grp)
        print(f"| `{ag}` | {proj} | {len(grp)} | {grp[0]['date']} | {format_size(sz)} |")


def cmd_list(agent: str, project: str | None, limit: int) -> None:
    sessions = get_all_sessions(agent=agent)
    if project:
        pf = project.lower()
        sessions = [s for s in sessions if pf in s["project"].lower() or pf in s["project_short"].lower()]
    print(f"## Sessions ({len(sessions)} total, showing {min(len(sessions), limit)})\n")
    print("| Time | Agent | Project | ID | Size | Summary |")
    print("| --- | --- | --- | --- | ---: | --- |")
    for s in sessions[:limit]:
        print(
            f"| {s['datetime_local']} | `{s['agent']}` | {s['project_short']} | "
            f"`{s['session_id_short']}` | {s['size_display']} | {s['summary']} |"
        )


def cmd_recent(agent: str, days: int, limit: int) -> None:
    cutoff = (datetime.now(tz=timezone.utc) - timedelta(days=days)).timestamp()
    sessions = get_all_sessions(agent=agent, min_mtime=cutoff)
    print(f"## Recent Sessions (last {days} days: {len(sessions)} found)\n")
    print("| Time | Agent | Project | ID | Size | Summary |")
    print("| --- | --- | --- | --- | ---: | --- |")
    for s in sessions[:limit]:
        print(
            f"| {s['datetime_local']} | `{s['agent']}` | {s['project_short']} | "
            f"`{s['session_id_short']}` | {s['size_display']} | {s['summary']} |"
        )


def cmd_search(agent: str, keyword: str, limit: int) -> None:
    discovered = discover_session_files(agent=agent)
    path_to_meta = {p: (ag, proj_dir) for ag, p, proj_dir in discovered}
    matched_paths = _grep_matching_paths([p for _, p, _ in discovered], keyword)

    claude_idx_cache: dict[Path, dict[str, dict]] = {}
    results: list[dict] = []
    for p in matched_paths:
        ag, proj_dir = path_to_meta[p]
        if ag == "claude" and proj_dir is not None:
            if proj_dir not in claude_idx_cache:
                claude_idx_cache[proj_dir] = _load_claude_index(proj_dir)
            item = _parse_claude_session(p, proj_dir, claude_idx_cache[proj_dir])
        elif ag == "codex":
            item = _parse_codex_session(p)
        else:
            item = _parse_antigravity_session(p)
        if item:
            item["snippet"] = _find_snippet(p, keyword)
            results.append(item)

    results.sort(key=lambda x: x["mtime"], reverse=True)
    print(f'## Search Results for "{keyword}" ({len(results)} matched, showing {min(len(results), limit)})\n')
    for i, s in enumerate(results[:limit], 1):
        print(f"{i}. [{s['agent']}] **{s['project_short']}** | {s['date']} | `{s['session_id_short']}`")
        print(f"   - Summary: {s['summary']}")
        if s.get("snippet"):
            print(f"   - Match: \"{s['snippet']}\"")
        print(f"   - Resume: `{s['resume_cmd']}`\n")


def cmd_info(agent: str, session_prefix: str) -> None:
    sessions = get_all_sessions(agent=agent)
    prefix = session_prefix.lower()
    matches = [s for s in sessions if s["session_id"].lower().startswith(prefix)]
    if not matches:
        print(f"No session found matching prefix: {session_prefix}", file=sys.stderr)
        sys.exit(1)
    s = matches[0]
    msg_count, previews = _extract_user_messages(s, limit=5)

    print(f"## Session Info (`{s['session_id_short']}`)\n")
    print(f"- **Agent**: {AGENT_LABELS[s['agent']]} (`{s['agent']}`)")
    print(f"- **Session ID**: `{s['session_id']}`")
    print(f"- **Project**: `{s['project']}`")
    if s.get("git_branch"):
        print(f"- **Git Branch**: `{s['git_branch']}`")
    print(f"- **Modified**: {s['date']} ({s['size_display']})")
    print(f"- **User Turns**: {msg_count}")
    print(f"- **File**: `{s['file_path']}`")
    if previews:
        print("\n### Recent User Prompts\n")
        for i, msg in enumerate(previews, 1):
            print(f"{i}. \"{msg}\"")
    print("\n### Resume Command\n")
    print("```bash")
    if s.get("cwd"):
        print(f'cd "{s["cwd"]}"')
    print(s["resume_cmd"])
    print("```")


def cmd_export(agent: str, fmt: str) -> None:
    sessions = get_all_sessions(agent=agent)
    by_group: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for s in sessions:
        by_group[(s["agent"], s["project_short"])].append(s)
    ordered = sorted(by_group.items(), key=lambda kv: (-len(kv[1]), -kv[1][0]["mtime"]))
    today = datetime.now().strftime("%Y-%m-%d")

    if fmt == "tana":
        print("%%tana%%")
        print(f"- Agent Session Index ({today})")
        print(f"  - Total: {len(sessions)} sessions across {len(ordered)} groups\n")
        for (ag, proj), grp in ordered:
            print(f"  - [{ag}] {proj} ({len(grp)})")
            for s in grp[:20]:
                print(f"    - [{s['date']}] {s['summary']} ({s['session_id_short']} | {s['size_display']})")
            if len(grp) > 20:
                print(f"    - ...and {len(grp) - 20} earlier sessions")
            print()
        return

    print(f"# Agent Session Index ({today})\n")
    print(f"Total: {len(sessions)} sessions across {len(ordered)} groups\n")
    for (ag, proj), grp in ordered:
        print(f"## [{ag}] {proj} ({len(grp)})\n")
        for s in grp[:20]:
            print(f"- [{s['date']}] **{s['summary']}** (`{s['session_id_short']}`, {s['size_display']})")
        if len(grp) > 20:
            print(f"- ...and {len(grp) - 20} earlier sessions")
        print()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Unified local session browser & search for Claude Code, Codex, and Antigravity."
    )
    parser.add_argument(
        "--agent",
        default="all",
        choices=("all", "claude", "codex", "antigravity", "agy"),
        help="Filter by agent runtime (default: all)",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("overview", help="Show session counts and top projects across agents")

    p_list = sub.add_parser("list", help="List sessions with optional project filter")
    p_list.add_argument("project", nargs="?", help="Fuzzy project name filter")
    p_list.add_argument("--limit", type=int, default=30)

    p_recent = sub.add_parser("recent", help="List sessions active in the last N days")
    p_recent.add_argument("days", nargs="?", type=int, default=7)
    p_recent.add_argument("--limit", type=int, default=30)

    p_search = sub.add_parser("search", help="Full-text search across local session logs")
    p_search.add_argument("keyword", help="Case-insensitive keyword")
    p_search.add_argument("--limit", type=int, default=20)

    p_info = sub.add_parser("info", help="Show details & resume command for a session ID prefix")
    p_info.add_argument("session_id", help="Full UUID or prefix")

    p_export = sub.add_parser("export", help="Export session index (markdown or tana)")
    p_export.add_argument("--format", choices=("markdown", "tana"), default="markdown")
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    agent = normalize_agent(args.agent)
    cmd = args.command or "overview"
    if cmd == "overview":
        cmd_overview(agent)
    elif cmd == "list":
        cmd_list(agent, args.project, args.limit)
    elif cmd == "recent":
        cmd_recent(agent, args.days, args.limit)
    elif cmd == "search":
        cmd_search(agent, args.keyword, args.limit)
    elif cmd == "info":
        cmd_info(agent, args.session_id)
    elif cmd == "export":
        cmd_export(agent, args.format)


if __name__ == "__main__":
    main()
