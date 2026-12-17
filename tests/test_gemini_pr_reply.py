import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "gemini_pr_reply.py"
spec = importlib.util.spec_from_file_location("gemini_pr_reply", SCRIPT_PATH)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


def make_event(
    *,
    action="created",
    repo="Victoria-520/Copatrol",
    pr_number=6,
    is_pr=True,
    comment_id=1001,
    login="Victoria-520",
    user_type="User",
    body="@gemini 接入测试",
    created_at="2026-12-17T06:00:00Z",
):
    issue = {
        "number": pr_number,
        "title": "讨论｜CoPatrol 实时协作（不合并）",
        "body": "草稿 PR 用于实时协作讨论。",
    }
    if is_pr:
        issue["pull_request"] = {"url": f"https://api.github.com/repos/{repo}/pulls/{pr_number}"}
    return {
        "action": action,
        "repository": {"full_name": repo},
        "issue": issue,
        "comment": {
            "id": comment_id,
            "body": body,
            "created_at": created_at,
            "user": {"login": login, "type": user_type},
        },
    }


class TestGeminiPrReply(unittest.TestCase):
    ALLOWED = ["Victoria-520", "KeNeng-07", "dagojjj"]

    def test_valid_pr_mention_matches(self):
        ev = make_event(body="@gemini 接入测试")
        ok, reason = mod.evaluate_event(ev, "Victoria-520/Copatrol", 6, self.ALLOWED)
        self.assertTrue(ok, reason)

    def test_case_insensitive_mention_and_author(self):
        ev = make_event(login="dagoJJJ", body="你好 @Gemini 请看下")
        ok, reason = mod.evaluate_event(ev, "victoria-520/copatrol", 6, self.ALLOWED)
        self.assertTrue(ok, reason)

    def test_rejects_unmentioned_comment(self):
        ev = make_event(body="这是一条未点名的普通讨论评论")
        ok, reason = mod.evaluate_event(ev, "Victoria-520/Copatrol", 6, self.ALLOWED)
        self.assertFalse(ok)
        self.assertIn("@gemini", reason)

    def test_rejects_email_and_prefix_false_positive(self):
        for bad_body in ["联系 test@gemini.com", "看看 @gemini-bot 怎么样", "> @gemini 之前说过的话\n普通回复"]:
            ev = make_event(body=bad_body)
            ok, _ = mod.evaluate_event(ev, "Victoria-520/Copatrol", 6, self.ALLOWED)
            self.assertFalse(ok, f"Should reject: {bad_body}")

    def test_rejects_regular_issue(self):
        ev = make_event(is_pr=False, pr_number=5, body="@gemini 接入测试")
        ok, reason = mod.evaluate_event(ev, "Victoria-520/Copatrol", 6, self.ALLOWED)
        self.assertFalse(ok)
        self.assertIn("non-PR", reason)

    def test_rejects_other_pr_number(self):
        ev = make_event(is_pr=True, pr_number=7, body="@gemini 接入测试")
        ok, _ = mod.evaluate_event(ev, "Victoria-520/Copatrol", 6, self.ALLOWED)
        self.assertFalse(ok)

    def test_rejects_other_repo(self):
        ev = make_event(repo="someone/other-repo", body="@gemini 接入测试")
        ok, _ = mod.evaluate_event(ev, "Victoria-520/Copatrol", 6, self.ALLOWED)
        self.assertFalse(ok)

    def test_rejects_unauthorized_user(self):
        ev = make_event(login="random-stranger", body="@gemini 接入测试")
        ok, reason = mod.evaluate_event(ev, "Victoria-520/Copatrol", 6, self.ALLOWED)
        self.assertFalse(ok)
        self.assertIn("unauthorized", reason)

    def test_rejects_bots(self):
        ev1 = make_event(login="github-actions[bot]", user_type="Bot", body="@gemini 接入测试")
        ev2 = make_event(login="helper[bot]", user_type="User", body="@gemini 接入测试")
        for ev in (ev1, ev2):
            ok, reason = mod.evaluate_event(ev, "Victoria-520/Copatrol", 6, self.ALLOWED)
            self.assertFalse(ok)
            self.assertIn("bot", reason)

    def test_rejects_self_reply_marker(self):
        marker = mod.build_reply_marker(999)
        ev = make_event(body=f"{marker}\n@Victoria-520 收到 @gemini 测试")
        ok, reason = mod.evaluate_event(ev, "Victoria-520/Copatrol", 6, self.ALLOWED)
        self.assertFalse(ok)
        self.assertIn("self reply", reason)

    def test_rejects_edited_and_deleted_actions(self):
        for act in ("edited", "deleted"):
            ev = make_event(action=act)
            ok, _ = mod.evaluate_event(ev, "Victoria-520/Copatrol", 6, self.ALLOWED)
            self.assertFalse(ok)

    def test_deduplication_by_source_comment_id(self):
        comments = [
            {"id": 2001, "body": "普通评论"},
            {"id": 2002, "body": f"{mod.build_reply_marker(1001)}\n@Victoria-520 已收到"},
        ]
        self.assertTrue(mod.has_existing_reply(comments, 1001))
        self.assertFalse(mod.has_existing_reply(comments, 1002))

    def test_main_posts_once_and_skips_rerun(self):
        ev = make_event(comment_id=5555, body="@gemini 接入测试")
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            json.dump(ev, tf)
            ev_path = tf.name

        stored_comments = []

        def fake_list(_repo, _pr, _tok):
            return list(stored_comments)

        def fake_post(_repo, _pr, body, _tok):
            item = {
                "id": 9000 + len(stored_comments),
                "body": body,
                "created_at": "2026-12-17T06:00:08Z",
                "html_url": "https://github.com/Victoria-520/Copatrol/pull/6#issuecomment-9000",
            }
            stored_comments.append(item)
            return item

        env = {
            "TARGET_REPO": "Victoria-520/Copatrol",
            "TARGET_PR_NUMBER": "6",
            "ALLOWED_AUTHORS": "Victoria-520,KeNeng-07,dagojjj",
            "GITHUB_EVENT_PATH": ev_path,
            "GITHUB_TOKEN": "dummy-gh-token",
            "GEMINI_API_KEY": "dummy-gemini-key",
            "JOB_STARTED_AT": "2026-12-17T06:00:05.000Z",
        }
        try:
            with mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(mod, "github_list_pr_comments", side_effect=fake_list), \
                 mock.patch.object(mod, "github_post_pr_comment", side_effect=fake_post), \
                 mock.patch.object(mod, "call_gemini_api", return_value="接入测试已收到。") as mock_gemini:
                # First run -> calls Gemini once and posts once
                self.assertEqual(mod.main(), 0)
                self.assertEqual(mock_gemini.call_count, 1)
                self.assertEqual(len(stored_comments), 1)
                self.assertIn("source_comment_id=5555", stored_comments[0]["body"])

                # Rerun with same event -> deduplicated, Gemini NOT called again, no duplicate post
                self.assertEqual(mod.main(), 0)
                self.assertEqual(mock_gemini.call_count, 1)
                self.assertEqual(len(stored_comments), 1)
        finally:
            os.unlink(ev_path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
