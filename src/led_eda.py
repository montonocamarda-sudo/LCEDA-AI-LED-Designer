"""用单板 V3 备份和布局表创建未布线的 5050 灯板研究副本。"""
import argparse
import csv
import io
import json
import math
import re
import zipfile
from pathlib import Path

if __package__:
    from .led_chain import read_snapshot, trace
else:
    from led_chain import read_snapshot, trace

MIL = 0.0254
SIDES = 180
DROP = {"LINE", "VIA", "POUR", "POURED", "ELE_PLACEHOLDER"}
KEEP = set(("CANVAS LAYER META ACTIVE_LAYER RULE_TEMPLATE PRIMITIVE SILK_OPTS "
            "PREFERENCE LAYER_PHYS RULE PANELIZE NET RULE_SELECTOR COMPONENT PAD_NET ATTR").split())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_plan(path, order):
    plan = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            k, ref = int(r["index"]), r["ref"]
            require(0 <= k < len(order) and ref in (order[k], f"C{k+1}"),
                    f"{ref} 与原工程灯序或电容编号不符")
            require(ref not in plan, f"{ref} 重复")
            values = tuple(float(r[key]) for key in
                           ("x_mm", "y_mm", "angle_deg", "width_mm", "height_mm"))
            require(all(map(math.isfinite, values)), "无效坐标")
            require(values[3:] == ((5, 5) if ref.startswith("LED") else (1.6, 0.8)),
                    f"{ref} 本体尺寸不匹配")
            # 该 5050 封装的 DIN 在右侧、DOUT 在左侧，输出沿路径切向。
            plan[ref] = (*values[:2], (values[2] + (180 if ref.startswith("LED") else 0)) % 360)
    require(len(plan) == 2 * len(order), "需要每灯一个对应电容")
    return plan


def parse(lines):
    pcb, footprints, section = [], {}, None
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        head, raw = line.rstrip("\r\n").removesuffix("|").split("||", 1)
        h = json.loads(head)
        t = h["type"]
        if t == "DOCHEAD":
            doc = json.loads(raw)
            section = None
            if doc["docType"] == "PCB":
                require(not pcb, "仅支持单板快照")
                section = pcb
            elif doc["docType"] == "FOOTPRINT":
                section = footprints.setdefault(doc["uuid"], [])
        elif section is not None:
            section.append((i, t, h, json.loads(raw) if raw else None))
    require(pcb, "找不到 PCB")
    return pcb, footprints


def envelope(ref, footprint):
    """以本体和实际矩形焊盘的保守外接矩形作初筛，单位 mm。"""
    led = ref.startswith("LED")
    w, h = (2.5, 2.5) if led else (0.8, 0.4)
    pins = {}
    for _, t, _, p in footprint:
        if t != "PAD":
            continue
        require(p and p["layerId"] == 1 and not p["hole"] and not p["padAngle"],
                f"{ref} 需要顶层无孔、无旋转焊盘")
        pad = p["defaultPad"]
        require(pad["padType"] == "RECT" and not p["specialPad"], "仅支持矩形焊盘")
        num = str(p["num"])
        require(num not in pins, f"{ref} 焊盘号重复")
        pins[num] = p["centerX"]
        # 使用长边覆盖相对旋转和微小偏移
        radius = math.hypot(pad["width"], pad["height"]) / 2
        w = max(w, (abs(p["centerX"]) + abs(p["padOffsetX"]) + radius) * MIL)
        h = max(h, (abs(p["centerY"]) + abs(p["padOffsetY"]) + radius) * MIL)
    require(set(pins) == set("1234" if led else "12"), f"{ref} 焊盘数或编号异常")
    if led:
        require(pins["2"] < 0 < pins["4"], f"{ref} 数据焊盘方向不符")
    return w, h


def check_space(plan, sizes, diameter):
    require(10 <= diameter <= 2000, "请检查圆板直径")
    boxes = []
    gap = edge = math.inf
    for ref, (x, y, angle) in plan.items():
        w, h = sizes[ref]
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        axes = [(c, s), (-s, c)]
        corners = [(x+a*c-b*s, y+a*s+b*c) for a in (-w, w) for b in (-h, h)]
        margin = diameter/2 * math.cos(math.pi/SIDES) - max(math.hypot(*p) for p in corners)
        require(margin >= 0.5, f"{ref} 距板边不足 0.5 mm")
        edge = min(edge, margin)
        for name, other, points in boxes:
            def separation(axis):
                u, v = axis
                left = [a*u+b*v for a, b in corners]
                right = [a*u+b*v for a, b in points]
                return max(min(left)-max(right), min(right)-max(left))
            dist = max(map(separation, axes + other))
            require(dist >= 0.15, f"{name} 和 {ref} 焊盘包络间距不足 0.15 mm")
            gap = min(gap, dist)
        boxes.append((ref, axes, corners))
    return gap, edge


def rewrite(lines, plan, diameter):
    pcb, footprints = parse(lines)
    attrs, parts, pins, outline, seen = {}, {}, {}, [], set()
    for i, t, head, b in pcb:
        key = t, head["id"]
        require(t in KEEP | DROP and key not in seen, f"不支持的图元或增量记录 {t}")
        seen.add(key)
        if t in DROP:
            lines[i] = ""
            if t == "LINE" and b and b["layerId"] == 11 and not b["netName"]:
                outline.append((i, head, b))
            continue
        if t == "RULE_SELECTOR" and not b:
            continue
        require(b and not b.get("locked") or t == "LAYER", f"缺失或锁定的 {t}")
        if t == "PANELIZE":
            require(not b["on"], "暂不支持拼板")
        elif t == "CANVAS":
            require(b["unit"] == "mil", "需要 mil 快照")
        elif t == "ATTR":
            attrs.setdefault(b["parentId"], {})[b["key"]] = b["value"]
        elif t == "COMPONENT":
            parts[head["id"]] = b
        elif t == "PAD_NET":
            _, parent, pin, _ = json.loads(head["id"])
            pins[parent, str(pin)] = b["padNet"]
    names = {uid: attrs[uid]["Designator"] for uid in parts}
    require(len(set(names.values())) == len(parts) and plan.keys() <= set(names.values()),
            "位号缺失或重复")
    sizes, targets = {}, {}
    parked = 0
    for uid, ref in names.items():
        if ref in plan:
            require(parts[uid]["layerId"] == 1, f"{ref} 不在顶层")
            led = ref.startswith("LED")
            power, ground = ("1", "3") if led else ("2", "1")
            require((pins[uid, power], pins[uid, ground]) == ("+5V", "GND"),
                    f"{ref} 电源网络不符")
            sizes[ref] = envelope(ref, footprints[attrs[uid]["Footprint"]])
            x, y, angle = plan[ref]
        else:
            x = diameter/2 + 16 + 22*(parked//5)
            y, angle = 22*(2-parked%5), parts[uid]["angle"]
            parked += 1
        targets[uid] = round(x/MIL, 4), round(y/MIL, 4), round(angle, 4)
    gap, edge = check_space(plan, sizes, diameter)

    def put(i, head, b):
        def dump(o):
            return json.dumps(o, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        lines[i] = dump(head) + "||" + dump(b) + "|\n"

    # 复用原有板框线段的 ID 和 ticket，不猜测增量日志的新编号。
    require(len(outline) >= SIDES, f"需要至少 {SIDES} 段原板框直线")
    radius = diameter / (2*MIL)
    vertices = [(round(radius*math.cos(math.tau*k/SIDES), 4),
                 round(radius*math.sin(math.tau*k/SIDES), 4)) for k in range(SIDES)]
    for k, (i, head, b) in enumerate(outline[:SIDES]):
        b["startX"], b["startY"] = vertices[k]
        b["endX"], b["endY"] = vertices[(k+1) % SIDES]
        put(i, head, b)
    for i, t, head, b in pcb:
        if t == "ATTR":
            uid = b["parentId"]
            old = parts[uid]
            x, y, angle = targets[uid]
            delta = angle - old["angle"]
            if b["x"] is not None and b["y"] is not None:
                u, v = b["x"] - old["x"], b["y"] - old["y"]
                c, s = math.cos(math.radians(delta)), math.sin(math.radians(delta))
                b.update(x=round(x+u*c-v*s, 4), y=round(y+u*s+v*c, 4))
            b["angle"] = round((b["angle"]+delta) % 360, 4)
            put(i, head, b)
        elif t == "COMPONENT":
            x, y, angle = targets[head["id"]]
            put(i, head, dict(b, x=x, y=y, angle=angle))
    return targets, parked, gap, edge


def build(source, layout, out, diameter=80, start="PA8"):
    require(out.suffix.lower() == ".epro2" and not out.exists(), "请使用全新的 .epro2 文件名")
    with zipfile.ZipFile(source) as z:
        entries = z.namelist()
        docs = [n for n in entries if n.endswith(".epru")]
        require(len(docs) == 1 and len(set(entries)) == len(entries) and
                all(n in docs + ["project2.json"] or re.fullmatch(r"IMAGE/[\w. -]*", n)
                    for n in entries), "仅支持单个 epru 和 project2.json 的 V3 备份")
        lines = z.read(docs[0]).decode("utf-8-sig").splitlines(keepends=True)
        order = [row[0] for row in trace(read_snapshot(lines), start)]
        plan = read_plan(layout, order)
        targets, parked, gap, edge = rewrite(lines, plan, diameter)
        meta = json.loads(z.read("project2.json"))
        meta["title"] = out.stem
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dest:
            for n in entries:
                if n.startswith("IMAGE/"):
                    dest.writestr(n, z.read(n))
            dest.writestr("project2.json", json.dumps(meta, ensure_ascii=False))
            dest.writestr(out.stem+".epru", "".join(lines))
    with zipfile.ZipFile(buf) as z:
        saved = z.read(out.stem+".epru").decode().splitlines(keepends=True)
        require(z.testzip() is None and [r[0] for r in trace(read_snapshot(saved), start)] == order,
                "回读灯序错误")
        pcb, _ = parse(saved)
        check = {h["id"]: (b["x"], b["y"], b["angle"]) for _, t, h, b in pcb if t == "COMPONENT"}
        require(check == targets, "器件坐标回读失败")
    with out.open("xb") as f:
        f.write(buf.getvalue())
    return f"已回读 {len(check)} 个器件，布局 {len(plan)} 个，板外暂存 {parked} 个。包络间距 {gap:.3f} mm，板边 {edge:.3f} mm。未布线。"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("layout", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--diameter", type=float, default=80)
    p.add_argument("--start", default="PA8")
    try:
        print(build(**vars(p.parse_args())))
    except (ValueError, KeyError, TypeError, OSError, csv.Error, zipfile.BadZipFile) as exc:
        p.error(str(exc))
