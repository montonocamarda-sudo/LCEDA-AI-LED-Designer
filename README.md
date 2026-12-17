# 赛博蚊香-基于嘉立创EDA的AI异形灯板设计助手

在这块螺旋灯板上，LED33 后面接的是 LED25。若按位号顺序编写灯效，光点就会在灯板上跳跃。当前原型沿数据网络逐颗追踪 WS2812C，把固件索引、器件位号和 PCB 坐标整理成 CSV 映射表。

**当前阶段**　可离线检查级联、生成布局、预留电容位置并逐灯预览。原有灯板用作验证样本。尚未实现嘉立创 EDA 官方 CLI 回写、自动布线及固件生成。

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

当前支持单 PCB 的 `.epru` 快照或含一个此类文件的 ZIP。只读取位号为 LED 加数字、4 脚输入和 2 脚输出的单串灯板，要求末颗输出未命名。其他封装请先核对引脚并转成 CSV。工具未解析通用 `.eprj3` 工程，也不做布线导通测试。

## 参赛话题

#嘉立创EDA AI生态热身赛
