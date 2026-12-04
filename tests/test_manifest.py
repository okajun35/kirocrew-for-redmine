"""Checks on app.json and the bundled agent that the App Store review relies on (stdlib only)."""

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_PREFIX = "skill://{APP_ROOT}/"


def load(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return json.load(f)


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.app = load("app.json")
        self.agents = [(rel, load(rel)) for rel in self.app["agents"]]

    def test_on_shutdown_hook_is_declared_and_exists(self):
        target = self.app["backend"]["hooks"]["on_shutdown"]
        module, _, func = target.partition(":")
        path = os.path.join(ROOT, *module.split(".")) + ".py"
        self.assertTrue(os.path.isfile(path), path)
        with open(path, encoding="utf-8") as f:
            self.assertIn(f"async def {func}(", f.read())

    def test_mcp_server_version_matches_app_version(self):
        with open(os.path.join(ROOT, "mcp", "server.py"), encoding="utf-8") as f:
            self.assertIn(f'SERVER_VERSION = "{self.app["version"]}"', f.read())

    def test_agent_skill_resources_use_app_root_and_exist(self):
        found = 0
        for rel, agent in self.agents:
            for res in agent.get("resources") or []:
                if not res.startswith("skill://"):
                    continue
                found += 1
                # A fixed ~/.kiro/crew path breaks under a non-default data home.
                self.assertTrue(res.startswith(SKILL_PREFIX), f"{rel}: {res}")
                path = os.path.join(ROOT, *res[len(SKILL_PREFIX):].split("/"))
                self.assertTrue(os.path.isfile(path), f"{rel}: {res} -> {path}")
        self.assertGreater(found, 0)

    def test_every_bundled_skill_is_mapped_by_an_agent(self):
        mapped = {
            res[len(SKILL_PREFIX):].rsplit("/", 1)[0]
            for _, agent in self.agents
            for res in agent.get("resources") or []
            if res.startswith(SKILL_PREFIX)
        }
        self.assertEqual(set(self.app["skills"]), mapped)


if __name__ == "__main__":
    unittest.main()
