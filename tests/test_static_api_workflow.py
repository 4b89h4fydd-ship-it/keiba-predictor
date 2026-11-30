import re
import unittest
from pathlib import Path


class StaticApiWorkflowTests(unittest.TestCase):
    def test_result_ingest_completion_triggers_payload_follow_up(self):
        workflow = (Path(__file__).parents[1] / ".github/workflows/arvexq-static-api.yml").read_text(
            encoding="utf-8"
        )
        trigger = re.search(
            r"(?ms)^  workflow_run:\n(?P<section>.*?)(?=^  [\w-]+:|\Z)",
            workflow,
        )
        self.assertIsNotNone(trigger, "static API workflow must define workflow_run")
        section = trigger.group("section")
        workflows = re.search(r"(?m)^\s+workflows:\s*\[(.*?)\]\s*$", section)
        self.assertIsNotNone(workflows, "workflow_run must list upstream workflows")
        names = re.findall(r'"([^"]+)"', workflows.group(1))
        self.assertIn("ARVEXQ Result Ingest", names)
        self.assertRegex(section, r"(?m)^\s+types:\s*\[completed\]\s*$")


if __name__ == "__main__":
    unittest.main()
