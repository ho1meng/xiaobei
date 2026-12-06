import importlib.util
import json
from pathlib import Path
import unittest
import uuid

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("weilv_runtime", REPO / "deploy/weilv/runtime.py")
RUNTIME = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNTIME)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        # Retain fixtures inside this project. Do not use TemporaryDirectory:
        # its automatic permanent cleanup conflicts with local host policy.
        self.root = REPO / "test/weilv/_runs" / uuid.uuid4().hex
        self.seed = self.root / "seed"
        self.state = self.root / "state"
        self.overlay = REPO / "deploy/weilv"
        self.seed.mkdir(parents=True)
        self.state.mkdir()
        (self.seed / "openclaw.json").write_text((REPO / "config-templates/openclaw.json").read_text())
        workspace = self.seed / "workspace-main"
        workspace.mkdir()
        (workspace / "AGENTS.md").write_text("# Existing workflow\n")

    def test_new_instance_uses_enterprise_knowledge_without_credentials(self):
        self.assertEqual(RUNTIME.initialize(self.state, self.seed, self.overlay)["status"], "initialized")
        config = json.loads((self.state / "openclaw.json").read_text())
        self.assertEqual(config["agents"]["defaults"]["maxConcurrent"], 1)
        self.assertEqual(config["agents"]["defaults"]["heartbeat"]["every"], "0m")
        self.assertFalse(config["browser"]["ssrfPolicy"]["dangerouslyAllowPrivateNetwork"])
        self.assertFalse(config["plugins"]["entries"]["openclaw-weixin"]["enabled"])
        self.assertEqual(config["bindings"], [])
        token = config["gateway"]["auth"]["token"]
        self.assertGreaterEqual(len(token), 40)
        self.assertEqual(config["models"]["providers"]["bailian"]["apiKey"], "${AWK_API_KEY}")
        self.assertEqual((self.state / "openclaw.json").stat().st_mode & 0o777, 0o600)
        text = (self.state / "workspace-main/business_knowledge/business_knowledge.md").read_text()
        self.assertIn("淮安禹希食品有限公司", text)
        self.assertNotRegex(text, r"\b1[3-9]\d{9}\b")

    def test_restart_preserves_state_config_credentials_and_login(self):
        RUNTIME.initialize(self.state, self.seed, self.overlay)
        config = self.state / "openclaw.json"
        config.write_text(config.read_text().replace('"consoleLevel": "warn"', '"consoleLevel": "error"'))
        secret = self.state / ".env"
        secret.write_text("EXISTING_PROJECT_SECRET=retained\n")
        login = self.state / "owned-login.json"
        login.write_text('{"test_only":"retained"}')
        before = {p.relative_to(self.state): p.read_bytes() for p in self.state.rglob("*") if p.is_file()}
        self.assertEqual(RUNTIME.initialize(self.state, self.seed, self.overlay)["status"], "preserved_existing_state")
        after = {p.relative_to(self.state): p.read_bytes() for p in self.state.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_custom_model_uses_only_project_secret_reference(self):
        model = RUNTIME.model_settings({"XIAOBEI_MODEL_BASE_URL": "https://example.test/v1",
            "XIAOBEI_MODEL_ID": "gpt-6.1-sol", "XIAOBEI_MODEL_API_KEY": "test-secret-never-persist"})
        RUNTIME.initialize(self.state, self.seed, self.overlay, model)
        raw = (self.state / "openclaw.json").read_text()
        self.assertNotIn("test-secret-never-persist", raw)
        config = json.loads(raw)
        self.assertEqual(set(config["models"]["providers"]), {"weilv-custom"})
        self.assertEqual(config["models"]["providers"]["weilv-custom"]["apiKey"], "${XIAOBEI_MODEL_API_KEY}")
        self.assertEqual(config["agents"]["defaults"]["model"], {"primary": "weilv-custom/gpt-6.1-sol", "fallbacks": []})
        self.assertTrue(all(agent["model"]["primary"] == "weilv-custom/gpt-6.1-sol" for agent in config["agents"]["entries"].values()))
        before = (self.state / "openclaw.json").read_bytes()
        RUNTIME.initialize(self.state, self.seed, self.overlay, {"baseUrl": "https://changed.test/v1", "id": "different"})
        self.assertEqual((self.state / "openclaw.json").read_bytes(), before)

    def test_missing_partial_or_unsafe_model_settings_are_rejected(self):
        for values in ({}, {"XIAOBEI_MODEL_API_KEY": "test"},
            {"XIAOBEI_MODEL_BASE_URL": "http://example.test/v1", "XIAOBEI_MODEL_ID": "model", "XIAOBEI_MODEL_API_KEY": "test"},
            {"XIAOBEI_MODEL_BASE_URL": "https://user:pass@example.test/v1", "XIAOBEI_MODEL_ID": "model", "XIAOBEI_MODEL_API_KEY": "test"}):
            with self.assertRaises(ValueError):
                RUNTIME.model_settings(values)

    def test_foreign_nonempty_and_partial_states_are_rejected(self):
        sentinel = self.state / "do-not-touch"
        sentinel.write_text("existing data")
        with self.assertRaisesRegex(ValueError, "non-empty"):
            RUNTIME.initialize(self.state, self.seed, self.overlay)
        self.assertEqual(sentinel.read_text(), "existing data")
        partial = self.root / "partial"
        partial.mkdir()
        (partial / "openclaw.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "partial"):
            RUNTIME.initialize(partial, self.seed, self.overlay)

    def test_symlink_state_is_rejected(self):
        link = self.root / "state-link"
        link.symlink_to(self.state, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "real directory"):
            RUNTIME.initialize(link, self.seed, self.overlay)

    def test_compose_has_isolated_mounts_and_bounded_resources(self):
        compose = json.loads((self.overlay / "compose.json").read_text())
        service = compose["services"]["xiaobei"]
        self.assertEqual(service["cpus"], 1.5)
        self.assertEqual(service["mem_limit"], "3072m")
        self.assertEqual(service["cap_drop"], ["ALL"])
        self.assertNotIn("cap_add", service)
        self.assertTrue(service["read_only"])
        self.assertTrue(all(port.startswith("127.0.0.1:") for port in service["ports"]))
        self.assertTrue(all(mount["type"] == "volume" for mount in service["volumes"]))
        self.assertNotIn("network_mode", service)
        self.assertNotIn("pid", service)
        self.assertEqual(service["env_file"], ["./runtime.env"])
        self.assertNotIn("AWK_API_KEY", service["environment"])


if __name__ == "__main__":
    unittest.main()
