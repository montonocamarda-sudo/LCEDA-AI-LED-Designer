"""只读比较双板导出文件和当前编辑器，运行嘉立创严格 DRC。"""
from argparse import ArgumentParser
from collections import Counter
import json
import math
from pathlib import Path
import urllib.request
import zipfile

if __package__:
    from .led_chain import trace, read_snapshot
    from .led_eda import require, parse
else:
    from led_chain import trace, read_snapshot
    from led_eda import require, parse


def board(path, title):
    with zipfile.ZipFile(path) as z:
        require(z.testzip() is None, "校验失败")
        doc, boards = [], []
        for line in z.read(json.loads(z.read("project2.json"))["title"]+".epru").decode("utf-8-sig").split("\n"):
            if not line.strip():
                continue
            head, body = line.removesuffix("|").split("||", 1)
            t = json.loads(head)["type"]
            if t == "DOCHEAD":
                doc = []
                if json.loads(body)["docType"] == "PCB":
                    boards.append(doc)
            doc.append(line)
    docs = [d for d in boards if any(json.loads(s.split("||", 1)[0])["type"] == "META" and
            json.loads(s.removesuffix("|").split("||", 1)[1])["title"] == title for s in d)]
    require(len(docs) == 1, "未找到唯一指定 PCB")
    pcb, _ = parse(docs[0])
    order = trace(list(read_snapshot(docs[0])))
    names = {b["parentId"]: b["value"] for _, t, _, b in pcb
             if t == "ATTR" and b["key"] == "Designator"}
    require(len(names) == len(set(names.values())), "位号重复")
    parts, pads, counts = {}, [], Counter()
    for _, t, h, b in pcb:
        if t == "COMPONENT":
            parts[names[h["id"]]] = (b["x"], b["y"], b["angle"], b["layerId"])
        if t == "PAD_NET":
            _, parent, num, _ = json.loads(h["id"])
            pads.append((names[parent], str(num), b["padNet"] or ""))
        if t == "LINE":
            counts["outline" if b["layerId"] == 11 else "tracks"] += 1
        if t == "VIA":
            counts["vias"] += 1
    return parts, sorted(pads), [r[0] for r in order], counts


def live(title):
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get(path, data=None):
        req = urllib.request.Request("http://127.0.0.1:49620/"+path,
                                     json.dumps(data).encode() if data else None,
                                     {"Content-Type": "application/json"})
        with client.open(req, timeout=50) as response:
            return json.load(response)

    h = get("health")
    require(h["service"] == "easyeda-bridge" and h["edaWindowCount"] == 1, "需连接单个编辑器")
    code = """
const d=await eda.dmt_SelectControl.getCurrentDocumentInfo();
const pcbs=await eda.dmt_Pcb.getAllPcbsInfo();
if (!pcbs.some(x=>x.uuid===d.uuid && x.name===TITLE && x.parentProjectUuid===d.parentProjectUuid))
    throw Error('请打开指定的验证板');
const parts=(await eda.pcb_PrimitiveComponent.getAll()).map(c=>[
  c.getState_Designator(), c.getState_X(), c.getState_Y(), c.getState_Rotation(),
  c.getState_Layer(), (c.getState_Pads()||[]).map(p=>[p.padNumber,p.net||''])]);
const lines=await eda.pcb_PrimitiveLine.getAll();
const outline=lines.filter(l=>l.getState_Layer()===11).length;
const vias=(await eda.pcb_PrimitiveVia.getAll()).length;
const ok=await eda.pcb_Drc.check(true,false,false);
const errors=(await eda.pcb_Drc.check(true,false,true)).map(e=>[e.name,e.count]);
if ((await eda.dmt_SelectControl.getCurrentDocumentInfo()).tabId!==d.tabId) throw Error('活动板变动');
return {parts,counts:{outline,tracks:lines.length-outline,vias},ok,errors,
        version:await eda.sys_Environment.getEditorCurrentVersion()};
""".replace("TITLE", json.dumps(title))
    reply = get("execute", {"windowId": h["activeWindowId"], "code": code})
    require(reply["success"] and reply["windowId"] == h["activeWindowId"], "实读失败")
    return reply["result"]


def verify(path, title, offline=False):
    parts, pads, order, counts = board(path, title)
    ref_parts, ref_pads, ref_order, _ = board(path, "PCB1")
    require(title != "PCB1" and parts.keys() == ref_parts.keys() and
            pads == ref_pads and order == ref_order, "两板位号、网络或灯序不一致")
    require(len(order) == 40 and len(parts) == 93 and len(pads) == 325 and
            counts["tracks"] > 0 and counts["vias"] > 0, "不符合 40 灯双板样例")
    report = dict(leds=len(order), components=len(parts), pad_records=len(pads), **counts)
    if not offline:
        host = live(title)
        require(host["counts"] == counts, "板框、线路或过孔数量有变化")
        actual = []
        for ref, x, y, angle, side, pins in host["parts"]:
            u, v, rot, layer = parts.pop(ref)
            require(math.hypot(x-u, y-v) <= 0.001 and
                    abs(math.remainder(angle-rot, 360)) <= 0.001 and side == layer, f"{ref} 位置不一致")
            actual.extend((ref, str(pin), net) for pin, net in pins)
        require(not parts and sorted(actual) == pads, "焊盘网络不一致")
        report.update(editor=host["version"], strict=host["ok"], errors=host["errors"])
    print(json.dumps(report, ensure_ascii=False))
    return offline or (report["strict"] is True and not report["errors"])


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("--title", default="AI-Routed-40")
    p.add_argument("--offline", action="store_true", help="仅比较文件内容，跳过实读及 DRC")
    a = p.parse_args()
    try:
        if not verify(a.path, a.title, a.offline):
            raise SystemExit(2)
    except (ValueError, KeyError, TypeError, OSError, zipfile.BadZipFile) as exc:
        p.error(str(exc))
