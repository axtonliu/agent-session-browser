# agent-session-browser

A zero-dependency **Agent Skill & CLI** to browse, full-text search, inspect, and resume your local AI coding sessions across **Claude Code**, **Codex**, and **Antigravity (AGY)**.

> 如果你电脑上同时在用 **Claude Code + Codex + Antigravity** 多个 AI Agent，这个零依赖小工具让你用一条命令秒搜三端本地会话记录，直接拿到日期、项目、摘要和 `resume` 恢复命令。

---

## Why This Exists

When you work across multiple projects and multiple AI coding agents, it is easy to forget *"Wait—did I discuss that draft in Claude Code, Codex, or Antigravity last week?"*

Instead of letting a heavy model blindly scan hundreds of megabytes of raw JSONL logs (or scrolling through three separate apps), `agent-session-browser` pre-filters locally with `grep -l` and parses only the matched headers into a clean index with one-line resume commands.

## Supported Agents

| Agent | Flag | Local Log Directory | Resume Command |
| --- | --- | --- | --- |
| **Claude Code** | `--agent claude` | `~/.claude/projects/<project>/*.jsonl` | `claude --resume <uuid>` |
| **Codex** | `--agent codex` | `~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl` | `codex resume <uuid>` |
| **Antigravity (AGY)** | `--agent agy` | `~/.gemini/antigravity/brain/<id>/.system_generated/logs/transcript.jsonl` | `agy --resume <uuid>` |

Default is `--agent all` (searches all three at once; missing directories are skipped gracefully).

## Installation

### Claude Code / Codex / Antigravity Skill

```bash
git clone https://github.com/axtonliu/agent-session-browser.git ~/.claude/skills/agent-session-browser
```

*(For Codex or Antigravity, symlink the same folder into `~/.codex/skills/` or your skills directory.)*

Then ask any agent:

```text
/sessions search "oauth"
```

or in plain language:

```text
帮我搜一下上次讨论 OAuth 回调是在哪个会话里？
```

> **Tip**: Run history searches in a fresh session with a fast/cheap model instead of your main coordinator session to save tokens.

### Direct CLI Usage

```bash
python3 scripts/session_utils.py overview
python3 scripts/session_utils.py recent 7                      # Last 7 days across all 3 agents
python3 scripts/session_utils.py list my-app                   # Fuzzy filter by project name
python3 scripts/session_utils.py search "oauth"                # Cross-agent full-text search
python3 scripts/session_utils.py --agent codex recent 3        # Filter to Codex only
python3 scripts/session_utils.py info 11111111                 # Details & exact resume command
python3 scripts/session_utils.py export --format markdown      # Export Markdown (or --format tana)
```

## Example Output

```text
## Search Results for "oauth" (3 matched, showing 3)

1. [claude] **my-web-app** | 2026-11-18 | `11111111`
   - Summary: Fix OAuth callback redirect on staging
   - Match: "...updated the OAuth callback URL validation in middleware..."
   - Resume: `claude --resume 11111111-1111-4000-8000-000000000001`

2. [codex] **api-gateway** | 2026-11-16 | `22222222`
   - Summary: Add PKCE support to CLI login
   - Match: "...switched OAuth flow to PKCE without client secret..."
   - Resume: `codex resume 22222222-2222-4000-8000-000000000002`

3. [antigravity] **Antigravity** | 2026-11-14 | `33333333`
   - Summary: Review OAuth scope changes before launch
   - Match: "...confirmed minimal OAuth scopes for web login..."
   - Resume: `agy --resume 33333333-3333-4000-8000-000000000003`
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Privacy

100% local execution, zero network calls, zero third-party packages.

## License

[MIT](LICENSE) © 2026 [Axton Liu](https://axtonliu.com)
