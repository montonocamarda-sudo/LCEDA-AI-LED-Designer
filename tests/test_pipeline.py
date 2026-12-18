"""公开案例重放，不调用外部模型或在线 EDA。"""
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from src.agent import run
from src.firmware import generate
from src.folder_chain import read_project

ROOT = Path(__file__).resolve().parents[1]


class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def test_host_replay(self):
        cases = json.loads((ROOT/"examples/host.json").read_text(encoding="utf-8"))
        for case in cases:
            name, plan = case["case"], case["plan"]
            with self.subTest(case=name):
                dest = self.out/name
                p = subprocess.run([sys.executable, "-X", "utf8", "src/agent.py",
                                    "--json", json.dumps(plan), str(dest)], cwd=ROOT,
                                   capture_output=True, text=True, encoding="utf-8",
                                   env={**os.environ, "PYTHONUTF8": "1"})
                self.assertEqual(p.returncode, case["exit"], p.stderr)
                if p.returncode == 0:
                    with (dest/"layout.csv").open(encoding="utf-8") as stream:
                        rows = list(csv.DictReader(stream))
                    self.assertEqual(len(rows), plan["count"]*2)
                    self.assertTrue((dest/"preview.html").exists())
                    if name.startswith("ring"):
                        self.assertEqual(float(rows[0]["y_mm"]), plan["radius"])
                else:
                    self.assertFalse(dest.exists())
                    self.assertIn("22 处冲突" if name == "dense" else "需要补充", p.stderr)

    def test_agent_refuses_unknown_fields(self):
        with self.assertRaises(ValueError):
            run({"shape": "ring", "count": 24, "out": "ignored"}, self.out/"ignore")

    def test_firmware(self):
        dest = self.out/"firmware"
        ids = generate(ROOT/"examples/sequence.csv", dest)
        self.assertEqual(ids, [3, 2, 1])
        self.assertIn("{3, 2, 1}", (dest/"chase.c").read_text(encoding="ascii"))
        with (dest/"expected.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["ref"] for r in rows], ["LED3", "LED2", "LED1", "OFF"])
        with self.assertRaises(FileExistsError):
            generate(ROOT/"examples/sequence.csv", dest)

    def test_bad_net_no_firmware(self):
        dest = self.out/"bad"
        with self.assertRaises(ValueError):
            generate(ROOT/"examples/broken.csv", dest)
        self.assertFalse(dest.exists())

    def test_folder(self):
        folder = self.out/"pcb"
        folder.mkdir()
        index = self.out/"test.eprj3"
        index.write_text("{}")
        data = []
        def add(kind, uid, b):
            data.append(json.dumps({"type": kind, "id": uid})+"||"+json.dumps(b)+"|")
        add("COMPONENT", "a", {"x": 1, "y": 2})
        add("ATTR", "d", {"parentId": "a", "key": "Designator", "value": "LED9"})
        for pin, net in [("4", "PA8"), ("2", "")]:
            add("PAD_NET", json.dumps(["PAD_NET", "a", pin, "x"]), {"padNet": net})
        (folder/"one.epcb2").write_text("\n".join(data))
        self.assertEqual(read_project(index), [("LED9", "PA8", "", 1, 2)])
        (folder/"two.epcb2").touch()
        with self.assertRaises(ValueError):
            read_project(index)


try:
    from src.route40 import Router, box, outline, Polygon
except ModuleNotFoundError as exc:
    if exc.name not in ("cv2", "shapely", "pyastar2d", "numpy"):
        raise
    Router = None


@unittest.skipUnless(Router, "需安装布线可选依赖")
class RoutingTests(unittest.TestCase):
    def test_detour(self):
        wall = box(-1, -3, 1, 3)
        router = Router([("R1", "1", "other", 1, wall)])
        self.assertTrue(router.connect("a", 1, (-4, 0), (4, 0), (0.25,)))
        self.assertGreaterEqual(router.obs[-1][2].distance(wall), 0.139)
        self.assertTrue(Polygon(outline()).is_valid)

    def test_blocked_pad(self):
        with self.assertRaises(ValueError):
            Router([("R1", "1", "N", 1, box(0, 0, 1, 1)),
                    ("R1", "2", "M", 1, box(1, 0, 2, 1))])
