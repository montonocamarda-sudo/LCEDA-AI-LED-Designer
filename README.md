# 赛博蚊香-基于嘉立创EDA的AI异形灯板设计助手

在这块螺旋灯板上，LED33 后面接的是 LED25。若按位号顺序编写灯效，光点就会在灯板上跳跃。当前原型沿数据网络逐颗追踪 WS2812C，把固件索引、器件位号和 PCB 坐标整理成 CSV 映射表。

**当前阶段**　从中文指令生成螺旋、圆环或矩阵布局。40 灯专用实验版把主控与接口放在底部扩展区，完成双层布线，并在嘉立创 EDA 专业版 V3 重开后通过严格 DRC。STM32 巡检程序已编译并完成缓冲区模拟检查，尚未上板。接入方式为工程文件与宿主扩展 API。

**[在 B 站观看演示（2 分 06 秒）](https://www.bilibili.com/video/BV1LHU8znEzJ/)** · [下载 MP4](https://raw.githubusercontent.com/montonocamarda-sudo/LCEDA-AI-LED-Designer/main/demo.mp4) · [仓库内视频](demo.mp4) · [模型与硬件验证](docs/verification.md)

**#嘉立创EDA AI生态热身赛**　视频用实际运行数据绘制示意图并配中文合成旁白，未展示用户账号或完整工程。

[目标验收表](docs/acceptance.md) · [测试记录](docs/verification.md) · [赛事页面](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)

## 先看布局

下载完整仓库，直接用浏览器打开 [src/layout.html](src/layout.html)，并保留同目录下的 layout.js。可以切换螺旋、圆环和矩阵，修改尺寸，点击灯珠或播放灯序，再导出 SVG 和坐标 CSV。红色表示本体间隙不足或超出板边要求，此时暂停导出。

在仓库根目录打开 Codex，可尝试 `$led-layout 在直径 80 mm 的圆板上放置 40 颗灯，按螺旋从外向内排列，输出预览和坐标。` 检查灯珠连接时使用 `$check-led-chain`。详见[布局技能](.agents/skills/led-layout/SKILL.md)和[级联技能](.agents/skills/check-led-chain/SKILL.md)。

### 命令行复现

使用 Node.js 18 或更新版本，无需安装额外包。在 PowerShell 7 或 Bash 中运行，每次选择新的输出目录。成功时生成可单独打开的 preview.html 和布局表 layout.csv。

```sh
node src/layout.js '{}' spiral-40
node src/layout.js '{"shape":"ring"}' ring-24
node src/layout.js '{"shape":"matrix"}' grid-36
node src/layout.js '{"count":60}' dense-60
node --test tests/layout.test.js
```

| 示例 | 预期结果 |
| --- | --- |
| 螺旋 | 80 mm 圆板、40 颗灯，最小灯心距约 8.47 mm |
| 圆环 | 90 mm 圆板、24 颗灯，排列半径 40 mm，最小灯心距约 10.44 mm |
| 矩阵 | 6 × 6 蛇形排列，中心距 10 mm |
| 过密螺旋 | 其余参数不变时改成 60 颗，报告冲突，退出码 2，不生成目录 |

每灯默认预留一个 1.6 × 0.8 mm 电容，按矩形本体检查旋转后的轴向间隙，保守阈值为 0.5 mm。板边余量从器件最外侧角点算起。位号、角度、焊盘、网络、主控和接口避让均需在实际工程中复核。逐灯预览展示数据次序，不能替代上电测试。

## 检查灯珠连接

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
node src/layout.js '{}' my-spiral led-map.csv
```

第一条命令生成原工程灯序，列为索引、位号、输入网络、输出网络及 PCB 原始坐标。第二条命令只沿用前两列，按默认 40 灯参数重新生成毫米坐标。原工程数量不等于 40 时请设置 count。布局表中同一索引对应一颗 LED 和一个建议电容，原有电容位号不会自动映射。

当前支持单 PCB 的 `.epru` 快照或含一个此类文件的 ZIP。只读取位号为 LED 加数字、4 脚输入和 2 脚输出的单串灯板，要求末颗输出未命名。其他封装请先核对引脚并转成 CSV。也可用 `python src/folder_chain.py demo.eprj3` 只读检查同目录的单个 pcb/*.epcb2，或直接传入 .epcb2 文件。仅支持对应的逐行记录格式，未验证通用 V4 工程。

## 将布局写入工程副本

在仓库根目录用 Codex 调用 [led-eda](.agents/skills/led-eda/SKILL.md)，例如 `$led-eda 用我的赛博蚊香备份生成直径 80 mm 的 40 灯螺旋布局副本，保留原灯序，检查焊盘间距。` 私有备份和输出均放在仓库外。接上面的布局步骤运行以下命令。

```powershell
python src/led_eda.py "D:\示例\灯板备份.zip" my-spiral/layout.csv "D:\示例\study.epro2" --diameter 80
```

仅支持本例类型的单 PCB、mil 单位 V3 快照。需要原板框至少 180 段直线、顶层 5050 灯和可互换的 C1 至 Cn 去耦电容。副本使用 180 边形近似圆板，按封装将 LED 切向角加 180°，保留焊盘网络并去掉旧走线、过孔和覆铜。主控和接口等暂存在右侧，需另行布局。**副本未布线，不能投板。**

在嘉立创 EDA 专业版中作为新工程导入副本，保留同名显示名 study，打开 PCB。若已连接单窗口 easyeda-bridge，可运行 `python src/verify_eda.py "D:\示例\study.epro2"` 只读核对。无需连接编辑器即可运行离线[构造数据测试](tests/test_eda.py)。

### 实测记录

2026-12-17 在专业版 V3.2.149 中导入独立副本。40 颗灯、40 个电容的保守包络最小间距 0.298 mm，至板边最小余量 2.052 mm。通过扩展接口将 LED40 横移 1 mil，读回并恢复。保存、关闭、重开后，93 个器件的位置、角度、面别及 325 条焊盘网络均匹配，板框 180 段，另有 13 个器件待布局。此结果未覆盖丝印、机械干涉、完整 DRC 或实物通电。

## 运行 Agent、布线和固件案例

需要 Python 3.10+ 和 Node.js 18+。以下命令可在 PowerShell 7.3+ 或 Bash 运行。目录均使用未占用的新名称。

```sh
python src/agent.py --json '{"shape":"ring","count":24,"diameter":90,"radius":36}' demo-ring
python src/firmware.py examples/sequence.csv demo-fw
python -m unittest discover -s tests -v
node --test tests/layout.test.js
```

在 Codex 中调用 [led-eda](.agents/skills/led-eda/SKILL.md)，让宿主提取参数。可选的 `--text` 模式需明确指定模型与接口。参见[五组输入与结构化输出](examples/host.json)。单独重放 JSON 不会向外发送请求。

布线脚本仅适配这块 40 灯板的位号、焊盘和器件组合。它会改动板框，并隐藏副本中的位号文字。控制区采用固定坐标，走线使用网格寻路。原版和布线版的复现、工具版本、规则检查与未完成项见[验证记录](docs/verification.md)。**不要直接投板或烧录，仍需复核供电、丝印、接口装配与电平。**
