import csv
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from src.led_chain import load_rows, trace

ROOT = Path(__file__).resolve().parents[1]


def run_example(name):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "src/led_chain.py", "examples/" + name + ".csv"],
        cwd=ROOT, encoding="utf-8", capture_output=True,
    )


class ChainTests(unittest.TestCase):
    def test_order(self):
        proc = run_example("sequence")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rows = list(csv.DictReader(proc.stdout.splitlines()))
        self.assertEqual([r["ref"] for r in rows], ["LED3", "LED2", "LED1"])

    def test_broken(self):
        proc = run_example("broken")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("LED3 之后断链，网络 N1", proc.stderr)
        self.assertFalse(proc.stdout)

    def test_branch(self):
        proc = run_example("branch")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("N1 分叉至 LED2 和 LED1", proc.stderr)

    def test_loop(self):
        with self.assertRaisesRegex(ValueError, "环路"):
            trace([("LED1", "PA8", "N", 0, 0), ("LED2", "N", "PA8", 1, 0)])

    def test_disconnected(self):
        with self.assertRaisesRegex(ValueError, "未串入 LED2"):
            trace([("LED1", "PA8", "", 0, 0), ("LED2", "N", "", 1, 0)])

    def test_snapshot_zip(self):
        def record(kind, uid, data, ticket=1):
            meta = {"type": kind, "id": uid, "ticket": ticket}
            return json.dumps(meta) + "||" + json.dumps(data) + "|\n"

        def pad(pin, net, ticket=1):
            uid = json.dumps(["PAD_NET", "c", pin, "e" + pin])
            return record("PAD_NET", uid, {"padNet": net}, ticket)

        source = (
            record("DOCHEAD", "pcb", {"docType": "PCB"})
            + record("COMPONENT", "c", {"x": 25, "y": -31})
            + record("ATTR", "a", {"parentId": "c", "key": "Designator", "value": "LED9"})
            + pad("4", "PA8", 2) + pad("4", "OLD") + pad("2", "")
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "demo.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("demo.epru", source)
            self.assertEqual(trace(load_rows(path)), [("LED9", "PA8", "", 25, -31)])


if __name__ == "__main__":
    unittest.main()
