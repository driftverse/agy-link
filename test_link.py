import os
import subprocess
import sys
import unittest

import link


class Test(unittest.TestCase):
    @unittest.skipUnless(os.getenv("AGY_LIVE") == "1", "requires Linux and CLI")
    def test_jail(self):
        p = subprocess.run(
            link.jail()
            + [
                "/bin/sh",
                "-c",
                'test ! -e $HOME/.hermes && test ! -e /root/.hermes && test -z "$GEMINI_API_KEY" && test -z "$GOOGLE_API_KEY" && test -r "$HOME/.config/antigravity/credential-user-scope" && test ! -w "$HOME/.config/antigravity/credential-user-scope" && test "$PWD" = /work',
            ],
            check=False,
            env={"GEMINI_API_KEY": "fake", "GOOGLE_API_KEY": "fake"},
        )
        self.assertEqual(p.returncode, 0)

    @unittest.skipUnless(os.getenv("AGY_LIVE") == "1", "requires live CLI login")
    def test_filtered_bus(self):
        with link.worker() as cmd:
            self.assertNotIn("--bind", cmd)
            p = subprocess.run(
                cmd + ["/agy", "-p", "/usage"],
                check=False,
                input=b"",
                capture_output=True,
                timeout=18,
            )
            self.assertTrue(b"Weekly Limit Remaining" in p.stdout)

    def test_quota(self):
        good = "Gemini Models\tWeekly Limit Remaining\t97%\tX\nGemini Models\tFive Hour Limit Remaining\t99%\tX"
        self.assertEqual(link.allowance(good), {"weekly": 97, "five_hour": 99})
        for bad in [
            "",
            "disabled",
            good + "\n" + good,
            good.replace("97%", "0%"),
            good.replace("99%", "disabled"),
        ]:
            with self.assertRaises(RuntimeError):
                link.allowance(bad)

    def test_input(self):
        for bad in [
            "",
            "a" * 32769,
            "password=example",
            "Bearer example123",
            "x\x00y",
            "GEMINI_API_KEY: abc",
            "-----BEGIN PRIVATE KEY-----",
            "@/etc/passwd",
            "/home/example/private",
        ]:
            with self.assertRaises(ValueError):
                link.brief(bad)
        self.assertEqual(link.brief("task"), "task")

    def test_protocol(self):
        m = link.MODELS[0]
        init = {
            "event": "init",
            "conversation_id": "a",
            "init": {
                "agent": link.AGENT,
                "cwd": "/work",
                "permission_mode": "request-review",
                "model": m,
            },
        }
        step = {
            "event": "step_update",
            "step_update": {"conversation_id": "a", "step_type": "agent_response"},
        }
        end = {
            "event": "result",
            "result": {
                "conversation_id": "a",
                "status": "SUCCESS",
                "response": "ready",
                "num_turns": 1,
            },
        }
        self.assertEqual(link.decode([init, step, end], m)["response"], "ready")
        for seq in [
            [end],
            [init, step],
            [init, step, end, end],
            [
                init,
                dict(
                    step, step_update=dict(step["step_update"], step_type="run_command")
                ),
                end,
            ],
            [init, step, dict(end, result=dict(end["result"], conversation_id="b"))],
            [init, step, dict(end, result=dict(end["result"], response=""))],
            [init, step, dict(end, result=dict(end["result"], status="ERROR"))],
            [dict(init, init=dict(init["init"], model="different")), step, end],
        ]:
            with self.assertRaises(RuntimeError):
                link.decode(seq, m)

    def test_cli_refuses(self):
        for flags, data in [
            (["review"], "password=abc"),
            (["review", "--model", "not-listed"], "foo"),
            (["review"], ""),
        ]:
            p = subprocess.run(
                [sys.executable, "link.py", *flags],
                check=False,
                input=data,
                text=True,
                capture_output=True,
                timeout=2,
            )
            self.assertNotEqual(p.returncode, 0)
            self.assertNotIn("password", p.stderr)

    def test_timeout(self):
        with self.assertRaises(TimeoutError):
            list(link.events(["/bin/sleep", "3"], "foo", link.MODELS[0], 0.08))
