"""从单 PCB 快照或简化网表提取 WS2812C 串行灯珠顺序。"""
import argparse
import csv
import json
import re
import sys
import zipfile
from pathlib import Path


def read_snapshot(lines):
    """读取一个 PCB 块。多块工程可能包含增量历史，拒绝猜测其合并结果。"""
    active = found = False
    latest = {}
    for line in lines:
        if not line.strip():
            continue
        head, raw = line.rstrip("\r\n").removesuffix("|").split("||", 1)
        h = json.loads(head)
        kind = h["type"]
        if kind == "DOCHEAD":
            active = json.loads(raw)["docType"] == "PCB"
            if active and found:
                raise ValueError("仅支持单个 PCB 快照，请先导出单板工程")
            found |= active
        elif active and kind in {"COMPONENT", "ATTR", "PAD_NET", "DELETE_DOC"}:
            key = kind, h.get("id")
            ticket = h["ticket"]
            if key not in latest or ticket > latest[key][0]:
                latest[key] = ticket, json.loads(raw) if raw else None
    if not found:
        raise ValueError("文件中没有 PCB")
    components, names, nets = {}, {}, {}
    for (kind, uid), (_, body) in latest.items():
        if not body:
            continue
        if kind == "DELETE_DOC" and body.get("isDelete"):
            raise ValueError("PCB 已删除")
        if kind == "COMPONENT":
            components[uid] = body
        elif kind == "ATTR" and body["key"] == "Designator":
            names[body["parentId"]] = body["value"]
        elif kind == "PAD_NET":
            _, parent, pin, _ = json.loads(uid)
            nets[parent, str(pin)] = body["padNet"] or ""
    for uid, part in components.items():
        ref = names.get(uid) or ""
        if re.fullmatch(r"LED[0-9]+", ref):
            # 仅适用于本工程 WS2812C 的 4 脚输入、2 脚输出。
            if (uid, "4") not in nets or (uid, "2") not in nets:
                raise ValueError(f"{ref} 缺少 4 脚或 2 脚记录，请核对封装")
            yield ref, nets[uid, "4"], nets[uid, "2"], part["x"], part["y"]


def load_rows(path):
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            return [(r["ref"], r["din"], r["dout"], r.get("x", ""), r.get("y", ""))
                    for r in reader]
    if path.suffix.lower() == ".epru":
        with path.open(encoding="utf-8-sig") as stream:
            return list(read_snapshot(stream))
    if path.suffix.lower() != ".zip":
        raise ValueError("输入应为 .csv、.epru 或含单个 .epru 的 .zip 备份")
    with zipfile.ZipFile(path) as backup:
        entries = [f for f in backup.infolist() if f.filename.lower().endswith(".epru")]
        if len(entries) != 1:
            raise ValueError("备份中需要恰好一个 .epru 文件")
        with backup.open(entries[0]) as stream:
            return list(read_snapshot(line.decode("utf-8-sig") for line in stream))


def trace(rows, start="PA8"):
    inputs, outputs, refs = {}, {}, set()
    if not rows or not start:
        raise ValueError("缺少灯珠或输入网络")
    for ref, din, dout, x, y in rows:
        if not ref or ref in refs:
            raise ValueError(f"缺失或重复位号 {ref}")
        if not din or dout is None:
            raise ValueError(f"{ref} 数据引脚缺失或 DIN 悬空")
        if din in inputs:
            raise ValueError(f"{din} 分叉至 {inputs[din][0]} 和 {ref}")
        if dout and dout in outputs:
            raise ValueError(f"{dout} 同时由 {outputs[dout]} 和 {ref} 驱动")
        refs.add(ref)
        inputs[din] = (ref, din, dout, x, y)
        if dout:
            outputs[dout] = ref
    ordered, net = [], start
    while net:
        if net not in inputs:
            source = ordered[-1][0] if ordered else "起点"
            raise ValueError(f"{source} 之后断链，网络 {net} 找不到 DIN")
        row = inputs[net]
        if row[0] not in refs:
            raise ValueError(f"{row[0]} 处检测到环路")
        ordered.append(row)
        refs.remove(row[0])
        net = row[2]
    if refs:
        raise ValueError(f"{ordered[-1][0]} 后提前结束，未串入 " + ", ".join(sorted(refs)))
    return ordered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--start", default="PA8", help="接入首颗灯珠的网络名")
    args = parser.parse_args()
    try:
        ordered = trace(load_rows(args.input), args.start)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, zipfile.BadZipFile, csv.Error) as exc:
        parser.error(f"无法生成映射表：{exc}")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["index", "ref", "din", "dout", "x", "y"])
    for index, row in enumerate(ordered):
        writer.writerow([index, *row])


if __name__ == "__main__":
    main()
