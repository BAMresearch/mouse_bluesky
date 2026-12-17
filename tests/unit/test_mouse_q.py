"""Tests for mouse-q against a stand-in queue server. Nothing reaches the instrument."""

import importlib.machinery
import importlib.util
import pathlib
import shlex
import subprocess
import types
import unittest
from unittest import mock

PATH = str(pathlib.Path(__file__).parents[2] / "tools" / "mouse-q" / "mouse-q")
loader = importlib.machinery.SourceFileLoader("mouse_q", PATH)
mq = importlib.util.module_from_spec(importlib.util.spec_from_loader("mouse_q", loader))
loader.exec_module(mq)

READY = {"worker_environment_exists": True, "manager_state": "idle", "items_in_queue": 0}


class Fake:
    """Records commands and answers as the qserver command line does."""

    def __init__(self, status=READY, fail=()):
        self.status, self.fail, self.sent = status, fail, []

    def __call__(self, cmd, **kwargs):
        self.prefix, command = cmd[:-1], cmd[-1]
        words = shlex.split(command)[1:]
        self.sent.append(words)
        key = " ".join(words[:2])
        if key in self.fail and self.fail[key] == "timeout":
            raise subprocess.TimeoutExpired(cmd, 1)
        reply = dict(self.status) if key == "status" else {"success": key not in self.fail, "msg": "because"}
        text = f"Arguments: {words}\n11:14:01 - MESSAGE: \n{reply}\n"
        return types.SimpleNamespace(returncode=0, stdout=text.encode())


class Tests(unittest.TestCase):
    def go(self, argv, fake=None, env=None):
        fake = fake or Fake()
        with mock.patch.object(mq.subprocess, "run", fake), mock.patch("builtins.print"):
            with mock.patch.dict(mq.os.environ, env or {}):
                code = mq.main(argv)
        return code, fake

    def refused(self, argv, fake=None, env=None, sent=0):
        fake = fake or Fake()
        with self.assertRaises((mq.Refused, ValueError)):
            self.go(argv, fake, env)
        self.assertEqual(len(fake.sent), sent, fake.sent)

    def test_allowed_plans_are_added_then_started(self):
        for argv, name, kwargs in [
            (["sim_count", "3"], "sim_count", {"num": 3}),
            (["evacuate"], "evacuate", None),
            (["apply_config", "123"], "apply_config", {"config_id": 123, "config_root": mq.CONFIG_ROOT}),
        ]:
            _, fake = self.go(["run", *argv])
            self.assertEqual([w[:2] for w in fake.sent], [["status"], ["queue", "add"], ["queue", "start"]])
            item = mq.ast.literal_eval(fake.sent[1][3])
            self.assertEqual((item["name"], item.get("kwargs")), (name, kwargs))

    def test_bad_requests_send_nothing(self):
        for rest in [
            [], ["ventilate"], ["mv", "1"], ["measure_yzstage"], ["evacuate", "1"], ["sim_count", "11"],
            ["sim_count", "0"], ["apply_config"], ["apply_config", "223"], ["apply_config", "123; reboot"],
            ["apply_config", "$(id)"], ["apply_config", "-1"], ["apply_config", "123", "x"], ["apply_config", "١٢٣"],
        ]:  # fmt: skip
            with self.subTest(rest):
                self.refused(["run", *rest])

    def test_sample_scan_is_passed_on(self):
        words = ["axis=z", "type=capillary", "center=-1.25", "width=6", "points=31", "exposure=0.5"]
        wanted = {"axis": "z", "sample_type": "capillary", "center": -1.25, "width": 6.0}
        wanted.update(num=31, exposure_time=0.5)
        for extra, kwargs in [([], {}), (["other=35.06"], {"other_position": 35.06})]:
            _, fake = self.go(["run", "scan_sample_position", *words, *extra])
            item = mq.ast.literal_eval(fake.sent[1][3])
            self.assertEqual(item, {"name": "scan_sample_position", "kwargs": {**wanted, **kwargs}})

    def test_bad_sample_scans_send_nothing(self):
        good = ["points=21", "exposure=1", "axis=y", "type=hole", "center=1", "width=2"]
        self.go(["run", "scan_sample_position", *good])
        for words in [
            [], *[[word for word in good if word != left_out] for left_out in good],
            [*good, "axis=y"], [*good, "config_id=223"], [*good, "x"], [*good, "other="],
            ["points=1.5", *good[1:]], [*good[:2], "axis=x", *good[3:]], [*good[:3], "type=grid", *good[4:]],
            *[[*good[:5], f"width={bad}"] for bad in ("nan", "1e3", "1;id", "1\n")],
        ]:  # fmt: skip
            with self.subTest(words):
                self.refused(["run", "scan_sample_position", *words])

    def test_scan_result_takes_no_arguments_and_changes_nothing(self):
        _, fake = self.go(["scan-result"])
        self.assertEqual(fake.sent, [["-I", "-c", mq.SCAN_SCRIPT]])
        compile(mq.SCAN_SCRIPT, "scan-result", "exec")
        code, fake = self.go(["scan-result", "x"])
        self.assertEqual((code, fake.sent), (2, []))

    def test_not_ready_adds_nothing(self):
        for change in [
            {"worker_environment_exists": False},
            {"manager_state": "executing_queue"},
            {"items_in_queue": 1},
        ]:
            with self.subTest(change):
                self.refused(["run", "evacuate"], Fake({**READY, **change}), sent=1)
        self.refused(["run", "evacuate"], Fake({}), sent=1)

    def test_failed_add_does_not_start(self):
        self.refused(["run", "evacuate"], Fake(fail={"queue add": "no"}), sent=2)

    def test_uncertain_start_is_not_repeated(self):
        for how in ("no", "timeout"):
            self.refused(["run", "evacuate"], Fake(fail={"queue start": how}), sent=3)

    def test_unknown_commands_send_nothing(self):
        for argv in [
            ["script", "upload", "x"],
            ["status", "; id"],
            ["environment", "open"],
            ["queue", "clear"],
            ["--serve", "x"],
        ]:
            code, fake = self.go(argv)
            self.assertEqual((code, fake.sent), (2, []))

    def test_serve_checks_the_original_command(self):
        _, fake = self.go(["--serve"], env={"SSH_ORIGINAL_COMMAND": "status"})
        self.assertEqual(fake.prefix, ["/bin/sh", "-c"])
        for command in ["bash -i", "status; id", "", "--serve"]:
            _, fake = self.go(["--serve"], env={"SSH_ORIGINAL_COMMAND": command})
            self.assertEqual(fake.sent, [])
        self.refused(["--serve"], env={"SSH_ORIGINAL_COMMAND": "run apply_config '123; id'"})


if __name__ == "__main__":
    unittest.main()
