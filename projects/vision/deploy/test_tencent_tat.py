"""Offline checks of the Vision TAT request boundary."""
import base64
import io
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

import tencent_tat as tat


class Tokyo(unittest.TestCase):
    def setUp(self):
        self.instance = "lhins-test1234"
        self.client = Mock()
        self.agent = Obj(InstanceId=self.instance, Environment="Linux", AgentStatus="Online")
        self.client.DescribeAutomationAgentStatus.return_value = Obj(AutomationAgentSet=[self.agent])
        self.client.RunCommand.return_value = Obj(InvocationId="inv-example")
        self.task = Obj(InstanceId=self.instance, InvocationId="inv-example", TaskStatus="SUCCESS",
                        TaskResult=Obj(ExitCode=0, Output=base64.b64encode(
                            b"port=443 free\nSECRET_INFORMATION\n").decode()))
        self.client.DescribeInvocationTasks.return_value = Obj(InvocationTaskSet=[self.task])

    def test_missing_variable_reports_names_only(self):
        err = io.StringIO()
        with patch.dict(tat.os.environ, {tat.KEYS[0]: "not-for-output", tat.TARGET: self.instance},
                        clear=True), patch.object(tat.sys, "argv", ["tat"]), redirect_stderr(err):
            with self.assertRaises(SystemExit):
                tat.main()
        self.assertIn(tat.KEYS[1], err.getvalue())
        for value in (tat.KEYS[0], tat.TARGET, self.instance, "not-for-output"):
            self.assertNotIn(value, err.getvalue())

    def test_sdk_uses_configured_ca_or_secure_default(self):
        for env, expected in [
            ({"REQUESTS_CA_BUNDLE": "/trusted.pem", "SSL_CERT_FILE": "/other.pem"}, "/trusted.pem"),
            ({"SSL_CERT_FILE": "/other.pem"}, "/other.pem"),
            ({}, None),
        ]:
            env.update({tat.KEYS[0]: "fake", tat.KEYS[1]: "fake", tat.TARGET: self.instance})
            with patch.dict(tat.os.environ, env, clear=True), patch.object(tat.sys, "argv", ["tat"]), \
                    patch.object(tat.tat_client, "TatClient") as sdk, patch.object(tat, "run"):
                tat.main()
                self.assertEqual(sdk.call_args.args[2].httpProfile.certification, expected)

    def test_status_without_remote_execution(self):
        with redirect_stdout(io.StringIO()):
            tat.run(self.client, self.instance, "status")
        self.client.RunCommand.assert_not_called()
        self.assertEqual(tat.REGION, "ap-tokyo")

    def test_wrong_target_or_offline_never_runs(self):
        with self.assertRaises(ValueError):
            tat.run(self.client, "i-not-tencent", "check")
        self.agent.AgentStatus = "Offline"
        with self.assertRaises(RuntimeError):
            tat.run(self.client, self.instance, "check")
        self.agent.AgentStatus = "Online"
        self.agent.InstanceId = "lhins-different"
        with self.assertRaises(RuntimeError):
            tat.run(self.client, self.instance, "check")
        self.client.RunCommand.assert_not_called()

    def test_preflight_redacts_unknown_output(self):
        out = io.StringIO()
        with redirect_stdout(out):
            tat.run(self.client, self.instance, "preflight")
        self.assertIn("port=443 free", out.getvalue())
        self.assertNotIn("SECRET", out.getvalue())
        req = self.client.RunCommand.call_args.args[0]
        self.assertEqual(req.Username, "ubuntu")
        subprocess.run(["bash", "-n"], input=base64.b64decode(req.Content), check=True)

    def test_failed_port_check_does_not_report_free(self):
        result = subprocess.run(["bash"], input='id() { echo ubuntu; }\nss() { return 1; }\n' + tat.CHECK,
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("free", result.stdout)

    def test_unrelated_or_failed_task_rejected(self):
        self.task.InvocationId = "other"
        with self.assertRaises(RuntimeError):
            tat.run(self.client, self.instance, "check")
        self.task.InvocationId = "inv-example"
        self.task.TaskResult.ExitCode = 1
        with self.assertRaises(RuntimeError):
            tat.run(self.client, self.instance, "check")

    def test_publish_as_vision_after_tests_only(self):
        with patch.object(tat.subprocess, "run") as local, redirect_stdout(io.StringIO()):
            tat.run(self.client, self.instance, "publish")
            local.assert_called_once()
            self.assertLessEqual(set(local.call_args.kwargs["env"]), {"LANG", "LC_ALL", "PATH"})
        req = self.client.RunCommand.call_args.args[0]
        self.assertEqual(req.InstanceIds, [self.instance])
        self.assertEqual(req.Username, "vision")
        self.assertFalse(req.SaveCommand)
        self.assertLessEqual(len(req.Content), 65536)
        self.assertIn(b'deploy.sh" publish', base64.b64decode(req.Content))
        self.assertTrue(self.client.DescribeInvocationTasks.call_args.args[0].HideOutput)
        self.client.reset_mock()
        with patch.object(tat.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "test")):
            with self.assertRaises(subprocess.CalledProcessError):
                tat.run(self.client, self.instance, "publish")
        self.client.RunCommand.assert_not_called()
