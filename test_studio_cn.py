import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import studio_cn as cn


class Restricted(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        for name in cn.VIEWS:
            (self.root / (name + ".png")).write_bytes(b"\x89PNG\r\n\x1a\n" + name.encode())
        self.front = self.root / "front.png"
        cli = self.root / "test.exe"
        cli.write_bytes(b"mock")
        self.args = SimpleNamespace(cli=cli, mode="submit",
                                    sha256=hashlib.sha256(b"mock").hexdigest())

    def test_missing(self):
        (self.root / "left.png").unlink()
        self.assertEqual(cn.snapshot(self.root)[0]["issues"], ["left: missing"])

    def test_duplicate(self):
        self.front.write_bytes((self.root / "right.png").read_bytes())
        self.assertFalse(cn.snapshot(self.root)[0]["ready"])

    def test_header(self):
        self.front.write_bytes(b"invalid")
        self.assertFalse(cn.snapshot(self.root)[0]["ready"])

    def test_ambiguous(self):
        (self.root / "front.jpg").touch()
        self.assertFalse(cn.snapshot(self.root)[0]["ready"])

    def test_hard_link(self):
        os.link(self.front, self.home / "outside")
        self.assertFalse(cn.snapshot(self.root)[0]["ready"])

    def test_pin(self):
        with self.assertRaises(ValueError):
            cn.verify(self.args.cli, "0" * 64)

    def test_mcp(self):
        requests = [("tools/list", {}), ("tools/call", {"name": "studio_cn_check"}),
                    ("tools/call", {"name": "studio_cn_check", "arguments": {"path": "../"}}),
                    ("tools/call", {"name": "tripo_generate"}),
                    ("tools/call", {"name": "tripo_set_key"})]
        lines = "".join(json.dumps(dict(id=i, method=m, params=p)) + "\n"
                        for i, (m, p) in enumerate(requests))
        result = subprocess.run([sys.executable, "-I", cn.__file__, "mcp", "--images",
                                 str(self.root)], capture_output=True, text=True,
                                input=lines, check=True, timeout=10)
        listing, ok, bad, generate, key = map(json.loads, result.stdout.splitlines())
        self.assertEqual([t["name"] for t in listing["result"]["tools"]], ["studio_cn_check"])
        self.assertTrue(json.loads(ok["result"]["content"][0]["text"])["ready"])
        self.assertTrue(bad["result"]["isError"])
        self.assertIn("error", generate)
        self.assertIn("error", key)

    def simulate(self, answers, credits=10):
        files = cn.snapshot(self.root)[1]
        with patch.dict(os.environ, TRIPO_API_KEY="dummy", TRIPO_BASE_URL="invalid"), \
                patch("builtins.input", side_effect=answers), patch("builtins.print"), \
                patch.object(cn.subprocess, "run") as run:
            run.side_effect = [None, SimpleNamespace(stdout=json.dumps({"wallet": {"total_credit": credits}})),
                               SimpleNamespace(stdout='{"operator_id":"abc"}')]
            cn.session(self.args, self.home, files)
            return run.call_args_list

    def test_cancel_login(self):
        self.assertEqual(self.simulate(["no"]), [])

    def test_cancel_spend(self):
        self.assertEqual(len(self.simulate(["LOGIN", "yes"])), 2)
        self.assertFalse((self.home / "front.png").exists())

    def test_zero(self):
        self.assertEqual(len(self.simulate(["LOGIN"], 0)), 2)

    def test_balance_only(self):
        self.args.mode = "balance"
        self.assertEqual(len(self.simulate(["LOGIN"])), 2)

    def test_submission(self):
        calls = self.simulate(["LOGIN", "UPLOAD AND SPEND"])
        self.assertEqual(len(calls), 3)
        for call in calls:
            env = call.kwargs["env"]
            self.assertNotIn("TRIPO_API_KEY", env)
            self.assertNotIn("TRIPO_BASE_URL", env)
            self.assertEqual(env["USERPROFILE"], str(self.home))
        cmd = calls[-1].args[0]
        self.assertEqual(cmd[cmd.index("--visibility") + 1], "private")
        self.assertIn("--texture=false", cmd)
        self.assertEqual([Path(p).stem for p in cmd[-4:]], list(cn.VIEWS))
