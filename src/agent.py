"""接收 Agent 的结构化布局参数。可通过 Codex 宿主或可选的 OpenAI 兼容接口调用。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request
from urllib.parse import urlparse


PROMPT = """你是嘉立创灯板设计助手。只返回一个 JSON 对象，不包含解释或 Markdown。
将用户的布局要求转换为参数。必须明确灯数 count 和形状 shape（spiral 螺旋、ring 圆环、matrix 矩阵）。
尺寸单位为 mm。可选参数 diameter 板径、radius 灯心轨迹半径、angle 起始角度、
clockwise 顺时针布尔值、gap 间隙、edge 板边余量、caps 电容布尔值。
仅螺旋可用 turns 圈数和 inner 内径对应的半径。仅矩阵可用 columns 列数和 pitch 中心距。
不要填补未给出的可选参数。灯数或形状不明、要求相互矛盾或超出能力时只返回
{"clarify":"需要确认的问题"}。不要擅自减少灯数或取消电容。"""


def request_model(text, url, model):
    parsed = urlparse(url)
    if (parsed.scheme != "https" and not
            (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost"))):
        raise ValueError("远程接口必须使用 HTTPS")
    if parsed.username or parsed.password or parsed.query or parsed.fragment or not parsed.hostname:
        raise ValueError("请使用不含凭据和查询参数的接口地址")
    data = json.dumps({"model": model, "messages": [
        {"role": "system", "content": PROMPT}, {"role": "user", "content": text}]}).encode()
    headers = {"Content-Type": "application/json"}
    if os.environ.get("LED_MODEL_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["LED_MODEL_KEY"]

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    req = urllib.request.Request(url, data, headers)
    with urllib.request.build_opener(NoRedirect).open(req, timeout=60) as response:
        body = json.loads(response.read(1024*1024))
    return json.loads(body["choices"][0]["message"]["content"])


def run(plan, out, mapping=None):
    if not isinstance(plan, dict):
        raise ValueError("模型需返回 JSON 对象")
    if "clarify" in plan:
        raise ValueError("需要补充信息：" + str(plan["clarify"])[:200])
    if plan.get("shape") not in ("spiral", "ring", "matrix") or type(plan.get("count")) is not int:
        raise ValueError("请明确形状及整数灯数")
    if plan.keys() - set("shape count diameter radius angle clockwise gap edge caps turns inner columns pitch reverse".split()):
        raise ValueError("未知布局参数")
    arg = json.dumps(plan, allow_nan=False, separators=(",", ":"))
    if len(arg) > 1500:
        raise ValueError("参数过长")
    print("布局参数", arg, flush=True)
    args = ["node", str(Path(__file__).with_name("layout.js")), arg, str(out)]
    if mapping:
        args.append(str(mapping))
    return subprocess.run(args, check=False).returncode


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--json", help="由 Agent 根据用户请求输出的一条布局指令")
    src.add_argument("--text", help="发送至明确指定的模型接口，仅输入无敏感信息的布局需求")
    p.add_argument("--url", help="完整的 chat/completions 接口地址")
    p.add_argument("--model")
    p.add_argument("--map", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    try:
        if a.text is not None:
            if not a.url or not a.model or not a.text.strip():
                p.error("需明确输入需求、模型与接口地址")
            plan = request_model(a.text, a.url, a.model)
        else:
            plan = json.loads(a.json)
        sys.exit(run(plan, a.out, a.map))
    except (ValueError, TypeError, OSError, KeyError, IndexError) as exc:
        p.error(str(exc))
