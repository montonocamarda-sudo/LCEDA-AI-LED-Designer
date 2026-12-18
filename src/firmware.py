"""从真实串行顺序生成 STM32F103C8T6 / PA8 单灯巡检示例。仅生成文件，无烧录操作。"""
import argparse
import csv
from pathlib import Path
import re
import subprocess

if __package__:
    from .led_chain import load_rows, trace
else:
    from led_chain import load_rows, trace


SOURCE = r"""/* STM32F103C8T6. Reset entry, no HAL, no bootloader, no interrupts.
 * TIM1_CH1 PA8, 48 MHz from HSI /2 x12. DMA1 channel 5 (TIM1_UP).
 * 60 ticks/bit. GRB, MSB first. Low-brightness single green pixel.
 * Verify oscillator, logic level and supply on the bench before use.
 */
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))
#define RCC(x) REG(0x40021000u + (x))
#define TIM(x) REG(0x40012c00u + (x))
#define DMA(x) REG(0x40020000u + (x))
#define N @COUNT@u
#define SLOTS (N*24u+320u)
static volatile uint16_t pwm[SLOTS];
const uint16_t led_number[N] = {@ORDER@};
volatile uint16_t active_designator;
volatile unsigned fault;

void Reset_Handler(void);
static void stop(void) { for (;;) {} }
typedef void (*handler_t)(void);
__attribute__((used, section("RESET"))) const handler_t vectors[16] = {
    (handler_t)0x20005000u, Reset_Handler, stop, stop, stop, stop, stop,
    0, 0, 0, 0, stop, stop, 0, stop, stop
};

static void clock_init(void) {
    REG(0x40022000u) = 0x11; /* flash prefetch, 1 wait state */
    RCC(0x04) = (10u<<18) | (4u<<8); /* PCLK1 /2 */
    RCC(0x00) |= 1u<<24;
    unsigned limit = 1000000;
    while (!(RCC(0x00) & (1u<<25))) {
        if (!--limit) { fault = 1; stop(); }
    }
    RCC(0x04) |= 2u;
    limit = 1000000;
    while ((RCC(0x04)&12u) != 8u) {
        if (!--limit) { fault = 2; stop(); }
    }
    RCC(0x14) |= 1u;
    RCC(0x18) |= (1u<<11) | (1u<<2);
    (void)RCC(0x18);
    TIM(0x28) = 0;
    TIM(0x2c) = 59;
    TIM(0x18) = (6u<<4) | (1u<<3);
    TIM(0x34) = 0;
    TIM(0x14) = 1;
    TIM(0x20) = 1;
    TIM(0x44) = 1u<<15;
    REG(0x40010804u) = (REG(0x40010804u)&~15u) | 11u;
}

static void wait_100ms(void) {
    REG(0xe000e014u) = 4800000u-1;
    REG(0xe000e018u) = 0;
    REG(0xe000e010u) = 5;
    while (!(REG(0xe000e010u)&(1u<<16))) {}
    REG(0xe000e010u) = 0;
}

static void show(unsigned pos) {
    for (unsigned k=0; k<N; ++k) {
        uint32_t grb = (pos == k) ? 0x080000u : 0;
        for (unsigned bit=0; bit<24; ++bit)
            pwm[k*24+bit] = (grb & (0x800000u>>bit)) ? 42 : 15;
    }
    for (unsigned k=N*24; k<SLOTS; ++k) pwm[k] = 0;
    DMA(0x58) = 0;
    DMA(0x04) = 15u<<16;
    DMA(0x5c) = SLOTS;
    DMA(0x60) = 0x40012c34u;
    DMA(0x64) = (uint32_t)pwm;
    DMA(0x58) = (2u<<12)|(1u<<10)|(1u<<8)|(1u<<7)|(1u<<4)|1u;
    TIM(0x0c) = 1u<<8;
    TIM(0x00) = 1;
    unsigned limit = 2000000;
    while (!(DMA(0x00)&(1u<<17))) {
        if ((DMA(0x00)&(1u<<19)) || !--limit) {
            TIM(0x0c) = 0;
            TIM(0x34) = 0;
            TIM(0x14) = 1;
            fault = 3;
            stop();
        }
    }
    TIM(0x0c) = 0;
    TIM(0x00) = 0;
    TIM(0x24) = 0;
    DMA(0x58) = 0;
}

void Reset_Handler(void) {
    fault = 0;
    active_designator = 0;
    clock_init();
    wait_100ms();
    for (;;) {
        for (unsigned i=0; i<N; ++i) {
            active_designator = led_number[i];
            show(i);
            wait_100ms();
        }
        show(N);
        active_designator = 0;
        wait_100ms();
    }
}
"""


def generate(source, out, keil=None):
    rows = trace(load_rows(source), "PA8")
    if len(rows) > 200 or any(not re.fullmatch(r"LED[1-9][0-9]{0,4}", r[0]) for r in rows):
        raise ValueError("只支持最多 200 颗，位号格式 LED1 至 LED65535")
    ids = [int(r[0][3:]) for r in rows]
    if max(ids) > 65535:
        raise ValueError("灯号超出 16 位范围")
    out.mkdir()
    code = SOURCE.replace("@COUNT@", str(len(ids))).replace("@ORDER@", ", ".join(map(str, ids)))
    (out/"chase.c").write_text(code, encoding="ascii")
    with (out/"expected.csv").open("w", encoding="utf-8", newline="") as stream:
        w = csv.writer(stream)
        w.writerow(["frame", "ref", "green", "red", "blue"])
        for i, row in enumerate(rows):
            w.writerow([i, row[0], 8, 0, 0])
        w.writerow([len(ids), "OFF", 0, 0, 0])
    if keil:
        tools = keil.resolve()
        def run(name, *args):
            subprocess.run([tools/(name+".exe"), *args], cwd=out, check=True)
        run("armclang", "--target=arm-arm-none-eabi", "-mcpu=cortex-m3", "-mthumb",
            "-std=c11", "-O2", "-ffreestanding", "-Wall", "-Werror", "-c", "chase.c", "-o", "chase.o")
        run("armlink", "--entry=Reset_Handler", "--first=chase.o(RESET)",
            "--ro_base=0x08000000", "--rw_base=0x20000000", "--info=sizes",
            "--map", "--list=chase.map", "chase.o", "-o", "chase.axf")
        run("fromelf", "--bin", "--output=chase.bin", "chase.axf")
        run("fromelf", "--i32combined", "--output=chase.hex", "chase.axf")
        image = (out/"chase.bin").read_bytes()
        pc = int.from_bytes(image[4:8], "little")
        if not (image[:4] == bytes.fromhex("00500020") and pc & 1 and
                0x08000040 <= pc < 0x08000000+len(image) <= 0x08010000):
            raise ValueError("请复核中断向量或 Flash 大小")
        print(f"已链接 {len(image)} 字节，复位入口 {pc:#010x}")
    return ids


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--keil", type=Path, help="Keil ARMCLANG/bin 目录")
    try:
        order = generate(**vars(p.parse_args()))
        print(f"巡检顺序共 {len(order)} 颗，LED{order[0]} → LED{order[-1]}，最后一帧熄灭")
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        p.error(str(exc))
