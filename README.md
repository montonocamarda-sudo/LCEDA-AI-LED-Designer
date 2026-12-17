# 赛博蚊香-基于嘉立创EDA的AI异形灯板设计助手

在这块螺旋灯板上，LED33 后面接的是 LED25。若按位号顺序编写灯效，光点就会在灯板上跳跃。当前原型沿数据网络逐颗追踪 WS2812C，把固件索引、器件位号和 PCB 坐标整理成 CSV 映射表。

**当前阶段**　离线级联检查原型。AI 指令解析、官方 CLI 联动、自动布局、灯效预览和固件生成仍在计划中。原有灯板用作验证样本。

[目标验收表](docs/acceptance.md) · [测试记录](docs/verification.md) · [赛事页面](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)

## 快速运行

使用 Python 3.10 或更高版本，仅使用标准库。在仓库根目录运行以下命令。

```powershell
python src/led_chain.py examples/sequence.csv
python src/led_chain.py examples/broken.csv
python src/led_chain.py examples/branch.csv
python -m unittest discover -s tests -v
```

| 模块样例 | 预期结果 |
| --- | --- |
| sequence.csv | 按 LED3 → LED2 → LED1 输出，固件索引从 0 开始 |
| broken.csv | 定位 LED3 后的 N1 断链，退出码 2 |
| branch.csv | 指出 LED2 和 LED1 共用输入网络 N1，退出码 2 |

后两个样例故意包含错误。独立网表要求表头为 `ref,din,dout`，可追加 `x,y`。末颗灯的输出留空。

## 检查本地工程

把下面的路径换成本地备份地址。工具只读输入文件，命令将结果另存为 CSV。

```powershell
python src/led_chain.py "D:\示例\灯板备份.zip" --start PA8 > led-map.csv
```

输出列依次为从零开始的索引、位号、输入网络、输出网络及 PCB 原始坐标。坐标保留原值，未换算为毫米。

当前支持单 PCB 的 `.epru` 快照或含一个此类文件的 ZIP。只读取位号为 LED 加数字、4 脚输入和 2 脚输出的单串灯板，要求末颗输出未命名。其他封装请先核对引脚并转成 CSV。工具未解析通用 `.eprj3` 工程，也不做布线导通测试。

## 参赛话题

#嘉立创EDA AI生态热身赛
