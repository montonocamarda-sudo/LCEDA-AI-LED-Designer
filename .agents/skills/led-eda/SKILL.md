---
name: led-eda
description: 把赛博蚊香 WS2812C 灯板的毫米布局写入嘉立创 EDA 专业版 V3 工程副本，保留焊盘网络，验证导入后的器件位置。用于实际 PCB 摆件、校验布局与工程是否一致。只看预览时用 led-layout。
---

# 生成灯板布局副本

从本目录上溯三级进入仓库。需要 Python 3.10+ 和 Node.js 18+。只在仓库外的本地目录保存私有工程、映射表和副本。

1. 确认输入是单板 V3 备份，含 project2.json 和一个 .epru。只用于与本例相同的平铺快照、mil 坐标、顶层 5050 灯（4 脚 DIN、2 脚 DOUT）及 C1 至 Cn 的 0603 去耦电容。核对电容规格可互换。原板框需至少 180 条无网络直线。其他封装、导出格式或增量日志先停下核对。
2. 从实际数据网络取灯序。沿用用户给出的布局参数，灯数必须与工程一致。没有指定时用本例 40 灯、直径 80 mm，说明采用的默认值。保留电容，布局冲突时列出位号，不强行导出。
3. 提前告知用户副本会移除旧板框、走线、过孔和覆铜，把其余器件暂放在右侧。仅新建文件，不覆盖已有工程。以下 PowerShell 7 示例中的路径替换为新输出路径。

```powershell
python -X utf8 src/led_chain.py D:/demo/input.zip --start PA8 > D:/demo/map.csv
node src/layout.js '{}' D:/demo/plan D:/demo/map.csv
python -X utf8 src/led_eda.py D:/demo/input.zip D:/demo/plan/layout.csv D:/demo/study.epro2 --diameter 80 --start PA8
```

每步确认退出码为 0。两处板径和起始网络分别保持一致。LED 角度相对于路径切向增加 180°，使 DOUT 指向行进方向。板框为内接 180 边形。用焊盘外接圆与器件本体构成保守矩形，检查灯和电容之间至少 0.15 mm、距板边至少 0.5 mm。板外器件不参与检查。此为布局初筛，不能代替 DRC。

## 在编辑器复核

只在用户允许时导入到指定个人空间的新工程。禁止导入已有工程或发布原始资料。使用 easyeda-api 时先核对目标窗口和个人空间。通过 sys_FileManager.importProjectByProjectFile 导入，文件类型 JLCEDA Pro，importOption 为 ImportDocument，operation 为 New Project，工程显示名与副本文件名去掉后缀后相同。断开时先查新工程是否已存在，避免重复导入。

打开新工程 PCB。已安装 easyeda-bridge 且仅连接一个编辑器时，运行 `python src/verify_eda.py D:/demo/study.epro2`，比对活动 PCB 的位号、坐标、角度、面别和焊盘网络。若连接未就绪或失败，分别说明本地与编辑器验证进度。需要重开时先确认工程身份、保存成功，再关闭副本并重开复测。

报告文件路径、布局和暂存数量、最小间距、板边余量及实测状态。基础副本未布线。不要将其作为生产文件。

## 中文布局指令与后续实验

- 用户只要求布局或改变灯数时，在仓库中读取 src/agent.py 的 PROMPT，将用户原话转为一个 JSON 参数对象。未指定灯数或形状时先追问。用户只改变已知方案的一个参数时，沿用其余已确认值。把 JSON 作为单个参数传给 `python src/agent.py --json 参数对象 输出目录`。有原始灯序时追加 `--map 映射表路径`。不接受模型提供的命令、URL、密钥或路径。失败时报告真实原因和退出码。
- 用户要求布线时，仅针对同一块 40 灯 80 mm 螺旋验证板运行 src/route40.py，按 docs/verification.md 创建独立副板。不得将副板脚本用于其他布局或原板。运行 src/verify_route.py 前确认已打开导出文件对应的布线副板。分别报告离线结果、宿主实读及 DRC。
- 用户要求 STM32 巡检时，给 src/firmware.py 传原始灯序映射表或原备份，使用新目录。可以按验证记录编译并用 src/check_pwm.py 校验。明确模拟检查不覆盖实物时序。生成文件不包含烧录授权。
