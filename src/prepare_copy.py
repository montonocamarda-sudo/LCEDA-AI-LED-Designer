"""离线生成给 easyeda-bridge 的写入脚本。仅限已授权的未布线验证副板，不连接或保存工程。"""
import argparse
import json
from pathlib import Path
import zipfile

if __package__:
    from .led_eda import parse, require
else:
    from led_eda import parse, require


SCRIPT = r"""
const [objects, changes, expected, title] = DATA;
const doc = await eda.dmt_SelectControl.getCurrentDocumentInfo();
const project = await eda.dmt_Project.getCurrentProjectInfo();
const boards = await eda.dmt_Pcb.getAllPcbsInfo();
if (!project || project.friendlyName!==title || doc.parentProjectUuid!==project.uuid ||
    !boards.some(b=>b.uuid===doc.uuid && b.name==='AI-Routed-40') ||
    !boards.some(b=>b.uuid!==doc.uuid && b.name==='PCB1')) throw Error('只允许指定工程的独立副板');
const source = await eda.sys_FileManager.getDocumentSource();
let k=0, parts=0, borders=0, pads=0;
const output=[];
for (const line of source.split('\n')) {
    if (!line) continue;
    const i=line.indexOf('||');
    const head=JSON.parse(line.slice(0,i));
    const b=JSON.parse(line.slice(i+2).replace(/\|$/,''));
    const t=head.type;
    if (t==='DOCHEAD' && b.uuid!==doc.uuid) throw Error('文档标识不符');
    if (t==='LINE') {
        if (b.layerId!==11 || b.netName || b.locked) throw Error('存在其他布线或锁定线');
        borders++;
        continue;
    }
    if (['VIA','POUR','POURED','ARC','POLY','FILL','REGION','PAD'].includes(t))
        throw Error('发现额外图元');
    if (t==='PAD_NET') {
        if (!Object.hasOwn(expected,head.id) || (b.padNet||'')!==expected[head.id])
            throw Error('焊盘网络不匹配');
        pads++;
    }
    if (t==='COMPONENT' || t==='ATTR') {
        if (!Object.hasOwn(changes,head.id) || b.locked) throw Error('器件标识或锁定状态不符');
        const change=changes[head.id];
        if (t==='COMPONENT') {
            if (b.layerId!==change.layerId) throw Error('面别不符');
            parts++;
        } else if (change.key!==b.key || change.value!==b.value || change.parentId!==b.parentId)
            throw Error('属性不匹配');
        for (const field of ['x','y','angle','keyVisible','valueVisible'])
            if (field in change) b[field]=change[field];
    }
    k=Math.max(k,head.ticket||0);
    output.push(JSON.stringify(head)+'||'+JSON.stringify(b));
}
if (parts!==93 || pads!==325 || borders!==180) throw Error('需要未布线的 40 灯验证板');
for (const [type,id,b] of objects)
    output.push(JSON.stringify({type,id,ticket:++k})+'||'+JSON.stringify(b));
if ((await eda.dmt_SelectControl.getCurrentDocumentInfo()).tabId!==doc.tabId ||
    (await eda.sys_FileManager.getDocumentSource())!==source) throw Error('文档状态变化');
const ok=await eda.sys_FileManager.setDocumentSource(output.join('|\n'));
return {written:ok, saved:false};
"""


def prepare(path, title, dest):
    with zipfile.ZipFile(path) as z:
        stem = json.loads(z.read("project2.json"))["title"]
        pcb, _ = parse(z.read(stem+".epru").decode().splitlines(keepends=True))
    objects, changes, expected = [], {}, {}
    for _, t, h, b in pcb:
        if t in ("LINE", "VIA"):
            objects.append([t, h["id"], b])
        elif t in ("COMPONENT", "ATTR"):
            changes[h["id"]] = b
        elif t == "PAD_NET":
            expected[h["id"]] = b["padNet"] or ""
    require(title.strip() and len(changes) == 372 and len(expected) == 325 and
            any(x[0] == "VIA" for x in objects), "需要布线版副本及验证工程显示名")
    with dest.open("x", encoding="utf-8") as stream:
        stream.write(SCRIPT.replace("DATA;", json.dumps([objects, changes, expected, title])+";"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("title")
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    prepare(args.path, args.title, args.dest)
