"""赛博蚊香 40 灯板专用的双层布线实验。输入为 led_eda.py 产生的空布线副本。"""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import zipfile

import cv2
import numpy as np
import pyastar2d
from shapely import Point, Polygon, LineString, box
from shapely.affinity import rotate, translate

if __package__:
    from .led_eda import parse, MIL, require
else:
    from led_eda import parse, MIL, require


# 板底控制区，mm。H2 保留在底面。USB 插口朝 -Y。
CONTROL = {
    "U2": (-6, -45.5, 0), "H2": (-9, -53, 0), "USB2": (8, -53.6, 0),
    "LDO1": (6, -44, 0), "R3": (11, -49, 0), "R4": (5, -49, 180),
    "R5": (-13, -46, 270), "R6": (-2, -54, 0), "C45": (-2, -52, 0),
    "C41": (10, -45, 180), "C42": (1, -47, 0),
    "C43": (-7, -52, 0), "C44": (2, -43, 180),
}
GRID = 0.1


def mil(x):
    return round(x / MIL, 4)


def outline():
    arc = [(40*math.cos(math.radians(t)), 40*math.sin(math.radians(t)))
           for t in range(-66, 247, 2)]
    return arc + [(-15.5, -55.5), (-14, -57), (14, -57), (15.5, -55.5)]


def prepare(lines):
    pcb, fps = parse(lines)
    refs, footprints, nets, parts = {}, {}, {}, {}
    for _, t, head, b in pcb:
        if t == "ATTR" and b["key"] in ("Designator", "Footprint"):
            (refs if b["key"] == "Designator" else footprints)[b["parentId"]] = b["value"]
        if t == "PAD_NET":
            _, uid, pin, pid = json.loads(head["id"])
            nets[uid, pid] = b["padNet"] or ""
        if t == "COMPONENT":
            parts[head["id"]] = b
        require(t not in ("VIA", "POUR", "POURED", "ARC") and
                (t != "LINE" or b["layerId"] == 11), "仅接受未布线副本")
    require(len(parts) == len(refs) == 93 and set(refs.values()) == set(CONTROL) |
            {f"{prefix}{i+1}" for prefix in ("LED", "C") for i in range(40)}, "不是本例的 93 器件板")
    pads = []
    for uid, b in parts.items():
        ref = refs[uid]
        require(not b["locked"] and b["layerId"] == (2 if ref == "H2" else 1), f"{ref} 面别或锁定状态不符")
        if ref in CONTROL:
            require(b["x"]*MIL > 40, f"{ref} 不在暂存区")
            x, y, a = CONTROL[ref]
            b.update(x=mil(x), y=mil(y), angle=a)
        elif math.hypot(b["x"], b["y"])*MIL > 38:
            raise ValueError("仅支持直径 80 mm 的示例灯区")
        a, x, y = b["angle"], b["x"]*MIL, b["y"]*MIL
        for _, t, h, p in fps[footprints[uid]]:
            if t != "PAD":
                continue
            require(p and not p["padAngle"] and p["layerId"] in (1, 12), "不支持的焊盘")
            pad = p["defaultPad"]
            u, v = p["centerX"]*MIL, p["centerY"]*MIL
            w, height = pad["width"]*MIL/2, pad["height"]*MIL/2
            rect = box(u-w, v-height, u+w, v+height)
            shape = translate(rotate(rect, a, origin=(0, 0)), x, y)
            layer = 0 if p["layerId"] == 12 else b["layerId"]
            pads.append((ref, p["num"], nets[uid, h["id"]], layer, shape))
    require(len(pads) == 325, "焊盘数量有变")
    check = {(r, num): net for r, num, net, _, _ in pads}
    require(check["U2", "29"] == "PA8" and check["USB2", "B9"] == "+5V" and
            check["H2", "3"] == "PA13/SWDIO" and check["LDO1", "5"] == "VCC",
            "主控、USB、调试口或稳压器网络不同")
    return pcb, parts, pads


class Router:
    """按网动态栅格化异网障碍。仅输出走线及过孔，不修改规则。"""
    def __init__(self, pads):
        self.pads = pads
        self.tracks, self.vias, self.failed = [], [], []
        self.boundary = Polygon(outline())
        self.obs = []
        self.groups = defaultdict(list)
        for ref, num, net, layer, shape in pads:
            require(self.boundary.buffer(-0.15).contains(shape), f"{ref}.{num} 超出板框")
            for other, side, geom in self.obs:
                if (not side or not layer or side == layer) and other != net:
                    require(shape.distance(geom) >= 0.12, f"{ref}.{num} 与异网焊盘过近")
            self.obs.append((net, layer, shape))
            if net:
                self.groups[net].append((shape.centroid.coords[0], layer, ref, num))

    @staticmethod
    def grid(xy):
        return np.rint(np.array(xy)/GRID).astype(np.int32)

    def mask(self, net, layer, width, bounds, via=False):
        lo, hi = bounds
        mask = np.zeros(tuple((hi-lo+1)[::-1]), np.uint8)
        def paint(poly, color):
            if not poly.is_empty:
                cv2.fillPoly(mask, [self.grid(poly.exterior.coords)-lo], color)
        paint(self.boundary.buffer(-width/2-0.36), 1)
        roi = box(*(lo*GRID-1), *(hi*GRID+1))
        for other, side, g in self.obs:
            if not via and (other == net or (side and side != layer)):
                continue
            if not roi.intersects(g):
                continue
            gap = 0.18 if via else 0.16
            paint(g.buffer(width/2 + gap, quad_segs=4), 0)
        return mask

    def path(self, net, layer, a, b, width, margin):
        start, end = self.grid(a), self.grid(b)
        low = np.minimum(start, end)-margin
        high = np.maximum(start, end)+margin
        mask = self.mask(net, layer, width, (low, high))
        s, t = tuple((start-low)[::-1]), tuple((end-low)[::-1])
        if not (mask[s] and mask[t]):
            return None
        d = cv2.distanceTransform(mask, cv2.DIST_L2, 3)
        weights = np.where(mask, 1+0.6/(1+d), np.inf).astype(np.float32)
        points = pyastar2d.astar_path(weights, s, t, allow_diagonal=True)
        if points is None or len(points) < 2:
            return None
        points = (points[:, ::-1]+low)*GRID
        raw = LineString(points)
        for tol in (0.18, 0.08, 0.001):
            path = raw.simplify(tol)
            if all(other == net or (side and side != layer) or
                   path.distance(g) >= width/2+0.14 for other, side, g in self.obs):
                return path
        return None

    def connect(self, net, layer, a, b, widths):
        for width in widths:
            for margin in (20, 95):
                path = self.path(net, layer, a, b, width, margin)
                if path is not None:
                    self.tracks.append((net, layer, width, list(path.coords)))
                    self.obs.append((net, layer, path.buffer(width/2, quad_segs=8)))
                    return True
        return False

    def escape(self, net, point, layer, toward):
        p = self.grid(point)
        low, high = p-35, p+35
        mask = self.mask(net, 0, 0.61, (low, high), True)
        loc = (np.argwhere(mask)[:, ::-1]+low)*GRID
        rank = np.linalg.norm(loc-point, axis=1) + 0.48*np.linalg.norm(loc-toward, axis=1)
        for n in np.argsort(rank)[:180]:
            xy = tuple(loc[n])
            if self.connect(net, layer, point, xy, (0.32, 0.18)):
                self.vias.append((net, xy))
                self.obs.append((net, 0, Point(xy).buffer(0.305)))
                return xy
        return None

    def run(self):
        # 先布短数据线，再给底面调试口及地焊盘引出过孔。
        for net, group in self.groups.items():
            if net in ("GND", "+5V", "VCC"):
                continue
            if len(group) != 2 and net != "NRST":
                raise ValueError(f"{net} 连接数量异常")
            self.tree(net, group, (0.24, 0.18))
        ground = []
        first = [q for q in self.groups["GND"] if q[2:] == ("U2", "8")]
        require(len(first) == 1, "需核对 U2 地焊盘")
        others = sorted((q for q in self.groups["GND"] if q not in first), key=lambda q: q[2] != "U2")
        for i, (xy, layer, ref, num) in enumerate(first+others):
            if i == 1:
                self.tree("VCC", self.groups["VCC"], (0.32, 0.18))
            end = self.escape("GND", xy, 1, xy) if layer == 1 else xy
            if end is None:
                self.failed.append(("GND", ref, num))
            else:
                ground.append((end, 2, ref, num))
        self.tree("+5V", self.groups["+5V"], (0.75, 0.45, 0.25))
        self.tree("GND", ground, (0.65, 0.4, 0.2), 2)
        return self

    def tree(self, net, group, widths, layer=1):
        require(len(group) > 1, f"{net} 缺少端点")
        done, todo = [group[0]], list(group[1:])
        while todo:
            _, a, b = min((math.dist(a[0], b[0]), a, b) for a in done for b in todo)
            todo.remove(b)
            done.append(b)
            start, end = a[0], b[0]
            if a[1] and a[1] != layer:
                start = self.escape(net, start, a[1], end)
            if b[1] and b[1] != layer:
                end = self.escape(net, end, b[1], a[0])
            if start is None or end is None or not self.connect(net, layer, start, end, widths):
                if layer == 1 and start and end:
                    via_a = self.escape(net, start, 1, end)
                    via_b = self.escape(net, end, 1, start)
                    if via_a and via_b and self.connect(net, 2, via_a, via_b, widths):
                        continue
                self.failed.append((net, a[2:], b[2:]))


def records(router):
    vertices = outline()
    for i, a in enumerate(vertices):
        b = vertices[(i+1) % len(vertices)]
        yield "LINE", dict(partitionId="", groupId=0, netName="", layerId=11,
                           startX=mil(a[0]), startY=mil(a[1]), endX=mil(b[0]), endY=mil(b[1]),
                           width=8, locked=False, zIndex=-1)
    for net, layer, width, path in router.tracks:
        for a, b in zip(path, path[1:]):
            yield "LINE", dict(partitionId="", groupId=0, netName=net, layerId=layer,
                               startX=mil(a[0]), startY=mil(a[1]), endX=mil(b[0]), endY=mil(b[1]),
                               width=mil(width), locked=False, zIndex=-1)
    for net, (x, y) in router.vias:
        yield "VIA", dict(partitionId="", groupId=0, netName=net, ruleName="",
                          centerX=mil(x), centerY=mil(y), holeDiameter=12.0078,
                          viaDiameter=24.0158, viaType="NORMAL", topSolderExpansion=None,
                          bottomSolderExpansion=None, locked=False, unusedInnerLayers=[])


def generate(source, dest):
    require(dest.suffix == ".epro2" and not dest.exists(), "请指定全新的 epro2 文件名")
    with zipfile.ZipFile(source) as z:
        meta = json.loads(z.read("project2.json"))
        lines = z.read(meta["title"]+".epru").decode().splitlines(keepends=True)
    pcb, parts, pads = prepare(lines)
    router = Router(pads).run()
    print(f"路径 {len(router.tracks)}，过孔 {len(router.vias)}，待处理 {len(router.failed)}", router.failed)
    if router.failed:
        return router

    def pack(h, b):
        return "||".join(json.dumps(o, ensure_ascii=False, separators=(",", ":")) for o in (h, b))+"|\n"
    for i, kind, head, b in pcb:
        if kind == "LINE":
            lines[i] = ""
        if kind == "COMPONENT":
            lines[i] = pack(head, b)
        if kind == "ATTR":
            if b["x"] is not None:
                b.update(x=parts[b["parentId"]]["x"], y=parts[b["parentId"]]["y"],
                         keyVisible=False, valueVisible=False)
            lines[i] = pack(head, b)
    end = pcb[-1][0]
    ticket = max(h["ticket"] for _, _, h, _ in pcb)
    for k, (kind, b) in enumerate(records(router), 1):
        lines[end] += pack(dict(type=kind, ticket=ticket+k, id=f"ae40{k:012x}"), b)
    meta["title"] = dest.stem
    with zipfile.ZipFile(dest, "x", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project2.json", json.dumps(meta, ensure_ascii=False))
        z.writestr(dest.stem+".epru", "".join(lines))
    return router


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("dest", type=Path)
    a = p.parse_args()
    result = generate(a.source, a.dest)
    if result.failed:
        raise SystemExit(2)
