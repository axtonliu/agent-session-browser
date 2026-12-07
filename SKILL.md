---
name: agent-session-browser
description: |
  Unified local session browser & full-text search across Claude Code, Codex, and Antigravity (AGY).
  Triggers on /sessions, search sessions, find past conversation across agents, 搜索会话, 会话列表.
metadata:
  version: 3.0.0
---

# Agent Session Browser — 三端 AI 会话浏览器

Browse, full-text search, inspect, and resume your local sessions across **Claude Code**, **Codex**, and **Antigravity (AGY)** from a single zero-dependency Python script.

## Supported Local Log Roots

| Agent | `--agent` | Local Log Location | Resume Command |
| --- | --- | --- | --- |
| **Claude Code** | `claude` | `~/.claude/projects/<project>/*.jsonl` | `claude --resume <id>` |
| **Codex** | `codex` | `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl` | `codex resume <id>` |
| **Antigravity** | `antigravity` / `agy` | `~/.gemini/antigravity/brain/<id>/.system_generated/logs/transcript.jsonl` | `agy --resume <id>` |

## Quick Commands

Run `scripts/session_utils.py` from this skill directory (`--agent all` by default):

```bash
python3 scripts/session_utils.py overview                          # Overview across all three agents
python3 scripts/session_utils.py recent 7                          # Active sessions in the last 7 days
python3 scripts/session_utils.py list [project]                    # List sessions (optional fuzzy project filter)
python3 scripts/session_utils.py search "<keyword>"                # Fast full-text search across all three agents
python3 scripts/session_utils.py --agent codex search "<keyword>"  # Restrict to one agent
python3 scripts/session_utils.py info <id-prefix>                  # Full details, user prompts & resume command
python3 scripts/session_utils.py export --format markdown          # Export Markdown (or --format tana)
```

## Trigger Mapping

| User Request | Action |
| --- | --- |
| `/sessions` or "list my sessions" | Run `overview` |
| `/sessions recent [days]` | Run `recent [days]` |
| `/sessions list [project]` | Run `list [project]` |
| `/sessions search <keyword>` or "which session discussed X?" | Run `search "<keyword>"` |
| `/sessions info <id-prefix>` or `/sessions resume <id-prefix>` | Run `info <id-prefix>` and present the exact resume command |
| `/sessions export [--format markdown\|tana]` | Run `export --format <fmt>` |

## Usage Tip (Saving Tokens)

Open a fresh session with a lightweight/cheaper model when searching history across projects rather than running session searches inside a heavy coordinator/main session.

## Notes

- **Zero dependencies**: Pure Python 3.10+ standard library; runs 100% locally.
- **Privacy**: Local session transcripts may contain private data; review matched snippets before sharing.
