"""Unit tests and open-source privacy guard for agent-session-browser."""
from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import session_utils  # noqa: E402


class AgentSessionBrowserTest(unittest.TestCase):
    def test_parse_claude_project_path_dynamic_home(self) -> None:
        with mock.patch.object(Path, "home", return_value=Path("/Users/alice")):
            self.assertEqual("projects/my/app", session_utils.parse_claude_project_path("-Users-alice-projects-my-app"))
        with mock.patch.object(Path, "home", return_value=Path("/home/bob")):
            self.assertEqual("work/demo", session_utils.parse_claude_project_path("-home-bob-work-demo"))

    def test_three_agents_unified_discovery_search_info_and_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Claude Code fixture
            claude_dir = root / "claude_projects"
            c_proj = claude_dir / "-Users-alice-work-web-app"
            c_proj.mkdir(parents=True)
            c_sid = "11111111-1111-4000-8000-000000000001"
            (c_proj / f"{c_sid}.jsonl").write_text(
                "\n".join([
                    json.dumps({
                        "type": "user",
                        "timestamp": "2026-11-18T10:00:00Z",
                        "cwd": "/Users/alice/work/web-app",
                        "gitBranch": "main",
                        "message": {"content": "Fix OAuth callback redirect on staging"},
                    }),
                    json.dumps({
                        "type": "assistant",
                        "timestamp": "2026-11-18T10:01:00Z",
                        "message": {"content": [{"type": "text", "text": "Updated OAuth callback validation."}]},
                    }),
                ]) + "\n",
                encoding="utf-8",
            )

            # 2. Codex fixture
            codex_dir = root / "codex_sessions"
            x_day = codex_dir / "2026" / "11" / "19"
            x_day.mkdir(parents=True)
            x_sid = "22222222-2222-4000-8000-000000000002"
            (x_day / f"rollout-2026-11-19T09-00-00-{x_sid}.jsonl").write_text(
                "\n".join([
                    json.dumps({
                        "type": "session_meta",
                        "timestamp": "2026-11-19T09:00:00Z",
                        "payload": {
                            "id": x_sid,
                            "cwd": "/Users/alice/work/api-gateway",
                            "git": {"branch": "feat/pkce"},
                        },
                    }),
                    json.dumps({
                        "type": "response_item",
                        "timestamp": "2026-11-19T09:00:02Z",
                        "payload": {
                            "type": "message",
                            "role": "user",
                            "content": [{"type": "input_text", "text": "<environment_context>skip me</environment_context>"}],
                        },
                    }),
                    json.dumps({
                        "type": "response_item",
                        "timestamp": "2026-11-19T09:00:05Z",
                        "payload": {
                            "type": "message",
                            "role": "user",
                            "content": [{"type": "input_text", "text": "Add PKCE OAuth support to CLI login"}],
                        },
                    }),
                ]) + "\n",
                encoding="utf-8",
            )

            # 3. Antigravity fixture
            agy_dir = root / "agy_brain"
            a_sid = "33333333-3333-4000-8000-000000000003"
            a_log = agy_dir / a_sid / ".system_generated" / "logs" / "transcript.jsonl"
            a_log.parent.mkdir(parents=True)
            a_log.write_text(
                "\n".join([
                    json.dumps({
                        "type": "USER_INPUT",
                        "created_at": "2026-11-20T08:00:00Z",
                        "content": "Review OAuth scope changes before launch",
                    }),
                ]) + "\n",
                encoding="utf-8",
            )

            with mock.patch.object(session_utils, "CLAUDE_PROJECTS_DIR", claude_dir), \
                 mock.patch.object(session_utils, "CODEX_SESSIONS_DIR", codex_dir), \
                 mock.patch.object(session_utils, "AGY_BRAIN_DIR", agy_dir), \
                 mock.patch.object(Path, "home", return_value=Path("/Users/alice")):

                all_sessions = session_utils.get_all_sessions("all")
                self.assertEqual(3, len(all_sessions))
                by_agent = {s["agent"]: s for s in all_sessions}
                self.assertEqual({"claude", "codex", "antigravity"}, set(by_agent.keys()))
                self.assertEqual("Fix OAuth callback redirect on staging", by_agent["claude"]["summary"])
                self.assertEqual("Add PKCE OAuth support to CLI login", by_agent["codex"]["summary"])
                self.assertEqual("feat/pkce", by_agent["codex"]["git_branch"])
                self.assertEqual("Review OAuth scope changes before launch", by_agent["antigravity"]["summary"])

                # Filter by agent alias 'agy'
                agy_only = session_utils.get_all_sessions("agy")
                self.assertEqual(1, len(agy_only))
                self.assertEqual(a_sid, agy_only[0]["session_id"])

                # Cross-agent full-text search
                buf = io.StringIO()
                with redirect_stdout(buf):
                    session_utils.cmd_search("all", "OAuth", limit=10)
                search_out = buf.getvalue()
                self.assertIn(f"claude --resume {c_sid}", search_out)
                self.assertIn(f"codex resume {x_sid}", search_out)
                self.assertIn(f"agy --resume {a_sid}", search_out)

                # Info command prefix resolution
                for prefix, expected_cmd in [
                    ("11111111", f"claude --resume {c_sid}"),
                    ("22222222", f"codex resume {x_sid}"),
                    ("33333333", f"agy --resume {a_sid}"),
                ]:
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        session_utils.cmd_info("all", prefix)
                    self.assertIn(expected_cmd, buf.getvalue())

                # Markdown export
                buf = io.StringIO()
                with redirect_stdout(buf):
                    session_utils.cmd_export("all", "markdown")
                md_out = buf.getvalue()
                self.assertIn("# Agent Session Index", md_out)
                self.assertIn("[claude]", md_out)
                self.assertIn("[codex]", md_out)
                self.assertIn("[antigravity]", md_out)

    def test_no_real_local_paths_in_repo(self) -> None:
        allowed_mock_users = {"alice", "bob"}
        real_home = Path.home()
        real_home_str = str(real_home)
        real_home_encoded = session_utils._home_dir_prefix()
        real_user = real_home.name

        extra_tokens = [
            t.strip()
            for t in os.environ.get("PRIVATE_GUARD_TOKENS", "").split(",")
            if t.strip()
        ]
        slash_path_re = re.compile(r"(?:/Users/|/home/)([A-Za-z0-9._-]+)")
        encoded_path_re = re.compile(r"(?:-Users-|-home-)([A-Za-z0-9._]+)")

        for path in REPO_ROOT.rglob("*"):
            if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
                continue
            content = path.read_text(encoding="utf-8", errors="ignore")
            if real_user not in allowed_mock_users:
                self.assertNotIn(real_home_str, content, f"Local home path leaked in {path}")
                if real_home_encoded:
                    self.assertNotIn(real_home_encoded, content, f"Encoded home path leaked in {path}")
            for pattern in (slash_path_re, encoded_path_re):
                for match in pattern.finditer(content):
                    user = match.group(1)
                    self.assertIn(
                        user,
                        allowed_mock_users,
                        f"Unexpected non-mock home path user {user!r} in {path}",
                    )
            for token in extra_tokens:
                self.assertNotIn(token, content, f"Guard token {token!r} leaked in {path}")


if __name__ == "__main__":
    unittest.main()
