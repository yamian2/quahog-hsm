import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class EntrypointTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        self.env = {
            **os.environ,
            "PATH": f"{root}:{os.environ['PATH']}",
            "PKCS11_PROXY_TLS_PSK_FILE": str(root / "proxy.psk"),
            "PKCS11_DAEMON_SOCKET": "tls://0.0.0.0:2345",
            "TOKEN_LABEL": "SoftHSM",
            "TOKEN_AUTO_CREATE": "1",
            "TOKEN_USER_PIN_FILE": str(root / "user-pin"),
            "TOKEN_SO_PIN_FILE": str(root / "so-pin"),
            "MOCK_TOKEN": "",
        }
        for name, value in {
            "proxy.psk": "test:" + "ab" * 32,
            "user-pin": "test-user-pin",
            "so-pin": "test-so-pin",
        }.items():
            (root / name).write_text(value)
        for name, body in {
            "provider-check": "exit 0",
            "softhsm2-util": (
                'case "$1" in\n'
                '  --show-slots) printf "    Label:            %s\\n" "$MOCK_TOKEN";;\n'
                '  --init-token) printf "initialized\\n";;\n'
                "  *) exit 2;;\n"
                "esac"
            ),
            "pkcs11-daemon": 'printf "daemon: %s\\n" "$1"',
        }.items():
            executable = root / name
            executable.write_text(f"#!/bin/sh\nset -eu\n{body}\n")
            executable.chmod(0o755)

    def run_entrypoint(self, *args):
        return subprocess.run(
            ["sh", str(Path(__file__).with_name("entrypoint.sh")), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_requires_tls_and_secret(self):
        self.env["PKCS11_DAEMON_SOCKET"] = "tcp://0.0.0.0:2345"
        result = self.run_entrypoint()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must use TLS", result.stderr)
        self.env["PKCS11_DAEMON_SOCKET"] = "tls://0.0.0.0:2345"
        Path(self.env["PKCS11_PROXY_TLS_PSK_FILE"]).unlink()
        result = self.run_entrypoint()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("nonempty TLS-PSK", result.stderr)

    def test_initializes_without_logging_pins(self):
        result = self.run_entrypoint()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("initialized", result.stdout)
        self.assertIn("daemon: /opt/softhsm/lib/softhsm/libsofthsm2.so", result.stdout)
        self.assertNotIn("test-user-pin", result.stdout + result.stderr)
        self.assertNotIn("test-so-pin", result.stdout + result.stderr)

    def test_reuses_token_without_initialization_secrets(self):
        self.env["MOCK_TOKEN"] = "SoftHSM"
        del self.env["TOKEN_USER_PIN_FILE"]
        del self.env["TOKEN_SO_PIN_FILE"]
        result = self.run_entrypoint()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("initialized", result.stdout)
        self.assertIn("daemon:", result.stdout)

    def test_does_not_initialize_when_disabled(self):
        self.env["TOKEN_AUTO_CREATE"] = "0"
        result = self.run_entrypoint()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("TOKEN_AUTO_CREATE=0", result.stderr)
        self.assertNotIn("initialized", result.stdout)

    def test_command_override_does_not_require_secrets(self):
        Path(self.env["PKCS11_PROXY_TLS_PSK_FILE"]).unlink()
        result = self.run_entrypoint("printf", "override")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "override")


if __name__ == "__main__":
    unittest.main()
