"""执行已链接的 Cortex-M3 二进制，拦截 DMA 配置并解码内存帧。仅模拟寄存器就绪标志。"""
import argparse
import csv
from pathlib import Path
import struct
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_SP


def check(folder):
    with (folder/"expected.csv").open(encoding="utf-8") as stream:
        expected = list(csv.DictReader(stream))
    image = (folder/"chase.bin").read_bytes()
    n = len(expected)-1
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    for addr, size in [(0x08000000, 65536), (0x20000000, 20480),
                       (0x40000000, 0x24000), (0xe000e000, 0x1000)]:
        cpu.mem_map(addr, size)
    cpu.mem_write(0x08000000, image)
    sp, pc = struct.unpack_from("<II", image)
    cpu.reg_write(UC_ARM_REG_SP, sp)
    frames = []

    def word(addr):
        return int.from_bytes(cpu.mem_read(addr, 4), "little")

    def ready(uc, access, addr, size, value, data):
        flags = {0x40021000: 1 << 25, 0x40021004: 8, 0xe000e010: 1 << 16, 0x40020000: 1 << 17}
        if addr in flags:
            uc.mem_write(addr, struct.pack("<I", word(addr) | flags[addr]))

    def capture(uc, access, addr, size, value, data):
        if not value & 1:
            return
        slots = word(0x4002005c)
        if (slots != n*24+320 or word(0x40020060) != 0x40012c34 or
                word(0x40012c2c) != 59 or word(0x40012c28) != 0):
            raise ValueError("DMA 或定时器配置不符")
        buf = uc.mem_read(word(0x40020064), 2*slots)
        ticks = struct.unpack(f"<{slots}H", buf)
        if any(ticks[-320:]) or not set(ticks[:-320]) <= {15, 42}:
            raise ValueError("复位槽或数据脉宽计数错误")
        pixels = [sum((v == 42) << (23-j) for j, v in enumerate(ticks[i:i+24]))
                  for i in range(0, n*24, 24)]
        k = len(frames)
        row = expected[k]
        color = int(row["green"]) << 16 | int(row["red"]) << 8 | int(row["blue"])
        if pixels != [color if i == k else 0 for i in range(n)]:
            raise ValueError(f"第 {k} 帧颜色或位置错误")
        frames.append(row["ref"])
        if len(frames) == len(expected):
            uc.emu_stop()

    cpu.hook_add(UC_HOOK_MEM_READ, ready, begin=0x40000000, end=0xe000efff)
    cpu.hook_add(UC_HOOK_MEM_WRITE, capture, begin=0x40020058, end=0x40020058)
    cpu.emu_start(pc, 0, timeout=10000000, count=15000000)
    if len(frames) != len(expected):
        raise ValueError(f"只捕获 {len(frames)} 帧")
    print(f"通过 {n} 个单灯帧及 1 个熄灭帧，每帧 {24*n} 数据位 + 320 个低电平槽")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    check(p.parse_args().folder)
