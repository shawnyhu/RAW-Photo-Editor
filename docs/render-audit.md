# RAW Photo Editor 渲染与稳定性审查

## 1.4.1-beta.3 · 2026-12-27 · 连续导出大图

在 Mac 上，1200 万像素 ICC 普通图首次导出从 1.4.1-beta.1 的 23.04 秒降至 **14.70 秒**。正反两轮的后续中位数分别是 13.18 秒和 12.29 秒，两轮均快于两个基线。合并后为 **12.50 秒**，相对 Beta 1 耗时减少 **30.2%**，相对 1.4.0 减少 **20.0%**。不同人像图卡的后续中位数从 13.60 秒降至 10.92 秒。另在同一进程中连跑 12 次，节点组和图像记录没有增加。

Windows 同尺寸的普通图和人像图后续耗时分别下降 8.3% 和 6.5%，普通图首次导出慢了 5.7%。主测试共 129 次六节点实际导出。另有 15 次 2400 万像素对照。**7 GiB 托管 Mac 在默认设置下无法完成 2400 万像素导出，须使用下文的共享缓冲与分次提交设置。**机器负载会影响时间，优先参考同机对照和下方每一次的用时。

### 完整工作流耗时

选用 1.4.0 正式版及两个 Beta 版的安装包，在每个任务的同一台机器上分别安装到独立的 Blender 配置目录。每个进程连续导出多次，每次都重新显影、检测、捕获、运行原生胶片引擎、完成最终合成、写入质量 95 的 JPEG 并复制元数据。所有时间以秒为单位，列出中位数。百分比是 Beta 3 相对对应版本的耗时变化，负数代表耗时缩短。

| 环境与输入 | 阶段 | 各版次数 | 1.4.0 | 1.4.1-beta.1 | 1.4.1-beta.3 | 相对 1.4.0 | 相对 Beta 1 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Mac 630 万像素](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791020) | 首次 | 2 | 18.19 | 14.45 | 8.26 | -54.6% | -42.8% |
| [Mac 630 万像素](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791020) | 后续 | 6 | 8.32 | 8.97 | 7.08 | -15.0% | -21.1% |
| [Mac 1200 万像素 ICC](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160920141642) | 首次 | 2 | 30.04 | 23.04 | 14.70 | -51.1% | -36.2% |
| [Mac 1200 万像素 ICC](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160920141642) | 后续 | 6 | 15.62 | 17.90 | 12.50 | -20.0% | -30.2% |
| [Mac 1200 万像素 ICC 人像](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791238) | 首次 | 2 | 21.50 | 16.74 | 16.34 | -24.0% | -2.4% |
| [Mac 1200 万像素 ICC 人像](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791238) | 后续 | 4 | 13.42 | 13.60 | 10.92 | -18.6% | -19.7% |
| [Mac 2400 万像素 ICC（共享缓冲、分次提交）](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52044865366/job/160927360214) | 首次 | 1 | 81.42 | 86.68 | 63.53 | -22.0% | -26.7% |
| [Mac 2400 万像素 ICC（共享缓冲、分次提交）](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52044865366/job/160927360214) | 后续 | 2 | 70.74 | 74.95 | 53.62 | -24.2% | -28.5% |
| [Mac 1200 万像素 ICC 连续 12 次](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791005) | 首次 | 1 | 40.68 | 28.55 | 18.50 | -54.5% | -35.2% |
| [Mac 1200 万像素 ICC 连续 12 次](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791005) | 后续 | 11 | 18.47 | 18.73 | 14.00 | -24.2% | -25.2% |
| [Windows 630 万像素](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791154) | 首次 | 1 | 39.41 | 32.00 | 32.22 | -18.2% | +0.7% |
| [Windows 630 万像素](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791154) | 后续 | 2 | 31.61 | 25.02 | 22.56 | -28.6% | -9.8% |
| [Windows 1200 万像素 ICC](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791150) | 首次 | 1 | 85.30 | 72.72 | 76.87 | -9.9% | +5.7% |
| [Windows 1200 万像素 ICC](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791150) | 后续 | 2 | 79.16 | 68.92 | 63.19 | -20.2% | -8.3% |
| [Windows 1200 万像素 ICC 人像](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791009) | 首次 | 1 | 101.17 | 73.77 | 70.10 | -30.7% | -5.0% |
| [Windows 1200 万像素 ICC 人像](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791009) | 后续 | 2 | 78.92 | 68.00 | 63.58 | -19.4% | -6.5% |
| [Windows 2400 万像素 ICC](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042858964/job/160915567393) | 首次 | 1 | 372.15 | 369.66 | 358.17 | -3.8% | -3.1% |
| [Windows 2400 万像素 ICC](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042858964/job/160915567393) | 后续 | 1 | 359.45 | 377.12 | 346.12 | -3.7% | -8.2% |

首次指新 Blender 进程中第一次导出。后续指同一进程内第 2 张起的所有独立导出。统计不含 Blender 启动、图库导入、生成测试素材、项目快照或核验像素的时间。没有强制清空系统驱动缓存。不同任务可能分到不同的托管机，只比较同一行的三个版本。

### Mac 大图逐次记录

每个输入组按进程启动顺序列出数据。1200 万像素常规组和人像组各执行两轮，第二轮倒转版本顺序。汇总表直接取所有后续样本的中位数。各进程的后续中位数用于观察波动。

| 输入 | 进程 | 版本 | 首次 | 后续各次 | 后续中位数 |
| --- | ---: | --- | ---: | --- | ---: |
| 1200 万像素 ICC | 1 | 1.4.0 | 33.88 | 12.92 → 14.38 → 16.03 | 14.38 |
| 1200 万像素 ICC | 2 | 1.4.1-beta.3 | 17.67 | 11.86 → 13.18 → 13.65 | 13.18 |
| 1200 万像素 ICC | 3 | 1.4.1-beta.1 | 26.28 | 18.79 → 17.97 → 18.13 | 18.13 |
| 1200 万像素 ICC | 4 | 1.4.1-beta.1 | 19.81 | 17.82 → 17.05 → 14.48 | 17.05 |
| 1200 万像素 ICC | 5 | 1.4.1-beta.3 | 11.73 | 12.71 → 12.29 → 10.65 | 12.29 |
| 1200 万像素 ICC | 6 | 1.4.0 | 26.21 | 17.75 → 16.79 → 15.20 | 16.79 |
| 1200 万像素 ICC 人像 | 1 | 1.4.1-beta.3 | 20.46 | 12.00 → 12.07 | 12.04 |
| 1200 万像素 ICC 人像 | 2 | 1.4.1-beta.1 | 18.17 | 13.05 → 13.74 | 13.40 |
| 1200 万像素 ICC 人像 | 3 | 1.4.0 | 22.26 | 12.48 → 13.39 | 12.94 |
| 1200 万像素 ICC 人像 | 4 | 1.4.0 | 20.74 | 14.72 → 13.45 | 14.09 |
| 1200 万像素 ICC 人像 | 5 | 1.4.1-beta.1 | 15.31 | 13.47 → 14.57 | 14.02 |
| 1200 万像素 ICC 人像 | 6 | 1.4.1-beta.3 | 12.22 | 9.84 → 8.86 | 9.35 |
| 2400 万像素 ICC（共享缓冲、分次提交） | 1 | 1.4.1-beta.1 | 86.68 | 75.05 → 74.84 | 74.95 |
| 2400 万像素 ICC（共享缓冲、分次提交） | 2 | 1.4.1-beta.3 | 63.53 | 53.80 → 53.45 | 53.62 |
| 2400 万像素 ICC（共享缓冲、分次提交） | 3 | 1.4.0 | 81.42 | 78.64 → 62.83 | 70.74 |

### Mac 同一进程连续导出 12 次

[连续导出测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791005)对同一张 4242×2828 ICC 图重复执行完整流程。为减少首次初始化的影响，用第 2 至 4 次的中位数与最后 3 次比较。峰值列记录第 1 次和第 12 次导出完成时进程自启动以来的最大常驻内存（MiB），这个数值只会持平或上升，不能据此直接判断内存泄漏。其余四列是每次导出完成后，Blender 图像、节点组、场景和工作目录内 EXR 文件的数量范围。

| 版本 | 第 2–4 次 | 第 10–12 次 | 变化 | 进程峰值 MiB | 图像 | 节点组 | 场景 | EXR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.4.1-beta.1 | 15.73 | 19.40 | +23.4% | 3569 → 4068 | 3–14 | 24–156 | 2 | 0 |
| 1.4.1-beta.3 | 14.19 | 12.30 | -13.3% | 3812 → 3812 | 3 | 12 | 2 | 0 |
| 1.4.0 | 21.43 | 16.31 | -23.9% | 4388 → 4388 | 3–14 | 24–156 | 2 | 0 |

- 1.4.1-beta.1　28.55 → 17.20 → 15.48 → 15.73 → 16.93 → 22.61 → 18.86 → 17.67 → 18.98 → 19.40 → 18.73 → 19.83 秒。
- 1.4.1-beta.3　18.50 → 14.03 → 14.19 → 14.80 → 14.84 → 14.00 → 12.09 → 13.12 → 14.19 → 13.44 → 12.30 → 12.27 秒。
- 1.4.0　40.68 → 19.20 → 21.71 → 21.43 → 18.55 → 17.40 → 20.36 → 18.47 → 18.25 → 17.08 → 15.35 → 16.31 秒。

本轮 Beta 3 后续 11 次的中位数为 **14.00 秒**，比 Beta 1 的 18.73 秒少 25.2%，比 1.4.0 的 18.47 秒少 24.2%。前两个版本每轮都会多保留 12 个节点组。Beta 3 只释放本轮创建且已无用户的副本，节点组保持 12 个，图像保持 3 个，历史峰值保持在 3812 MiB。第 10 至 12 次中位数为 12.30 秒，比第 2 至 4 次低 13.3%。这组测试消除了之前可复现的数据块累积，未观察到持续变慢。1.4.0 虽然有累积，最后三次也更快，不能把每次波动都归因于节点组累积。

### 后续导出分段计时

下面是 1.4.1-beta.1 → 1.4.1-beta.3 的中位数。单次胶片调用计时从进入 `render_rgba` 开始，包含设备等待时间，已计入中间一列。各项中位数不能相加还原总耗时。显影、最终合成、编码与写入也计入总耗时。

| 环境与输入 | Retouch 遮罩 | 上游捕获及胶片 | 其中胶片调用 |
| --- | ---: | ---: | ---: |
| [Mac 630 万像素](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791020) | 1.96 → 1.58 | 4.53 → 4.41 | 2.17 → 2.10 |
| [Mac 1200 万像素 ICC](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160920141642) | 2.42 → 1.45 | 9.78 → 8.57 | 5.26 → 5.05 |
| [Mac 1200 万像素 ICC 人像](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791238) | 1.90 → 1.88 | 7.44 → 7.13 | 4.95 → 4.87 |
| [Mac 2400 万像素 ICC（共享缓冲、分次提交）](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52044865366/job/160927360214) | 4.93 → 2.63 | 47.59 → 43.53 | 28.69 → 28.67 |
| [Mac 1200 万像素 ICC 连续 12 次](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791005) | 2.33 → 1.52 | 10.34 → 10.18 | 5.75 → 6.15 |
| [Windows 630 万像素](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791154) | 1.76 → 1.21 | 20.62 → 20.43 | 18.73 → 18.65 |
| [Windows 1200 万像素 ICC](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791150) | 1.27 → 0.84 | 64.21 → 60.67 | 61.70 → 58.76 |
| [Windows 1200 万像素 ICC 人像](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791009) | 2.33 → 2.18 | 60.85 → 58.75 | 57.68 → 55.95 |
| [Windows 2400 万像素 ICC](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042858964/job/160915567393) | 3.16 → 1.64 | 361.73 → 341.15 | 354.64 → 334.09 |

Mac 的 12 次连续导出中，胶片调用本身从 5.75 秒增至 6.15 秒。整条链路节省的时间来自其他环节，包括减少无效的遮罩处理、重复合成和临时文件读写。计时包含调度与等待，本次没有更改胶片着色器。Windows 普通图在 630 万和 1200 万像素的单次首次导出比 Beta 1 分别慢 0.7% 和 5.7%，两组都比 1.4.0 快。各版在这些任务中仅有一个首次样本。

### 补充压力测试与 Metal 内存

[Mac 默认设置的 2400 万像素任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52039493762/job/160904805629)中，1.4.0、Beta 1 和清理修复前的 Beta 2 首次执行原生胶片渲染时均返回 `kIOGPUCommandBufferCallbackErrorOutOfMemory`，没有生成完整输出，也没有可用的耗时或像素对照。这个错误在临时结果交给 Blender 之前发生。更换 EXR 交接方式无法消除胶片引擎本身的峰值分配。成功次数与耗时表仅纳入完整导出且通过像素核验的对照组。

[Beta 3 的 Mac 复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52044865366/job/160927360214)使用 7 GiB 统一内存的 Apple Silicon 托管虚拟机，Metal 设备报告的建议工作集约为 4.67 GiB。默认模式仍在首张报同样的错误。仅对测试进程使用共享临时缓冲和分次提交后，先在 1200 万像素图上确认胶片浮点结果和 JPEG 解码像素与默认模式的参考摘要完全相同，再用三版各渲染 3 次 6000×4000 图像。9 次均成功，三版胶片与 JPEG 像素一致。Beta 3 后续耗时从 Beta 1 的 74.95 秒降至 53.62 秒。此结果只适用于这两项设置。没有可用于对照的 2400 万像素默认模式 Mac 成片。

[Windows 2400 万像素复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042858964/job/160915567393)在默认模式下各渲染两次。Beta 3 第二次用时 346.12 秒，Beta 1 用时 377.12 秒。这个尺寸每版只有一个后续样本。两个平台均使用完整分辨率、Production 颗粒及浮点 EXR 文件交接，额外测试共 15 次成功的对照导出。Mac 默认模式失败与另一次 1200 万像素校验均未计入对照样本。

### 在内存紧张的 Mac 上使用

默认启动 Blender 不会更改 Metal 设置。遇到上述报错时，可使用[大图启动脚本](../tools/Blender-Large-Photos.command)启动新的 Blender 进程，也可在终端运行以下命令。该设置只影响新进程及其后台导出任务。恢复常规启动即可使用默认配置。分次提交可能带来额外等待，常规测试均使用默认配置。

```sh
SPEKTRAFILM_SCRATCH_STORAGE=shared SPEKTRAFILM_PASS_TIMING=split /Applications/Blender.app/Contents/MacOS/Blender
```

托管 Mac 直接通过这两个环境变量启动 Blender 5.3.1。脚本本身已用替身程序验证路径、参数、环境传递和缺少应用时的错误提示，未在 Finder 中测试双击启动。

### 优化范围和画质检查

- 插件代码为 `666d346`。静态标准工作流在后台导出时随胶片输入记录画面位置，居中时可省去最终合成中为读取位置而重复执行的上游计算。位置不为零时保持原来的定位链。独立 Reader 提供完整分辨率的图像，空 3D 场景只提交最小占位块。
- Retouch 的引导滤波按 64 行计算，双精度前缀和顺序、轴间舍入、模型和遮罩分辨率不变。完整检测后，三个通道全部为零才允许跳过空遮罩和无效磨皮。手绘、外接遮罩及弱选区保留完整处理。
- 全不透明且不超过 1600 万像素的临时 RGBA 胶片结果可直接传给 Blender 的 32 位浮点图像。4242×2828 的一张图可省去约 192 MB 原始像素的写入及回读。透明图、超过上限的图和低内存导出仍使用文件。胶片算法、颗粒和最终颜色精度保持原样。
- Windows 33 次、Mac 111 次，共 144 次完整六节点导出。同机同输入下，三个版本的胶片原始 FP32 RGBA 和 JPEG 解码 RGB 分别逐字节一致。人像组还核对了 EXR 遮罩的三个半精度通道，每张照片的遮罩均非空、彼此不同，各版逐张匹配。未比较两个操作系统之间的二进制结果。
- [Windows 21 项](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160914791028)、[Mac 22 项](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906/job/160920142012)回归检查通过。每个平台均包括 18 项安装版测试与三个版本各一次的胶片检查。每个版本覆盖 64 款胶片有、无 Production 颗粒的 128 组浮点输出，同机三版本全部匹配。低内存、透明度、节点恢复、手工选区、弱遮罩、预览及损坏输入清理也在检查范围内。
- Mac 另做了 Blender 窗口压力测试，切换照片 18 次，Retouch 与 Film Simulation 各生成 6 次快照，成功完成 6 次预览，合成忙时推迟更新，未发生崩溃。两个平台的批量容错测试各完成 28 次相同输出、处理 4 个错误输入，均无残留文件。交互预览各 6 组对照与 RAW 到 EXR 的重复批量导出最大误差均为 0。
- [最终浮点合成测试](../tests/film_bake_fast.py) 还对比了启用和关闭优化的 32 位 EXR，画面居中、横向位移 3 像素和低于界面提示阈值的弱选区均逐字节一致。中断后确认临时图像清理、原始连线和效果开关恢复。六节点一键添加与逐个添加的 55,296 个 RGBA 分量也完全一致。
- 另在本地 Linux 诊断环境用一张 Sony ARW 的内嵌 JPEG（1616×1080）补测。1.4.0、Beta 1、Beta 2、Beta 3 合计 13 次，浮点胶片结果和 JPEG 解码像素一致。它只验证内嵌 JPEG。没有把个人相机文件上传到托管测试机。
- 跨机器复跑时，Windows 人像组在不同主机上的遮罩摘要有差异，未改动的 1.4.0 也有此现象。每次在同一台机器上更换版本重新处理所得的遮罩、浮点胶片结果、JPEG 解码像素一致。结论限定为同机同输入的版本对比。

### 实测条件和复现

[实测脚本](../tests/jpeg_workflow_render.py) 使用 Raw Reader → Raw Developer（−0.25 EV）→ Retouch（自动选区、磨皮 8%、纹理 98%）→ Transform（水平翻转）→ Film Simulation（Fujifilm Eterna 250、Production 颗粒）→ Auto Level。Blender 使用 CPU 全精度合成，胶片使用平台原生后端。固定输入为有纹理、渐变和中灰块的 JPEG 测试图。人像组在三张不同 JPEG 的不同位置嵌入同一个公开人像样本。托管机没有使用个人照片。最长单个进程测了 12 次，不能据此预测数百张连续导出或所有相机 RAW 文件的表现。

[最终安装包的双平台对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906)使用托管机器。Mac 采用 Apple Silicon、macOS 26.7.3、Blender 5.3.1 和 Metal。Windows Server 2025 x64 使用 Blender 5.3.0 和 Mesa 25.3.6 llvmpipe 软件 Vulkan。Windows 的时间无法推算消费级独立显卡的速度。

安装对应 ZIP 后，运行 `blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed --width 4242 --repeat 4 --icc --verify-float` 可复现 Mac 的 1200 万像素测试。人像组改用 `--repeat 3 --portraits`。630 万像素组宽度为 3072 且不附带 ICC。加长组宽度为 4242，改用 `--repeat 12 --resources`。Beta 3 可加 `--check-cleanup` 检查导出后节点组和图像数量。Windows 常规组和人像组均使用三次。安装包在各系统验证后才执行实测。

| 安装包版本 | SHA-256 |
| --- | --- |
| 1.4.0 | `1c646eb13e92d18deb028333d3d958f3e21184d9370ab6272ed3ed87250da2ec` |
| 1.4.1-beta.1 | `aadd3674b9f6d4f7aebdaf1b4c77ec0a7241cbf5a28ed1a884f32cfb822a3391` |
| 1.4.1-beta.3 | `339de173e5a925c213255328981206c54dae3c24c30b37428d53d800d104eb37` |

## 1.4.1-beta.1 · 2026-12-26 · Film Simulation 首次渲染和六节点导出

基线为已发布的 1.4.0，SHA-256 为 `1c646eb13e92d18deb028333d3d958f3e21184d9370ab6272ed3ed87250da2ec`。插件代码提交 `096a171`。Windows 和 Mac 在全新配置中离线安装同一份候选 ZIP，SHA-256 为 `aadd3674b9f6d4f7aebdaf1b4c77ec0a7241cbf5a28ed1a884f32cfb822a3391`。每台测试机都独立安装并复核两个版本的文件摘要。[Mac 构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51964725971/job/160665765390) 使用 Xcode 交叉编译并校验签名与 arm64 架构，实测在 Apple Silicon 的 Blender 上完成。

### 六节点实际导出

[测试脚本](../tests/jpeg_workflow_render.py) 固定使用 Raw Reader → Raw Developer（−0.25 EV）→ Retouch（自动选区、磨皮 8%、纹理 98%）→ Transform（水平翻转）→ Film Simulation（Fujifilm Eterna 250，Production 颗粒）→ Auto Level。输入为 JPEG 测试图，包含灰块、纹理和渐变，大图另含 RGB ICC。使用 CPU 全精度合成、原生胶片渲染、JPEG 质量 95 和元数据写入。未在托管机上使用个人照片。合成测试图不含人脸，Retouch 仍会运行自动检测。

下表单位为秒，给出 1.4.0 → 1.4.1-beta.1 的中位数，负百分比表示耗时减少。首次为新 Blender 进程中第一次导出，后续为同一会话中每次重新导出。计时从工作进程开始显影到生成目标文件，不含 Blender 启动、制作工程快照、图库缩略图和结果校验。没有强制清空系统驱动缓存。胶片调用一列记录进入 `render_rgba` 后的耗时，包含等待设备就绪的时间。预备与上游重叠的部分已计入六节点总用时。调用缩短的比例不能视为着色器本身加速的比例。

| 环境与输入 | 各版本首次 / 后续次数 | 首次六节点 | 后续六节点 | 首次胶片调用 | 后续胶片调用 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows 3072×2048 | 2 / 2 | 47.33 → 36.95（-21.9%） | 40.21 → 30.73（-23.6%） | 42.29 → 31.97（-24.4%） | 35.60 → 26.05（-26.8%） |
| Windows 4242×2828 ICC | 1 / 1 | 90.18 → 73.31（-18.7%） | 88.44 → 66.69（-24.6%） | 82.25 → 64.72（-21.3%） | 80.95 → 60.14（-25.7%） |
| Mac 3072×2048 | 4 / 12 | 17.75 → 11.10（-37.5%） | 7.57 → 7.54（-0.3%） | 10.09 → 2.66（-73.6%） | 2.28 → 2.07（-9.2%） |
| Mac 4242×2828 ICC | 4 / 8 | 31.31 → 21.09（-32.7%） | 16.59 → 17.39（+4.9%） | 13.83 → 6.00（-56.6%） | 5.04 → 4.70（-6.7%） |

四组首次导出耗时均减少。Windows 两个尺寸的后续导出也更快。Mac 首次胶片调用的等待时间大幅缩短，六节点后续导出在 3072×2048 下基本持平，在 4242×2828 下中位数增加 0.80 秒（4.9%）。Mac 大图的后续胶片调用中位数从 5.04 秒降至 4.70 秒，但六节点总时间还包含显影、Retouch、合成捕获、写入等开销。两轮大图后续导出分别慢 9.8% 和快 0.2%，还不能确定总耗时差异的原因。该测试没有证明 Mac 批量导出稳定提速。

Windows Server 2025 x64 使用 Blender 5.3.0 和 Mesa 25.3.6 llvmpipe 软件 Vulkan，时间不能直接外推至消费级独立显卡。Windows 大图各版只有一次首次导出和一次后续导出。Mac 使用托管 Apple Silicon、macOS 26.7.3、Blender 5.3.1 和 Metal。Mac 两轮反转进程顺序并增加后续导出次数，汇总表合并同一平台同一尺寸下所有对应样本。每个任务都在同一台机器上对照两个版本。不同任务的机器负载和驱动缓存可能不同。

### 分轮记录

| 环境与输入 | 各版本首次 / 后续次数 | 首次六节点 | 后续六节点 | 首次胶片调用 | 后续胶片调用 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Windows 3072×2048，旧版先跑](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51965006040/job/160666751729) | 2 / 2 | 47.33 → 36.95（-21.9%） | 40.21 → 30.73（-23.6%） | 42.29 → 31.97（-24.4%） | 35.60 → 26.05（-26.8%） |
| [Windows 4242×2828 ICC，新版先跑](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51965006040/job/160666751626) | 1 / 1 | 90.18 → 73.31（-18.7%） | 88.44 → 66.69（-24.6%） | 82.25 → 64.72（-21.3%） | 80.95 → 60.14（-25.7%） |
| [Mac 3072×2048，旧版先跑](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51965006040/job/160666751619) | 2 / 4 | 20.83 → 11.10（-46.7%） | 9.20 → 10.15（+10.3%） | 10.78 → 2.66（-75.3%） | 2.85 → 2.89（+1.4%） |
| [Mac 3072×2048，新版先跑](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51967270808/job/160673936110) | 2 / 8 | 16.59 → 12.67（-23.7%） | 6.95 → 6.73（-3.2%） | 9.91 → 2.80（-71.8%） | 2.12 → 1.84（-13.0%） |
| [Mac 4242×2828 ICC，新版先跑](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51965006040/job/160666751684) | 2 / 2 | 25.88 → 21.95（-15.2%） | 16.46 → 18.07（+9.8%） | 12.81 → 4.86（-62.0%） | 5.04 → 5.66（+12.3%） |
| [Mac 4242×2828 ICC，旧版先跑](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51965659001/job/160668844184) | 2 / 6 | 34.34 → 19.94（-41.9%） | 17.44 → 17.39（-0.2%） | 14.87 → 6.00（-59.7%） | 4.99 → 4.70（-5.8%） |

### 画质和稳定性

- 68 次完整六节点导出均检查过 Film Simulation 的原始 FP32 RGBA 字节及最终 JPEG 解码后的 RGB 字节。同平台同尺寸的全部新旧输出均有相同的两组 SHA-256。不同平台使用各自的 1.4.0 基线。
- [Windows 测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51965006040/job/160666751576) 15 项、[Mac 测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51965006040/job/160666751608) 16 项通过。每个平台分别对 64 款胶片做有、无 Production 颗粒的 128 组浮点对照，所有输出均与旧版逐字节一致。原生会话的 15 组换尺寸、换配方、换帧等对照和 6 组交互预览对照最大差值均为 0。单击添加与逐个添加六个节点对照的 55,296 个 RGBA 分量完全一致。
- 另通过低内存导出、透明度和 EXR 交换、快照后台导出、批量导出及错误恢复测试。Mac 窗口测试切换照片 18 次，完成 6 次预览，验证合成忙时延迟回收图像，未发生崩溃。测试不覆盖每一种工程和硬件组合。

### 复测命令

先在独立的 Blender 用户配置中分别启用对应版本。使用同一份测试脚本运行两个版本。第二条命令把旧安装包解压后的胶片库目录传给新版，需保留配套着色器和数据文件。不同版本的测试结果应分别保存。

```bash
blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed --width 3072 --repeat 3 --verify-float
blender -b --offline-mode --python-exit-code 1 -P tests/film_export_session.py -- --reference /path/to/1.4.0/vendor/spektrafilm --exact
blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed --width 4242 --icc --repeat 4 --verify-float
blender -b --offline-mode --python-exit-code 1 -P tests/film_grain_layout.py -- --pixels --hashes grain.json
```

## 1.4.0 · 2026-12-26

正式候选安装包为 `raw_photo_editor-1.4.0.zip`，SHA-256 为 `1c646eb13e92d18deb028333d3d958f3e21184d9370ab6272ed3ed87250da2ec`。插件代码提交为 `aa4d508`，Windows 和 Mac 在独立配置离线安装前均对同一份 ZIP 校验。托管机只使用仓库用例和程序生成的图片。

### 六节点导出

[可复现实验](../tests/jpeg_workflow_render.py)同时启用 Raw Reader、Raw Developer（−0.25 EV）、Retouch（自动选区、8% 磨皮、98% 纹理）、Transform（水平翻转）、Film Simulation（Eterna 250 与 Production 颗粒）和 Auto Level。输入为带灰块和纹理的合成 JPEG，使用完整精度的 CPU 合成器和平台原生胶片后端。运行了实际 Retouch 检测，图卡不含真人，不能代表多人磨皮的耗时。

每个进程在同一胶片会话中依次导出不同文件，计时包括显影、上游合成、胶片、最终合成、JPEG 质量 95 写入和元数据。排除 Blender 启动、图库预览、工程快照和输出复核。每轮检查图像尺寸、翻转方向、对比度和灰块均值。首轮可能包含驱动准备和着色器编译。机器负载会影响耗时，尤其是软件 Vulkan。

| 环境与输入 | beta.3 三轮中位数 | 1.4.0 三轮中位数 | 1.4.0 各轮耗时（秒） |
| --- | ---: | ---: | --- |
| [Windows 2025 x64，3072×2048](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51958847217/job/160647388912) | 64.91 秒 | 61.82 秒 | 66.18 / 59.85 / 61.82 |
| [Windows 2025 x64，4242×2828，内嵌 RGB ICC](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51958847217/job/160647388927) | 超出设备上限 | 144.92 秒 | 153.15 / 144.92 / 141.84 |
| [Apple Silicon，3072×2048](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51958847217/job/160647388903) | 9.15 秒 | 9.26 秒 | 20.77 / 9.26 / 8.72 |
| [Apple Silicon，4242×2828，内嵌 RGB ICC](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51958847217/job/160647388903) | 见下文同机对照 | 21.11 秒 | 29.80 / 18.36 / 21.11 |

Windows 使用 Blender 5.3.0 与 Mesa llvmpipe（LLVM 21.1.8）软件 Vulkan。630 万像素这组三轮中位数缩短 4.8%，上游捕获及胶片约占 90%。Mac 使用 Blender 5.3.1 与 Metal。首组三轮普通 JPEG 中位数增加 0.11 秒。不要据此推算用户独立显卡的速度或承诺所有场景都提速。

### Windows 大图和画质

[第一轮 Windows 大图测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51957936096/job/160644619511)中，beta.3 与首个候选包在切块前都尝试上传整个 FP32 RGBA 源图。4242×2828 需要 191,942,016 字节，超过测试设备 134,217,728 字节的单个存储缓冲区上限。新 [Vulkan 补丁](../blender_raw/vendor/spektrafilm/windows.patch) 在超限时逐块上传原始浮点像素，保留全图坐标和重叠区，依据中间缓冲区的字节数约束中心区域。仅印相模式的着色器使用局部索引，也改为按块传入源图。修复后，1200 万像素在同一规格的设备上连续三次成功输出，解码后 RGB 哈希一致。叠加多个大半径光学效果时，部分设备仍可能没有足够的单缓冲区容量容纳全部重叠像素，此时会报错，避免悄悄减小效果范围。

Linux 软件 Vulkan 单独对照使用 2059×1043 的非整块输入。一份渲染器沿用原来的整图上传，另一份强制走新的局部上传分支。Eterna 250 Production 输出的 6,442,611 个浮点分量逐位一致，190,241 个接缝邻域像素最大绝对差为零。另测仅印相模式，局部上传与非分块全帧输出也逐位一致。

[Mac 交替复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51960225991/job/160651700969)在同一台 Apple Silicon 测试机上，普通 JPEG 按 beta.3、1.4.0、1.4.0、beta.3 的顺序启动四个独立进程，每次导出四张。1200 万像素的 ICC JPEG 依次测 1.4.0、beta.3，各四张。下表将包含首张的中位数与排除各进程首张的中位数分开，单位为秒。

| Mac 输入 | 全部样本 beta.3 → 1.4.0 | 连续导出 beta.3 → 1.4.0 | 每版连续导出样本数 |
| --- | ---: | ---: | ---: |
| 3072×2048 | 11.13 → 10.18 | 10.50 → 9.95 | 6 |
| 4242×2828，内嵌 RGB ICC | 15.98 → 15.95 | 15.67 → 14.41 | 3 |

连续导出中位数分别降低约 5.2% 和 8.1%。首轮及交替复测的波动说明单张速度没有稳定提升。1200 万像素的首次导出为 30.38 → 31.29 秒。合成图与实际拍摄照片的颜色分布、人物数量和处理成本会有差别。

### 胶片与预览稳定性

[Windows 综合回归](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51958847217/job/160647388970)和 [Mac 综合回归](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51958847217/job/160647388878)各调用 40 个测试脚本，包含 64 款胶片关闭及开启 Production 的 128 次渲染。23 款修正的胶片中含 18 款富士，色块内部各通道均值的最大开关差为 Windows 0.00342154、Mac 0.00342158。Eterna 250 完整六节点 3072×2048 导出中央灰块在 beta.3 为 (224.96, 95.28, 0.94)。1.4.0 在 Windows 为 (145.47, 145.67, 146.14)，在 Mac 为 (145.78, 145.98, 146.45)。两端各自的一键工作流和逐节点工作流对照均有 55,296 个 RGBA 分量完全一致。

Windows 综合回归 40 项全部通过。Mac 首次 39 项通过，唯一失败项为 `raster_pixels` 在对 ICC 浮点结果要求逐位相同时检测到最大绝对差 5.96×10⁻⁸。同一批输入改变 ICC 转换的矩阵批次形状就能复现同等差异。新测试对原始 JPEG 码值、方向、相同输入的缩放及相同形状的直接转换坚持逐位相同，跨批次 ICC 结果要求绝对差不超过 4 倍 float32 机器精度（约 4.77×10⁻⁷）。无插件代码变更。[Mac 单项复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51960225991/job/160651700969)与 [Windows 单项复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51959359685/job/160648961298)均通过，归一化误差均为零。首轮工作流保留原失败状态，合并复测后每端各 40 项通过。

macOS 26.7.3 arm64、Blender 5.3.1 的两次独立窗口测试合计打开照片 36 次，获得 12 次不同曝光的完整新预览，观测到 350 个合成忙碌的计时器周期。两轮都验证了忙时延迟释放和空闲后回收。12 份 Film 与 12 份 Retouch 快照均只包含当前照片场景及其依赖，未压缩，触发整份工程保存的次数为零。两轮均正常退出。两份原始报告来自 macOS 27.2.1 的 Blender 5.3.1，不能据此排除特定系统、工程或长时间使用下再次崩溃的可能。

## 1.3.0 · 2026-12-24

[beta.4 补测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51622300142/job/159591533724)和[首个正式候选包](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51632890204/job/159596534105)在 macOS 上均有两项失败。Mac 的临时目录别名使 Smart Exposure 在重载导出快照后找不到显影图，只应用了手动补偿。另一个失败来自恢复测试用文件的纳秒时间戳未能精确还原。修复后重新构建安装包，以下结果只统计新包。

### 同一安装包的验证结果

Blender 5.3.0 离线安装 `raw_photo_editor-1.3.0.zip`。Windows x64 和 Apple Silicon 的实际测试进程读取了安装目录中的版本 1.3.0。两端在安装前校验了同一份 SHA-256，值为 `bd6742965f5ec9287d24662ecb8090962c32574035de0944dd08f5dc41e7d630`。

| 托管环境 | 综合测试 | 原生胶片专项 | 15 组旧库对照最大差 | 6 次高清预览对照最大差 |
| --- | ---: | ---: | ---: | ---: |
| Windows Server 2025 x64，软件 Vulkan | [22/22](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51633775996/job/159599406823) | [6/6](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51633775996/job/159599406773) | 0 | 0 |
| [macOS 26.7.3 arm64，Metal](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51634726941/job/159602632516) | 22/22 | 6/6 | 0 | 0 |

Windows 验证提交为 3350986，Mac 验证提交为 cb874d0，两者仅在测试任务的调度配置上有区别。Windows 工作流中的 macOS 15 任务因托管容量不足未启动，工作流总体显示失败。表中 macOS 26 任务独立完成了相同的 28 项，逐项核对了脚本名、退出码及安装包校验值。

[验证脚本](https://github.com/shawnyhu/RAW-Photo-Editor/blob/3350986/run_cases.py)在每个子进程结束时记录返回码。检查涵盖 Smart 全尺寸 EXR、传统测光、图库重启续导、低内存输出、Sony ARW6、Retouch 和批量压力。五组常规与低内存导出对照包括 PNG、TIFF、EXR、JPEG 以及带 Lite 的 JPEG。测试要求像素、格式、位深和 ICC 数据一致。重启测试需要保留同名目标和已完成文件，并逐像素对照恢复后的成片。

各平台分别将原生批量输出与 1.2.1 单帧库对照，将高清预览与独立渲染对照。合成 DNG 经 Lite 到 EXR 的后台渲染与本机直接调用原生库结果一致。跨平台色卡另取 64 个像素、192 个 RGB 分量，最大绝对差为 1.12×10⁻⁶。Windows 使用 Mesa llvmpipe 软件 Vulkan，本轮未在消费级独显上测速。

### 路径回归和实拍复查

在 Linux 上模拟类似 `/var` 指向 `/private/var` 的路径，修复前与 Mac 一样丢失 −1.08581 EV 测光偏移。修复后用干净的 Linux 测试副本运行 23 项回归全部通过。下文的 3840×2160 私有 DNG 在相同目录条件下复测，Smart 仍为 +0.54 EV，16 位 PNG 任一通道到顶占 1.45%，全白占 0.64%。常规输出与强制中断后恢复的低内存输出逐像素一致，RGB16 摘要与原始参考相同。托管机只接收仓库测试素材。

## 1.3.0-beta.4 · 2026-12-24

### 同包原生渲染与交互

Blender 5.3.0 离线安装同一份 ZIP，SHA-256 为 `b42e19ed6690eb3fc9062ec010c61ed0b1def21f250597e4fdbd583a07a1d9b5`。验证分支 b033d25 的全部 158 个安装条目与本地包逐字节相同。托管任务使用仓库测试图和合成 DNG。

| 胶片专项 | 首次高清 | 首次草稿 | 第二次草稿 | 切换配方后高清 | 15 次导出对照最大差 | 6 次高清预览对照最大差 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Windows Server 2025 x64 · Vulkan](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51622300142/job/159561198989) | 6.004 秒 | 0.122 秒 | 0.064 秒 | 0.129 秒 | 0 | 0 |
| [macOS 26.7.3 arm64 · Metal](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51622300142/job/159561199136) | 9.586 秒 | 5.937 秒 | 0.258 秒 | 0.356 秒 | 0 | 0 |

[预览测试](../tests/film_interactive.py)从 800×128 的 Portra 400 切换到 Portra 800，先做两次 640×102 草稿再恢复原预览尺寸。表中是单轮观测，从发布请求后计到收到结果，包含约 30 ms 的轮询粒度，不含 350 ms 的编辑停顿。草稿与高清各有独立句柄。Mac 首次创建草稿仍有明显延迟，空闲回收或尺寸变化后可能重新初始化。实测覆盖上游曝光改变、彩色转黑白、分辨率改变、损坏输入后恢复。草稿仅用于 Lite 的交互预览，不会写入最终导出。

15 组原生测试与本机 1.2.1 旧库的单帧渲染对照。6 组高清预览与本机独立单帧渲染对照。两端的后台 DNG → Lite → EXR 也分别与各自直接调用原生库的结果相同。跨系统另取色卡 64 点、192 个 RGB 分量，最大绝对差约 1.12×10⁻⁶。Windows 为 Mesa 25.3.6 llvmpipe 软件 Vulkan，Mac 为托管 Apple Silicon 环境。此处未测量消费级显卡或物理机器上的拖动帧率。

### 综合回归

[Windows 综合任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51622300142/job/159561198903)通过 22 项，另有上面的 6 项胶片专项。综合任务包括 Smart、传统测光、控制项兼容、跨进程恢复、批量压力、Retouch、Sony ARW6 和整个效果栈的渲染。低内存测试每次都重新导出，逐一核对 PNG、TIFF、浮点 EXR、JPEG 及带 Lite 的 JPEG 的像素、通道、数据类型和 ICC 数据。

[macOS 15](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51622300142/job/159569921881)、[macOS 26](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51623843361/job/159574708262) 和 [macOS 默认镜像](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51627511849/job/159578532343) 的综合任务连同重试共 5 次在启动前等待 15 分钟后被 GitHub 取消，提示 Apple Silicon 托管机容量不足。原工作流的总体状态包含这次调度失败。上表的 macOS 胶片专项由单独的任务完成。之后的[第 3 次运行](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51622300142/job/159591533724)取得了机器，22 项通过 20 项。两个失败项的原因与修复详见上面的 1.3.0 记录。

### 实拍测光

同一张照片分别使用 As Shot、Global、Center-Weighted 和 Smart Exposure。测试使用 Linux x64 上的 Blender 5.3.0、Linux 依赖和同源 RAW 桥接库。LibRaw 自动相机输入，相机白平衡，无 Look，手动补偿 0 EV。通过导出进程实际写出全尺寸 RGB 16 位 PNG，使用 Standard / sRGB 视图。以下百分比直接统计 PNG 中达到 65535 的像素。任一通道到顶可能丢失颜色细节，三通道到顶才是纯白。灯具和反光可能在 As Shot 下就已饱和。

| 3840×2160 线性 DNG | 预览测光 | 全尺寸测光 | 任一通道到顶 | 三通道全白 |
| --- | ---: | ---: | ---: | ---: |
| As Shot | 0 EV | 0 EV | 0.69% | 0.56% |
| Global | +1.76 EV | +1.78 EV | 19.79% | 1.79% |
| Center-Weighted | +1.74 EV | +1.76 EV | 19.53% | 1.74% |
| Smart Exposure | +0.63 EV | +0.54 EV | 1.45% | 0.64% |

该文件为 S-Gamut3.Cine 线性视频帧，DNG BaselineExposure 为 +5 EV。表中读数是显影后测得的额外补偿。两种传统模式都会使部分亮墙和浅色衣服失去细节。Smart 的 1600×900 预览有 8 个有效人脸区域，全尺寸有 7 个，读数相差 0.09 EV。另一张 7008×4672 Sony ARW6 HQ 合照中，三种自动测光分别为 +2.55、+2.22 和 +1.18 EV，任一通道到顶的比例分别为 11.16%、8.64% 和 2.05%。Smart 在该图预览与全尺寸之间相差 0.006 EV。两张实拍原图和成片只在本地测试，均未纳入仓库。

逆光人像可能需要增加曝光。[合成逆光测试](../tests/smart_exposure.py)中，Global 和 Center-Weighted 分别为 −0.62 和 −0.35 EV，Smart 为 +0.73 EV。测试还覆盖高调、暗场、小亮点、细条纹、轻微面积变化、透明与非有限像素、模型加载失败、异步队列切换和手动补偿。以上结果只代表这些场景。Smart 输出一个全图 EV，不做局部色调映射。测光不保证高光零裁切，也无法恢复拍摄时已丢失的细节。

作为稳定性诊断，将同一张 DNG 的全尺寸分析网格 RGB 乘以 2 的不同次幂。输入曝光依次为 −2、−1.5、−1、−0.5、−0.25、0、+0.25、+0.5、+1、+1.5、+2 EV。每次重新执行人脸检测和测光，输入变化量与自动补偿之和落在 +0.416 至 +0.749 EV 之间。该模拟没有引入传感器噪声或新的高光截断，不能替代相机包围曝光测试。

### 内存和恢复

使用相同 Linux 测试环境和 Sony 原图，按常规、低内存、低内存、常规的顺序做四次 Natural Retouch 全尺寸 RGB32 EXR 导出，每 80 ms 采样导出子进程 RSS。低内存模式限制 Blender 线程数，在可独立提供像素的 Reader 场景中跳过无用的三维渲染。涉及渲染层、Cryptomatte 或动画的图保留原渲染流程。

| 模式 | 两次峰值 RSS | 平均峰值 | 两次墙钟时间 |
| --- | ---: | ---: | ---: |
| 常规 | 7030、6952 MiB | 6991 MiB | 41.30、48.89 秒 |
| Low Memory Export | 6136、6143 MiB | 6139.5 MiB | 48.19、52.40 秒 |

平均峰值减少 851.5 MiB，约 12.2%。平均用时从 45.1 秒增加到 50.3 秒。此模式默认关闭。四次解码后浮点像素的 SHA-256 与 beta.3 一致，均为 `56806e49e87c15a83df8ecf4913e5d32eb3a35ab401ea2d1b4906f3093ad8649`。数据只涵盖导出子进程的常驻内存，未测量整机内存或独立显存。

在上述 DNG 上同时开启 Smart、低内存和恢复快照。显影时终止子进程，随后修改当前工程的测光和补偿，再从快照恢复。恢复结果与常规 Smart 导出的全部 RGB16 像素一致。[独立重启测试](../tests/export_resume.py)另外检查文件名、已保存文件、同名冲突、损坏的计划、进程锁、输入变化和失败重试。恢复依据本地版本、文件大小与时间戳检查链接输入，无法识别大小和时间戳都未改变的替换。硬中断可能在临时目录留有未发布文件。

## 1.3.0-beta.3 · 2026-12-24

### 同一安装包的原生渲染

Blender 5.3.0 在 [Windows x64](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51614466321/job/159534734712) 和 [macOS arm64](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51614466321/job/159534734770) 的干净配置中离线安装同一份 ZIP。SHA-256 为 `c7b3fe14a958cf2f3045a9d7539616caa45f72b9810fa24b0e842ab3dd112b58`。每端独立对照旧版原生库的单帧渲染。旧版库取自 1.2.1 的 cee298d，已核对其字节与 beta.2 相同。

Windows 和 Mac 分别通过 5 项胶片专项及 17 项综合测试。后者含合成 ARW6、实渲染效果栈、Retouch、失败恢复与混合导出。[Windows 综合测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51614466321/job/159534734634)使用 Windows Server 2025。[Mac 综合测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51617187273/job/159543936173)使用 macOS 15.8.3，胶片专项使用 macOS 26.7.3。由于 Apple Silicon 托管机容量不足，26 版综合任务在启动前超时，15 版完成后取消了仍在排队的重复任务。总工作流显示取消，测试结果以这里列出的四个已完成任务为准。

| 托管环境 | 设备探测，旧→新 | 960×640 第二张，旧→新 | 2049×1024 第二张，旧→新 | 15 组相对本机旧版最大绝对差 |
| --- | ---: | ---: | ---: | ---: |
| Windows Server 2025 x64，Vulkan，Mesa 25.3.6 llvmpipe，LLVM 21.1.8，CPU 执行 | 395→41 ms | 4.179→0.303 秒 | 10.404→6.600 秒 | 0 |
| macOS 26.7.3，Apple Silicon，Metal，设备型号未报告 | 11314→0.83 ms | 7.969→0.050 秒 | 7.590→0.201 秒 | 0 |

[对照脚本](../tests/film_export_session.py)使用 Portra 400，把第二张的输入亮度改为第一张的 0.6 倍。表中是一次测量，只计原生调用及 Python 像素转换。设备探测在库已加载、清除探测结果缓存后执行。旧版每次创建引擎，本版从第二张起可复用管线。第一张依然需要完整初始化，例如 960×640 在 Windows 实测 3.94 秒，Mac 实测 6.44 秒。颜色、颗粒、光晕、帧号、黑白和反转片的 15 组对照包括 9 次新建和 6 次复用。另注入无效参数，确认错误后释放句柄、重建并恢复正确输出。

[后台测试](../tests/film_worker_render.py)从合成 DNG 依次导出普通、胶片、同配方胶片、普通共 4 个浮点 EXR。两端的胶片输出与本机直接调用原生引擎的参考最大绝对差都是 0，首尾普通图片的像素也一致。整个小批次分别耗时 5.83 和 12.08 秒。另用[独立色卡](../tests/render_benchmark.py)在 128×96 图上跨平台比较 64 个采样点的 192 个 RGB 分量，最大绝对差为 1.12×10⁻⁶。两端各自重复渲染的最大偏差为 0。以上数据不代表消费级显卡速度，也不能推算整张 RAW 加速倍数。

### 本地实拍对照

在 Linux x64 的 Blender 5.3.0 上安装测试副本，使用 Linux wheel 和同源 RAW 桥接库。实拍输入是 Sony α7 V 的 14 位 ARW6 Compressed (HQ)，未打包或上传。下表中两版各测两次，顺序为旧、新、新、旧。Retouch 采用两份安装副本，白平衡测试仅替换显影模块。时间均为墙钟时间。

| 测项 | beta.2 | beta.3 | 核验 |
| --- | ---: | ---: | --- |
| Natural Retouch，全尺寸导出子进程峰值 RSS 均值 | 7777 MiB | 7013 MiB | 约减少 9.8%，每 80 ms 采样一次 |
| Natural Retouch，两次独立导出 | 42.52、36.40 秒 | 42.82、34.54 秒 | 耗时区间重叠，未确认导出提速 |
| 自动白平衡预览，解码至写出 EXR | 6.51 秒 | 4.95 秒 | 1600×1067，平均值 |
| 取样白平衡预览，解码至写出 EXR | 4.43 秒 | 3.29 秒 | 1600×1067，平均值 |

全尺寸测试使用三线程 Blender、7008×4672、32 位浮点 RGB EXR。四次导出的解码像素 SHA-256 均为 `56806e49e87c15a83df8ecf4913e5d32eb3a35ab401ea2d1b4906f3093ad8649`。再次安装后结果相同。独立测量曝光调整，+0.75 EV 的 EXR 和 −0.50 EV 的 16 位 TIFF 采样最大绝对差分别为 0 和 1.71×10⁻⁵。

白平衡测试使用 OIIO 两线程、AUTO 相机输入。六组新旧预览的像素摘要逐组一致，覆盖相机、自动、取样、旧取样裁切和两种 50% 输出。[显影代码](../blender_raw/raw_backend.py)在取样区域一致时，复用 3504×2336 基图生成的 16 位预览，省掉一次相同缩放。仍单独缩放浮点高光差值。旧 Sony 工程可能从未裁切图取样，因此保留其原路径。样本量小，无法将计时比例推广到其他相机和系统。

### 胶片批处理

[早期不限制尺寸的实验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51584384252/job/159434053523)在 Metal 从大图切回小图后，最大绝对差约为 0.016，即使上游已完成曝光补偿也能复现。尚未确定是哪个着色步骤引起差异。因此 [原生桥接](../blender_raw/vendor/spektrafilm/photo_bridge.mm) 只在单个导出进程中为相同尺寸、完整原生参数和帧号保留一个渲染器。每次都提交新像素，参数改变时销毁原实例。遇到无胶片照片、单项失败或导出结束时释放实例。实时预览仍使用独立进程。

一张 7008×4672 的 RGBA32F 缓冲约占 500 MiB。为防止多张同尺寸临时纹理与后续合成和下一张 RAW 的解码重叠，[共享桥补丁](../blender_raw/vendor/spektrafilm/frame-resources.patch)在同步渲染成功后调用两个后端已有的 `releaseTransientResources()`。编译后的管线可以继续使用。实际显存是否立即归还操作系统还取决于驱动。

在独立的 Linux 测试副本中，为 Vulkan 的分配和释放加入计数，使用 Mesa 25.0.7 llvmpipe、LLVM 19.1.7。960×640 浮点色卡以 1 倍和 1.5 倍两种亮度交替输入，关闭颗粒和光晕。连续 20 帧中仅首次创建渲染器。每帧跟踪到的 14 个临时缓冲合计 98,307,692 字节，回读后计数及缓存字节数均归零，输出与各自单帧参考完全相同。第 2 至 20 帧回收后 RSS 为 163,508 KiB。该短测没有覆盖长期运行或物理显卡的内存行为。

同一台测试机的 7 轮独立进程对照中，Vulkan 设备探测耗时中位数从 807 ms 降至 50 ms。调用计数表明旧探测编译了 10 条计算管线，新探测只检查资源和设备，10 条管线推迟到真正的渲染初始化。删除任一着色器、损坏 SPIR-V 文件头、截断浮点查找表以及驱动不可用均得到错误。Metal 也将编译推迟到实际渲染。如果驱动拒绝编译，要到这一步才能看到错误。

[Windows 预检](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51610991465)使用 Blender 5.3.0、Windows Server 2025 x64 与 Mesa 25.3.6 llvmpipe（LLVM 21.1.8，软件 Vulkan）。DLL 与旧版的 15 组浮点参考输出逐组相同，覆盖尺寸增减、颗粒与光晕、帧号、Portra 400/800、HP5 Plus 和 Ektachrome 100。故障注入后可重新建实例。原生设备探测单次对照为 601→46 ms。960×640 和 2049×1024 的第二幅不同亮度色卡，独立创建与复用分别耗时 4.64→0.23 秒、8.96→4.59 秒。后者触发分块。测试不包含 Blender 启动和图像读写。该预检的 Windows DLL 与最终版一致，预检 ZIP 仅用于 Windows。

### 失败恢复和限制

- [Retouch](../blender_raw/retouch_node.py) 仅在后台全尺寸合成、自动或人脸选区、美白为零且内部接线通过检查时旁路相关计算。共享、带动画以及不符合检查的旧组保持原样。恢复操作随渲染作用域结束执行，异常退出也恢复原接线。
- [失败项选择](../tests/export_failed_selection.py) 使用当前项目上次批次中明确失败的照片 UID，尊重搜索过滤。取消时的未处理项和已写入照片的元数据警告不会被选中。切换工程后继续显示旧批次的进度并注明来源。用户可撤销选择，需自行确认覆盖设置再导出。
- [32 项混合测试](../tests/batch_export_stress.py) 有意损坏 4 个输入，28 份有效图像全部写出，像素一致且无残留。另用[故障注入](../tests/export_buffer_cleanup.py)验证解码器在等待终止超时后仍能回收，并继续清理其他任务。

### beta.3 时的后续验证优先级

1. 在有独立显存的 Windows 显卡和不同统一内存容量的 Mac 上，记录连续 32 MP RAW 加 Retouch、颗粒及光晕时的峰值与空闲回落。优先检查小内存机器上的连续导出。
2. 将部分失败的批次另存为可检查的清单，按原始目标名预览重试时的冲突。目前选择只保留到下次导出或切换项目。
3. 对多机型、不同白平衡和高光场景扩展预览对照。实时胶片预览的首次初始化仍较重，若采用常驻进程，需先验证取消、设备丢失与崩溃恢复。

## 1.3.0-beta.2 · 历史基线

2026-12-24 · Blender 5.3.0 · Windows x64 / macOS arm64

**结论**　同一安装包在两端都能从 RAW 生成带有内置 Lite 胶片效果的 EXR。后台结果与本机直接调用原生库的参考图一致。主要性能风险是胶片渲染器的重复初始化，以及大图 Retouch 合成的常驻内存。当前测试包已优化 RAW 高光恢复与胶片图像交换，修复缓存解绑、取消任务和失败任务的清理问题。

[Windows 测试记录](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51583098150) · [macOS 测试记录](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51582877715)

两端从干净配置安装，经 SHA-256 校验的 ZIP 为 `2744af8aab88ef8e8fba82e30ca8618a55c2abcd5477dffae13c91b38517ab3e`。云端只使用仓库夹具和合成图。实拍原片留在本地测试环境。

### 两端实际渲染

[基准脚本](../tests/render_benchmark.py)在安装的扩展中创建 Kodak Portra 400 和 Portra Endura 配方，关闭颗粒和光晕，渲染线性 Rec.709 渐变图。计时从调用原生渲染接口到取得浮点结果，不含安装、Blender 启动、设备探测和生成色卡。128×96 共 5 帧，960×640 共 4 帧。下表给出每个尺寸的第一帧及后续帧的中位数。

| 托管环境 | Lite 实际路径 | 128×96 首帧 / 后续 | 960×640 首帧 / 后续 | 重复帧最大绝对差 |
| --- | --- | ---: | ---: | ---: |
| Windows Server 2025 x64 | photo_film.dll，Vulkan，Mesa 25.3.6 llvmpipe，LLVM 21.1.8，CPU 软件执行 | 3.94 / 3.62 秒 | 4.04 / 4.06 秒 | 0 |
| macOS 15 arm64 | libphoto_film.dylib，Metal，Apple 托管虚拟机 | 6.72 / 6.42 秒 | 7.32 / 6.50 秒 | 0 |

Windows 的 Blender 主进程使用 OpenGL，Lite 通过自己的 Vulkan 接口运行。Mac 在同类机器的独立实验中报告 Apple Paravirtual device。上述数字反映托管环境，不支持判断实体显卡快慢、显存上限或交互帧率。没有覆盖 NVIDIA、AMD、Intel 的实际驱动，也没有在实体 Apple Silicon 桌面上做长时间操作测试。

- 比较两个日志中 `CHART` 的同位置 8×8 个像素，共 192 个通道值，最大绝对差约 1.12×10⁻⁶，平均绝对差约 1.96×10⁻⁷。跨平台抽样只覆盖该配方和色卡。
- [后台导出](../tests/film_worker_render.py)从同一个 3456×96 合成 DNG 每批导出一张参考图和两张胶片图，预览暂停。Windows 9.90 秒，Mac 23.22 秒，含快照、子进程启动、RAW 解码、合成和三份 EXR 写入。两端的第一张胶片图相对各自原生参考图逐像素最大误差均为 0，第二张通过重复性校验。
- [原生效果栈](../tests/native_scene_pipeline.py)和[胶片图](../tests/spektrafilm_graph.py)分别覆盖直通 RAW、插入 Exposure 后的合成器输入、嵌套组、多层胶片、暂停预览、实际导出和快照进程。另检查了合成 ARW6、Retouch 识别与手工遮罩、预览取消、批量编码和旧 OFX 旁路。
- [Mac 的完整胶片库对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51581882397/job/159425895841)使用 beta.1 安装包，通过 64 款胶片推荐配方、15 条黑白路径和 24 组黑白颗粒渲染。逐项核对两个安装包，原生库、着色器与配方均未变。两版基准色卡的 Mac 采样值完全相同。beta.2 另测了三种 RGB 转换、推拉冲洗和三种胶片画幅，未在 beta.2 完整重跑所有胶片组合。
- [第一轮](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51581882397)在 Windows 的 Mesa 26.0.3 软件 Vulkan 驱动上遇到 LLVM 22.1.1 指令选择错误。[限制指令集](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51582206979)后仍在 vulkan_lvp.dll 内出现访问异常，部分 Blender 子进程同样受影响。[对照试验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51582602820)用 beta.1 分别在 Mesa 25.3.6 和 Microsoft WARP 上完成了原生测试。beta.2 的 Windows 测试用 Mesa 25.3.6。软件驱动只安装在一次性测试机上，扩展不安装驱动，也不会更改用户系统的驱动设置。

### 实拍 RAW 与 Retouch

使用 Blender 5.3.0 的 Linux x64 隔离配置、Linux wheel 和同源 RAW 桥接库，分别安装 beta.1 与 beta.2 的测试副本。原片为 Sony ARW6 Compressed (HQ)，有效尺寸 7008×4672。该测试不调用 Lite。没有将实拍测试与两端的合成 DNG 计时混用。

| 项目 | beta.1 | beta.2 | 检查 |
| --- | ---: | ---: | --- |
| 全尺寸高光计算 | 1.254 秒 | 0.228 秒 | 输出浮点像素逐字节相同 |
| 1600×1067 预览高光计算 | 0.303 秒 | 0.044 秒 | 输出浮点像素逐字节相同 |
| Natural Retouch 全尺寸 EXR 导出 | 39.66、48.35 秒 | 39.86、40.19 秒 | 四次 RGB32 像素摘要相同 |
| 单个导出子进程的峰值 RSS | 7789、7773 MiB | 7754、7776 MiB | 每 80 毫秒采样，不含主进程 |

交错顺序为旧版、新版、新版、旧版。高光用时为每版两次均值。[高光恢复](../blender_raw/raw_backend.py)只改变了取 RGB 最大分量的方式。全图该阶段耗时约下降 82%。全链路样本较少且共享 CPU 有波动，不能据此承诺整次导出的固定提速比例。Retouch 子进程峰值仍接近 7.6 GiB，大图合成需要优先关注内存。原片另经[独立导出测试](../tests/native_worker_export.py)检查，32 位 EXR 采样最大误差为 0，16 位 TIFF 约 1.71×10⁻⁵。

### 已处理的内存和稳定性问题

| 问题 | 改动和验证 |
| --- | --- |
| 无效大图先分配再报错 | [胶片交换](../blender_raw/film_backend.py)先校验 EXR 维度、通道和深度。[回归测试](../tests/film_exchange.py)确认超限、深度和体积图在读取像素前拒绝，末尾不足一块的无效像素仍能检出。 |
| 交换层持有输入整帧和全图布尔掩码 | 尽早释放 RGB 及透明度视图，按 64 行检查有限值。4096×3072、固定随机输入、以独立 NumPy 输出模拟原生返回的隔离测试中，RGB 路径峰值约 594→450 MiB，直通及不透明路径约 498→450 MiB，透明路径约 558→510 MiB。四组像素摘要均相同。测量限于主机端，不包含 GPU 内存。 |
| 取消时临时 EXR 泄漏 | [预览](../blender_raw/film_bake.py)与[导出](../blender_raw/jobs.py)把临时文件放到父进程管理的目录中。实际中止 512×512 快照不再遗留约 4.2 MB 的 input.exr。写入期间取消导出后目录清空，已保存文件保留，同卷原子提交、重名保护和失败后继续均已复测。 |
| 删除预览缓存后仍显示就绪 | [Film 预览](../blender_raw/film_preview.py)恢复输入连接，开启实时预览时重新排队。测试覆盖暂停、实时、删除和重开。300 张缩略图排队时，当前 Reader 和 Developer 的调度及并发限制通过模拟测试。 |
| 批量任务失败时未释放源图 | [后台进程](../blender_raw/worker.py)在每个已成功解码的缓冲区上登记清理动作。[失败注入测试](../tests/export_buffer_cleanup.py)检查中途解码失败、渲染准备失败以及保留未保存修改。 |

### 混合批次

在 Linux 测试副本中连续处理 32 个合成 DNG，启用 Exposure 与 Retouch，其中 4 份输入被故意损坏。后台进程用时 28.39 秒，采样峰值约 878 MiB。4 个失败项没有阻断后续 28 份有效文件。导出目录只有预期文件，所有有效输出的浮点像素摘要一致。该批次是小图稳定性检查，不能代替大图长时间压力测试。

第一次压力测试脚本跨越多次 `lib.photos.add()` 保存 Blender RNA 对象，集合扩容后访问失效引用触发崩溃。插件的导出操作从当前图库重新读取选择。按同样方式编写的[批量回归](../tests/batch_export_stress.py)通过。外部脚本应保存照片 UID，在图库增删完成后重新查询照片。

### beta.2 的初步实验和待办

1. **胶片批处理的初始化。** [原生桥接代码](../blender_raw/vendor/spektrafilm/photo_bridge.mm)每次调用都会创建并销毁渲染器。Metal 后端在初始化期间加载着色器源码并创建计算管线。[独立 C++ 实验](../tests/renderer_lifetime.cpp)直接链接随包库，以默认参数分别调用单帧入口和持有同一渲染器的接口。[第一次测量](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51583548403)中，Apple 虚拟设备创建渲染器耗时 8.57 秒，960×640 单帧入口约 6.74 秒，同尺寸复用后第二、三帧约 0.020、0.019 秒。Windows 软件 Vulkan 对应约 0.644 秒和 0.502、0.517 秒。此实验不经过 Blender，不计入快照、RAW 和 EXR 成本，不能推算插件整体加速倍数。
2. **守住调色一致性。** 第一次实验在 Metal 上用旧标量接口传入 +0.5 EV 时，两条路径最大绝对差约 0.0151，超过 0.00001 阈值。此案例不能单独证明是缓存失效问题。当前插件把曝光施加到上游 RGB，发送零胶片 EV。beta.2 继续使用每帧独立的引擎。优先考虑在同一导出进程内按配方限定复用范围，遇到错误或设备切换销毁实例。合入前还需验证逐款胶片、黑白和反转、颗粒、空间效果、显存回收及长批次。实时预览由独立进程执行，跨进程复用需要另行评估取消和崩溃隔离。
3. **Retouch 大图内存。** 检测模型已有缩图和会话缓存。全尺寸遮罩、多个模糊尺度、图像合成和输出缓冲会同时占用内存。下一轮应分开测量遮罩生成、合成和 EXR 写入，优先检查关闭的分支是否能在保持 Skin Mask 和边缘一致的前提下跳过。当前保留原有图像算法及串行导出。

[第二次原生对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51583836615)按现行曝光方式将输入 RGB 放大 1.5 倍，并切换分辨率、Portra 800 和默认配方。Windows 软件 Vulkan 的 15 次复用结果与单帧参考完全一致。960×640 单帧入口约 0.333 秒，复用的三次中位数约 0.271 秒。Mac 的扩展实验见同一记录和 [macOS 26 记录](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51584384252)，不计入已验证的安装包功能。

## 复测方式

在干净 Blender 5.3 配置中启用安装包，记录其 SHA-256 和实际图形设备。进入源码包根目录，按平台使用 Blender 可执行文件的完整路径。前五项和带 `--real-film` 的项目需要可用的原生 Lite 设备。第一项可在末尾追加 `-- --reference "/path/to/previous/vendor/spektrafilm"` 对照旧版原生库，目录内须保留查找表和着色器。最后三项仅在本地使用可读取的 RAW，临时拷贝在结束后清除。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/film_export_session.py
blender -b --offline-mode --python-exit-code 1 -P tests/render_benchmark.py
blender -b --offline-mode --python-exit-code 1 -P tests/film_worker_render.py
blender -b --offline-mode --python-exit-code 1 -P tests/native_scene_pipeline.py -- --installed --real-film
blender -b --offline-mode --python-exit-code 1 -P tests/spektrafilm_graph.py -- --installed
blender -b --offline-mode --python-exit-code 1 -P tests/film_exchange.py
blender -b --offline-mode --python-exit-code 1 -P tests/export_buffer_cleanup.py
blender -b --offline-mode --python-exit-code 1 -P tests/export_failed_selection.py
blender -b --offline-mode --python-exit-code 1 -P tests/raw_preview_resize.py
blender -b --offline-mode --python-exit-code 1 -P tests/batch_export_format.py -- --installed
blender -b --offline-mode --python-exit-code 1 -P tests/batch_export_stress.py
blender -b --offline-mode --python-exit-code 1 -P tests/film_interactive.py -- --real-film
blender -b --offline-mode --python-exit-code 1 -P tests/low_memory_export.py -- --real-film
blender -b --offline-mode --python-exit-code 1 -P tests/export_resume.py
blender -b --offline-mode --python-exit-code 1 -P tests/developer_meter_controls.py
blender -b --offline-mode --python-exit-code 1 -P tests/smart_exposure.py
blender -b --offline-mode --python-exit-code 1 -P tests/smart_exposure_raw.py -- "/path/to/photo.dng" --check-resume
blender -b --offline-mode --python-exit-code 1 -P tests/retouch_raw_export.py -- "/path/to/photo.ARW"
blender -b --offline-mode --python-exit-code 1 -P tests/retouch_raw_export.py -- "/path/to/photo.ARW" --low-memory
```

原生实验的头文件来自 `blender_raw/vendor/spektrafilm/core-source.tar.gz` 中的 `src/SpektraAppBridge.h`。使用 C++17 编译 [renderer_lifetime.cpp](../tests/renderer_lifetime.cpp) 并链接同目录下该平台的随包库。默认测试改变输入亮度、分辨率与胶片，追加 `--legacy-ev` 可单独检查旧接口的曝光参数。
