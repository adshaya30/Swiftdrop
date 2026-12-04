import json
from pathlib import Path
import re
import subprocess
import sys
import unittest


PROJECT = "swiftdrop-evaluation"
SCRIPT = Path(__file__).resolve().parents[1] / "azure-vm-enable-https.sh"
REPOSITORY = Path(__file__).resolve().parents[2]
CADDYFILE = (REPOSITORY / "deploy" / "Caddyfile.evaluation").resolve()


def load_embedded_validator():
    script = SCRIPT.read_text(encoding="utf-8")
    match = re.search(r"<<'PY'\n(.*?)\nPY", script, re.DOTALL)
    if not match:
        raise AssertionError("Could not find the runtime Python validator in the Caddy helper")
    return match.group(1)


VALIDATOR = load_embedded_validator()


def run_validator(bindings):
    labels = {
        "com.docker.compose.project": PROJECT,
        "com.docker.compose.service": "caddy",
    }
    mounts = [
        {
            "Type": "bind",
            "RW": False,
            "Source": str(CADDYFILE),
            "Destination": "/etc/caddy/Caddyfile",
        },
        {"Type": "volume", "Name": PROJECT + "_caddy_data", "Destination": "/data"},
        {"Type": "volume", "Name": PROJECT + "_caddy_config", "Destination": "/config"},
    ]
    inspect_data = "|".join(
        (
            json.dumps(labels),
            json.dumps(bindings),
            json.dumps(mounts),
            "true",
            "caddy:2-alpine",
        )
    )
    return subprocess.run(
        [sys.executable, "-", PROJECT, str(CADDYFILE), inspect_data],
        input=VALIDATOR,
        text=True,
        capture_output=True,
        check=False,
    )


def expected_bindings():
    return {
        "80/tcp": [{"HostIp": "0.0.0.0", "HostPort": "80"}],
        "443/tcp": [{"HostIp": "0.0.0.0", "HostPort": "443"}],
        "443/udp": [{"HostIp": "0.0.0.0", "HostPort": "443"}],
    }


class CaddyHostPortBindingTests(unittest.TestCase):
    def test_expected_mappings_ignore_unbound_exposed_ports(self):
        bindings = expected_bindings()
        bindings.update({"2019/tcp": None, "8080/tcp": [], "9000/tcp": [{}]})
        result = run_validator(bindings)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_expected_mapping_fails(self):
        for target in expected_bindings():
            with self.subTest(target=target):
                bindings = expected_bindings()
                del bindings[target]
                result = run_validator(bindings)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Missing active host mapping for " + target, result.stderr)

    def test_incorrect_host_port_fails(self):
        bindings = expected_bindings()
        bindings["443/tcp"][0]["HostPort"] = "8443"
        result = run_validator(bindings)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Incorrect host port for 443/tcp", result.stderr)

    def test_unexpected_active_host_mapping_fails(self):
        bindings = expected_bindings()
        bindings["2019/tcp"] = [{"HostIp": "0.0.0.0", "HostPort": "2019"}]
        result = run_validator(bindings)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unexpected active Caddy host port mapping(s): 2019/tcp", result.stderr)

    def test_duplicate_active_mapping_fails(self):
        for target in expected_bindings():
            with self.subTest(target=target):
                bindings = expected_bindings()
                host_port = bindings[target][0]["HostPort"]
                bindings[target].append({"HostIp": "127.0.0.1", "HostPort": host_port})
                result = run_validator(bindings)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Expected exactly one active host mapping for " + target, result.stderr)


if __name__ == "__main__":
    unittest.main()
