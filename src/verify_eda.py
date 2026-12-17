"""经本机 easyeda-bridge 只读比对活动 PCB 和布局副本。"""
import argparse
import collections
import json
import math
import urllib.request
import zipfile
from pathlib import Path

if __package__:
    from .led_eda import parse, require, SIDES
else:
    from led_eda import parse, require, SIDES


QUERY = """
const project = await eda.dmt_Project.getCurrentProjectInfo();
const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
if (!project || doc.parentProjectUuid !== project.uuid ||
    !(await eda.dmt_Pcb.getAllPcbsInfo()).some(p => p.uuid === doc.uuid))
    throw Error('请先打开验证副本 PCB');
const parts = (await eda.pcb_PrimitiveComponent.getAll()).map(c => [
    c.getState_Designator(), c.getState_X(), c.getState_Y(), c.getState_Rotation(),
    c.getState_Layer(), (c.getState_Pads() || []).map(p => [p.padNumber, p.net || ''])
]);
const lines = (await eda.pcb_PrimitiveLine.getAll()).map(l => l.getState_Layer());
const vias = (await eda.pcb_PrimitiveVia.getAllPrimitiveId()).length;
const pours = (await eda.pcb_PrimitivePour.getAllPrimitiveId()).length;
if ((await eda.dmt_SelectControl.getCurrentDocumentInfo()).tabId !== doc.tabId)
    throw Error('活动文档已变化');
return {title:project.friendlyName, parts, lines, vias, pours};
"""


def current():
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(path, payload=None):
        data = None if payload is None else json.dumps(payload).encode()
        request = urllib.request.Request("http://127.0.0.1:49620/" + path, data,
                                         {"Content-Type": "application/json"})
        with client.open(request, timeout=20) as response:
            require(response.url == request.full_url, "接口地址异常")
            return json.load(response)

    state = call("health")
    require(state["service"] == "easyeda-bridge" and state["edaWindowCount"] == 1,
            "需要一个已连接的 EDA 窗口")
    reply = call("execute", {"windowId": state["activeWindowId"], "code": QUERY})
    require(reply["success"] and reply["windowId"] == state["activeWindowId"], "读取失败")
    return reply["result"]


def compare(path, actual):
    with zipfile.ZipFile(path) as z:
        title = json.loads(z.read("project2.json"))["title"]
        require(actual["title"] == title, "活动工程名与副本不符")
        pcb, _ = parse(z.read(title+".epru").decode().splitlines(keepends=True))
    names = {b["parentId"]: b["value"] for _, t, _, b in pcb
             if t == "ATTR" and b["key"] == "Designator"}
    pins = collections.defaultdict(list)
    expected = {}
    for _, t, head, b in pcb:
        if t == "PAD_NET":
            _, uid, pin, _ = json.loads(head["id"])
            pins[names[uid]].append([str(pin), b["padNet"] or ""])
        elif t == "COMPONENT":
            expected[names[head["id"]]] = b
    count = len(expected)
    require(count == len(actual["parts"]) and count, "器件数不符")
    for ref, x, y, angle, layer, pads in actual["parts"]:
        require(ref in expected, f"多出或重复器件 {ref}")
        part = expected.pop(ref)
        require(math.hypot(x-part["x"], y-part["y"]) <= 0.001 and
                abs(math.remainder(angle-part["angle"], 360)) <= 0.001 and
                layer == part["layerId"], f"{ref} 位置、面别或角度不符")
        require(sorted(pads) == sorted(pins[ref]), f"{ref} 焊盘网络不符")
    require(actual["lines"] == [11]*SIDES and actual["vias"] == actual["pours"] == 0,
            "板框线段数量、图层或布线状态不符")
    return f"编辑器实读通过。{count} 个器件，{sum(map(len, pins.values()))} 个焊盘网络记录，{SIDES} 条板框线，零走线、过孔和覆铜区。"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("copy", type=Path)
    try:
        print(compare(p.parse_args().copy, current()))
    except (ValueError, KeyError, TypeError, OSError, zipfile.BadZipFile) as exc:
        p.error(str(exc))
