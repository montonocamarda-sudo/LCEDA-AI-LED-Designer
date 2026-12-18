# 灯珠级联测试记录

2026-12-17 · Windows · Python 3.14.3

## 真实工程的本地验证

输入为「赛博蚊香」2026-07-10 的单 PCB 在线工程 ZIP 备份。按工程中的 WS2812C 封装，以 4 脚为 DIN、2 脚为 DOUT。运行命令见[首页](../README.md)。原始工程和完整输出保留在本地。

| 固件索引 | 灯珠经过顺序 |
| --- | --- |
| 0–7 | LED40 → LED39 → … → LED33 |
| 8–15 | LED25 → LED26 → … → LED32 |
| 16–23 | LED24 → LED23 → … → LED17 |
| 24–31 | LED9 → LED10 → … → LED16 |
| 32–39 | LED8 → LED7 → … → LED1 |

完整遍历 40 颗灯珠，首颗输入为 PA8，末颗输出为空。检查跨段网络时应重点核对 LED33 → LED25、LED32 → LED24、LED17 → LED9、LED16 → LED8。此结果反映 PCB 焊盘网络关系，未验证实际铜线连通性、焊接质量或上电表现。

## 可公开复现的模块测试

运行 `python -m unittest discover -s tests -v`。覆盖顺序还原、断链、分叉、环路、孤立灯珠、压缩备份解析及旧记录处理。夹具仅含人为构造的数据。

## 中文指令实测 · 2026-12-18

宿主为 Codex，厂商 OpenAI，模型系列和版本为 GPT-6，未取得更细的部署快照号。本轮由当前会话根据自拟中文用例给出 JSON，再实际调用程序，输入和输出见 [host.json](../examples/host.json)。未用外部 API 密钥，也未独立验证从新会话自动发现技能。以下结果来自同一会话，不能视为盲测准确率。

| 输入摘要 | 预期 | 实际 |
| --- | --- | --- |
| 80 mm 螺旋，40 灯，2.9 圈 | 生成灯和电容各 40 个 | 成功，最小灯心距 8.473 mm |
| 90 mm 板，24 灯，半径 40 mm | 24 个灯位 | 成功，最小灯心距 10.442 mm，本体板边余量 2.427 mm |
| 同规格改为半径 36 mm | 灯距变小，板边余量增大 | 9.398 mm 和 6.419 mm |
| 同一螺旋增到 60 灯 | 拒绝过密布局 | 退出 2，22 处冲突，首组 LED39 和 LED40 |
| 只说好看的螺旋 | 追问灯数 | 退出 2，提示补充灯数 |

在仓库内给 Codex 输入 `$led-eda` 加上任一 input 字段，保留模型返回的参数，再对比实际产物。重放已记录的参数可用以下命令，重放过程离线，未再次请求模型。

```sh
python -m unittest discover -s tests -p test_pipeline.py -v
python src/agent.py --json '{"shape":"spiral","count":40,"diameter":80,"clockwise":true,"turns":2.9,"caps":true}' new-plan
```

需要主动调用兼容 chat/completions 的模型时，另行指定可信服务的完整 URL 和模型名，令牌从环境变量 LED_MODEL_KEY 读取。此模式只发送提示词与输入文本。以下为可选接口示例，未计入厂商实测。

```sh
python src/agent.py --text '90毫米板上做24灯圆环，半径40毫米' --url http://127.0.0.1:8000/v1/chat/completions --model YOUR_MODEL api-demo
```

## 真实板布线和回读

按 README 先生成 study.epro2。以下为 40 灯样机专用命令。示例路径替换为本地私有目录。建议在单独的虚拟环境中安装依赖。实测 Windows，Python 3.14、NumPy 2.4.2、OpenCV 4.13、Shapely 2.2、pyastar2d 1.1.4。

```powershell
python -m pip install numpy opencv-python shapely pyastar2d
python src/route40.py D:/demo/study.epro2 D:/demo/routed.epro2
python src/prepare_copy.py D:/demo/routed.epro2 study D:/demo/apply.js
```

1. 输入仅用于本项目的 40 灯螺旋。保留 80 mm 灯区并加到底边 y = −57 mm 的控制区，13 个器件按模板定位。按各网焊盘建立连接，栅格为 0.1 mm。双层路径搜索失败时退出 2，不生成板文件。更改零件、引脚、板径或封装后，必须先调整模板。副本不保留旧布线、覆铜或可见位号文字。
2. 可将生成的 routed.epro2 单独用作研究文件。实际验证使用了双板方式。将 study.epro2 作为同名新工程导入，在工程里复制 PCB1，给复制板取名 AI-Routed-40 并打开。只有用户已授权该副本时才向本机 easyeda-bridge 传入 apply.js 内容。脚本包含私有数据，先检查目标再运行。它调用 sys_FileManager.setDocumentSource，不会自行保存。脚本将本次写入方式整理为可重复步骤，附加保护条件已用本地模拟宿主检查，未在第二份云端工程重复写入。
3. 核对后在专业版执行严格 DRC，确认无问题后保存、关闭并重新打开。将整个工程另存为 dual.epro2，保持布线副板处于活动状态。运行下列只读核验。第一行只读文件，第二行需要仅有一个已连接的编辑器。

```powershell
python src/verify_route.py D:/demo/dual.epro2 --offline
python src/verify_route.py D:/demo/dual.epro2
```

2026-12-18，嘉立创 EDA 专业版 3.2.149.88089769。未布线板报告 290 条连接错误。布线副板保存重开后的实读结果如下。

```json
{"leds":40,"components":93,"pad_records":325,"outline":161,"tracks":1107,"vias":106,"editor":"3.2.149.88089769","strict":true,"errors":[]}
```

离线脚本生成 347 条路径、1108 个走线段，编辑器保存后导出 1107 段。上述实读检查核对导出文件与编辑器的器件、面别、角度、位置、焊盘网络和图元数量，未逐段比较铜线形状。规则检查以当前工程的规则为准。未测试载流能力、回流路径、去耦效果、丝印位置、插头装配及可制造性。原工程和文件内的用户资料不公开。

另用实读 PCB 源码作为 pcb/test.epcb2、用构造索引验证了文件夹读取，得到相同的 40 个位号及数据网络。支持的目录结构参考[官方示例](https://github.com/easyeda/easyeda-eprj3-skill/blob/main/examples/easyeda-eprj3-project/README.md)。没有实际启动 V4 客户端或运行官方 CLI。

## 逐灯固件

以下示例使用构造的三灯网表。换成原始灯序 CSV 即为 40 灯实测输入，工具重新按 PA8 追踪，拒绝有断链或分叉的输入。ARMCLANG 的 bin 目录需包含 armclang、armlink 和 fromelf，不指定 --keil 时只生成源码和期望帧表。

```powershell
python src/firmware.py examples/sequence.csv D:/demo/fw --keil D:/Keil/ARM/ARMCLANG/bin
python -m pip install unicorn
python src/check_pwm.py D:/demo/fw
```

STM32F103C8T6 裸机示例使用 HSI 倍频至 48 MHz，PA8 输出 TIM1_CH1，更新事件触发 DMA1 通道 5。标称每位 60 个计数，0 和 1 的高电平分别占 15 和 42 个，按 GRB 高位优先，每帧末尾写入 320 个零计数。参考 [ST RM0008](https://www.st.com/resource/en/reference_manual/cd00171190.pdf#page=281) 及 [WS2812C 时序表](https://www.tme.eu/Document/96fd6086e242af1060c3c8e0034cc52b/WS2812C.pdf#page=3)。

ARM Compiler 6.7 链接 40 灯程序得到 912 字节，复位入口 0x08000041。Unicorn 2.1.4 执行编译后的 Cortex-M3 指令，模拟就绪标志，读取 DMA 缓冲区。40 帧按索引逐个点亮绿色，最后一帧全灭，41 帧通过。每帧 960 位数据及 320 个低电平槽。示例每轮按实际顺序输出，调试时可观察 active_designator 和 fault。

模拟未覆盖真实定时器、DMA 总线时延、HSI 偏差或实际接线。程序使用独立向量表和默认 Flash 起址，不适合直接叠加到现有 HAL 工程。未连接烧录器，未烧录，未实测实物。多厂商对比须使用同一版本和同一组输入。
