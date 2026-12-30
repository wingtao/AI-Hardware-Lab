"""Local-only checks of the Workbench release envelope and temporary profile."""
import base64
import hashlib
import io
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import publish
import ram_workbench


class Release(unittest.TestCase):
    def test_only_approved_files(self):
        command = publish.source_command()
        encoded = command.split("<<'PAYLOAD'\n")[1].split("\nPAYLOAD")[0]
        bundle = base64.b64decode(encoded)
        self.assertIn(hashlib.sha256(bundle).hexdigest(), command)
        with tarfile.open(fileobj=io.BytesIO(bundle)) as archive:
            self.assertCountEqual(archive.getnames(), ["app.py", "providers.py", "requirements.txt", "Dockerfile"])
            for entry in archive:
                self.assertTrue(entry.isfile())
                self.assertEqual(archive.extractfile(entry).read(), (publish.GATEWAY / entry.name).read_bytes())
        subprocess.run(["bash", "-n"], input=command, text=True, check=True)

    def test_reject_symlink(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(publish, "GATEWAY", Path(tmp)):
            (Path(tmp) / "app.py").symlink_to(__file__)
            with self.assertRaises(ValueError):
                publish.source_command()

    def test_remote_failure_and_session_cleanup(self):
        fake = dict(VISION_RAM_KEY_ID="fake", VISION_RAM_KEY_SECRET="fake",
                    VISION_RAM_ROLE_ARN="acs:ram::1234567890:role/vision-deploy",
                    DASHSCOPE_API_KEY="fake", VISION_TOKEN="fake",
                    VISION_TENCENT_SECRET_ID="fake", VISION_TENCENT_SECRET_KEY="fake")
        calls = []
        homes = set()

        def run(args, env, **kwargs):
            home = Path(env["HOME"])
            homes.add(home)
            self.assertEqual((home / ".workbench/config.json").stat().st_mode & 0o777, 0o600)
            self.assertFalse(fake.keys() & env.keys())
            calls.append(args[1:])
            return subprocess.CompletedProcess(args, 0, stdout=b'{"exit_code":1}')

        with patch.dict(os.environ, fake), patch.object(ram_workbench, "CLI", "/bin/false"), \
                patch.object(subprocess, "run", run), patch("builtins.print"):
            self.assertEqual(ram_workbench.main(["exec"], verify_exec=True), 1)
        self.assertEqual(calls, [["exec", "--output", "json"], ["session", "close", "--all"], ["daemon", "stop"]])
        self.assertEqual(len(homes), 1)
        self.assertFalse(homes.pop().exists())
