"""只读检查 V3 文件夹工程中单个 pcb/*.epcb2 的灯序。"""
import argparse
import csv
import json
from pathlib import Path
import sys

if __package__:
    from .led_chain import read_snapshot, trace
else:
    from led_chain import read_snapshot, trace


def read_project(path, start="PA8"):
    if path.suffix.lower() == ".eprj3":
        if not path.is_file() or not isinstance(json.loads(path.read_text(encoding="utf-8-sig")), dict):
            raise ValueError("无效的工程索引")
        files = list((path.parent/"pcb").glob("*.epcb2"))
        if len(files) != 1:
            raise ValueError("请指定单独的 .epcb2 文件")
        path = files[0]
    if path.suffix.lower() != ".epcb2":
        raise ValueError("请选择 .eprj3 或 .epcb2 文件")
    lines = path.read_text(encoding="utf-8-sig").split("\n")
    # 独立板文件可能省略 DOCHEAD，部分宿主导出的记录也没有 ticket。
    normalized = []
    for i, s in enumerate(lines, 1):
        if not s.strip():
            continue
        head, b = s.split("||", 1)
        h = json.loads(head)
        h.setdefault("ticket", i)
        normalized.append(json.dumps(h)+"||"+b)
    if normalized and json.loads(normalized[0].split("||", 1)[0])["type"] != "DOCHEAD":
        normalized.insert(0, '{"type":"DOCHEAD"}||{"docType":"PCB"}|')
    return trace(list(read_snapshot(normalized)), start)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--start", default="PA8")
    a = p.parse_args()
    try:
        rows = read_project(a.path, a.start)
        w = csv.writer(sys.stdout, lineterminator="\n")
        w.writerow(["index", "ref", "din", "dout", "x", "y"])
        for i, row in enumerate(rows):
            w.writerow([i, *row])
    except (OSError, KeyError, ValueError, TypeError) as exc:
        p.error(str(exc))
