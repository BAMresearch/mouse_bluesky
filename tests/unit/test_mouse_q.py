"""Tests for mouse-q against a stand-in queue server. Nothing reaches the instrument."""

import importlib.machinery
import importlib.util
import pathlib
import re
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

    def stop_scan(self, states, plans=("scan_sample_position",), fail=None):
        """Run the script of stop-scan. Each request for the state uses up one of states and plans."""
        rm = mock.Mock()
        rm.status.side_effect = [{"manager_state": state} for state in states]
        plans = [*plans, *[plans[-1]] * (len(states) - len(plans))]
        rm.queue_get.side_effect = [{"running_item": {"name": p, "item_uid": p} if p else {}} for p in plans]
        rm.RequestFailedError = type("Failed", (Exception,), {})
        api = types.ModuleType("bluesky_queueserver_api")
        zmq = types.ModuleType("bluesky_queueserver_api.zmq")
        zmq.REManagerAPI = mock.Mock(return_value=rm)
        if fail:
            getattr(rm, fail).side_effect = (TimeoutError if "wait" in fail else rm.RequestFailedError)("no")
        with mock.patch.dict("sys.modules", {api.__name__: api, zmq.__name__: zmq}), mock.patch("builtins.print"):
            try:
                exec(mq.STOP_SCAN_SCRIPT, {})
                problem = None
            except SystemExit as exc:
                problem = exc.code
        rm.close.assert_called_once_with()
        rm.re_abort.assert_not_called()
        return problem, [name for name, *_ in rm.method_calls if name in ("re_pause", "re_stop")]

    def test_stop_scan_pauses_then_stops(self):
        self.assertEqual(self.stop_scan(["executing_queue", "paused"]), (None, ["re_pause", "re_stop"]))
        self.assertEqual(self.stop_scan(["paused", "paused"]), (None, ["re_stop"]))

    def test_stop_scan_touches_no_other_plan(self):
        for state, plan in [("executing_queue", "evacuate"), ("paused", "evacuate"), ("idle", None)]:
            with self.subTest(state=state, plan=plan):
                problem, sent = self.stop_scan([state], [plan])
                self.assertEqual(sent, [])
                self.assertIn("Nothing was done", problem)
        # The scan ended, and another plan took its place.
        for state, plan in [("paused", "evacuate"), ("idle", None)]:
            problem, sent = self.stop_scan(["executing_queue", state], ["scan_sample_position", plan])
            self.assertEqual(sent, ["re_pause"])
            self.assertTrue(problem)

    def test_stop_scan_never_claims_an_unconfirmed_stop(self):
        for fail in ("re_pause", "wait_for_idle_or_paused", "re_stop", "wait_for_idle"):
            with self.subTest(fail):
                problem, _ = self.stop_scan(["executing_queue", "paused"], fail=fail)
                self.assertIn("NOT CONFIRMED", problem)

    @unittest.skipUnless(importlib.util.find_spec("bluesky_queueserver_api"), "needs the queue server's API")
    def test_scripts_use_names_that_the_real_api_has(self):
        from bluesky_queueserver_api.zmq import REManagerAPI

        for script in (mq.HISTORY_SCRIPT, mq.SCAN_SCRIPT, mq.STOP_SCAN_SCRIPT):
            for name in re.findall(r"\brm\.(\w+)", script):
                self.assertTrue(hasattr(REManagerAPI, name), name)
        for name in ("WaitTimeoutError", "RequestTimeoutError"):
            self.assertTrue(issubclass(getattr(REManagerAPI, name), TimeoutError))

    def test_stop_scan_takes_no_arguments(self):
        _, fake = self.go(["stop-scan"])
        self.assertEqual(fake.sent, [["-I", "-c", mq.STOP_SCAN_SCRIPT]])
        code, fake = self.go(["stop-scan", "x"])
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
