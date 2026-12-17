"""全为构造数据，不需要 EDA 或真实工程。"""
import json
import math
import tempfile
import unittest
import zipfile
from pathlib import Path

from src.led_eda import build, MIL, parse, SIDES
from src.verify_eda import compare


def sample():
    rows = []

    def add(t, uid, **body):
        h = {"type": t, "ticket": len(rows)+1, "id": uid}
        rows.append(json.dumps(h)+"||"+json.dumps(body)+"|\n")

    nets = {"LED2": ["+5V", "N", "GND", "PA8"], "LED1": ["+5V", "", "GND", "N"],
            "C1": ["GND", "+5V"], "C2": ["GND", "+5V"], "R1": ["GND", "PA8"]}
    for fp, n in [("LED", 4), ("C", 2)]:
        add("DOCHEAD", fp, docType="FOOTPRINT", uuid=fp)
        for k in range(n):
            add("PAD", str(k), layerId=1, num=str(k+1), centerX=-30 if k < 2 else 30,
                centerY=0, padOffsetX=0, padOffsetY=0, hole=None, padAngle=0, specialPad=[],
                defaultPad={"padType": "RECT", "width": 10, "height": 10})
    add("DOCHEAD", "pcb", docType="PCB")
    add("CANVAS", "CANVAS", unit="mil")
    for ref, pins in nets.items():
        add("COMPONENT", ref, x=0, y=0, angle=0, layerId=1)
        for key, value in [("Designator", ref), ("Footprint", ref[:-1])]:
            add("ATTR", ref+key, key=key, value=value, parentId=ref, x=10, y=0, angle=0)
        for k, net in enumerate(pins):
            add("PAD_NET", json.dumps(["PAD_NET", ref, str(k+1), "pad"]), padNet=net)
    for i in range(SIDES):
        add("LINE", str(i), layerId=11, netName="")
    add("LINE", "old", layerId=1, netName="GND")
    for kind in ("POUR", "POURED", "VIA"):
        add(kind, "old", netName="GND")
    return "".join(rows), nets


class EdaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source, self.layout, self.out = [Path(tmp.name)/f for f in
                                             ("input.zip", "layout.csv", "study.epro2")]
        data, self.nets = sample()
        with zipfile.ZipFile(self.source, "w") as z:
            z.writestr("project2.json", "{}")
            z.writestr("source.epru", data)
        self.layout.write_text("index,ref,x_mm,y_mm,angle_deg,width_mm,height_mm\n"
                               "0,LED2,0,0,0,5,5\n0,C1,0,4,0,1.6,0.8\n"
                               "1,LED1,10,0,0,5,5\n1,C2,10,4,0,1.6,0.8\n")

    def test_roundtrip(self):
        original = self.source.read_bytes()
        build(self.source, self.layout, self.out)
        self.assertEqual(self.source.read_bytes(), original)
        with self.assertRaises(ValueError):
            build(self.source, self.layout, self.out)
        with zipfile.ZipFile(self.out) as z:
            pcb, _ = parse(z.read("study.epru").decode().splitlines(True))
        self.assertFalse(any(t in {"VIA", "POUR", "POURED"} for _, t, _, _ in pcb))
        lines = [b for _, t, _, b in pcb if t == "LINE"]
        self.assertEqual(len(lines), SIDES)
        for a, b in zip(lines, lines[1:]+lines[:1]):
            self.assertEqual((a["endX"], a["endY"]), (b["startX"], b["startY"]))
            self.assertAlmostEqual(math.hypot(a["startX"], a["startY"])*MIL, 40, places=5)
        self.assertEqual(next(b["x"] for _, t, _, b in pcb
                              if t == "ATTR" and b["value"] == "LED2"), -10)
        actual = {"title": "study", "parts": [], "lines": [b["layerId"] for b in lines],
                  "vias": 0, "pours": 0}
        for ref, (x, y) in zip(self.nets, [(0, 0), (10, 0), (0, 4), (10, 4), (56, 44)]):
            pads = [[str(i+1), n] for i, n in enumerate(self.nets[ref])]
            actual["parts"].append([ref, x/MIL, y/MIL, 180 if ref.startswith("LED") else 0, 1, pads])
        self.assertIn("5 个器件", compare(self.out, actual))
        actual["parts"][0][-1][0][1] = "bad"
        with self.assertRaisesRegex(ValueError, "焊盘网络"):
            compare(self.out, actual)

    def test_reject_bad_plan(self):
        original = self.layout.read_text()
        for before, after in [("LED2", "LED1"), ("C1,0,4", "C1,0,0"),
                              ("C2,10", "C2,nan"), ("C2,10", "C2,42"), ("C1", "C9")]:
            with self.subTest(after=after):
                self.layout.write_text(original.replace(before, after))
                with self.assertRaises(ValueError):
                    build(self.source, self.layout, self.out)
                self.assertFalse(self.out.exists())
