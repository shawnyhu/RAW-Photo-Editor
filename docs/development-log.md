# RAW Photo Editor 开发日志

这份记录从早期 Windows 移植写到首个公开版本，重点是几次改变工程结构或导致错误输出的决定。0.x 版本号来自迁入公开仓库前的开发记录。文中链接指向目前可查阅的公开实现和测试；[CHANGELOG](../CHANGELOG.md) 记录面向用户的版本变化，[开发交接](development.md) 说明如何在新电脑上构建和验证。

## 2026-11-18 至 19 · 离线安装与 Windows 移植（0.7–0.15.x）

最初的 Windows 安装包解决了离线 RAW 显影。加入 Apple Silicon 后，一个 ZIP 需要为两个平台携带对应 Python wheel 和原生库。胶片渲染在 Mac 使用 Metal，在 Windows 使用 Vulkan。移植时有两个故障适合作为以后更换依赖或后端时的对照。

- **Nikon Z8 HE 的缓存身份。** Windows 临时目录可能同时出现 8.3 短路径和长路径。Reader 和 Developer 请求同一份 EXR，却可能拿到两个 Blender Image 数据块。0.15.5 按请求键和解析后的绝对路径识别同一份缓存。若再出现重复解码或图像绑定错误，保留冷热缓存与两种路径的对照，并比较同设置下的线性 RGB。参见[缓存与源文件处理](../blender_raw/catalog.py)。
- **Scanner 开关影响跨平台色彩验证。** 不开 Scanner 的参考图可以通过，但实际启用 Scanner 的印片结果仍出现黑白点偏差。0.15.6 修正了 Vulkan 端的黑白点转换与印片标定。以后改胶片后端，要用同一输入、胶片和印片分别比较 Scanner 开关前后的线性 RGB 与 Alpha。参见[胶片引擎来源与本地改动](../blender_raw/vendor/spektrafilm/NOTICE.md)。

随后，原片、解码预览与 Gallery 缩略图逐步分开管理。预览可以从缓存恢复；用户选择嵌入原片时，工程才会携带重建原始显影所需的文件。在新电脑验证工程可携带性时，分别测试链接原片和嵌入原片。[用户指南](workflow.md)

## 2026-11-19 至 20 · 每张照片拥有独立 Scene（0.16–0.19.6）

0.18 的工作流从照片节点树推算卡片顺序，批量复制调整已经需要保护目标原片和自定义连线。0.19 转向 Blender 5.3 的原生 Compositor & Effects。照片通过 `photo.scene` 持有 Scene，`scene.compositor_effects` 决定效果顺序。Raw Reader 与 Raw Developer 是初始栈，复杂分支和遮罩放入 Custom Compositor。预览与导出各自遵守效果开关。0.18.x 及更早工程使用单树模型，继续处理旧工程用其匹配版本；切换到新模型可新建 Photo Workspace 并重新导入原片。[照片场景](../blender_raw/compositor.py) · [效果遍历](../blender_raw/scene_pipeline.py)

这次迁移留下了三个有明确复现步骤的回归：

| 症状 | 定位与修复 | 再验证 |
| --- | --- | --- |
| 从偏好设置启用扩展失败，第二次启用报 `BR_Photo` 重复注册 | 首次注册期间创建辅助 Scene，遇到 Extension Manager 受限的 Blender 上下文后中断，已注册的类型留在进程中。0.19.2 将创建 Scene 延至注册完成后的 timer。 | 用新配置，通过真实窗口首装和再次启用。[安装与升级测试](../tests/native_extension_install_ui.py) |
| 两张同尺寸照片间 A → B → A，Gallery 已选中 A，Viewer 还显示 B | 0.19.6 在实际切换 Scene 后重设活动效果以触发合成，同时保留每张照片的卡片选择。只检查当前 Scene 会漏掉这类错误。 | 用真实点击来回切换，读取 Viewer 像素，检查静置后是否停止重算。[切图测试](../tests/native_photo_switch_ui.py) |
| 批量粘贴后多张照片引用同一原片或一处调整影响另一张 | 粘贴保留每个目标的 Reader 和原片，复制之后的效果，隔离可变节点组与生成的缓存。真实窗口里的增量 Undo 与后台操作也需要分别覆盖。 | 对两张目标粘贴，再改其中一张，保存重开并撤销整批。[批量调整测试](../tests/native_adjustments.py) |

**保留原生 Settings 子面板的原因。** 5.3 上用 `HIDE_HEADER` 隐去标题会让静止窗口持续重绘。若后续 Blender 提供新的面板接口，可用[空闲重绘探针](../tests/native_hidden_header_probe.py)测量改动前后 draw 次数，并在真实窗口核对拖拽、折叠和卸载。此项保留为后续版本的验证点。

## 2026-11-23 · 胶片校准、Mac OFX 与批量导出（0.20.0–0.20.3）

**Lite 与 OFX。** 0.20.0 加入独立的 Spektrafilm OFX 节点。Lite 可直接使用捆绑引擎；OFX 经独立 host 调用用户安装的完整官方插件。早期包遗漏了编译后的 Mac host。0.20.3 补齐 arm64 可执行文件，并在 ZIP 安装丢失执行位时恢复文件所有者的执行权限。排查顺序是检查 host 架构与权限、定位完整插件、核对插件版本，再渲染测试图检查曝光与 Alpha。[OFX 适配器](https://github.com/shawnyhu/RAW-Photo-Editor/blob/v1.2.1/blender_raw/spektrafilm_ofx_engine.py) · [Mac 运行测试](https://github.com/shawnyhu/RAW-Photo-Editor/blob/v1.2.1/tests/ofx_macos_runtime.py) · [实际像素测试](https://github.com/shawnyhu/RAW-Photo-Editor/blob/v1.2.1/tests/native_ofx_pipeline.py)

**从负片预设切换到反转片。** 含自定义 DIR 耦合系数的 Portra 预设切到 Velvia 后，旧系数可能使画面出现青色反转。0.20.1 调整了反转片的处理模式；0.20.2 又将导入的四组校准系数与来源胶片关联。切换时使用新胶片的校准，切回来源胶片时可恢复预设值。验证要包括一份带完整校准的预设，同时检查颗粒、扩散等独立设置是否保留。[校准用例](../tests/spektrafilm_calibration.py)

**同批照片导出了不同格式。** 三张照片原设置为 JPEG、PNG、PNG，在导出窗口选择 JPEG，旧 worker 仍可能按各自 Scene 的格式输出。0.20.3 在开始导出时冻结整批编码参数；选用 Follow Scene 时，各照片继续使用自己的视图设置。未显式传入输出设置的 `jobs.start_export` 调用仍可使用每张照片自己的格式。回归会读取三张实际生成的文件，并在导出途中修改界面设置，确认已经开始的批次不受影响。[队列实现](../blender_raw/jobs.py) · [导出回归](../tests/batch_export_format.py)

## 2026-11-24 · 裁切与首个公开版本（1.0.0–1.0.1）

**裁切与透视。** 1.0.0 把透视校正、旋转和裁切合并到同一套坐标变换，按实际预览或导出尺寸求采样。四条参考线校正的是整幅图像，随后由裁切框决定最终构图。几何测试用梯形线图和已知坐标的 EXR，检查实际输出尺寸、边缘、HDR 和 Alpha；窗口测试再检查拖动手柄、确认与取消。[几何实现](../blender_raw/crop_geometry.py) · [像素测试](../tests/crop_perspective.py) · [窗口测试](../tests/crop_perspective_ui.py)

**独立公开发行。** 1.0.1 确立扩展 ID `raw_photo_editor`。升级旧版时先在 Blender 偏好设置中停用 `blender_raw`，再启用新扩展。Windows 解码器改用 LLVM OpenMP；四份旧 DCP 从安装包移除，旧配方若指定了其中的文件，需重新选择相应的外部配置。发布包保留第三方许可证、原生代码来源和校验信息。[第三方依赖说明](../blender_raw/vendor/THIRD_PARTY.md) · [分发检查](../tools/verify_distribution.py)

本次公开发布对应提交 [007dbb3](https://github.com/shawnyhu/RAW-Photo-Editor/commit/007dbb3abf60574939d8642634faf4694b8faab3)。Apple Silicon 在 Blender 5.3.0 构建、安装并验证裁切交互；Windows x64 安装同一个 ZIP 并验证原生场景、批量导出和裁切像素。两个平台通过后发布安装包、源码包及各自的 SHA-256。GPU 后端的历史测量和与 DaVinci Resolve 的同图对比有各自的验收条件；公开发布流程没有执行 Resolve 对照。[公开 CI 记录](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/45360386980) · [发行文件](https://github.com/shawnyhu/RAW-Photo-Editor/releases/tag/v1.0.1)

## 2026-11-25 · 在干净克隆中复核开发交接

以 `v1.0.1` 源码和全新的 Blender 用户配置，在 Windows x64、Blender 5.3.0 上按交接步骤构建并离线安装。安装测试读取了实际导出的 EXR 像素；批量测试确认三张照片都写成 JPEG，并保留原 Scene 设置；裁切测试覆盖 HDR、Alpha、保存重开和后台导出。另用出厂配置直接加载源码，验证了 Developer 在效果开关、重排后的源图绑定。这次 macOS 的依据是上一条公开 CI 记录。

从本次提交开始，新生成的源码包会携带根目录 `AGENTS.md`、开发交接和本日志。若要复现已经发布的版本，请使用对应标签；要取得最新交接记录，请读取 `main`。

## 2026-11-25 · 大图库的导出启动和缩略图排队（1.0.2-beta.1）

在 1.0.1 中，点击导出确认后，主线程为图库中的每张照片重复遍历所有 Developer，再保存项目快照。用 Windows x64、Blender 5.3.0 构造 200 张照片，每张各有 Reader、Developer 和 Spektrafilm Lite，只选一张导出：启动后台任务前的准备耗时 81.0 秒，其中 80.8 秒发生在保存快照之前，节点来源查询执行了 40,000 次。改为只沿所选照片启用的渲染链收集原片、外部配置和 LUT 后，同一测例耗时约 0.31 秒。测量止于创建后台进程之前，不包含 RAW 解码、Metal/Vulkan 或最终编码。导出仍同步保存项目快照，大量嵌入数据的写盘时间会受工程大小影响。[导出准备](../blender_raw/jobs.py) · [跨照片及嵌套绑定回归](../tests/native_source_binding.py)

导入后，活动照片的 Reader 已经能插队，但随后提交的 Developer 原先会排在旧缩略图之后。现在缩略图有独立队列，最多使用一个预览子进程；活动照片的 Reader 与 Developer 优先调度，总数限制为两个。缓存命中的缩略图也分多次 UI 更新处理。回归用 300 张待处理照片，故意延迟第一张缩略图，验证切图后的 Reader 与自定义白平衡 Developer 可以先完成。批量导入同时改为每批建立一次已有原片的路径索引。[调度回归](../tests/preview_scheduling.py) · [批量导入回归](../tests/import_batch_paths.py)

另在 Windows 的全新安装配置中，用同一份真实 Canon CR3 的 200 个独立文件名启动缩略图队列，打开第 125 项并指定 6700 K 白平衡。实际子进程用 4.62 秒完成该照片的 Reader 和 Developer，此时仍有 198 项缩略图排队。这个测试检查调度顺序，耗时只适用于该样张和测试机。

## 2026-11-26 · 裁切节点的单轴透视和大幅拖角（1.0.2-beta.2）

用户在 Mac 实测通过了上一版大图库修复。这次处理 Crop & Perspective 的三个问题。旧检测器会把照片上分散的边缘拼成两对参考线，直接用来校正整幅图。对照六张本地实拍，旧版在五张上应用了双轴透视，包括人物和落叶。新版要求同一方向两条间隔足够的长直线，检查边缘是否连续、其他线条是否支持同一透视，以及成片保留的原图面积和远近伸缩。六张实拍中，四张保留原构图，两张只有纵向通过。这个样本用于复现错误，无法给出普遍识别率。[检测实现](../blender_raw/crop_detect.py) · [合成图回归](../tests/crop_detection_confidence.py)

**Vertical** 取左右两条参考线，**Horizontal** 取上下两条，**Both** 按四边求透视。节点分别存储下次操作选取的方向和已经生效的方向，点击方向按钮、取消或检测失败均保留现有结果。旧节点缺少 `bounded_guides` 属性时沿用原有的采样边界，重新应用透视后才切换。用 beta.1 保存了一个大幅透视的真实 `.blend` 测试文件，beta.2 重开后四个角的反向采样坐标完全一致。[节点参数](../blender_raw/crop_node.py) · [像素、复制及保存回归](../tests/crop_perspective.py)

在 3:2 图像上用默认参考框固定三个角，只把左下角从图高 15% 向上拖。旧版到 74% 时，虽然四边形仍为凸形，整幅照片的投影已跨过消失线，编辑器丢弃了鼠标移动。新版只对可采样的区域拟合裁切；接近四点交叉时，拖动止于有效边界。独立配置安装后，通过 Blender 窗口事件把同一个角直接拖到 78% 并确认，另测了偏离手柄中心抓取、取消、横纵单轴和弱线条提示。导出的 EXR 检查了实际像素坐标、HDR 和 Alpha。[几何实现](../blender_raw/crop_geometry.py) · [几何回归](../tests/crop_axis_geometry.py) · [窗口测试](../tests/crop_perspective_ui.py)

公开测试包对应提交 [88bd66b](https://github.com/shawnyhu/RAW-Photo-Editor/commit/88bd66bea6359bfeac936df6ea4319598fbc787b)。Apple Silicon 在 Blender 5.3.0 完成离线安装、窗口拖角、透视几何、导出像素和批量导出回归，Windows x64 安装了同一个 ZIP 并通过几何与导出测试。分支另补了一张纵幅合成图，专门覆盖消失线穿过画面上部的情况，已在 Windows Blender 5.3.0 通过。[跨平台验证记录](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/45735328785)

## 2026-11-27 · 调色效果卡片、Developer 测光和查看器背景（1.0.2-beta.3）

照片工作区的 **Add Scene Effect** 保留 Blender 资产目录和搜索，在目录前提供 **Adjust** 子菜单。九种卡片各自持有原生节点，在 Settings 里直接编辑；复制卡片或跨照片粘贴会得到独立参数和曲线。Gamma 在 Blender 5.3 中的节点类型是 `ShaderNodeGamma`，图像端口名为 `Color`，其余八种使用 `Image`。裁切后的输出尺寸沿同一条图像连接向前查找，因此在裁切后继续调色也能导出正确画幅。Spektrafilm Lite 和 OFX 单列一组，自定义节点组使用 **Custom Compositor**。[卡片映射](../blender_raw/adjust_effects.py) · [效果卡片回归](../tests/adjust_effect_cards.py) · [裁切后调色导出](../tests/crop_perspective.py)

Raw Developer 按 **Camera & Look**、**White Balance**、**Auto Exposure** 分组。**As Shot** 与 **Meter** 共用旧的 `auto_exposure` 值；取消 As Shot 会选择 Spot。保留所有已保存模式的枚举编号，包括两种早期胶片测光。原生效果卡片仍然使用同一个 Exposure 输入和动画路径。旧工程加载时只调整这个输入的界面可见性。测试覆盖普通节点和效果卡片、两个曝光关键帧、复制、保存重开及旧模式。[测光模式](../blender_raw/metering.py) · [Developer 回归](../tests/developer_meter_controls.py)

查看器的底色由 Photo Workspace 保存。Image Editor 按实际缩放和平移坐标填充照片外的区域，三档颜色分别为黑、深灰和浅灰。回归从真实窗口读取颜色，对比图内半透明像素、相邻图库、全局主题及导出 PNG，并检查工作区设置能随工程保存。[绘制逻辑](../blender_raw/viewer_background.py) · [窗口测试](../tests/viewer_background_ui.py)

测试包对应提交 [e9ee18b](https://github.com/shawnyhu/RAW-Photo-Editor/commit/e9ee18b2f2f501c63408b27200ce243505b9ce95)。Windows 本地用 beta.2 创建工程，再用 beta.3 重开，核对四种已存测光模式、原生曝光输入上的两帧动画以及两个既有自定义效果。公开 CI 在 Apple Silicon 的 Blender 5.3.0 窗口检查了九张卡片的实际控件、曲线编辑器和查看器三档背景；Windows x64 安装同一份 ZIP 完成后台回归。安装包 SHA-256 为 `47f288cd7b94da275f651117dc8cf43df20570eb2f75f1a6af2a9bb3636d2460`。[验证记录](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/45930095218)

## 2026-11-27 · Spektrafilm Lite 用户预设和查看器网格（1.0.2-beta.4）

Lite 现在从当前节点保存预设。之前的外部文件导入操作也会写入上游 Developer 的部分设置，新入口只读写胶片参数。保存的内容涵盖胶片、相纸、工艺、颗粒、扩散、扫描，以及既有节点从旧预设继承的校准系数。套用前先验证整份设置，更新后合并请求一次预览。节点的播放状态、折叠状态、原片及上游设置由目标工程管理。[参数与校准](../blender_raw/film_user_settings.py) · [参数边界回归](../tests/spektrafilm_user_settings.py)

预设在当前系统用户的 Blender 配置目录下，每个预设一个 JSON 文件。路径独立于 Blender 版本和扩展安装目录，重命名保留文件 ID，写入时用临时文件原子替换。备份和换机路径见[用户指南](workflow.md)。Windows 5.3.0 离线安装同一份 ZIP 后，在两个独立进程的新工程间保存、重命名、应用和删除预设，并验证目标 Live Preview 开关的两种状态。窗口测试在第二张卡片选中时，点开第一张的 Presets 并套用，通过两张不同的颗粒量校验实际操作对象。[跨进程回归](../tests/spektrafilm_user_preset_flow.py) · [卡片点击回归](../tests/spektrafilm_user_presets_ui.py) · [持久化与写入冲突](../tests/film_user_library.py)

Grid 只在创建照片工作区查看器时设置默认值。Windows 5.3.0 窗口验证了新工作区关闭网格，用户手动打开后重新进入工作区、保存并重开工程均能保留。[查看器回归](../tests/viewer_background_ui.py)

公开测试包对应提交 [7f3555e](https://github.com/shawnyhu/RAW-Photo-Editor/commit/7f3555e3ebd63dfb1aacb1acd267daad5018fc2d)。Apple Silicon 和 Windows x64 用 Blender 5.3.0 安装同一个 ZIP，通过了两次独立启动之间的预设保存与调用。另在 Windows 将同一个系统账户指向两个全新的插件安装配置，使用真实的用户预设路径，第二套配置仍可读取第一套保存的胶片参数。之后的 Blender 大版本需在对应版本发布时再次验证扩展兼容性。安装包 SHA-256 为 `d7704cb93d17570b729f85c927fdf5bf5effa76b28d6f0b6252d3ea654eec55f`。[跨平台验证记录](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/45947138524)

## 2026-11-27 · Lite 完整内置预设与材料扩充（1.0.2-beta.5）

四份用户保存的 FUJI Pro 400H、FUJI Provia100f、KODAK Ektar 100、KODAK Portra 800 JSON 原样内置，按字节与原件核对。应用时恢复完整配方，保留目标 Live Preview；同名个人副本继续独立保存、重命名和删除。[资源](https://github.com/shawnyhu/RAW-Photo-Editor/tree/bf0247d69bb8091bfcf9fce490e9222b609e1ed2/blender_raw/assets/film_presets) · [预设库](../blender_raw/film_user_library.py) · [跨进程验收](../tests/spektrafilm_user_preset_flow.py)

材料选择器由 20 款胶片、8 款印片扩至 56/12。新增 32 款胶片与四款 Fujifilm Eterna-CP 印片来自固定版本 Negs；Kodak Vision2 50D、100T、500T 和 UltraMax 800 来自 The Dyeworks 2.2.3。仅追加原库缺少且来源、许可和校准完整的数据，保留原索引。新增材料的光谱、特性曲线与印片滤镜编译到两端原生库；选胶片时同步其 DIR、光晕与颗粒参数。新增反转片选中后采用 Negative only，Print only 的独立选择保持。四款 Dyeworks 与四款新印片的 16 对 TH-KG3 滤镜由开源参考程序求解。UltraMax 800 沿用同系列 400 的光谱模型并使用自身特性曲线，来源还含其他继承参数；模型限制及逐款归属见[材料变更记录](../blender_raw/vendor/spektrafilm/CHANGELOG.txt)和归档内 JSON。运行无需安装 OFX。

**最后一次构建修正。** 四款 Dyeworks 初次构建使用了通用负片 DIR 分组；最终数据改用各自来源的同层及 R/G/B 层间分组。`additional-stock-data.tar.gz` 的 Git blob 为 `5961ab97724b62834330d8b487c2e4495323d3fb`，SHA-256 为 `4815ffee01ae69502cb61fd1b275d86f9c7c0f11335f15d70bad8fa41006613e`。Windows 在现成 LLVM-MinGW/Vulkan 工具链中重建，结果与此前修正产物逐字节相等；原生 copy、core 和多 tile/full-frame 像素对照通过。DLL SHA-256 为 `8902e69a95170eebe1a6c2147f297758bc2ad2ff3222bafea02ed73305fc42e9`。

Apple Silicon 取自[最终构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/45952613175)，构建提交 `b9bf4d6`。归档摘要与 CI 一致，arm64、严格签名及 56/12 型号检查通过；从 Mach-O 符号地址读取四款真实 DIR 的全部分组，与修正数据一致。dylib SHA-256 为 `19a700d2c9e3a47fa07fd3de22e09083fc15e30a8496a69aa08ab16ae87b7d30`。两端构建输入已核对一致，着色器和原有共享浮点表保持原内容。

**最终候选安装包的 Windows 验收。** Blender 5.3.0、NVIDIA GeForce RTX 4090，在新用户配置中离线安装 ZIP，通过以下项目：

- 使用既有 beta.4 的同机基准逐像素比较原有 20×8 配对，160 组完全一致，原索引和选择顺序一致。基准 SHA-256 为 `907f851318095ba838039faa2ebe63c12302b7093db66c05d309ff4559721f97`，未重新录制或覆盖。全部 512 组新增配对输出有限且灰阶非平坦。[配对测试](../tests/spektrafilm_stock_pixels.py)
- 36 款新增胶片校准、四款 Dyeworks 全部 DIR 分组、负片/反转片/印片及生产颗粒实际 GPU 输出通过；36 款逐一编辑并保存重开，完整配方和印片选择保持。[新增校准](../tests/spektrafilm_added_calibration.py)
- 既有 Portra→Velvia 实际像素、完整校准继承、复制与保存重开通过。[原有校准](../tests/spektrafilm_calibration.py)
- 四份内置预设的完整参数恢复、Live Preview 开/关保持、已有同名个人副本管理、跨进程个人预设通过；真实窗口点击确认非活动卡片能正确应用预设。原生离线安装、依赖、Scene 与 EXR 导出像素通过。

源码打包检查现覆盖允许目录中的未忽略、未跟踪文件，显式要求附带新增数据、两个生成脚本、grain 表、patch、配对滤镜、四份预设以及五份来源许可/归属文件。安装包逐文件与工作副本及源码包核对。[分发检查](../tools/verify_distribution.py)

安装包 SHA-256：`178331fa74af838e1eda53d1c8f8896cd957a8ac97afe7f7295472aaee5e309d`。本地日志在 `dist/beta5-final-validation/`，原生构建证据在 `dist/stock-rebuild/`。测试包对应提交 `bf0247d`，已发布为 [v1.0.2-beta.5 预发布版](https://github.com/shawnyhu/RAW-Photo-Editor/releases/tag/v1.0.2-beta.5)。Mac CI 本次仅提供构建证据；随后依据[Mac Codex 交接 prompt](spektrafilm-beta5-mac-handoff.md)在用户实机完成的结果见下条记录。

## 2026-11-27 · Apple M1 实际 Metal 验收回传（1.0.2-beta.5）

用户回传 Mac Codex 的实机验收摘要：macOS 26.7.3、Apple M1 七核 GPU、Metal 4、Blender 5.3.0。使用用户启动的桌面会话，在独立 Blender 配置中离线安装最终包，全程无需 OFX，报告的 17 项验收阶段全部 PASS。安装包及 arm64 dylib 摘要与本地和 GitHub 已发布文件一致，dylib 严格签名检查通过。

- 在该 M1 上用 beta.4 的 `record` 生成基准，再用最终 beta.5 `compare`：原有 160/160 配对逐像素完全一致，胶片与印片索引一致；512/512 新增配对全部实际渲染，输出有限且灰阶非平坦。Mac 基准 SHA-256 为 `7c46106d07774f78d4dc4817e288d6227692c866cc1682900bde08a921ca3759`，按报告以只读方式保留。
- 四款 Dyeworks 全部 DIR 分组、Portra→Velvia、负片/反转片/印片/颗粒渲染通过。36 款新增胶片保存重开后保留印片选择与编辑参数。
- 四份完整预设恢复全部参数并保留目标 Live Preview；同名个人副本可独立重命名、删除。真实窗口菜单包含四份预设；第二张卡片活动时，对第一张卡片的预设点击只修改第一张。原生 EXR 导出像素通过。

首次受限进程无法访问 Metal 的失败日志已由 Mac 端保留；最终通过结果来自用户启动的桌面会话。两张窗口截图内容相同，不能充当前后视觉变化对照；点击行为的证据为真实窗口事件及节点数值断言。

本条依据用户回传报告摘要记录。当前 Windows 会话未能读取用户 ChatGPT Library 中的原始验收归档，尚未独立复核该归档的日志、基准与截图；上述 Mac 结果不计作 Windows 端重跑或 CI 结果。当前验收覆盖 Windows RTX 4090/Vulkan 与该 Apple M1/Metal 两套环境。保留已验收安装包和原生库字节及原标签，在原预发布页补充 Mac 报告，不重新构建安装包。

## 2026-11-27 · Film 推荐设置、黑白材料与品牌菜单（1.0.2-beta.6）

用户希望选择 Film 后直接得到配套起点，并把 Presets 留作个人创作效果。新增的选择逻辑按全部 64 款胶片的来源数据载入推荐 Print 或反转直扫、显影/DIR 校准、颗粒和光晕参数，清除上一种胶片的隐藏覆盖；扩散与扫描器回到通用中性值。颗粒、光晕、扩散、扫描器初始关闭。用户可启用效果并保存个人预设。推荐值是来源支持的起点，不能保证每张照片的主观最佳观感。

`film_node.apply_stock_defaults` 仅在新建、显式选择或 Restore Film Defaults 时执行，完整个人预设导入使用回调抑制；打开旧文件不触发推荐重置。目标卡片的 Live Preview 和上游 RAW 调整保持。四份系统内置效果预设已移除，用户自行保存的同名副本及旧节点参数保留。Lite 的 DIR 控件和专用重置入口已隐藏/移除，旧 RNA 字段仍用于持久化既有作品。

`film_stock_ui.py` 为 Film/Print 提供按品牌分列的弹出菜单、可读型号、类别和当前勾选。菜单操作显式携带节点树及节点名，不依赖当前活动卡片。Print 只列出受支持的配对，Full Film Sim 在 Python 与原生桥均拒绝混用彩色/银盐材料；Print only 接收已有底片输入。

新增 Double-X 5222、Tri-X Reversal 7266、HP5 Plus、FP4 Plus、Delta 3200、T-Max 100、Acros II、Tri-X 400 / D-76，以及 Kodak 2302 和 Ilford MGRC Deluxe grade 2。数据均随包离线分发。后两种实验数据的来源说明、许可证和测量/拟合限制保留。单通道感光与银盐密度通过现有三槽布局表示，DIR 不引入跨染料耦合，黑白颗粒只使用一个通道。所有四个拟合层都参与颗粒；第四层使用来源提供的最细粒子尺度。源模型的拟合组件不等于实测物理乳剂层。

开发中发现 Negs 的黑白 JSON 缓存曲线与其 norm-CDF 参数模型存在差异。按上游加载过程重建参考显影时间的曲线和全部拟合层，再生成颗粒校准。彩色资料、旧索引和旧计算路径保持原值。详细来源及实验限制见 vendor/spektrafilm/NOTICE.md、CHANGELOG.txt 和 additional-stock-data.tar.gz。

先在已验收 beta.5 的独立配置录制 RTX 4090 上 672 组彩色配方及 60 个旧节点，基准 SHA-256 为 `1525a58ef77a52c67a09d7946e7c0da9a691ee8610ceeaf23c6a5fe16d2cdfc8`，未覆盖 beta.4 的 160 组基准。首轮新原生库与这 672 组像素完全一致，60 个节点保存值不变；这是开发阶段结果。最终包的验收结果将在构建完成后追加。Mac beta.5 的通过结果不自动延伸到本版；本版需依据 [Mac 验收交接](spektrafilm-beta6-mac-handoff.md)重测。

**最终控件与交付验收。** 恢复 RGB to Raw（3 个方法）、Film Format（8 个画幅）和 Film Push / Pull Stops（−2..2）。前两项放在 Film 上方，Push/Pull 放在 Print 之后。原隐藏 JSON 作为控件初值，RNA 显式编辑覆盖它；未编辑的旧 JSON 精度和缺省字段保持，个人预设和 `.sfpreset` 导入会清除目标上遗留的 RNA 覆盖。默认选择为 Hanatos 2026、Standard 35、0 stops。相关实现为 `film_processing.py`、`film_node.py` 和 `film_user_settings.py`，实际像素和持久化覆盖在 `tests/spektrafilm_processing.py`。

菜单按五列排列，品牌使用亮色大写、类别灰色；原生标签样式实现明暗，不改用户主题。两种窗口尺寸实测品牌/类别/型号文字亮度峰值约 230/153/229。恢复按钮采用左侧 Film Defaults 标签、右侧与参数输入区等宽的图标按钮；Film 菜单稍缩行距，保证 1200×850 下全部 64 项可见。

Windows 最终安装包 SHA-256 为 `f78629f4be4f0630856470d55feaf3e819e803e8ae204c65c5c9430a7ba60c8f`。在 Blender 5.3.0、RTX 4090 的全新配置离线安装后通过：beta.4 原有 160 组逐像素一致；64 款推荐、15 条黑白路径、24 组黑白颗粒实际渲染；三个恢复控件有真实像素变化；44 款新增材料校准及保存重开；完整个人预设、旧导入与 Live Preview；原生 Scene / EXR 像素导出；1200×850、1600×1000 两尺寸真实菜单选择、恢复图标及非活动卡片预设点击。

本版最终原生库和渲染配方还通过全部 672 组 beta.5 彩色配方及 168 组彩色颗粒/光晕逐像素一致检查，60 个旧节点的 recipe/snapshot 不变。最后的显示调整与该已渲染安装包逐文件比较，差异仅在 `film_node._draw_stocks`、`film_stock_ui._draw_picker` 两个显示函数；原生库、数据和其余 Python AST 一致。交付 ZIP 重跑上述 160 组、黑白与控件测试。证据分开保存在 `dist/beta6-validation/final3/` 和 `delivery3/`，未用重录基准规避差异。168 组 Windows 基准 SHA-256 为 `029b65ef083f50dbc5d65eff19bcc006513693efeb05483c1b934c2b46f56979`。

独立 Windows 完整重建与现有产物逐字一致，DLL SHA-256 为 `3a655f7e89d1688090c527eac743729ce8315b7df4356818f709ed9e6c8ba90f`；Vulkan 全幅/分块对照 max_abs、rms 和接缝误差均为 0。永久源模型测试通过 1450 个原彩色数组、10 个黑白材料及独立 RMS 反算。

Apple Silicon 最终 [CI 构建 45967123111](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/45967123111) 在 macOS 26.7.2 完成 arm64 编译、严格代码签名、64/14 原生校准与 Metal 3.0 离线编译。dylib SHA-256 为 `be004f5491f3562af62bf1705c1b5f2cce73ef90e8158fb4379ede613156344f`，同组 Metal 内核为 `cc8f3ad6b2f36a862b1dae61f8a2ccbe04c1921a43dc181ffb1f2626f6c3227b`。数据包、模型 patch、推荐 JSON 摘要与 Windows 完全相同。早期 CI 分别遇到 Python 3.15 与固定 Colour 依赖不兼容、旧 macOS SDK 缺少计时 API，改为 Python 3.13 和 beta.5 已使用的 macOS 26 SDK 后通过。**本版实际 Metal GPU 像素尚待用户 Mac 按交接 prompt 验收**，本条不把编译成功计作实际 Metal 渲染通过。

## 2026-11-27 · 自动适配输入的 Auto Level（1.0.2-beta.7）

用户需要把全图分布两端拉到黑白，并能在输入 histogram 上微调。最终交互使用持续 Auto 开关：复制卡片到其他照片时，原生图按各自输入重新计算。手动拖动黑白点会关闭 Auto 并保留另一端；重新开启恢复动态计算。卡片显示输入/输出两张直方图，Edit Histogram 打开可直接拖动的编辑器，Done/Enter 接受、Esc 取消、Undo 撤销。设置保存到项目。

`levels_node.py` 使用 Blender 5.3 原生全图 Levels 统计、Math 与 Mix 节点。RGB 先去预乘，共用全图黑白点，按 `(RGB-black)/(white-black)` 映射并钳制0–1，再恢复 Alpha。统计排除 alpha<=1e-6；全透明和所有有效RGB值相同的输入自动旁路。Auto 的输入来自当前效果栈，前序处理参与统计，后序不参与；预览与全尺寸导出各自计算，手动值固定。复制隔离、重置和保存保活均接入现有原生卡片机制。

早期 CPU 验证通过后，GPU 验证发现固定 float-max 透明像素哨兵失效。改用输入自身的全局上下界替换透明像素，再统计有效范围，避免 GPU 半精度中间纹理溢出。统计前先屏蔽不可见 RGB，避免隐藏RGB除以极小Alpha溢出。此问题说明 CPU FULL 通过不能替代实际 GPU AUTO Viewer。

`levels_math.py` 对全图逐块计算真实端点，仅限制直方图显示样本为约一百万值。`levels_ui.py` 用当前输入绘制线性工作色域直方图，纵轴平方根压缩以显示稀疏尾部；自动处理不依赖这些显示样本。原生重合成和Image更新使不可复用输入的scope失效，抓取期间屏蔽自身通知；空闲窗口不轮询全图。删除照片、Undo/Redo、文件重载会清理失效引用。`film_preview._signature` 新增只跟踪输入的可选分支，原胶片默认路径保持。`film_bake._capture` 新增可选输出色域，默认仍为Linear Rec.709；Auto使用当前工作色域。直达图像采样仅允许同色域float PREMUL RGBA，其他路径实际合成，包含Alpha输出转灰度、STRAIGHT EXR和sRGB PNG。

Windows Blender 5.3.0、RTX 4090 的独立配置离线安装通过：全图端点（含显示抽样外像素）、HDR/负值/透明和半透明、恒定输入；CPU与GPU FULL实际EXR；上游曝光动态重算、后序隔离；跨照片复制适配及私有节点组；手动值、模式和保存重开；ACEScg/Rec709、PREMUL/STRAIGHT EXR与sRGB PNG的scope等于实际输入。真实窗口通过原生卡片按钮打开编辑器，拖黑白点、Auto切换、非活动目标绑定、取消和Undo。GPU AUTO Viewer三次实际输入对照的最大绝对误差分别为0.00069088、0.00128770、0.00069088，全部有限且在2e-3容差内；原位修改输入后直方图更新，静止后不再抓取。

最终安装包SHA-256为 `49a793d90e637a47c43db890b360c37b19fae7eee43cf7f57fb01486d05d023f`。日志和截图保存在 `dist/beta7-validation/`，源码包含三个Auto Level永久测试；CI新增安装版CPU与工作色域检查。胶片原生二进制、材料数据和推荐配方未改动，本次未重跑全部胶片配对矩阵。Mac实际Metal验收仍待执行，不能把Windows通过或源码跨平台算作Mac通过；具体操作见 [beta.7 Mac交接](auto-level-beta7-mac-handoff.md)。

## 2026-11-27 · Auto Level 负值抬灰修复（1.0.2-beta.8）

用户提供同一画面的前后截图：启用beta.7后黑位升到约0.26显示亮度，卡片报告black=-0.055117、white=0.95018。旧公式把线性黑0映射为0.0548266，经过sRGB显示后形成明显灰雾。此前测试证明了渲染和无界min/max公式相符，却遗漏了“自动色阶不能把可见黑位抬灰”这条产品约束。

查阅 [Adobe当前Auto校正文档](https://helpx.adobe.com/photoshop/desktop/adjust-color/color-corrections/apply-auto-tone-auto-contrast-and-auto-color.html)和 [GIMP Levels](https://docs.gimp.org/3.0/en/gimp-tool-levels.html)。Adobe区分共同通道的Auto Contrast和可能改变色偏的逐通道Auto Tone，并提供百分比尾部剪裁；GIMP提供输入端点及线性/感知处理选择。本实现继续使用共同RGB范围、线性工作色域和0%尾部剪裁。针对本编辑器的显示对比用途，新增明确约束：自动黑白点都钳制在0–1，负RGB不抬黑，超白RGB不压白；有效区间内斜率至少为1。剪裁仍可能合并范围外的细节，此约束不等于所有显示变换下的感知对比承诺。未实现Photoshop的百分位剪裁或自动白平衡。

`levels_math.auto_points` 与原生图使用相同端点规则。`levels_ui` 的标记、Auto关闭转手动、输出histogram同步采用边界后的值；自动横轴固定0–1并把超界值计到边缘，手动端点可扩展范围。`levels_node.upgrade_tree` 给旧图的两个统计输出原位插入边界节点，保存graph_version=2；加载、导入、Undo/Redo和启用时升级。树、接口、节点UID、手动RNA和动画保留，后台旧工程首次渲染前完成迁移。

回归新增独立黑白位约束、超界尾部幅度变化不影响可见中间调、手动负黑点仍可显式抬黑。`tests/fixtures/auto_level_beta7.blend` 由实际已发布beta.7安装版生成，仅包含合成EXR与两个卡片；原版实测0→0.054826587，升级后首次CPU/GPU渲染为0，手动范围和动画保持，重复升级不重复加节点。

本地同名RAW以截图可见Portra800/Vision2383、Grain和CameraDiffusion设置近似重建，明确未取得用户完整配方。输入min=-0.05561984、max=0.77368838；旧公式0→0.06706775，746,890个暗部像素均值从0.00120329抬至0.06851871。新原生输出0保持0，暗部均值0.00155526，实际CPU导出与独立参考逐像素相同(max_abs=0)，Alpha不变。原片和衍生图仅留本地dist/auto-level-photo，公共包只含无照片的可复现测试脚本。

最终ZIP SHA-256为 `bee15089aee7cf15d954daddab6eefa0f263cab039bed1d2e3ef05c23f473048`。Windows Blender5.3.0、RTX4090独立配置离线安装后，CPU完整Auto Level、色域、菜单与导出检查、GPU FULL黑白位及旧图迁移均通过。真实GPU AUTO Viewer负尾部测例max_abs=0.00062776，黑色实际像素严格为0；直方图标记、输入刷新、拖动、切换Auto、取消和Undo均通过。Mac实际Metal需按 [beta.8交接](auto-level-beta8-mac-handoff.md)实测；本次没有改变胶片二进制、材料数据或推荐配方。

## 2026-11-27 · Apple Silicon 黑白胶片、全部配对与 1.1.0

在 macOS 26.6.2、Apple M1 Ultra（48 核 GPU）和 Blender 5.3.0 上分别离线安装公开 beta.5、beta.6 与从 beta.8 标签构建的 1.1.0。按 [beta.6 同机验收步骤](spektrafilm-beta6-mac-handoff.md) 在 beta.5 录制并锁定基准。beta.6 和 1.1.0 的 672 组彩色配对、168 组颗粒和光晕输出与基准逐像素相等，60 个旧节点的配方和设置保留。64 套推荐设置、15 条黑白路径和 24 组黑白颗粒均通过实际 Metal 渲染。胶片 dylib SHA-256 为 `be004f5491f3562af62bf1705c1b5f2cce73ef90e8158fb4379ede613156344f`。

另对 1.1.0 的 64 × 14 个 Film/Print 组合逐项检查。686 个支持的组合完成渲染，210 个未校准组合被拒绝，Tri-X 7266 的反转直扫单独通过。八种画幅开启颗粒与光晕后输出可区分。关闭 Live Preview 时，HP5 印片和 Tri-X 反转直扫的原生 32 位 EXR 与参考结果逐像素相等。

Retina 窗口上，Blender 提供的逻辑窗口宽度与事件坐标使用的帧缓冲像素不同。修正 stock picker 窗口测试的两处右侧菜单项定位后，1200 × 850 与 1600 × 1000 的实际 Film、Print、恢复推荐和非活动卡片断言均通过。产品代码沿用 beta.8，版本升为 1.1.0。beta.4 的 160 组可选独立基准未纳入本次验收。

1.1.0 的最终安装包 SHA-256 为 `d0b65683d632123a92f855f991407c94ff665a984f0c184956846d1be874eee4`。同一份 ZIP 通过 Windows x64 上的离线安装、导出和功能回归，也在本机 M1 Ultra 上重新通过上述配对、黑白像素、EXR 和两个尺寸的窗口点击。Windows 本次使用 GitHub 托管机器。[双平台安装及 Windows 作业记录](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/46028491381)

后续版本由 Windows 与 Mac 两台本地机器上的 Codex 验收同一份安装包。双方记录相同 SHA-256 且测试通过，即可结束验收并按发布请求上传该包。推送和拉取请求的自动托管测试已关闭。[版本交接步骤](development.md#版本与交接)

## 2026-11-28 · Spektrafilm Lite 换片时保留效果开关与模式（1.1.1）

此前从 Film 菜单选片会关闭已启用的效果，并把颗粒模型和柔光滤镜重设为默认值。`film_node.py` 现在仅在选片时跳过这些控件，包括旧配方中的印片柔光开关和滤镜。显影、相纸、颗粒面积、光晕强度、柔光强度及扫描仪内部校正参数继续取新胶片的推荐值。Film Defaults 仍可恢复完整配方。

在 macOS 的 Blender 5.3.0 临时配置中离线安装修改后的 ZIP。`tests/spektrafilm_stock_defaults.py` 验证了 64 款胶片切换、完整重置及工程保存重开。通过菜单切换至 Kodak Verita 200D 后，Metal 渲染与在该片默认参数上手动开启 Production 颗粒和 Black Pro-Mist 的参考图逐像素一致。个人预设、胶片校准、处理参数和菜单目标回归均通过。本次验证平台为 Apple Silicon。

macOS 26.6.2 arm64、Blender 5.3.0 已从 1.1.1 安装包复验以上 64 款胶片和 Metal 像素，并通过 15 条黑白路径及 24 组黑白颗粒渲染。安装包 SHA-256 为 `3690cca8ecee03bae2b8f7a75e4809309d052947843782fbf12de7996b49f038`。

## 2026-12-20 · Raw Developer 常显测光菜单（1.1.2）

此前勾选 As Shot 时，Raw Developer 会隐藏 Meter，用户容易误以为自动曝光已被移除。[spot_meter.py](../blender_raw/spot_meter.py) 将 Meter 放在单独一行，勾选 As Shot 时仅禁用这一行。手动补偿始终可用，取消勾选后仍从 Spot 开始。未连接照片时，测光区域沿用父级的禁用状态。显影算法和工程中的测光数据均未改动。

安装包 SHA-256 为 `d6eb2b2aa53b7371198e11c3758ce19b090f47b8b76f6f79e5a5917b005225fd`。与 1.1.1 发布包逐文件对比，186 个文件中仅版本清单和 `spot_meter.py` 有变化。在 Linux x64 上用 Blender 5.3.0 的 Python 模块对源码及安装包解压内容分别运行 [控件回归](../tests/developer_meter_controls.py)、[测光计算](../tests/auto_exposure.py)和[源图绑定](../tests/native_source_binding.py)，均通过。控件回归记录传给布局的属性和启用状态，覆盖重新勾选、无源节点、复制、关键帧及保存重开。该检查不覆盖 Windows 和 Apple Silicon 的实际安装或窗口绘制。

[GitHub Actions 双平台验收](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/50576257544)在 Apple Silicon 和 Windows x64 上分别使用 Blender 5.3.0 校验上述 SHA-256，并在独立配置中离线安装。两端均通过 Developer 控件、自动曝光、原生安装与 EXR 输出、批量 JPEG 导出和裁切透视测试。Apple Silicon 另从已启用的 1.1.1 升级到 1.1.2，重启进程后核对启用状态、版本清单和测光模块，再次通过控件测试。测试使用托管机器，未访问用户的本机配置。

## 1.2.0-beta.1 · Retouch 与自研节点菜单（基于 4effe36）

此前 Auto Level 混在 Blender 原生调整项中。按用户要求，**Add Scene Effect** 主菜单末尾现在依次为 **Custom Compositor**、**Auto Level**、**Retouch**。自研节点都放在主菜单，**Adjust** 与 Blender 原生 **Color → Adjust** 保持一致。[菜单测试](../tests/adjust_effect_cards.py) 同时检查照片工作区、普通 Scene 和当前 Blender 的九项原生节点顺序。Auto Level 的类型、图和已有设置保持原样。

[Retouch](../blender_raw/retouch_node.py) 使用原生合成节点。三个强度默认都是 0，零值旁路。按色相、饱和度和去预乘后的亮度选择皮肤，可连接 Mask 缩小范围，用 Skin Mask 查看结果。两个高斯半径随输入长边缩放，按遮罩和 Alpha 加权，磨皮在高反差边缘减弱，均匀肤色保留每个像素的亮度，美白在高光处减弱。颜色相近的木材、服装也可能入选，彩色光下的肤色可能漏选。在 [native_effects.py](../blender_raw/native_effects.py) 中接入独立复制和重置，[compositor.py](../blender_raw/compositor.py) 和 [crop_node.py](../blender_raw/crop_node.py) 沿用保存和尺寸处理。

Linux x64、Blender 5.3.0 源码测试通过菜单、窗口 Settings、[Retouch EXR](../tests/retouch.py)、Auto Level 像素、黑白位与旧图迁移、色域、源图绑定。真实窗口打开主菜单、Adjust 子菜单并在示例人像上输入三项强度，检查预览和重置。测试图中均匀肤色的 Rec.709 亮度最大绝对变化小于 1e-6，Mask 为零时输出与输入一致。批量复制脚本通过了自身断言，但 Linux 缺少 Spektrafilm 原生后端，初始化报错，未验收胶片。

交付 ZIP 的 SHA-256 为 `1e5ef157335ba542719b23148ad1f42f9874a9bef4de5569920b18b14a16a97a`。扩展管理器按清单拒绝在 Linux 安装此包。另在全新配置中安装了仅替换平台清单和 Linux rawpy 0.28.0、pyexiv2 2.16.1 wheel 的临时副本，其余文件逐字节相同。该副本通过安装 smoke、菜单、Retouch CPU 和 OpenGL FULL、三项 Auto Level、带裁切的 RAW 后台导出及批量 JPEG 测试。OpenGL 使用 Mesa llvmpipe 软件渲染。交付 ZIP 尚待 Windows x64 和 Apple Silicon 实机安装及硬件 GPU 验收。

## 1.2.0-beta.2 · 离线皮肤识别与分频修图（基于 4effe36）

beta.1 的暖色选区可能误选木材和衣服，也无法单独保护五官。新建 Retouch 默认选择 **Face & Body**，可切换 **Face Only**。旧项目保留 **Color Range**，第一次编辑时复用原接口升级内部图。识别没有结果时，自动模式不会退回暖色选区。

[portrait_faces.py](../blender_raw/portrait_faces.py) 双尺度运行 YuNet，按双眼方向对齐局部人脸，用 MediaPipe 478 个关键点保护眉、眼、嘴唇和鼻孔，并沿下眼睑生成独立眼下区域。[portrait_mask.py](../blender_raw/portrait_mask.py) 用 MediaPipe Selfie Multiclass 分割面部和身体皮肤，对远处人脸再次局部推理，按亮度引导细化边缘。检测工作图长边最多 2048 像素。结果为与输入同尺寸的 Non-Color EXR，R 为面部皮肤，G 为面部与身体皮肤，B 为眼下区域。检测不生成身份特征。模型及其重建、许可见 [NOTICE](../blender_raw/vendor/portrait/NOTICE.md)，运行库见[第三方说明](../blender_raw/vendor/THIRD_PARTY.md)。发行检查会核对三个模型和两个运行库 wheel 的 SHA-256。

[film_preview.py](../blender_raw/film_preview.py) 和 [worker.py](../blender_raw/worker.py) 在后台读取上游合成快照，能直接定位已解码的 RAW 时使用其 EXR 和曝光补偿。照片变化时先解除旧遮罩，控件与手工 Mask 不参与识别缓存键。[adjustments.py](../blender_raw/adjustments.py) 粘贴时移除原图缓存。[film_bake.py](../blender_raw/film_bake.py) 在导出阶段按依赖顺序重新计算遮罩，不改变普通 JPEG 编码方式。下游 Auto Level 直方图会等上游遮罩就绪。

[retouch_node.py](../blender_raw/retouch_node.py) 按人脸中位高度设置三个邻域尺度，以皮肤选区和 Alpha 加权，分离细节、局部起伏与大范围明暗。保留原始高频亮度，独立调节纹理、细纹和斑点修复。用局部明暗与色度残差减小异常样本对参考肤色的影响。在眼下用附近皮肤估计阴影与偏色，美白时限制高光增益，色调选项在 Rec.709 中保持亮度。**Natural Retouch** 是可修改的起点，添加节点时各修复强度仍为零。设计时参考了 [darktable 分频修图](https://docs.darktable.org/usermanual/5.8/en/module-reference/processing-modules/retouch/)、[Retouch4me Heal](https://retouch4.me/heal)、[Skin Tone](https://retouch4.me/skintone)、[Evoto](https://www.evoto.ai/features/portrait-retouching) 和 [PortraitPro](https://www.anthropics.com/portraitpro/) 公开的功能说明。

本地验证使用 Linux x64 与 Blender 5.3.0。交付 ZIP 的 SHA-256 为 `ddee24a38be33466797796f91c7c32e2d4017368e1d6fe994298dfa5ebadb3a1`。在全新配置安装了只调整平台和三个 Linux wheel 的临时副本，其余扩展文件逐字节相同。安装、[控件与实际像素](../tests/retouch.py)、[自动识别和眼下恢复](../tests/retouch_ai.py)、[真实后台预览与缓存](../tests/retouch_preview.py)、菜单、三项 Auto Level、裁切与批量导出均通过。用 beta.1 安装副本保存后再打开，原强度、Mask 与外部连线保留，切自动模式可升级。Retouch 像素测试还通过了虚拟显示下的 OpenGL FULL 软件合成。抽查五张公开照片，定位 11 张脸，包含七人合照。另验证了长边超过检测上限的 3072 × 3072 输入遮罩对齐。

上述样本无法代表总体准确率。局部修复依赖明暗和颜色差异，无法可靠区分痣、雀斑、妆容与临时瑕疵。侧脸、遮挡、极端光线和人脸尺寸悬殊的合照需要检查选区。未进行商业修图软件盲测，交付包尚待 Windows x64 与 Apple Silicon 实机安装和硬件 GPU 验收。

## 1.2.0-beta.3 · Retouch 预览状态（基于 beta.2）

此前 Retouch 把排队和运算都显示为 Detecting skin，且只有节点内的文字。[film_preview.py](../blender_raw/film_preview.py) 现在从当前节点自己的待处理队列和运行任务读取阶段。新任务排队优先于正在取消的旧任务。启用自动识别时，排队黄、识别中蓝、完成绿、错误红。识别结束后由 [retouch_node.py](../blender_raw/retouch_node.py) 汇总人脸数量或空选区。等待 RAW、未连接输入、静音或 Color Range 使用灰色。状态反映后台识别，复用遮罩的滑块调整不会触发新任务。

[compositor.py](../blender_raw/compositor.py) 统一提供节点上方、Settings 底部及右键 Preview Status 的状态数据。[node_status.py](../blender_raw/node_status.py) 使用现有颜色、缩放和避让规则。读取状态不启动任务，不加载图像像素。移除了原先独立的信息行，防止重复。

Linux x64、Blender 5.3.0 全新配置，使用只更换平台及三个 Linux wheel 的安装副本验证。交付安装包 SHA-256 为 `18e6bb00b43bd1454a2ed79985771bb5d6fab1b1a21a69f6992c0fb116542638`。[真实后台任务](../tests/retouch_preview.py) 验证了排队、运行、完成、无皮肤、取消、模拟失败与恢复。[窗口测试](../tests/retouch_status_ui.py) 在虚拟显示和 OpenGL 软件合成下验证状态文字、色条位置与颜色，报错使用模拟故障。另通过 Settings、安装、Retouch 像素和识别测试。Raw Developer → Retouch → Spektrafilm Lite / OFX 在预览和导出传递的输入像素与单独 Retouch 输出一致。Linux 测试截取了胶片引擎入口，未执行胶片算法。交付包尚待 Windows x64 和 Apple Silicon 实机验收。

## 1.2.0-beta.4 · 多人遮罩与 Natural Retouch 校准

用户实拍反馈旧预设会抹掉过多面部细节，通常只敢将磨皮与瑕疵设为约 10%。[一键预设](../blender_raw/retouch_node.py)现为磨皮 8%、保留纹理 98%、瑕疵 10%、细纹 4%、匀肤色 8%、美白 0%、自动模式黑眼圈 10%。未改变滑杆映射和旧工程参数。新节点所有修图力度仍从 0 开始。

[人脸模块](../blender_raw/portrait_faces.py)在识别 EXR 的 `retouch:people` 字段保存从左到右的归一化脸框与面部轮廓。[分割](../blender_raw/portrait_mask.py)对合影复用逐脸分割的高置信身体皮肤，限于下巴附近补充 Face & Body 选区。11 张实拍合影、1 张拼接双人照与单人夹具的前后对照中，原人脸数量、脸部与眼下通道保持一致。针对 6 张合影的漏选抽检中，40 处下颌及颈部区域平均覆盖率大于 0.5 的数量由 27 处提高到 40 处。49 处衣领、头发附近的对照区域仍有 1 处边缘误选。这是特定诊断点，无法推断一般人群的准确率。

[交互](../blender_raw/retouch_editor.py)和[绘制](../blender_raw/retouch_draw.py)复用输入图像纹理，自动显示人脸缩略图，支持分人强度、限定轮廓、全图补选、擦除与恢复。松开画笔只更新临时会话，按 Apply 提交。黑白和叠色检查会考虑亮暗保护，显示的是外部 Mask 限制之前的选区。编辑器按 sRGB 显示输入图像，正式调色在 Blender 结果视图确认。

[遮罩运算](../blender_raw/retouch_mask.py)按归一化照片坐标保存笔迹，以脸框重叠匹配不同预览尺寸中的同一张脸。匹配失败时跳过定向笔迹。身体皮肤共用一个开关，全图笔迹独立。改变上游构图后需复查位置。遮挡、极小侧脸和复杂光线仍可能漏检。[遮罩缓存](../blender_raw/retouch_maps.py)独立于原始识别图。[后台预览](../blender_raw/film_preview.py)更新识别缓存版本，下游节点签名包含手工笔迹，改笔迹不触发重新识别。[导出](../blender_raw/film_bake.py)按实际分辨率重放。[图库粘贴](../blender_raw/adjustments.py)舍弃源图笔迹与人脸选择。

30 张公开 NASA 与美国海军样片按文件校验无重复。17 张检出单人，11 张检出多人，另外 2 张头盔样片未检出脸。使用同张照片的 beta.3 识别图分别渲染旧 Natural、只开磨皮和瑕疵 10%（保留纹理 85%）、新 Natural 的参数。28 张可测照片的面部中频亮度对比相对输入的中位数依次为 88.94%、97.53%、97.45%，高频为 97.21%、98.54%、98.82%。面部平均绝对亮度变化的中位数为 0.1025、0.0144、0.0146 EV。[复测脚本](../tests/retouch_calibration.py)读取 32 位线性 EXR，取脸部与综合遮罩均至少 0.95 的像素，以对数亮度的 3×3 和 11×11 均值之差的均方根衡量中频对比。公开样片主要是 JPEG，亮度对比受噪点、照片尺寸等影响，无法直接等同于毛孔保留或主观自然度。

另用 beta.4 的实际按钮复跑了同一组样片，新 Natural 的中频对比中位数仍约 97.45%。首轮连续测试对第 29 张 nasa_portrait.jpg 的旧预设触发一次遮罩外线性 RGB 绝对误差 1e-5 的断言，当次未记录数值。校准脚本改为每次分配不同测试照片 ID 并记录误差。保持原阈值，两次复测该照片均通过，包括与前后照片按相同顺序运行，旧预设为 2.59e-6，新预设为 5.66e-7。未确定偶发误差原因。两张无确认人脸的照片只测了遮罩外的像素。

Linux x64、Blender 5.3.0 的全新配置安装了只调整平台和三个 Linux wheel 的测试副本。交付安装包 SHA-256 为 `530ef9eaedf9a167485882a56696b5f7b899e0afefb593ca2b729cef3d1297c7`。安装、菜单、原有修图和后台状态、人脸数据、[遮罩运算](../tests/retouch_mask_math.py)、[实际预览和导出](../tests/retouch_mask.py)、工程重开与跨图粘贴测试通过。[窗口测试](../tests/retouch_mask_ui.py)在双人夹具和真实七人合影中检查缩略图、选人、缩放、遮罩显示、涂抹、撤销、重做、应用、取消与重置。另在 Spektrafilm Lite 与 OFX 后端入口截取带手工擦除的实际输入，预览和导出与独立 Retouch 输出绝对差最大为 1.27e-7。没有运行平台专属胶片算法，Windows x64、Apple Silicon 与硬件 GPU 仍需实机验证。

## 2026-12-24 · Sony α7 V 压缩 HQ RAW（1.1.2-beta.1，基于 4effe36）

ILCE-7M5 的 14 位样片在 rawpy 0.28.0 / LibRaw 0.22.2 的 `open_file` 阶段即报 `LibRawFileUnsupportedError`，导入缩略图和显影都受影响。ExifTool 13.71 读取到 Sony MakerNote 0x202e 为 `5 0`，即 Compressed (HQ) RAW。[普通压缩和 HQ 的 Quality 定义](https://github.com/exiftool/exiftool/blob/e326221318b6a720bc2009e9594a32975968f3da/lib/Image/ExifTool/Sony.pm#L1652-L1661)不同，两者的 RAW SubIFD 压缩码都可以是 32766。IFD0 的 JPEG 仅用于浏览。

沿用 `vendor/nikon_he` 中的 LibRaw 70513b5。旧版只导出了 Nikon HE 解码入口和矩阵查询。`bridge.cpp` 增加 `br_arw6_read`，检查实际解码器为 `sony_arw6_load_raw()`，保留 Nikon ABI。`build_macos.py` 应用上游两项输入检查，见[重建说明](../blender_raw/vendor/nikon_he/README.md)。`raw_backend.py` 在 rawpy 不支持 ARW 时才调用新入口，使用 16 位线性相机 RGB、机身白平衡和处理前的裁切信息。原始 7040 × 4688，LibRaw 可见区域 7028 × 4688，按 (12, 8) 起点裁到 7008 × 4672。缺少预览时可用传感器生成缩略图。缺少传感器数据时显影失败。原片和衍生图均不入库。

Linux x64 上使用 Blender 5.3.0 的独立配置离线安装临时测试包。该包额外使用 Linux 版同版本的两个 Python 依赖、同源编译的桥接库及其加载路径。通过 `native_install_smoke.py`、`raw_highlights.py`、`import_preview.py`、`sony_frame.py`、`camera_batch.py` 和 `native_worker_export.py`。实图预览和显影为 1600 × 1067、3504 × 2336、5256 × 3504 和 7008 × 4672。完整 JPEG 保留拍摄信息，另测 16 位灰度 PNG。全尺寸 EXR 加 0.75 EV 与参考采样最大绝对差为 0，16 位 TIFF 减 0.5 EV 为 1.71e-5。另在临时脚本中检查机身、自动、自定、吸管白平衡、等效矩阵 DCP 和修改方向标签的副本。`tests/sony_frame.py -- RAW_DIRECTORY --installed` 覆盖相机裁切、缩略图损坏和 RAW 数据缺失。

Windows x64 DLL 在 Wine 10 下读取中文路径，半尺寸与全尺寸 RGB16 的像素哈希和通道总和都与 Linux 桥接库一致。Apple Silicon dylib 已检查 arm64 架构、导出符号及临时签名页哈希。双平台安装包 SHA-256 为 `949681765e2a5038b25a0a8fdfdd5a570e13e439d29723faf72cf4ae7bfcd06b`。原生 Windows、Apple Silicon 的同包验收仍待进行。实拍仅覆盖这一张全画幅 HQ，尚未用普通 ARW6、APS-C 模式或其他机型的实拍复验。未发布正式版。

## 1.2.1 · Retouch、Sony ARW6 与测光菜单合并

以公开 1.1.2 的 bbcddd4 为基线，保留 As Shot 下禁用但可见的 Meter 菜单。根据原始四轮改动记录恢复 Retouch 至 beta.4，包括多人编辑、预览状态、手绘遮罩和 Natural Retouch 参数。三份 ONNX 与两份 ONNX Runtime wheel 的 SHA-256 均与原记录一致。恢复的 beta.4 ZIP 大小与记录相同，未取得原始归档进行逐文件比对，重建包的 SHA-256 不同。Git 将 ONNX 视为二进制文件，避免检出时改写模型。

[合成 ARW6 测试](../tests/sony_arw6_synthetic.py)在内存构造不带 JPEG 的小型小波编码样本，检查原生入口、白平衡、旋转裁切、预览、全尺寸显影与缩略图。[发行检查](../tools/verify_distribution.py)同时校验人像模型、运行库、许可文件以及源码和安装包的一致性。原始照片和衍生图没有加入仓库或测试包。

在 Linux x64 的 Blender 5.3.0 新配置中离线安装测试副本，使用同版本的三个 Linux wheel、同源桥接库及其加载路径。通过安装、测光、自动曝光、高光、原生菜单、裁切、批量导出、合成 ARW6、Retouch 人像与无脸输入、预览缓存、多人选区、手绘编辑、粘贴、重开、校准和导出测试。Xvfb 软件 OpenGL 窗口验证了预览状态、选脸、缩放、涂抹、撤销、重做、取消、应用及重置。

在上述 Linux 安装副本上，α7 V 的 14 位 Compressed (HQ) 原片通过浏览、损坏预览回退、缺失 RAW 拒绝显影、四档显影、批量 JPEG 及 PNG 导出。7008 × 4672 全尺寸隔离导出对比参考图，增加 0.75 EV 的 EXR 采样最大绝对误差为 0，降低 0.5 EV 的 16 位 TIFF 为 1.71e-5。在原片上应用 Natural Retouch 后，独立导出的同尺寸 EXR 像素均为有限值，与未应用修图的版本相比，按行列间隔 3 像素采样有 206216 个通道值的变化超过 0.0001。真实 ARW6 目前仅验证了这一个机型和录制模式。

[Blender 5.3.0 双平台验收](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51518671770)使用单个 SHA-256 为 `ae19b80d6d16157b15868aaf46ae0b4a321ffb76047a7aab366fa25b427dfe28` 的安装包。Windows x64 和 Apple Silicon 均在独立配置中校验哈希并离线安装，通过原生扩展、测光、曝光、裁切、批量导出、菜单、合成 ARW6、人像识别、Retouch、后台预览、逐脸选区、笔画运算和工程重开测试。验证分支从 5947476 的安装文件和 Blender ZIP 元数据还原了与本地构建逐字节一致的安装包。两台托管机器的测试未使用用户照片。

## 1.3.0-beta.1 · 移除 Spektrafilm OFX，保留离线 Lite

1.2.1 的 Spektrafilm Lite 使用随包的 Metal 和 Vulkan 引擎。原来的第二个胶片节点还需另外安装兼容的官方插件。此版删除了该节点、参数描述、外部预设与 LUT 操作、路径设置、进程路径传递、独立宿主、相关源码及专用 CI。保留 Lite 的原有节点 ID、胶片与相纸、个人预设、原生二进制和 GPU 源码。[film_backend.py](../blender_raw/film_backend.py) 只接受 Lite，拒绝把其他引擎的旧配方按 Lite 解释。Retouch 继续使用独立的离线人像流程。

旧工程直接加载未注册的节点可能输出透明黑。[node_recovery.py](../blender_raw/node_recovery.py) 在加载或启用时检查可编辑本地合成组。如有未识别的活动节点，短暂注册不可添加的空 Node 来确定其实际类型，在 finally 中撤销注册后仅静音旧 OFX 实例。它保留旧配方和接线，不改动其他扩展的缺失节点。[旧工程测试](../tests/retired_film.py) 检查识别、旁路、重开及像素。[旧工程指南](workflow.md#opening-projects-with-spektrafilm-ofx) 说明外部链接组和回退方法。旧插件的色彩效果不能自动复现。

[第三方声明](../blender_raw/vendor/THIRD_PARTY.md) 和 [Lite 说明](../blender_raw/vendor/spektrafilm/NOTICE.md) 区分了 GPL 程序和 CC BY-SA 数据，保留来源、原始许可与修改记录。补充了 MediaPipe 轮廓改动署名和 LibRaw 补丁的日期说明。LibRaw 补丁在固定版本源码上通过 git apply --check。Exiv2 0.28.9 和 Brotli 1.2.0 源码下载哈希匹配构建脚本。[发行检查](../tools/verify_distribution.py) 检查声明、构建输入、模型、着色器和两套平台绑定的源码，并拒绝旧 OFX 文件。更新第三方材料仍需人工复核授权和再分发条件。

Blender 5.3.0 Linux x64 在新配置以及 1.2.1 测试配置上安装了临时平台副本，使用 Linux wheel 和同源 RAW 桥接库。通过菜单、窗口面板、透明度、双节点、保存重开、预览缓存、旧图恢复、批量导出、合成 Sony ARW6 与 Retouch 预览及遮罩测试。升级目录无旧宿主或模块。1.2.1 生成的改名卡片、嵌套节点和缺失内部组工程均能旁路渲染，回存后用 1.2.1 读回原参数。Wine 读取 Windows DLL 的 140 个参数描述符、64 款胶片与 14 款相纸，临时适配到 Blender 测试，验证了默认值、切换和跨进程个人预设。Linux 节点图测试使用模拟胶片渲染，未进行原生 Metal 或 Vulkan 像素验收。正式发布前仍需按双平台流程验证。候选安装包 SHA-256 为 `ef5c82da2f6350fd180ba2299f9401b05afea6197b77092d7d978c364fd07ecf`。

## 1.3.0-beta.2 · 2026-12-24 · 双平台实渲染与后台任务稳定性

使用同一份安装包 `2744af8aab88ef8e8fba82e30ca8618a55c2abcd5477dffae13c91b38517ab3e` 在 Blender 5.3 干净配置上通过 [Windows Vulkan](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51583098150) 和 [Mac Metal](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51582877715) 各 16 项验证。包括原生重复帧、合成 DNG 的批量胶片 EXR、快照预览、原生合成栈、RGB 转 RAW、推拉冲洗、颗粒和光晕、Retouch、合成 ARW6 及旧项目旁路。Windows 使用软件 Vulkan，Mac 使用托管 Apple Silicon 环境。[详细报告](render-audit.md)记录了失败的驱动组合、实验分支和测量边界。

[raw_backend.py](../blender_raw/raw_backend.py) 改用两个向量化最大值运算，实拍 7008×4672 的高光恢复阶段均值从 1.254 秒降到 0.228 秒。Linux 测试副本上对照了全图、1600 预览及完整 Natural Retouch 导出，像素摘要均与 beta.1 一致。全尺寸美肤的子进程峰值仍约 7.6 GiB。[film_backend.py](../blender_raw/film_backend.py) 和 [spektrafilm_engine.py](../blender_raw/spektrafilm_engine.py) 将原生尺寸校验移到读取前，及时释放输入并分块检查无效输出。透明度及 RGB/RGBA 回归通过。

删除 Film 缓存后曾留下空输出和“就绪”提示。[film_preview.py](../blender_raw/film_preview.py) 恢复输入并仅在实时模式重新排队。取消时子进程可能来不及运行清理代码。[film_bake.py](../blender_raw/film_bake.py)、[jobs.py](../blender_raw/jobs.py) 和 [worker.py](../blender_raw/worker.py) 改由父进程回收快照、目标卷临时目录及部分写入的 EXR。已解码的原图和变体在失败时也释放干净缓冲。真实中止、覆盖与重名保护、失败注入和 32 项混合批次均通过。测试脚本改为图库增删后重新获取 RNA 引用。

原生引擎复用在独立实验中显著降低了重复初始化开销。Metal 的旧标量 EV 路径出现像素差异，当前保留每帧创建与销毁的实现，不改随附的原生二进制。尚未测量消费级实体显卡、显存压力和长时间交互。测试驱动与原片均不进入发行包。

## 1.3.0-beta.3 · 2026-12-24 · 胶片批量渲染、实拍内存与失败恢复

早期实验在 Metal 复用渲染器并缩小尺寸时出现约 0.016 的最大像素偏差。[photo_bridge.mm](../blender_raw/vendor/spektrafilm/photo_bridge.mm) 保留旧单帧接口，并为后台串行导出增加作用域受限的批次接口。[worker.py](../blender_raw/worker.py) 和 [spektrafilm_engine.py](../blender_raw/spektrafilm_engine.py) 在尺寸、原生配方与帧号一致时复用同一个引擎，失败、无胶片照片和批次结束时释放。每帧完成同步回读后，[共享补丁](../blender_raw/vendor/spektrafilm/frame-resources.patch) 调用上游 Metal 和 Vulkan 的临时资源回收入口。两端在首次实际渲染时创建管线，节点菜单检查设备和资源，编译错误会在渲染时报告。

Windows 使用 LLVM-MinGW UCRT 20261117、Clang 23.1.6 和 Vulkan 1.4.341.0 头文件重编。干净提取源码、打补丁、生成数据表并重编后 DLL 逐字节一致。沿用现有着色器及光谱与色域表。[第三方修改记录](../blender_raw/vendor/spektrafilm/NOTICE.md) 补充两端探测和内存释放改动。[发行检查](../tools/verify_distribution.py) 增加补丁、入口名和两张浮点表的校验，成功拦截配有旧 Metal 库的测试包。导出入口名检查仅作初筛，仍需通过实际加载和渲染验证。

[retouch_node.py](../blender_raw/retouch_node.py) 仅在后台合成且满足接线、单用户、无动画等条件时，临时旁路零美白分支，离开作用域恢复接线。[raw_backend.py](../blender_raw/raw_backend.py) 对自动和取样白平衡复用相同取样范围的预览基图。实拍 Sony ARW6 的四轮 Natural Retouch 全尺寸导出和六组预览对照中，新旧像素摘要逐组相同。美肤导出进程平均峰值从 7777 降至 7013 MiB。Linux 测试副本新装、从 beta.2 升级后各通过 18 项回归。详见[测量条件和局限](render-audit.md)。

[图库](../blender_raw/gallery.py) 提供 Select Failed Exports。[后台任务](../blender_raw/jobs.py) 按当前项目的明确失败记录保存 UID，排除元数据警告、取消时未完成项和其他工程。用户可撤销选择并自行检查目标文件名和覆盖设置。测试覆盖同名照片、筛选、撤销、删除、打开同源工程和手动重试，另验证解码器超时后仍能回收其他后台任务。

macOS 15 的 SDK 首次编译失败，原生 GPU 诊断在运行时检查了系统版本，但编译器仍需识别 macOS 26 新增的 queryTimestampFrequency。[extension.patch](../blender_raw/vendor/spektrafilm/extension.patch) 增加 SDK 版本判断，早期版本沿用上游的计时回退。已在 [Intel Mac 上用 Xcode 构建 arm64 Metal 库](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51613145090)，通过签名和架构校验，着色器与两张色彩表未变。DLL 的 SHA-256 为 `1477a7a53ee9d725ec6821291963f223520e650306345d00d7430c1c6f879d66`，dylib 为 `06e4e26faac8a3a74072554300daf8858aa39a851dbade95a9ba917af24e9aba`。

[实际渲染验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51614466321)从 d4fed76 还原与本地构建相同的 `c7b3fe14a958cf2f3045a9d7539616caa45f72b9810fa24b0e842ab3dd112b58` 安装包，在 Blender 5.3.0、Windows Server 2025 x64 软件 Vulkan 和 macOS 26.7.3 arm64 Metal 上通过原生胶片验证。两端分别检查尺寸切换、不同输入、黑白、反转、颗粒、光晕、错误恢复以及后台 DNG 经 Lite 到 EXR 的完整路径。15 组原生对照相对各自的旧版没有像素差异。未实测用户的消费级独显，也未在托管机使用私人照片。

同包的 Windows 和 Mac 各通过 5 项胶片专项及 17 项综合测试。因托管机排队超时，[Mac 综合回归](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51617187273/job/159543936173)改用 macOS 15.8.3 的 Apple Silicon 机器，成功后取消了仍在排队的 macOS 26 重试。验收以[详细报告](render-audit.md)中的四个独立任务和相同 SHA-256 为准。未发布此测试版本。

## 1.3.0-beta.4 · 2026-12-24 · 智能测光、胶片交互、低内存和恢复

[Smart Exposure](../blender_raw/smart_exposure.py) 解决暗背景与大面积亮墙同框时传统模式过度提亮的问题。从线性显影结果分块读取，按面积平均到最长边 1024 的分析图，最多分 96 区。单点抽样会随细条纹相位改变，硬百分位会在亮区面积跨过阈值时跳变，故对亮度排名区间取平均。高光保护按最亮通道和实际可用提亮上限计算。低照度、明亮低反差画面和逆光人物分开处理。沿用已有 YuNet 和人脸网格模型，按有效面积平滑调整群体影响力，不保存人脸几何，不增加网络请求或模型依赖。

[交互测光](../blender_raw/smart_preview.py) 串行异步运行。写入前确认节点、输入与当前模式，损坏的输入或删除私有组不会阻断任务定时器。失败时清零旧自动偏移，保留手动补偿。SMART 使用新枚举值 8，旧选项编号与默认 As Shot 不变。导出按全尺寸重新测光，仅更新 Meter Offset。原始 DNG 的 Global、Center-Weighted、Smart 读数依次为 +1.78、+1.76、+0.54 EV，对应成片任一通道饱和占比为 19.79%、19.53%、1.45%。详见[实拍审查](render-audit.md#实拍测光)。

[Lite 交互预览](../blender_raw/film_preview.py) 使用独立短时 Blender 子进程。稳定输入可复用抓取，连续编辑最多使用 640 像素长边草稿，停止约 350 ms 后排入原预览尺寸渲染。保存、撤销及停用时撤回草稿。单独的原生预览接口允许同一帧与尺寸下更新配方，批量导出仍要求配方匹配。上游变动、重新抓取、黑白切换和损坏输入的测试见 [film_interactive.py](../tests/film_interactive.py)。[Mac 原生构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51619432795)校验了 arm64 架构和签名。dylib 和 DLL 的 SHA-256 分别是 `219a75209c678aadc475874f7db051d0fa5ba6f569e5cac5ea5f27fbe82d8821` 和 `94705c56339ec6eb557de235f757e7b9a8089a85ca9240c8c408baf73d9998f6`。原生源码、变更说明与入口声明随包保留。

[低内存选项](../blender_raw/export_memory.py) 限制导出线程，检查独立 Reader 和渲染层依赖后省略无用三维渲染。7008×4672 Natural Retouch 实测平均峰值 RSS 减少 851.5 MiB，耗时增加约 5.2 秒，四次完整 RGB32 像素摘要相同。此项默认关闭。

[恢复快照](../blender_raw/export_recovery.py) 由用户逐批开启，使用 Blender 用户数据目录、系统文件锁、版本检查、链接输入签名和逐次追加的日志。显式恢复只补缺失项，已有目标受保护。写出全部失败时也保留快照。主动启用 File Output 的自定义图须先停用这些额外输出或使用普通导出，防止恢复时绕开主文件的覆盖保护。工程副本可能含私人素材，完成或丢弃时清理。Linux 测试副本通过 23 项回归，另用实拍 DNG 中断低内存导出、修改当前曝光并恢复，全部 RGB16 像素与常规 Smart 导出相同。

[同包验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51622300142)使用验证提交 b033d25，安装包 SHA-256 为 `b42e19ed6690eb3fc9062ec010c61ed0b1def21f250597e4fdbd583a07a1d9b5`。Windows Server 2025 x64 软件 Vulkan 和 macOS 26.7.3 Apple Silicon Metal 在 Blender 5.3.0 分别通过 6 项胶片专项。两端各自与旧库 15 次对照、高清预览与独立单帧 6 次对照的最大差均为 0。冷启动成本仍高，Mac 首次草稿用时 5.94 秒，复用后为 0.26 秒。Windows 另通过 22 项综合测试，详见[渲染与稳定性审查](render-audit.md#综合回归)。此测试版本未发布。

Mac 的 22 项综合任务在 macOS 15、26 和默认镜像上连同重试均未获分配机器，GitHub 报告 arm64 托管机容量不足。已通过的 6 项 Mac 原生渲染与该队列分开记录。仍须使用相同 SHA-256 补测 Mac 综合路径，具体项目见[验证脚本](https://github.com/shawnyhu/RAW-Photo-Editor/blob/b033d25/run_cases.py)。

## 1.3.0 · 2026-12-24 · macOS 的临时路径和重启恢复

[补跑 beta.4 的 Mac 综合任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51622300142/job/159591533724)后，22 项中有 20 项通过。Smart Exposure 结果与重启续导出现差异。首个 1.3.0 候选包仅更改了清单版本，独立的 [Mac 任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51632890204/job/159596534105)复现了同样的两个问题。该候选包未发布。

显影 EXR 使用解析后的绝对路径，macOS 的临时目录常通过 `/var` 指向 `/private/var`。如果 Blender 从另一种路径写法保存快照，会生成带多级 `..` 的相对路径。操作系统先跟随符号链接，测光模块找不到原有缓存，自动偏移回落到 0 EV。合成色卡预期 −1.08581 EV 加 0.35 EV 手动补偿，实际导出仅应用了 0.35 EV。Linux 模拟相同目录结构也出现相同像素差异。[导出快照](../blender_raw/jobs.py)和 [Lite 预览快照](../blender_raw/film_preview.py)现在先解析父目录，[测光](../blender_raw/metering.py)先折叠 Blender 路径里的相对分量。[回归测试](../tests/smart_exposure.py)显式创建目录别名，检查快照和全尺寸 EXR 的逐像素结果，保留原来的误差阈值。

[恢复测试](../tests/export_resume.py)此前覆写测试原件再用 `os.utime` 恢复纳秒时间戳。部分系统无法精确往返，导致启动新进程后原件校验失败。现在先重命名保存原文件，放入替代文件并验证拒绝恢复，再原样放回并检查签名完全一致。生产代码仍使用原有的变更检查。

修复后同一安装包的 SHA-256 为 `bd6742965f5ec9287d24662ecb8090962c32574035de0944dd08f5dc41e7d630`。在 Blender 5.3.0 上，[Windows 综合](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51633775996/job/159599406823)和[胶片专项](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51633775996/job/159599406773)分别通过 22 和 6 项。[Mac Apple Silicon](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/51634726941/job/159602632516)在 macOS 26.7.3 使用 Metal 通过同样的 28 项。macOS 15 的备用任务因机器容量不足未启动。Windows 使用 Mesa llvmpipe。两平台各自的 15 组原生渲染和 6 次高清预览对照最大差均为 0。Linux 干净测试副本通过 23 项及临时路径别名条件下的实拍 DNG 中断恢复对照。详见[正式版核验记录](render-audit.md)。

发布包含对应源码、两份 ZIP 和各自的 SHA-256 文件。安装包在同包验收后保持原样。Windows 构建补丁按 LF 检出，以匹配上游源码。升级前应在原来的版本上完成未结束的恢复任务。旧 OFX 工程仍应保留原版备份。

## 2026-12-25 · 1.4.0-beta.1 · 混合导入、Transform 与卡片内五点色阶

这次开发解决三个使用问题。已经显影的照片需要和 RAW 共用工作区。常用的曝光、转向和翻转操作要能在卡片上直接完成。色阶调整要能从直方图看出移动幅度，且自动模式必须保持原有的亮度关系。

### 图库与工作区

- [raster.py](../blender_raw/raster.py) 与 [raw_backend.py](../blender_raw/raw_backend.py) 按原片格式选择输入路径。JPEG、PNG、TIFF、BMP、WebP 沿用 Reader → Developer。处理方向、透明度、色彩和白平衡时无需运行 RAW 解码器。嵌入的 RGB 或灰度 ICC 使用现有 Little CMS，未添加二进制依赖。混合粘贴时由目的原片决定可用设置。[naming.py](../blender_raw/naming.py) 在允许覆盖时也保护图库里的原片。
- [spot_meter.py](../blender_raw/spot_meter.py) 把三档手动补偿快捷按钮与数值框放在同一列。[crop_geometry.py](../blender_raw/crop_geometry.py) 和 [crop_node.py](../blender_raw/crop_node.py) 保留原节点类型，界面使用 Transform，提供两种 90° 旋转和两个翻转方向。方向校正后的坐标同时用于裁切、透视参考和导出。
- [native_effects.py](../blender_raw/native_effects.py) 在照片工作区并排显示 Add Scene Effect 和 Compositor。插件七个入口按处理顺序排列，System Effects 收纳 Blender 的分类，Adjust 仍与原生 Color → Adjust 对齐。局部非资产节点组通过 Custom Compositor 使用。已有组和用户的真实资产库保持原状，未分类的真实资产仍可能形成系统分类。

### Auto Level

[levels_ui.py](../blender_raw/levels_ui.py) 用一张原生预览显示半透明 RGB 分布，重叠处为中性灰白。顶部的输出位置固定在 0%、25%、50%、75%、100%。五条连线的下端跟随输入手柄。拖动时复用直方图底图，按住 Shift 可微调，Esc 恢复按下前的模式及数值。原生数值框横向排布，标签在上。临时手柄只在按下到松开之间接收拖动事件。所有图形由插件绘制，没有引入外部界面素材。

[levels_node.py](../blender_raw/levels_node.py) 的 Auto 继续对可见像素求全图共享的黑白端点，三个中间点严格等距。关闭 Auto 时冻结当前预览，带 Auto 复制到其他照片时重新测量。只有手动改变中间点才使用分段映射。对已有端点关键帧的旧节点，非等距手动分支使用 Blender 原生驱动。脚本若在建好分支后直接替换整套 Action，需再次同步节点才会检测到新动画。

### 核验与边界

- Linux Blender 5.3.0 的隔离测试包使用相同的插件代码和针对 Linux 的测试依赖。扩展管理器首装、原生菜单、Transform 编辑、五杆拖动、数值输入、撤销及 Esc 取消均在窗口中验证。[色阶像素测试](../tests/auto_level.py) 抽查每条斜线在三个高度的位置、RGB 叠加颜色、透明度、保存和重开。旧工程动画另做两帧 EXR 对比。
- 与 1.3.0 对照，Auto 及关闭后的等距手动映射匹配全部 38,908 个 RGBA 分量。手动非等距映射另与独立分段插值参考对比。真实混合批次含 DNG、Sony HQ ARW、JPEG 和 PNG。DNG 的 Smart Exposure 输出与原基准一致，JPEG 旋转和 PNG 镜像的浮点结果逐像素一致。测试照片未放入分发包。
- 本轮 GPU 合成测试使用 Linux OpenGL 软件实现。Windows x64、Apple Silicon 和硬件 GPU 还需用同一份双平台 ZIP 验收。本版本尚未发布。

## 2026-12-26 · 1.4.0-beta.2 · 加快 JPEG 导入和首次打开

用户反馈导入 JPEG 后读取慢。分别测量了建立照片场景、等待缩略图、首次打开到解码就绪及缓存切换。主要开销出现在重复解码、为每张缩略图重启 Python、全图浮点转换和重复排队。

- [文件选择器](../blender_raw/import_preview.py) 与[图库](../blender_raw/catalog.py) 对链接的标准图片共用 320 像素缓存，保留 RAW 的旧行为。键包括路径、大小及修改时间，旧 256 像素缓存和打包原片单独处理。[调度器](../blender_raw/jobs.py) 在图库中优先提交可见照片，每批最多 12 张，完成一张即可显示。保留一个工作进程位置给交互预览。错误文件单独报告，删除批内照片时重新排队其余工作。
- [输入处理](../blender_raw/raster.py) 在需要缩小时，先保留整数 RGB，再按条带转换至线性光。每条带包含三角滤波所需的相邻行，保留原图坐标。白平衡和胶片测光仍在原图采样。独立解码进程对大幅 ICC 输入最多同时处理三条带，分别建立 Little CMS 变换。1600 像素代理使用低压缩级别的无损浮点 EXR，完整导出不经过代理。
- [合成器](../blender_raw/compositor.py) 在每次刷新时构建一次 Developer 实例索引。仅在文件路径、像素和配置键一致且未打包时直接复用 Reader 图像。已测试上游曝光调整、跨照片来源、嵌套组、重复实例和预览禁用状态。
- 验证使用 Linux Blender 5.3.0 的独立安装配置和 Linux 测试依赖。12 张合成 JPEG 交替使用 4000×3000 和 6000×4000 两种图案，每轮使用新的插件缓存。三轮中位数为图库缩略图 6.61 → 2.53 秒，工作进程启动数 12 → 1。每种尺寸每轮打开两张，计至默认 Proxy 的 Reader 和 Developer 都就绪，1200 万像素 1.80 → 1.01 秒，2400 万像素 2.52 → 1.47 秒。以上不含 Viewer 绘制，系统磁盘页缓存未清空。另在实际窗口中核对两张照片切换两轮的 Viewer 像素。文件选择器完成同批缩略图后再导入，图库没有启动新的缩略图解码进程。
- 7 组新旧解码对照包含全尺寸、代理、半尺寸、嵌入 ICC、自动和取样白平衡，浮点 RGB、测光和白平衡元数据一致。新增[图库队列测试](../tests/gallery_thumbnail_batch.py)与[开发器刷新测试](../tests/developer_refresh.py)。可在安装扩展的空白配置下用[计时脚本](../tests/jpeg_preview_benchmark.py)复测同一组 JPEG。Windows x64 和 Apple Silicon 尚未使用双平台包实测，当前为未发布测试版。

## 2026-12-26 · 1.4.0-beta.3 · 一键补齐当前照片的六个节点

用户希望在照片效果列表上方增加一个入口，按给定顺序补齐六个节点，并保留已有调整。

- [照片效果菜单](../blender_raw/native_effects.py) 的 **Add Photo Workflow** 位于 **Raw Reader** 上方。菜单和批量操作共用同一顺序，即 Raw Reader → Raw Developer → Retouch → Transform → Spektrafilm Lite → Auto Level。命令只处理当前照片场景的顶层效果，按组的类型标记匹配。保留重命名、禁用、已有重复项、原生属性和选中项。同类项按原有顺序相邻排列。其余效果保留相对顺序，排在六类之后。不会自动添加 Custom Compositor 或改写它的内部节点。
- 新增卡片沿用逐一添加时的默认设置。新建 Developer 跟随已有 Reader 的来源。缺少 Spektrafilm Lite 时先检查后端，无法加载则不更改照片。补齐和移动共用一个撤销步骤。模拟移动中断时，发现 Blender 5.3 移除父组后，内部节点组的用户计数仍可为 1。失败路径通过实际引用检查，仅清理本次新增且已无引用的组，再恢复原顺序和选中项。
- [菜单测试](../tests/adjust_effect_cards.py) 与[工作流测试](../tests/photo_workflow.py) 覆盖空栈、缺项、仅排序、重名、重复点击、禁用、已有重复项、跨照片来源、错误回滚及保存重开。已将工作流测试加入 Windows 和 macOS 的安装包检查。Linux Blender 5.3.0 使用独立配置安装带本地测试依赖的扩展，实际窗口点击以及单步撤销和重做通过。另通过 Developer 刷新、混合格式导入导出、原生场景管线、Transform 和 Auto Level 回归。
- 使用 Linux 的 Spektrafilm 测试构建和软件 Vulkan 运行 `--real-film`。将 144×96 合成 JPEG 的手动曝光设为 −0.5 EV，逐一添加与一键补齐导出的 32 位浮点 EXR 共 55,296 个 RGBA 分量完全相同。Windows x64 和 Apple Silicon 尚未使用双平台 ZIP 实测。本测试版未发布。

## 2026-12-26 · 1.4.0-beta.4 · JPEG 性能、胶片颗粒、直方图与预览稳定性

用户反馈大图仍慢、部分富士胶片打开 Production 变色、Auto Level 停在读取提示，并提交两份 Apple Silicon 上 Blender 5.3.1 的崩溃报告。本次为未发布测试版。

### JPEG

- [解码器](../blender_raw/raster.py) 保留整数码值到使用时再转换。后台按带重叠边缘的图像条带并行处理。大幅嵌 ICC 的 8 位 RGB 图像在重复颜色多时，按 24 位原码精确复用色彩变换。颜色过多则回到逐像素转换。全尺寸开发按行写入 32 位浮点 EXR，保留 EXIF 方向、测光和白平衡处理。见[后端](../blender_raw/raw_backend.py)和[像素测试](../tests/raster_pixels.py)。
- Linux Blender 5.3.0，同机合成 JPEG，beta.3 与本版交替三轮的中位数。2400 万像素到长边 1600 的代理 EXR，普通 sRGB 2.664 → 1.878 秒，内嵌 RGB ICC 5.435 → 1.929 秒。1200 万像素默认 Reader 和 Developer 的 Blender CPU 合成及质量 95 的 JPEG 导出，普通图 8.107 → 5.305 秒，内嵌 ICC 8.121 → 3.930 秒。两种导出的 RGB 哈希一致。计时不含进程启动、工程快照和界面显示，也没有计入其他四个效果。可用[计时脚本](../tests/jpeg_preview_benchmark.py)复测。
- 2400 万像素代理进程的峰值内存分别从 243 和 255 MiB 上升到 270 和 325 MiB，完整开发时测得的峰值分别从 371 和 372 MiB 降至 183 和 245 MiB。收益受颜色分布、CPU 和磁盘缓存影响。

### Film Simulation

- 64 款胶片中 23 款彩色资料的分层密度排列为曝光、通道、乳剂层。旧着色器按曝光、乳剂层、通道读取，分层插值与最大密度的通道错配，造成有方向的偏色。涉及富士 18 款、柯达 3 款、爱克发和柯尼卡各 1 款。[轴顺序检查](../blender_raw/vendor/spektrafilm/grain_layout.py) 对两种可能的层和分别与实测曲线比较，无法区分时停止构建。Metal 与 Vulkan 使用相同的逐胶片判断，粒径按修正后的层顺序重新标定。构建、上游许可和补丁见[说明](../blender_raw/vendor/spektrafilm/NOTICE.md)。
- Linux 软件 Vulkan 实际渲染 64 款 × 两个版本 × 颗粒开关。输入为 5 组灰阶和 3 组彩色块，取各色块内部的线性 RGB 均值，记录开关之间最大通道差。23 款的差值中位数从 0.470171 降至 0.000116，最大值从 0.959675 降至 0.003422。Eterna 250 的 18% 灰在关闭颗粒时为 (0.17617, 0.17837, 0.17896)，旧版开启后为 (0.63640, 0.09558, −0.01319)，修正后为 (0.17627, 0.17845, 0.17893)。全部关闭颗粒的均值和其余 41 款的 Production 均值与旧版一致。上述色块测试不覆盖所有照片、分辨率和显影设置。见[布局、粒径和实际渲染测试](../tests/film_grain_layout.py)。
- [节点](../blender_raw/film_node.py) 的预览、预设与导出统一用 Production。Preview 简化分层模型，Grain Synthesis 对单个颗粒做采样，在当前默认采样量下实测有较强的彩色噪声，选择 Production 兼顾分层细节和色彩稳定性。节点显示为 Film Simulation，Camera Diffusion 简称 Diffusion。Scanner 不再参与渲染和新预设。保留原节点类型、旧属性路径与预设目录供旧工程加载。原先使用 Scanner 或其他颗粒模式的成片可能变化。暂停的预览需开启 Live Preview 更新，已保存的手动粒径保持原值。

### Auto Level

- 重开工程会移除旧计时器，慢速上游和临时读取错误也可能使采样请求失效。[界面](../blender_raw/levels_ui.py) 使用持久计时器，等待上游并自动重试。稳定时停止重复采样，移除刷新按钮。六节点 JPG 实际窗口中，等待 Film 完成后读取一次，没有额外渲染。验证了重开、慢输入、模拟 I/O 失败、色域、负值、透明像素和撤销。
- [手柄逻辑](../blender_raw/levels_ui.py) 在移动中间调时保持阴影在黑点至中间调、高光在中间调至白点之间各自的相对位置。单独调整阴影或高光不会带动其他点。Auto 仍只确定黑白端点并使用线性映射。见[数值测试](../tests/auto_level.py)和[窗口拖动、输入与重开](../tests/auto_level_ui.py)。

### 两份崩溃报告的证据和处理

- 20:29:57 的合成线程在 `image_acquire_ibuf` 访问无效地址 0x28。调用栈经过 ImageOperation 和场景合成。替换或释放正在使用的图像是一种可能的触发条件，无法定位到具体图片或节点。[预览保护](../blender_raw/preview_guard.py) 配合[任务队列](../blender_raw/jobs.py)和[预览调度](../blender_raw/film_preview.py)在合成或渲染期间推迟重新绑定和回收。空闲后按会话标识和引用计数复核，撤销、重做和读档之前清理待回收记录。
- 20:33:20 的主线程从 Python 计时器进入 `wm_save_as_mainfile_exec`，在 `ZstdWriteWrap::close` 等待压缩任务时收到 SIGSEGV。该路径与旧胶片及 Retouch 后台预览保存整个工程副本的逻辑吻合。报告没有保留最初非法访问的指令，无法确认 Zstd 或某个 Python 函数为根因。后台预览现只用 `bpy.data.libraries.write` 写入当前照片场景及其依赖，不压缩，不调用全工程另存。显式导出保留工程副本并禁用该临时副本的压缩。用户手动保存设置不变。
- Linux Blender 5.3.0 独立安装配置使用 Linux 测试依赖和软件 Vulkan。已通过[预览保护与场景隔离](../tests/preview_guard.py)、[优先级与延后绑定](../tests/preview_scheduling.py)、[后台快照、主线程绑定与完整导出](../tests/native_scene_pipeline.py)、[交互缓存](../tests/film_interactive.py)以及预览暂停和恢复的窗口测试。两份报告都不足以认定颗粒算法造成崩溃。未在原 Mac 上复现，Windows x64 和 Apple Silicon 的实际渲染与崩溃回归仍需用目标平台安装包验证。

## 2026-12-26 · 1.4.0 · 双平台大图导出与实机预览验收

用户要求复核 Mac 崩溃、富士颗粒和六节点 JPG 导出，通过后发布。首个候选包在 Windows 机上无法为 1200 万像素图分配整帧存储缓冲区。分块计算前仍然上传整帧，单独减小分块没有效果。更新 [windows.patch](../blender_raw/vendor/spektrafilm/windows.patch) 并重新构建 DLL，超限时逐块上传完整精度的原图像素，保留颗粒坐标与效果重叠区。再按设备容量限制中心块，避免多个效果叠加后中间缓冲过大。更新随包源码和第三方修改记录。

[预览压力测试](../tests/preview_crash_stress.py) 在真实窗口切换两张不同尺寸的临时 JPEG，检查合成忙时图像回收和 Film、Retouch 快照。两轮没有复现用户报告中的崩溃，原 macOS 版本和原工程未直接复现。[六节点测速](../tests/jpeg_workflow_render.py) 同时检查实际处理分支、灰块、翻转、画幅和输出哈希。Mac 另在 [ICC 测试](../tests/raster_pixels.py) 中单独测量批次形状引起的浮点舍入，保留原始码值和相同输入的严格校验。详见[双平台验收和限制](render-audit.md)。插件代码提交 aa4d508，安装包 SHA-256 为 `1c646eb13e92d18deb028333d3d958f3e21184d9370ab6272ed3ed87250da2ec`。补充测试与文档后安装包未重新构建。

## 2026-12-26 · 1.4.1-beta.1 · Film Simulation 首次渲染与完整工作流

六节点初次导出需要先显影、生成 Retouch 遮罩、变换和捕获上游，再等胶片设备完成初始化。原 Metal 构造器同步创建 111 条计算管线。现在由 [导出进程](../blender_raw/worker.py) 确认需要胶片后，在输入准备期间通过 [原生桥接](../blender_raw/vendor/spektrafilm/photo_bridge.mm) 准备无像素、无尺寸、无配方的渲染器。[交互进程](../blender_raw/film_session.py) 分开预备草稿与高清会话。后台线程仅调用原生函数，不访问 Blender。串行进程使用或销毁句柄前等待线程结束。预备失败回到同步路径，普通显影和低内存导出不启动预备线程。第一帧绑定实际参数，此后保留原尺寸、帧号与配方失效规则。

[Metal 构建步骤](../blender_raw/vendor/spektrafilm/metal_pipelines.py) 在临时源码中预备 19 条常用管线，其余在首次使用时由渲染器锁保护创建。两端 Production 颗粒只派发合成实际读取的乳剂层，保留每个像素 12 个浮点数的存储布局。[Vulkan](../blender_raw/vendor/spektrafilm/windows.patch) 依据着色器采样半径限定分块 DIR 运算范围，保留实际重叠区、全图坐标、半径上限和最后一个保护像素。[EXR 交换](../blender_raw/film_backend.py) 按 64 行检查并处理透明度。7008×4672 时单次不透明判定的临时布尔数组由 31.2 MiB 降至约 438 KiB。试过给不透明照片临时写 RGB，发现非连续切片增加打包开销，保留原有 RGBA 交换。

本地 Linux 诊断版 Vulkan 对 Eterna 250 Production 分别检查 1536×1024、2059×1043 及 3072×2048，和 1.4.0 对应输出逐个浮点分量一致。最大一组覆盖 18,874,368 个 RGB 分量和 638,464 个接缝邻域像素。[会话测试](../tests/film_export_session.py) 新增预备、未使用即回收、失败回退和严格逐字节比较。[六节点测试](../tests/jpeg_workflow_render.py) 可记录渲染器浮点输出与最终 JPEG 解码像素两种哈希，并从总时间扣除哈希本身的开销。

[双平台实测记录](render-audit.md) 对应插件提交 `096a171`，SHA-256 为 `aadd3674b9f6d4f7aebdaf1b4c77ec0a7241cbf5a28ed1a884f32cfb822a3391`。Windows x64 软件 Vulkan 与 Apple Silicon Metal 共 68 次完整导出，同平台同尺寸的原生浮点结果和 JPEG 解码像素均与 1.4.0 一致。两端各测 64 款胶片、15 组原生会话和 6 组交互预览，Mac 真实窗口通过 18 次切换与 6 次预览。首次六节点导出耗时在 Windows 两组分别减少 21.9% 和 18.7%，Mac 分别减少 37.5% 和 32.7%。Mac 大图后续导出中位数增加 4.9%，尚无稳定的批量提速证据。没有发布此测试版。

## 2026-12-27 · 1.4.1-beta.2 · Mac 大图连续导出与胶片前后的合成工作

上一轮 4242×2828 ICC 图卡的 Mac 后续导出从 16.59 秒增至 17.39 秒，胶片调用单独计时却减少了。复核六节点链路发现 Retouch 已能直接读取显影 EXR，重复工作发生在胶片扫描后。Film Position 仍从上游实时读取画面位置，可能再次求值磨皮、变换等节点。原测试图虽无人物，三通道精确为零的遮罩仍会被放大、写入和加载。全尺寸 RGBA 浮点胶片结果经磁盘交接还需每次读写约 192 MB 的像素数据。

- [导出和捕获](../blender_raw/film_bake.py) 只对后台、独立 Reader、单胶片、静态标准节点顺序启用优化。借用[低内存导出](../blender_raw/export_memory.py)的最小占位渲染，仍使用完整照片分辨率。捕获输入时额外输出 1×1 浮点画面位置，确认居中、胶片连接完整且只有一个所有者时，才在最终合成期间绕过已经计算过的上游。非零位置或缺少位置数据时保留定位链路。退出作用域时恢复节点，即使发生异常。
- [Retouch 自动遮罩](../blender_raw/portrait_mask.py) 的两个轴按 64 行执行完整双精度前缀和。保留原先的模型、分辨率、引导滤波和轴间舍入。仅在完整识别后，三个有限值通道全为零、没有手工编辑或外接遮罩且[节点结构](../blender_raw/retouch_node.py)允许时，跳过全尺寸空图的生成及无作用的磨皮。脸数和界面显示的检测阈值都不用于跳过计算。
- [临时胶片图像](../blender_raw/film_backend.py) 在符合条件的全不透明 RGBA、Linear Rec.709、最多 1600 万像素下用小块原地翻转行顺序并直接交付 Blender 浮点图像。半透明、超限图像、低内存、预览和特殊图保留文件交接。未改变胶片着色器、颗粒、最终编码或每张照片的重新处理规则。

[局部回归测试](../tests/film_bake_fast.py) 检查了非零画布位置、弱于检测提示阈值的遮罩、居中扫描与中断恢复。[实测脚本](../tests/jpeg_workflow_render.py) 可通过 `--portraits` 在不同位置插入仓库自带人像素材，每次处理单独的 JPEG，并核对非空遮罩。三版本本地 Linux 验证用两张不同位置的人像图卡，遮罩原始半精度值、胶片输出和 JPEG 解码像素逐字节一致。

## 2026-12-27 · 1.4.1-beta.3 · 清理每张照片私有的导出节点组

[Mac 连续 12 次实测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52040942300/job/160909417336)中，Beta 2 的后续中位数为 9.27 秒，1.4.0 为 10.97 秒，Beta 1 为 11.31 秒。Beta 2 的进程峰值保持在 3816 MiB，三版本的图像数据块都从 3 个增加到 14 个。用本地 Blender 跟踪导出后的图像用户，发现旧的显影图像已释放像素，但每张照片的临时场景在删除后仍留下 6 个顶层节点组和 6 个内部节点组。旧的 Raw Developer 副本继续引用这些图像。这个现象不能作为 Metal 显存不足的证据。

[导出场景](../blender_raw/compositor.py)把本次克隆的节点组交给[后台进程](../blender_raw/worker.py)，场景销毁后只删除记录中用户数为零的组。删除时禁止强制断开用户，按父子关系再次检查原来有多处引用的子组。不会全局清除无主资源。[清理测试](../tests/export_buffer_cleanup.py)覆盖共享子组、仍被使用的节点和不属于本次导出的节点。新增 `--check-cleanup --resources` 会在[完整六节点实测](../tests/jpeg_workflow_render.py)中逐张检查原始节点组标识，记录图像、节点组、场景、临时文件及 Mac 进程历史峰值。本地重复 12 次后图像保持 3 个、节点组 12 个、场景 2 个，无暂存 EXR。

### 1.4.1-beta.3 双平台验证与运行条件

代码提交 `666d346`。主测试的 Windows x64 与 Apple Silicon 均复核并安装 SHA-256 为 `339de173e5a925c213255328981206c54dae3c24c30b37428d53d800d104eb37` 的同一 ZIP。[完整六节点主测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042612906)共 129 次导出，Windows 21 项、Mac 22 项回归均通过。对照包含 1.4.0 和 1.4.1-beta.1。Mac 普通 1200 万像素后续从 Beta 1 的 17.90 秒降到 12.50 秒，连续 12 次的后续中位数从 18.73 秒降至 14.00 秒，修复后图像 3 个、节点组 12 个，进程历史峰值保持 3812 MiB。人像组后续耗时下降 19.7%。Windows 软件 Vulkan 的 1200 万像素普通图和人像组后续各下降 8.3% 和 6.5%，普通图首次增加 5.7%。不同机器的负载和驱动缓存均有差异，按任务同机比较。各机三版本的胶片浮点结果、JPEG 解码像素和人像遮罩均逐张一致。

[Windows 2400 万像素](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52042858964/job/160915567393)默认路径通过。[7 GiB Mac 2400 万像素](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52044865366/job/160927360214)默认设置下，Metal 在胶片结果交接前返回 `kIOGPUCommandBufferCallbackErrorOutOfMemory`。保持分辨率、算法、精度和 Production 颗粒，改用原生库已有的共享临时缓冲与分次提交，再确认 1200 万像素参考摘要相同。之后三版本各成功导出三次 2400 万像素，三版输出一致。两个补充任务增加 15 次输出。没有默认模式成功输出可对照 2400 万像素 Mac 的像素。可选[启动脚本](../tools/Blender-Large-Photos.command)仅为本次进程设置环境变量，没有修改安装包或系统默认配置。详见[渲染审查](render-audit.md)。未发布正式版。

## 2026-12-27 · 1.4.1 · Mac 大图保护随照片自动切换

Beta 3 在 7 GiB 的 Apple Silicon 测试机上导出 6000×4000 照片出现 Metal 内存不足。为避免用户用脚本启动 Blender 或让整批小图都分次提交，提交 `1dbf4d1` 将策略放进[原生渲染调用](../blender_raw/vendor/spektrafilm/metal_pipelines.py)的互斥区。超过 1600 万像素时比较设备建议工作集和 Production 估算用量，必要时使用共享临时缓冲并分次提交。渲染器只在普通调用因分配失败或 Metal 内存不足时回收临时资源并原参数重试一次。成功后在当前实例记住触发尺寸，退出和异常时恢复原设置，不改进程环境。保留原分辨率、着色器、配方、帧号和颗粒算法。

[Apple Silicon 库构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52091966881/job/161072610318)的 SHA-256 为 `9499b48da2a1a375092b89bf1c11a1f65f61ba95ebf25d03740d50c94f090bfc`。[策略测试](../tests/metal_memory.cpp)在 Linux GCC/UBSan 与 Mac Clang 下覆盖阈值、分配失败、重试、错误传递和异常退出。真实大图走的是主动保护路径，未在实机强制制造内存耗尽。[混合批次](../tests/film_mixed_batch.py)录得 0、1、0、1、0，重复渲染的 FP32 和 JPEG 像素稳定。

Mac 和 Windows 使用同一安装包 `4e68aefa3761d27c285d9ceb8f6f9669cb147114259db5638e06476f34b150f9`。两端各通过 [22 项](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52092374534/job/161074085463)与 [21 项](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52092374534/job/161074085486)回归。主对照和混排共 153 次六节点实际导出，另有同进程配对测试 70 次。正式包在 Mac 完成 27 次至少 2400 万像素的导出，含 [7008×4672](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52094327797/job/161080366247)。Mac 大图以 Beta 3 的手工保护模式作对照，两平台所有同机比对均逐张一致。正常模式耗时仍受主机负载影响，Windows 使用软件 Vulkan，Mac 使用虚拟化 Metal。详见[渲染审查与逐次数据](render-audit.md)。

## 2026-12-27 · 1.4.2-beta.1 · Mac 连渲变慢和新建照片工程

实现提交 `106de69`。本轮从 [1.4.1](https://github.com/shawnyhu/RAW-Photo-Editor/tree/v1.4.1) 分出开发分支。保留稳定版标签和安装包。复测操作与指标见[开发交接](development.md#连续大图导出和新建菜单)，逐张数据见[渲染审查](render-audit.md)。

### 复盘和定位

- 1.4.0 的富士颗粒偏色涉及颜色通道和乳剂层的排列。验证渲染器优化时，必须同时看 Production 颗粒开启和关闭的结果，保留负值、HDR、半透明和手调颗粒的测试。仅检查缩略图和最终 JPEG 看不出所有错误。窗口切图崩溃涉及合成任务与预览图像的生命周期，这次的提前释放只允许在隔离后台执行。
- 1.4.1-beta.2 的空遮罩优化仍会做完整检测。1.4.1-beta.3 修过临时合成节点组残留，1.4.1 又加入自动内存保护。上次仍有一轮 6000×4000 六连拍从 45.74 秒变成 71.86 秒，期间进程峰值从第二张起保持 4748 MiB。复算首尾差值，26.12 秒中原生胶片占 16.41 秒，捕获及交换的其他部分占 6.40 秒。历史记录没有当时的系统换页计数。
- 本次给[六节点脚本](../tests/jpeg_workflow_render.py)增加了捕获阶段、Darwin 进程占用、CPU 时间、读写量、系统压缩与交换，以及胶片调用前后缓存像素的计数。多张独立照片各有自己的 Image ID。检查 `has_data` 时需避免访问 `size`，以免为了计数反而触发磁盘重读。两轮 2400 万像素对照中的旧版每张结束后已加载的解码图数均为零，节点组标识恢复原样。没有依据在每张之后全局清空 Blender 或 OIIO 缓存。

### 改动与保护范围

1. [原生 Metal 生成脚本](../blender_raw/vendor/spektrafilm/metal_pipelines.py)先检查固定上游源码的分配点与调度次序。在保护模式的直接 DIR 与 Production 组合里，DIR 显影处理结束后，后续颗粒层、微结构和密度阶段复用不再读取的缓存。按两次用途中的较大值分配。保留需要被颗粒强度、饱和度再次读取的原始密度，避免自拷贝。每次分次提交后等待完成。不在帧间持有额外资源，不改变内核、胶片数据或像素精度。普通路径、扩散等具有不同依赖关系的路径保留原分配。
2. [后台显影缓存](../blender_raw/export_memory.py)和[胶片合成](../blender_raw/film_bake.py)只在 Mac 标准后台流程捕获居中图像后，释放超过 1600 万像素、可从本地缓存重新读取的干净 EXR。检查缓存键、文件路径与类型，保留图像记录、节点引用、未保存修改、打包资源和库链接。原来的任务退出清理仍生效。
3. [结果交接](../blender_raw/film_backend.py)只允许在确实释放了足够大的浮点图像后把内存交接上限放宽到最多 3300 万像素。全不透明图像使用 RGBA FP32，任何一个像素不透明度低于 1 都保留预乘 EXR 交接。限制针对中间缓冲，输出尺寸不受影响。非标准流程、低内存选项、预览和 Windows 保留各自原路径。
4. [分配测试](../tests/metal_scratch.py)从实际生成的 Metal 源码抽取分配表达式，检查 1024 组条件组合下的容量、互斥和字节统计。[Apple Silicon 构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52127727230/job/161187086847)核验签名、架构、着色器与光谱表，动态库 SHA-256 为 `5e78a85913291813b6df61716711e3b9dabdf3a15f2b997b6bc50cf41495aa4e`。宿主代码变更同步记入授权说明及第三方变更记录。

### 新建工程时遇到的问题

Blender 给普通新建和指定启动模板传给 `load_post` 的文件路径都为空。若先在菜单点击时立一个全局标记，用户取消保存提示后，下次新建普通工程可能会误入照片工作区。[菜单](../blender_raw/gallery.py)直接调用原生 `wm.read_homefile`。用[生成工具](../tools/build_workspace_template.py)在模板 Scene 留下一次性标记，只有真正载入该未命名模板才消费标记，复用现有布局和面板设置逻辑。Window 菜单仅追加工作区，不导入模板场景。快速连续新建时，文件载入前注销仍在等待的布局定时器。

[实际窗口测试](../tests/new_photo_editor.py)会先保存一个临时场景并修改内容，触发 Blender 原生保存提示后取消。再检查普通新建和两次连续新建，等待临时界面刷新场景退出，保存自定义布局并重新打开。Linux 窗口还回归了原来的 Scopes 面板折叠和合成器切换。测试使用临时配置，不覆盖用户的默认启动文件。

### 验证过程中的问题

首次在验证分支还原旧安装包时，仓库的 `*.blend` 忽略规则漏掉了对照包路径下的旧版模板。还原脚本的 SHA-256 校验阻止了错误对照包进入 Blender。只在验证分支补入该旧版模板后重新执行。Apple Silicon 机器供给不足还导致部分任务在领取机器前取消。对未开始的测试单独重新排队，保留各成功任务链接。验证分支上的包还原文件、临时脚本和旧二进制不进入插件。

### 2026-12-28 · 同包验收和剩余风险

新版安装包 SHA-256 为 `93e761bb789f17981b153cad49bf5923d7029413899485c086b9902f0fb4816d`。Windows 和 Mac 以独立配置离线安装，[Mac 22 项](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52128334211/job/161189172002)和 [Windows 21 项](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52128334211/job/161189172067)通过。两版独立安装包与交叉测试共 135 次六节点导出。两端对照组的胶片浮点值、JPEG 解码像素和适用的人像遮罩均一致，64 种胶片的有颗粒与无颗粒结果匹配。实测范围为托管 Apple Silicon 虚拟化 Metal 和 Windows 软件 Vulkan。

Mac 2400 万和 3274 万像素两个尺寸分别做了正反顺序的两轮同机比较。后续导出合并中位数分别缩短 19.9% 和 8.7%，其中 3274 万反序一轮慢了 0.2%。普通 1200 万像素后续两轮分别慢 9.8% 和 3.4%，人像组后续快 1.0%。不能保证各尺寸和每一帧都加速。[20 次交叉测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52128472727/job/161206280474)中固定输入和交接方式，切换 Metal 原生库后，8 对中 8 对换出量下降。固定原生库仅改像素交接，8 对都减少写盘，仅 3 对更快。今后如需定位单个慢帧，保留每次执行顺序，在同一台设备同步记录系统内存压力和负载。不要将全系统换页归为插件独占，也不要只记录最快的一轮。详见[逐次数据](benchmarks/1.4.2-beta.1-six-node.csv)。

## 2026-12-28 · 1.5.0-beta.3 自适应预览

在 1.4.2-beta.1 基础上开发。目标是打开照片时自动适屏，放大检查焦点时补足原始细节，缩回和切图时复用结果。Capture One 是交互体验的参考。以下对照使用本插件上一版，未测量 Capture One。

### 预览调度和画质边界

- [第一版调度](https://github.com/shawnyhu/RAW-Photo-Editor/commit/688ae58)移除了照片库顶部、窄屏菜单、侧栏中的分辨率控件。旧工程的枚举及旧后台脚本仍可读取。选择照片时按图像编辑器的物理像素估算首帧，把这一次请求固定到解码结束，避免拖动分隔条时丢失首次解码。初始长边取 1024、1600 或 2560 像素，小原图不放大。
- [调度器](../blender_raw/adaptive_preview.py)以当前 Reader 的长边和窗口实际放大倍率计算需求，Transform 裁小画幅后的适屏放大也会提升源细节。多个可见 Viewer 取最高需求。视图放大到当前帧的 96% 以上，等 140 毫秒再请求新尺寸。缩到 48% 以下，保留详细帧 1.8 秒再考虑回落。不同门槛减少反复跨档。接近原始尺寸时使用完整开发缓存。1:1 按钮只控制视野。
- 前台请求优先。首帧加载、另一个导出或采样与编辑操作进行中时延后替换。细化只占原有两个解码槽中的一个，每次在主线程重新取照片、可见节点和配方。Reader 与独立白平衡、LUT 等变体全部准备好再绑定。换图、切换配方或临时解码失败时不把旧结果覆盖到新画面。失败后保留可用图像并限制重试频率。
- [视野恢复](../blender_raw/preview_view.py)使用窗口、屏幕、区域、图像和场景的标识，避免跨撤销保留 RNA 引用。Blender 的 View2D 和图像尺寸可能相隔一帧更新。按实际显示范围判断平移坐标的基准，保留用户等待期间的新平移和缩放。真正的裁切、旋转等改变画幅时跳过旧视野恢复。部分后端可能先画一帧再触发完成通知。
- [Film 与 Retouch](../blender_raw/film_preview.py)按节点和完整输入签名保留最近 32 条已完成结果的文件索引。复用前检查文件大小、修改时间，拒绝草稿、不可追踪依赖和已替换文件。该索引不额外保留像素。后台导出维持原有处理。交互端只在合成空闲后回收不在可见图中的干净缓存。非活跃帧按估算的浮点像素大小和最近访问顺序限制在 384 MiB、最多五张。该值不限制活跃图、Blender 本身、GPU 和磁盘缓存。
- [解码](../blender_raw/raw_backend.py)将原长边写入自适应 EXR。半尺寸去马赛克仅用于能覆盖所需尺寸的感光区，Sony 压缩 RAW 的光学黑边可能使半尺寸图不足，需按有效裁切复核。自适应测光和白平衡优先使用缩放前的数据。高光校正差值[分条过滤](../blender_raw/raster.py)，不需要为少量过曝像素持有第二张全尺寸浮点图。
- 用用户提供的 Sony ARW 在 Linux 隔离进程里验证，识别出的有效长边为 7008。长边 1177、2176、3560 的白平衡读数一致，跨越两种去马赛克尺寸时全局测光差约 0.0044 EV。将浮点高光校正改为分条后，3840×2560 请求的进程峰值从约 1042 MiB 降到 642 MiB，1600×1067 从 445 MiB 到 442 MiB。相同尺寸的优化前后浮点散列一致。此处使用 Linux 测试桥接库，未将原图放入公开仓库。不同分辨率下的颗粒、自动色阶极值、局部取样和人脸分析仍可能不同。
- 最终导出始终从原文件或匹配的全尺寸缓存显影。当前使用全幅分级处理，没有对可见区域单独分块运行胶片模拟。首次查看大图的原始像素时仍可能等待完整扫描。没有关闭颗粒、蒙版或其他节点来换取时间。

### 开发中发现的问题

1. Blender 的 1920×1080 临时画布有时比照片更早完成一次合成，旧逻辑会在临时画布上消耗适屏请求。实际观察到长边只铺了窗口宽度约 53%。现在优先等待真实画幅，另给自定义 Viewer 保留有限的等待窗口。第一次按真实图像适屏后，在宽 919 像素的测试窗口里照片约占 910 像素。
2. [Windows 初次六节点窗口试验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52140597282/job/161228569805)中，Reader 约 12.5 秒就绪，软件渲染的 Film 在约 144.3 秒时才返回。原定 60 秒过期机制丢失了视野，3600 像素的画面被放大到 12656 像素。[第二版](https://github.com/shawnyhu/RAW-Photo-Editor/commit/1a18763)按实际返回的画布恢复视野，等待期间可继续切换适屏和 1:1。暂停 Film 且保留旧扫描时，按可执行的上游分支检查是否仍需显影。隐藏卡片引用缺失 LUT 时不会阻塞可见结果。
3. 完整显影请求在绑定 EXR 后可能换用解析后的绝对路径。测试在 Mac 的临时目录和 Windows 的短路径上把同一文件判成不同文件。在 Linux 用指向临时目录的符号链接复现。[修改测试](https://github.com/shawnyhu/RAW-Photo-Editor/commit/b9fb5c4)后对比解析后的文件路径，同时逐项检查参数和缓存键。
4. Linux 5.3.0 窗口反复放大时偶发 `Python context internal state bug`。线程记录显示 `composite_pre` 在合成工作线程触发，计算节点签名会访问动态枚举并重入 Python。Blender 存在[上下文计数并发问题](https://github.com/blender/blender/commit/9d682848c12243d88dfc419f17b1321b3f865050)。[第三版](https://github.com/shawnyhu/RAW-Photo-Editor/commit/eaccf75)删除了合成前回调，在合成完成后从主线程记录签名，生成缩略图前再次检查窗口、场景、照片和签名。现有证据不能证明所有上下文警告都来自同一个原因。

### 复测方法和边界

[预览策略测试](../tests/adaptive_preview.py)覆盖跨档后不振荡、切图时旧请求失效、避免重复解码以及禁用的 LUT。[解码测试](../tests/adaptive_preview_decode.py)覆盖 JPEG、带方向的 TIFF、含透明度的 PNG、DNG 和模拟 Core Image 输入。[实际窗口测试](../tests/adaptive_preview_ui.py)按 1200×850 的窗口、3600×2400 的双色测试图，检查每一张照片的中心像素、Reader、Viewer 和各自动节点的成品尺寸。旧版脚本通过原来的选项切换 Full 和 Proxy，未把手工选择耗时算入对照。计时起点是选择照片或开始缩放。首帧是首次观察到尺寸和中心颜色符合预期的 Viewer 帧。稳定耗时包含至少 650 毫秒的连续稳定检查。缩回适屏时原来的详细画面仍然可见，缩回一项计的是较小帧替换完成所用时间。

Linux 5.3.0 仅用于开发诊断。移除合成前的 Python 节点遍历后，用临时配置、CPU 合成和五张卡片重复四轮放大、平移、缩回和切图。焦点漂移每轮均小于 0.001 屏幕像素。另一次 `--rapid-switch` 在细化解码尚未结束时切到另一张照片再返回，确认迟到的结果未覆盖正在查看的照片。五轮日志均没有再出现上述上下文警告。Linux 没有本项目的 Film 后端，这几轮不计入两平台的完整六节点测试。

### 同一安装包的双平台测试

[候选包验证任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52142008964)按原 ZIP 的条目顺序、时间戳和属性逐字节还原安装包，先校验 SHA-256，再使用两个独立配置离线安装。1.5.0-beta.3 为 `092883d5496728297c25a40d815737b905bab0b69e950865c4dccb48e063c288`，对照 1.4.2-beta.1 为 `93e761bb789f17981b153cad49bf5923d7029413899485c086b9902f0fb4816d`。实际使用 Raw Reader、Raw Developer、Retouch、Transform、Film Simulation、Auto Level 六个效果。每个平台的新旧版本在各自的同一台机器内比较。窗口测试先跑新版再跑旧版，每种动作只有一个样本，不能从单次结果推断所有设备的响应。

#### Windows x64 · Blender 5.3.0

[窗口](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52142008964/job/161233071444)使用 Windows Server 2025 和 Mesa 软件图形栈。以下计时单位为秒。旧版适屏图为 1600×1067，新版在此窗口为 1024×683。1:1 均为 3600×2400。适屏时实际显示宽度约 429 屏幕像素。1:1 前后焦点漂移低于 0.001 屏幕像素，暂停保留扫描、反向适屏和独立双 Viewer 均通过。

| 动作 | 旧版首帧 | 新版首帧 | 旧版稳定 | 新版稳定 |
| --- | ---: | ---: | ---: | ---: |
| 首次打开 | 7.315 | 3.793 | 37.551 | 23.255 |
| 1:1 目标尺寸 | 149.365 | 146.597 | 150.509 | 147.315 |
| 缩回适屏 | 46.464 | 15.110 | 47.245 | 15.840 |
| 首次切到第二张 | 4.789 | 3.798 | 18.133 | 30.771 |
| 再次查看第一张 | 3.226 | 1.929 | 4.126 | 2.655 |

新图首帧提前，第二张首次完整稳定反而晚了 12.638 秒。软件 Vulkan 上大尺寸胶片扫描仍然很慢。[质量回归](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52142008964/job/161233071409)的 28 个脚本调用均通过，64 种胶片对照无差异。[六节点 4242×2828 ICC JPEG 导出](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52142008964/job/161233071403)使用 Fuji Eterna 250 和 Production 颗粒。旧版逐张耗时 84.444、78.439、81.900 秒，新版 82.697、78.670、94.954 秒。最后一次新版耗时里胶片处理占 88.769 秒。本次无法证明导出更快。两版同平台的胶片浮点和 JPEG 解码结果各自逐像素散列一致。三项任务的上下文警告计数均为零。

#### Apple Silicon · Blender 5.3.1

[Mac 综合任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52142008964/job/161233071407)在 macOS 26.7.3 托管机器运行。第一轮计时单位为秒，顺序与 Windows 一样。1:1 焦点漂移低于 0.001 屏幕像素。暂停 Film 保留图像时仍能适屏，双 Viewer 可独立定位。下表保留首轮冷启动结果，包括新版变慢的两项。

| 动作 | 旧版首帧 | 新版首帧 | 旧版稳定 | 新版稳定 |
| --- | ---: | ---: | ---: | ---: |
| 首次打开 | 2.507 | 4.445 | 10.769 | 12.208 |
| 1:1 目标尺寸 | 22.853 | 25.640 | 24.051 | 26.301 |
| 缩回适屏 | 8.980 | 3.116 | 9.732 | 3.912 |
| 首次切到第二张 | 2.274 | 1.440 | 7.071 | 6.565 |
| 再次查看第一张 | 0.674 | 0.160 | 1.446 | 0.903 |

两版的六节点完整输出逐张比较，64 种胶片对照、胶片浮点和 JPEG 解码像素均一致。4242×2828 ICC JPEG 的 Fuji Eterna 250 / Production 逐帧秒数按执行顺序记录如下。

| 运行版本 | 第一张 | 第二张 | 第三张 | 第四张 |
| --- | ---: | ---: | ---: | ---: |
| 1.4.2-beta.1 | 11.493 | 9.583 | 12.225 | 9.198 |
| 1.5.0-beta.3 | 10.401 | 9.345 | 8.636 | 10.366 |
| 1.5.0-beta.3 | 9.928 | 16.096 | 15.788 | 15.520 |
| 1.4.2-beta.1 | 17.368 | 14.677 | 13.483 | 13.831 |

36 个脚本调用均正常退出。Mac 的快速切图压力项完成了 18 次打开和 6 次完整预览，临时 Retouch 和 Film 快照各 6 次，工程保存次数为零。原始日志中第一次打开后即出现上下文警告，整轮共 7043 行同文警告，这个计数表示日志行数。测试只核验完成标记、输出和进程，不能据此判定宿主并发风险已消失。这一轮正常六节点窗口、缩放和导出均没有该警告。

#### Apple Silicon 交叉复测与遗留问题

[复测任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52144257315/job/161240200575)仍然核对上述两个安装包的散列。在另一台托管 Mac 上按旧版、新版、新版、旧版的顺序各运行实际窗口和压力脚本。另跑一次 `--rapid-switch`，在 Reader 高清解码结束前切到第二张再返回，照片、颜色和视野均正确。下表汇总首轮与复测的三次中位数，单位为秒。三次样本的差异可观，测试以实际操作的处理量为准，不能外推到所有 Mac。

| 动作 | 旧版首帧 | 新版首帧 | 旧版稳定 | 新版稳定 |
| --- | ---: | ---: | ---: | ---: |
| 首次打开 | 2.507 | 2.275 | 10.769 | 7.567 |
| 1:1 目标尺寸 | 19.461 | 17.826 | 20.442 | 18.865 |
| 缩回适屏 | 7.760 | 3.396 | 8.512 | 4.192 |
| 首次切到第二张 | 1.213 | 1.172 | 4.699 | 5.170 |
| 再次查看第一张 | 0.652 | 0.160 | 1.379 | 0.903 |

首次切到第二张的六节点稳定中位数增加了 10.0%。首次 1:1 时全幅扫描仍阻碍快速检查细节。缩回适屏和回看已有缓存的照片改善较大。后续若实现局部图块预览，应先验证全局测光、颗粒的空间坐标、扩散边界、蒙版和透视映射，保留全幅导出对照。

压力脚本四次均正常结束，同一台主机按上述顺序的上下文警告行数为 0、0、6506、0。发生警告的一次也始于第一张输入，早于快速切图环节。合并第一轮，新版有 2/3 次压力测试出现该警告，旧版为 0/2。测试图片仅 640×384 和 448×512，已经小于最低预览长边，不需要放大补图。该现象无法只用高清解码解释。普通六节点窗口测试和 `--rapid-switch` 均未记录同类警告。尚未证明插件是唯一触发条件，也不能把结果归结为无关的 Blender 日志。仍需在带上游同步修复的 Blender 构建上重复对照，并检查初次场景切换、节点创建和首个合成任务的交叠。保留测试版身份。

### 2026-12-28 · 首次 1:1 图块、切图和 Blender Python 上下文

#### 需求与实现

在 1.5.0-beta.3 的 `e88badb` 上继续，开发分支 `codex/viewport-tiles`。原来的放大流程先准备完整 Reader 和 Developer，再等人像检测、整幅胶片扫描与 Viewer 合成。大部分时间里放大的是低分辨率适屏帧。首次切图还可能在没有输入时合成空场景。目标是尽早显示对焦区域、降低切图延迟，同时保持最终渲染、自动测光和 Auto Level 的全幅语义。

- `50b4433` 引入局部 Film 和 Image Editor 显示层。Reader 与各 Developer 仍按完整解码键一起切换。仅对能从实际连线确认无调整 Retouch、恒等 Transform、直通曝光和标准 sRGB 的工作流提前处理可见区域。可选的 Auto Level 必须使用已知版本。直接读取 Developer EXR 可以省掉这一类交互预览的中间场景快照。其他组合保持原生捕获。
- `film_tile.py` 使用左下原点计算可见区域，`film_backend.py` 将范围换算到 EXR 的行顺序。按完整底片长边与含边缘的图块长边之比补偿 DIR 扩散距离，按最宽核的四倍标准差预留邻域，丢弃保护边缘后在内侧 48 像素过渡。含边缘面积高于全图的 60% 或 800 万像素时退回整幅。颗粒需要绝对画面坐标，光晕和光学扩散也可能需要全局统计或采样网格，均沿用整幅路径。
- `film_session.py` 在已有子进程中使用单独的原生交互会话，不走滑杆拖动的 640 像素缩放。沿用 Developer 对整张照片算出的曝光。Auto 暂用上一次完整扫描的可见 RGB 黑白端点，最终 Viewer 仍重新统计全图。透明像素会跳过叠加。图块只属于一个场景、窗口、屏幕、区域和 Viewer。平移时跟随图像坐标，超出该块的部分继续显示原帧，完整扫描完成后接替整张画面。这一版没有连续拖动时的多图块队列。临时纹理不会绑定到节点、写入工程、缩略图或最终渲染。
- `gallery_prefetch.py` 在空闲期按筛选后的照片顺序暂存一张相邻外链 JPEG，限 2400 万像素内的 8 位 RGB。未选中前不改相邻照片的场景或缓存。选中后重新校验来源、参数与请求档位，优先接管匹配任务。前台放大或导出时让出资源。选图、场景尺寸和 Reader 的重复属性写入也有所减少。
- `da11f78` 将旧帧测量和手动曲线映射限制在每批 128 行，防止从大预览档位继续放大时额外分配一张完整 RGBA 图。下一次请求清理无人接收的临时结果，编辑时立即使旧图块失效，Film 失败时结束视野等待。在 Linux Blender 5.3.0 的独立调试配置下，真实窗口首次放大时在 2400×1600 测试图上确认两像素条纹、全幅替换、适屏、切图和暂停。另验证 Reader 尚未就绪就切走工作区、再返回时 Viewer 能恢复。Linux 调试用的 Vulkan 库不进入发行包。

#### Python 上下文警告

此前部分 macOS 压力测试在第一次打开照片时出现大量 `Python context internal state bug`。从 [Blender 5.3.1 的 bpy_interface.cc](https://github.com/blender/blender/blob/6dba84d904e6/source/blender/python/intern/bpy_interface.cc#L135) 看，报错条件是 `py_call_level < 0`。该全局变量在取得 GIL 之前递增，在释放 GIL 后仍有读取，存在竞争。一个计数失衡就可能在后续许多回调退出时重复报告。警告行数不能当作独立故障或崩溃次数。[上游修复 9d682848](https://github.com/blender/blender/commit/9d682848c12243d88dfc419f17b1321b3f865050) 将计数操作移至 GIL 保护范围内。

[Apple Silicon 裸宿主和 beta.3 对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52190773808/job/161389852797) 使用 macOS 26.7.3、Blender 5.3.1 `6dba84d904e6`。不加载扩展时，两种节点组分别完成 36 次 640×384 合成。128 个原生透传组触发 0 次工作线程 Python 轮询，128 个自定义透传组触发 4608 次。两种对照均为 0 行警告。安装 beta.3 后，探针显示 `composite_pre` 为空，合成器仍在工作线程调用六个自定义节点的 `poll`，其间主线程正在打开照片和创建节点。带探针一次和不带探针三次均未重现警告，说明发生时序并不固定。

`compositor.py` 与 `edited_preview.py` 在插件工作区冷打开时先等 Reader，再把 Viewer 接回对应编辑器。切换工作区、保存、撤销和卸载都要恢复临时解绑的 Viewer。此改动避开了空输入阶段的多次合成。在 Linux 探针对照中，Reader 就绪前的工作线程轮询消失。移除节点自己的 `poll` 会改为调用 Blender 继承的 Python 方法，仍有并发，因此保留原有节点类型检查。没有屏蔽宿主日志，也没有修改 Blender 二进制文件。仅靠插件不能保证所有 5.3 并发路径安全。

[macOS 15.8.3 与 Blender 5.4 Alpha 对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52193055837/job/161397215413)使用包含上述修复的 `322b32c6356a`。第一次直接运行 5.3 测试无法取得 Viewer，5.4 已将合成结果改到 `scene.viewer_image`。只在[诊断脚本](https://github.com/shawnyhu/RAW-Photo-Editor/commit/483d0e5)内改用场景 Viewer 和相应编辑器显示选项，安装包不变。两组裸宿主各完成 36 次合成，工作线程轮询分别为 4608 和 0。旧、新、新、旧四次压力测试各打开 18 次照片，均得到 6 张完整预览。前两次带探针，分别记录 219 和 221 次工作线程 Python 调用。六个进程均未报告上下文警告。该实验验证了带修复的宿主仍会调用节点轮询，不能据此宣称插件已兼容 5.4 或已证明 5.3 的每次警告都来自同一处竞争。

#### 1.5.0-beta.5 的安装包对照

[主测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52191866358)、[Windows 反序](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52193090050)、[人像渲染](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52193771983)和 [Mac 交替压力测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52193166044)分别校验两个安装包的 SHA-256，在独立配置中安装后运行 Blender。下文以 beta.3 为旧版，beta.5 为新版。所有耗时以秒计，按同平台同工作负载汇总，每台测试机都运行新旧两个版本。

| 安装包 | SHA-256 |
|---|---|
| 1.5.0-beta.3 | `092883d5496728297c25a40d815737b905bab0b69e950865c4dccb48e063c288` |
| 1.5.0-beta.5 | `f27755c4d69b1f033348d5b4e6b62fdaa5dbf71ee9f136541b9ec929c9a04f5e` |

预览使用 1200×850 的 Blender 窗口和两张 3600×2400 JPEG 图卡。按默认工作流添加六个节点，Film 实时预览开启、颗粒关闭、Retouch 和 Transform 直通、Auto Level 开启。Mac 为 Apple Silicon 虚拟化 Metal、Blender 5.3.1，在同一台机器按旧、新、新、旧顺序各启动独立进程。Windows x64 为 Mesa 软件 OpenGL 与 Lavapipe Vulkan、Blender 5.3.0，在两台托管机上分别按旧、新和新、旧测试。软件驱动的绝对时间不能推算独立显卡的表现。

[窗口逐次数据](benchmarks/1.5.0-beta.5-preview.csv)中的 `tile_drawn_s` 仅适用于新版。读取绘制后的 GPU 帧缓冲，验证光标附近两像素条纹已可辨，且 Viewer 仍处在较低分辨率。原生 Viewer 与叠加层可能在不同帧缓冲中，旧版没有叠加层。两版都以 `viewer_detail_s` 记录 Viewer 中第一次出现相同条纹的全幅时间，单独测量六节点均完成且视野稳定 650 毫秒后的 `full_settled_s`。切图首帧要求尺寸和照片颜色均正确，稳定时间还需等待 Retouch、Film 与视野就绪。

| 预览中位数 | Mac 旧版 | Mac 新版 | Windows 旧版 | Windows 新版 |
|---|---:|---:|---:|---:|
| 首次适屏稳定 | 12.406 | 10.470 | 20.047 | 19.625 |
| 1:1 局部条纹可辨 | — | 3.126 | — | 9.485 |
| 1:1 全幅 Viewer 条纹可辨 | 21.353 | 16.838 | 150.787 | 154.125 |
| 1:1 全幅稳定 | 22.342 | 17.963 | 151.579 | 155.348 |
| 再次适屏稳定 | 4.657 | 4.677 | 13.690 | 13.386 |
| 首次切到下一张首帧 | 1.487 | 1.206 | 2.898 | 2.482 |
| 首次切到下一张稳定 | 6.674 | 4.089 | 19.056 | 17.793 |
| 返回第一张稳定 | 1.094 | 1.082 | 2.346 | 2.265 |

本轮放大前后焦点偏移均为 0.000 像素（保留三位小数）。Mac 先看到局部条纹，两轮分别用了 3.409 和 2.843 秒。Windows 两轮分别用了 9.888 和 9.082 秒。Windows 整幅稳定时间从 153.285 到 176.537 秒，反序从 149.873 到 134.159 秒，汇总增加 2.5%。Windows 切图首帧在反序一轮也从 2.876 秒增加至 3.073 秒。局部与整幅会重复处理部分像素，驱动缓存和机器负载也可能影响实测，样本不足以分离各自的贡献。两台 Windows 的首次切图稳定时间都缩短。两端另测了未完成解码就切图、暂停 Film 后缩放、多个 Viewer 和切出工作区再返回。

#### 全幅画质与速度

[逐次渲染数据](benchmarks/1.5.0-beta.5-six-node.csv)使用 4242×2828 的 ICC JPEG、曝光 −0.25 EV、自动选择皮肤的 Retouch、水平翻转、Fujifilm Eterna 250 与 Production 颗粒、Auto Level，JPEG 输出质量为 95。普通图卡无脸，Retouch 做检测后跳过空蒙版。人像图卡改变仓库人像素材的位置，每张都要求找到脸并实际应用美肤。每个进程首张可能包含着色器编译。后续时间按进程内第二张起的所有数据取中位数。计时包括开发、合成、输出与元数据，不包括启动、构造图卡和校验散列。

| 六节点导出中位数 | Mac 旧版 | Mac 新版 | Windows 旧版 | Windows 新版 |
|---|---:|---:|---:|---:|
| 普通图卡首张 | 15.49 | 14.24 | 77.25 | 80.05 |
| 普通图卡后续 | 13.93 | 12.78 | 76.79 | 78.01 |
| 人像图卡首张 | 9.29 | 12.38 | 93.31 | 93.63 |
| 人像图卡后续 | 8.76 | 7.88 | 86.50 | 90.46 |

共 44 次全幅导出，Mac 普通图卡 16 次、人像 12 次，Windows 普通图卡 12 次、人像 4 次。每个平台内按同一输入逐张核对，胶片 RGBA 浮点结果、JPEG 解码像素和适用的人像蒙版 SHA-256 均与旧版相同。两端另测 64 种胶片，分别开启与关闭颗粒，所有新旧浮点散列相同。单独比较局部 Film 与全图裁片时，中心附近和左上角的最大绝对误差在 Windows 都是 0，在 Mac 分别为 0.00000236 以内和 0。这项检查在临时图块的显示过渡和 Auto Level 之前进行。导出始终使用全幅处理。

导出耗时没有一致改善，Mac 人像首张和 Windows 各组中位数都变慢。Mac 人像按新、旧、旧、新顺序测量，两次新版首张分别为 15.25 和 9.51 秒。Windows 人像每版只有一个进程，每个进程两张。托管机器、负载与缓存条件不同，每项比较限定在同一工作负载，不能从这些样本推断所有机器上的速度变化。

#### Mac 警告的独立复现与结论

[同机裸宿主加压实验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52194311321/job/161401077258)在 macOS 26.7.3 Apple Silicon 上运行，两个 Blender 均使用全新的用户目录和 `--factory-startup`，没有安装扩展。[脚本](../tests/context_control.py)还断言未加载 RAW Photo Editor，`composite_pre` 为空。沿用相同的 128 个透传组，用 `--overlap` 在主线程绘制标题栏和检查合成状态时重复执行只读操作轮询，无插件解码、图片切换、Film 子进程或项目写入。每个进程完成 96 次合成。以下每行数字依进程启动顺序排列。

| Blender | 组类型 | 主线程操作轮询 | 工作线程节点轮询 | 上下文警告行数 |
|---|---|---:|---:|---:|
| 5.3.1 `6dba84d904e6` | 原生 | 49152 | 0 | 0 |
| 5.3.1 `6dba84d904e6` | Python 自定义 | 70656 / 59392 / 49152 | 每次 12288 | 7932 / 4228 / 0 |
| 5.4 Alpha `322b32c6356a` | 原生 | 49152 | 0 | 0 |
| 5.4 Alpha `322b32c6356a` | Python 自定义 | 50688 / 51200 / 54784 | 每次 12288 | 0 / 0 / 0 |

5.3.1 在没有 RAW Photo Editor 时也能复现同一警告。结合宿主源码、上游修复与节点轮询调用堆栈，最有力的解释是 Blender 的 Python 回调计数存在竞争。以上版本还包含其他代码差异，且主线程轮询次数取决于合成时间，不能等同于只改变一个补丁的实验。

在装有插件的 macOS 15.8.3 与 5.3.1 上，普通预览旧版两次中有一次在切到第二张照片且 Reader 为空时出现 1341 行警告，新版两次均为零。强制走快照路径的压力测试交换了 Transform 和 Retouch 顺序，使用不同尺寸的小图、真实美肤、颗粒和快速切换。主测试中按新、旧、新、新顺序出现 0、0、4085、0 行，另一次新版探针记录到 173 次工作线程 Python 调用，警告为零。额外的同机交替测试按旧、新、新、旧、旧、新顺序出现 0、0、4099、3032、0、0 行。

合计这两组不带探针的压力进程，旧版 1/4、新版 2/6 出现警告。新版两次均在连续快速切换后开始第三张完整预览时首次记录。六次新版共 108 次打开、36 张完整预览、各 36 次 Retouch 和 Film 快照、0 次项目保存，无崩溃。单独延迟冷打开不能阻止已有 Reader 的回看与工作线程轮询交叠，也没有足够证据显示总警告率下降。不要以进程零退出码代替日志检查，或将这个警告直接认定为历史崩溃的原因。后续优先在包含上游修复且支持原有 Viewer 接口的稳定宿主上重跑以上测试。

### 1.5.0-beta.6 · 双击查焦、连续平移和 Production 颗粒

[实现 eda16ef](https://github.com/shawnyhu/RAW-Photo-Editor/commit/eda16ef) 沿用 beta.5 的临时叠加层。上一版开启颗粒会退回全图，平移也不会请求新图块。检查眼睛等细节需要先放大再移动。现在把检查焦点、连续看不同位置、回看和首次切图分开测量。开发指南附有[用相同图卡和 Capture One 同机对照的步骤](development.md#与-capture-one-做同机交互对照)。本轮环境没有 Capture One，所有提速数据仅与 beta.5 比较。

- `adaptive_preview.py`、`preview_view.py`、`gallery.py` 在照片工作区的 Viewer 中响应双击。先以可见区域中心为准，再补偿工具栏和 Scopes 遮挡。照片外点击、标注、重复显示以及编辑中的操作保留原行为。再次双击回到适屏。
- `viewport_tile.py` 在绘制后记录视口位置。平移停下 65 毫秒后，主线程只对最后一个可见范围发新请求。单次放大最多留 4 块、合计不超过 800 万像素。缓存能覆盖时直接复用。首块复用 Film 会话，只有实际移动到未覆盖范围、照片不超过 2400 万像素、带边界图块不超过 300 万像素时才允许增加一个子进程。切图时异步回收它，过期任务不能把旧图画到新照片上。
- `film_tile.py`、`spektrafilm_engine.py` 和 `vendor/spektrafilm/viewport.patch` 将原片尺寸、图块相对原片左上角的坐标传给 Metal 和 Vulkan。使用原片像素间距计算 DIR 和颗粒，按层内核和最终模糊增加边界。这样同一颗粒在重叠区域仍落在同一个像素上。仅在标准 sRGB、可验证直通的 Retouch 和 Transform 等条件下启用。保留整幅自动电平，光晕、扩散、已调整的美肤、几何变换和自定义图走原路径。Reader 仍需解码原图。导出不读取临时图块。
- `film_preview.py` 仅在 Film 与未调整的 Retouch 能独立读取同一份 Developer EXR、蒙版没有下游引用且画面不超过 1200 万像素时允许并行。首次放大先等首块抵达，出现编辑、撤销或导出时检查任务有效性。`compositor.py` 仅在显示渲染器明确报告 llvmpipe、softpipe 或 SwiftShader 时改用 CPU 合成。Linux 软件显示下确认命中。Windows 本轮适屏仍报告 GPU，不能将其速度变化归因于设备切换。
- [Apple Silicon 构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52214123466)和 Windows 构建均包含新的区域接口。原生源码包、补丁、构建脚本和第三方声明随源码提供。测试版安装包 SHA-256 为 `ea7669ae6e8604f801a69522de53e2a8ed7646a068924c76cce87666b877cf93`，beta.5 为 `f27755c4d69b1f033348d5b4e6b62fdaa5dbf71ee9f136541b9ec929c9a04f5e`。每组测试安装前均校验这两个值。

#### 同机对照的范围

[首批任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52214635718)中 Windows 六组和 Mac 普通图卡完成。其余四组在获得运行器之前被 GitHub 取消，注释为 Apple Silicon 容量不足，导致该批次汇总显示失败。[macOS 15 补测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52215640358)使用相同安装包，完成预览和质量测试，另外两组仍未取得机器。改为在 macOS 26.7.3 合并运行人像和带颗粒平移测试。后续统计按实际完成的任务和系统版本分列。

- 窗口测试均安装在独立配置中运行实际 Blender。Windows Server 2025 x64 使用 Blender 5.3.0 `02f0899d78e3`，Mesa OpenGL 和 Lavapipe 软件 Vulkan。Apple Silicon 使用 Blender 5.3.1 `6dba84d904e6`，Apple Paravirtual Metal。不同机器之间的绝对秒数不能推算消费级显卡的差距。
- [窗口逐次数据](benchmarks/1.5.0-beta.6-preview.csv)使用 3600×2400 JPEG，六节点顺序为 Raw Reader、Raw Developer、Retouch、Transform、Film Simulation、Auto Level。Retouch 和 Transform 保持中性，开启 Film 实时预览。脚本读回绘制后的帧缓冲，要求两像素条纹对比度超过 0.16。只有全图分辨率的 Viewer 到位且相同条纹可辨后才记为整幅清晰。六节点都就绪且视野保持 650 毫秒才记为稳定。切图首帧检查了图像尺寸和对应颜色。
- 无颗粒使用 Portra 400。Mac 15.8.3 按旧、新、新、旧测量。两台 Windows 分别按旧、新和新、旧运行。表中是每版两个独立进程的中位数，单位秒。回看指切回第一张照片，区别于同一张照片内平移返回。

| 无颗粒窗口计时 | Mac 旧版 | Mac 新版 | Windows 旧版 | Windows 新版 |
|---|---:|---:|---:|---:|
| 首次适屏首帧 | 2.341 | 3.231 | 3.683 | 3.883 |
| 首次适屏稳定 | 7.650 | 7.249 | 17.196 | 16.431 |
| 1:1 首块清晰 | 1.595 | 1.776 | 7.203 | 7.263 |
| 1:1 整幅清晰 | 10.875 | 8.603 | 94.240 | 94.460 |
| 1:1 整幅稳定 | 11.909 | 9.496 | 95.521 | 95.501 |
| 再次适屏稳定 | 3.822 | 3.933 | 13.769 | 13.699 |
| 切图首帧 | 0.330 | 0.289 | 2.997 | 3.045 |
| 切图稳定 | 2.343 | 1.942 | 16.123 | 15.563 |
| 回看首帧 | 0.165 | 0.161 | 1.510 | 1.603 |
| 回看稳定 | 0.905 | 0.934 | 2.380 | 2.449 |

两端切图稳定和首次适屏稳定时间均缩短。Mac 整幅稳定快约 20%，Windows 整幅稳定基本持平。首帧和首块没有普遍提速。Mac 首次适屏首帧的两次新版值分别为 4.591 和 1.870 秒，1:1 首块分别为 1.611 和 1.940 秒。同一版本内也有较大波动。Windows 回看和切图首帧略慢，不能从两次运行推出稳定加速。

#### 带颗粒的首次查焦、平移与回看

使用 Eterna 250 和 Production 颗粒，各版单次。新版放大时先看右侧条纹，向左移动约 30% 图宽，再返回。检查两块纹理均在，第一块仍被复用，焦点未漂移。旧版带颗粒没有局部路径，只记录静止放大后 Viewer 全幅条纹可辨的时间。新版首块与旧版全幅可以用来描述第一次看到细节的等待时间，不能当作整幅吞吐量。平移时间从发出平移操作起算，包括约 80 毫秒的测试轮询间隔。

| 运行环境 | 旧版全幅可辨 | 新版首块可辨 | 新区域可辨 | 回到原区域 | 新版全幅可辨 |
|---|---:|---:|---:|---:|---:|
| Windows | 88.877 | 8.156 | 39.236 | 0.148 | 83.711 |
| macOS 15.8.3 | 17.706 | 3.127 | 7.875 | 0.084 | 17.073 |

[首次 Mac 26 运行](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52219529920/job/161482038347)中，旧版全幅条纹可辨用时 17.960 秒，新版首块为 3.478 秒。测试脚本在平移后发现临时叠加层已经撤下，未能读到第二块便报错。原断言要求叠加层必须一直存在，未检查是否已由全幅接手。这个中断的窗口进程不计入表格或 CSV。Windows 和 Mac 双击操作的焦点误差均为 0.500 像素，再次双击恢复适屏。

修订后的检查会在叠加层撤下时验证全幅缩放、焦点及可见条纹。另设 `--hold-full` 暂缓绑定整幅结果，独立要求读到第二块并返回第一块，不把这次计时混入性能数据。Linux 调试环境用 2400×1600 图卡验证了两条分支，强制走整幅接管的检查返回时偏移为 0.469 像素。只修改了测试脚本，安装包字节未变。

[Mac 15.8.3 复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52222914376/job/161492925826)在正常计时与单独延迟绑定的两次检查中都读到了两块纹理，返回时复用了第一块，全幅接管后中心偏移为 0.000 像素。表中只使用正常计时，保留到毫秒。第一次可辨细节的等待在 Mac 上缩短约 82%，在 [Windows](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52214635718/job/161466405842) 上缩短约 91%。不同机器的整幅扫描、图块完成顺序可能不同。Mac 26 那次退出时的实际全幅像素没有记录，仍无法断定当时的交接是否正常。带颗粒的首次适屏稳定时间在 Mac 15 从 8.780 秒增加到 10.178 秒，Windows 从 15.174 秒缩短到 14.846 秒。

Windows 带颗粒时能提前看到首块，回看可以复用纹理，但首次进入新区域仍要 39 秒。当前在首块后整幅扫描与美肤检测可能同时占用资源。新区域还涉及第二个子进程的启动、渲染器初始化和扫描，现有计时不能把等待归因于其中一项。下一步应在独显电脑上分别记录子进程就绪、图块完成、工作线程负载与实际显示时间，再决定是否让整幅扫描分段让出资源。

另用 Linux Blender 5.3.0 和临时编译的 Vulkan 后端，在相同 3600×2400 图卡上跑完整个平移脚本。图块出现时旧 Viewer 仍是 1024×683，移动和返回后条纹都可辨，最终焦点误差为 0.000 像素。这是开发环境补充检查，不计入发布平台结果。

#### 全幅六节点导出

[逐次导出记录](benchmarks/1.5.0-beta.6-six-node.csv)沿用 beta.5 的 4242×2828 ICC JPEG、−0.25 EV、自动美肤、水平翻转、富士 Eterna 250、Production 颗粒和 Auto Level，以 JPEG 质量 95 输出。普通图卡的皮肤蒙版为空，人像图卡移动人脸位置并要求实际应用蒙版。首张指每个 Blender 进程的第一次导出，后续是其余各张的中位数，单位秒。

| 工作负载 | 两版总次数 | 旧版首张 | 新版首张 | 旧版后续 | 新版后续 |
|---|---:|---:|---:|---:|---:|
| macOS 26.7.3 普通图卡 | 16 | 20.88 | 14.01 | 12.90 | 11.39 |
| macOS 26.7.3 人像 | 12 | 12.40 | 12.87 | 10.62 | 11.09 |
| Windows 普通图卡 | 6 | 70.46 | 67.76 | 67.51 | 64.45 |
| Windows 人像 | 4 | 72.67 | 74.26 | 69.17 | 69.93 |

[macOS 26 人像任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52219529920/job/161482038347)中，四个人像进程均正常退出，三组散列对照均通过。该任务唯一报告失败的用例为独立的窗口平移检查，见上文。按系统和输入编号逐一核对，38 次实际导出的胶片 RGBA 浮点值、JPEG 解码像素和适用的皮肤蒙版 SHA-256 全部与旧版相同，均无残留 EXR。这些结果只覆盖所测图卡和人像样本。

两端普通图卡所需时间缩短，人像组反而变慢。Mac 人像后续中位数增加约 4.4%，Windows 人像后续增加约 1.1%。Windows 每个版本、每个场景仅有一个独立进程。Metal 和 Vulkan 共享原生接口改动，局部坐标只在交互检查时传入。并行蒙版没有用于导出。本轮结果不足以确定人像时间差的具体原因，需在固定硬件和相同缓存条件下扩大样本。

#### 浮点精度和 Mac 上下文警告

[Windows 质量测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52214635718/job/161466405810)的 32 个进程和 [macOS 15.8.3 质量测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52215640358/job/161469634285)的 36 个进程均通过。两端 64 种胶片分别开关颗粒，整幅浮点散列均与 beta.5 相同。Eterna 250 的两处重叠图块和左上角分别与同一张全幅扫描裁片比较，Windows 最大绝对误差均为 0，Mac 分别小于 0.00000403、0.00000284 和等于 0。无颗粒两处对照的最大误差为 Windows 0、Mac 0.00000236 以内。以上检查针对羽化和 Auto Level 之前的线性像素。图块之后再次走全幅扫描，逐像素相同。

Mac 的 `preview_crash_stress.py` 按新、旧、新、新加探针的顺序运行，四次记录均为零行 Python 上下文警告。新版三个进程共 54 次打开、18 张完整预览、Retouch 与 Film 各 18 次快照，零崩溃、零项目保存。探针仍记录到 174 次工作线程 Python 调用，分布在六个自定义节点的 `poll`。Windows 新版压力测试另完成 18 次打开、6 张完整预览，未见警告。没有屏蔽日志。结合 beta.5 的裸宿主实验，只能确认本组压力测试未复现，不能据此断定 Blender 5.3 的线程竞争已消失。

### 1.5.0-beta.7 · 在照片上查焦、切图和按需美肤

[开发提交 3a96743](https://github.com/shawnyhu/RAW-Photo-Editor/commit/3a96743ad58615ef2875c06804ef51122c40f092) 的安装包 SHA-256 为 `94f471f498beaa617f396ecd8d80792a650c761e7be18e788115317600c2884a`。对照为 beta.6 的 `ea7669ae6e8604f801a69522de53e2a8ed7646a068924c76cce87666b877cf93`。本轮优化交互预览，未改动原生胶片库和导出算法。[双平台验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52228790140)与[反序及调度诊断](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52229675932)均先核对两个安装包的 SHA-256，再在各自独立的 Blender 配置中安装。下列时间单位为秒。

#### 处理了哪些等待

- 首块出现后，整幅扫描可能先占用渲染器。原先立即平移也要另外启动 Blender。[film_session.py](../blender_raw/film_session.py) 在符合平移预算的首块写出后，最多留 400 毫秒接收一次移动。父进程将完整请求原子移入目录，子进程以删除空目录关闭接收。如果错过，再由独立进程接手。[viewport_tile.py](../blender_raw/viewport_tile.py) 过滤细微的视野尺寸抖动，最多保留四块、合计八百万像素。平移限原片不超过 2400 万像素且含边缘的局部输入不超过三百万像素。新窗口也适用于无颗粒照片，静止查焦可能因此推迟整幅扫描。
- 图块使用上一张适屏整幅扫描的黑白点。第二块命中同一进程时继承它们，避免随取景位置重新测光。[film_tile.py](../blender_raw/film_tile.py) 先完成临时显示所需的电平和羽化，再写一次文件。透明、渲染失败和取消均须释放等待。完整 Viewer 就绪后接管。仍需全幅解码，尚不能中断运行中的原生扫描。标准 sRGB、直通 Retouch 和 Transform 等条件以外，沿用整幅通路。
- [adaptive_preview.py](../blender_raw/adaptive_preview.py) 对双击和 1:1 指令跳过滚轮的 140 毫秒等待，标题栏提示 Fit 或 Refining。[gallery.py](../blender_raw/gallery.py) 在照片工作区的取样工具下接收左右键，遵守筛选和列表边界。[gallery_prefetch.py](../blender_raw/gallery_prefetch.py) 根据方向只预读一张相邻的外链八位 RGB JPEG，上限 2400 万像素。
- 默认六节点中未使用的 Retouch 原本每次都要运行皮肤检测。[film_preview.py](../blender_raw/film_preview.py) 仅将未使用、未编辑且未选中的标准自动卡片置为按需状态。选中、调整、改成 Face Only 或连接输出会请求蒙版。[retouch_editor.py](../blender_raw/retouch_editor.py) 让第一次点击 Edit Skin Mask 直接进入等待，检测完自动打开画笔。Esc、切图或撤销可取消等待。用过的蒙版、定制节点图和导出仍独立处理。
- 两个平台都在 Blender 窗口中模拟方向键和双击，检查筛选、快速换图、首尾边界、时间线帧号、模态工具、蒙版涂抹和取消。另测放大未完成即换图、回到原图和暂停胶片。复测命令见[开发指南](development.md#图块切图与-python-上下文检查)。

#### 六节点窗口测量

[逐次预览数据](benchmarks/1.5.0-beta.7-preview.csv)来自 3600×2400 合成 JPEG。Apple Silicon 使用 macOS 15.8.3、虚拟 Metal 和 Blender 5.3.1，Windows Server 2025 x64 使用 Blender 5.3.0、Mesa 软件 OpenGL 和 Vulkan。表中的 GPU 是 Blender 合成器设置，Windows 时间不能外推到独显。图块按绘制后的帧缓冲能否分辨两像素条纹计时。下一张首帧需颜色和尺寸匹配，稳定还需各项生效的处理就绪并保持至少 650 毫秒。beta.7 的未使用 Retouch 显示按需状态，beta.6 则等到蒙版就绪。因此稳定时间反映两版的实际工作量差异。所有对照均以同平台同组的中位数统计。

以下使用富士 Eterna 250 和 Production 颗粒。每组两次，交换新旧顺序。平移距离为图宽 30%，从移动到新位置可辨计时。返回单独计时。整幅从首次发出放大指令计时，包含中间的平移与返回。

| 平台 | 版本 | 首次适屏稳定 | 1:1 首块 | 平移至新区 | 返回原区域 | 整幅稳定 |
|---|---|---:|---:|---:|---:|---:|
| macOS | beta.6 | 8.991 | 2.543 | 10.461 | 0.138 | 17.378 |
| macOS | beta.7 | 8.289 | 3.428 | 0.560 | 0.077 | 12.983 |
| Windows | beta.6 | 15.550 | 8.735 | 42.058 | 0.274 | 92.374 |
| Windows | beta.7 | 14.615 | 8.507 | 24.099 | 0.183 | 72.778 |

Mac 两次都复用首块进程。新区域分别用了 0.63 和 0.49 秒，回看复用原纹理。Mac 颗粒首块中位数反而增加 0.89 秒。第一轮新版 4.23 秒、旧版 2.25 秒，反序后新版 2.63 秒、旧版 2.84 秒，不能认定首块提速。另一次强制延迟整幅绑定的 Mac 缓存测试走了第二进程，只计功能通过。

Windows 两次都另开进程。[额外两次诊断](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52229675932/job/161514514825)显示，图块加载只比文件时间晚约 30 毫秒，首次观察到已绘制时接收目录却已关闭。主线程此时仍在合成，直到移动后约 4.76 和 4.72 秒才进入平移调度。两个问题需要分开处理，一是从写文件就开始计时会消耗用户的反应时间，二是整幅请求尚未提交时，渲染进程本可接收下一块。诊断数据均未计入表格。

以下为 Portra 400 关闭颗粒。Mac 按旧、新、新、旧顺序，Windows 两台虚拟机分别先旧和先新。

| 平台 | 版本 | 首次适屏稳定 | 1:1 首块 | 整幅稳定 | 切下张首帧 | 切下张稳定 | 切回首帧 |
|---|---|---:|---:|---:|---:|---:|---:|
| macOS | beta.6 | 7.087 | 2.913 | 12.687 | 1.215 | 3.074 | 0.168 |
| macOS | beta.7 | 6.020 | 2.886 | 10.541 | 1.224 | 2.711 | 0.230 |
| Windows | beta.6 | 11.829 | 6.205 | 83.178 | 1.272 | 7.988 | 1.091 |
| Windows | beta.7 | 11.761 | 5.943 | 69.370 | 1.647 | 7.265 | 1.082 |

两端无颗粒整幅和下一张稳定时间缩短，但切图首帧没稳定提速。Windows 其中一对从 1.425 秒变到 2.262 秒，另一对从 1.120 秒变到 1.031 秒。Mac 回看首帧慢约 62 毫秒。16 轮对照的最终中心误差记录均为 0.000 像素，双击定位独立检查在 1 像素以内。

#### 全幅质量和稳定性

[30 次完整六节点导出](benchmarks/1.5.0-beta.7-six-node.csv)使用 4242×2828 内嵌 ICC 的 JPEG、−0.25 EV、自动美肤、水平翻转、Eterna 250 Production 颗粒和 Auto Level，输出质量 95。普通图卡允许跳过空蒙版，人像图改变人脸位置并要求蒙版实际生效。每个进程的第一张与剩余各张分别取中位数，Mac 每版每场景两进程，Windows 各一进程。

| 平台 | 输入 | 两版张数 | 旧版首张 | 新版首张 | 旧版后续 | 新版后续 |
|---|---|---:|---:|---:|---:|---:|
| macOS | 图卡 | 12 | 18.90 | 14.31 | 12.04 | 12.64 |
| macOS | 人像 | 8 | 15.40 | 16.86 | 12.35 | 12.79 |
| Windows | 图卡 | 6 | 88.55 | 102.05 | 81.44 | 86.94 |
| Windows | 人像 | 4 | 58.21 | 58.55 | 54.56 | 53.33 |

同系统、同输入下胶片浮点、JPEG 解码像素及有效人像蒙版散列全部相同，残留 EXR 均为 0。Windows 图卡首张变慢 13.49 秒，Mac 人像后续变慢约 0.45 秒。未改动导出渲染算法，样本不足以归因，需继续观察。两个系统的 64 种胶片分别开关颗粒，浮点散列均与 beta.6 匹配。线性图块与整幅对应裁片在加电平和羽化之前比较，Windows 最大绝对误差为 0，Mac 颗粒不超过 0.00000403，无颗粒不超过 0.00000236。不能据此保证别的照片和全部设置都一致。

[macOS 26.7.3 与 Blender 5.3.1](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52228790140/job/161511671008) 按新、旧、新、新加探针顺序运行压力测试。前三个进程未见警告。第四个进程第三次开始预览后，在主线程 `edited_preview._cancel` 记录之后出现 `Python context internal state bug`，共 4732 行。该回调只清除完成标记，日志顺序不能证明是它触发。工作线程探针共记录 168 次 Python 调用，均为六种节点的 `poll`。四轮均正常关闭，各完成 18 次打开和 6 张完整预览，未保存项目。Windows 同样完成一轮，未见警告。测试退出正常并不等于未出现警告。Blender 5.3.1 的计数竞争及上游修复见前文，不能把重复的警告行数当作独立崩溃次数。诊断探针会改变时序，不能据此认定只有探针才能触发。

[同机录屏指南](benchmarks/preview-comparison.md)和[离线工具](../tools/measure_preview.py)统一使用图卡、物理像素位置和视频帧时间，兼容变帧率并检查旧画面。合成视频回归通过。Linux 隔离窗口实录也发现，如果侧栏遮住取样框或条纹只闪现一帧，应保留为未确认。该次录屏没有与输入时钟同步，未作为计时结果。当前机器没有可用的 Capture One 和 Lightroom 同机基准，尚未验证达到两者水平。

### 1.5.0-beta.8 · 从首块实际显示开始计时

beta.7 在写出首块后立即计时。如果主线程忙着上传纹理，用户见到图块时可能已经错过这次机会。[92d858f](https://github.com/shawnyhu/RAW-Photo-Editor/commit/92d858f) 让主线程在第一次画出图块后的定时器回调中删除临时数组作为确认。由后台检查文件状态，绘制回调不做 I/O。为首块最多预留 700 毫秒，之后保留 320 毫秒接收平移。切图、过期、失败均清理临时文件。另在 [preview_view.py](../blender_raw/preview_view.py) 统一了 1:1 按钮和双击动作对缩放舍入误差的容限，避开弹窗、播放和其他模态工具。等待美肤画笔时按左右键不会再传给时间线。

Linux Blender 5.3.0 调试配置中，用相同 3600×2400 图卡，在前台取到文件后又人为等待 330 毫秒。旧调度启动另一个进程，平移用时 16.54 秒。新调度复用已有进程，用时 7.42 秒。返回均为 0.075 秒。两轮整幅稳定反而从 108.02 变到 124.40 秒。这个带延迟的实验只用于验证接收窗口，不能推断实际速度。

[双平台安装测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52230482824)使用 SHA-256 `0839b9728221f0f6c83f5f6e3d2abfd1518110102cdaf161aa76fa8dade5f426`，对照仍为 beta.6。[16 轮窗口数据](benchmarks/1.5.0-beta.8-preview.csv)中，每个平台的两版各跑两次颗粒和平移，对换先后顺序，再各跑两次无颗粒查焦和切图。Mac 颗粒平移中位数从 8.34 秒降至 0.74 秒，两次均为共享进程，但首块从 2.42 秒变到 3.44 秒。Windows 平移从 45.88 秒降至 28.38 秒，仍然两次都另开进程。即使解决了首块显示确认，合成期间的调度仍会延迟。这是下一次修改要解决的问题。

[macOS 15.8.3 普通窗口任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52230482824/job/161517067793) 在新版第一次 `--pan-grain` 时记录了 2284 行 Python 上下文警告，第一条已在进程日志开头，无法从它确定触发的操作。该次未开启线程探针，后续相同测试未重现。不能将 beta.7 的警告归咎于探针。该次窗口仍完成首次放大、平移、返回和整幅接管，最终中心误差记录为 0.000 像素。核对 [Blender 5.3 发布分支](https://github.com/blender/blender/blob/blender-v5.3-release/source/blender/python/intern/bpy_interface.cc#L135) 时仍为 5.3.1，计数递增在获取 GIL 之前。插件没有静音错误输出，也没有尝试替换 Blender 的锁或回调实现。

Windows 的[完整六节点导出](benchmarks/1.5.0-beta.8-six-node.csv)共 8 张，复核图卡和非空人像蒙版，胶片浮点、JPEG 解码像素和对应蒙版与同机对照相同。[Mac 26 导出与压力任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52230482824/job/161517067851) 等待 15 分钟后因没有分配到执行器而取消，无结果。此中间版本没有作为两平台验收包交付。

### 1.5.0-beta.9 · 合成期间继续处理已验证区域的平移

Windows 的 beta.7 诊断指出，主线程在等待 Reader 合成时只取回首块，平移会等到合成空闲才提交。此时首个渲染进程的等待期可能早已结束，整幅任务又尚未到达。[685113a](https://github.com/shawnyhu/RAW-Photo-Editor/commit/685113a) 在 [adaptive_preview.py](../blender_raw/adaptive_preview.py) 的主线程定时器中调用 [viewport_tile.py](../blender_raw/viewport_tile.py) 的 `during_composite`。它只使用上次核对过的配方、输入路径和绘制区域。原生渲染、导出、修订号改变或请求在途时不提交。合成期间不读取节点树，不启动子进程，错过接收时保留最后的视野需求，稍后重新校验。

[film_session.py](../blender_raw/film_session.py) 在原有等待期结束且没有其他请求时，允许空闲渲染器继续接收一块。空闲总时限 15 秒。整幅或其他图块已入队就直接结束额外等待，每 30 毫秒检查一次。没有抢占已运行的整幅扫描。[队列回归](../tests/viewport_queue.py)覆盖 2.5 秒合成、整幅请求提前到来、失去界面、取消、过期和竞争失败。在本地另用 Blender 5.3.0 调试配置及 2400×1600 图卡，人为保持合成忙碌并延迟主线程取回 1.1 秒。记录到 `offer True busy True`，两次查焦都用同一进程，完整接管后中心误差为 0.000 像素。该诊断不计入两平台速度。

[安装与渲染](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52231128450)和[键盘切图](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52231758251)使用同一个 SHA-256 为 `794928c19bce1380bcea9c6e50422d74df9ae6f1382ce173c44ca02a5799255e` 的候选包。每台机器重新安装 beta.6 作本轮基准，不能跨任务拿 beta.7 和 beta.8 的绝对时间比较。预览、导出、硬件和统计口径沿用 beta.7。Mac 颗粒测试在同一台机器先新后旧再先旧后新，Windows 用两台机器对换顺序。每个平台每个版本每种预览各两次。另跑的延迟绑定测试和调度探针不参与速度统计。

[16 轮 1:1 窗口对照](benchmarks/1.5.0-beta.9-preview.csv)中，Mac 颗粒平移中位数从 8.96 秒降至 0.65 秒，Windows 从 57.68 秒降至 6.01 秒。两端新版都两次命中已有进程，Windows 单独的调度探针也在合成期间记录到请求被接受。Mac 带颗粒首块中位数从 2.46 秒增至 3.54 秒。无颗粒切到下一张的首帧也未稳定改善，Mac 从 0.37 秒变成 1.47 秒，Windows 从 2.35 秒变成 3.42 秒。对照样本少，绝对时间受不同虚拟机负载影响。

[方向键复测](benchmarks/1.5.0-beta.9-browse.csv)在两张相同尺寸、中心颜色不同的照片间按键 12 次。两端均未误选或改变时间线。首次和此后 11 次首帧中位数分别为 Mac 0.445 和 0.160 秒、Windows 2.039 和 1.304 秒。该场景从适屏开始反复查看同两张照片，和完成放大、返回适屏再切换未打开的照片有区别。Blender 定时器每次返回 80 毫秒，实际调度可能晚于该时间。

[Windows 反序组](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52231128450/job/161519127448) 在 beta.9 首次无颗粒适屏、Reader 已就绪但 Viewer 尚未出现时开始报告 Python 上下文错误，共 15072 行。该进程完成测试并正常退出。与 Mac 的结果合看，不能把问题归因于单一操作系统、颗粒或查焦平移。所有数据记录警告行数，未将其计作崩溃。

#### Windows 显示驱动对照

[独立测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52232147393) 读取到 `D3D12 (Microsoft Basic Render Driver)`。此设备用软件执行图形命令，未被原来的 llvmpipe、softpipe 和 SwiftShader 判断覆盖。固定 Windows 虚拟机、beta.9 安装包、Vulkan 胶片处理、两张图卡和六节点栈，另开四个 Blender 进程，只将 Blender 合成器按 GPU、CPU、CPU、GPU 的顺序设置。

[48 次按键](benchmarks/1.5.0-beta.9-device.csv)中，每个进程除去首次切换后，各模式分别有 22 次观测。GPU 合成时中位数 1.5105 秒，最慢 1.552 秒。CPU 时中位数 0.261 秒，最慢 0.264 秒，等待时间缩短约 83%。该结论只适用于实测的软件显示设备。不能据此建议独显电脑改用 CPU。

#### 六节点导出与 Mac 补测

最初的 macOS 26 任务也因执行器容量不足而没有启动。[macOS 15.8.3 补测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52232639008/job/161523930836)重新验证了同一份 beta.9 和 beta.6。新、旧、新、新加探针四轮压力测试的上下文警告分别为 2842、6492、0、0 行，每轮完成 18 次打开和 6 次完整预览。旧版和新版均复现，未发生异常退出。两端的 64 种胶片开关颗粒对照一致。[16 张成片](benchmarks/1.5.0-beta.9-six-node.csv)按同系统、同输入核对胶片浮点、输出像素和适用蒙版，均与基准相同。未残留 EXR。首张和后续各只有一张样本，不能据此推断批量导出的长期变化。

### 1.5.0-beta.10 · 针对微软软件显示驱动切换预览合成器

[4b1fc7d](https://github.com/shawnyhu/RAW-Photo-Editor/commit/4b1fc7d) 仅将实测的 `D3D12 (Microsoft Basic Render Driver)` 和同名裸设备加入 [compositor.py](../blender_raw/compositor.py) 的软件显示判断。使用 Blender CPU 合成可避开这类 Windows 设备的 GPU 模拟开销。D3D12 这个名称本身不触发切换。保留原先的超大尺寸保护、硬件恢复、用户手选 CPU 和后台导出策略。未改胶片库、颗粒模型、精度或分辨率。设备测试覆盖显卡型号、用户偏好和切回硬件显示。已选 CPU 合成并不代表胶片从 Vulkan 改为 CPU。

[Windows 和 Apple Silicon 安装测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52232974437) 对比 beta.6 与本次候选包，后者 SHA-256 为 `2a88a8efa3a26d643d55abc6849ea49cc4ff861db51e9c17a3452ea78ea7832a`。两端先重现并验证相同字节，再分别安装到独立配置。设备、场景和指标沿用前文。Windows Server 2025 的 Blender 5.3.0 在新版自动使用 CPU 合成，原生胶片仍使用软件 Vulkan。Mac 使用 macOS 15.8.3、Apple Silicon 虚拟 Metal 和 Blender 5.3.1。表格以秒为单位。不同运行器之间不可据绝对时间比较软硬件优劣。

#### 查焦和翻片

[16 轮逐次窗口记录](benchmarks/1.5.0-beta.10-preview.csv)使用 3600×2400 JPEG，同一工作流每个系统、版本和场景两次，交换顺序。先看 Eterna 250 Production 颗粒，移动完整图宽的 30% 后回看。整幅稳定包含期间的平移和返回，用时均从第一次请求 1:1 起算，只有平移与返回列分别从对应移动指令起算。

| 平台 | 版本 | 首次适屏稳定 | 1:1 首块 | 平移至新区 | 返回原区域 | 整幅稳定 |
|---|---|---:|---:|---:|---:|---:|
| macOS | beta.6 | 6.984 | 2.388 | 7.052 | 0.209 | 14.898 |
| macOS | beta.10 | 7.378 | 3.626 | 0.897 | 0.082 | 13.806 |
| Windows | beta.6 | 18.750 | 10.748 | 43.686 | 0.196 | 109.466 |
| Windows | beta.10 | 14.895 | 6.314 | 4.324 | 0.075 | 74.196 |

两端四次带颗粒平移都复用渲染器，四次返回都复用原纹理。Windows 平移等待缩短约 90%，Mac 缩短约 87%。Mac 首块反而增加 1.24 秒。第一组新版 4.638 秒、旧版 2.314 秒，反序后新版 2.614 秒、旧版 2.461 秒。两个顺序下新版都更慢。首块出现后才开启的平移接收期无法解释首块之前的所有差异。需要将全幅解码、首次图块计算、合成和屏幕上传分别计时。

以下为关闭颗粒的 Portra 400，从适屏放大、返回适屏、切到另一张再切回。首帧要求图像尺寸和中心颜色匹配，稳定还要求节点处理完成且至少 650 毫秒没有改变视野。

| 平台 | 版本 | 首次适屏稳定 | 1:1 首块 | 整幅稳定 | 切下张首帧 | 切下张稳定 | 切回首帧 |
|---|---|---:|---:|---:|---:|---:|---:|
| macOS | beta.6 | 6.675 | 2.404 | 9.944 | 0.517 | 2.353 | 0.236 |
| macOS | beta.10 | 6.031 | 2.438 | 9.003 | 1.200 | 2.477 | 0.277 |
| Windows | beta.6 | 23.242 | 9.203 | 144.053 | 2.948 | 20.613 | 1.566 |
| Windows | beta.10 | 18.569 | 5.805 | 93.035 | 1.490 | 3.417 | 0.197 |

Windows 在测试机上的首次查看和切图均加快。Mac 首块接近，整幅稳定略快，但下一张首帧中位数从 0.517 秒增至 1.200 秒。两次新版分别为 1.073 和 1.327 秒，旧版为 0.765 和 0.269 秒。应优先测量预读何时开始、是否被放大打断、是否采用预读文件以及 Viewer 首次合成。不同运行器和缓存会影响结果，这两次观察不能说明所有 Mac 都有相同比例的变化。16 次完整接管的焦点漂移均记录为 0.000 像素。

[另一组 24 次方向键输入](benchmarks/1.5.0-beta.10-browse.csv)直接从适屏状态开始。每台机器在两张图之间交替按 12 次，等待上一次稳定后再按下一次。首次切换时可能已有相邻预读，后续 11 次为两张都查看过的情形。每次核对目标照片、中心颜色和时间线帧号。定时器采样间隔至少 80 毫秒。此项不代表连续翻看 12 张新照片时的延迟。

| 平台 | 首次切换 | 后续中位数 | 后续最慢 |
|---|---:|---:|---:|
| macOS | 0.519 | 0.160 | 0.178 |
| Windows | 0.302 | 0.215 | 0.226 |

#### 渲染和稳定性

[16 张全幅输出](benchmarks/1.5.0-beta.10-six-node.csv)沿用 4242×2828 带 ICC 的图卡和人像、−0.25 EV、自动美肤、水平翻转、富士 Eterna 250 Production 颗粒、Auto Level 和 JPEG 质量 95。旧版和新版各一个进程，每进程两张。首张和后续都是单次值。

| 平台 | 输入 | 两版张数 | 旧版首张 | 新版首张 | 旧版后续 | 新版后续 |
|---|---|---:|---:|---:|---:|---:|
| macOS | 图卡 | 4 | 13.72 | 11.02 | 10.96 | 9.77 |
| macOS | 人像 | 4 | 10.84 | 10.63 | 10.50 | 9.85 |
| Windows | 图卡 | 4 | 67.23 | 70.56 | 65.40 | 66.41 |
| Windows | 人像 | 4 | 129.75 | 129.15 | 135.48 | 117.00 |

Windows 普通图卡首张慢 3.33 秒，后续慢 1.01 秒。其他三组两张都较快。不能据单次值宣称批量导出有普遍提速。按平台和输入编号逐项对照，所有配对的胶片浮点、最终 JPEG 解码像素和适用的人像蒙版 SHA-256 均一致，未留下 EXR。两端 64 种胶片分别开关颗粒，所有浮点散列与 beta.6 一致。Auto Level 和羽化前的线性图块与相同位置全幅裁片相比，Windows 最大绝对误差为 0，Mac 颗粒三处最大值为 0.00000403 以内，无颗粒两处为 0.00000236 以内。最终成片始终走整幅路径。

[Mac 窗口及渲染任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52232974437/job/161524962581)计 35 个进程，Windows 六组计 56 个，含两版对照。91 个进程均正常退出，检查输出未发现 Python 上下文警告。Mac 对候选包跑了一轮普通压力测试和一轮带探针测试，Windows 另跑一轮普通压力测试。每轮均打开照片 18 次，完成 6 张完整预览、Retouch 和 Film 各 6 次快照，无崩溃和项目保存。beta.7 至 beta.9 和旧版的复现记录仍然有效，尚无依据宣布 Blender 5.3 的竞争问题已消失。

#### 外部可复核性

[公开参考](benchmarks/public-preview-evidence.md)列出 Capture One 预览生成数据、Adobe 文档及 Puget Systems 的 Lightroom Classic 原始测试项。它们和本轮的计时起止、硬件或图像不同。[同机工具](benchmarks/preview-comparison.md)可复核其他软件实际显示的条纹与切图颜色。录屏图卡使用左横右竖的两组条纹，避免将遮挡解除后返回的旧画面计为刚完成的新区域。内部对照仍沿用原先两处竖纹的图卡，生成文件哈希与 beta.6 一致。用测试包的 JPEG 片段制作 H.264 模拟录像，放大、移动、返回和双向切图均命中预设帧，另通过变帧率、单帧闪现、掉帧、越界和旧图卡回归。模拟录像仅验证计时工具。尚缺同机、同素材、同输入事件的 Capture One 和 Lightroom 实测，也未验证消费级独显、所有 RAW 机型与超出平移预算的图像。

### 2026-12-28 · 1.5.0-beta.11 · 预读、颗粒图块和连续查焦

[ac5c994](https://github.com/shawnyhu/RAW-Photo-Editor/commit/ac5c994) 从 beta.10 的两项退步入手。Mac 首次放大较慢，退出放大后查看相邻照片也常要重读。单看旧测试里 Reader 出现的时刻，无法区分预读从未启动、读到一半被取消、缓存命中后等待 Viewer 三种情况。

#### 相邻 JPEG 和首次放大

- [gallery_prefetch.py](../blender_raw/gallery_prefetch.py) 启动相邻预读时会清掉请求。放大抢占了解码进程，但没有重新选择照片，后面一直空闲也不会再预读。去掉测试里人为触发的第二次选择便能复现。现在只对被前台打断的任务再试一次，前台空闲 650 毫秒后重新核对筛选、浏览方向、当前照片和解码参数。选中正在预读的照片时交给前台使用。失败、超时、换成另一张或第二次中断均停止。预读仍只暂存一张，像素和元数据与实际选择后的常规解码一致。
- [worker.py](../blender_raw/worker.py) 与 [raw_backend.py](../blender_raw/raw_backend.py) 仅为原尺寸 JPEG 预览降低无损 ZIP 压缩级别。保留浮点处理、测光网格、白平衡和全幅缓存键。导出可以命中同一份无损缓存。Linux 2400×1600 合成 JPEG 预热后交替 12 组，处理时间中位数从 0.490 秒降至 0.329 秒，含读回从 0.575 秒降至 0.420 秒。此样本的缓存从 28,572,877 增至 30,502,508 字节，增加 6.75%。这项只测解码进程内的处理。新回归测试逐位核对浮点样本和测光元数据。
- [viewport_tile.py](../blender_raw/viewport_tile.py) 在确有原尺寸请求且已有空闲 Film 子进程时发送准备标记。子进程可利用全幅解码时间准备图块设备。没有增加渲染进程。第一个有效画面仍需通过原有的场景、画幅、配方和视图校验。另用 `--trace-pan` 分段计时，专门的探针结果与常规测试分开统计。beta.11 的探针在第一次计时器让出后接入，可能错过启动时刻，缺失的列留空。
- [film_tile.py](../blender_raw/film_tile.py) 将 Production 染料层的固定 64 像素外扩改成保守上界。层密度与颗粒数中的层占比相消，最大单粒密度受总密度、各通道和各层颗粒面积以及像素间距约束。[曲线检查](../tests/film_density_bound.py) 读取全部 64 种胶片，最大通道上界为 5.219006。实现按 16 加最多 1 的密度底值计算，再保留至少 16 像素。参数不全、未启用子层或接近 Metal 微结构滤波阈值时保留 64 像素。DIR 的四倍标准差外扩、最终模糊、羽化、颗粒坐标和成片路径均未改。图块读回仍以完整视野的黑白点为基准。

#### 比较同组照片

[preview_view.py](../blender_raw/preview_view.py)、[edited_preview.py](../blender_raw/edited_preview.py) 和 [gallery.py](../blender_raw/gallery.py) 共同实现 **Keep 1:1 Focus**。图钉仅在照片工作区显示，默认关闭。开启后，方向键保留可见区域中心的归一化位置和 1:1 缩放。连续按键只沿用原先的查焦意图，等待新 Reader 对应的已合成画面，不能凭相同尺寸认定已经换图。裁切、反射、画幅不兼容、暂停 Film、调试 Viewer 或手动取消锁定均回到适屏。直接点相册仍按原行为打开。它不追踪移动主体。

最初把 Fit 的中心假定为 (0.5, 0.5)，两次切换后已有 1.403 像素偏移。Blender 的 Fit 实际居中在像素中心，修正半个预览像素并计入侧栏后，[窗口用例](../tests/viewer_keep_focus_ui.py) 在 Linux 的 1200×850 和 1251×813 窗口均不超过 0.003 像素。另用 [六节点测试](../tests/adaptive_preview_ui.py) 的 `--pinned` 模式交替查看 1920×1280 的两张照片，首次打开另一张和随后五次重访分开记录，核对完整 Viewer 的尺寸、颜色、位置、解码键和时间线。这里的首次完整画面时间不等于看到第一块细节的时间。

[beta.11 对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52236030241)与[锁定查焦补测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52236308064)的安装包 SHA-256 为 `749a0c1115576086bf3cd2e744c40f032180b7d76a47ac12346e3b98e0fff2db`。原始数据分为[预览](benchmarks/1.5.0-beta.11-preview.csv)、[分段诊断](benchmarks/1.5.0-beta.11-trace.csv)、[方向键](benchmarks/1.5.0-beta.11-browse.csv)和[完整导出](benchmarks/1.5.0-beta.11-six-node.csv)。Windows 两次普通切换中，beta.10 均未找到下一张已暂存的照片，beta.11 均在中断重试后命中。切到下一张首帧的中位数从 1.296 秒降至 0.392 秒。开启锁定时，Mac 首次看到另一张的全尺寸结果为 3.943 秒，重访中位数为 0.775 秒。Windows 分别为 13.135 秒和 0.533 秒。

#### beta.11 回归和未决问题

Mac 在普通切换中，从按键到下一张首帧的中位数由 0.712 秒降至 0.259 秒。两轮新版均已有暂存文件，没有触发重试，旧版命中一次。带颗粒首次放大在 Windows 从 5.005 秒降到 4.605 秒，但 Mac 两个顺序均变慢，中位数从 2.343 秒增至 2.926 秒。Mac 额外一组分段诊断的方向相反，旧版 2.776 秒，新版 2.074 秒。每次的硬件负载和缓存条件不完全相同。不能将单组探针的差值作为实际收益。两端的图块切到全幅后，记录的焦点漂移均为 0.000 像素。

两个平台分别核对 64 种胶片的颗粒开关，浮点输出与 beta.10 相符。16 张导出按同系统和输入配对，胶片浮点、JPEG 解码像素与适用的蒙版散列一致，临时 EXR 残留为零。Mac 图卡首次导出从 9.68 秒增加到 17.73 秒，后续一张从 9.31 秒增加到 14.51 秒。人像首张只增加了 0.28 秒，后续一张缩短 0.66 秒。没有修改正式导出的处理流程，需要在后续同机对照中继续观察这种波动。

[逐进程记录](benchmarks/1.5.0-beta.11-checks.csv)共 104 次，含对照。Windows 一项提前放大未通过，详见下节。Mac 提前放大和带探针压力测试分别记录 768 和 6530 行 Python 上下文警告，均正常退出。后者记录到 179 次工作线程调用，均来自六种节点的 `poll`，首条警告之前最后一次记录为 Reader 的 `poll`。这不证明某一个节点独自触发。警告行数也不能当作独立故障数。复查 [Blender 5.3 分支](https://github.com/blender/blender/tree/blender-v5.3-release)时，最新发布仍是 5.3.1。关于 [GIL 计数修复](https://github.com/blender/blender/commit/9d682848c12243d88dfc419f17b1321b3f865050)和裸宿主复现见 beta.5 的记录。

### 2026-12-28 · 1.5.0-beta.12 · 首次合成期间放大与线性 DNG 的实际尺寸

[337b38e](https://github.com/shawnyhu/RAW-Photo-Editor/commit/337b38e) 处理两项额外测试发现的问题。

1. [Windows 提前放大](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52236030241/job/161534560967)时，beta.11 的 5 秒等待上限早于第一轮 Film 扫描结束。第 8.653 秒已出现原尺寸 Viewer，但胶片结果还未就绪。第 63.341 秒才通过完整稳定检查，期间没有绘出应有的局部胶片图块，因此测试判为失败。解码仍可与适屏扫描并行。现在只允许同一节点正在运行的交互式正式扫描延长等待，最多从调度到期起等 25 秒。排队、无关任务、草稿、退出的进程均不能延长。适屏完成后重新核对最新的照片、参数和视野再绑定。超时仍可回到整幅路径。
2. [原片测试](../tests/film_tile_raw.py)先核对适屏 EXR 记录的原始长边，再比较两种颗粒外扩。实拍线性 RGB DNG 在 LibRaw 中没有 CFA，打开半尺寸选项仍得到 3840×2160。旧逻辑假定一定缩小了一半，记录了 7680，导致查焦放大两倍。现先判断解码结果是否已经等于原始长边，再处理半尺寸、奇数传感器及未知几何。仅更新常规 DNG 自适应预览的缓存标记，完整显影请求与 Apple RAW 路径保持原样。

#### 私有原片检查

在 Linux Blender 5.3.0 隔离配置中用测试版 LibRaw 桥接库和 Vulkan 软件后端复测。原片未提交仓库。下表的显示宽度由窗口视野换算得到。查焦使用 Reader 与 Developer，另在原尺寸浮点底图上对照 Eterna 250 Production 新旧图块。两项与下文装包后的六节点测试分开。

| 输入 | 实际尺寸 | 1:1 显示宽度 | 定点偏差 | 图块输入尺寸变化 | 两处最大绝对差 |
|---|---:|---:|---:|---|---:|
| Sony HQ ARW | 7008×4672 | 7007.999 | 0.499 px | 1535×1403 → 1439×1307 | 0 |
| 线性 DNG | 3840×2160 | 3840.000 | 0.500 px | 1129×997 → 1033×901 | 0 |

两张都能再次双击回到适屏。视区为 406×274，分别检查归一化位置 (0.57, 0.41) 和 (0.01, 0.98)。相同可见图块的输入像素分别减少约 12.7% 和 17.3%。新旧外扩的浮点输出完全相同。该比例指减少的处理面积，不能直接换算为延迟收益。

#### 装包后的双平台对照

[测试任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52237231724)在每台机器安装前核验同一对 ZIP。Windows Server 2025 x64 使用 Blender 5.3.0 和软件图形驱动，CPU 负责合成。macOS 15.8.3 arm64 使用 Blender 5.3.1 和虚拟 Metal。均为托管测试机。两个平台分别比较版本，不用它们的绝对耗时推断实际工作站之间的差异。

| 版本 | 安装包 SHA-256 |
|---|---|
| 1.5.0-beta.10 | `2a88a8efa3a26d643d55abc6849ea49cc4ff861db51e9c17a3452ea78ea7832a` |
| 1.5.0-beta.12 | `39390e506b3326e5a0f7c926397c367d60a9023c9533629ef43542d865211c78` |

[预览记录](benchmarks/1.5.0-beta.12-preview.csv)使用 3600×2400 的两张 JPEG，各有 Reader、Developer、Retouch、Transform、Film Simulation 和 Auto Level。两种胶片各按相反顺序跑两轮，表中为中位数，单位为秒。首次放大从发出 1:1 操作算到绘制后能分辨目标条纹。平移从发出操作算到新区域可辨，距离约为图宽的 30%。整幅稳定从 1:1 操作起算，带颗粒时包含平移与返回。稳定时间含至少 0.65 秒的连续检查。切图首帧要求 Viewer 尺寸和目标颜色均正确，尚不要求全部处理完成。另有[调度探针](benchmarks/1.5.0-beta.12-trace.csv)，单次记录不计入中位数。

**Eterna 250 与 Production 颗粒**

| 平台 | 版本 | 首次适屏稳定 | 1:1 首块 | 平移至新区 | 返回原区域 | 整幅稳定 |
|---|---|---:|---:|---:|---:|---:|
| macOS | beta.10 | 7.583 | 3.236 | 0.638 | 0.088 | 13.994 |
| macOS | beta.12 | 7.732 | 3.926 | 0.626 | 0.077 | 15.465 |
| Windows | beta.10 | 14.236 | 5.911 | 4.099 | 0.083 | 70.797 |
| Windows | beta.12 | 14.165 | 5.365 | 3.599 | 0.080 | 69.340 |

两端 1:1 整幅接管时的焦点漂移均为 0.000 像素。Windows 带颗粒首块在两轮中都更快。Mac 首轮新版先运行，首块耗时 4.740 秒，旧版 2.965 秒。第二轮旧版先运行，首块 3.506 秒，新版 3.112 秒。Mac 连续两个候选版的中位数都高于各自的 beta.10 对照，需要查明首次图块的解码与 Film 竞争。独立探针中，Mac 从放大到提交图块增加了 0.211 秒，提交至观察到文件反而缩短约 0.023 秒。单次分段不足以证明因果。

**Portra 400 关闭颗粒**

| 平台 | 版本 | 首次适屏稳定 | 1:1 首块 | 整幅稳定 | 切下张首帧 | 切下张稳定 | 切回首帧 |
|---|---|---:|---:|---:|---:|---:|---:|
| macOS | beta.10 | 6.295 | 2.699 | 9.862 | 1.405 | 2.658 | 0.182 |
| macOS | beta.12 | 6.162 | 2.843 | 10.875 | 0.350 | 1.732 | 0.246 |
| Windows | beta.10 | 19.597 | 5.766 | 92.103 | 1.702 | 3.109 | 0.193 |
| Windows | beta.12 | 19.066 | 5.607 | 99.562 | 0.404 | 1.902 | 0.196 |

经过放大和缩回后切到另一张照片，两个平台合计四轮均成功重试并命中预读文件。旧版四轮未命中。切到下一张的首帧等待缩短约四分之三。切回和整幅稳定并未同步加快。Windows 新版两轮的整幅稳定分别为 91.250 和 107.875 秒，机器负载差异会影响均值。另测首次适屏仍在处理中立即放大，Mac 和 Windows 分别在 5.354、19.121 秒读到目标图块，11.707、104.659 秒通过整幅稳定检查，均保留查焦位置。beta.11 的提前放大失败在这次取样中未重现。

**方向键浏览**

[按键记录](benchmarks/1.5.0-beta.12-browse.csv)使用同一窗口的左右方向键。适屏指 3600×2400 输入先后看 12 次，锁定指 1920×1280 输入先后看 6 次。计时到 Viewer 首次出现正确照片的目标尺寸与颜色。锁定位置最终误差最大为 0.0084 像素。

| 平台 | 版本 | 模式 | 第一次切换 | 重访中位数 | 重访最慢 |
|---|---|---|---:|---:|---:|
| macOS | beta.10 | 适屏 | 0.513 | 0.209 | 0.330 |
| macOS | beta.12 | 适屏 | 0.487 | 0.252 | 0.439 |
| Windows | beta.10 | 适屏 | 0.342 | 0.210 | 0.246 |
| Windows | beta.12 | 适屏 | 0.960 | 0.198 | 0.221 |
| macOS | beta.12 | 锁定 1:1 | 4.095 | 0.500 | 0.871 |
| Windows | beta.12 | 锁定 1:1 | 7.158 | 0.354 | 0.405 |

直接按键与先查焦再切图给预读留下的时间不同。Windows 第一次按键等待变长，Mac 适屏重访也稍慢。不能把有预读的改善推广到所有切图操作。这些数据和[外部公开数据](benchmarks/public-preview-evidence.md)的起止事件及机器配置不同，仍缺少同机同图的跨应用实测。

**完整六节点导出**

[16 张渲染记录](benchmarks/1.5.0-beta.12-six-node.csv)使用 4242×2828、带 ICC 的 JPEG、Eterna 250、Production 颗粒和 JPEG 质量 95。每个版本在每个平台导出同一图卡两次，再用两张不同的人像输入检查美肤。图卡先测旧版，人像先测新版。下表为每次耗时，单位为秒。

| 平台 | 输入 | 两版张数 | 旧版首张 | 新版首张 | 旧版后续 | 新版后续 |
|---|---|---:|---:|---:|---:|---:|
| macOS | 图卡 | 4 | 15.14 | 12.17 | 9.81 | 8.91 |
| macOS | 人像 | 4 | 8.59 | 9.64 | 9.58 | 8.29 |
| Windows | 图卡 | 4 | 67.62 | 68.06 | 61.63 | 66.26 |
| Windows | 人像 | 4 | 127.86 | 128.17 | 116.87 | 116.36 |

每对同平台同输入的胶片浮点、JPEG 解码像素和适用的人像蒙版摘要均匹配，临时 EXR 残留均为零。两个平台也分别核对了 64 种胶片的颗粒开关，均无浮点差异。不能据这次测试保证所有参数下结果相同，或认为导出整体提速。

**稳定性与宿主上下文**

[逐进程记录](benchmarks/1.5.0-beta.12-checks.csv)包括主测试和[额外的 Windows 对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52239081315)，Windows 64 次和 Mac 42 次全部正常退出。其中新版 87 次，旧版对照 19 次。[离线检查脚本](../tests/preview_records.py)可以核对记录和安装包，beta.11 的记录仍会按预期报出一次失败。

- Mac 新版 33 次均未出现 Python 上下文警告。压力测试带探针时记录到 177 次工作线程调用，来自六种节点的 `poll`。旧版适屏按键测试在第一张适屏期间开始报告，共 2995 行。
- Windows 新版无探针压力测试在第 5 轮开始出现相同警告，共 4367 行。额外同机对照中，每版均打开照片 18 次，完成 6 张预览，工作线程分别调用六个节点的 `poll` 各 34 次，合计每版 204 次。两版的 `composite_pre` 都为空，均没有重现警告。
- 测试没有观察到崩溃。重现的警告与 Blender 5.3 已知的上下文计数问题相符，不能逐条归因，也没有证据表明已彻底消失。未过滤或屏蔽任何警告。

#### 恢复查焦位置的时间

在隔离 Linux 窗口用[主线程探针](../tests/switch_probe.py)测量两张 1920×1280 图像的切换，开启六个节点。首次切到第二张后，再交替切换五次。每次重访都只有一次完成合成的回调，没有重新启动 Film，也没有取消合成。第一次对照中，打开照片的主线程调用中位数为 6.83 毫秒，合成完成回调的起点为 476.95 毫秒。缩略图提交在 840.64 毫秒才开始，晚于观察到目标图像。

在临时配置中尝试在新照片合成后立即重新调度查焦，而不等待下一次轮询。按原版、实验、实验、原版依次运行，以下是各五次重访的中位数。前两列从不同事件计时，不能简单相加。

| 运行顺序 | 打开照片到合成回调开始 | 回调退出到恢复视野开始 | 按键到 Viewer 具有目标像素 |
|---|---:|---:|---:|
| 原版 | 477 ms | 127 ms | 600 ms |
| 实验 | 742 ms | 0.07 ms | 888 ms |
| 实验 | 571 ms | 0.29 ms | 685 ms |
| 原版 | 661 ms | 162 ms | 802 ms |

实验能减少合成后的计时器等待，未显示稳定的端到端收益。没有把更改纳入安装包。部分重访在看到新照片后才恢复中心位置，因此[窗口用例](../tests/adaptive_preview_ui.py)补充了 `aligned` 记录。第 4 轮原版首次读到目标像素和确认位置的中位数分别为 802、911 毫秒。另一次实验为 656、674 毫秒。两者同时受到合成耗时波动和窗口轮询影响。下一步应优先检查首张解码、Film 处理和重新合成的耗时，再考虑调整定时器。以上探针只用于排查，不计入 Windows 和 Mac 的计时表。

### 2026-12-28 · 1.5.0-beta.13 · 预览尺寸变化、切图取消和查焦计时

[实现 09cf944](https://github.com/shawnyhu/RAW-Photo-Editor/commit/09cf944) 保留导出路径，集中处理交互式预览。要判断切图是否更快，需要分别看第一次能认出照片、焦点附近出现真实细节、整幅 Viewer 更新和视野恢复四个时点。

#### 修改及风险

- 旧版在适屏、滑杆草稿、图块和全尺寸预览间切换时会反复创建设备和管线。[预览进程](../blender_raw/film_session.py)串行使用一个[原生预览会话](../blender_raw/spektrafilm_engine.py)。同一帧可跨尺寸复用设备和管线。换帧、失败或会话结束会重建或释放。平移结束后重新检查是否有整幅任务，已有任务可以省掉一次 30 毫秒轮询。导出仍要求帧号、尺寸、原生配方全部相同才复用。
- 早期 Metal 实验从大尺寸切回小时，最大像素差曾达到约 0.016。[原生桥接](../blender_raw/vendor/spektrafilm/photo_bridge.mm)依赖原有的逐帧资源回收，成功同步读回后释放中间纹理，失败则丢弃会话。[Metal 高斯模糊对象](../blender_raw/vendor/spektrafilm/metal_pipelines.py)按取整后的半径索引，实际构造用未取整值，尺寸变化时现在清空这类缓存。保留原有内存保护和着色器。
- [预览解码](../blender_raw/adaptive_preview.py)改为在同一缓存卷下单独暂存。切图、重置或开始导出时取消失效任务，确认退出后再让下一个任务占用进程位置。只有未取消且目标不存在时才提交。旧照片失败不会让新照片等待 30 秒。测试包含取消、解码器退出、已有缓存和临时文件清理。
- [交互式 Film EXR](../blender_raw/film_backend.py)在完整预览中使用 ZIP 级别 1。浮点通道保持 32 位，草稿和导出沿用原有写法。隔离 Linux Blender 5.3.0 中用[读写测试](../tests/film_preview_exr.py)交替运行 12 对。1920×1280 的六节点图卡写入中位数由 161.81 降至 122.97 毫秒，含读回由 198.33 降至 159.09 毫秒。文件由 20,610,324 增至 21,433,819 字节，增幅约 4%。另做了 12 对带负值、超出显示范围和半透明像素的合成图。两组读回比特均与输入一致。此项排除了渲染和界面等待。

[原生库构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52240415239)核验了 arm64 和临时签名。Windows 先用相同工具链和旧桥接代码重建 DLL，摘要与 beta.12 相同，再替换桥接实现。以下为本轮文件的 SHA-256。

| 文件 | SHA-256 |
|---|---|
| beta.12 对照安装包 | `39390e506b3326e5a0f7c926397c367d60a9023c9533629ef43542d865211c78` |
| beta.13 测试安装包 | `3c5419d7f9f18253c4ea7245b2123389ce94a29c43398a6e70ad87956dfb88e4` |
| libphoto_film.dylib | `b8fc14ca2285dee798a14015ee5ecfef5aa7ea428b279dcd48561e466946dc28` |
| photo_film.dll | `50ff662d24762c92f06e938e6951f52f04df2086d3de4da42cd66b4def78556d` |

#### 原片与查焦探针

Linux 仅用于诊断，使用本地编译的 LibRaw 和软件 Vulkan。用[原片测试](../tests/film_tile_raw.py)复核 Sony HQ ARW 7008×4672 与线性 DNG 3840×2160。在同一个预览会话先后处理不同外扩的图块，比较 Eterna 250 Production 在画面内部及近角落的 406×274 区域，两张图四处最大浮点差均为 0。原片与个人缓存没有放入公开仓库。

[窗口用例](../tests/adaptive_preview_ui.py)新增 `--pinned-detail`。锁定 1:1 后按方向键，只有目标图有两像素条纹。绘制后读取窗口中央的 48×4 像素，检查间隔两个像素的亮暗差，再单独检查 Viewer 的对应区域。这样可排除旧照片、未恢复的适屏图和只更新了尺寸的空画布。Linux 上按旧、新、新、旧顺序测试。首次切到第二张的局部条纹分别在 4.417、4.897、4.734、4.878 秒出现，整幅 Viewer 具有目标像素分别要 14.725、15.250、15.357、15.955 秒。两版均提前看到局部细节，这四轮没有显示新版提速。

[锁定查焦的双平台补测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52242710337)采用相同的旧、新、新、旧顺序。每个版本两次，单位为秒。下表只计首次切到第二张照片。[逐次数据](benchmarks/1.5.0-beta.13-detail.csv)与后面的普通按键用例分开，两组图卡略有不同。

| 平台 | 版本 | 可辨图块 | 原尺寸 Viewer | 视野归位 |
|---|---|---:|---:|---:|
| macOS 26.7.3 | beta.12 | 1.073 | 2.641 | 2.710 |
| macOS 26.7.3 | beta.13 | 1.074 | 2.324 | 2.325 |
| Windows | beta.12 | 2.337 | 7.430 | 7.506 |
| Windows | beta.13 | 2.329 | 7.279 | 7.319 |

两端用户都能提前看到局部图块。比较版本时，首块几乎没有变化。Mac 第一轮新版在按方向键之前的首次放大阶段开始出现 Blender Python 上下文警告，累计 2143 行。四轮均完成预期的六次按键和位置检查。

#### Mac 大小图交替

[独立测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52241436821)在 macOS 15.8.3 arm64 的虚拟 Metal 设备上运行。每个版本在同一批次中按 1536×1024、6102×4068、小、大、小的顺序处理五张六节点图卡。[十张记录](benchmarks/1.5.0-beta.13-mixed.csv)中每次生成预览与导出使用相同的 Film 输入，两个渲染器独立。大图有 24,822,936 像素。两版均按 0、1、0、1、0 自动切换内存保护。所有预览和导出的胶片浮点摘要相同，同尺寸两版 JPEG 解码像素一致。节点组和场景数保持不变，第二张之后图像数保持为 4，无 EXR 残留。

| 版本 | 创建 / 复用次数 | 小图 1 | 大图 1 | 小图 2 | 大图 2 | 小图 3 |
|---|---:|---:|---:|---:|---:|---:|
| beta.12 | 5 / 0 | 2.135 | 27.488 | 0.602 | 21.019 | 0.465 |
| beta.13 | 1 / 4 | 0.820 | 29.184 | 0.359 | 27.204 | 0.404 |

以上为独立预览调用的秒数，不含 Viewer。新版三次小图用时缩短，两次大图分别慢约 6% 和 29%。同一版本第二次大图均未进一步变慢。运行顺序固定为旧版在前，且本用例让两套渲染器交替占用同一设备。不能据此判定长批次的减速问题已解决，常规导出另测。

#### 适屏、查焦与整幅输出

[主测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52241030948)与上面的两组补测使用相同安装包。Windows Server 2025 x64 托管机运行 Blender 5.3.0、软件 Vulkan 和 CPU 合成，Mac 主测试机运行 macOS 15.8.3 arm64、Blender 5.3.1 和虚拟 Metal。首次排队没有分配到 Apple Silicon 机器，重试后完成。只统计实际启动的 Blender 进程。GitHub 重试复制的已完成任务按原始执行统计一次。

[窗口对照](benchmarks/1.5.0-beta.13-preview.csv)沿用 beta.12 的六节点、3600×2400 JPEG、两次相反顺序取中位数。表中单位为秒，整幅稳定包含至少 0.65 秒的稳定检查。开启 Production 颗粒时包含一次平移和一次返回。未测的项目留空。[分段计时](benchmarks/1.5.0-beta.13-trace.csv)带有探针，单独记录。

| 平台 | 胶片 | 版本 | 适屏稳定 | 1:1 首块 | 平移到新区域 | 返回 | 整幅稳定 | 切下张首帧 |
|---|---|---|---:|---:|---:|---:|---:|---:|
| macOS | Eterna 250 颗粒 | beta.12 | 7.100 | 3.155 | 0.587 | 0.119 | 14.954 | |
| macOS | Eterna 250 颗粒 | beta.13 | 7.453 | 3.253 | 0.754 | 0.102 | 14.110 | |
| Windows | Eterna 250 颗粒 | beta.12 | 8.530 | 4.024 | 2.647 | 0.087 | 51.022 | |
| Windows | Eterna 250 颗粒 | beta.13 | 9.870 | 4.120 | 2.613 | 0.115 | 55.421 | |
| macOS | Portra 400 无颗粒 | beta.12 | 7.543 | 3.050 | | | 10.788 | 0.518 |
| macOS | Portra 400 无颗粒 | beta.13 | 6.897 | 2.170 | | | 9.502 | 0.579 |
| Windows | Portra 400 无颗粒 | beta.12 | 11.900 | 4.391 | | | 69.085 | 0.647 |
| Windows | Portra 400 无颗粒 | beta.13 | 12.230 | 4.470 | | | 69.188 | 0.230 |

[独立方向键测试](benchmarks/1.5.0-beta.13-browse.csv)各有 12 次适屏切图和 6 次锁定 1:1 切图。适屏时 Windows 首次按键由 0.247 变为 0.410 秒，重访中位数由 0.212 变为 0.215 秒。Mac 分别由 0.479 变为 1.059 秒和由 0.248 变为 0.253 秒。不能把放大后再切图的收益套用到直接浏览。锁定 1:1 再访时，按键到照片与中心位置都正确的中位数在 Windows 为 0.434 → 0.433 秒，Mac 为 0.426 → 0.797 秒。这一轮 Mac 的重复查焦明显变慢，仍需复核预读、合成和视野恢复。

[跨尺寸检查](benchmarks/1.5.0-beta.13-geometry.csv)每端八次，包含尺寸缩小、单轴调整、转置、改胶片、换帧和回到原图。每端创建两次、复用六次，均与逐张独立渲染的浮点值逐位相同。两端还分别完成 64 种胶片的颗粒开关对照和 15 次导出会话检查。[16 张独立六节点输出](benchmarks/1.5.0-beta.13-six-node.csv)沿用 4242×2828 嵌入 ICC 的 JPEG、Eterna 250、Production 颗粒和质量 95。同平台逐张对照胶片浮点、JPEG 解码像素和两张人像的皮肤蒙版摘要，均匹配。

[123 次进程检查](benchmarks/1.5.0-beta.13-checks.csv)含 25 次旧版对照，均正常退出。Windows 70 次无上下文警告。Mac 53 次中，旧版的锁定浏览和无颗粒预览分别出现 2344、1905 行，另一次为上文 macOS 26 的新版补测。新版 Mac 压力探针记录 173 次工作线程 Python 调用，未触发警告。结合 beta.5 记录的 Blender 5.3 GIL 计数问题，仍应分别记录执行次数、警告行数、异常退出和实际画面，不可用任何一个指标替代其余指标。

### 2026-12-28 · Windows 颗粒裁片的计算范围与分块接缝

#### 从探针到验证包

在 Windows 上，beta.13 [分段记录](benchmarks/1.5.0-beta.13-trace.csv)中第一次 1:1 约 0.65 秒发出 Film 请求，3.98 秒发现结果，4.02 秒绘出。主要成本在生成图块。Vulkan 的 `SpektraDir.comp` 每轴至多访问 256 像素或三倍标准差，取较小者并向上取整。核心和三路尾部滤波读取相同输入。Production 裁片保留原图的物理间距，可以按最大半径再多保留两个像素。其他路径仍保留原有余量，包括 Metal 的 MPS 高斯滤波。

在 Linux 软件 Vulkan 上，固定 406×274 观察区，Sony HQ ARW 中央计算范围从 1439×1307 减至 1063×931，DNG 从 1033×901 减至 913×781。按原、新、新、原顺序计算，前者两组中位数为 11.29 → 5.51 秒，后者为 3.55 → 2.97 秒。首次脚本错误地要求实拍暗角跨度大于 0.05。复查其最小值约 0.0005，最大值约 0.0099，改为检查有限且非常量，仍要求逐位相同。中心和角落均通过。没有将这些时间并入正式窗口对照。

[Windows 隔离实验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52243474172)用 beta.13 临时替换预览裁片规划。首次放大 4.945 → 5.200 秒，新区域平移 2.778 → 2.278 秒。再次用[独立安装的 beta.14](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52244644512)和 beta.13 在两台 Windows 机器上交换先后顺序，各四次。首次放大 6.527 → 5.725 秒，平移 4.355 → 3.603 秒。Mac 没有启用此分支。[42 次执行](benchmarks/1.5.0-beta.14-checks.csv)均正常退出，Mac 压力测试完成第二张后开始出现上下文警告，共 4437 行。[窗口数据](benchmarks/1.5.0-beta.14-preview.csv)和[六节点输出](benchmarks/1.5.0-beta.14-six-node.csv)仅用作中间验证。

#### 在整幅渲染中复现问题

检查外扩时发现另一层分块。Windows 的原生桥接在像素数超过 2048×1024 时启用 Vulkan 内部分块。每块原本只为颗粒留 64 像素。乳剂层和微结构分别滤波后合成，最终密度还要再次滤波。第一阶段需要两路半径中的较大值，再加上最后一层的半径。让每个滤波器各自都不超过 64 像素，仍然不能保证合计不超过 64。

1. 在 Linux 软件 Vulkan 下强制对比内部切块与整幅处理。输入 800×96，原图长边 7008、8000，Standard 8、颗粒面积 5。保留其余默认模糊参数时，Ektar 100、Portra 400、Eterna 250 都没有差异。
2. 长边 7008，将预设中的 `grainFinalBlurUm` 设为 25，`grainBlurDyeCloudsUm` 设为 10。把暗部和亮部交界放在 x=512 时，差异集中在 x=480 至 543。三种胶片最大绝对差依次为 0.002291、0.003010、0.002405。这是特殊配方，不能推广到默认颗粒设置。
3. [beta.15 临时保护](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52245640949)在可能超出内部边距时等待整幅预览。随后用 7008×300 浮点输入实际触发导出内部分块。Eterna 250 在这种配方下与整幅计算的最大差为 0.013262，常规模糊设置下为 0。单独回退到整幅预览仍然经过同一个内部切块器，因此最终没有沿用这个回退方案。beta.14 和 beta.15 是开发中的测试包，没有发布为正式版。

beta.15 与 beta.13 的 [42 次检查](benchmarks/1.5.0-beta.15-checks.csv)都正常退出，没有上下文警告。保留[窗口数据](benchmarks/1.5.0-beta.15-preview.csv)和[六节点记录](benchmarks/1.5.0-beta.15-six-node.csv)供复查。不同轮次使用不同托管机器，只在同一任务内比较两个版本。

#### 1.5.0-beta.16 的修正

[实现 76e39d6](https://github.com/shawnyhu/RAW-Photo-Editor/commit/76e39d6) 保留[Windows 裁片优化](../blender_raw/film_tile.py)，同时通过[原生补丁](../blender_raw/vendor/spektrafilm/grain-support.patch)在分配图块和决定各计算步骤覆盖区域时采用相同的颗粒半径。根据原图物理像素间距、全部胶片的密度上界、粒子面积、微结构和两级模糊估算半径。原有 64 像素足够时保留，确有需要时最多扩至 128。不更改着色器、颗粒坐标、随机种子、曲线或精度。保留原有 Metal 路径。

- 按随包 Windows 构建脚本的顺序从归档源码重放七项补丁，生成的 Vulkan C++ 源文件与编译所用文件逐字节相同。DLL SHA-256 为 `db0c3fa829c72682ae7aad4bd70ca25c6a3f7df84cce57a3f9c3a0d24e0fcf16`。构建脚本、GPL 源码、修改说明和第三方授权随安装包提供。
- Linux 软件 Vulkan 上重复三组局部实验和 7008×300 整幅实验。上述四个非零偏差均降到 0。常规模糊配方的整幅浮点摘要与修正前相同。另在隔离 Blender 中复核 Sony HQ ARW 和线性 DNG，两处颗粒外扩对照的最大差均为 0。
- [Windows 实际安装对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52246442603/job/161567687305)在不同进程中运行[高反差边界测试](../tests/film_vulkan_support.py)。[六次浮点检查](benchmarks/1.5.0-beta.16-support.csv)中 beta.13 的极端配方与整幅基准摘要不同，beta.16 两组均与整幅基准逐位相同。常规配方的三组摘要全相同。极端配方分块用时 28.30 → 28.70 秒，常规配方 26.90 → 24.41 秒，每组仅一次。另验 64 种胶片的常规颗粒开关，均无差异。极端参数接缝处的旧像素会有意改变。

| 测试安装包 | SHA-256 |
|---|---|
| beta.14 | `2d691ce898da6635ba5836bcbe324174d2a553eaaf093eb97adafe4e57a6c46f` |
| beta.15 | `d7b0ef88c58a6a83173b321fd8046ee09961489ee8cf32d0409583ac312f5759` |
| beta.16 | `953b2c880b935593595e0c869bb8165ce7c6d8726254cbb86a3fdf0f44fe4c31` |

#### beta.16 装包测试

[Windows 测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52246442603)和[Apple Silicon 重试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52248753126)使用相同的 beta.13 与 beta.16 安装包。原任务的 Mac 测试在队列中超时，未启动 Blender。平台和设备分别沿用 beta.13 主测试配置。[窗口记录](benchmarks/1.5.0-beta.16-preview.csv)为两个版本在同一测试机内交错运行的 3600×2400 JPEG 六节点工作流，Eterna 250、Production 颗粒。图块时间取绘制后实际分辨条纹的时点。整幅时间包含平移、返回和连续稳定检查。以下为秒数中位数。

Windows 两组分别按旧、新、新、旧与新、旧、旧、新的顺序运行。第一组的首次放大由 6.591 变为 5.763 秒，新区域由 4.518 变为 3.623 秒。第二组分别为 4.359 → 3.882 和 2.312 → 1.904 秒。两台机器上，第一次看清和首次移入新区的等待均缩短。返回原区域约多等 14 毫秒，两组整幅稳定时间的变化方向不同。

| 平台 | 版本 | 次数 | 首次适屏稳定 | 1:1 首块 | 平移至新区 | 返回 | 整幅稳定 |
|---|---|---:|---:|---:|---:|---:|---:|
| Windows | beta.13 | 4 | 15.400 | 5.478 | 3.385 | 0.105 | 67.833 |
| Windows | beta.16 | 4 | 15.004 | 4.869 | 2.770 | 0.119 | 68.407 |
| macOS | beta.13 | 2 | 8.627 | 2.762 | 0.686 | 0.075 | 14.015 |
| macOS | beta.16 | 2 | 6.904 | 2.188 | 1.170 | 0.078 | 13.420 |

Windows 首次放大和首次平移到新区的中位等待分别缩短 11.1% 和 18.2%。Mac 两轮平移在旧版为 0.708、0.664 秒，在新版为 1.716、0.625 秒。新版中位数增加约 0.48 秒。四轮都由首个 Film 子进程处理第二块，且确实绘出了图块。没有转到备用进程或等待完整 Viewer。beta.13 到 beta.16 没有更换 Metal 库或修改 Mac 的图块边距。现有数据不足以把变化归因于版本或排除性能回退。下一次应同时追踪提交平移、子进程取到请求、GPU 完成与首次绘制的时间，并增加同机样本。十二次窗口检查记录的焦点偏移均为 0。

[六节点完整导出](benchmarks/1.5.0-beta.16-six-node.csv)使用同一张图卡两次和两张独立人像。单位为秒，均为单张实测值。旧版和新版在每个平台、同一输入的 Film RGBA 浮点、JPEG 解码像素和适用的皮肤蒙版摘要一致，未残留中间 EXR。

| 平台 | 输入 | beta.13 首张 | beta.16 首张 | beta.13 后续 | beta.16 后续 |
|---|---|---:|---:|---:|---:|
| Windows | 图卡 | 85.99 | 86.05 | 77.74 | 77.79 |
| Windows | 人像 | 72.28 | 70.70 | 70.07 | 64.64 |
| macOS | 图卡 | 13.65 | 12.53 | 12.24 | 12.35 |
| macOS | 人像 | 13.79 | 12.54 | 11.08 | 13.31 |

[47 次 Blender 进程记录](benchmarks/1.5.0-beta.16-checks.csv)含旧版 12 次对照，全部正常退出。新版 Windows 20 次、Mac 15 次均未报告 Python 上下文警告。Windows 旧版平移测试有一次记录 234 行。前几轮 Mac 也出现过相同警告，仍不能保证 Blender 5.3 的上下文计数竞争或历史崩溃已经消失。没有过滤宿主日志。比对安装包与表格的[离线检查](../tests/preview_records.py)区分历次测试范围和特殊接缝基准。

[公开资料](benchmarks/public-preview-evidence.md)中 Capture One 的预览生成提升和 Lightroom Classic 的图库滚动秒数不对应本项目的绘制终点。本轮能核实 Windows 的图块收益、完整工作流样本和异常配方修正。Mac 的连续查焦、平移波动和高像素图像处理仍需改进。没有足够证据判断三款软件在同一台机器上的性能、稳定性和易用性排序。

### 1.5.0-beta.17 · 2026-12-28 · 连续平移、缓存回看和快捷键查焦

[实现 a095c47](https://github.com/shawnyhu/RAW-Photo-Editor/commit/a095c47) 仅调整交互和图块调度。安装包 SHA-256 为 `6d5cd1cfeacf6c0a25366f23033a7e49e0ccc27686c95ff5542086c05c316f88`。对照为 beta.16，SHA-256 为 `953b2c880b935593595e0c869bb8165ce7c6d8726254cbb86a3fdf0f44fe4c31`。没有改动成片路径、图块取样范围、原生渲染库、胶片和颗粒参数。

#### 复现与修改

- 旧版每次绘制都将变化中的视野推迟 65 毫秒，随后还要等一次调度。模拟每秒 60 次移动时，拖动一秒后的最早提交时刻仍在第 1.065 秒。[图块队列](../blender_raw/viewport_tile.py)在能复用渲染器时合并 18 毫秒内的移动，连续变化最多将计划时刻推迟 120 毫秒。[调度器](../blender_raw/adaptive_preview.py)在首块到达后的短窗口内更频繁查看需求。Blender 主线程忙、已有任务运行或等待安全的合成时机仍可使实际提交更晚。没有增加并发上限。若复用机会已过，新进程仍等 65 毫秒再启动。
- 在计算第五块时回到最早查看的区域，旧逻辑会先逐出正在显示的第一块。[队列回归](../tests/viewport_queue.py)覆盖按数量和按像素数清理两种情况。现在先保护最新视野，再按原预算逐出。另一个故障是子进程原生退出后没有结果或失败文件，导致后面的请求一直被挡住。现在按请求检查实际子进程。已原子发布的结果优先，丢失的请求会释放队列。首块失败时退回整幅，后续图块失败时保留已有纹理。
- 在照片 Viewer 的默认采样工具下，按 Z 即可在光标处放大和返回适屏。遵从已合并的 Image Editor 键位，自定义 Z 或 Industry Compatible 的框选缩放优先。禁用按键重复，保留双击。参照 [Adobe 的快捷键表](https://helpx.adobe.com/lightroom-classic/help/keyboard-shortcuts.html)。[窗口用例](../tests/focus_zoom_ui.py)发送 Z 的按下和释放事件，验证画面外点击、其他工具、禁用和冲突键位。双击检查其键位和对应操作器，Blender 的事件模拟接口不直接发送双击事件。

Linux 隔离测试在 Blender 5.3.0 中使用本地诊断版原生库和虚拟显示。第一次运行缺少 rawpy 和 Linux 的扩展 LibRaw 桥接路径。补上测试环境路径后，1920×1080 JPEG、3840×2160 线性 DNG 和 7008×4672 ARW 的查焦误差均为 0.5 像素。原片仅在本地读取。图块队列、分辨率调度、合成保护和真实窗口六节点平移用例通过。Linux 两轮诊断的移动到提交间隔为 119.3 和 38.7 毫秒。两个软件渲染进程负载不同，不能据此估算受支持平台的显示速度。

#### 两个版本在同一台机器上的六节点实测

[主测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52252020661)恢复原始 ZIP，核对摘要后在独立配置安装。Windows Server 2025 x64 上使用 Blender 5.3.0、Mesa 软件 Vulkan 和 CPU 合成器。macOS 15.8.3 Apple Silicon 上使用 Blender 5.3.1、虚拟 Metal 和 GPU 合成器。每个平台每版四次，Windows 有两台测试机，每台各两次，Mac 在同机执行两组顺序相反的交叉对照。样本为 3600×2400 JPEG，Reader、Developer、Retouch、Transform、Film Simulation 和 Auto Level，Eterna 250 加 Production 颗粒，美肤保持按需检测。

[预览中位数](benchmarks/1.5.0-beta.17-preview.csv)单位为秒。首次放大计到焦点处可分辨两像素条纹。新区域和返回时间用 `PAN_PAINT`，十六轮均在目标位置读到真实纹理，两次平移共用首个子进程，最终焦点偏移均为 0。整幅稳定时间从放大命令起算，包含两次平移和稳定检查。各项中位数不能相加。

| 平台 | 版本 | 首次适屏稳定 | 1:1 首块 | 平移至新区 | 返回 | 整幅稳定 |
|---|---|---:|---:|---:|---:|---:|
| Mac | beta.16 | 5.823 | 1.836 | 0.7845 | 0.0168 | 11.461 |
| Mac | beta.17 | 5.959 | 1.634 | 0.6693 | 0.0201 | 11.609 |
| Windows | beta.16 | 10.970 | 4.392 | 2.3217 | 0.0224 | 53.448 |
| Windows | beta.17 | 11.015 | 4.214 | 2.2793 | 0.0265 | 53.015 |

Mac 的首次放大和新区平移中位数分别缩短 11.0% 和 14.7%。最慢平移由 1.497 秒降到 0.791 秒，旧版第一轮同时也是首次适屏和放大最慢的一轮。Windows 合并中位数分别缩短 4.1% 和 1.8%，但分机看，平移中位数各慢了 1.0% 和 18.9%。其中一次新版等了 3.677 秒，旧版最慢为 2.601 秒。两端返回已缓存位置的中位数分别慢了约 3 和 4 毫秒。首次适屏和 Mac 整幅稳定也略慢。渲染器和主线程负载会影响这些小样本，不能将所有变化归因于此次改动，尤其不能据此认定 Windows 平移普遍加速。

[独立的 Mac 旧版追踪](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52251518590)五轮均使用共享进程。移动到提交为 89–111 毫秒，读取显影 EXR 为 52–371 毫秒，原生渲染调用为 229–491 毫秒，主线程载入后到条纹可辨为 22–75 毫秒。最慢一轮读取和渲染同时变慢。没有复现上一轮的 1.716 秒极值。[分段记录](benchmarks/1.5.0-beta.17-pan-trace.csv)的同机探针各版各一次，Mac 的移动到提交从 102.7 降到 28.1 毫秒，Windows 从 107.1 降到 36.4 毫秒。这一轮 Mac 的原生调用反而多用了约 45 毫秒，最终显示也慢了约 41 毫秒。把探针和常规对照分开才能看清这类波动。

[六节点完整导出记录](benchmarks/1.5.0-beta.17-six-node.csv)使用 4242×2828 带 ICC 的测试图和两张不同的人像图。每个平台每版四次，两个平台共 16 次。同平台同一输入的 Film 浮点、JPEG 解码像素及适用的人像蒙版 SHA-256 均一致。临时 Film 结果 EXR 均为零。下表每格按首张、第二张列出用时，单位为秒。每组只有一个进程，第二张人像还会更换内容。

| 平台 | 输入 | beta.16 | beta.17 |
|---|---|---:|---:|
| Mac | 普通图卡 | 8.73 / 7.14 | 10.02 / 8.53 |
| Mac | 人像 | 10.53 / 8.28 | 8.72 / 7.90 |
| Windows | 普通图卡 | 93.51 / 82.17 | 86.52 / 83.33 |
| Windows | 人像 | 127.69 / 119.08 | 133.17 / 130.77 |

#### 查焦切换与 Python 上下文警告

[锁定位置的按键记录](benchmarks/1.5.0-beta.17-pinned.csv)每个进程在两张 1920×1280 图上连续切换六次。计到原尺寸 Viewer 出现正确颜色且焦点回到目标位置，主测试中首次切图在 Mac 为 3.126 秒，Windows 为 7.843 秒。后五次缓存返回的中位数分别为 0.415 秒和 0.675 秒。两个进程最大偏移均在 0.009 像素内。该计时包含整幅 Viewer 等待，不可与局部图块计时直接比较。

Windows 压力测试在第三轮开始时出现 2756 行 `Python context internal state bug`。六轮共完成 18 次打开、6 次 Retouch 和 6 次 Film 快照及 6 张预览，无崩溃。[Windows 独立复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52253654046)交替运行旧、新、新、旧四次，再带探针跑一次新版，五次均未出现警告。探针在工作线程记录到 187 次调用，全部是六种自定义节点的 `poll`。Mac 主压力测试没有警告，首次锁定切到蓝图时，在 Reader 恢复原尺寸但 Viewer 仍处于 1024×683 的阶段开始出现 1026 行警告。

[Mac 锁定切图的隔离复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52254214072)按旧、新、新、旧、新加探针顺序运行，五次都正常退出且未见警告。探针记录到 92 次工作线程 Python 调用，全部来自六种节点的 `poll`。去掉探针后，旧版和新版各两次首次切图，焦点对齐中位数分别为 2.652 和 2.545 秒。每版各十次缓存返回，中位数分别为 0.408 和 0.474 秒。新版的缓存切图在这一组中多用约 66 毫秒。七个按键测试进程合计 42 次切换，最大焦点偏移 0.0084 像素。

现象与前述 [Blender 上游计数竞争修复](https://github.com/blender/blender/commit/9d682848c12243d88dfc419f17b1321b3f865050)相符。重复行数无法换算为故障次数。第一次告警出现的阶段各不相同，复测没有重现。当前不能排除插件调度改变触发概率，也不能把早期两次崩溃归因于该警告。后续应在包含上游修复的稳定宿主上保留无插件对照、正常操作和探针三组，并继续核对焦点稳定和首次显示。

#### 分批读取试验

[独立读取脚本](../tests/film_window_read.py)在每张图的 10 处读取 1024×1175 浮点矩形，比较已安装的 128 行方案和以 16 行 ZIP 边界对齐的 64、128、256、512 行方案。每种方案轮流先读，输出逐位核对。实验覆盖相对容易压缩的 3600×2400 渐变和较难压缩的 7008×1800 随机浮点图，不含 Film 和窗口绘制。这里的 7008 宽度用于衡量整行读取开销，不能代表完整 3300 万像素工作流。

[Windows 任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52253262831/attempts/1)正常结束。两次 macOS 15 调度都因托管机容量不足未分配到机器，均未启动 Blender。Linux 本地独立复查中，较大的批次有时提速，有时让平滑渐变的等待变长。每批 512 行的临时全宽数组上限也是 128 行的四倍。beta.17 保持现有读取策略和内存上限。所有替代方案仅在测试脚本中。

[macOS 26.7.3 Apple Silicon 补测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52258019888)通过。下表为每组读取的中位数和最慢用时，单位为毫秒。所有读取的浮点位模式均一致。

| 系统与输入宽度 | 已安装版 | 64 行 | 128 行 | 256 行 | 512 行 |
|---|---:|---:|---:|---:|---:|
| Mac 3600 | 26.2 / 32.5 | 28.4 / 45.2 | 26.5 / 59.0 | 21.9 / 40.7 | 21.0 / 59.6 |
| Mac 7008 | 100.6 / 213.3 | 98.6 / 133.5 | 87.5 / 121.7 | 79.6 / 109.4 | 79.4 / 165.8 |
| Windows 3600 | 30.6 / 33.3 | 34.8 / 37.7 | 27.2 / 29.2 | 23.7 / 31.1 | 24.2 / 29.4 |
| Windows 7008 | 96.0 / 141.3 | 104.6 / 118.9 | 86.1 / 101.4 | 80.9 / 86.2 | 73.9 / 82.6 |

大图 256 行在两端的中位数和最慢值都有改善，但 Mac 渐变图的最慢值增加了约 8 毫秒。单次读取更快不保证真实平移更快。下一轮可在限制临时字节数的前提下验证按宽度选择批次，并重点复测同时运行 Reader 合成时的首次显示。锁定切图还需区分缓存命中后等待 Viewer 和实际重算。

[双平台进程记录](benchmarks/1.5.0-beta.17-checks.csv)含 71 次实际执行。旧版 23 次，新版 Windows 和 Mac 各 24 次。全部通过脚本检查并正常退出。新版两个进程有上述上下文警告，未过滤日志。Linux 另测 300 张缩略图排队时的前台优先级、方向键筛选和边界、视图不兼容时恢复适屏、独立 Viewer、透明 PNG、带方向的 TIFF、JPEG 和 DNG 预览回归，均通过。

[公开资料](benchmarks/public-preview-evidence.md)仍缺 Capture One 和 Lightroom Classic 在同一套照片和硬件上逐帧计时的数据。托管测试机和独立脚本可以比较插件版本，尚不能验证与两款软件的体验差距。

### 1.5.0-beta.18 · 2026-12-28 · 切换照片时保留 1:1 焦点

[首轮实现 ce863f0](https://github.com/shawnyhu/RAW-Photo-Editor/commit/ce863f0) 经[无界面修复 fb1a3ac](https://github.com/shawnyhu/RAW-Photo-Editor/commit/fb1a3ac)后重建，最终测试包 SHA-256 为 `dc4b47408399052669f3a2ee11d40cc82f7c3a494b8815d7b2f25a4d2634cac3`。对照版 beta.17 为 `6d5cd1cfeacf6c0a25366f23033a7e49e0ccc27686c95ff5542086c05c316f88`。[验证分支](https://github.com/shawnyhu/RAW-Photo-Editor/commit/b9e395d) 按两个版本的原始文件、顺序和 ZIP 元数据重建安装包。两端使用独立的空白配置安装，校验两份哈希。[双平台运行](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52261599870)只做测试。

#### 问题和处理

- 反复查看同一对已完成的照片时，主线程追踪没有发现新的 Film 渲染。Blender 会在给编辑器重新指定同一个 Viewer 时重设缩放。实测一张 1920 像素宽的图，在 1:1 切换后会先缩到约 27.7%。[打开照片](../blender_raw/compositor.py)时若已锁定查焦且 Viewer 相同，就保留当前视图。仍会触发 Blender 原生合成，防止旧图留在窗口。只有尺寸、焦点、原生缩放和实际显示比例都匹配才跳过 Fit 和 Pan。[定位代码](../blender_raw/preview_view.py)检查原图方向、Transform、画布和窗口。条件不匹配时仍走重新定位或适屏。
- 原先合成忙时会等 150 毫秒再尝试定位。若此间目标帧已经完成，[完成回调](../blender_raw/edited_preview.py)核对场景、照片和解码签名后立即通知界面定时器。任务仍忙时短暂以 20 毫秒间隔重试，随后回到原间隔。其他窗口优先适屏，避免同场景尚未完成的适屏挡住查焦。[定时器回归](../tests/focus_handoff.py)覆盖过期通知、解码变化、忙碌状态以及无法取得签名时的回退。
- [局部读取](../blender_raw/film_backend.py)按 ZIP 的 16 行压缩块边界分批，避免两批重复解压同一块。宽度达到 4096 像素时，批次上限由 128 增至 256 行。单个临时全宽数组最多 20 MiB，7008 像素宽的 RGB、RGBA 连续整块分别最多 240、176 行。这一预算不包含目标图块、解码库内部缓存和整幅渲染。ZIPS 仍按单行压缩处理。[边界测试](../tests/film_tile.py)含负原点、全宽临时数组限制和浮点位模式。显影、胶片、颗粒、蒙版和导出算法未改动。
- [首轮验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52259692109)淘汰了哈希为 `decf7bad49d996454f69ed72d4ab9be2fefa3ddd1f1ee0ce058939c7ab42ad1c` 的候选包。后台模式不会注册 `WindowManager.blender_raw_keep_focus`。首次打开照片时直接读取它，导致 `native_install_smoke` 抛出 `AttributeError`。现在进入后台模式就跳过这项读取。初版 Mac 的 `viewer_keep_focus_ui` 还遇到 1959 行 Python 上下文警告，窗口测试本身正常结束。下列正式对照不混用被淘汰的包。

#### 锁定查焦和读取

[查焦切图](benchmarks/1.5.0-beta.18-pinned.csv)在两张 1920×1280 图上模拟六次方向键。每个平台各自用一台机器，依次开四个新进程，按旧、新、新、旧测试。每版有 2 次首次切换和 10 次缓存切换。下表单位为毫秒，除最慢一列外均取中位数。计时到原尺寸 Viewer 出现目标照片的正确颜色，定位还要求到达 1:1 且中心偏差小于一像素。两组都未使用额外计时探针。

| 平台 | 版本 | 首次定位 | 缓存切换见图 | 缓存切换定位 | 最慢缓存定位 |
|---|---|---:|---:|---:|---:|
| Windows | beta.17 | 8726 | 568.5 | 661.5 | 758 |
| Windows | beta.18 | 9610 | 616.5 | 620.5 | 970 |
| Mac | beta.17 | 4086.5 | 699.5 | 751 | 1055 |
| Mac | beta.18 | 4190.5 | 772 | 777.5 | 1166 |

缓存切换到焦点就位，Windows 快约 6%，Mac 慢约 4%。两端的最大中心偏差都从 0.0083 降到 0.0023 像素。两端首次切换的样本很少，Windows 新版两次为 10.569 和 8.651 秒。首次和最慢等待仍需改善。此前首个候选包的 Windows 缓存切换测得 435 → 367 毫秒。换机重跑后绝对时延明显不同，不能把两轮的差值解释为后台模式修复的影响。

- [主线程分段追踪](benchmarks/1.5.0-beta.18-switch-trace.csv)每版每端各有五次缓存切换。合成完成回调返回至首次进入定位定时器的等待中位数，Windows 为 146.88 → 4.05 毫秒，Mac 为 91.77 → 47.85 毫秒。定时器能提前执行，但前方的原生合成和事件循环仍会占用时间。该组单独运行，不能从正常切图时间中直接扣掉这个差值。
- 另一组 `-paint` 图卡用相同位置的横纹和竖纹分别表示两张照片。首次切到蓝图的帧缓冲条纹在 Windows 为 2.728 秒，Mac 为 2.021 秒。对应的原生全幅 Viewer 定位为 8.591 和 5.894 秒。随后五次缓存切换只读到了最终 Viewer 的正确条纹，叠加层没有可用的时间值。
- [已安装版的图块读取](benchmarks/1.5.0-beta.18-window-read.csv)各 10 个区域，单位为毫秒。各版本独立启动，在各自进程中交错测量安装版与四种对照批次。所有对照的 float32 位模式都一致。每个单元为中位数和最慢值。

| 系统与输入宽度 | beta.17 | beta.18 |
|---|---:|---:|
| Windows 3600 | 41.8 / 47.3 | 39.8 / 45.6 |
| Windows 7008 | 121.8 / 129.8 | 97.6 / 105.5 |
| Mac 3600 | 26.3 / 30.5 | 23.6 / 46.7 |
| Mac 7008 | 81.0 / 135.7 | 73.6 / 131.4 |

7008 宽的随机数据中位数分别下降约 20% 和 9%。Mac 3600 渐变的最慢值上升约 16 毫秒。这些数字只到文件读完，未计 Film 或显示，也不能代表所有原片。

#### Windows 平移、完整导出与压力测试

- [六节点交互](benchmarks/1.5.0-beta.18-preview.csv)使用两台 Windows 托管机各四个进程，旧新新旧和新旧旧新。3600×2400 图卡开启 Fujifilm Eterna 250 和 Production 颗粒。使用 Mesa 软件显示及 Vulkan 驱动。每版四次的中位数，适屏稳定为 15.979 → 16.084 秒，首次可辨 1:1 图块为 6.092 → 5.999 秒，首次平移画到新区为 3.613 → 3.578 秒，返回旧区为 27.3 → 26.3 毫秒，整幅稳定为 91.285 → 90.547 秒。首次放大和平移变化小于 2%。[独立追踪](benchmarks/1.5.0-beta.18-pan-trace.csv)中新版平移的原生渲染调用占 3277 毫秒，EXR 读取约 25 毫秒。后续要重点排查 Film 的计算和原生调用阻塞。
- [完整导出](benchmarks/1.5.0-beta.18-six-node.csv)覆盖 4242×2828 嵌入 ICC 的图卡和人像。每版 4 次。普通图卡两遍从 126.87、116.06 秒变为 130.23、132.12 秒，两张人像从 132.74、131.21 秒变为 127.68、117.30 秒。按同平台同一输入分别比较 Film 浮点、JPEG 解码像素及适用的非空人像蒙版，所有 SHA-256 一致。图卡变慢，人像变快，未发现一致的导出提速。
- [逐进程记录](benchmarks/1.5.0-beta.18-checks.csv)中 Windows 的 45 个进程全部正常退出。旧版 13 次，追踪缓存切图时有 4348 行上下文警告。新版 32 次，无上下文警告。macOS 26.7.3 的[查焦专项](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52261599870/job/161616796407)旧版 6 次和新版 12 次均正常退出。旧版的窗口测试一次产生 2019 行警告，新版该组未出现。两端的查焦专项都含后台打开照片、原生节点和导出像素检查。两端额外的窗口探针各记录了 34 次来自工作线程的 Python 调用，Reader 和 Developer 各 14 次，Transform 6 次，均在节点的 `poll`。警告行数不是独立故障次数，成功的复测不能证明计数竞争已经消失。

#### Mac 的完整工作流验证范围

[修复前的 Mac 运行](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52259692109/job/161610380729)在后台打开测试报错后继续执行了 8 次实际导出。普通图卡两遍为旧版 10.38、8.30 秒，首轮候选包 9.25、8.85 秒。两张人像为旧版 8.90、9.18 秒，首轮候选包 9.31、10.15 秒。该轮同输入的 Film、JPEG 与适用的蒙版摘要一致。这些结果只供排查最初的包，未纳入最终安装包的对照表。

修正后台模式后，最初的 [macOS 26 完整测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52261599870/attempts/1)、独立 [macOS 26](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52264146186) 和 [macOS 15](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52264412855) 都在排队约 15 分钟后取消。GitHub 报告 Apple Silicon 托管机容量不足。未分配机器的任务没有运行 Blender，不计入进程总数。

[单独重试原任务的 Mac 部分](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52261599870/job/161633472003)取得了 Apple Silicon 机器，确认与 Windows 完全相同的安装包哈希。macOS 26.7.3，Blender 5.3.1，GPU 合成，托管机使用虚拟 Metal。新旧两版的 27 个进程均通过，未记录到 Python 上下文警告。

- 与 Windows 使用相同的 3600×2400 工作流。单机交错运行旧新新旧、新旧旧新。每版四次中位数，适屏稳定 9.737 → 8.418 秒，首次可辨 1:1 图块 2.795 → 2.123 秒，平移到新区 0.964 → 0.886 秒，返回旧区 32.6 → 44.9 毫秒，整幅稳定 16.050 → 14.810 秒。首次图块和首次平移分别快约 24% 和 8%。返回旧区最慢一次为 197.2 毫秒，旧版最慢 116.3 毫秒。首次和返回都使用图块帧缓冲读回。独立追踪中新版平移的原生渲染调用约 465 毫秒，读取约 79 毫秒。运行间波动较大，不能把整项增益都归因于 ZIP 分批。
- 修复版与 beta.17 各实际导出 4 次。普通图卡从 14.37、11.88 秒变为 14.52、13.69 秒，两张人像从 13.47、13.11 秒变为 13.15、12.53 秒。同平台同输入的 Film 浮点、JPEG 解码像素及适用的人像蒙版摘要全部相同。
- 最终比较共 90 个进程，Windows x64 和 Apple Silicon Mac 各 45 个。beta.17 共 26 个，beta.18 共 64 个。全部通过脚本检查并正常退出，修复版未出现 Python 上下文警告。累计进行 16 次完整六节点导出，两个平台各 8 次。上述速度来自托管机的小样本，只作版本间对照。所有表格和安装包可用 [复核脚本](../tests/preview_records.py)检查。

#### 原片、定位和后续实验

本地 Linux Blender 5.3.0 以临时配置加载本地构建的原生库。未上传私人照片。取 7008×4672 的 ARW、3840×2160 的 DNG 和 3600×2400 的 JPEG，按真实显影尺寸写出 EXR。用 [读取测试](../tests/film_window_read.py)依次检查每张图的 10 个区域，四种读取批次的 float32 位模式与已安装逻辑完全一致。再用旧版函数和新版交错读取每张图 24 对 1024×1175 矩形，逐位一致。局部读取中位数和最慢值如下，单位为毫秒，包含打开和关闭显影文件。

| 格式 | beta.17 | beta.18 |
|---|---:|---:|
| ARW | 111.5 / 205.3 | 102.1 / 248.3 |
| DNG | 92.5 / 146.2 | 90.4 / 214.9 |
| JPEG | 34.8 / 87.8 | 42.1 / 166.7 |

首轮 JPEG 结果有退步。用两张 3600×2400 图卡分别追加 96 对读取。红图中位数为 35.4 → 36.4 毫秒，蓝图为 36.5 → 36.2 毫秒。随后用提交的 `--paired 24` 脚本独立复核，按上表顺序，中位数为 143.2 → 132.4、134.9 → 126.3、65.2 → 60.2 毫秒。结果逐位相同。两次启动间负载变化明显，最慢值也有波动。不能据此声称 JPEG 加快，尤其不能从局部读取推断整图的导入或成片速度。

- 额外的本地压力测试第一次缺少 ONNX Runtime，Retouch 返回依赖错误。为隔离配置补上本机已有的 ONNX Runtime 1.24.4 后完成 18 次打开、6 次 Retouch、6 次 Film 和 6 次预览，没有上下文警告。后台模式也通过创建照片场景和 EXR 像素检查。Linux 用本地原生库，未执行仅适用于 Windows 和 Mac 的动态库文件名断言。
- 两张实际原片都通过 Z 键、双击、按光标定位和返回适屏测试，细化后偏差最大 0.500 像素。另测筛选、连续跳过、侧栏偏移和不兼容构图。六节点的 `--pinned-detail` 中首次切图在 5.261 秒读到目标条纹，16.875 秒读到对应的全幅 Viewer。这里使用软件渲染，只验证可先看局部。
- 新增 `--pinned-paint`，仅在所在照片、条纹方向、缩放和中心都匹配时记下叠加层的首次可辨时间。本地版本首次切到蓝图在 5.280 秒观察到，缓存切换五次均未在叠加帧缓冲中观察到条纹。六次最终 Viewer 都验证了条纹和颜色。原生 Viewer 和叠加层不一定共用同一缓冲，未观察到的留空。
- 另外在隔离配置里做了可行性试验。仅针对这两张固定图卡，在缩略图读取完整 Viewer 时另存 551×788 的可见区域，每张占约 6.6 MiB。回看时临时绘制已完成的末端像素，保留原生合成。探针从模拟按键前开始，五次首次读到正确方向条纹为 127.1、47.8、71.6、50.0、62.4 毫秒。该试验只测到一次绘制，没有证明画面能维持到下一帧。临时缓存代码未放入安装包。下一轮应验证连续显示、文件被替换、编辑或撤销、调色和色彩管理变化、图像透明度、多窗口、快速跳过及内存回收。任何验证条件不满足都必须让原生 Viewer 接管。
- [外部录屏工具](benchmarks/preview-comparison.md)支持锁定查焦的两张带方向图卡。用图卡的真实 JPEG 局部组成 50 fps 的无损片段，脚本准确识别预设的两次 100 和 80 毫秒延迟。变帧率、遮挡、错误基线、只出现一帧和越界检查均通过。这些仅是工具校准。现有[公开数据](benchmarks/public-preview-evidence.md)仍无法证明插件的交互性能、稳定性和易用性与两款商业软件相当。

#### 上下文警告的边界

本轮独立的 Blender 5.3.0 注册实验，比较继承 `CompositorNodeCustomGroup` 时显式实现 `poll` 和省略该方法的两个空组。两者都只允许在合成节点树中创建，在几何、材质和纹理树中均拒绝。省略后实际继承的是 Blender 自带的 Python 类方法 `_bpy_types.py:1566`，仍会进入 Python。将方法设为 `None` 则无法注册类。单纯删除插件的这段代码不能消除工作线程里的 Python 回调。该实验只在独立配置中运行，没有修改宿主和插件的节点注册逻辑。关于计数竞争，参见[无插件复现](#mac-警告的独立复现与结论)和 [Blender 上游修复](https://github.com/blender/blender/commit/9d682848c12243d88dfc419f17b1321b3f865050)。仍需用包含修复的兼容宿主复查。

### 1.5.0-beta.19 · 2026-12-28 · 在多张照片之间复用 1:1 局部画面

[首轮实现 73b002d](https://github.com/shawnyhu/RAW-Photo-Editor/commit/73b002d) 经[整幅缓冲回收修正 f65f805](https://github.com/shawnyhu/RAW-Photo-Editor/commit/f65f805)后重建，安装包 SHA-256 为 `1daedd2e9d0e2e909112ad2c2e8d94ad0d6edf3bfd36abe909a5c22ed996de9e`。对照组为上节的 beta.18 原包。[验证代码](https://github.com/shawnyhu/RAW-Photo-Editor/commit/22bc38d)按原有条目顺序、时间和压缩参数重建两个 ZIP，先核对哈希，再传给 Windows 和 Mac。[本轮运行](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52274527966)只做开发验证。

#### 画面和内存

- 之前即使 Film 已完成，切回同一处细节也要等原生合成。[缩略图定时器](../blender_raw/edited_preview.py)本来就要读取完成的 Viewer。[局部缓存](../blender_raw/focus_cache.py)从这次读回中拷出可见区域和 8 像素边缘，保留 Auto Level 处理后的线性 float32 RGBA。数组独立持有内存，单块最多 32 MiB，合计最多 64 MiB、4 张照片。GPU 仅在显示时创建一张 RGBA16F 纹理，另占最多约 16 MiB，上传期间还会有临时缓冲。未增加整图读回。最终显示由 Blender 接管，导出路径没有使用这些像素。
- 沿用缩略图的 1200 万像素上限。锁定 1:1、单窗口单 Viewer、Standard sRGB 和 Linear Rec.709 工作空间才尝试缓存。要求六个节点顺序可识别，Retouch 和 Transform 没有实际改动画面。带透明度、非有限值、额外 Viewer、已打包原片、自定义输入、LUT、草稿和无法验证的处理链会绕过复用。首访、其他构图和大图继续使用原有预览流程。该上限和首次放大时的 Film 图块上限是两项独立限制。
- [来源检查](../blender_raw/focus_stamp.py)在切图时核对原片和显影、Film 文件的元数据、图像身份、节点链、Film 完成标记及色阶。绘制时不读磁盘，逐次检查当前请求、场景、窗口、视角、画布、显示变换、节点开关、曝光和编辑序号。撤销、重做、载入文件会同时清除局部画面和等待提交的缩略图。没有为磁盘上的外部编辑启动实时文件监听。
- [内存边界测试](../tests/focus_cache_limits.py)在 Linux Blender 5.3.0 后台通过。模拟不同预算、10 张图的淘汰顺序、透明像素、非有限值、边界、不同 Viewer 和多窗口。界面测试另从真实 Viewer 取四角和中央共五个点，与缓存的四通道浮点值逐一比较。

#### 快速连按留下的两种问题

1. 局部复用的第一版中，上一张合成未完成时，再次打开已经解码的 JPEG 也会将状态设回 Developing。合成完成回调因此取不到签名。等到超时后视图退回适屏，1920×1280 的 Reader 随后缩至 1024×683。[调度器](../blender_raw/jobs.py)现在只在锁定切图、前一个合成仍忙、原片和节点均通过验证且 Reader 与 Developer 请求仍指向同一份已加载的普通图像时，才省去重新排队。Smart Exposure 继续走原有刷新路径。
2. 取消重复排队后，在 A、B 之间连按并停在 A，即使收到了 A 的合成完成通知，共用 Viewer 仍可能没有 A 的颜色。旧的同场景回调无法区分两次访问。[定位逻辑](../blender_raw/edited_preview.py)在前一个锁定请求尚未交接时忽略这类通知，等任务退出，再对最终目标请求一次原生合成。只有新回调才可提交。独立的九次连按复测中，8 次切图发生在交接前，12 次实际绘制的条纹均与当前照片相符，最终焦点误差 0.0023 像素。另一次五次回看的压力测试共检查 33 次重绘。以上为 Linux 本地复现，不合入两平台计时。

#### 跨多张照片时的缓冲回收

[第一批验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52272747098)使用的候选包为 `e037bcbf8d84ce42d858f5666dbff2d032e665560c065ace73d6c16bfafbeeb8`。Windows 的导航测试记录函数只接收照片，调用方新增的 `pinned` 参数让它抛出异常。已让记录函数原样转发参数，保留原来的按键、筛选、相册边界和帧号检查。该批数据没有混入下方计时。

两张图反复切换仍无法覆盖整幅内存被回收的情况。扩展到五张不同条纹的图卡后，连续向右再向左，第一次返回命中，第二次已经绕过缓存。[相册](../blender_raw/catalog.py)会按最近使用顺序及 384 MiB 的非活动图像预算释放整幅图像。每张照片可能同时有 Reader 和 Film 两份大缓冲，因此较早的 Film 结果可能已卸载。原来的校验要求其 `has_data` 为真。

采集局部像素时继续要求完整结果已加载。返回时若 Film 已卸载，只在绑定的 Image 身份、文件元数据、整条处理链及已验证的画布等全部相符时允许复用。此时跳过会触发整幅 EXR 读回的尺寸和浮点类型查询。[直方图取样](../blender_raw/levels_node.py)仍走默认的像素检查。[失效测试](../tests/focus_cache_guards.py)主动释放非活动图的 Film 缓冲，验证检查过程不会重新加载它，且更改文件指纹会令缓存失效。五张往返的本地复测中，后退三张均命中，最早的图已按上限淘汰。

#### 对照数据的取舍

[首次运行修正版](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52274527966)时，后台解码取消用例把 `bpy` 替换成了只提供 `app.background` 的对象。新增的解锁清理会访问 `context.window_manager`，测试因此报 `AttributeError`。受影响的是 [Windows pan](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52274527966/job/161659567324) 与 [Mac ui](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52274527966/job/161659567275)，两组都只有该用例失败。Mac 的 `viewer_keep_focus_ui-recheck1` 和 `adaptive_preview_ui-early` 在这一次另有 889 和 768 行 Python 上下文警告。保持安装包不变，[修正模拟对象并断言解锁清理](https://github.com/shawnyhu/RAW-Photo-Editor/commit/9fb3c6b)后，[完整重跑这两组](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52274787285)。两组整批替换，其他四组保留原始结果。[进程表](benchmarks/1.5.0-beta.19-checks.csv)的 job 列可追溯到具体机器与日志。

[锁定查焦](benchmarks/1.5.0-beta.19-pinned.csv)用两组独立的 1920×1280 图卡，每个平台各在一台机器上按旧、新、新、旧顺序打开四个 Blender 进程。每进程切六次，第一次是新照片，其余五次返回已经看过的照片。每版每组有十次回看。普通图卡记录原生 Viewer 首次显示正确颜色及恢复定位的时间。另一组用两像素条纹，在重绘回调里检查目标照片的细节方向和屏幕位置。原生画面与叠加层可能使用不同的帧缓冲，`unobserved` 仅代表回调无法确认。两种计时终点不能相除计算提速倍数。强制重绘、文件变更、撤销重做和[主线程追踪](benchmarks/1.5.0-beta.19-switch-trace.csv)单独运行，均不计入对照中位数。

#### 双平台实测

Windows Server 2025 x64 使用 Blender 5.3.0 和 Mesa 软件显示及 Vulkan 驱动，macOS 26.7.3 Apple Silicon 使用 Blender 5.3.1 和 Metal。这些数字描述托管测试机，Windows 的结果不能直接推算到独立显卡。下表为按下方向键后的毫秒中位数。

| 观察点 | Windows beta.18 | Windows beta.19 | Mac beta.18 | Mac beta.19 |
| --- | ---: | ---: | ---: | ---: |
| 条纹图卡，回看时首次读到正确方向 | 未观测 | 156.6 | 未观测 | 67.6 |
| 条纹图卡，回看时原生 Viewer 定位 | 537.5 | 556.0 | 716.5 | 730.5 |
| 普通图卡，回看时原生 Viewer 首次具备正确颜色 | 411.0 | 551.5 | 845.0 | 763.5 |
| 普通图卡，回看时原生 Viewer 定位 | 543.5 | 607.5 | 875.5 | 771.0 |
| 普通图卡，第一次切到新照片并完成定位，2 次 | 12852.5 | 13499.5 | 5103.5 | 4802.5 |

- beta.19 的条纹图卡两端各 10 次都在原生 Viewer 完成前读到了目标细节。对每次回看，用原生定位时间减去正确条纹首次出现时间，差值中位数 Windows 404.5 毫秒、Mac 661.1 毫秒。这个差值只在 beta.19 同一次按键内计算。普通图卡原生定位的最大中心误差为 0.0023 像素。整幅合成和首次访问的速度没有一致改善。
- 强制重绘时，五次回看在交接前分别检查了 Windows 11 次、Mac 37 次绘制。九次连按中，两端各有 8 次在前一张尚未交接时切换，各检查 12、13 次实际绘制。所有检查都通过。五张往返在两端均为反向三次命中，第四次已被淘汰。不同显示伽马、显示曝光、开发曝光、像素比例、画布比例、节点静音、Auto Level、原片变更、未加载的 Film 结果、真实撤销和重做均通过。
- [完整六节点交互](benchmarks/1.5.0-beta.19-preview.csv)使用 3600×2400 图卡、Fujifilm Eterna 250 和 Production 颗粒。每端每版四次，顺序为旧新新旧与新旧旧新。首次放大看到 1:1 细节的中位数，Windows 5.073 → 5.406 秒，Mac 1.848 → 1.930 秒。首次平移到新区，Windows 3.099 → 3.249 秒，Mac 0.838 → 0.776 秒。返回原区，Windows 47.5 → 48.0 毫秒，Mac 40.1 → 12.9 毫秒。该项不触发跨照片局部缓存。另存[平移追踪](benchmarks/1.5.0-beta.19-pan-trace.csv)和[显影窗口读取](benchmarks/1.5.0-beta.19-window-read.csv)，独立测试的读回均通过浮点位模式比对。

[完整六节点导出](benchmarks/1.5.0-beta.19-six-node.csv)使用含 ICC 的 4242×2828 JPEG、Fujifilm Eterna 250、Production 颗粒，JPEG 质量 95。图卡在同一进程内重复导出，人像使用两张不同的图并检查非空美肤蒙版。每个单元格按执行顺序列出两次耗时，单位为秒。

| 平台 | 图卡 beta.18 | 图卡 beta.19 | 人像 beta.18 | 人像 beta.19 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 137.59 / 125.91 | 133.08 / 148.25 | 107.72 / 106.60 | 111.62 / 100.08 |
| Mac | 14.39 / 13.49 | 14.21 / 11.61 | 12.50 / 12.28 | 17.13 / 12.93 |

- 共 16 次导出。同平台同输入的新旧版 Film 浮点、最终 JPEG 解码像素和人像蒙版的 SHA-256 逐项一致。临时 EXR 残留数均为零。Mac 第一张人像增加约 4.63 秒，其中 Film 阶段由 5.40 增至 8.56 秒。前一次同包运行这张人像为 11.72 → 12.07 秒。该波动必须保留，现有样本不足以推断固定的导出速度变化。
- 最终纳入对照的 Windows 和 Mac 各 54 个进程，每端旧版 15 个、新版 39 个，均正常结束。Mac 有 5 个新版进程出现 `Python context internal state bug`，共 8765 行，涉及普通查焦、五图往返、锁定操作和首次平移所在的测试。独立探针记录到工作线程的 36 次 Python 调用。警告行数不等于崩溃次数。参见[不加载插件时的复现](#mac-警告的独立复现与结论)。此次没有观察到崩溃或错误图像，警告仍未消除。全部数据可用[复核命令](development.md)检查。

## 2026-12-28 · 大图查焦、Mac 合成线程和人像首帧（1.5.0-beta.20）

### 从 beta.19 的四个问题开始

- **Windows 查焦。** 上轮普通图卡回看时原生 Viewer 的定位中位数从 543.5 增到 607.5 毫秒。一次切图中，缓存显示、合成结束和缩略图提交都可能遍历整棵树。[`scene_pipeline.py`](../blender_raw/scene_pipeline.py) 在同一次遍历里共享 RNA 字段列表和文件状态，仍逐个读取参数、插槽、链接、曲线、图像和子组。小型六节点 EXR 的 24 对交错测试里，102 个 Math 节点只枚举一次字段，整栈签名逐项相同。已成功绘制的缓存命中在原生合成结束后可跳过重复的缩略图生成。每次选择照片仍重新核对完整签名。
- **大图缓存。** 原来的可见区采集依赖缩略图，超过 1200 万像素时完全不进入。开发机上 `gpu.texture.from_image` 只给出了 1×1 的 Viewer 占位纹理。Blender 5.3 的 RNA 局部切片仍会创建整幅数组，不能逐行读。[`focus_memory.py`](../blender_raw/focus_memory.py) 先核对 Windows 物理内存、可提交内存和地址空间，或 Mac 的压力、空闲和非活跃页面。通过检查后，主线程一次性读回已完成的浮点 Viewer，保留独立视区，立即释放整图。6048×4032 需要约 372 MiB 临时缓冲。单个视区上限 32 MiB，总计 64 MiB、最多四个。无法满足时仍走原生合成，不缩放输出。Reader 与 Film 的非活动 EXR 缓冲仍有独立的 384 MiB 预算，缓存命中也可能伴随磁盘读取。
- **Mac 上下文警告。** Blender 5.3 的合成工作线程可调用自定义节点的 Python `poll`，并与主线程同时进入上下文计数代码。参见 [Blender 上游修复](https://github.com/blender/blender/commit/9d682848c12243d88dfc419f17b1321b3f865050)。[`native_preview.py`](../blender_raw/native_preview.py) 在 macOS 5.3 的交互窗口中让原生组以相同输入执行同一棵内层树。原卡片保留控制权。复制、保存和读取导出快照时恢复原始图。进入节点编辑、静音、动画或结构不匹配时保留常规执行路径，日志照常输出。插件没有修改 Blender 的上下文实现。此处无法据此判定既往崩溃的原因。
- **人像首次输出。** beta.19 的单次回归中 Film 阶段也有波动。用相反的启动顺序再测一对独立进程，区分首次和第二张。[`worker.py`](../blender_raw/worker.py) 只在独立、正常内存的后台导出中让三个 CPU 模型的首次准备与解码重叠，线程不访问 Blender，推理前及出错退出时等待它结束。[`portrait_mask.py`](../blender_raw/portrait_mask.py) 保持完整输入、输出窗口、三角滤波与 HALF 精度，只计算非零遮罩及滤波边界覆盖的输出区。曾试验裁剪输入，发现采样有差异后舍弃。

### 开发时的复现与补测

1. 在 Linux Blender 5.3.0 上用 [独立组对照](../tests/context_control.py) 运行 `--overlap` 和 `--overlap --sibling`，每组 128 张卡、96 次合成、49152 次主线程轮询。工作线程的 Python 调用为 12288 → 0，Viewer 的浮点 SHA-256 均为 `522f70c6fbfc285962a5770903f1a3d8b645ee52f8f27f92ffed3dbe5019ea02`。本地强制启用新路径的六节点查焦测试也记录到 0 次调用。实际 Mac 测试另列。
2. 并发软件渲染时，小图曾在第 2 秒刚过就撤掉正确条纹。现在切换、编辑、历史和原生完成仍立即撤销，超时仅用于清理滞留的临时画面。软件 Vulkan 计算 2439 万像素全幅时还触发过固定 300 秒的工作进程超时。完整 Film 预览的等待上限现按画幅计算，最短 300 秒、最长 1200 秒。草稿和切图取消策略不变。
3. [第一轮试验包](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52283842979)之后补了两条路径。成片稳定后再开启图钉，或平移到缓存以外，可能没有新的合成事件。现在静止约 700 毫秒后校验上次合成与当前签名，再补采集一次。开启图钉后平移 27 像素的本地试验中，采集起点从 (867, 138) 变为 (894, 138)，后续五次回看通过。手工给 Auto Level 加入不受追踪的 Mask 等节点会停用缓存。完整的 1920×1080 视区可以减少边缘留白以满足单块预算。
4. [首次 Windows 大图验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52283842979/job/161690528192)在第 2 次切图时没有命中。[增加平移采集后的验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52285126162/job/161694758044)在第 3 次切图时没有命中。两次原生 Viewer 最终颜色都正确。为隔离窗口更新，将 Linux 临时测试副本的 Film 运算换成直通，保留实际 6048×4032 画幅和原生界面。记录到图像尺寸和缩放百分比已刷新，View2D 中心仍是 (0.51612, 0.48574)。取到的区块本身与原图相等，却落在用户所看位置之外。实际中心为 (0.59521, 0.41581)。[`5733473`](https://github.com/shawnyhu/RAW-Photo-Editor/commit/5733473) 在还原缩放后等待对应窗口区域重绘，绘制回调只解除等待，主线程空闲时再验证并读取。测试还要求区块覆盖实际查焦点，中心误差小于一个像素。直通副本只用于诊断几何，未参与正式计时或画质对照。
5. 本地曾并行运行两个 2439 万像素 Linux 软件渲染窗口。16 GiB 容器的 `memory.events` 记录到两次 OOM 终止。随后改用单窗口隔离复测。可选的暂存区余量检查不能限制 Blender 自身、驱动和其他实例的合计内存。Windows 和 Mac 分别使用独立的托管机。

### 三套环境的同包验证

- [Windows x64 与 macOS 15](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52288063521) 和 [macOS 26](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52289274269) 均在独立配置中安装同一个 beta.20，SHA-256 为 `f3fa4c376f6451d582b0fa82af624c3efb7844296c661e94e84663edd3852564`。对照组 beta.19 为 `1daedd2e9d0e2e909112ad2c2e8d94ad0d6edf3bfd36abe909a5c22ed996de9e`。Windows Server 2025 用 Blender 5.3.0 和 Mesa 软件 OpenGL/Vulkan。macOS 15.8.3 和 26.7.3 用 Apple Silicon、Blender 5.3.1 和 Metal。计时来自托管机，Windows 结果不代表独立显卡。
- [主测试进程记录](benchmarks/1.5.0-beta.20-checks.csv)每个平台 61 个进程，旧版 16 个、新版 45 个。共 183 个全部通过，无崩溃。两个 Mac 的新版工作线程探针均为 0 次 Python 调用，Windows 仍为 36 次。主测试新旧版日志均没有上下文警告。[修正窗口时序前的 Mac 15 试跑](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52286439384)中，旧版出现 2058 行，新路径为 0。警告与线程调度有关，测试未覆盖第三方节点或所有 Blender 版本。
- 三个平台均验证了晚开图钉、平移后重建、九次连续按键、五张往返、曝光与色阶修改、显示变化、源文件更换、撤销和重做。在旧缓存失效时应等待新的正确图像。首次显示和原生合成要分别衡量。

#### 1:1 往返

[普通图卡与条纹图卡](benchmarks/1.5.0-beta.20-pinned.csv)均为 1920×1280，分别在同一台机器交错运行，单版本各取十次回看中位数。普通图卡检查原生 Viewer 完成并对齐。条纹图卡检查目标细节首次正确显示，六组各十次均能读到。两项均为毫秒，顺序为 beta.19 → beta.20。

| 环境 | 普通原生对齐 | 条纹首次可见 | 条纹原生对齐 |
| --- | ---: | ---: | ---: |
| Windows | 381 → 349.5 | 108.55 → 92.75 | 376 → 342 |
| macOS 15 | 442 → 721.5 | 62.2 → 56.95 | 666 → 647 |
| macOS 26 | 684.5 → 696 | 71.6 → 77.1 | 745.5 → 797.5 |

Windows 同机两组都更快。macOS 15 普通图卡原生对齐变慢。按启动顺序各取五次回看的中位数，旧、新、新、旧分别为 690、775、699、265 毫秒，最后一个进程尤其快。条纹组没有重现同样幅度。macOS 26 两组都略慢。独立诊断的[切换分段](benchmarks/1.5.0-beta.20-switch-trace.csv)与[窗口读取](benchmarks/1.5.0-beta.20-window-read.csv)使用额外探针，不合并进上表。

[6048×4032 大图](benchmarks/1.5.0-beta.20-large.csv)从已就绪的红图切至首次打开的蓝图，再回看红、蓝、红。使用完整六节点、默认 Film，未开颗粒。每端两次采集，各保留约 4 MiB。CSV 的读回耗时按照片归到首次出现的行，红图实际采集在第一次按键之前。表中单位为秒。首访可见时间包含生成新图块，后两列是三次回看的中位数。旧版无此尺寸的缓存，因此没有给出跨版提速比例。

| 环境 | 首访可见 | 回看可见 | 回看原生对齐 |
| --- | ---: | ---: | ---: |
| Windows | 12.8190 | 0.2338 | 7.047 |
| macOS 15 | 5.2191 | 0.8472 | 10.713 |
| macOS 26 | 5.4871 | 1.1702 | 13.097 |

每次切换检查视区覆盖和整块 float32 数值，均与最终 Viewer 一致。三端最大中心偏差 0.0072 像素。强制重绘和独立像素校验有额外成本。测试程序的读取单独计算，插件对同一位置没有重复整图读回。原生合成仍会执行。首次把红图放大到 1:1 时，Windows、macOS 15、macOS 26 读到完整原生画面分别用时 346.488、34.500、29.784 秒。Windows 软件渲染首次切至蓝图用了 362.27 秒才对齐。

#### 首次放大、平移与六节点导出

[3600×2400 颗粒预览](benchmarks/1.5.0-beta.20-preview.csv)每版每端四次中位数，单位为秒。另附[单次平移分段](benchmarks/1.5.0-beta.20-pan-trace.csv)。Mac 26 首次图块和平移仍有退步，完整画面稳定耗时接近。

| 环境 | 首次放大图块 | 首次平移可见 | 全图稳定 |
| --- | ---: | ---: | ---: |
| Windows | 4.440 → 4.463 | 2.275 → 2.267 | 56.316 → 55.592 |
| macOS 15 | 2.145 → 2.121 | 0.854 → 0.911 | 11.453 → 11.114 |
| macOS 26 | 1.860 → 2.106 | 0.878 → 1.148 | 11.852 → 11.822 |

[六节点导出](benchmarks/1.5.0-beta.20-six-node.csv)使用带 ICC 的 4242×2828 JPEG、Fujifilm Eterna 250、Production 颗粒和 JPEG 质量 95。每端每版同一图卡导出两次。每端另用四个新进程测人像，顺序为新版、旧版、旧版、新版，每个进程连续导出两张不同的人像。下表按版本给出首张和第二张各两次的中位数，单位为秒。遮罩列是 Retouch 处理时间，模型可在之前的解码阶段准备。所有数字都不含 Blender 进程启动和另行校验像素的时间。

| 环境 | 首张人像 | 首张遮罩 | 首张 Film | 第二张人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 70.411 → 74.070 | 2.360 → 2.165 | 62.628 → 66.141 | 67.778 → 62.846 |
| macOS 15 | 9.690 → 9.694 | 2.155 → 1.699 | 2.437 → 2.748 | 8.440 → 9.000 |
| macOS 26 | 11.096 → 11.963 | 2.278 → 1.659 | 5.106 → 5.917 | 11.666 → 11.141 |

36 次导出按平台与输入分别核对 Film 的浮点 RGBA、解码后的 JPEG 像素和人像非空蒙版，三项 SHA-256 在对应版本之间都一致，没有遗留临时 EXR。首张人像遮罩耗时下降，macOS 26 的 Film 阶段却多用约 0.81 秒，上游画面采集也从 2.056 秒增加到 2.320 秒。两组首张计时不足以判断持续变化。

#### macOS 26 人像首张补测

[补测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52293331846/job/161722201610)单独分配一台 Apple Silicon 托管机。和主测试一样，系统内存为 7 GiB，Metal 报告 Apple Paravirtual device。独立配置安装相同的两个 ZIP。只生成第一张人像，每个 Blender 进程导出一次。按旧新、新旧、新旧、旧新顺序执行两轮，共 16 个进程。[逐次记录](benchmarks/1.5.0-beta.20-portrait-startup.csv)与前面连续两张的主测试分开统计。

| 阶段 | beta.19 中位数 | beta.20 中位数 |
| --- | ---: | ---: |
| 完整首张导出 | 14.142 秒 | 13.202 秒 |
| Retouch 遮罩 | 2.593 秒 | 1.718 秒 |
| Film 上游采集 | 2.379 秒 | 2.382 秒 |
| Film | 7.070 秒 | 6.625 秒 |
| 其中等待设备准备线程结束 | 0.142 毫秒 | 0.068 毫秒 |

- 八对相邻启动中，遮罩八对都更快，完整首张七对更快，一对慢 0.326 秒。配对时间差中位数为 −1.489 秒。首个旧版进程耗时 21.73 秒，保留在数据中。按版本分别取中位数，新版减少 6.6%。这批结果没有重现主测试中首张慢 7.8% 的现象，不能保证每台机器每次都变快。
- 16 次输出及主测试同环境首张照片的 Film 浮点、非空蒙版和最终 JPEG 解码像素摘要一致。无临时 EXR 或驻留解码图，无上下文警告。两版均未触发 Metal 保护模式，原生暂存分配均为 3071078676 字节。
- 最长等待为 0.479 毫秒，可以排除在 `finish_prepare` 处阻塞数秒。原生调用内的管线创建、运算和内存压力仍有影响的可能。主测试 macOS 26 的四次人像首帧，全系统压缩量为 2715–3002 MiB，同样流程在 macOS 15 为 47–186 MiB。补测两版的系统压缩量中位数分别约为 3503 和 3390 MiB。系统计数包含其他任务，无法归因到单个插件。为避免引入画质或其他硬件上的速度风险，保留原有 Metal 保护条件与颗粒算法。

#### macOS 15 普通图卡回看补测

[首个排队任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52294020718/attempts/1)未分配到 Mac，约 15 分钟后取消。[重试同一项](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52294020718/job/161733007329)在另一台 macOS 15.8.3 托管机完成。沿用同一对 ZIP 和 `--pinned`，八个进程顺序为新、旧、旧、新、旧、新、新、旧。每个进程去掉首次访问，余下五次用于统计。[逐次数据](benchmarks/1.5.0-beta.20-revisit.csv)中，八个进程的原生对齐中位数依次为 591、597、497、567、456、560、571、691 毫秒。每版各二十次，beta.19 为 574 毫秒，beta.20 为 569 毫秒。补测没有复现主测试的大幅变化，5 毫秒的差距也不足以证明稳定提速。

三平台主测试和两项补测合计 207 个 Blender 测试进程，beta.19 为 60 个，beta.20 为 147 个，均正常退出。52 次六节点导出按相同平台和输入核对均一致。上述结果不包含试验包、排队取消或本地诊断。复核脚本保留各批独立计时，核对两项补测的安装包、启动次序、返回状态、焦点和输出摘要。没有同机运行其他照片编辑软件，无法据此推断与 Capture One 或 Lightroom 的速度差。

### 1.5.0-beta.21 · macOS 首个细节、平移和人像首张

上轮 beta.20 的 macOS 26 组首次 1:1 需要 2.106 秒，新位置平移需要 1.148 秒。单独的诊断进程中，平移图块已经载入后还等了约 308 毫秒才画到屏幕。此时 Reader 切换分辨率已触发整幅合成，局部显示、首次平移和整图在争用主线程及设备。上轮首张人像的主测试和追加试验方向相反，设备准备线程的剩余等待不到 1 毫秒，因此本轮同时查实际占用、分段耗时和首张离散程度。

#### 实现和边界

- `adaptive_preview.py` 只对当前意图刚完成的新解码提前一次请求。命中已有整图时不插入等待。Mac 上只有一个可见 Viewer、外链普通照片、Reader 和 Developer 共用完整显影 EXR、关闭自动曝光、适屏 Film 已就绪、标准 sRGB、Retouch 和 Transform 在预览中没有改变像素、显示比例满足条件时，`viewport_tile.py` 才会尝试。RAW、不同校准、非标准节点和未知显示变换继续走已有路径。
- 保留适屏图期间先提交当前视区。读取 EXR 头部尺寸，不额外解码整幅。绘制后给首次平移留 120 毫秒，第二块绘制后给回程留 75 毫秒。等待图块的上限为 2.5 秒，Blender 的模态操作和正在运行的合成另有保护。单通道、平铺或关闭 View as Render 的视图不会绘制此彩色图块，若已提交可能等到上限才交回整图。
- 校验场景、照片、源文件和 EXR 的文件身份、图像尺寸、显影请求、曝光、Film 配方、色阶与显示签名。Reader 绑定后再核对实际输入，通过才接管原有纹理和待处理的平移。无效请求丢弃。只重绘目标区域。接管成功时立即调度正常的整图 Film 任务。没有用临时图块生成最终输出。
- `film_session.py` 缩短首次细节准备期间的轮询间隔，优化不透明 RGBA 图块的曝光和色阶计算。保留原始的 Alpha、羽化和非线性处理规则。`tests/film_tile.py` 对照旧计算逐值检查浮点结果。计时探针和单独的启动样本与主测速分开。
- `film_bake.py` 记录这次导出生成的蒙版。`export_memory.py` 只在 Mac 独立后台标准导出、Film 已同步取得输入后释放可重新载入的 EXR 缓冲。要求是未修改的磁盘文件、标记或临时路径匹配，保留图像数据块与磁盘文件。人像有完整蒙版时也释放 1600 万像素以内的显影图，蒙版不增加 Film 输出的内存预算。未改动胶片配方、Production 颗粒、精度、渲染尺寸和编码设置。
- 本地 Linux Blender 5.3 以开发副本运行了 `staged_detail.py`、`viewport_queue.py`、`adaptive_preview.py`、`film_exchange.py` 和 `film_tile.py`。首项模拟 Mac 调度，检查未绑定时切图、超时、曝光和文件替换，真实平台的速度另测。模拟 4242×2828 人像导出时提前释放两份缓冲使进程常驻内存降低约 366 MiB，该诊断跳过了实际 Metal 渲染。

#### 安装包与测试方法

- 对照 beta.20 的 SHA-256 为 `f3fa4c376f6451d582b0fa82af624c3efb7844296c661e94e84663edd3852564`，本轮 beta.21 为 `518eb336b330032dd6ee45eb58e6ef1f7d82bd06caef4659f198930b714f8778`，插件代码见 `7eef8e0`。解包逐文件核对，仅五个 Python 文件和版本清单不同，两个平台的原生库均未改变。
- [Windows 主测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52304384958)在 Windows Server 2025 x64 安装 Blender 5.3.0，界面为软件 OpenGL，Film 为 Mesa 软件 Vulkan。首批两个 Mac 作业均因 GitHub Apple Silicon 容量不足，未分配机器就取消。[只重排 Mac 测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52307038050)，同一对安装包，每个系统分别使用两个独立配置。各任务按 SHA-256 核验后安装，未发布正式版。
- 标准六节点为 Raw Reader → Raw Developer → Retouch → Transform → Film Simulation → Auto Level。预览用 3600×2400 JPEG，Fujifilm Eterna 250 与 Production 颗粒。每台 Mac 在同一任务中交错运行旧、新、新、旧、新、旧、旧、新。Windows 的前四次和后四次在两台机器上执行，分别保持组内配对。计时从实际操作到能分辨目标的两像素条纹，记录首次可见、平移至新区、返回和整幅稳定。独立探针不混入速度统计。
- 导出使用 4242×2828 内嵌 ICC 的 JPEG，同一胶片与颗粒，输出质量 95。每个平台主测试包含 4 张普通图卡和 8 张人像。人像按新、旧、旧、新启动，每个进程连续处理两张不同人像。额外的人像首张只在 Mac 运行，独立进程每次处理同一张带非空蒙版的人像。计时包括显影、蒙版、合成、Film 和输出，排除 Blender 启动、测试图生成与哈希核对。不清空操作系统或驱动缓存。以下各表均列 beta.20 → beta.21，时间为中位数。

#### 预览时间

两台 Apple Silicon 托管机都为 7 GiB 内存、Apple Paravirtual Metal 和 Blender 5.3.1，系统分别是 15.8.3 和 26.7.3。参考[逐进程预览表](benchmarks/1.5.0-beta.21-preview.csv)和[诊断时间线](benchmarks/1.5.0-beta.21-pan-trace.csv)。每个版本在各平台各 4 次，主测试焦点漂移均为 0 像素。

| 平台 | 首次 1:1 可见，秒 | 平移至新区，毫秒 | 返回，毫秒 | 整幅稳定，秒 |
| --- | ---: | ---: | ---: | ---: |
| macOS 26 | 1.862 → 1.224 | 655 → 390 | 28 → 5 | 12.312 → 10.866 |
| macOS 15 | 2.065 → 1.122 | 767 → 327 | 7 → 5 | 11.025 → 10.070 |
| Windows | 5.124 → 5.030 | 3015 → 2983 | 39 → 22 | 73.609 → 74.280 |

- macOS 26 首次可见和新区平移的中位耗时减少约 34% 和 41%。两项各四对均更快，其中一对首次放大只快 3 毫秒。macOS 15 两项也都是四对更快。对照取同任务中实测的 beta.20，不能用上一轮较慢的数字计算增益。
- macOS 26 的独立探针显示，旧版在 0.673 秒切换 Reader，平移请求发出时合成正在执行，第二块从载入到显示用时 240.2 毫秒。新版在 0.761 秒提前请求，1.462 秒首块可见，1.492 秒平移请求被空闲线程接受，第二块从载入到显示用时 8.1 毫秒。2.107 秒开始切换 Reader，2.123 秒确认复用。macOS 15 也记录到提前请求和复用。每版仅一次探针，主要用于确认事件先后。
- 两台 Windows 的新区平移分别为 4.288 → 3.461 秒和 2.463 → 2.503 秒，首次放大分别为 6.702 → 5.756 秒和 4.435 → 4.386 秒。两个任务速度不同，平移的变化方向也不一致。
- [6048×4032 图卡](benchmarks/1.5.0-beta.21-large.csv)仅对新版在两台 Mac 上回归。四次切换各只读两次全幅，视区与最终 Viewer 逐浮点值一致。排除首次访问后，三次回看中位显示时间为 macOS 15 的 0.585 秒和 macOS 26 的 1.422 秒。这是跨照片回看，不能与同一张图内的返回混算。
- 两台 Mac 的合成线程探针都记录到 0 次 Python 调用，Windows 为 36 次。连续切图、修改曝光和色彩管理、撤销重做与预览压力测试均完成。进程日志中未发现 `Python context internal state bug`。

#### 六节点导出与首张人像

[主测试的 36 次导出](benchmarks/1.5.0-beta.21-six-node.csv)按输入、系统、版本分组。普通图卡每版两次，人像每版两个进程，表中人像的首张与第二张各取两次的中位数，单位为秒。

| 平台 | 普通图卡 | 人像首张 | 人像第二张 |
| --- | ---: | ---: | ---: |
| macOS 26 | 14.871 → 13.027 | 11.891 → 13.462 | 15.396 → 11.926 |
| macOS 15 | 8.058 → 6.979 | 8.213 → 6.982 | 7.440 → 6.617 |
| Windows | 89.065 → 95.113 | 53.592 → 55.508 | 49.039 → 48.907 |

[独立进程首张人像](benchmarks/1.5.0-beta.21-portrait-startup.csv)启用 `--trace-setup`，只导出第一张。每组八个进程按旧、新、新、旧、新、旧、旧、新排列，macOS 26 重复两组。离散程度用每个耗时与该版本中位数之差的绝对值再取中位数，即 MAD。保留全部慢帧。

| 平台 | 每版次数 | 首张中位数，秒 | MAD，秒 | 最慢，秒 | Film 中位数，秒 |
| --- | ---: | ---: | ---: | ---: | ---: |
| macOS 26 | 8 | 13.429 → 13.197 | 1.497 → 0.979 | 17.418 → 15.494 | 6.617 → 5.875 |
| macOS 15 | 4 | 6.847 → 7.275 | 0.214 → 0.344 | 7.834 → 7.795 | 2.345 → 2.059 |

- macOS 26 首张的 MAD 减少约 35%。八对相邻进程中四对更快、四对更慢，配对时间差中位数为 +0.086 秒。主测试的两次首张均比相邻旧版慢。macOS 15 独立首张也只有两对更快，波动变大。两组证据都不足以保证人像首张稳定提速。
- 新版所有 Mac 人像在 Film 入口的解码图驻留数从 1 降为 0。独立首张进程进入 Film 前的内存占用中位数在 macOS 15 为 941 → 573 MiB，在 macOS 26 为 3401 → 3401 MiB。两个系统的进程峰值 RSS 都未明显下降。macOS 26 的全系统内存压缩量中位数约 2997 → 3118 MiB，macOS 15 约 222 → 102 MiB。计数包含其他进程，不能把系统变化直接归因于插件。
- 这批首张等设备准备的最长时间为 0.432 毫秒。macOS 26 中位遮罩耗时为 1.951 → 1.758 秒，捕获上游合成为 2.310 → 2.596 秒。12 MP 下两版均未启用 Metal 大图保护。后续要区分上游合成、原生 Film 和系统内存压力，不能只优化准备线程或用低质量预览替代输出。

#### Windows 图卡变慢的复查

- [交错复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52305829030)在另一台 Windows 机器上按新、旧、旧、新执行，每进程两次。[完整数据](benchmarks/1.5.0-beta.21-chart-order.csv)的导出中位数 69.294 → 76.606 秒，Film 64.547 → 72.017 秒。与主测试的方向一致。
- [Film 输入诊断](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52307934572)再换一台机器，按旧、新、新、旧、新、旧、旧、新运行各进程首张。`--trace-film-input` 在原生调用前核对 RGBA 位模式和完整配方，记录调用期间的总进程 CPU 时间。校验读取会影响缓存，仅作单独诊断。[8 次样本](benchmarks/1.5.0-beta.21-film-input.csv)的输入、设置、输出及 JPEG 解码像素摘要分别相同。导出中位数 86.143 → 85.968 秒，Film 80.831 → 80.869 秒，Film 期间多线程累计 CPU 时间 294.031 → 292.375 秒。
- 相邻的第 4、5 个进程分别是旧版和新版，导出耗时 95.771、98.457 秒，Film 的累计 CPU 时间分别为 294.156、291.938 秒。两个慢样本并未多用相应的 CPU 时间，现象符合托管机负载波动。前两组没有这个计数，不能确定每次变慢的原因，也没有证据说明 Windows 的导出稳定提速。以上均为软件渲染，不能外推到实体独显。

#### 验收范围

[158 个 Blender 测试进程](benchmarks/1.5.0-beta.21-checks.csv)中，Windows 52 个、macOS 15 共 49 个、macOS 26 共 57 个。beta.20 共 42 个，beta.21 共 116 个，全部正常退出。共计 76 次六节点 JPEG 导出，其中 36 次主测试、24 次独立人像、16 次 Windows 补测。按同一平台和同一输入逐项核对 Film 浮点 RGBA、解码后的 JPEG 像素和人像非空蒙版，两版摘要均一致。无遗留临时 EXR。未验证不同硬件之间像素完全相同，也没有直接测量实体 Mac、Windows 独显或 Capture One。复查命令见[开发交接](development.md)。

### 1.5.0-beta.23 · 人像内存与 RAW 放大、平移

#### 发现和处理

- beta.21 的 Mac 26 即使提前释放解码图，12 MP 人像在 Film 入口仍占约 3401 MiB，生产颗粒临时分配约 3071 MB。原先 16 MP 以下不主动检查 Metal 工作集，未考虑已在使用的合成内存。仅测 CPU 设备准备线程不能说明这些分配的代价。
- 在 `portrait_mask.py` 中缩短输入缓冲、图像规格和临时数组的生命周期。对不超过 16 MP 的普通单层浮点扫描线 EXR，在三角滤波缩放前将像素读入本地缓冲，避免各个缩放线程反复查询共享缓存。引导滤波复用已完成读取的私有平面。保留原有滤波顺序、精度、模型、推理分辨率、蒙版缩放和边缘处理。
- `film_bake.py` 只在 Mac 独立后台标准导出已经捕获上游并有临时人像蒙版时传递内部提示。通过 `spektrafilm_engine.py` 在不少于 800 万像素的 Production 颗粒导出中调用 `photo_film_render_portrait`。它在同步调用作用域内检查当前进程的实际内存与设备建议工作集。按此前 Eterna 250 测得的每像素约 256 字节估算新增暂存需求。若超出建议值，沿用已有的 FP32 分段执行和跨阶段缓冲复用。读不到预算或内存占用时继续使用原尺寸策略。该提示不会带入下一帧、图块或预览。此估算不代表每款胶片实际分配完全相同。
- 原生库由[项目工作流](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52333454934)调用开源构建脚本交叉编译并检查 arm64 架构和签名。`libphoto_film.dylib` 的 SHA-256 为 `9970212d94ca788ce18b5ca1880bde51d5b35c26b797f826f75d02f81b639c1a`。Metal 着色器与 beta.21 逐字节相同，构建检查也确认两份光谱及色域数据未改变。随包保留 `metal_memory.hpp`、`metal_pipelines.py`、`photo_bridge.mm` 和原作者许可、修改记录。C++ 边界、恢复和异常退出测试在 Linux UBSan 和 Mac Clang 通过。
- `viewport_tile.py` 现在能提前使用刚生成的全幅 LibRaw 显影结果。持续核对原片、显影、视图、曝光和 Film 输入。拒绝不支持的颜色通道、关闭 View as Render、平铺和多窗口。默认相机白平衡、AUTO 校准、无外观、自动曝光关闭并且两个显影请求完全一致时可用。Apple RAW、自定义显影与非恒等的上游节点仍优先保证正确求值。该方案仍需完整解码、去马赛克和显影。
- `worker.py`、`raw_backend.py` 降低原尺寸 AUTO RAW 预览 EXR 的无损 ZIP 压缩级别。共享导出缓存时，显影像素和测光必须完全相同。`film_session.py` 和 `film_backend.py` 在首块读取时暂存最多 32 MiB 的未调色扫描行。仅同一子进程下一次平移可消费，要求文件身份、尺寸与行区间匹配。跨图、替换、过期及不匹配均释放或重新读取。图块拿到独立副本后再做曝光、颗粒和色阶。大于 2400 万像素的照片也能串行复用一次活跃子进程，包含边距的图块限 300 万像素，仍禁止为大图追加并发渲染器。

#### 本地诊断

- Linux Blender 5.3 开发副本运行 `tests/raw_preview_io.py`，使用本机两张原片，未上传原片或导出的照片。全尺寸预览与正常显影的所有浮点像素、校准、白平衡、两套测光数据以及缓存开关下的平移像素均一致。普通显影和原尺寸预览各两次，水平方向相邻窗口读回各四次。使用内存临时目录，仅衡量解码和 I/O，不包含 Metal 或用户实际看到画面的时间。
- 7008×4672 ARW 显影中位数为 11.416 → 10.859 秒，第二个窗口读取 74.4 → 62.8 毫秒。3840×2160 DNG 显影为 2.106 → 1.595 秒，第二个窗口读取 76.1 → 19.9 毫秒。原片越宽，在相同预算下可复用的行越少。
- CPU ONNX 诊断使用项目测试人像生成的 4242×2828 浮点 EXR，同进程交错各四次，模型已经加载。蒙版生成时间中位数 2.899 → 2.498 秒，采样进程 RSS 峰值的中位数约 930 → 634 MiB。八份半精度蒙版逐位相同。该实验仅测蒙版阶段。首次本地运行的开发配置缺少 ONNX 模块，在加入现有 Linux 测试运行库后，模型预热与双人蒙版测试均通过。

#### Windows 慢速 Vulkan 的交接时机

[第一次对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52334405404)使用开发版 beta.22（插件提交 `34e9a13`）。Windows 的 46 个进程都通过，但两台机器各两对 Bayer DNG 测试中有三对平移变慢。首次放大从 6.231 秒降到 5.534 秒，平移却从 3.455 秒升至 3.948 秒。探针发现 Reader 在第一个图块结束前就到达 2.5 秒上限，导致整幅合成与紧接着的平移争用软件渲染资源。不能由此推断独显也有同样的差距。

[独立诊断](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52337926979)让两台机器以相反顺序执行 beta.21 对照与 beta.22 的三种等待上限，见[八次逐帧数据](benchmarks/1.5.0-beta.23-handoff.csv)。在第一台机器把 2.5 秒改为 10 秒后，首次放大为 3.017 → 3.077 秒，平移为 3.192 → 2.152 秒。第二台首次放大为 5.310 → 4.843 秒，平移为 4.104 → 3.468 秒。0.2 秒上限也能让平移变快，但首次放大又升至 4.057 和 6.218 秒。这些带探针的样本只用于选策略。

beta.23（插件提交 `71ea662`）保留 Mac 的 2.5 秒上限。Windows 在有图块任务或仍可绘制时才放宽至 10 秒，失败、不可见或失效仍可提前返回。正常绘制后首块只给平移保留 120 毫秒，第二块给返程保留 75 毫秒。模态操作和已有合成另有保护。没有改变正常图块的等待时间或任何导出步骤。

#### 同一安装包复核

- [首轮验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52339670141)使用验证分支提交 `2f0a066`。每台机器校验安装包再安装到独立的 Blender 配置。beta.21 的 SHA-256 为 `518eb336b330032dd6ee45eb58e6ef1f7d82bd06caef4659f198930b714f8778`，beta.23 为 `c57262eecb520038079a2abf92bbe404d43f3a00a8e2e3efee472686ea0891be`。Windows Server 2025 x64 使用 Blender 5.3.0 和 Mesa 软件渲染，Apple Silicon 使用 Blender 5.3.1 和虚拟化 Metal 设备。只在同一测试机内配对比较。
- Windows 首轮平移组的 `viewport_queue` 测试仍按 2.5 秒上限断言，其他 16 个进程通过。[保留首轮记录](benchmarks/1.5.0-beta.23-win-first.csv)。仅修改 `tests/viewport_queue.py`，分别检查两个系统上限前后的行为，额外检查没有平移任务时 Windows 也能提前交接。[同包重跑这组全部 17 项](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52341976371)通过，以下采用完整重跑组。

#### macOS 26.7.3 人像首张

[独立进程对照](benchmarks/1.5.0-beta.23-portrait-startup.csv)使用同一张 4242×2828 ICC JPEG 人像，两个版本各启动 8 个新的 Blender 进程。计时从请求导出至 JPEG 完成，扣除额外的摘要计算，不含 Blender 启动。8 对中新版均更快。下表为各版本的中位数，MAD 为与中位数之差的绝对值的中位数。

| 指标 | beta.21 | beta.23 |
| --- | ---: | ---: |
| 首张导出（秒） | 9.375 | 7.057 |
| 最短至最长（秒） | 8.564 至 10.437 | 6.666 至 8.045 |
| 耗时 MAD（秒） | 0.371 | 0.235 |
| 人像蒙版（秒） | 1.309 | 1.267 |
| Film 原生调用（秒） | 4.956 | 2.726 |
| 进入 Film 前进程占用（MiB） | 3401.5 | 3143.6 |
| Metal 临时分配（MiB） | 2928.8 | 2013.6 |
| 进程峰值 RSS（MiB） | 3548.1 | 3289.2 |
| 系统压缩页折合数据量（MiB） | 3064.1 | 772.1 |
| 导出完成时进程占用（MiB） | 2046.8 | 3351.0 |

测试机有 7 GiB 内存。8 次新版均启用缓冲复用，每次少分配 959710080 字节。最明显的耗时下降在 Film，两个版本准备设备的等待均小于 0.3 毫秒。临时分配和 RSS 峰值不能相加。系统压缩计数包含其他任务，两版换出量中位数均为零。导出结束时，测量点仍在批次会话内，新版有更多内存留在进程中。未测量会话关闭后的占用。单独两张 DNG 人像的进程峰值 RSS 中位数甚至有小幅上升（3609 → 3639 MiB）。

#### RAW 预览

[窗口实测](benchmarks/1.5.0-beta.23-preview.csv)每个平台各版本 4 次，交错顺序。Windows 分两台机反向安排顺序。输入为测试代码生成的 3600×2400 RGGB Bayer DNG，去掉内嵌预览，经 LibRaw 完整显影，开启 Eterna 250 Production 颗粒。六节点都在，Retouch 和 Transform 保持输入不变。用实际绘制的两像素条纹确认首次 1:1 细节，再水平平移原图宽度的 30% 并返回。前三项为细节可见时间，最后一项包含后台整幅合成。表内均为 beta.21 → beta.23 的中位秒数。

| 平台 | 首次 1:1 | 平移 | 返回 | 整幅就绪 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 5.537 → 4.069 | 2.801 → 2.748 | 0.0265 → 0.0217 | 69.587 → 70.457 |
| macOS 15.8.3 | 1.729 → 1.623 | 0.611 → 0.389 | 0.0181 → 0.0047 | 10.058 → 9.281 |
| macOS 26.7.3 | 2.292 → 1.589 | 0.731 → 0.411 | 0.1085 → 0.0073 | 13.750 → 11.197 |

macOS 26 的四对放大和平移均更快。Windows 的四对放大均更快，三对平移更快，整幅完成中位时间增加 0.87 秒。相比 beta.22 试验发现的争用，Windows 的平移退步未在本轮重现。主测试记录的焦点偏移均为 0 像素。

[单独的逐帧探针](benchmarks/1.5.0-beta.23-pan-trace.csv)显示，macOS 26 首块在 1.281 秒绘制，1.745 秒才绑定 Reader。平移窗口读回从 51.68 降至 8.93 毫秒。Windows 读回从 25.75 降至 12.16 毫秒，但新版原生 Film 计算仍需约 3.21 秒。探针数据不计入上表。[JPEG 窗口对照](benchmarks/1.5.0-beta.23-jpeg-preview.csv)每版只有一次。[Mac 大图回访](benchmarks/1.5.0-beta.23-large.csv)以两张 6048×4032 JPEG 检查四次切图、选区读回和缓存命中，不作为 RAW 首次放大样本。

#### 六节点实际导出

[ICC JPEG 输入](benchmarks/1.5.0-beta.23-six-node.csv)和 [DNG 输入](benchmarks/1.5.0-beta.23-dng-six-node.csv)均使用 4242×2828 全分辨率。Raw Reader、Raw Developer（−0.25 EV）、Retouch（自动选区，平滑 8、纹理 98）、Transform（水平翻转）、Film Simulation（Fujifilm Eterna 250，Production 颗粒）、Auto Level 全部参与导出。Blender 合成器使用 CPU 和 FULL 精度，Film 走平台原生后端，输出 JPEG 质量 95。人像均须检出人脸并生成非空蒙版。下表为 beta.21 → beta.23 的中位秒数，每个版本每平台分别 4 张、2 张、2 张。

| 平台 | JPEG 人像 | DNG 人像 | JPEG 测试图 |
| --- | ---: | ---: | ---: |
| Windows | 131.605 → 129.291 | 122.439 → 126.706 | 70.186 → 72.225 |
| macOS 15.8.3 | 9.481 → 10.106 | 10.690 → 9.662 | 10.063 → 10.272 |
| macOS 26.7.3 | 11.136 → 8.906 | 11.419 → 9.193 | 10.656 → 9.972 |

Windows 的 JPEG 人像按每个进程导出顺序拆分，首张中位耗时为 131.605 → 133.681 秒，次张为 139.371 → 126.161 秒。两张 DNG 的 Film 时间为 115.499 → 119.904 秒，占主要时间。主测试的 DNG 先跑旧版，无法单独排除机器负载变化。

为此[更换一台 Windows 托管机](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52345493594)，对第一张 DNG 交错启动八个新进程。核对 Film 输入的浮点像素和参数，两版一致。[额外八次导出](benchmarks/1.5.0-beta.23-dng-input.csv)中位耗时 128.123 → 128.075 秒，Film 为 121.348 → 121.404 秒，Film 累计 CPU 时间为 428.805 → 429.258 秒。保留新版一次 150.116 秒的慢样本，当次 Film 累计 CPU 时间为 416.875 秒，低于其余七次。主测试的退步未稳定复现，仍无法确定离群样本的原因。这些结果不足以说明 Windows 导出有稳定提速。

macOS 15.8.3 每版独立启动 4 次，首张 JPEG 人像耗时中位数从 10.524 秒升到 11.136 秒，MAD 从 1.531 降到 1.011 秒。四对中三对更快，一对慢 4.556 秒。进入 Film 时进程占用中位数从 568.5 降至 547.3 MiB，当前工作集并未触发保护。新版 10 次人像均沿用原来的临时分配，macOS 26 的 14 次人像则均触发复用。不能把 macOS 26 的提速推广到所有 Mac。

#### macOS 15 锁定焦点切回大图时显示上一张

[首次启动成功的 Mac 15 作业](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52345340872)有 54 个进程通过，1 个失败。前两次 GitHub 无可用 Apple Silicon 机器，均在运行 Blender 前取消。测试在两张 6048×4032 的 JPEG 之间切换。第三次切到蓝图时，Reader 与 Viewer 已是原尺寸，照片状态 Ready，1200 秒内仍未确认蓝色中心像素。此前有有效的蓝图缓存。该用例没有出现崩溃或 Python 上下文警告。

[同包四次独立复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52354339415)保留原检查和时限。beta.23 三次中又失败两次，beta.21 单次通过。失败的两次场景选择正确、节点已就绪、合成器空闲、缓存覆盖层已撤掉，原生 Viewer 中心仍是前一张的颜色，分别为切回红图时读到蓝色和切回蓝图时读到红色。详见[五次结果](benchmarks/1.5.0-beta.23-mac-revisit.csv)。大图表只展示完整跑完的那次新版和 Mac 26 对照。测试端已增加超时快照，保留忙碌轮数、错色次数、最后一次读到的像素和恢复状态，不增加每轮读回次数。

[主测试及大图复查](benchmarks/1.5.0-beta.23-checks.csv)共 168 个进程，165 个成功，3 次超时均在 Mac 15 大图切换。Mac 26 的 63 个进程全部成功，Windows 采用整组重跑后 46 个进程全部成功。共 80 次六节点导出，含 36 次主 JPEG、12 次 DNG、24 次独立首张及 8 次 Windows DNG 补测。按同一平台及输入比对人像非空蒙版、Film 浮点 RGBA 及导出的 JPEG 解码像素，beta.21 与 beta.23 均相同。没有残留临时 EXR。检查脚本验证历史记录的完整性，并明确列出失败项。beta.23 不作为正式发布版本。

### 1.5.0-beta.24 · macOS 15 大图回访

- beta.23 的 macOS 15 复现记录表明，切回已经显影的 2400 万像素 JPEG 时，选中之前的活动效果并等到合成空闲仍可能拿到另一张图的像素。两张图尺寸相同，旧的完成条件无法区分。没有证据可以把现象归因于某个特定的 Metal 驱动错误。
- 插件提交 `56742f3`。在 `focus_cache.py` 中，只有 macOS 15（Darwin 24）锁定焦点并命中已经核对来源和六节点状态的缓存、图像超过 1200 万像素时，才额外通知 Blender 重新评估启用的预览组。复用 `compositor.py` 的原生组更新逻辑。若当前合成未完成，`edited_preview.py` 将更新交给当前浏览请求，等合成器空闲、确认场景仍匹配后再执行。切走的请求不能更新旧图。保持像素读回预算、原有蒙版、Film 计算和导出不变。
- Linux Blender 5.3 开发配置通过 `focus_cache_limits.py`、`viewport_queue.py` 和 `staged_detail.py`。包括只刷新启用组，忙碌时不写入，快速切图时维持中断状态。开发测试不替代 Mac 的实际窗口验收。

#### 安装包与 Windows 对照

[beta.24 对照工作流](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52363911907)使用验证分支提交 `d4914e9`。所有机器先核对 beta.21 的 SHA-256 `518eb336b330032dd6ee45eb58e6ef1f7d82bd06caef4659f198930b714f8778` 和 beta.24 的 SHA-256 `87c72fc1b44cef118215611e43a364ec4bbdca56792ea3bec19cb18b802a040f`，再分别安装运行。沿用上节的窗口和输出设置。大图切图单次等待从 1200 秒收紧到 240 秒，保持内容、焦点和绘制检查不变。

- Windows Server 2025 x64、Blender 5.3.0、Mesa 软件 Vulkan。46 个主测试进程正常退出。两台机反向交错测试，四对 DNG 放大和平移都更快。平移只缩短约 50 毫秒，整幅合成完成时间中位数增加约 1.48 秒。单独逐帧探针的平移读取为 24.81 → 11.88 毫秒，Film 计算仍需约 3.23 秒。
- 主测试两张 DNG 人像的总导出时间分别为 127.917 → 126.519 秒和 117.162 → 136.927 秒。在[另一台测试机](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52365952008)用新、旧、旧、新的进程顺序，每个进程都导出两张图。[八次补测](benchmarks/1.5.0-beta.24-dng-order.csv)按首张和第二张分开，中位耗时为 131.266 → 128.927 秒和 128.261 → 116.815 秒。其中旧版第二张的两次结果相差 19.13 秒。各版本四次 Film 的累计 CPU 时间中位数为 424.547 → 424.594 秒，相同输入的浮点像素和参数摘要相同。这两轮没有显示稳定的导出提速或退步。不同托管机间绝对时间不宜横比。

#### macOS 15 切图复验

[macOS 15.8.3 实际窗口](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52366695396/job/161972312590)通过 58 个进程。针对上节的错图，在同一台机器上启动四个独立 Blender 进程，每次分别导入两张 6048×4032 的 JPEG，锁定 1:1 四次往返切换。[16 次切图记录](benchmarks/1.5.0-beta.24-large.csv)中，累计核对 654 次绘制，原生 Viewer 中心颜色、条纹方向和缓存局部 RGBA 均匹配目标。最大中心误差为 0.0072 像素，每个进程只读回两块供缓存使用的选区。12 次回访的局部可见时间中位数为 0.625 秒，原生 Viewer 对齐为 16.537 秒，整幅稳定为 17.339 秒。本次没有复现错图，仍需在不同内存容量和驱动上观察。

macOS 15 独立进程人像首张每版 4 次，导出中位数 7.682 → 6.929 秒，MAD 为 0.114 → 0.099 秒。进入 Film 前的进程占用为 568.6 → 546.5 MiB。未触发工作集保护。另一个一进程两张的 JPEG 人像组耗时中位数上升 0.401 秒。独立首张与批量结果要分开看。

#### 最终安装包的配对数据

[macOS 26.7.3 复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52369421597/job/161981647182)在 7 GiB Apple Silicon 托管机上运行，使用 Blender 5.3.1 与 Apple Paravirtual Metal 设备。Mac 15 第一次、Mac 26 前两次因主机容量不足未分到机器，均在 Blender 启动前被取消。只统计实际执行的进程。

[RAW 窗口测试](benchmarks/1.5.0-beta.24-preview.csv)每个系统新旧各 4 次，在同机按相反顺序配对。计时取目标区域实际分辨两像素条纹的时点，输入为 3600×2400 的未压缩 Bayer DNG，未使用内嵌预览。下表为 beta.21 → beta.24 中位秒数。

| 平台 | 首次 1:1 | 平移至新区域 | 返回 | 整幅完成 |
| --- | ---: | ---: | ---: | ---: |
| macOS 26 | 2.7235 → 2.0370 | 0.9950 → 0.4607 | 0.0391 → 0.0069 | 14.5765 → 13.4585 |
| macOS 15 | 1.8530 → 1.5180 | 0.7167 → 0.3221 | 0.0515 → 0.0040 | 11.1980 → 10.1030 |
| Windows | 5.4035 → 4.2490 | 2.9494 → 2.8997 | 0.0393 → 0.0181 | 73.8960 → 75.3795 |

焦点偏差均为 0 像素。[逐帧探针](benchmarks/1.5.0-beta.24-pan-trace.csv)中 macOS 26 平移读取为 34.33 → 8.75 毫秒，单次原生 Film 运算为 414.41 → 217.24 毫秒。另有[每版一次的 JPEG 窗口对照](benchmarks/1.5.0-beta.24-jpeg-preview.csv)，Mac 26 首次放大为 1.304 → 1.433 秒。JPEG 的样本不足以推断稳定差异。

导出用相同的 4242×2828 六节点完整设置，包括实际美肤、翻转、Eterna 250 生产颗粒和 Auto Level，质量 95。每个版本每个平台分别有 4 张 [JPEG 人像和 2 张 JPEG 测试图](benchmarks/1.5.0-beta.24-six-node.csv)，另有 2 张 [DNG 人像](benchmarks/1.5.0-beta.24-dng-six-node.csv)。表内为导出中位秒数。

| 平台 | JPEG 人像 | DNG 人像 | JPEG 测试图 |
| --- | ---: | ---: | ---: |
| macOS 26 | 11.718 → 9.892 | 13.334 → 12.356 | 14.167 → 12.198 |
| macOS 15 | 7.397 → 7.798 | 8.095 → 7.928 | 9.139 → 7.787 |
| Windows | 67.535 → 66.426 | 122.540 → 131.723 | 77.285 → 70.880 |

#### macOS 26 人像内存与耗时波动

[第一组独立进程](benchmarks/1.5.0-beta.24-portrait-startup.csv)每版 8 次，7 对总耗时缩短，全部 8 对 Film 更快。计时从导出请求开始，不含 Blender 启动。设备准备最多仅等待 1.40 毫秒。14 次新版完整人像（包括上表 JPEG、DNG 和本组）都启用了复用。

| 指标 | beta.21 | beta.24 |
| --- | ---: | ---: |
| 总时间中位数（秒） | 14.164 | 11.069 |
| 最短至最长（秒） | 12.758 至 16.276 | 8.846 至 13.929 |
| 总时间 MAD（秒） | 0.972 | 1.423 |
| Film 中位数及 MAD（秒） | 7.227 ± 0.747 | 4.093 ± 0.538 |
| 美肤蒙版中位数及 MAD（秒） | 1.979 ± 0.310 | 2.008 ± 0.098 |
| 进入 Film 前进程占用（MiB） | 3401.0 | 3144.0 |
| Metal 临时分配（MiB） | 2928.8 | 2013.6 |
| 进程峰值 RSS（MiB） | 3547.5 | 3290.0 |
| 导出结束、批次仍在时的进程占用（MiB） | 2881.5 | 3346.5 |
| 系统压缩页折合数据量（MiB） | 3009.0 | 792.5 |

MAD 是相对中位数的绝对偏差中位数。Film 和蒙版各自的 MAD 下降，但整张导出的 MAD 上升。扣除 Film 的时间 MAD 为 0.195 → 0.519 秒。唯一一对变慢 0.434 秒，首张上游合成捕获耗时 2.418 → 3.831 秒。最慢的新版样本则有 6.694 秒花在 Film，无法归结为单个固定阶段。内存数据是各自的中位数。系统压缩页包含其他进程。批次内导出结束时占用增加，不能按节省的 Metal 字节数推断整机常驻内存。

[第二台 macOS 26 测试机](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52375817889)另跑[16 对独立进程](benchmarks/1.5.0-beta.24-portrait-repeat.csv)。每组四对，按旧新、新旧、新旧、旧新的顺序交错，共四组。仍为 7 GiB 内存和虚拟化 Metal，使用同一张 4242×2828 人像及同一对安装包。各指标按本机统计，不混合两台机器的计时。

| 指标 | beta.21 | beta.24 |
| --- | ---: | ---: |
| 首张人像导出中位数（秒） | 13.241 | 11.674 |
| 最短至最长（秒） | 11.117 至 21.191 | 9.655 至 18.946 |
| 总时间 MAD（秒） | 1.471 | 1.535 |
| Film 中位数及 MAD（秒） | 6.672 ± 0.832 | 4.875 ± 0.926 |
| 进程峰值 RSS 中位数（MiB） | 3547.7 | 3289.1 |
| 导出结束、批次仍在时的进程占用（MiB） | 1666.6 | 3343.7 |
| 系统压缩页折合数据量中位数（MiB） | 3515.2 | 2235.2 |
| 系统换出量中位数（MiB） | 17.9 | 0.0 |

这台机器 16 对中有 14 对导出更快，15 对 Film 更快，16 对峰值 RSS 更低。两个版本最慢的样本都在前两对中，新版最慢的一次 Film 用了 9.490 秒，捕获用了 3.912 秒。两批独立测试合计 24 对，21 对导出更快，24 对 RSS 峰值更低。两批最慢一次各缩短 2.35 和 2.24 秒，但典型的时间偏差没有稳定下降。保留这一问题。后续需在可控负载的实体机上分开记录 Metal 命令等待、GPU 执行、上游合成和系统内存活动，目前数据不支持将所有慢帧归因于内存不足。

#### 最终验收范围

[167 个主测试进程](benchmarks/1.5.0-beta.24-checks.csv)均正常退出，Windows 46 个、macOS 15 共 58 个、macOS 26 共 63 个。另有 4 个 Windows 进程和 32 个 macOS 26 进程进行上述补测。合计 203 个进程，无崩溃和 Python 上下文警告。两个 Mac 的工作线程探针都为零。Windows 探针仍观测到工作线程上的 Python 调用，不能据此声称所有平台均无工作线程回调。

112 次完整导出包括主测试 36 次 JPEG 输入、12 次 DNG 输入、24 次 Mac 独立首张，以及 Windows 8 次和 Mac 32 次补测。各自平台同一输入下，两版 Film 浮点 RGBA、解码后的 JPEG 像素和人像非空蒙版的 SHA-256 均一致。未发现残留的临时 EXR。远端用可重建的测试图和项目人像素材生成输入，没有上传个人原片。本次结论仅涵盖这些输入、参数与测试硬件，不代表所有相机、独显、实体 Mac 或与 Capture One 的直接对比。

## 2026-12-29 · 1.5.0 正式版 · 安装包与渲染验收

从 `7150d6e`（beta.24）转为正式版。构建提交 [`1a742eb`](https://github.com/shawnyhu/RAW-Photo-Editor/commit/1a742eb5dcf1f2f9b2236cb75f4ebea4ee1108d6) 更新了版本号、README、用户指南和变更记录。用 Blender 5.3.0 构建并验证一次安装包。解压比对两个版本全部 175 项，仅 `blender_manifest.toml` 的版本号不同。后续提交只补充本条验收记录。

[验收脚本](https://github.com/shawnyhu/RAW-Photo-Editor/blob/c2d98321bce94d5c339a5921d6ba8e3936a72b5c/run_cases.py) 在每台托管机上校验并离线安装同一份 ZIP。对照包为 beta.24，SHA-256 为 `87c72fc1b44cef118215611e43a364ec4bbdca56792ea3bec19cb18b802a040f`。下表按环境统计实际运行的 Blender 测试进程数。安装步骤和环境检查另计。

| 系统和 Blender | 正式版 | 对照版 | 结果 | 正式版安装包 SHA-256 |
| --- | ---: | ---: | --- | --- |
| [Windows Server 2025 x64 · 5.3.0](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52407302028/job/162110541013) | 36 | 2 | PASS | `37943be2c86f1ac3322422e65521d29a1e526373374eda5b83fa27585f2e355f` |
| [Windows 复测 · 5.3.0](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52408397867/job/162114225641) | 5 | 0 | PASS | `37943be2c86f1ac3322422e65521d29a1e526373374eda5b83fa27585f2e355f` |
| [Windows 复测 · 5.3.1](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52408397867/job/162114225517) | 5 | 0 | PASS | `37943be2c86f1ac3322422e65521d29a1e526373374eda5b83fa27585f2e355f` |
| [macOS 26.7.3 arm64 · 5.3.1](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52407302028/job/162110541035) | 37 | 2 | PASS | `37943be2c86f1ac3322422e65521d29a1e526373374eda5b83fa27585f2e355f` |

主测试覆盖离线安装、RAW 与普通图像、自动曝光、变换、美肤、胶片、色阶、导出清理、新建工作区、1:1 平移、切图缓存、调参、色彩管理、撤销重做和预览压力测试。两版合计完成 16 次六节点对照导出。每个平台在独立配置中对照两版，使用 4242×2828 的 [JPEG 人像](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52407302028/job/162110540997) 和 [DNG 人像](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52407302028/job/162110540951)，每种输入每版 2 张。同平台逐张对照，非空人像蒙版、Film 浮点 RGBA 和最终 JPEG 解码像素的 SHA-256 均一致，无临时 EXR 残留。

### Windows 预览期间的上下文警告

[Windows 窗口测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52407302028/job/162110541018) 的 `adaptive_preview_ui-reuse` 进程在首次适配画面时开始记录 `Python context internal state bug`，共 4319 行。6 次切图的 21 次绘制检查都通过，进程正常退出。使用同一安装包在 5.3.0 与 5.3.1 各复测 4 轮，共 48 次切图、179 次绘制检查，均通过且未复现警告。两版宿主的独立探针各观察到 36 次工作线程 Python 调用。此前不加载插件的对照也曾复现类似警告，详见上文的宿主实验。当前无法保证警告不再出现。

### 验收范围与限制

[macOS 15 首轮](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52407302028/job/162110540967) 因托管机容量不足而取消，未启动 Blender。[补测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52409706179) 在记录时仍排队，未计入表中。上节 macOS 15 结果来自 beta.24。

macOS 26.7.3 的探针未记录到工作线程 Python 调用，无上下文警告。锁定焦点往返切换两张 6048×4032 照片，四次显示均正确，回访时读取的浮点图块与首次一致。Windows 使用 Mesa 软件 Vulkan，Mac 使用虚拟化 Metal。结果仅适用于本次输入与测试配置。正式版沿用 beta.24 的渲染代码，macOS 26 首张人像耗时仍有波动。发布前核对了 Exiv2、Brotli 和 Python 对应源码的下载与校验值。

## 2026-12-29 · 1.5.0 补测和 1.5.1 人像与预览优化

### 1.5.0 的 macOS 15 验收补录

上次发布时排队的 [macOS 15.8.3 Apple Silicon 作业](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52409706179/job/162118611992)已完成。Blender 5.3.1，正式包 SHA-256 `37943be2c86f1ac3322422e65521d29a1e526373374eda5b83fa27585f2e355f`。正式版 37 个进程、beta.24 对照 2 个进程均通过。JPEG、DNG 人像合计 8 次六节点导出的蒙版、Film RGBA 浮点和最终 JPEG 解码像素均与同机对照相符。两张 6048×4032 照片锁定焦点往返，四次共 176 次绘制检查，回访图块浮点值完全一致。没有上下文警告，窗口探针记录 0 次工作线程 Python 调用。

### Windows 5.3 工作线程与实际用卡

1.5.0 中 Windows 的标准照片卡仍从合成工作线程执行 Python 自定义节点的 `poll`，存在与主线程同时进入宿主上下文计数的机会。上次偶发的 4319 行错误来自同一个测试进程。触发时序不固定，只统计警告行数会漏掉仍存在的回调。

`8cb9335` 在 Windows 版 Blender 5.3 的交互窗口启用原先针对 Mac 的 [原生组预览](../blender_raw/native_preview.py)。原卡保留参数和处理树，由 Blender 原生组接入同一输入并计算预览。导出快照、保存和复制仍按原有规则处理。手工改线、共享、动画和静音等自定义布局有独立保护，不对任意第三方子图作零回调保证。没有屏蔽日志。

[5.3.0 窗口](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52427970022/job/162180224658)与 [5.3.1 窗口](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52427970022/job/162180224681)各自安装 1.5.0 和 beta.1。两个版本的宿主在 `viewer_keep_focus_ui` 中均从 36 次工作线程调用降为 0 次，新版六节点压力测试各 0 次。在不加载探针的缓存复用测试中每个宿主各跑 4 轮，两端合计 48 次切图、171 次绘制检查均通过，未发现上下文警告。另测了平移、快速切图、调参、色彩管理与撤销重做。不能据此认定 Blender 自身的计数问题已修复。

[设备检查](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52427970022/job/162180224711)实际返回 `llvmpipe (LLVM 21.1.8, 256 bits)`。Windows 托管机使用软件 Vulkan。Film 的原生 Vulkan 选择器优先选满足计算要求的独显，`SPEKTRAFILM_VULKAN_DEVICE_INDEX` 可覆盖自动选择。`spektrafilm_engine.backend_info()` 复用原生可用性探测并缓存适配器名称。`film_node.py` 在 Windows 的 Devices 面板分别显示 Film 选择、Blender 显示设备和当前场景的合成设备。预览长边超过 8192 像素或软件显示时，`compositor._fit_compositor_device` 会把使用 GPU 的场景合成器切到 CPU，条件解除后恢复。后台全精度 CPU 合成与 Film 的 Vulkan 计算并存。不能用 Cycles 偏好、软件测试机的耗时或 Blender 的显示卡名称反推个人电脑的 Film 负载。

### Apple Silicon 生产颗粒与内存

[beta.1 构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52427511728)使用 `metal-grain.patch` 修改 Metal 主机和内核。1.5.0 已跳过不用的计算通道，但每个像素仍预留 12 个浮点位置，相邻线程为同一通道访问相隔 48 字节的数据。现在同一通道连续，按配置分配 3、9 或 12 个 FP32 平面。颗粒生成、横向与纵向模糊、边界采样和密度求和使用同一布局。密度曲线表和 Synthesis 保留原有间距，胶片参数、采样顺序、精度和输出尺寸不变。新版动态库在编译运行时内核前检查布局标记，避免用旧内核访问较小的分配。

`metal_pipelines.py` 只在受保护、同步、直接执行 DIR 的人像路径上，把最后一次访问已完成的临时资源标为可回收。保留颗粒强度与饱和度仍需读取的基底密度，以及源和目标图像。新增设备和命令计时。设备时间戳只覆盖报告的 GPU 时段，主机耗时还可能受队列、内存、虚拟化和调度影响。

[beta.2 构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52429287371)用于验证进一步减少 CPU 与 GPU 间等待的收益。仅在触发保护的 800 万到 1600 万像素人像、直接 DIR、Production 颗粒、直接输出且没有印片扩散时合并相邻命令。保留资源最后一次使用和内存回收前的同步边界。更大照片、预览、外部缓冲和普通未受保护的渲染不走此分支。`submits` 记录提交次数。Windows 的 DLL 与着色器在五份安装包里逐字节相同。

[beta.3 构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52434670035)沿用 beta.1 的逐段提交。修复了内存统计。DIR 和颗粒使用同一块缓冲区时，分配量是两者的最大值，节省量是两者的最小值。原先按前者大小计入节省量，在关掉子层或使用部分 DIR 分支时偏高。该计数只用于诊断。内存分析用实际申请量 `scratch_allocated_bytes`。原有 `tests/metal_scratch.py` 遗漏两项补丁且只验证 12 通道，现从生成代码取实际平面数、DIR 和颗粒分配表达式，覆盖 3、9、12 通道。3072 组配对配置在校正前有 80 组计数不符，校正后全部一致。同步检查缓冲区别名与生命周期。

| 安装版本 | 插件提交 | 安装包 SHA-256 |
| --- | --- | --- |
| 1.5.0 | `7c4bdcc` | `37943be2c86f1ac3322422e65521d29a1e526373374eda5b83fa27585f2e355f` |
| 1.5.1-beta.1 | `8cb9335` | `03141abf8308c594001e6b3bfd3a4b090e7d51c0eb837d0cfbbc5f0de70db41f` |
| 1.5.1-beta.2 | `89b3100` | `9b4d5fcee45803c07fed0f8d813cabbe1405be1c5a47c37951c4e80519ad4ad3` |
| 1.5.1-beta.3 | `8ac3b6d` | `56ac81463f0093c2701b7d0619d10d93a9208ff7f48b253c24de544da0eb158d` |
| 1.5.1-beta.4 | `deaca77` | `298cc5680a85140e8836a9e8251b5ce5bfb7b845573bd5e0240e7066fc1ff3a5` |

### 完整工作流观测

每个版本用独立的 Blender 配置安装。输入为 4242×2828 生成图卡，JPEG 与 DNG 人像图卡包含仓库的 `tests/fixtures/astronaut.png`，不使用私人样片。使用 `tests/jpeg_workflow_render.py`，Raw Reader、Raw Developer（−0.25 EV）、Retouch、水平翻转、Eterna 250 Production 颗粒、自动色阶全部启用。输出质量 95。人像要求实测蒙版非空。计时含一次导出请求内的显影、合成、胶片、编码和元数据，不含 Blender 启动、样本构造和校验摘要。每行计时只在同一托管机内比较。Windows 前三轮每组两次反向配对，beta.4 每组一次配对，每进程连续导出两张。Mac 连续组每版本一次进程，每组依次导出三张。表中单位是秒，中位数包含第一张。

| 系统与版本 | 输入 | 1.5.0 导出 | 新版导出 | 1.5.0 Film | 新版 Film |
| --- | --- | ---: | ---: | ---: | ---: |
| [Windows · beta.1](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52427970022/job/162180224701) | JPEG 人像 | 128.87 | 131.43 | 121.62 | 124.24 |
| [Windows · beta.1](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52427970022/job/162180224795) | DNG 人像 | 122.00 | 126.38 | 115.50 | 119.32 |
| [Windows · beta.1](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52427970022/job/162180224818) | JPEG 图卡 | 123.02 | 129.54 | 116.39 | 123.16 |
| [Windows · beta.2](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52429775258/job/162186227502) | JPEG 人像 | 122.39 | 127.25 | 115.92 | 120.69 |
| [Windows · beta.2](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52429775258/job/162186227623) | DNG 人像 | 75.25 | 68.23 | 70.02 | 63.77 |
| [macOS 26 · beta.1](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52427970022/job/162180224705) | JPEG 人像 | 15.48 | 13.95 | 7.52 | 5.80 |
| macOS 26 · beta.1 | DNG 人像 | 17.09 | 14.58 | 8.00 | 7.27 |
| macOS 26 · beta.1 | JPEG 图卡 | 13.26 | 14.68 | 5.85 | 4.35 |
| [macOS 15 · beta.2](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52429775258/job/162186227519) | JPEG 人像 | 7.09 | 7.03 | 2.35 | 1.75 |
| macOS 15 · beta.2 | DNG 人像 | 9.36 | 8.49 | 2.71 | 2.16 |
| macOS 15 · beta.2 | JPEG 图卡 | 11.22 | 12.32 | 3.23 | 3.02 |
| [macOS 26 · beta.2](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52431863155/job/162200259553) | JPEG 人像 | 9.29 | 7.01 | 4.93 | 2.35 |
| macOS 26 · beta.2 | DNG 人像 | 10.58 | 8.01 | 5.47 | 3.34 |
| macOS 26 · beta.2 | JPEG 图卡 | 8.50 | 7.75 | 3.96 | 3.30 |
| [Windows · beta.3](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52435060136/job/162204084442) | JPEG 人像 | 84.54 | 88.40 | 79.11 | 83.55 |
| [Windows · beta.3](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52435060136/job/162204084520) | DNG 人像 | 82.54 | 83.01 | 76.95 | 77.81 |
| [Windows · beta.3](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52435060136/job/162204084431) | JPEG 图卡 | 75.14 | 79.48 | 70.92 | 74.72 |
| [macOS 26 · beta.3](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52435060136/job/162204084531) | JPEG 人像 | 12.58 | 9.41 | 5.24 | 3.06 |
| macOS 26 · beta.3 | DNG 人像 | 13.90 | 10.12 | 6.37 | 2.99 |
| macOS 26 · beta.3 | JPEG 图卡 | 12.14 | 10.49 | 5.44 | 3.70 |
| [macOS 15 · beta.3](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52438461350/job/162215382761) | JPEG 人像 | 12.83 | 11.36 | 3.51 | 2.35 |
| macOS 15 · beta.3 | DNG 人像 | 11.76 | 13.08 | 3.22 | 2.67 |
| macOS 15 · beta.3 | JPEG 图卡 | 10.31 | 11.50 | 2.63 | 2.18 |
| [Windows · beta.4](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52439411880/job/162218578778) | JPEG 人像 | 134.23 | 122.59 | 127.90 | 116.33 |
| [Windows · beta.4](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52439411880/job/162218578850) | DNG 人像 | 86.70 | 84.98 | 81.66 | 79.71 |
| [Windows · beta.4](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52439411880/job/162218578771) | JPEG 图卡 | 82.52 | 84.50 | 77.71 | 79.68 |
| [macOS 15 · beta.4](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52439411880/job/162218578830) | JPEG 人像 | 7.83 | 7.51 | 2.61 | 1.48 |
| macOS 15 · beta.4 | DNG 人像 | 8.86 | 7.43 | 2.57 | 1.41 |
| macOS 15 · beta.4 | JPEG 图卡 | 8.76 | 7.72 | 2.74 | 1.90 |
| [macOS 26 · beta.4](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52439411880/job/162225799922) | JPEG 人像 | 10.72 | 7.46 | 4.74 | 2.47 |
| macOS 26 · beta.4 | DNG 人像 | 10.74 | 8.79 | 4.44 | 3.03 |
| macOS 26 · beta.4 | JPEG 图卡 | 10.60 | 9.43 | 4.49 | 4.16 |

前两个 Windows 人像 JPEG 组中位数都略慢。DNG 一组慢一组快。仅凭每组 4 张且 GPU 为软件实现的结果，不能推断独显的速度。第二轮 [Windows 5.3.0 回调探针](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52429775258/job/162186227630)也是 36 → 0。又做 24 次切图、102 次绘制检查，无警告。

首台 macOS 26 机器的 JPEG 人像 Film 耗时为 9.86、7.23、7.52 → 5.95、5.70、5.80 秒。受保护的单次渲染临时分配从 2,111,368,596 降至 1,823,455,572 字节，少 274.6 MiB。JPEG 图卡从 3,071,078,676 降至 2,783,165,652 字节。累计分配与进程峰值、实际回收量须分别解读。DNG 人像第一张新版用时 18.50 秒，旧版 17.09 秒。新版该次命令同步计时为 8.37 秒，设备时间戳合计 1.85 秒。这一差值包括主机调度等开销，不能直接当成 GPU 执行时间。macOS 15 未触发保护，测试覆盖普通路径。两台 Mac 的图卡 Film 中位数下降，但整次导出中位数上升。

[beta.3 的 5.3.0](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52435060136/job/162204084523) 和 [5.3.1](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52435060136/job/162204084460) 均再次测得 36 → 0，两个压力探针也都为 0。另有 48 次切换、167 次绘制检查通过。三版累计 120 次切换、440 次绘制检查。beta.3 的 Windows 核心组通过 13 项检查，包含设备选择、原生组还原、完整工作流、内存保护与缓冲清理。

Windows beta.3 的 JPEG 人像、DNG 人像与图卡导出中位数分别上升 4.6%、0.6%、5.8%。JPEG 人像四次中有一次耗时 100.14 秒，其中 Film 占 94.16 秒。三轮 Windows 人像 JPEG 组均未测得稳定提速。没有足够证据将差异归因到某个代码环节。独显上的运行时间和负载仍需硬件测量。

### macOS 26 逐次启动的人像测试

[三版顺序实验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52431863155/job/162200259553)在同一台 macOS 26.7.3 Apple Silicon 虚拟机上运行。每轮让三个独立的 Blender 进程分别导出同一张全尺寸 JPEG 人像，三版的六种先后顺序各重复两次。共 36 次，全部触发内存保护。每次都从新的 Blender 进程开始，系统级缓存有可能在各进程之间保留。以下均为秒，MAD 是各次耗时与该组中位数之差的绝对值的中位数。

| 版本 | 首张中位数 | MAD | 最慢 | Film 中位数 | Film MAD | Film 最慢 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.5.0 | 9.527 | 0.620 | 16.160 | 4.774 | 0.326 | 6.746 |
| beta.1 | 8.417 | 0.358 | 9.675 | 3.613 | 0.354 | 4.764 |
| beta.2 | 8.054 | 0.393 | 9.080 | 3.186 | 0.131 | 3.832 |

相对 1.5.0，两套方案各有 11 轮较快。旧版的最长样本出现在全组首轮，蒙版与捕获也有额外开销。进程峰值中位数约为 3289 MiB，三版接近，不能把 274.6 MiB 临时分配降幅当作常驻内存降幅。没有观测到换出。系统压缩计数有变化，但它也统计其他进程的活动。

beta.2 每帧 7 次提交，在 12 轮中有 8 轮快于 beta.1。Film 内的波动减小，但整次导出中位数的额外收益仅约 0.36 秒，整次 MAD 未降低。已处于保护模式的指令组若因内存不足失败，现有策略没有回退到逐段提交的机会。因此 beta.3 采用 beta.1 的逐段提交，未合入该分组实验。

[beta.3 与 1.5.0 的配对复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52435060136/job/162204084531)在另一台 7 GiB macOS 26 测试机上运行。12 对中 10 对新版更快，中位数 10.540 → 9.874 秒，MAD 0.790 → 0.761 秒，最长 14.110 → 12.593 秒。Film 中位数 4.145 → 3.006 秒，Film MAD 0.395 → 0.558 秒。最慢的新版第 7 张同时出现上游捕获用时 3.675 秒和 Film 用时 4.186 秒。设备准备等待最长 0.6 毫秒。没有证据表明继续预热管线就能解决这些波动。每帧临时分配的差值和三版实验一致。

### 2440 万像素的窗口回访

上述任务还单独运行了 `adaptive_preview_ui-large`。第一次切换到蓝图正常，第二次切回红图时 Reader 和 Viewer 均为 6048×4032，日志未出现读取到目标颜色的标记。整个进程在 700 秒时被外层测试终止，遗漏完成标记，原始结果 -2 保留在表内。窗口用例没有开启颗粒，失败与 42 次成功的对照导出分开记录。日志没有出现 Python 上下文警告，也没有崩溃报告。

beta.4 将原有 macOS 15 原生 Viewer 刷新扩展到 macOS 26。只在锁定焦点、切回超过 1200 万像素的同一视域、照片和当前处理栈签名匹配时请求刷新。合成器忙碌时由仍然有效的请求在空闲后处理，只标记启用预览的组。没有新增整张读取。与 beta.3 的两个安装包解压比对，差异限于版本清单和 `focus_cache.py`。

`tests/focus_cache_limits.py` 增加支持平台、未启用保护、恰好 1200 万像素、签名过期和缓存缺失的检查。大图测试每阶段等待上限收紧至 240 秒，定期打印空闲状态下的错误像素计数和正在合成的次数，保留原来的条纹、中心颜色和定位精度要求。

[补充的 macOS 26 对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52439111189/job/162217590506)按 beta.3、1.5.0、1.5.0、beta.3 顺序启动四个独立进程。16 次切换、476 次绘制检查全部通过，最大焦点偏移 0.0072 像素。每个进程首次读取两个图块，回访浮点像素相同。这组对照未复现首次超时，缺少当次卡住时的像素值，不能断言旧帧就是唯一原因。beta.4 的额外刷新是对这类风险的预防。

### beta.4 安装包复验

[Windows 5.3.0](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52439411880/job/162218578840) 与 [5.3.1](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52439411880/job/162218578744) 的预览探针均为 36 → 0，压力测试回调为 0。48 次切图、172 次绘制检查全部通过，没有记录到上下文警告。Windows 四版合计 168 次切图、612 次绘制检查。[14 项核心检查](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52439411880/job/162218578772)包含新增的回访条件测试。设备为 llvmpipe 软件 Vulkan。12 次六节点对照导出中两种人像中位数下降，图卡上升。每版每类仅两张，仍不足以推断 Windows 独显的性能。

[macOS 15.8.3 的 beta.4](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52439411880/job/162218578830)在 Blender 5.3.1 中通过 31 个测试进程，包括 18 次完整导出、12 项 Metal 颗粒逐项对照、窗口探针和 4 次大图切换，后者检查 166 次绘制，回访图块的浮点像素一致。人像组启用 Retouch，JPEG 与 DNG 各三对。前三版的同类测试跨机器耗时差异较大，每个结果只与该机配对的正式版比较。

[macOS 26.7.3 的 beta.4](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52439411880/job/162225799922)在 7 GiB Apple Silicon、Apple Paravirtual Metal 和 Blender 5.3.1 上通过 56 个进程。两次大图回访共 8 次切换、349 次绘制检查，中心误差最多 0.0072 像素。每个进程只读回两个选区，回访 FP32 图块与首次完全一致，未见超时。有限轮数不足以排除其他负载或系统上的偶发问题。

12 对独立进程首张 JPEG 人像全部快于同机 1.5.0。导出中位数由 9.024 降至 8.064 秒，最长由 10.700 降至 8.778 秒，整组极差由 2.079 降至 1.752 秒。整体 MAD 由 0.286 升到 0.432 秒。Film 中位数由 3.652 降到 2.387 秒，Film MAD 由 0.152 降到 0.143 秒。临时分配减少 274.6 MiB，进程峰值中位数基本持平。连续三张 JPEG 人像的 MAD 由 0.525 降到 0.055 秒，DNG 人像由 0.544 降到 0.182 秒。最慢首张变快，首张的常见波动仍在。不能声称不同负载下的耗时已经稳定。

[最终同包验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52439411880)共 129 个 Blender 测试进程，beta.4 占 102 个，1.5.0 对照占 27 个。36 对六节点导出覆盖 Windows 6 对、macOS 15 共 9 对、macOS 26 共 21 对。两个 Mac 各自进行 12 项独立颗粒对照。该安装包的所有验证作业通过。整个迭代共记录 415 个测试进程和 286 次导出，包含前述 beta.3 的一次未完成回访进程。所有测试进程均未记录到 Python 上下文警告。

### 结果复查

进程、安装包与上下文检查见[进程数据](benchmarks/1.5.1-beta.4-checks.csv)，同机逐帧结果见[六节点数据](benchmarks/1.5.1-beta.4-renders.csv)，各配方的原生浮点摘要见[颗粒数据](benchmarks/1.5.1-beta.4-grain.csv)。使用 `python3 tests/portrait_records.py dist/raw_photo_editor-1.5.1-beta.4.zip` 离线复核。每行以 GitHub Actions 作业 ID 标识机器，跨作业不做像素相等或绝对速度断言。部分 Apple Silicon 队列因没有空闲测试机而取消，未启动的进程不计入结果。重排作业时 GitHub 会复制其他已完成作业的日志，重复的日志只统计一次。

`tests/metal_grain_parity.py` 使用非整齐尺寸、胶片切换与重复访问，覆盖 Eterna 250、Eterna 500、Portra 400 和 Acros，包含四层、关闭子层、模糊开关、强度与饱和度、Preview 和 Synthesis 路径。对照均保持原生 RGBA 四个浮点通道一致。六节点导出的 Film 浮点数据、JPEG 解码像素及人像蒙版均与同机的 1.5.0 按样片逐张相符，没有中间 EXR 残留。没有通过降低分辨率、精度、颗粒采样或跳过 Retouch 来换取速度。以上结论限于所测设置。

## 2026-12-29 · 1.5.1-beta.5 快速选片和筛选范围

### 选片与精修分开

上一版已经能用方向键在 Viewer 中查看上一张和下一张照片，并锁定 1:1 对焦点。每次切换都需要激活照片场景。看连拍的表情、构图和闭眼情况时，用户通常只打算精修其中几张。

本轮参考了 [Capture One 的选片模式](https://support.captureone.com/hc/en-us/articles/7185822431645-Culling-images)和[固定参照图](https://support.captureone.com/hc/en-us/articles/360002481017-Compare-Variant-Pro-Studio)、[Lightroom Classic 的打分与前进快捷键](https://helpx.adobe.com/lightroom-classic/desktop/organize-photos-in-lightroom-classic/flag-label-rate-photos.html)以及 [digiKam 的并排比较](https://docs.digikam.org/en/light_table/lighttable_advanced.html)。[darktable 社区问题 20939](https://github.com/darktable-org/darktable/issues/20939)记录了打分后照片不再满足筛选条件，浏览位置随之跳回开头的情况。该反馈用来设计复现用例。上述资料涉及操作设计，不提供与本插件同机同图的速度结论。

- `quick_cull.py` 固定开始时的筛选顺序，按照片 UID 和原片路径检查身份。评分、标记和本轮撤销都在内存里完成。提交前先检查所有目标，避免另一窗口修改相同的照片后只写入一半。比较模式只给候选片打分。新候选尚未显示时不接受评分，防止快速连续输入给下一张误打分。
- `cull_draw.py` 在当前 Viewer 里绘制预览。固定参照后按住任一画面可按相对坐标同时放大两张照片。它不校正两张间的主体移动。顶部提示隐藏了编辑效果。窄窗口可能看不到 Viewer 标题栏末尾的按钮，所以在图库导入、导出旁也提供入口。
- `cull_preview.py`、`worker.py` 和 `raw_backend.py` 只在本轮保留最多五份 1600 像素长边的 RGB8 数据，当前显示最多两份预览纹理。原片链接或已展开的嵌入原片可直接读。没有嵌入预览的 RAW 不为选片解码传感器，优先回退到未编辑的图库缩略图。预览请求与导出分离。突然跳过一组照片时，丢弃过时任务，回收在后续定时器完成。读取结果时、切换时和标记前检查路径、大小和修改时间。工作区不会持续监控外部文件。
- `gallery.py` 的筛选面板显示可见总数及隐藏的已选数量。**Select Only Visible** 替换选择，零匹配时保留原选择。**Clear Filters** 保留选择和编辑状态。**Select Picks** 只选本轮范围内的全部已标记照片，其中包括本来已标记的照片。如果提交后有入选照片被条件隐藏，提示具体数量。原有图库批量评分操作和 Viewer 方向键行为保留。

### 验证范围

在 Linux 上用 Blender 5.3.0 的开发配置、软件 OpenGL 和虚拟显示器检查窗口绘制、导航和键盘输入。开发配置只用于本地验证。首次混合序列的 Linux 配置缺少 rawpy 和 pyexiv2，前 20 张 JPEG 通过，最后的 ARW 没有大预览。补齐测试配置的 rawpy 0.28.0 和 pyexiv2 2.16.1 后，连续查看并标记 20 张构图不同的测试 JPEG 和 1 张实机 Sony HQ ARW，逐张核对当前候选、预览内容或尺寸、缓存上限和最终标记。ARW 预览为 1600 × 1069，整个选片过程中 `jobs.open_preview` 调用 0 次，图库原选择和当前场景保持不变。私人原片未进入仓库、安装包或云端测试。

`tests/quick_cull_ui.py` 使用 NASA 公开人像检查连续按键、自动前进与 Shift 覆盖、并排比较和交换、按住放大、本轮撤销与重做、取消确认、提交、选择入选照片、仅打开最终候选和 Blender 整轮撤销。另见 `tests/quick_cull_state.py`、`tests/gallery_filter_scope.py`、`tests/cull_decode.py` 和 `tests/viewer_navigation_ui.py`。正常工作流和局部 1:1 预览仍按原来的逻辑工作。预览长边上限、相机 JPEG 画面和显示变换均限制了可判断的细节，最终对焦和颜色需要在显影后检查。

### 同包验收与复查

安装包 `raw_photo_editor-1.5.1-beta.5.zip` 的 SHA-256 为 `66cbe81d85121d007790bdbc3ee84a8e3a345dd6e762359a4c00aa6febdfa441`。GitHub Actions 在 Ubuntu 上重建并对照安装包摘要，分别用新的 Blender 用户目录安装候选版与公开 1.5.0。两个版本在每台测试机上分别导出 3072 × 2048 的带 ICC 人像 JPEG 和生成的 Bayer DNG 人像图卡。两种输入都经过 Raw Reader、Raw Developer、Retouch、Transform、Film Simulation 和 Auto Level，启用 Fujifilm Eterna 250 的 Production 颗粒。比较同机的人像蒙版、胶片阶段 RGBA 浮点像素和最终 JPEG 解码像素摘要。

[首轮验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52450835428)的状态测试直接比较了临时文件名字符串。插件会规范化源路径，macOS 临时目录存在符号链接，Windows 也可能使用路径别名。提交 `4dac101` 改用真实路径作为期望值，在 Linux 临时目录使用符号链接复现检查后，以同一安装包启动[跨平台复验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52451255578)。这次只修改测试，保留了第一轮的记录。

[验证明细](benchmarks/1.5.1-beta.5-validation.csv)中的 `process_s` 包含 Blender 启动和验证，`render_s` 对应实际导出工作进程的计时。固定次序的小样本用于回归检查。Windows 托管机使用 Mesa 软件 Vulkan，Apple Silicon 为托管环境，无法据此判断实体独显、日常打分节奏或与其他应用的速度差距。

复验在 Windows Server 2025 x64、macOS 15.8.3 和 macOS 26.7.3 的 Blender 5.3.1 上各启动 10 个进程，30 个全部通过，Python 上下文警告为 0。首轮 30 个进程中只有三台机器各一次的路径断言失败。两轮共完成 12 组同机对照，三项像素摘要逐组一致。

| 复验环境 | 人像 JPEG，1.5.0 → beta.5（秒） | 人像 DNG，1.5.0 → beta.5（秒） |
| --- | ---: | ---: |
| Windows x64，软件 Vulkan | 50.41 → 61.56 | 53.41 → 50.30 |
| macOS 15，Apple Silicon | 10.53 → 6.45 | 6.89 → 7.45 |
| macOS 26，Apple Silicon | 11.45 → 7.76 | 7.79 → 7.06 |

其中 Windows 的 JPEG 和 macOS 15 的 DNG 在复验时耗时上升。每种输入各版只测一张，且 1.5.0 先运行，未控制着色器缓存。不能用该表推断平均性能。选片的直接收益是浏览时跳过激活其他照片和请求显影的步骤。

## 2026-12-29 · 1.5.1-beta.6 在编辑视口自动加载原尺寸照片

用户希望翻到一张照片时，视口已经开始准备原尺寸细节。beta.5 的 Quick Cull 需要另外进入模式，内嵌预览也无法确认当前显影结果。已删除该入口、绘制层、解码分支和专用快捷键，保留图库的筛选提示和隐藏选择保护。

### 交互和调度

- 旧的分辨率选择只看当前显示尺寸。适屏已够清晰时，即使照片停留很久也可能直到第一次放大才读取全尺寸。[viewer_resolution.py](../blender_raw/viewer_resolution.py) 使用已完成的合成记录，并观察半秒内照片和视野是否保持稳定。在照片工作区里才会自动请求原尺寸。构图不变，用户仍可在照片上双击或按 Z 定点放大。屏幕容纳不了全部原图像素时，适屏显示仍会缩小。
- [adaptive_preview.py](../blender_raw/adaptive_preview.py) 和 [edited_preview.py](../blender_raw/edited_preview.py) 沿用原有的全尺寸缓存和视图恢复路径。第一遍 Film 扫描忙时可先解码，完成后再检查原片、显影配方和当前状态。切换照片时取消旧的自动读取。在解码期间替换原片也不会把旧结果写入共享缓存。
- 自动读取前按估算的照片面积预留内存和缓存空间，余量不足时继续按缩放需求加载。适屏不再因为停留超过 1.8 秒就降档。可用内存低于 512 MiB 时允许原有的降档流程回收内存，本次选中期间暂停再次自动升档，仍可手动放大。
- [jobs.py](../blender_raw/jobs.py) 优先调度当前照片，解码并发上限仍为两个。原片链接、配置和已有缓存匹配时可直接复用。[compositor.py](../blender_raw/compositor.py) 仅在解码键、路径和校准信息匹配时允许默认的自动相机输入复用 Reader 的结果。不同白平衡和配置仍单独处理。
- [gallery.py](../blender_raw/gallery.py) 只在照片 Viewer 的取样工具下处理无修饰键的方向键。上、左为上一张，下、右为下一张。遵循筛选和首尾边界，保留原有按键绑定以及兼容构图的锁定查焦。

### 复现和验证

[窗口测试](../tests/adaptive_preview_ui.py)先不放大，等到 Reader 和 Viewer 同时为 3600 × 2400，检查颜色和两像素条纹对比度，再静置 2.6 秒确认未退回小图。随后放大、平移、回到适屏，按下、上方向键。每张图完整读取一次。另有两个专门用例控制结果返回的时机，分别检查读取中放大、读取中切走再返回。这两个用例只验证行为。

Linux 开发窗口首次检查中，从原尺寸缓存直接重新适屏和从 1024 像素预览适屏后原位细化相差约 0.7%。前者由 Blender 重新计算边距。跨照片适屏沿用 2% 的容差，同时要求中心偏差小于 1 像素。同一张照片细化仍要求宽高变化在 0.2% 内。开发配置缺少 rawpy 时 DNG 测试中断，补齐隔离环境的 Linux 依赖后已通过。交付包只支持 Windows x64 和 Apple Silicon。

[六节点和按键测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52484002785)与[默认双节点和中途切换测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52484758467)共用安装包 SHA-256 `6b029612a24925c62a5f521e61f0b4d139d577d832a256183acb175ccab80a2a`。在[验证明细](benchmarks/1.5.1-beta.6-viewer.csv)中保留每个 Blender 进程的测试、安装包、耗时和上下文警告数。[复测方式](development.md#照片视口自动细化和方向键151-beta6)。

### 怎么读这些时间

在 Blender 5.3.1 里用同一对合成图卡测试。选中第一张后，`fit_first_s` 记录视口出现目标颜色，`reader_native_s` 记录首次观察到 Reader 为原尺寸，`fit_native_s` 记录读到全尺寸 Viewer 的正确像素并检查线对。三列均从选中照片开始计时。后两列之间的差值包含等待效果、合成、轮询和读回，不能全部归因于解码或胶片引擎。放大时间 `warm_zoom_s` 从原图就绪后调用 1:1 并平移开始计时，各次按键时间单独起算。下一张始终是另一张 JPEG，上一张返回最初的图卡。单次采样包含每次约 80 毫秒的脚本轮询和像素读回，未测量显示器实际点亮的时刻。

默认导入只用 Reader 和 Developer。六节点组启用 Retouch、Transform、Film Simulation 和 Auto Level，使用 Fujifilm Eterna 250 与 Production 颗粒。Windows 托管机的 Vulkan 设备为 llvmpipe，macOS 26 为 Apple Paravirtual device。托管测试能验证自动细化、按键和画质，不能推断个人电脑独显的交互延迟。不同组可能使用不同主机。

| 环境 | 节点数 | 原片 | 适屏首图（秒） | Reader 原尺寸（秒） | Viewer 原尺寸（秒） | 就绪后放大（秒） | 下键到原尺寸（秒） | 上键返回原尺寸（秒） |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 2 | JPEG | 1.433 | 3.544 | 3.564 | 0.184 | 2.231 | 0.382 |
| Windows | 2 | DNG | 0.898 | 3.260 | 3.283 | 0.180 | 2.193 | 0.384 |
| macOS 26 | 2 | JPEG | 1.735 | 4.199 | 4.397 | 0.167 | 2.637 | 0.771 |
| macOS 26 | 2 | DNG | 1.021 | 3.125 | 3.149 | 0.182 | 2.790 | 0.554 |
| Windows | 6 | JPEG | 1.718 | 22.862 | 104.213 | 0.186 | 82.957 | 2.097 |
| macOS 15 | 6 | JPEG | 2.118 | 8.831 | 16.240 | 0.187 | 17.775 | 3.922 |
| macOS 15 | 6 | DNG | 1.822 | 9.468 | 15.905 | 0.179 | 12.307 | 3.633 |
| macOS 26 | 6 | JPEG | 2.299 | 9.331 | 17.915 | 0.170 | 15.835 | 4.982 |
| macOS 26 | 6 | DNG | 1.953 | 10.095 | 17.580 | 0.166 | 15.140 | 6.274 |

自动细化消除了第一次放大前必须主动请求原尺寸的步骤。六节点首张等待仍然明显，特别是在 Windows 软件 Vulkan 上，JPEG 的 Reader 和最终 Viewer 相差约 81 秒。全幅效果处理、合成与切回原图的延迟仍需继续优化。默认双节点的结果更接近刚导入时的操作。

### 安装包和六节点导出

Windows、macOS 26 和 macOS 15 共 59 个进程全部通过，未记录到 Python 上下文警告。macOS 15 第一次因托管平台没有分配到机器而取消，重试时使用同一安装包。双节点的附加测试只在 Windows 和 macOS 26 运行。Windows 的六节点 DNG 视口检查覆盖原图读取中的放大接管，未单独测量静置到全幅的耗时。

各平台分别用公开 1.5.0 和本版导出 2304 × 1536 的带 ICC 人像 JPEG 和 Bayer DNG，Fujifilm Eterna 250 启用 Production 颗粒。六组同机配对的人像蒙版、胶片浮点结果和最终 JPEG 解码像素摘要逐组一致。下表仅列导出进程报告的用时，不包含启动 Blender。每种输入只跑一对，固定先运行 1.5.0，不能据此判断平均提速。

| 环境 | 人像 JPEG，1.5.0 → beta.6（秒） | 人像 DNG，1.5.0 → beta.6（秒） |
| --- | ---: | ---: |
| Windows | 18.38 → 18.12 | 17.58 → 17.53 |
| macOS 15 | 4.71 → 4.24 | 3.75 → 3.50 |
| macOS 26 | 5.97 → 5.29 | 4.94 → 3.81 |

## 2026-12-29 · 1.5.1-beta.7 · 六节点预览与 Film Simulation

### 视口中到底在等什么

beta.6 的 Reader 可以先显示照片。启用 Film 的 Live Preview 后，首次出现目标照片的颜色仍可能早于胶片和 Auto Level 的合成。单看 Reader 或首次变色会低估等待。另一个问题出现在已有完整结果的回访。即使胶片命中缓存，Blender 仍会重算该照片的合成。换胶片时则可能先等旧胶片全幅计算结束，再开始新胶片。

实现见 `1b3b02b`、`3831ca0` 和 `8cf7ab0`。新加的 Film 卡仍默认暂停。暂停时保留已完成的结果，如果从未渲染则透传输入。下面的六节点比较都主动开启了 Live Preview，单独标出旁路或关颗粒的实验。

- `jobs.py`、`film_preview.py` 和 `adaptive_preview.py` 在选中照片的首次解码期间尝试预热胶片进程。对于可直接读取、单视口、适屏附近的输入，软件 Vulkan 在至少 200 万像素时，允许换胶片或改曝光先出一次长边最多 640 像素的临时结果。硬件渲染器仅在空闲且超过 1200 万像素时增加该次预览。大于 1200 万像素时还检查可用内存。只抢占已过期的交互扫描。任务取消与完成标记同时到达时，必须等子进程退出再复用调度位置。延迟退出模拟在修正前失败，修正后通过。
- `film_backend.py` 与 `film_session.py` 只保留一份缩小后的线性输入，上限 6.25 MiB。缓存位于曝光和去预乘之前。文件身份、尺寸、通道和时间戳必须匹配。重复捕获、异常及退出时丢弃。草稿还需核对当前配方和输入。完整扫描、局部原像素和导出不读这份缓存。
- `focus_cache.py`、`edited_preview.py` 和 `operators.py` 利用生成缩略图时已经读回的原尺寸合成像素，保存最多四张、合计不超过 32 MiB 的线性缩图。只覆盖不超过 1200 万像素、普通单视口、取消锁定焦点、Standard/sRGB、直通 Retouch 和 Transform 的标准六卡。原片、节点、解码、胶片、色彩管理或视口不匹配就跳过。首次回访曾沿用 1024 像素适屏图的缩放比例，导致覆盖层未画出。现在在画幅一致且没有忙碌作业或模态操作时恢复适屏，切图中断后等待新请求。这个机制不做额外整图读取。
- `tests/adaptive_preview_ui.py` 增加按同一图卡分组的测量。`tests/fit_revisit_ui.py` 实际读取屏幕中央颜色。`tests/film_parallel_preview.py`、`tests/film_draft_source.py` 和 `tests/fit_cache.py` 覆盖取消竞态、输入复用、内存上限与失效。完整命令见[开发指南](development.md)。

### 引擎基线与首轮定位

本次核对 [Spektrafilm 上游提交](https://github.com/chaert-s/spektrafilm-ofx/commit/86476afc5b077de77e2278e3658d1ba9309892a1) 与其默认分支，未发现更新的上游基线。内置版还有本项目的颗粒、画幅、内存与色彩修复。本次保留现有 Metal 和 Vulkan 内核、配置、开源许可和构建材料，不引入本机 OFX 依赖。

[首次定位](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52490457912)使用修复进程退出时序前的安装包 `6be6f74c3f0bc613d2d8d49570598ffe6f72ca89d18b2157190826b35d9044e0`。Windows 软件 Vulkan 同机三次独立进程，全开、关颗粒、旁路 Film 的全分辨率完成时间分别为 63.333、66.599、6.046 秒。macOS 26 虚拟 Metal 对应 19.210、12.873、6.002 秒。每个配置只取一次，包含启动与调度波动，不能把两次相减当成某个内核的耗时。窗口测试中默认美肤未激活，Transform 没有变换，前四张卡和最后一张卡的独立耗时无法由本实验反推。人像导出另有检测和捕获计时。

### Vulkan 原生渲染定位

[逐帧数据](benchmarks/1.5.1-beta.7-vulkan.csv)来自 Linux 的隔离诊断构建，llvmpipe LLVM 19.1.7，三个软件渲染线程。用 `build_windows.py` 的补丁顺序核对了渲染器源码和 Windows 版 SPIR-V。未插桩的 `SpektraVulkanRenderer.cpp` SHA-256 为 `62592c8c31aea5065a738f55c9212b49c8bc4c7bd2b47a757dde7941b47eea8b`。仅在诊断副本上对主计算命令的各次 `vkCmdDispatch` 前后写 64 位时间戳，使用 `BOTTOM_OF_PIPE`，按设备周期换算，在 fence 后读回。按管线和操作码汇总每块，`dir_tail_ms` 已包含在 `dir_ms` 中。未把诊断库或计时操作放入安装包。

输入是线性 RGBA 浮点渐变图卡。红色从左到右 0.01 至 0.8，绿色从上到下 0.03 至 0.7，蓝色每四列前两列为 0.27，后两列为 0.09，透明度为 1。Eterna 250 搭配 Kodak 2383，帧号 1，关闭 Halation，保留默认 DIR 与 Production 颗粒。记录中每个进程首帧包含初始化，不能混入热帧中位数。对照未插桩的库，1024 图卡开启和关闭颗粒、2048 图卡开启颗粒时的浮点结果逐项一致。

| 图卡与分块 | 画面块数 | 含边界工作区总像素 | 整帧耗时 | 其中 DIR 长尾模糊 | 颗粒 | 印片与扫描 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 3600 × 2400，默认 | 32 | 33,592,320 | 80.502 s | 56.121 s | 10.463 s | 5.894 s |
| 3600 × 2400，中心 912 × 800 | 12 | 20,313,600 | 54.739 s | 34.230 s | 9.840 s | 5.139 s |

默认分块的 79.153 秒着色器调度中，显影抑制剂扩散（DIR）长尾的横向、纵向模糊合计占 70.9%，颗粒占 13.2%。在 1024 × 683 的三个热帧里，颗粒反而占 35% 至 45%。大图含边界的工作面积接近原图的 3.89 倍，不代表每个阶段都算了这么多像素。保留完整边距，放大块中心后面积降到 2.35 倍。两种分块的 3600 图卡输出浮点摘要一致，每组只有一次热帧，不能外推到 Windows 独显、Metal 或整条预览链。

Vulkan 的 `vkCreateComputePipelines` 当前传入空管线缓存句柄，驱动仍可能自行缓存。后续可独立测量首次编译开销和设备匹配的缓存复用。Metal 有内部阶段计时，桥接层目前只返回整帧及初始化计时。性能诊断应区分支持硬件计数器的设备和需要拆分提交的设备。

### Windows 放大 Vulkan 分块的可行性

[第二轮候选包六节点人像实验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52492006859)使用 `tests/film_tile_size_compare.py`。原图为带 ICC 的人像 JPEG，Film 使用 Eterna 250 和 Production 颗粒。每次启动独立 Blender 进程，只改变子进程的分块尺寸，保持边界与滤镜半径。每个尺寸的皮肤蒙版、Film 浮点和成片解码像素摘要一致。[逐次记录](benchmarks/1.5.1-beta.7-tiles.csv)包含运行顺序。

| 人像尺寸 | 分块 | 次数 | 平均 Film 秒 | 平均整图秒 | 平均进程峰值 MiB |
| --- | --- | ---: | ---: | ---: | ---: |
| 2304 × 1536 | 默认 | 2 | 14.84 | 18.66 | 1271 |
| 2304 × 1536 | 768 × 768 | 2 | 12.42 | 15.86 | 1365 |
| 3600 × 2400 | 默认 | 1 | 37.61 | 42.90 | 1966 |
| 3600 × 2400 | 912 × 800 | 1 | 28.76 | 34.85 | 1966 |

2304 组工作集峰值均值增加约 94 MiB。工作集无法反映物理显卡的显存压力。beta.7 只在实验中改变尺寸，安装包保留当前分块策略。要默认启用，优先按设备的存储缓冲区限制、可用内存和工作区估算重叠成本，内存不足时保持原分块。先覆盖真实独显、窄长画幅、扩散与极端颗粒的接缝和跨块像素测试。


### 为什么换胶片要区分设备

[第二轮对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52491150375)使用 `8572c7ae29166760d8b6d80f8f5b474c7041479de68609a7c48a89f6010c76f2`，上面的 Windows 人像分块实验使用同一安装包。视口中在 2304 × 1536 的 Eterna 250 全幅任务进行时改为 Portra 400。Windows 软件 Vulkan 的首次反馈由 25.734 秒降到 9.337 秒，最终结果在 22.245 秒完成。但 macOS 26 的 Metal 重新启动后，草稿的引擎调用本身用了 1.321 秒，后续全幅调用只用了 0.576 秒。从切换起等到草稿共计 3.401 秒，等到完整结果共计 4.238 秒，均慢于原本的 2.653 秒。

因此 `8cf7ab0` 给单次调整增加设备分流。仅已确认的软件 Vulkan 可抢占旧扫描。Metal、独显和无法确定类型的适配器保留在途进程，常规尺寸直接等待最新配方的全幅渲染，过期结果仍然被丢弃。连续拖动保留原有短延迟草稿和新的缩图输入缓存。测试同时验证小画幅、内存压力、1:1、硬件与软件适配器。

### 同一安装包的最终复测

[六节点、回访和导出](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52493526438)及[窗口分块实验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52493625800)均使用安装包 SHA-256 `3987f11ba39d3b40c0a844b459b204be50afe2e2097b07f0d254de79f1bc9eb0`。每台测试机上 beta.6 的对照包为 `6b029612a24925c62a5f521e61f0b4d139d577d832a256183acb175ccab80a2a`。前两轮定位各有一个 macOS 任务因排队取消，下面只汇总最终复测。[逐项结果](benchmarks/1.5.1-beta.7-film.csv)可通过 `tests/film_preview_records.py` 核对。

Windows 的窗口分块实验在同机分两次启动 Blender，保持 3600 × 2400 Eterna 250 图卡及颗粒配方。默认与 912 × 800 两次 Viewer 选中后至适屏分别为 10.099 和 10.002 秒，原尺寸分别为 66.571 和 50.239 秒。全尺寸引擎调用由 49.527 秒降到 34.046 秒。两个尺寸的 Viewer 中心采样分别吻合。两次各一张，未在这里做整帧逐像素判断。整帧证据另见上面的人像导出和 Linux 诊断。大块只解决了全幅阶段的部分重叠，首次适屏仍有渲染器启动开销。

### 六节点的时间分布

Windows Server 2025 的 Film 设备实测为 llvmpipe（LLVM 21.1.8，256 bit），macOS 26.7.3 为 Apple Paravirtual device，均为 Blender 5.3.1。每个配置各启动一次独立进程。表内同一平台三项在同一台机器运行。适屏和原尺寸从选中照片开始累计，到对应合成和像素确认完成。最后一列只计原尺寸的原生 Film 调用，不含首次适屏。Windows 分组实验与版本对照使用了不同托管机。

| 环境 | Eterna 250 图卡预览 | 适屏秒 | 原尺寸秒 | 原尺寸 Film 引擎秒 |
| --- | --- | ---: | ---: | ---: |
| Windows | 六卡，开启颗粒 | 8.331 | 58.437 | 44.637 |
| Windows | 六卡，关闭颗粒 | 6.791 | 55.518 | 43.656 |
| Windows | 旁路 Film | 1.351 | 4.483 | — |
| macOS 26 | 六卡，开启颗粒 | 6.084 | 19.234 | 3.451 |
| macOS 26 | 六卡，关闭颗粒 | 5.932 | 15.652 | 1.810 |
| macOS 26 | 旁路 Film | 3.155 | 8.047 | — |

Windows 的两次原生调用合计 51.171 秒，Film 是这张图卡的主要等待来源。Mac 的两次调用合计 5.801 秒，即使旁路 Film 也要 8.047 秒，首次合成、读写和原尺寸更新仍有成本。这里的开关差值包含下游调度与实际输入变化。已激活美肤的人像另外计时，不能将图卡排名直接套到人像上。

换胶片的同机版本对照中，Windows 首次反馈从 19.370 秒降到 6.934 秒，全幅完成从 19.370 秒降到 16.147 秒。macOS 26 从 4.991 秒到 4.942 秒，无须重启 Metal，直接提交完整结果。硬件分流消除了本轮观察到的退步。每个配置一次，无法给出稳定的提速比例。

### 六节点人像导出

同机的两版分别从带 ICC 的 JPEG 与 Bayer DNG 生成 2304 × 1536 人像，逐组比较皮肤蒙版、Film 浮点与最终 JPEG 的解码像素 SHA-256。四组均完全一致。最终包未改动输出配方、滤镜参数、颗粒精度或导出路径。

| 环境 | 输入 | beta.6 整图秒 | beta.7 整图秒 | beta.7 蒙版秒 | beta.7 Film 秒 |
| --- | --- | ---: | ---: | ---: | ---: |
| Windows | JPEG | 16.403 | 16.393 | 1.309 | 13.188 |
| Windows | DNG | 16.188 | 16.148 | 1.323 | 13.133 |
| macOS 26 | JPEG | 6.365 | 4.200 | 1.349 | 0.796 |
| macOS 26 | DNG | 4.197 | 4.192 | 1.481 | 0.856 |

在这台 Mac 上，两组人像的蒙版时间都大于 Film 本身。两版本均只跑一轮，尤其不能将 Mac 首张导出差值归为预览代码带来的加速。

### 适屏、原尺寸与连续切图

以下比较在各自同一台机器，依次运行 beta.6、beta.7 的 3600 × 2400 JPEG 六节点图卡。所有时间单位为秒。最后三列是 beta.7，第二张指未完成过胶片渲染的另一张照片。回访的两列分别对同三次回访取中位数。临时画面以进入照片激活到取到正确屏幕颜色计时。原生画面以发出按键到 Blender 合成完成并核对像素计时。

| 环境 | 首张适屏 6 → 7 | 首张原尺寸 6 → 7 | 第二张适屏 / 原尺寸 | 回访临时画面 | 回访原尺寸 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 21.368 → 20.594 | 102.415 → 104.833 | 1.725 / 89.770 | 0.165 | 2.602 |
| macOS 26 | 11.740 → 6.084 | 31.581 → 19.234 | 0.975 / 18.051 | 0.274 | 4.700 |

Windows 这一台首张原尺寸慢了 2.418 秒，跨机方差很大，不能认为首次全幅扫描已经提速。Mac 首次回访临时画面用了 0.894 秒，后两次分别为 0.191 和 0.274 秒。缓存可以提前显示上次的调色和构图，但判断细节仍要等完整扫描。另一组 3600 × 2400 合成 Bayer DNG 的适屏和原尺寸时间分别是 Windows 10.342 / 55.007 秒、macOS 26 5.345 / 15.897 秒。

最终同包验证记录共 57 个 Blender 进程（含 beta.6 对照及两次分块窗口实验），均通过，日志未出现 Python 上下文警告。本地另跑 13 项后台回归及覆盖 64 款胶片的颗粒密度上界检查。测试只覆盖上述软件 Vulkan 和虚拟 Metal、合成图卡与仓库人像样本。未实测物理独显，也未证明所有源文件、色彩管理和非默认节点配置都能命中临时画面。

## 1.5.1-beta.8 · 渲染中的操作响应与 Film 画质核对（2026-12-29）

用户需要在六节点的原尺寸 Film 还在计算时放大、平移、切图或取消，并要求升级前后成片不变。基线为 beta.7（`ce3eca8`），实现为 `39a75a2`。仍使用 Blender 5.3 系列，未增加第三方依赖、插件开关或导出选项。

### 主线程和任务退出

- 先前 `jobs.py` 的部分停止路径在主线程等待子进程，温和退出的等待上限为 15 秒，超时强制结束后还会继续等待。交互模式现在将预览任务交给定时器回收。导出显示 Cancelling export，0.5 秒后仍未退出则请求强制结束。终止确认前保留进度文件、恢复锁与暂存目录。命令行后台模式、退出扩展仍做同步清理。
- `adaptive_preview.py`、`film_preview.py`、`gallery_prefetch.py`、`smart_preview.py` 和 `import_preview.py` 统一处理清理。Film 会话和请求可共用同一进程。重复停止要保留两份清理动作，同时避免重复终止。Windows 上切目录后马上关导入窗口时，旧工作进程可能仍持有文件，必须让会话目录存活到最后一个任务退出。
- `worker.py` 与 `jobs.py` 降低后台导出和缩略图进程的调度优先级。完整预览和导出均保持原精度。没有从 Python 工作线程访问 Blender 数据。
- `film_session.py` 和 `worker.py` 在子进程完成 Film 或蒙版 EXR 的 SHA-256 校验并原子写入凭据。主线程检查文件身份、长度与时间戳，拒绝校验后被改动的结果。已有同名 EXR 仅在子进程确认内容相同、提交时身份未变时复用。图像加载与绑定、Blender 合成和绘制仍有同步成本。
- `focus_cache.py`、`focus_stamp.py` 和 `edited_preview.py` 对超过 12 MP 的兼容照片保留已有的适屏合成，核对两次解码键、四处图像绑定、原图身份和完整节点签名后才允许回访。适用于单窗口 Standard/sRGB、As Shot、未变换且无活动美肤的六卡组合。缓存上限 4 张、32 MiB。适屏采样、颗粒和自动色阶可能与原尺寸不同，临时显示始终与导出隔离。

### Vulkan 改动的边界

`pipeline-cache.patch` 在 Windows 子进程中允许保存一份有上限的管线数据，校验设备、驱动、缓存 UUID 与内容。缓存无效时重新创建。测试驱动只提供空头，未验证实体 GPU 的持久化提速。`adaptive-tiles.patch` 在满足显存、系统内存和单缓冲区限制时启用较大的分块，限制 DIR 水平滤波的计算区域并保留纵向滤波所需的边界。没有更换 SPIR-V、胶片曲线、噪声坐标、浮点精度或 Metal 库。补丁和构建次序随源代码分发。

- 两个补丁作用后的 `SpektraVulkanRenderer.cpp` SHA-256 为 `f16e1ce2dfdfe072f1db33760eab3b543d957f3856f1f09ecc87e3b9bc14e1e4`。Windows DLL 为 `3a9db1b8e02862a89e2ad265289d4b403caa8f28db8d3d8deaffb845d853d471`。
- Linux 隔离诊断版使用 llvmpipe。1621×1301 高反差图的全幅、4 块、受限 12 块与手工 16 块浮点摘要一致。另以两版同源 Linux 构建强制分块，64 个胶片型号和 5 个附加组合的摘要逐行一致。Linux 诊断版仅用于开发，不在安装包内。
- 本地 Blender 5.3.0 窗口中，在原尺寸 Film 运行时用 1:1、平移和向下键切换到另一张照片。两轮测得放大加平移 145 / 118 毫秒，切换场景 126 / 94 毫秒，下一张的适屏合成 6.590 / 7.054 秒。20 毫秒定时器的最长实际间隔分别 884 / 370 毫秒。另一次六卡导出进入 Rendering 后切图并取消，操作符 0.98 毫秒返回，0.228 秒完成回收。上述测试使用兼容 Linux 的本地加载路径。

### 安装包、测试环境和画质

Blender 5.3.1 使用同一安装包，SHA-256 为 `5e1c1849735ffb3d172687b6f09f14c4888b9a14bc590c8fdbab63e6f6b19b8c`。同机对照包 beta.7 为 `3987f11ba39d3b40c0a844b459b204be50afe2e2097b07f0d254de79f1bc9eb0`。比对两个 ZIP，渲染器目录内 43 份原有资源逐字节相同，改动限 Windows DLL、构建脚本、两份说明与两份新增补丁。测试使用托管 Windows Server 2025 的 llvmpipe（LLVM 21.1.8）和 Apple Silicon 虚拟机的 Metal。没有物理 NVIDIA、AMD 或 Intel 独显计时。

- [逐胶片测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52498756096)分别在 Windows 和 macOS 26.7.3 比较新旧版，两个系统各 69/69 一致。[原始摘要](benchmarks/1.5.1-beta.8-stocks.csv)来自 64 款胶片的 193×129 线性测试图和 Eterna 250 的 1043×675 扩散长尾、光晕、镜头扩散、印片扩散、关闭 DIR 五个组合。开启 Production 颗粒。Windows 强制分块。两平台独立对照。
- [Windows 工作流与 Mac 26 人像](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52498861634)的 Windows 项在第一次运行成功。Mac 综合测试两轮排队超时，第三次单独重跑人像及回归项成功。[Apple Silicon 视口复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52503967625)独立运行，使用相同脚本与 ZIP。按各运行机的原始任务编号保留[过程数据](benchmarks/1.5.1-beta.8-interactive.csv)。运行 `python3 tests/interactive_render_records.py dist/raw_photo_editor-1.5.1-beta.8.zip` 核对。
- Windows 7008×300 高反差图标准颗粒计算 24.45 → 17.70 秒，极端颗粒 30.84 → 21.99 秒，分别逐位一致。1621×1301 和 887×1291 图的全幅、自动和 512 MiB 限制三种分块策略也逐位一致。禁用、冷启动、第二次启动和损坏缓存均未改变输出。软件驱动没有提供可持久化的数据，第二次启动仍走常规创建。
- Linux 窗口的补充回归覆盖色彩管理、手动曝光、色阶、源文件替换、真实撤销重做后的缓存失效。原生双 Film、嵌套合成与后台文件校验、草稿、并行蒙版、取消后恢复和失败重试均通过。

### 3600×2400 JPEG 六卡预览

每组按 beta.7、beta.8 顺序在同机各启动一次独立进程。适屏、原尺寸均从选中照片计时，Film 和主线程交付只计原尺寸阶段。主线程交付指 `_finish`，包含绑定图像。文件校验工作已移到子进程。Metal 代码未改，首次编译、运行机负载、磁盘缓存都会影响差值。

| 平台 | 适屏秒 | 原尺寸秒 | 原生 Film 秒 | 主线程交付秒 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 10.824 → 11.401 | 70.149 → 51.300 | 52.658 → 32.859 | 1.214 → 0.352 |
| macOS 26 | 9.545 → 6.666 | 28.667 → 19.472 | 4.439 → 4.169 | 2.303 → 0.331 |
| macOS 15 | 6.309 → 5.171 | 17.773 → 17.617 | 3.235 → 3.177 | 1.469 → 0.397 |

Windows 首次适屏慢了 0.577 秒。自动分块主要作用于较大的图。另测 3600×2400 Bayer DNG，beta.8 的适屏和原尺寸分别为 Windows 11.653 / 41.446 秒、macOS 26 4.923 / 15.513 秒、macOS 15 5.528 / 17.189 秒。

### 渲染期间操作与回访

`--during-film` 检查放大和平移后的实际画幅与焦点，按下方向键时原生 Film 仍在渲染。选中下一张和见到正确的六节点合成分别计时。4320×2880 的三次回访另测，两列均为各自中位数。适屏临时画面用屏幕像素确认，随后由原尺寸接管。两张照片均只全解一次。未额外读取整张原生画面来生成适屏缓存。

| 平台 | 1:1 加平移毫秒 | 切换场景毫秒 | 新照片适屏秒 | 大图回访显示秒 | 大图回访原尺寸秒 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 79 | 164 | 9.169 | 0.257 | 4.094 |
| macOS 26 | 81 | 130 | 5.314 | 0.286 | 7.116 |
| macOS 15 | 73 | 128 | 4.813 | 0.278 | 6.724 |

切图测试中的 20 毫秒定时器，Windows / macOS 26 的 P95 间隔分别为 33.8 / 35.6 毫秒，最大 366.3 / 273.6 毫秒。较长的 12.44 MP 回访测试仍有 9 / 10 次间隔超过 500 毫秒，最大 958 / 1929 毫秒。macOS 15 两段的最大间隔分别为 391 和 1457 毫秒。两组测试覆盖不同阶段。定时器包含绘制、图像加载、同步绑定和测试自身开销。下一步应独立测量原生 Viewer 交换与合成绘制。当前结果不能保证整个编辑周期都没有停顿。

### 六节点人像导出

使用 Eterna 250 和 Production 颗粒，激活非空人像蒙版。以下为每版一次的整图秒数，2304 长边先运行 beta.7，3600 长边先运行 beta.8。每组核对皮肤蒙版、Film 浮点、最终 JPEG 解码像素的 SHA-256，三项均相同。测试在后台 Blender 内直接运行导出工作函数，不包含用户界面的创建快照和工作进程启动。

| 平台 | ICC JPEG 2304×1536 | Bayer DNG 2304×1536 | ICC JPEG 3600×2400 |
| --- | ---: | ---: | ---: |
| Windows | 30.182 → 23.816 | 29.627 → 24.315 | 76.213 → 47.661 |
| macOS 26 | 4.547 → 4.546 | 4.455 → 4.412 | 10.750 → 12.321 |
| macOS 15 | 5.428 → 4.822 | 4.889 → 4.584 | 5.271 → 10.186 |

### 大图人像交替复测

上表最后一列的两台 Mac 都是新版先跑，且 Metal 命令墙钟时间、GPU 时间和蒙版耗时并不同步。在 macOS 26 首轮，beta.7 和 beta.8 的 Metal 命令分别为 3462 和 4809 毫秒，GPU 计时分别为 1084 和 1050 毫秒。命令时间包含等待，不能将整个差值归到着色器。复测改用全新 Blender 进程，两版交替先跑，共四对。每对均重新对比三项摘要。复测主机与首轮不同，分别报告中位数。

[macOS 15.8.3 复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52505414426)的四对整图耗时为 14.637 → 10.259、11.044 → 10.751、10.710 → 10.435、9.024 → 12.533 秒，中位数 10.877 → 10.593 秒。三对更快，一对更慢。四对像素全部一致。初测差异没有稳定复现，不能据此宣称 Mac 持续提速。

[macOS 26 额外交替复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52504797282)三次均在约 15 分钟排队后自动取消。没有新增计时，保留首轮 10.750 → 12.321 秒的观察，尚不能区分系统波动和可复现的速度变化。该平台原定三组人像导出、六节点窗口交互、69 组胶片输出对比均已实际完成。

共保留 107 条安装版进程测试结果，未观察到 Python context internal state bug。三平台首轮九组加 macOS 15 四组复测，共 13 对六节点导出通过蒙版、Film 和成片像素一致性检查。测试数据覆盖上述输入和设备，不能外推到所有驱动、素材和组合。本次为开发测试版，未发布正式 Release。

## 1.5.1-beta.9 · 六节点的重复计算与界面读取（2026-12-29）

### 问题和改动

[实现 2fa5f3b](../blender_raw/film_bake.py) 基于 beta.8。上次测试中 Windows 软件 Vulkan 的全尺寸 Film 扫描占比最高。Mac 上人像还要承担识别与节点合成。另一个会让操作停顿的问题是，已经有一张显示完成的 Film 结果时，打开 Auto Level 仍可能在 Blender 的 Python 主线程用 `foreach_get` 复制整幅 RGBA。按 2400 万像素和每通道四字节计算，单这一份临时数组就是 384 MB。

- [Film 预览后台进程](../blender_raw/film_session.py)给完成的、不透明的四通道扫描附带一份[直方图数据](../blender_raw/film_scope.py)。全图统计端点，按 Blender 自下向上顺序等距取完整 RGB 三元组。后台按块读取，前台最多保留四份只读数据，各自不足 4 MB。校验文件长度、摘要、尺寸、图像会话、路径和文件状态。打包、像素编辑、工作色域变化和异常都回退，撤销和退出清空缓存。局部放大沿用对应整幅画面的黑白点，防止随平移改变明暗。
- [Auto Level](../blender_raw/levels_node.py) 新建组只需两次全图归约。可见域自动端点原本就会限制在 0 到 1，所以不可见像素对最小值贡献 1、对最大值贡献 0 即可。全透明和常量仍旁路，手动五点曲线、旧工程原有组不重写。[全精度和半精度对照](../tests/levels_reductions.py)在 Linux Blender 5.3.0 CPU FULL、软件 GPU FULL 和 AUTO Viewer 各比较八组，新旧逐位一致。
- [人像预览](../blender_raw/film_preview.py)在标准节点流中可沿用刚完成的自动蒙版。要求曝光、源文件状态、预览与渲染启用项、蒙版私有副本摘要全部吻合。手绘蒙版额外写半精度文件的探索测试曾出现约 2.09 × 10⁻⁷ 的 Film 输入差，故不启用该复用。导出继续独立生成全分辨率蒙版。[Retouch](../blender_raw/retouch_node.py) 仅在孤立导出时按实际连接和常量跳过无贡献的宽范围模糊，保留纹理和细节，出口恢复所有连接。
- 标准导出在零总曝光、Retouch 关闭、Transform 实际直通、三通道全画布 float32 线性 EXR 等条件同时满足时直接读取 Developer 文件。跳过一次上游 Blender 合成和中间 EXR 写读。透明图、变换、手改连线及未知输入沿用原捕获。[小图对照](../tests/film_bake_fast.py)额外比较了完整合成后 32 位 RGBA。未改原生 Film 二进制、胶片配方、颗粒、采样密度或最终输出精度。

### 本地诊断

Linux 的 Blender 5.3.0 加本地软件 Vulkan 适配，只用于定位。1536×1024 人像图卡各一次。测试脚本增加 `--trace-stages`，按导出工作函数中真实调用的墙钟时间拆分，单位为秒。Reader 和 Developer 包含各自文件准备和绑定，不包含其后合成里的曝光算子。Retouch 滤镜、曝光及 Transform 合并在 Film 前的捕获内。末列前的合成与写出含 Auto Level，不单列其时间。整次还包括建场景、装载、元数据和清理等工作。

| 输入 | Reader | Developer | 人像蒙版 | 上游合成和捕获 | Film 原生调用 | 最终合成和写出 | 整次 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ICC JPEG | 1.712 | 0.006 | 1.962 | 0.299 | 6.733 | 0.101 | 10.998 |
| Bayer DNG | 0.596 | 0.084 | 1.385 | 0.298 | 4.233 | 0.082 | 7.010 |

在 512×512 测试人像的同一次验证中，提供已验证蒙版时构造 Film 输入耗时 0.191 秒，重新检测耗时 1.157 秒。相同蒙版的 EXR、Film 输入与快照重载均一致，独立检测最大差为零。不同轮次和输入不保证这一加速比例。

`--pan-grain` 测试原本固定断言平移后恰好两块纹理。1320×900 窗口里，立即放大后平移会先排一块原中心图，再排实际中心图。修改测试为识别真实覆盖中心的纹理，移到新区域时检查只增加一块，返回时检查缓存对象集合和原 GPU 纹理均未更换。分别用 `--hold-full` 暂缓整图接管和 `--trace-pan` 正常接管，两次均通过，最终整图接管焦点漂移 0 像素。仍可能先计算原中心，诊断运行不计作速度对照。

### 同包安装验证

[六节点对照与回归](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52515487570)使用 Blender 5.3.1、两个独立用户目录和同一份安装包。beta.8 SHA-256 为 `5e1c1849735ffb3d172687b6f09f14c4888b9a14bc590c8fdbab63e6f6b19b8c`，beta.9 为 `f3934d7bc172c50e86dc894d163c6c904ba4acb2714777d58728c590475a40f7`。Windows Server 2025 x64 使用 Mesa 软件 Vulkan，macOS 26.7.3 arm64 使用托管 Metal 环境。各 29 个安装版测试进程通过，未记录 Python 上下文警告。Windows 结果不能代表用户的独立显卡。详见[可核对的逐项记录](benchmarks/1.5.1-beta.9-pipeline.csv)和[归档检查](../tests/six_node_records.py)。

3600×2400 JPEG，六卡开启，Retouch 待命、Transform 保持原状，Eterna 250、Production 颗粒、Auto Level。所有时长为秒，箭头左侧为 beta.8，右侧为 beta.9。每版各一次，旧版先测，机器负载、驱动缓存及首次创建管线均会影响结果。原尺寸列从选中照片起算，已包含适屏时间。

| 平台 | 首张六节点适屏图 | 原尺寸图首次显示 | 两次原生 Film 调用合计 | 新版直方图整图回读 → 复用 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 19.714 → 20.577 | 64.559 → 64.943 | 54.158 → 54.323 | 0.056907 → 0.001100 |
| macOS 26 | 7.675 → 5.432 | 22.387 → 16.820 | 8.005 → 5.416 | 0.037551 → 0.000609 |

- Windows 新版两次 Film 原生调用约占显示原尺寸图前的 84%，原尺寸调用本身为 36.743 秒。macOS 26 两次合计占 32%，原尺寸调用为 3.064 秒。Mac 从适屏到发起原尺寸请求用 2.630 秒，从该次 Film 完成交接到显示还要 2.871 秒。区间包括调度、解码、Blender 合成与显示，不能都算到 Film 或 Auto Level。两个不同分辨率的适屏和原尺寸预览在同平台各自抽样 RGBA 一致。两端各 3,987,696 字节直方图样本和全图端点都与强制回读一致。
- 在 `--during-film` 的单独实测里，按方向键时后台仍在渲染。Windows 放大加平移 120 毫秒，切换场景 166 毫秒，下一张适屏 19.122 秒。Mac 依次为 80 毫秒、82 毫秒、8.176 秒。窗口定时器 P95 间隔分别为 27.1 和 48.0 毫秒，最大 462.6 和 244.0 毫秒。包含原尺寸接管和直方图强制回读对照的测试分别仍有一次超过 500 毫秒的间隔，最大 750.4 和 835.9 毫秒。定时器不能定位具体阻塞线程。
- 2304×1536 六节点导出各做四组。前四卡直通的 ICC JPEG 和人像 DNG 先测旧版，前四卡直通的 DNG 和人像 JPEG 先测新版。各组同机核对 Film 入口 float32 RGBA、渲染参数、出口 float32 RGBA 与最终 JPEG 解码像素，有人像时再核对非空皮肤蒙版。八对均相同。两包中 `vendor/spektrafilm/` 的全部 49 个条目也逐文件相同。

| 平台 | 直通 JPEG | 直通 DNG | 人像 JPEG | 人像 DNG |
| --- | ---: | ---: | ---: | ---: |
| Windows | 23.151 → 22.310 | 23.278 → 22.173 | 25.511 → 24.060 | 25.401 → 26.749 |
| macOS 26 | 5.706 → 2.399 | 3.178 → 2.214 | 4.380 → 4.642 | 6.236 → 4.514 |

两种直通输入都省去一次完整捕获。人像导出仍有一次，Windows 的 DNG 人像首轮慢 1.348 秒，其中原生 Film 调用增加 1.268 秒，上游捕获减少 0.014 秒。Mac 人像 JPEG 首轮整次增加 0.261 秒，上游捕获减少 0.061 秒。一次测量不能推断所有输入都更快。

### 交替复测与后续优先级

[独立计时](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52516554980)仍使用上述 ZIP。针对人像 JPEG 交替旧新、新旧、旧新、新旧，四对均使用同一张 2304×1536 图卡，每次新建 Blender 进程。复测机器和首轮机器不同，只在同一作业内比较。以下各列独立取中位数，单位为秒。

| 平台与版本 | Reader | Developer | 人像蒙版 | 上游合成和捕获 | Film 原生调用 | 最终合成和写出 | 整次 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows beta.8 | 0.587 | 0.003 | 0.814 | 0.362 | 9.424 | 0.110 | 11.459 |
| Windows beta.9 | 0.541 | 0.003 | 0.824 | 0.269 | 9.312 | 0.103 | 11.174 |
| macOS 26 beta.8 | 0.862 | 0.003 | 1.605 | 1.042 | 1.113 | 0.311 | 4.963 |
| macOS 26 beta.9 | 0.908 | 0.004 | 1.695 | 0.654 | 1.045 | 0.232 | 4.717 |

Mac 的上游合成和捕获四次均缩短，整次中位数缩短约 5%，四对中三快一慢。首对旧版 8.884 秒明显高于另外三次的 4.792、5.084、4.841 秒。新版四次分别为 4.845、4.821、4.613、4.291 秒。首轮人像 JPEG 的变慢没有稳定复现，现有样本不足以判断尾部延迟。新版蒙版耗时最长，约占整次的 36%，Film 占 22%。本轮未改导出的人像检测模型。

Windows 新版四次上游合成和捕获均缩短，约节省 26%。Film 本身占单张导出约 83%，整次中位数只缩短约 2.5%，四对中两快两慢。首轮和复测合计 74 个进程通过，未记录 Python 上下文警告。16 对六节点导出的 Film 前后浮点、参数和 JPEG 像素全部一致，12 对人像蒙版也一致。可运行 `python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.9.zip`。

下一步优先在 Windows 物理独显记录 Vulkan 设备名、首次管线创建与实际命令耗时，再决定哪些着色阶段值得合并。Mac 需要把人像检测和全分辨率回交后的 Blender 重合成分别计时。快速放大后继续拖动的情况，可以评估在尚未提交原生计算前更新请求中心。所有尝试应在同输入浮点回归和拖动中断测试通过后再启用。本次为开发测试版，未发布正式版本。

## 1.5.1-beta.10 · 已完成的 Film 全图在导出时复用（2026-12-29）

### 设计依据和边界

beta.9 的同机分段计时中，Windows 软件 Vulkan 的人像 JPEG 导出约 83% 用在原生 Film，Mac 的人像蒙版约占 36%。用户看完原尺寸图再导出时，独立工作进程会重复计算同一帧。另有两种浪费，缩放和拖动同时发生时可能先算上一次视口中心，渲染过程中重复发来的同参数通知也可能令刚算完的结果作废。

[实现 b0c0066](../blender_raw/film_reuse.py) 将能验证的全分辨率扫描作为一个可共享的中间结果。原生插件内的预览和批量入口对普通全图都调用 `render_frame`。渲染器生命周期不同，输入格式、配方和成片计算相同。这一版没有更改胶片参数、原生库、着色器、颗粒坐标、模型和采样精度。

1. [预览](../blender_raw/film_preview.py)仅在读取到原尺寸图像后为交互式整幅扫描申请凭据。[后台进程](../blender_raw/film_session.py)对不透明输入，在原生调用前对连续的线性 float32 RGBA 全部字节计算 SHA-256。识别范围还包括尺寸、配方与帧、平台、Vulkan 设备名、原生库和资源文件状态、渲染环境覆盖项。Apple Silicon 使用系统默认 Metal 设备，当前桥接没有返回设备名称。
2. 主进程只在接受通过校验的结果后建立映射，最多保留 16 项短记录，沿用已有 EXR 文件。没有长驻第二份全图内存。撤销、重做、载入与停用清空映射。候选只随临时工作请求传递，不写入项目或恢复记录。
3. [导出工作进程](../blender_raw/worker.py)按照片标识预筛选。无候选的照片继续并行准备设备，有候选时延迟初始化，实际未命中才运行原生渲染。照片标识不能证明像素相等。导出仍按原图、渲染开关和当前参数独立求值。[Film 入口](../blender_raw/film_backend.py)只有在输入字节和配方相同、输出文件摘要与状态匹配且格式为全尺寸 32 位 RGBA 时才能命中。缺失或损坏文件均可回退。导出仍会执行 Film 之后的节点、颜色变换、写出及元数据处理。
4. 草稿、局部图块和透明输入不参与。低内存导出、恢复导出、非标准工作流、专用人像分支保留原路径。只改 Auto Level 时，之前的 Film 可以保持有效。原图、曝光或肤色处理改变导致的输入变化会阻止复用。仅在首轮预览结束后才有收益，首次渲染仍有签名计算的开销。
5. [视口](../blender_raw/preview_view.py)比较实际 View2D 画幅与即时缩放值。解码不等待重绘。可选首块在不一致时每 12 毫秒复查，超过 64 毫秒的调度期限后直接继续整图。重复通知或 A → B → A 只在任务成功、完整依赖签名和输入标识吻合时接收已有结果。取消、动画、失败重试和草稿保留原逻辑。
6. [Retouch](../blender_raw/portrait_mask.py)保留水平前缀和与 float32 中间舍入，对宽度至少 512 的输入按行同时推进每一列的双精度前缀，跨条带保留窗口历史。2048×1365 时减少约 10.7 MiB 纵向临时输出。未引入新线程。

### 首次全图的校验成本

[首个内部构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52523108384)使用 Python 默认的 SHA-256。Windows 的 3600×2400 首次全图在旧版和该构建上分别用时 35.913 秒和 37.555 秒。原生 Film 自身增加 0.957 秒，新增的设备、资源与像素核对耗时 0.877 秒。2304×1536 的两次核对也用了 0.361、0.374 秒。发现这一项开销后取消了当时仍在排队的旧构建 Mac 任务。

[第二次定位](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52524515571/job/162502325648)把摘要和其余部分拆开计时。Windows 的 Blender 虽然已有 OpenSSL，2304×1536 的 0.727 秒中仍有 0.669 秒用在像素上。内置 OpenSSL 是否存在不能判断这项工作快慢。

[0d8b763](../blender_raw/film_reuse.py) 改用 Windows CNG 或 macOS CommonCrypto 读取连续像素。先核对已知样本，计算全部像素字节的摘要，长度不适合 32 位参数、接口缺失或调用失败时都走 Python 实现。原生接口接收可写源指针，因此保留调用前读取，不与渲染并行读同一缓冲。文件校验逻辑没有更改。测试还在同一进程用一份 138,240,000 字节的缓冲对比标准实现与插件的摘要和用时。

### 本地诊断

Linux Blender 5.3.0 与本地软件 Vulkan 适配。双人图卡 2304×1152，旧新各预热一次后交替五对。引导滤波中位 402 → 181 毫秒，完整蒙版含读写中位 1.878 → 1.745 秒。12 份蒙版像素摘要相等。另测窄图、转置、倒序和条带边界。窗口放大后立即平移的一次诊断首块直接覆盖目标，整图接管后焦点漂移为 0 像素。

在窗口实际运行 `--reuse-edits`，2304×1536 JPEG 的第一次复用和强制重算导出分别 3.052 与 19.663 秒，含进程启动和保存快照。将 Auto Level 改为手动黑白点 0.1 和 0.8 后，Film 仍然命中。第二组分别为 2.534 与 17.453 秒，结果随黑白点改变，两次像素一致。暂停 Film 后增加 1/3 EV，强制提供旧候选，导出自动拒绝，输出与无候选的新曝光对照逐位一致，且与旧曝光不同。`--reuse-export --raw-dng` 的 Bayer DNG 复用和重算分别为 3.512 与 19.717 秒，结果也逐位一致。以上为开发机验证，不作为目标平台性能。

### 安装版核验

[同包验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52525413423)使用 Blender 5.3.1 的独立配置。[逐项计时与摘要](benchmarks/1.5.1-beta.10-pipeline.csv)可用 [six_node_records.py](../tests/six_node_records.py) 核对。beta.9 安装包 SHA-256 为 `f3934d7bc172c50e86dc894d163c6c904ba4acb2714777d58728c590475a40f7`，beta.10 为 `60b7416e6c77cb4e537d7d002b3f7c9bdfc720c15509257ae4cc9e3d8348d2c2`。两包的 Film 原生资源 49 项内容完全相同。

最终包在 Windows Server 2025 x64 上使用 Mesa 软件 Vulkan，37 项主测试和 4 项补充预览测试通过，均未记录 Python 上下文警告。Mac 上的中间构建单独列在后文。测试图来自仓库脚本，包含 ICC JPEG、生成的 Bayer DNG 与真实双人人像图卡。Windows 结果不能外推到物理独显，未在用户的设备上测量。没有用面板显示的提交耗时替代整图出现时间。

### 六节点全图预览和响应

3600×2400 JPEG，富士 Eterna 250 与 Production 颗粒。首屏和原尺寸均从同一个起点计时，包含前一阶段。两种版本同机配对，表格以秒为单位。

| 平台与运行顺序 | 首屏 beta.9 → beta.10 | 全图 beta.9 → beta.10 | 原尺寸 Film 原生调用 beta.9 → beta.10 |
| --- | ---: | ---: | ---: |
| Windows 先旧后新 | 10.505 → 12.286 | 39.643 → 43.639 | 20.988 → 22.457 |
| Windows 复测先新后旧 | 28.475 → 18.325 | 80.411 → 68.450 | 43.266 → 42.454 |
| Windows 复测先旧后新 | 19.030 → 19.204 | 63.402 → 63.915 | 36.731 → 37.265 |

Windows 首轮全图增加 3.996 秒。首屏增加 1.781 秒，原尺寸 Film 调用增加 1.468 秒，新增的输入核对占 0.160 秒。[换序复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52526513488)在另一台 Windows 主机按新、旧、旧、新各起一个进程。两组全图分别减少 11.961 秒和增加 0.513 秒，原尺寸输入核对均约 0.147 秒。三个配对中的两组全图变慢，无法确认首轮预览稳定加速，不能把设备波动全部算作代码收益或回退。

同一进程对同一块缓冲单独计时，Windows 从 1.544 秒降到 0.088 秒。首轮窗口中完整输入核对耗时 0.160 秒，其中像素部分 0.100 秒。此处只验证了校验耗时。

在单独的渲染中交互测试中，原尺寸 Film 尚未完成就执行缩放、平移和向下切图。Windows 缩放和平移耗时 79 毫秒，切换到下一张照片的场景耗时 324 毫秒，该照片首屏耗时 9.218 秒。20 毫秒定时器的 P95 间隔为 33.1 毫秒，最大 454.3 毫秒。缩放后立即拖动的测试仅提交一次初始图块，首次区域与实际视口一致。另一个含多次保存快照和导出的测试里最长间隔为 1.038 秒，仍存在可感知的卡顿。不能据此承诺完全无阻塞。

### 实际导出与图像一致性

先看原尺寸再导出的场景。每行均使用同一份 beta.10，复用从已完成的原尺寸预览开始，重算则在同一版本清空候选。两次均含保存项目快照、启动独立进程与 EXR 写出，均不含先前看图时间。每对都是先提供候选，再做无候选对照，因此第二次可能受益于操作系统文件缓存。2304×1536 六节点，前四卡直通，未开启人像修饰，单位为秒。

| 平台 | JPEG 重算 → 复用 | DNG 重算 → 复用 | JPEG 改黑白点后重算 → 复用 | JPEG 再加 1/3 EV 后无候选 → 提供旧候选 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 28.757 → 2.946 | 33.812 → 2.952 | 28.805 → 3.441 | 29.591 → 30.084 |

Windows 最终包两种输入分别节约约 90% 和 91% 的导出时间。手动设置黑白点后命中，增加 1/3 EV 后旧凭据被拒绝。四组导出解码后的 32 位 EXR RGBA 在各组内逐位相同，三种 JPEG 调整状态间的内容不同。未命中时可能失去并行准备设备的机会，最后一组比无候选多用约 0.49 秒。上述降幅只适用于已完成预览后的导出。

下面是另一种使用情形。尚未看过原尺寸，不能复用时，用 `jpeg_workflow_render.py` 对比两个版本。表中计时从工作进程内开始，含节点处理和 JPEG 写出，不含 Blender 进程启动。四组各测一次，直通 JPEG 与人像 DNG 先旧后新，另两组先新后旧。单位为秒。

| 平台 | 直通 JPEG | 直通 DNG | 人像 JPEG | 人像 DNG |
| --- | ---: | ---: | ---: | ---: |
| Windows | 12.244 → 11.924 | 11.778 → 12.229 | 13.683 → 13.586 | 13.583 → 13.526 |

Windows 两种人像蒙版分别从 1.319 和 1.385 秒降至 1.210 和 1.254 秒。直通 DNG 增加 0.451 秒，其中 Reader 增加 0.450 秒。四对均核对 Film 入口浮点、配方、出口浮点与解码后的 JPEG 像素，带人像时另核对蒙版，均与 beta.9 逐位一致。

### Apple Silicon 验证边界

最终包的 [macOS 26 首次任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52525413423/job/162505340964)、[第二次](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52525413423/job/162514285385)、[第三次](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52525413423/job/162523603584)和 [macOS 15](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52529487566/job/162519133818)均因托管 arm64 机器容量不足，在启动 Blender 之前取消。最终包的 Apple Silicon 实测尚未完成。

[macOS 26.7.3 的 37 项实测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52524515571/job/162502325667)来自中间构建 `662b70d`，安装包 SHA-256 为 `fe19a44d15ccba70243234e382b064bf695a7edfec3df58db6d6befd4ee20d41`。[其记录单独存放](benchmarks/1.5.1-beta.10-mac-control.csv)，没有并入最终包的 Windows 数据。

- 该构建具有相同的 Film 渲染、复用、调度与人像代码，主路径选用 Blender 内置 OpenSSL，直接测试了系统摘要与 Python 对小块浮点数组的一致性。最后一版改为优先使用系统实现。大图调用及其对性能的影响仍需用最终包在 Mac 上验证。
- 37 项通过，未记录 Python 上下文警告。与 beta.9 的四对六节点导出及两对复用导出均通过像素比对。第一轮首屏 7.906 → 6.094 秒，原尺寸 20.754 → 20.008 秒，旧摘要路径的输入核对耗时 2.597 秒。渲染中缩放和平移 82 毫秒，切换场景 81 毫秒，下一张首屏 4.877 秒。
- 该中间构建的 JPEG 重算 6.385 秒，复用 6.838 秒，慢约 7%。DNG 重算 4.246 秒，复用 3.431 秒，快约 19%。在 Metal 上重算所占时间较小，输入签名、读取并验证文件以及启动进程都可能抵消收益。尚不能确认最终包在 Mac 上提速。

### 仍需处理的等待

- 在 Windows 首次渲染中，原生 Film 在人像 JPEG 中占约 80%。此次保留原来的原生代码、着色器和颗粒计算，节省的是第二次执行。要定位首次放大的瓶颈，下一轮应在物理独显记录选中的 Vulkan 设备、首次编译、命令提交、读回和整图合成。用同一台机器交替运行，区分首张、换图和回看。
- 视口和导出已能共享验证后的结果，仍然各自管理优先级。后续可以让前台视口请求在每次重算前查找已经完成的同一中间结果。仅在上游输入及配方可核验时才能跨历史步骤共享。正在写出的文件和局部图块必须继续隔离。
- 窗口测试中的切图指令响应不代表用户已看到新画面。应分别观察输入响应、新照片首帧、局部细节和原尺寸交接。长间隔应围绕保存快照、文件校验、Blender 图像绑定与合成器重算分别追踪。

本次为开发测试版，未发布正式版本。

## 2026-12-29 · 1.5.1-beta.11 · 渲染中优先显示视口细节

### 症状和取舍

自动把 Fit 细化到原尺寸时，用户可能在 Film 已经提交整图后才放大到 1:1。以前即使平移和方向键马上生效，细节也可能等到整张照片合成结束才出现。另一处开销在 Film 进程与 Blender 的边界，写入、校验、重新加载 EXR 以及回读缩略图都可能传输整张图。此次保留现有的 Production 渲染、色彩空间、颗粒坐标和原生库。变更见 `41072be` 和 `0739d99`。

- `film_preview.py` 在已解码照片的等待间隙预热后台渲染器，沿用 Reader 早期启动路径。同一进程保留原生设备和管线，轻量直通会话空闲上限 45 秒，大图或需要场景快照的会话 25 秒。短暂切图空档最多等待 3 秒，导出或内存紧张时可提前释放。已成功渲染的进程意外退出只允许一次有余量的冷启动重试。仍有 CPU 合成与文件交换，不能由设备复用计数推断整图一直驻留显存。
- `viewer_resolution.py`、`adaptive_preview.py` 在照片和视图稳定且首屏仍在计算时提前开始原尺寸解码，完成后重新核对视图身份，避免重复等待。直接放大时中间尺寸的请求可以让位。`viewport_tile.py` 在全图任务已经执行的情况下，只为单一兼容视口保留一份请求描述。放大到 1:1 并稳定约 100 毫秒后，重新核对源文件、前一帧、场景、曝光、配方、Levels 与内存。只在不超过 2400 万像素且带边界的图块不超过 300 万像素时允许一个额外进程。原尺寸任务继续运行。原图、草稿和局部图块的用途保持隔离。
- 额外进程启动和超时后重新启动都检查可用内存。已退出进程先从调度队列移除，文件占用导致清理失败会留下诊断消息，不能阻塞下次请求。未解锁的文件可能留在系统临时目录。
- `film_backend.py`、`film_session.py`、`film_reuse.py` 对符合条件的 RGB 输入按条读入最终 RGBA 工作区，临时条带最多 16 MiB。2 至 33 MP 的全不透明交互预览可使用带标记的 RGB float32 EXR。按 1 还原不透明 Alpha，未标记的三通道文件不能作为复用凭据。新建私有文件可通过只读映射做完整摘要，失败时恢复流式校验。既有缓存仍检查完整文件。避免重复设置相同的 PREMUL 属性触发图像重载。
- 省去常数 Alpha 会少传 25% 的原始浮点通道字节。旧文件经过 ZIP 压缩，不能据此断言磁盘文件也缩小 25%。文件会移入系统临时目录中的普通缓存，不随进程退出立即删除。每次运行新增免压缩文件按实际字节累计，上限 2 GiB。打包缓存、磁盘余量低于 2 GiB 加每像素 96 字节或额度不足时保留压缩路径。这个额度只控制免压缩路径，不是整个临时缓存的大小上限。不会主动删除其他工程可能引用的文件。
- `focus_cache.py` 和 `edited_preview.py` 在 4 至 12 MP 的兼容照片上复用经过验证的 Fit 缩略图，避免为此再次读出原尺寸 Viewer。3600×2400 一次可少回读 138,240,000 字节。画面状态未匹配时等待新的合成事件，缓存不能用于导出。

### 验证口径

对照为 beta.10 的 `60b7416e6c77cb4e537d7d002b3f7c9bdfc720c15509257ae4cc9e3d8348d2c2`。最终安装包 SHA-256 为 `daf2ef7fc3e1940bd9dbbaef7c1a8025b50a34560d656e523d9444b6544f9056`。[最终测试任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52538337200) 在隔离配置中安装并校验同一套 ZIP。[早期试跑](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52537338067) 的安装包尚未加入缓存额度和进程回收保护，不与最终结果合并。

Linux 仅用于开发诊断。Blender 5.3.0、Mesa 软件 Vulkan、临时适配的解码器和本地配置下，渲染期间放大，14.501 秒绘出目标线对，68.762 秒测到原尺寸 Viewer 线对，交接偏移 0 像素。换到第二张照片时设备计数为创建 1 次、复用 2 次。此轮磁盘空间保护生效，原尺寸文件走压缩 RGBA。软件渲染的心跳最大间隔仍有 895 毫秒。此结果不计入 Windows 或 Mac 验收。

初次 Windows 对照中，beta.10 的 Film 已就绪、放大中心正确，但 POST_PIXEL 的覆盖层中未读到原生画面的线对，探针超时。Linux 也能复现。没有把超时当作渲染耗时。`3a538e7` 只调整测试工具。覆盖层先到则检查目标区域已绘制的 48×4 像素。全图先到且合成完成时，另从 Viewer 读取同一位置 48 像素的线对。两路都要求正确的显示比例、中心与对比度。最终还要确认原尺寸图像、视口位置和切换到下一张的结果。Linux 的旧版对照复测在 73.608 秒读到原尺寸细节，交接偏移 0 像素。后台负载不同，不用 Linux 这两个单次样本估算提速比例。[修正探针后复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52539310540) 沿用同一个最终安装包。

此前的 `--pan-grain --hold-full` 和 `--pinned-rapid` 要求原尺寸解码前看到连续 650 毫秒的稳定小图。提前解码后可能在这段时间内就切到原尺寸，导致两项在已就绪的 Viewer 上等不到小图。Windows 日志中两项均为上一次检测到的缩略图像素正确，最终 Reader、Viewer 均为原尺寸。`5084de1` 仅在这两项诊断准备首张小图期间暂停自动升档，手动放大前恢复。三项实际速度对照均保持真实的自动调度。Linux 重测通过，9 次连续切图核对了 12 次绘制，Production 颗粒平移和回看复用了第一块纹理。[诊断与整套 Mac 复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52541282974) 仍校验同一安装包。

### 同一安装包的六节点实测

Blender 5.3.1。Windows Server 2025 x64 使用 Mesa 软件 Vulkan，不能用来判断物理独显的性能。macOS 26.7.3 和 15.8.3 均为 Apple Silicon，Film 使用 Metal。每个系统 46 个进程，共 138 条最终记录，未出现 Python 上下文警告。[逐项结果](benchmarks/1.5.1-beta.11-pipeline.csv) 中每行均含工作流、任务、安装包 SHA-256 和退出状态。Windows 汇总同一安装包上成功完成的 [12 项渲染](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52538337200/job/162549547478)、[2 项复用](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52538337200/job/162549547403)、[4 项放大及反向对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52539310540/job/162552876271) 和 [28 项回归](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52541282974/job/162559714388)。[macOS 26](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52541282974/job/162559714306) 和 [macOS 15](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52541282974/job/162559714365) 各自使用一次完整通过的任务。失败的诊断及早期构建不计入 138 项。

下表按 beta.10 → beta.11 列出秒数。第一轮先旧后新，第二轮先新后旧。两列整图均自选择 3600×2400 JPEG 起计，到 Viewer 显示完成后的原尺寸像素为止。放大单独计时，从原生 Film 计算期间按下 1:1 并平移开始。UI 场景使用默认 Retouch、Transform、Eterna 250 Production 与 Auto Level，另有实际启用人像处理的导出对照。

| 平台 | 第一轮首屏 | 第一轮整图 | 第二轮首屏 | 第二轮整图 | 放大后目标细节 | 放大后整图核对 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 16.389 → 10.649 | 66.090 → 47.458 | 19.270 → 19.189 | 64.693 → 63.702 | 41.169 → 32.966 | 41.538 → 46.539 |
| macOS 26 | 8.297 → 5.637 | 22.711 → 15.810 | 5.800 → 6.018 | 17.134 → 15.232 | 10.281 → 7.116 | 10.654 → 7.185 |
| macOS 15 | 5.107 → 5.801 | 15.377 → 12.696 | 4.836 → 6.284 | 15.079 → 15.674 | 4.962 → 7.715 | 5.040 → 7.880 |

- 三个平台的放大交接偏移均为 0 像素。Windows 先绘出图块，全图检查晚了约 5 秒。两台 Mac 在本轮都先读到 Viewer 的目标像素，不能将 macOS 26 的改善归因于图块。macOS 15 的[另一次同包配对](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52539310540/job/162552876282)中目标细节为 6.585 → 4.130 秒，新版先画出图块，全图为 6.664 → 5.753 秒。该任务另有两项旧测试的准备超时，仅用于说明波动。不能据此认定在 macOS 15 稳定提速。
- 全部分辨率对照中，新旧版从 Fit 到原尺寸都创建 1 次、复用 1 次设备会话。常驻改进主要涉及首次预热、连续操作间隙与回收，单次配对无法分离各因素。新版输入暂存条带为 11,059,200 字节，原尺寸 RGB 文件 103,718,828 字节。两轮输出写入耗时在 Windows 为 541 → 155、604 → 200 毫秒，macOS 26 为 630 → 229、765 → 177 毫秒，macOS 15 为 726 → 114、631 → 260 毫秒。Windows 第二轮的绑定时间从 303 增至 472 毫秒。操作系统缓存、CPU 负载、着色器首次编译与进程启动都会影响总时间。
- 单独在原生扫描仍在计算时按下方向键。切换场景并不等于看到下一张合成。下表计时包含实际绘制和测试读取。定时器目标间隔 20 毫秒，P95 为 95 分位数。另一次放大至原尺寸后再切图的最长间隔在新版仍有 542 至 692 毫秒，不能声称已经消除卡顿。

| 平台 | 缩放和平移 ms | 切换场景 ms | 下一张首屏 s | 定时器间隔 P95 ms | 最大间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 80 → 79 | 223 → 276 | 10.574 → 9.986 | 34.2 → 34.8 | 385.7 → 374.2 |
| macOS 26 | 80 → 80 | 82 → 167 | 5.223 → 7.974 | 47.5 → 32.0 | 452.7 → 282.9 |
| macOS 15 | 80 → 81 | 80 → 98 | 3.708 → 4.352 | 37.9 → 33.0 | 156.9 → 231.4 |

### 画面与导出

两轮完整预览均在同一台机器上逐位核对原尺寸 Film 和 Viewer 的 float32 RGBA。四对 2304×1536 六节点导出逐项核对 Film 输入、配方、适用的人像蒙版、Film 输出和解码后 JPEG 像素，全部相同。另测导出复用，未修改和只改黑白点都正确命中，改曝光后拒绝复用。每对导出 EXR 解码后的 RGBA 摘要相同。原生代码、着色器、胶片数据及许可声明共 49 项的集合摘要保持不变。下列冷导出耗时以后台渲染函数内的秒数计算，不含 UI 启动成本。只测一组，不以单次冷启动差异推断性能趋势。

| 平台 | JPEG 默认 | JPEG 人像 | DNG 默认 | DNG 人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 19.276 → 19.231 | 22.374 → 21.041 | 17.550 → 18.294 | 22.085 → 20.409 |
| macOS 26 | 5.598 → 3.151 | 5.163 → 5.361 | 2.553 → 2.814 | 4.896 → 5.026 |
| macOS 15 | 4.793 → 2.125 | 4.001 → 3.882 | 2.026 → 1.957 | 3.767 → 3.658 |

后续重点是把设备排队、图块进程冷启动、合成器等待与实际屏幕绘制分开计时。优先验证在预计整图即将完成时不再启动第二个进程的效果，尤其关注 Apple Silicon 的切图首屏及 Windows 物理独显。此次未发布正式版本。

## 2026-12-29 · 1.5.1-beta.12 · 整图与局部预览的调度

### 问题与处理

beta.11 在渲染中放大时可以启动第二个进程。上次实测，Mac 上全图有时比局部先到，另一个进程仍占用了资源。用户切图时，即使原图还在读入，也可能丢掉刚预热的 Film 设备。另一个停顿出现在 Blender 绑定图片的主线程，替换草稿会短暂绑定上一张已释放像素的全图，Retouch 蒙版则可能因首次读取后才改色彩空间而再次解码。

- `3266e96` 在 `film_timing.py`、`film_preview.py`、`viewport_tile.py` 中估算整图剩余时间。每个 Blender 进程只保留最近 32 次合格的整图耗时和 16 次冷启动图块首次绘制耗时。设备类别、配方（忽略帧号）相同，像素面积比在 0.8 至 1.25 之间，取最近最多 5 次的中位数。没有样本时分软件 Vulkan、Metal 和其他硬件使用初始估算。统计不持有照片、路径或像素。两个计时分别覆盖工作进程开始处理至输出校验、局部进程启动至首次绘制。整图样本排除草稿、失效、尺寸不符及发生竞争的渲染。
- 渲染中放大、平移需要冷启动且有整图计时可用时，局部预算含 10% 或至少 150 毫秒余量。整图剩余时间超过预算且仍符合内存、画幅与可见区域限制时才并发。发现输出文件已经开始写入就跳过，绝不打开未完成的图像。直接放大、已热的设备和可复用的队列仍可正常工作。预测只改变调度顺序。
- `compositor.py` 在单窗口切图前通知 `film_preview.py`。`film_session.py` 与 `film_backend.py` 在每个任务的私有目录中用独占创建文件决定谁先取得设备提交权。读入条带之间、计算摘要前及实际提交前检查，切图先到则不提交旧图。用户界面继续处理事件。工作进程已提交时仍立即走原取消路径。提前取消后若 650 毫秒未确认也会回退。早期 250 毫秒的上限在本地曾导致已经取消的进程被杀掉。快速 A→B→A 会重新排队核对签名，旧回复不能绑定到当前画面。
- `catalog.py`、`retouch_node.py`、`retouch_maps.py` 在读像素前指定 Film 预乘 Alpha 或蒙版 Non-Color，跳过无关的 RAW 元数据查询。`film_preview.py` 直接用新图替换草稿。需要恢复上一张成片时仍检查图像 ID。测试覆盖负值、HDR、半透明、蒙版手绘修正、丢弃与恢复。
- 没有修改 Film 算法、胶片数据、Production 颗粒、Auto Level 算法、导出精度或原生库。Blender 仍需加载并合成最终图像。设备复用限 Film 进程，仍然需要在进程间传递数据。

### 本地诊断

Linux Blender 5.3.0 使用单独的开发适配和 Mesa 软件 Vulkan。安装包的 Python 模块按旧→新、新→旧在独立配置下运行 `tests/preview_binding_benchmark.py`，每项各 10 次取中位数。单位为毫秒。输入为 1024×640、float32 RGB、ZIP 压缩 EXR，模拟旧缓冲已释放。这里仅测绑定，不含渲染与界面重绘。

| 项目 | 第一轮 beta.11 → beta.12 | 第二轮 beta.11 → beta.12 |
| --- | ---: | ---: |
| 草稿换成片 | 19.921 → 12.147 | 23.350 → 9.783 |
| 普通 Film 绑定 | 9.510 → 11.266 | 11.175 → 10.577 |
| Retouch 蒙版 | 22.667 → 15.231 | 25.488 → 15.367 |
| 回读已释放的旧图 | 10 次 → 0 次 | 10 次 → 0 次 |

普通绑定没有稳定变快。进一步用 `film_switch.py --real-film` 在真实的两次渲染之间取消一张，确认设备复用、输出浮点逐位一致。另用 `--during-film` 在自动渲染中按下方向键，单次本地测试 204 毫秒后场景切换，2.938 秒后确认下一张 Fit，仍有约 579 毫秒的最长心跳间隔。这些诊断与 Windows、Mac 实测分开记录。

单独的 `--learn-scan` 在同一个窗口用蓝图完成一次六节点自动全图，再在同尺寸红图的 Film 计算中放大。Linux 第一张的工作进程实测 51.185 秒，第二张运行 0.281 秒后确实以 50.904 秒作为剩余估算。13.138 秒先画出局部线对，63.014 秒核对到全图，接管位移为零，按下方向键后核对到正确的蓝图。开发适配使用硬件 Vulkan 初值，不能用这个初值判断 Linux 软件设备的真实速度。

### 测试口径

对照安装包 beta.11 的 SHA-256 为 `daf2ef7fc3e1940bd9dbbaef7c1a8025b50a34560d656e523d9444b6544f9056`。beta.12 为 `29b4ed5e074e168168b23701467958dcef26b3ad80c4876065fd599ef7994d64`。在 Blender 5.3.1 的独立配置中校验安装文件，再分别调用两个版本。Windows Server 2025 x64 为 Mesa 软件 Vulkan，没有物理独显的实测数据。实测的 macOS 15.8.3 使用 Apple Silicon 和 Metal。测试包含实际六节点合成、窗口按键和导出。输入为可重复生成的测试图，不代表所有相机文件或实际拍摄题材。

- [主测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52550947322)中的 [Windows 渲染](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52550947322/job/162593121188)、[放大](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52550947322/job/162593121266)、[复用](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52550947322/job/162593121324)、[回归](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52550947322/job/162593121150)和 [macOS 15](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52550947322/job/162593121226) 分别记录。macOS 26 首次排队 15 分钟未分配到机器，任务取消时没有执行任何步骤。仅调整任务矩阵[单独重跑 macOS 26](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52554083833)。
- 首屏和整图从选择 3600×2400 JPEG 起算。缩放、平移、切图和首屏采用不同的计时起点。每组同机先旧后新，再先新后旧。Windows 两组完整预览分属不同机器。放大计时从正在执行原尺寸 Film 时触发 1:1 并平移起算，图块以帧缓冲已画出目标线对为准，`viewer_pixels` 以合成后的原生 Viewer 可读为准，不能把两者都说成屏幕显示耗时。
- `--during-film` 在全图任务仍然有效时按下方向键。分别计时至场景切换完成、下一张首屏合成正确。只有旧任务还未提交时才能保留设备。即使已经激活下一张场景，直到下一张 Fit 正确显示前也不能算切图结束。
- [跨照片估算和图像绑定](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52552626323)另跑同一安装包。Windows 用[原任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52552626323/job/162598863368)，macOS 15 用[重排后的任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52552626323/job/162609022118)。未分配到机器的任务没有计入数据。

### 六节点实际结果

Windows 和 macOS 15.8.3 每个系统完成 55 项主测试和 5 项补测。[120 条记录](benchmarks/1.5.1-beta.12-pipeline.csv)中没有 Python 上下文警告。此外单独记录了 8 项 macOS 15 调度对照。macOS 26 的主测、补测、重排及[最新 Apple Silicon 队列](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52559954697)共 7 次因托管机容量不足，在分配机器前取消。没有本版 macOS 26 的实测结论。

下列所有对照均按 beta.11 → beta.12 排列。首屏和整图单位为秒。

| 平台 | 第一轮首屏 | 第一轮整图 | 第二轮首屏 | 第二轮整图 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 10.109 → 9.840 | 40.770 → 41.279 | 19.077 → 19.109 | 63.586 → 62.342 |
| macOS 15 | 4.531 → 3.811 | 12.551 → 10.339 | 3.680 → 3.652 | 11.335 → 11.111 |

| 平台 | 第一轮场景切换 ms | 第一轮下一张首屏 s | 第二轮场景切换 ms | 第二轮下一张首屏 s |
| --- | ---: | ---: | ---: | ---: |
| Windows | 284 → 174 | 8.742 → 1.353 | 233 → 218 | 9.794 → 1.541 |
| macOS 15 | 82 → 80 | 2.988 → 0.688 | 81 → 80 | 3.275 → 0.741 |

Windows 和 macOS 15 两轮都抢在提交前终止了旧请求，设备保留，新图复用了同一会话。旧版这四次都重启了进程。按键场景激活与下一张六节点首屏就绪的差距很大，后者才体现免去重建的收益。测试针对提交前的短时间窗，不能把提速倍数推广到已经开始原生计算的所有切图或普通首次打开。

| 平台 | 第一轮目标细节 s | 第一轮放大后整图 s | 第二轮目标细节 s | 第二轮放大后整图 s |
| --- | ---: | ---: | ---: | ---: |
| Windows | 33.086 → 33.270 | 46.730 → 46.795 | 42.175 → 41.085 | 54.801 → 53.197 |
| macOS 15 | 5.933 → 4.834 | 6.022 → 4.903 | 3.488 → 6.651 | 5.339 → 6.893 |

Windows 两轮都画出了先于 Viewer 的图块。macOS 15 上新版两次都压下了第二进程，首轮全图目标可读更早，第二轮旧版先画出了局部，新版反而更慢。各版本放大后交接偏移都为零。主测试中 Windows 第二轮整图最长心跳间隔从 1122 降至 913 毫秒，第一轮放大从 561 增至 900 毫秒。macOS 15 第二轮放大最长间隔从 337 增至 645 毫秒。心跳测量含测试探针、绘制与 Blender 合成，无法仅凭一次间隔归因于某个函数。

### 为何保留整图优先的判断

在 macOS 15.8.3 的[补充实验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/52554752929/job/162606342053)中，固定同一个 beta.12 安装包，交替次序测 4 对。诊断脚本只在 `allow` 组把冷启动时间预算临时设为零，仍检查剩余时间、文件发布状态、内存、画幅和视口。正常调度为 `auto`。[8 条单独记录](benchmarks/1.5.1-beta.12-mac-control.csv)未与版本对照混合。

| 项目（耗时取中位数） | 允许第二进程 | 正常调度 |
| --- | ---: | ---: |
| 开启第二进程 | 4 / 4 | 0 / 4 |
| 图块先到 | 3 / 4 | 0 / 4 |
| 目标细节可用 s | 4.768 | 5.977 |
| 整图 Viewer 核对 s | 6.925 | 6.053 |
| 原生 Film 计算 s | 3.421 | 2.855 |
| 单次测试最长心跳间隔 ms | 489.45 | 452.20 |

额外进程在 3 次测试中抢先画出目标细节，正常调度在 3 次测试中更早交付整图。8 项交接偏移均为零，没有 Python 上下文警告。保留当前对整图完成速度和资源占用的侧重。局部首显延迟仍有改进空间。现有估算跟踪 Film 工作进程，未计入工作进程结束到 Blender 最终合成之间的等待。值得继续试验在完整 Film 计算完成时直接从已有浮点图像提供可见区域，避免第二次执行胶片计算。必须保证当前照片、视野、图像方向、自动电平和颜色管理匹配，不能读取未发布的 EXR。

### 跨照片与主线程绑定

在同一进程先完成一张蓝图再放大红图。Windows 实测的首张工作进程耗时为 24.396 秒，第二张剩余估算 24.200 秒，局部在 15.309 秒绘出，28.851 秒核对原尺寸 Viewer。macOS 15 的首张耗时 4.306 秒，估算剩余 4.166 秒，预算 4.493 秒，跳过第二进程。7.489 秒可读目标像素，7.596 秒核对原尺寸 Viewer。该窗口最长一次心跳间隔为 1.863 秒，不能认为已经消除卡顿。以上测试确认了估算值来源，两机之间的秒数没有可比性。

独立任务中 1024×640 EXR 的绑定中位数如下。各版各轮每项 10 次，单位毫秒。旧版每轮 10 次都重新读入旧图，新版为 0 次。普通 Film 绑定没有稳定收益，大尺寸原图仍需同步绑定。

| 平台 | 第一轮草稿换成片 | 第一轮蒙版 | 第二轮草稿换成片 | 第二轮蒙版 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 13.007 → 6.49 | 14.844 → 8.65 | 13.327 → 6.597 | 15.154 → 8.638 |
| macOS 15 | 17.241 → 8.985 | 17.817 → 10.901 | 16.906 → 11.167 | 18.127 → 15.132 |

### 画面验证与导出

每台机器上的两组 3600×2400 原尺寸 Film 和 Viewer 的完整 float32 RGBA 摘要与前版一致。2304×1536 的嵌入 ICC 的 JPEG、Bayer DNG 分别做默认与人像导出。逐项核对 Film 输入、配方、适用的蒙版、Film 浮点输出和解码后 JPEG 像素，全部相同。复用测试核对未改照片、只改黑白点和改曝光后强制重算的 EXR 浮点摘要。全部与单独重算一致。49 个 Film 相关的原生文件、着色器、数据及许可材料集合摘要未变。只在同一机器内核对两个版本。样本覆盖 Eterna 250 Production，不能外推到所有胶卷和设备。

下表为单轮后台冷导出秒数。编译、预热与机器负载会影响结果，不据此推断稳定提速。

| 平台 | JPEG 默认 | JPEG 人像 | DNG 默认 | DNG 人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 12.781 → 12.391 | 13.526 → 13.644 | 12.084 → 12.122 | 13.483 → 13.420 |
| macOS 15 | 3.421 → 1.362 | 2.778 → 2.901 | 1.400 → 1.413 | 2.821 → 2.764 |

未发布正式版本。

## 2027-01-01 · 1.5.1-beta.15 · 在整图合成前显示检查区域

### 为什么这轮改视口

beta.12 会按设备和最近几次耗时决定是否启动第二个进程。当独立图块很可能更慢，或晕光、扩散等效果需要周围像素时，用户会在已放大的小预览上等待整张 Film 结果写入 EXR、校验、绑定、合成。全图 Film 计算一结束，当前视口需要的浮点像素其实已经在工作进程中。

- `c3d3e80`（内部 beta.13）在 `viewport_tile.py`、`film_tile.py` 和 `film_preview.py` 中接入一次性区域请求，将其限制在一个直通整图扫描的私有目录。只在原来的独立图块路径没有启动时尝试。平移可替换尚未读取的请求，独立文件名使过期响应无法画在新位置。先校验图像身份、编辑代次和原文件，切换照片或失效后丢弃。
- `film_backend.py`、`film_scope.py` 和 `film_session.py` 提前执行原有的全图统计，只做一次。直接复制最终扫描的对应区域，在副本上处理行序、电平和边缘。自动模式沿用本次整图测得的黑白点，手动模式使用五个控制点。没有自动测光结果就跳过。保留全图颗粒和空间效果。临时绘制仍使用原有 RGBA16F 纹理，保存、导出和整图接管只用原来的全图结果。
- `4fd62e2`（内部 beta.14）修复原生卡片变化导致的短时旧图。合成期间常规签名轮询暂停，直接关掉最后一个 Auto Level 不一定更新编辑代次。在本地窗口复现 16 次旧图绘制，最后一次发生在 1.512 秒。绘制前补查卡片顺序、节点身份与静音、曝光、帧和渲染设置，保持原有色彩管理与视口身份检查。等待文件时通过轻量检查减少对上游的重复访问，空闲轮询时最多每 150 毫秒复核完整签名，读到新文件时跳过节流。
- `e0a3b8b`（beta.15）在 Fit、调参、撤销、导出等导致局部失效时删除未读取的请求。原来的清理只删除输出，合成前仍可能白做一次处理。本地以 668×822、2000×1500 两种窗口模拟先取消再读取，原来多写 8,785,664 和 48,000,128 字节，修改后均为 0。如果工作进程已经读走请求，允许它自行结束，由原作业清理，不阻塞视口。

### 验证边界

只对标准 sRGB、适配的直通节点顺序、不透明扫描、单个查看器启用。整张图不超过 2400 万像素，裁切范围小于整图且最多 300 万像素。申请时系统空闲内存须达到 512 MiB 加每个区域像素 64 字节，写入时额外检查完整浮点帧、局部副本及 64 MiB 磁盘余量。启用实际人像调整、改变构图、使用自定义图或空间不足时保留原生预览。超过限制不会降低最终分辨率。

本地诊断使用 Blender 5.3.0、Linux 软件 Vulkan、临时适配的工作进程，不能替代下方安装包测试。`film_region --real-film` 检验 Eterna 250 Production 复用同一会话时，启用局部前后 RGBA 与统计逐位一致。`viewport_region` 覆盖移动、发布竞争、权限异常、文件损坏、编辑和切换。`staged_detail`、`viewport_queue`、`film_timing` 也已通过。合成期间关闭 Auto Level 或改为 +1/3 EV 的窗口探针均未绘出旧区域。曝光探针中轻量检查中位数约 0.125 毫秒，完整签名约 3.25 毫秒，两者用途不同。

`--region-fit` 是另加的本地窗口回归。在 1:1 请求生成后按 Fit，第一次撤回耗时 80 毫秒，最终摘要相同，但测试代码在统计次数时访问了错误作用域。修正计数器后重跑通过，撤回耗时 284 毫秒。确认任务未替换、整图只完成一次、没有生成或绘制局部，完整 Film 和 Viewer 摘要与保留局部的对照分别一致。两次计时不足以推断稳定延迟。

### Blender 5.3.1 安装包实测

[本轮工作流](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53063814477) 使用独立配置、同一份 beta.15 安装包和 beta.12 对照。测试分支 `91b504e` 在 `e0a3b8b` 基础上增加了验收脚本，不发布 Release。Windows Server 2025 x64 的 Film 设备为 Mesa llvmpipe 软件 Vulkan，无法判断物理独显性能。macOS 15.8.3 和 26.7.3 均为 Apple Silicon、Metal。每个系统 65 个进程，包括基线、候选和回归测试。[195 条记录](benchmarks/1.5.1-beta.15-pipeline.csv)全部通过，没有记录到 Python 上下文警告。测试采用可重复生成的图片，未覆盖所有相机、分辨率和显卡。

| 安装包 | SHA-256 |
| --- | --- |
| 1.5.1-beta.12 | `29b4ed5e074e168168b23701467958dcef26b3ad80c4876065fd599ef7994d64` |
| 1.5.1-beta.15 | `dcf2f8b7eefb6dd04b025530a52b49f83c724dd79912bc064f39d147ebb18322` |

视口用 3600×2400 的六节点测试图，Retouch 和 Transform 保持默认，Film 使用 Fujifilm Eterna 250 与 Production 颗粒，最后是 Auto Level。JPEG 和 Bayer DNG 在同一机器上分别对比完整 Film 和 Viewer 的浮点像素摘要，全都相同。12 对 2304×1536 的六节点导出覆盖内嵌 ICC 的 JPEG、Bayer DNG、默认设置与人像调整，输入、设置、Film 输出、适用的人像蒙版和最终 JPEG 解码像素逐项相同。复用与重算 EXR 的摘要一致。49 个随包 Film 文件的组合摘要未变。27 条可测量交接的焦点偏移均为 0.0000 像素。

在整图扫描已启动时按下 1:1 并平移，时间从按键开始计算。以下为默认调度，两种先后顺序各一对，取两次中位数，单位为秒。箭头左侧是 beta.12，右侧是 beta.15。单独完成另一张图的扫描以记录本机耗时后，再测一对，列在后两列。

| 系统 | 目标细节 | 整图接管 | 有历史耗时的目标细节 | 有历史耗时的整图接管 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 18.825 → 18.405 | 35.160 → 34.772 | 14.472 → 14.227 | 27.117 → 26.840 |
| macOS 15 | 5.595 → 2.873 | 5.678 → 5.655 | 7.601 → 5.079 | 7.645 → 9.215 |
| macOS 26 | 7.251 → 3.412 | 7.620 → 6.381 | 7.671 → 4.212 | 7.723 → 7.568 |

在单独的适屏测试中，用两对记录比较从选中照片到显示首屏、整图和其中的整图 Film 计算。另两对在渲染期间按向下键，分别测量场景切换与看到下一张可用预览的时间。单位为秒。

| 系统 | 适屏首屏 | 完整预览 | 整图 Film 计算 | 场景切换 | 下张首屏 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 9.814 → 10.343 | 38.321 → 39.647 | 22.587 → 23.659 | 0.287 → 0.344 | 1.267 → 1.092 |
| macOS 15 | 5.964 → 5.367 | 14.702 → 13.550 | 2.596 → 2.746 | 0.081 → 0.080 | 0.912 → 0.818 |
| macOS 26 | 7.426 → 6.360 | 19.293 → 16.609 | 3.559 → 3.327 | 0.084 → 0.134 | 1.375 → 1.516 |

以下为独立的路径验证。仅探针人为抬高启动额外进程的成本，确保走整图裁切路径。领先时间是同一次渲染中整图接管减去局部首次实测绘出的时间。局部处理时间不含 Film 和完整统计。切图是在局部可见时按下方向键。

| 系统 | JPEG领先秒 | DNG领先秒 | JPEG处理毫秒 | DNG处理毫秒 | 切换秒 | 下张首屏秒 | 禁用后旧图绘制次数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 1.807 | 2.093 | 9.34 | 8.79 | 0.165 | 1.315 | 0 |
| macOS 15 | 2.592 | 2.357 | 19.74 | 13.92 | 0.085 | 4.191 | 0 |
| macOS 26 | 2.978 | 2.579 | 31.60 | 28.55 | 0.086 | 5.356 | 0 |

后台六节点冷导出各一对，单位为秒。启动、编译、预热和负载影响大。

| 系统 | JPEG默认 | JPEG人像 | DNG默认 | DNG人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 9.701 → 9.743 | 11.158 → 11.284 | 9.484 → 9.738 | 11.022 → 11.176 |
| macOS 15 | 5.271 → 2.646 | 4.760 → 4.404 | 1.972 → 1.994 | 4.023 → 4.456 |
| macOS 26 | 6.426 → 2.129 | 5.798 → 4.467 | 2.209 → 2.599 | 4.421 → 4.623 |

### 如何解释这些数字

- 两次默认放大中，Mac 旧版的 `viewer_pixels` 记录原生 Viewer 已有目标位置的清晰线条，新版的 `region` 记录窗口中已经绘出的目标细节。前者用约 80 毫秒间隔的测试定时器读取，后者由绘制回调观察，不能把这组数据理解成两次显示器扫描时间或 GPU 运算速度。两台 Mac 的目标细节提前约 49% 和 53%。Windows 两版都选择独立图块，两对一快一慢，不能推断稳定改善。
- Windows 的适屏整图均值略慢，macOS 26 提早切图后的下张首屏略慢。macOS 15 已有历史耗时的单轮中，局部更早可见，整图接管却多等了 1.57 秒。此时主线程测试定时器最长间隔为 984 毫秒。默认放大两次中最大的间隔为 Windows 566 毫秒、macOS 15 为 613 毫秒、macOS 26 为 381 毫秒。间隔是整个脚本期间观测的，不等于每次按键的响应时间。强制路径的测试还包含为比较画质而同步读回两张完整图，不能拿它的最长间隔推断实际卡顿。
- macOS 上显示局部时切图，场景在 0.09 秒内变化，但下张可用首屏等了 4.19 和 5.36 秒。这发生在旧片扫描刚结束的阶段，早于设备提交时切换的结果不能代表这个场景。后续需要分开记录旧片合成退出、新片解码开始、首次显示与 Film 首次显示，判断能否在旧合成结束前准备下一张，保持旧片不串入新片。
- `python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.15.zip` 校验三个系统的版本、安装包、画面与调度。另对 beta.12 两个已有平台重新校验通过。此轮为测试版，未发布正式版本。

## 2027-01-01 · 1.5.1-beta.16 · 在整图写出期间切换照片

### 复现与处理

`3cd13de`。上轮 macOS 在局部已显示时按下方向键，场景约 0.09 秒就换了，下一张带 Film 的适屏预览仍需 4.19 至 5.36 秒。回看日志，按键后约 0.4 秒已经启动下一张 Film，复用次数却从预期的 2 变成了 0。旧版只在设备提交前和所有文件完成后保留工作进程。GPU 已经返回、工作进程仍在写入或校验旧 EXR 的间隙，切图会终止它，下一张需要重建进程与设备。

- `film_session.py` 在成功取得并检查原尺寸浮点结果后写入作业私有的 `native-finished`。仅在收到此信号后，主进程才能请求跳过后面的输出。设备提交前仍采用原有的互斥提交逻辑。
- `film_preview.py` 在切换时检查一次，若此时设备仍在计算，则在下一次轮询原本要终止旧进程前再检查一次。沿用 650 毫秒异步确认期限。按键路径不等待工作进程。已退出、导出抢占、超时以及真正仍在运行的设备调用保留原行为。即使快速切回原图，也不绑定已请求丢弃的结果。
- `film_backend.py` 在打开 EXR 之前、紧凑 RGB 的相邻条带间、关闭文件后与完整统计完成后检查取消。中途退出要关闭文件，避免关闭半写文件的错误覆盖取消状态并触发设备重置。保留完整扫描与导出的处理顺序、全精度存储和校验。整幅压缩写入或单次文件哈希内部不能抢占，遇到慢盘或大图仍可能超过确认期限并重启。
- 本地 Blender 5.3.0 软件 Vulkan 窗口诊断中，旧版下一张首屏 4.909 秒、旧进程被终止。新版 2.558 秒、同进程累计复用两次。两张首屏的 Film 和 Viewer 浮点摘要分别相同。另用 `tests/film_switch.py --real-film` 在三个真实渲染请求中取消第二次输出，校验跳过、设备不重置、首尾画面一致。`tests/film_transport.py` 覆盖在条带之间取消且关闭半写 EXR 报错的情况。

### 实测设计

[验收工作流](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53066529910) 使用分支 `verify/v1.5.1-film-output-reuse` 的 `cd5e263`。同一个操作系统的不同任务可能分配到不同主机，每一对新旧版本均在同一任务和同一台机器上测量，两个版本分别安装到独立配置。所有 Windows 与 Mac 任务先校验相同安装包的 SHA-256。

| 安装包 | SHA-256 |
| --- | --- |
| 1.5.1-beta.15 | `dcf2f8b7eefb6dd04b025530a52b49f83c724dd79912bc064f39d147ebb18322` |
| 1.5.1-beta.16 | `8c4cb8df058ba4466d58070b5ee7bec4fd8136260904aaadbe48eb0932679885` |

`tests/adaptive_preview_ui.py` 在 3600×2400 测试图、六节点默认流程、Eterna 250 Production 颗粒与 Auto Level 下，用实际窗口切至 1:1 并平移。专项测试 `--region-switch` 固定走完整扫描裁切路径，看到目标细节后马上按向下键。下一张是另一张 JPEG。计时止于正确照片带 Film 的适屏画面，随后在无额外事件循环的情况下读取其完整 Film 和 Viewer 浮点数据。下表按旧版 → 新版列出每一对从按键到首屏的秒数。JPEG 第一对先旧后新，第二对先新后旧，另加 DNG 切换到 JPEG 一对。此结果只代表该时机，普通切图与默认调度另测。

| 系统 | JPEG第一对 | JPEG第二对 | DNG 切至 JPEG | 同进程次数 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 17.425 → 1.815 | 17.461 → 2.098 | 17.405 → 2.120 | 0/3 → 3/3 |
| macOS 15 | 3.789 → 0.724 | 0.792 → 0.568 | 3.807 → 0.625 | 1/3 → 3/3 |
| macOS 26 | 3.434 → 0.565 | 6.219 → 0.786 | 5.004 → 1.047 | 0/3 → 3/3 |

默认调度与更早按键的对照，各两对取中位数，单位为秒。适屏与整图从选中照片开始。1:1 从完整 Film 扫描期间按键并平移开始，记录目标细节与整图接管时刻。提前切图在设备提交前发出按键，记录下一张适屏首屏。

| 系统 | 适屏首屏 | 完整预览 | 1:1 目标细节 | 1:1 整图接管 | 提前切图首屏 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 9.872 → 9.505 | 42.956 → 36.944 | 15.918 → 16.561 | 24.305 → 25.526 | 1.488 → 1.429 |
| macOS 15 | 6.618 → 5.508 | 15.955 → 14.421 | 3.901 → 3.634 | 6.699 → 6.428 | 0.857 → 0.869 |
| macOS 26 | 6.963 → 6.476 | 17.167 → 16.306 | 3.786 → 3.896 | 6.522 → 6.960 | 0.897 → 1.022 |

完整六节点冷导出，2304×1536 合成测试图，各一对，单位为秒。

| 系统 | JPEG默认 | JPEG人像 | DNG默认 | DNG人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 12.776 → 12.835 | 13.902 → 13.982 | 12.422 → 12.533 | 15.701 → 15.239 |
| macOS 15 | 5.053 → 1.954 | 4.601 → 4.649 | 2.453 → 2.012 | 4.170 → 4.470 |
| macOS 26 | 5.185 → 2.348 | 5.388 → 4.402 | 2.338 → 2.550 | 4.656 → 4.119 |

### 验收与剩余问题

- Windows Server 2025 x64 使用 llvmpipe 软件 Vulkan。macOS 15.8.3、26.7.3 使用 Apple Silicon 和 Metal。Blender 5.3.1 共 [213 条记录](benchmarks/1.5.1-beta.16-pipeline.csv)，每个系统 71 条，全部通过，记录到的 Python 上下文警告为 0。
- 专项切图中，旧版 9 次有 8 次调用了旧进程的 kill，只有 macOS 15 第二对复用了进程。新版 9 次都沿用了同一进程，Film 设备均为创建 1 次、累计复用 2 次。9 对下一张适屏的完整 Film 与 Viewer 浮点像素摘要分别一致。macOS 26 的两次 JPEG 切图平均由 4.827 秒降至 0.676 秒。Windows 这一组显著受软件渲染器初始化影响，不适用于独显。
- 普通六节点预览的整图与 12 对导出分别核验通过。包括启用人像调整时的蒙版、Film 浮点结果和最终解码像素。全部 27 次有记录的局部接管焦点偏差为零。原生卡片开关后没有重复绘制旧区域。Film 引擎、着色器、数据与许可文件的组合摘要与测试基线一致。
- 本轮收益集中在旧扫描已经算完、尚未完成输出的时段。普通首次 1:1 的两次结果仍有波动，Windows 和 macOS 26 没有提速。单次冷导出受加载和编译影响，不能据此宣称引擎提速。提前切图和局部出现瞬间切图的时间不能互相代替。
- 各跑一次的 `--learn-scan` 会完成前一张、打开新照片、放大、平移并返回前一张。macOS 15 的最长测试定时器间隔从 934 变为 1680 毫秒，macOS 26 从 627 变为 1632 毫秒。两台 Mac 的第 95 百分位均未增加。只记录了全程最长间隔，还无法归因到某个操作。后续需要区分读取测试像素、重新绑定 Viewer、整图合成和旧照片回显，先复测长间隔的发生阶段。没有发布正式版本。

## 2027-01-01 · 回访时 Reader 被过早清理（1.5.1-beta.17）

### 定位

在 [beta.15 与 beta.16 的定时器复测](benchmarks/1.5.1-beta.16-gaps.csv)中，每台机器按旧、新、新、旧运行同一套 `--learn-scan`。macOS 15 最长间隔 2075.5 毫秒，其中 1770.27 毫秒落在测试脚本的 `Image.pixels` 切片中。Mac 两台共八次回访的缓存绘制调用在按键后 0.16 至 0.33 秒返回。旧测量包含回读成本，不能代表首屏。两台 Mac 分别还有 539 和 738 毫秒不与测试切片重叠的间隔，不能简单从总数中扣掉取样时间。

`bc6a6dd` 修复 [catalog.py](../blender_raw/catalog.py) 中近期图像的清理计数。已删除的 Film、已释放的缓冲、非缓存记录和本次超限释放的图像原先仍然挤占五个名额。重访时 [compositor.py](../blender_raw/compositor.py) 读取图像尺寸可能触发主线程重新加载 EXR。现在只计仍然保留的缓冲。活跃和已修改图像仍受保护，非活跃图像的 384 MiB 限制及后台策略不变。用真实 EXR 在旧版重现误删，新版通过 [缓存边界测试](../tests/cache_buffers.py)。

### 对照

使用同一份安装包 `7c68fc67277936f100d51782f83d2378231a231d1ddbfe297d54d85cbb02a939`，对照 beta.16。见 [三平台安装与渲染](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53069548726)、[独立 EXR 对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53069600852) 和 [测量表](benchmarks/1.5.1-beta.17-pipeline.csv)。Windows Server 2025 x64 使用软件 Vulkan，macOS 15.8.3 与 26.7.3 使用 Apple Silicon Metal。均为 Blender 5.3.1 的安装版插件。测试图为合成图卡。

被动计时使用 3600×2400 JPEG、完整六节点、Eterna 250、Production 颗粒。先完成一张，再在另一张的原尺寸 Film 扫描中放大、平移，等完整画面后按键切回首张。每个版本两次，取中位数。尺寸查询列为按键后两次调用合计。缓存绘制与原生就绪均从按键起算。定时器间隔覆盖整个序列，各次最大值的中位数不能代表最坏情况。

| 系统 | Reader 保留 | 尺寸查询 ms | 缓存绘制 s | 原生就绪 s | 间隔 P95 ms | 最大间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0/2 → 2/2 | 54.5 → 6.3 | 0.153 → 0.121 | 2.351 → 2.301 | 43.8 → 41.2 | 731.9 → 695.8 |
| macOS 15 | 0/2 → 2/2 | 198.7 → 13.7 | 0.855 → 0.227 | 5.271 → 4.520 | 57.6 → 49.0 | 1366.0 → 925.5 |
| macOS 26 | 0/2 → 2/2 | 111.3 → 8.1 | 0.611 → 0.330 | 4.851 → 4.005 | 56.7 → 48.9 | 731.2 → 630.8 |

在这六次新版被动测试中均保住了 Reader。原生整图仍需要合成，缓存绘制不能当成原生全分辨率时间。macOS 15 仍有 579 至 797 毫秒落在插件自己的缩略图读回上，macOS 26 为 344 至 431 毫秒。这部分在画面已经显示后发生，下一步单独处理。

### Reader 交换格式实验

`29213cb`。[独立测试](../tests/reader_transport_benchmark.py)比较同一份全浮点 EXR 的快速 ZIP 与无压缩。每种组合两次，先 ZIP、再两次无压缩、最后 ZIP。全部 24 次均核对完整 RGBA、测光与元数据。JPEG 测试图来自有纹理与噪声的渐变，另有一组模拟解马赛克后相机 RGB。每格为毫秒中位数。见 [逐次记录](benchmarks/1.5.1-beta.17-reader.csv)。

| 系统 | 输入 | 写入 | 首次加载 | 释放后重载 |
| --- | --- | ---: | ---: | ---: |
| Windows | JPEG | 356 → 180 | 88 → 143 | 96 → 247 |
| Windows | 相机 RGB | 680 → 191 | 184 → 136 | 130 → 248 |
| macOS 15 | JPEG | 498 → 326 | 148 → 65 | 101 → 63 |
| macOS 15 | 相机 RGB | 671 → 291 | 120 → 59 | 111 → 53 |
| macOS 26 | JPEG | 374 → 235 | 106 → 59 | 79 → 41 |
| macOS 26 | 相机 RGB | 489 → 170 | 115 → 53 | 112 → 57 |

JPEG 交换文件从约 34 MB 增至 104 MB，模拟相机 RGB 从约 97 MB 增至 104 MB。Windows 重载明显变慢。保留现行 Reader 压缩。若再试 Mac 专用策略，应计入 Film 正在使用的磁盘额度并实测慢盘、打包与取消清理。此处未更改压缩策略。

### 其他六节点检查

每个平台 79 条安装版进程记录。全部 237 条通过，没有记录到 Python 上下文警告。12 对导出的输入、设置、Film 浮点数据和最终解码像素完全匹配，人像模式另核对蒙版。关闭 Auto Level、退出局部预览、按键切图时的输出丢弃及原生交接均保留校验。六节点图卡还观察到以下用时，冷启动和机器负载可能影响结果。

默认调度与更早按键的对照，各两对，单位为秒。适屏与整图从选中照片开始。1:1 从完整 Film 扫描期间按键并平移开始，记录目标细节与整图接管时刻。提前切图在设备提交前发出按键，记录下一张适屏首屏。

| 系统 | 适屏首屏 | 完整预览 | 1:1目标细节 | 1:1整图接管 | 提前切图首屏 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 12.027 → 11.378 | 50.268 → 48.287 | 23.049 → 22.363 | 50.367 → 48.216 | 1.490 → 1.481 |
| macOS 15 | 6.191 → 5.104 | 16.015 → 13.101 | 3.962 → 4.134 | 6.306 → 7.470 | 0.777 → 0.762 |
| macOS 26 | 7.046 → 4.486 | 16.650 → 12.529 | 4.021 → 3.958 | 7.511 → 7.120 | 0.777 → 1.239 |

完整六节点冷导出，2304×1536 合成测试图，各一对，单位为秒。

| 系统 | JPEG默认 | JPEG人像 | DNG默认 | DNG人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 13.235 → 12.325 | 14.079 → 13.852 | 12.237 → 12.208 | 14.401 → 14.230 |
| macOS 15 | 5.034 → 2.271 | 4.366 → 4.806 | 1.921 → 2.201 | 4.088 → 4.231 |
| macOS 26 | 3.368 → 1.774 | 2.912 → 3.469 | 1.468 → 1.304 | 2.703 → 2.605 |

## 2027-01-01 · 避免适屏回访重复读取整幅 Viewer（1.5.1-beta.18）

### 问题与处理

`1af4e12`。864 万像素的线性浮点 RGBA 约 138 MB。仅为了生成长边 240 像素的图库缩略图，合成完成后的定时器仍会把整幅 Viewer 复制到 NumPy。即使同一照片已经有缩略图，也可能在用户开始下一次操作时阻塞 Blender。

- [compositor.py](../blender_raw/compositor.py) 在切换场景前记录旧任务是否仍在渲染。[edited_preview.py](../blender_raw/edited_preview.py) 在连切、延迟挂接、取消或需要请求恢复合成时强制沿用完整校验。合成完成后，只有与本次绘制绑定的同一个完成对象可以复用一次。忙碌、切换和失败都会消费或清除这次机会。值相同的另一次合成不能沿用。
- [focus_cache.py](../blender_raw/focus_cache.py) 保留已保存缩略图的路径。当适屏纹理成功画出后记录来源和修订号。主线程提交缩略图前，重新验证单窗口、图像尺寸、完整图像与堆栈签名、解码和 Film 缓存、显示设置及已保存缩略图的路径和数据是否存在。严格限于超过 400 万且不超过 1200 万像素的合格适屏回访。原生 Viewer 仍照常重新合成。没有更改 Film、颗粒、曝光、色彩、导出或大图读回上限。
- [fit_cache.py](../tests/fit_cache.py) 覆盖不同的同值完成对象、图像替换、重绘、中断、重复合成、导出、撤销失效、缩略图缺失与空帧回退。已知边界为 Blender 若在无中断信号的情况下交付尺寸正确、有数据但全部透明的 Viewer，复用分支无法通过像素判空。无数据检查、取消及中断时的像素检查仍在。窗口测试会另外验证取样与最终整图。
- 本地 Blender 5.3.0 软件 Vulkan 诊断首次命中时，回访校验 8.21 毫秒，读取整幅 Viewer 零次。与上一轮相同的蓝卡最终 Film 和 Viewer 浮点摘要一致。本地仅用于排查，以下采用跨平台安装包。

### 同机对照

安装包 `6ee00c0203875a50adc3f67724339780f741b5a7b01f19dee2002b656dcce871`。见 [测试任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53070835726) 与 [逐次记录](benchmarks/1.5.1-beta.18-pipeline.csv)。此轮以 beta.17 为对照，沿用上节协议，单独重新启动了测试机。不要将两个批次直接连成一次计时。以下各次回访从按键开始计时。缩略图读回与复用校验均只计算这次切回之后的调用。

| 系统 | 复用缩略图 | 缩略图读回 ms | 复用校验 ms | 缓存绘制 s | 原生就绪 s | 间隔 P95 ms | 最大间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0/2 → 2/2 | 44.2 → 0.0 | 0.0 → 7.6 | 0.132 → 0.130 | 2.344 → 2.685 | 43.9 → 41.3 | 684.0 → 884.0 |
| macOS 15 | 0/2 → 2/2 | 522.3 → 0.0 | 0.0 → 7.8 | 0.162 → 0.158 | 3.055 → 3.074 | 39.5 → 36.1 | 1173.2 → 853.1 |
| macOS 26 | 0/2 → 2/2 | 357.5 → 0.0 | 0.0 → 8.8 | 0.638 → 0.276 | 4.091 → 4.134 | 52.3 → 48.7 | 1207.5 → 731.5 |

6 次被动回访均复用已保存的缩略图，`_read_small` 在返回后均未执行。原尺寸 Film 与 Viewer 的完整摘要各自在同一台机器的四次交替测量中完全相同。每个平台每版仅两次。macOS 15 旧版两次读回分别为 79 与 965 毫秒，macOS 26 为 617 与 98 毫秒，跨度较大。上述结果能证实少了一次整幅复制，不能把整段加速或变慢全部归因于它。Mac 上整图再次就绪时间变化很小，Windows 增加了约 0.34 秒。

- Windows 两次新版序列最长间隔为 800、968 毫秒，分别出现于放大交接和训练图绑定。后一次与 `film_preview._poll_job` 重叠约 627 毫秒，其中 `_cached_image` 约 378 毫秒。两次峰值均在本次复用发生前。应继续分开测量加载、绑定后合成和窗口绘制。
- macOS 15 新版最长一次间隔为 1056 毫秒，起点正在合成，终点已退出合成。已记录的 Python 调用只能解释其中很小一部分。macOS 26 新版最长两次为 771、692 毫秒，发生在放大交接和等待扫描期间。仍没有依据把所有间隔归于某个单独模块。
- 回访不会改善首次打开时必须完成的 Film 计算。Windows 上没有独立显卡对照，所用 Vulkan 为 llvmpipe。宿主 CPU 或软件 GPU 的窗口实测不能代表 NVIDIA 或 AMD 独显的交互表现。Mac 上实际运行 Metal。

### 完整六节点

三个系统各 80 条安装版进程记录，240 条全部通过，没有记录到 Python 上下文警告。12 对 JPEG 和 DNG 导出均核对了输入与设置、Film 浮点结果和最终解码像素，人像模式还核对蒙版。原生交接共 45 条焦点偏差记录，全部为零。局部预览期间关闭 Auto Level 的三次检查均无旧画面绘出。

在另一组直接采样窗口颜色的 `--auto-look` 和 `--large-fit` 测试中，每台机器每个尺寸连续回访三次。下表列出中位数，单位为秒。缓存列为实际帧缓冲颜色检查成功，原生列为原尺寸 Viewer 颜色检查成功，两列均包含各自的取样开销。共 18 次回访均显示正确的照片。1244 万像素组超出本轮缩略图复用范围，作为原有大图路径的回归检查。

| 系统 | 864 万缓存 | 864 万原生 | 1244 万缓存 | 1244 万原生 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 0.188 | 2.267 | 0.213 | 3.453 |
| macOS 15 | 0.235 | 4.258 | 0.171 | 4.785 |
| macOS 26 | 0.202 | 4.212 | 0.441 | 6.325 |

局部结果刚出现就按方向键切到另一张图，记录下一张适屏首屏用时，单位为秒。9 对均同机使用原进程，核对了下一张的完整 Film 和 Viewer 浮点摘要。DNG 转 JPEG 各一对，三台机器用时均上升。该路径没有命中已保存缩略图，需继续复测派发与扫描耗时。

| 系统 | JPEG第一对 | JPEG第二对 | DNG转JPEG | 同进程次数 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 1.671 → 1.801 | 1.776 → 1.786 | 1.790 → 2.742 | 3/3 → 3/3 |
| macOS 15 | 0.581 → 0.733 | 0.754 → 0.739 | 0.494 → 0.667 | 3/3 → 3/3 |
| macOS 26 | 0.954 → 0.775 | 0.693 → 0.710 | 0.695 → 0.951 | 3/3 → 3/3 |

默认调度与更早按键的对照，各两对，单位为秒。适屏与整图从选中照片开始。1:1 从完整 Film 扫描期间按键并平移开始，记录目标细节与整图接管时刻。提前切图在设备提交前发出按键，记录下一张适屏首屏。

| 系统 | 适屏首屏 | 完整预览 | 1:1目标细节 | 1:1整图接管 | 提前切图首屏 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 10.215 → 9.668 | 39.132 → 37.628 | 17.478 → 17.811 | 33.812 → 35.011 | 1.831 → 1.323 |
| macOS 15 | 5.189 → 5.007 | 13.251 → 12.481 | 2.195 → 2.085 | 3.274 → 3.127 | 1.010 → 0.734 |
| macOS 26 | 6.220 → 5.356 | 16.005 → 13.704 | 3.434 → 3.407 | 6.373 → 6.314 | 0.894 → 1.091 |

完整六节点冷导出，2304×1536 合成测试图，各一对，单位为秒。

| 系统 | JPEG默认 | JPEG人像 | DNG默认 | DNG人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 11.288 → 11.205 | 12.814 → 12.884 | 12.064 → 11.083 | 13.872 → 12.659 |
| macOS 15 | 3.641 → 1.759 | 4.849 → 4.234 | 1.976 → 2.520 | 4.137 → 4.209 |
| macOS 26 | 5.476 → 2.053 | 5.591 → 4.853 | 2.363 → 2.648 | 4.881 → 4.039 |

首次完整预览的两次样本中位数有所下降，但读回复用在回访时才发生。首次渲染仍需独立定位，不能据此承诺固定提速。Windows 软件 Vulkan 的首次 1:1 和整图接管中位数略有增加。单对冷导出受初始化、编译及负载影响，未观察到各场景一致的速度提升。

## 2027-01-01 · 缩短 Reader 到全幅 Film 的等待（1.5.1-beta.19 与 beta.20）

### 首次全分辨率预览

在适屏效果已经生效时，原生 Reader 从代理图换到完整照片。原先这次切换只注册一个立即执行的定时器。Blender 可能先开始合成，Film 调度器此时必须等待，已经空闲的常驻渲染器收不到新工作。原生 Reader 绑定结束时间和下一次 Film 任务入口之间因此可能相隔数秒。

- `6a79c63` 在 [adaptive_preview.py](../blender_raw/adaptive_preview.py) 刚绑定这次新解码的完整 Reader 后，复用 [viewport_tile.py](../blender_raw/viewport_tile.py) 已经验证的视图及输入。仅当单窗口、单视口、六个效果、默认直通路径、200 万至 1200 万像素、无交互或在途工作，且内存和上一轮 Film 会话均可用时，调用 [film_preview.py](../blender_raw/film_preview.py) 的原有调度器。读取、渲染与 Blender 的中间合成可以重叠。结果仍在合成空闲时复核和绑定。大图、正在使用美肤蒙版或几何变换、非标准色彩管理等情况继续用普通路径。
- [film_scope.py](../blender_raw/film_scope.py) 用只读视图校验直方图文件，沿用项目已有的系统 SHA-256 实现和回退。完整覆盖表头与样本，保留文件长度、尺寸及浮点检查。校验失败不复用该数据。没有改 Film 算法、配置、颗粒、色彩管理或 EXR 精度。
- [第一轮安装包测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53073816883) 使用 `331ef13e9604bd56c846347d034c14a08704cc8596b418269ee9507556fe3445`。两版 Mac 各 83 个进程通过。Windows 基线的第二次放大在画面通过后，移除输入 `blue.jpg` 时遇到 WinError 32。交互式任务发送终止信号后异步回收，测试清理时子进程仍可能占用原图。第二轮仅在测试退出时显式等待已终止的工作进程，清理失败仍会使测试失败。第一轮没有通过全部验收。

### 提前提交暴露的问题

- Windows 软件 Vulkan 第一次对照中，原生 Reader 到提交的间隔从 1861 毫秒降至 11 毫秒。立即放大并切图时，两次中有一次进入了不可中断的设备调用，旧进程被终止。下一张重新初始化的渲染耗时 7.30 秒，从按键至新照片适屏效果完成共 10.98 秒。另一组成功复用了设备，仍需等 Blender 释放合成器。
- 两版 Mac 在 Reader 刚绑定时放大，第一轮新版的三次目标位置都等到了整图。原因是调度器在中间合成时无法遍历堆栈，恢复轮询时当前帧有时已经错过了从同一次扫描取得局部的机会。虽然 DNG 完整接管更早，两台 Mac 的 DNG 局部首次可见分别比基线晚 0.54 和 0.14 秒。
- `8aa543c` 在 [film_session.py](../blender_raw/film_session.py) 为提前提交的 Windows 软件 Vulkan 扫描留出从派发起最多 550 毫秒的取消机会。读取、准备和输入指纹计算计入这段时间。若仍有余量，只在子进程进入设备前短轮询，最后仍由独占文件决定是否取消。超过窗口的操作仍可能重建设备。硬件 Vulkan、Metal、普通调度、导出和 Blender 主线程没有这段等待。
- 合成期间由绘制回调记录实际可见范围。定时器只向匹配的现有扫描请求一块最多 300 万像素的区域。若时间预算更适合独立图块，保留原调度。预读纹理在空闲复核或已验证的完整 Film 交接前禁止显示，复核经过文件身份、堆栈签名及修订号检查。撤销、切图、导出、输入变化和资源不足沿用失效或回退路径。见 [viewport_region.py](../tests/viewport_region.py)、[film_switch.py](../tests/film_switch.py) 和[复测步骤](development.md#reader-合成与原尺寸-film-提交151-beta21)。
- 本地 Blender 5.3.0 的 Linux 适配环境仅供诊断。记录到一次 623 毫秒心跳间隔，其中测试本身切片取样耗时 129 毫秒，读取并校验两幅完整图像耗时 410 毫秒。另一个无测试读回的 355 毫秒间隔包含约 196 毫秒的结果绑定。不能把心跳间隔直接解释为界面冻结时长。局部预读实测先显示目标线对，整图接管偏差为 0，完整 DNG 的 Film 和 Viewer 摘要分别与原始等待路径一致。

### Windows 高负载下的撤回决定（1.5.1-beta.21）

[第二轮测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53075318547) 与 [beta.20 数据](benchmarks/1.5.1-beta.20-pipeline.csv) 使用 `a8a7af9a431f31f734affa5555a8f77fb8ae6218b579af75e04c1543ddf47a52`。三平台各 87 个进程完成，输出一致，计时揭示了严重的体验问题。Windows 软件 Vulkan 四次切图均重建了渲染器。即使读取和计算指纹已占用了部分窗口，主线程处理按键时仍可能错过 550 毫秒的期限。

在两版均于原尺寸 Reader 刚绑定时请求放大、下一轮切图的两组对照中，以下为按下方向键到下一张适屏效果出现的中位时间。场景切换可以在画面就绪很久以前就完成。

| 系统 | beta.18 秒 | beta.20 秒 | beta.20 渲染器复用 |
| --- | ---: | ---: | ---: |
| Windows 软件 Vulkan | 3.245 | 22.268 | 0/2 |
| macOS 15 | 2.742 | 2.706 | 2/2 |
| macOS 26 | 2.827 | 3.427 | 2/2 |

`85050be` 删除整套固定等待与跨进程计时参数。Windows 用已有的缓存查询检查 Film 实际选择的适配器。若为软件 Vulkan 或设备名缺失，等待 Blender 完成当前合成再走常规队列。硬件保留提前提交。仅在这一次同步调度确实创建了本场景原生扫描时标记该作业，允许忙碌时预先请求可见区域。测试模拟硬件 Vulkan、Metal、llvmpipe、Microsoft Basic Render Driver、lavapipe、SwiftShader 和空设备名。

### beta.21 对照方法

[第三轮测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53076979432) 与 [beta.21 数据](benchmarks/1.5.1-beta.21-pipeline.csv)。候选安装包 `53c176cfadef55cc17f0260c2928364a1f6a8b4c1ad23f11a9a07917f79b15fd`，对照 beta.18 `6ee00c0203875a50adc3f67724339780f741b5a7b01f19dee2002b656dcce871`。两包的 182 个条目中仅版本清单及四个预览文件不同，内含的 49 个 Film 引擎文件全部相同。每轮都重新启动了测试机，各轮绝对时间不能直接相减。

- 使用 Blender 5.3.1 和原生六节点，顺序为 Raw Reader、Raw Developer、Retouch、Transform、Film Simulation、Auto Level。预览采用合成的 3600×2400 JPEG、Bayer DNG 测试图与 Fujifilm Eterna 250 Production 颗粒，Retouch 和 Transform 处于直通状态。导出另有启用人像处理的场景。使用公开测试图生成脚本，未将私人照片上传到 CI。
- 同一任务中运行两份安装包。下表按 beta.18 → beta.21 排列，JPEG 预览和切图各两组，顺序相反，取中位数。DNG 预览和每种冷导出各一组。时间包含虚拟机争用、缓存、编译及测试开销，样本量不足以估算稳定提升比例。Windows Server 2025 x64 使用 llvmpipe 软件 Vulkan，不能推断独立显卡表现。Mac 为 Apple Silicon Metal。
- 首次适屏与完整 Viewer 从选片开始。放大从操作开始，同时记录从选片至触发操作的时间。适屏的完整输出和放大后的整图都核对整幅浮点数据。`--serial-reader` 专项用于验证回退和竞态，单独记在 CSV 中，未计入下面的正常调度对照。

### beta.21 六节点结果

**首次预览。** 提交等待为 Reader 绑定结束至 Film 开始提交的毫秒数。提前提交次数取三个适屏与三个放大用例。完整预览以 Viewer 尺寸、签名和实际像素均通过为准。

| 平台 | 提前提交 | JPEG等待ms | JPEG适屏s | JPEG完整s | DNG等待ms | DNG完整s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0/6 | 2048.5 → 2121.8 | 18.685 → 18.956 | 61.389 → 65.643 | 1596.7 → 1645.9 | 39.269 → 39.869 |
| macOS 15 | 6/6 | 2045.7 → 12.8 | 5.710 → 4.993 | 14.806 → 12.110 | 777.9 → 47.1 | 9.088 → 10.753 |
| macOS 26 | 6/6 | 2464.0 → 14.5 | 6.502 → 4.924 | 17.567 → 10.616 | 1855.7 → 11.2 | 13.826 → 10.649 |

**读入后立即放大和平移。** 触发指从选片至请求放大，细节与接管均从操作开始计时，单位为秒。绘制回调和像素读取只能验证视口内容，未测显示器实际呈现时间。

| 平台 | JPEG触发 | JPEG细节 | JPEG接管 | DNG触发 | DNG细节 | DNG接管 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 21.478 → 20.011 | 41.208 → 35.586 | 56.119 → 50.433 | 20.230 → 20.491 | 35.216 → 33.550 | 48.621 → 47.943 |
| macOS 15 | 6.973 → 5.355 | 6.019 → 3.290 | 9.130 → 4.439 | 7.001 → 4.956 | 5.843 → 3.426 | 9.422 → 5.149 |
| macOS 26 | 7.811 → 7.499 | 5.973 → 5.184 | 9.168 → 6.745 | 4.714 → 4.703 | 4.485 → 4.437 | 6.509 → 5.289 |

**快速切图。** 同一 Reader 事件后操作更接近相同交互时点。Film 事件指首次观察到全幅扫描正在进行，两版的触发时点可能相差一次合成。按键至场景变化、下一张适屏效果完成均为秒，复用次数取前一种测试。即使场景已切换，旧合成仍可能推迟下一张效果。

| 平台 | Reader场景 | Reader适屏 | 复用次数 | Film场景 | Film适屏 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 0.173 → 0.158 | 3.313 → 3.131 | 2/2 → 2/2 | 0.249 → 0.378 | 1.868 → 1.874 |
| macOS 15 | 0.082 → 0.115 | 2.784 → 2.879 | 2/2 → 2/2 | 0.088 → 0.089 | 1.056 → 2.364 |
| macOS 26 | 0.081 → 0.090 | 2.876 → 3.739 | 2/2 → 2/2 | 0.105 → 0.137 | 1.083 → 3.662 |

提前请求为新版在合成期间发出区域请求的次数。区域先显示只计算从全幅扫描得到的区域，Windows 此处使用独立图块。心跳来自同一 Reader 事件后切图的两次完整测试，以毫秒计。最长间隔列取两次最大值的中位数。

| 平台 | 提前请求 | 区域先显示 | 心跳P95 | 最长间隔 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 0/3 | 0/3 → 0/3 | 32.6 → 31.3 | 473.7 → 532.5 |
| macOS 15 | 3/3 | 3/3 → 3/3 | 42.4 → 44.0 | 249.4 → 265.4 |
| macOS 26 | 3/3 | 3/3 → 3/3 | 40.5 → 52.9 | 336.1 → 307.4 |

**耗时分解。** 校验为对相同 4,000,012 字节分别使用参考实现及系统实现，各四次的中位数。接收包括读取及检查。其余列来自 JPEG 全幅适屏预览。Film 完成时刻从选片开始，仍需等待 Viewer。

| 平台 | 独立校验ms | 直方图接收ms | Film计算s | 绑定s | Film完成时刻s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 29.8555 → 2.2945 | 42.03 → 4.36 | 36.828 → 39.900 | 0.160 → 0.207 | 59.355 → 62.914 |
| macOS 15 | 34.4898 → 1.6522 | 44.05 → 5.70 | 2.754 → 3.547 | 0.074 → 0.095 | 12.004 → 10.691 |
| macOS 26 | 36.9591 → 1.8167 | 51.60 → 4.15 | 3.507 → 2.859 | 0.098 → 0.102 | 14.127 → 9.706 |

**从头渲染。** 使用 2304×1536，单位为秒。各列只测一对，首次初始化开销可能较大。

| 平台 | JPEG默认 | JPEG人像 | DNG默认 | DNG人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 21.392 → 20.874 | 22.661 → 22.501 | 20.657 → 20.730 | 22.431 → 22.367 |
| macOS 15 | 4.547 → 2.105 | 4.716 → 4.780 | 2.252 → 2.643 | 4.596 → 4.627 |
| macOS 26 | 4.454 → 1.853 | 6.023 → 5.827 | 2.840 → 2.897 | 4.213 → 4.256 |

三个系统各 87 个 Blender 进程，合计 261 个，包含基线。退出码和 Python 上下文警告均为 0。18 对正常时序的全幅 Film 与 Viewer 浮点摘要分别一致。新版 9 次放大交接最大焦点偏移 0.0000 像素。12 对六节点冷导出通过同平台像素校验。复用与重新渲染对比使用解码后的 EXR 浮点 RGBA，另验证调整 Auto Level 后可复用 Film 和改变曝光后拒绝旧 Film。

### 结论与未解决项

- 两版 Mac 均提前提交了 6 次原尺寸扫描。macOS 26 的 JPEG 首次全分辨率预览中位数减少 6.95 秒，macOS 15 减少 2.70 秒。部分收益来自适屏阶段耗时波动。macOS 15 的 DNG 首次完整预览单次慢 1.67 秒。两版 Mac 的 DNG 放大整图接管均更早。
- 三个平台在 12 次提前切图中都保留了工作进程。Windows 软件 Vulkan 不再出现 beta.20 的四次冷启动。但首次 JPEG 整图仍慢 4.25 秒，Film 计算本身在这两组样本中慢 3.07 秒。测试机间的计算速度变化很大。这里没有 Windows 硬件 Vulkan 的实际成绩。
- 同一 Reader 时点切图，macOS 26 的场景切换中位数只需 90 毫秒，按键至下一张适屏效果仍增加 0.86 秒。其中到下一次 Film 提交的两次等待为 2.628 和 2.576 秒，基线为 1.654 和 2.308 秒。保留工作进程只能避免重启。下一步应核对是否可让全尺寸 Film 直接预读已解码的文件，等结果齐备再同时绑定 Reader 和 Film，以免切图等待中间合成。不能跳过忙碌检查或跨作业持有 Blender 对象。
- 目前仍有数秒级首帧等待和较长的心跳间隔。保留为测试版本，尚无依据把结论推广到所有显卡、2400 万像素以上原片或实际工作站的连续操作。

## 2027-01-01 · 1.5.1-beta.22 · 让六节点适屏预览持续响应

### 问题与决定

beta.21 的 Mac 加快了 Film 提交，但在切图时可能要等前一张照片合成完才能开始下一张。原尺寸 Reader 和适屏 Film 对应不同的处理阶段，先把两者合成一次对最终成片没有帮助。目标是保留已经稳定的适屏图，等原尺寸扫描通过检查再一起更新。无需新增选片模式、质量选项或刷新操作。

- `ebcdd69` 修改 [adaptive_preview.py](../blender_raw/adaptive_preview.py)、[film_preview.py](../blender_raw/film_preview.py) 和 [viewport_tile.py](../blender_raw/viewport_tile.py)。只在同一份新解码可直接用于六节点时推迟绑定，沿用现有设备进程、原尺寸扫描、局部请求和结果校验。限制在单窗口、标准显示、200 万至 1200 万像素并有足够余量的照片。Windows 软件 Vulkan 走原有调度。完整准入条件和重现方式见[开发交接](development.md)。
- 等待时可以放大、平移和切换。选片序号使离开后立刻返回的任务失效。重新检查显示、曝光、源文件、代理、解码和胶片配方。工作进程完成时若手势未结束，先保留结果。更换胶卷时尽量跳过过期设备调用或输出，避免关闭已初始化的渲染器。切换照片和导出仍优先。若绑定时发现原片已经换掉，重新排入解码。
- 保持 Film Simulation 的原生库、着色器、预设、Production 颗粒、色彩变换和导出算法不变。此项改动避免一次不必要的视口合成，没有实现 Blender 与独立工作进程之间的 GPU 纹理共享。

### 验证方法

- 本地 Blender 5.3.0 在隔离配置中使用 Linux 适配和软件 Vulkan 调试。DNG 放大能在整个 Viewer 就绪前显示原尺寸区域，随后正确接管。额外用 [film_switch.py](../tests/film_switch.py) 模拟手势、过时作业、导出、错误尺寸、文件错误和进程退出。此补充测试在本地运行，未计入三平台表。
- [三平台任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53080393024) 与 [macOS 15 补跑](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53082077685)在独立配置中安装同一份 beta.22，SHA-256 为 `be294f0c542e5c9c2e52bab19f99692b4c235e0a278377557b4c95184cb81ce2`。beta.21 为 `53c176cfadef55cc17f0260c2928364a1f6a8b4c1ad23f11a9a07917f79b15fd`。Blender 5.3.1，Mac 使用 Apple Silicon Metal，Windows Server 2025 使用 llvmpipe 软件 Vulkan。
- macOS 15 的视口和间隔任务首次排队约 15 分钟后被取消，未启动 Blender。仅补跑这两项，原任务中通过的导出和其他测试保留。
- [逐进程记录](benchmarks/1.5.1-beta.22-pipeline.csv) 和 [验收代码](../tests/six_node_records.py)。以下为 beta.21 → beta.22。预览用 3600×2400 测试图，六节点含 Fujifilm Eterna 250 和 Production 颗粒。JPEG 交换顺序测两对取中位数，合成 Bayer DNG 测一对。时长受设备负载、冷启动、缓存和测试读回影响。不同平台之间不做速度排序。

### beta.22 六节点结果

**首次预览。** 合并次数取三个适屏与三个放大用例。提交时间以本次细化开始为起点，计至调用 Film。完整预览从选片计至 Viewer 画面就绪。

| 平台 | 合并次数 | JPEG提交ms | JPEG适屏s | JPEG完整s | DNG提交ms | DNG完整s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0/6 | 2437.2 → 2417.4 | 11.560 → 11.452 | 39.740 → 39.903 | 1442.4 → 1357.2 | 38.270 → 34.752 |
| macOS 15 | 6/6 | 151.2 → 7.3 | 5.588 → 5.172 | 13.389 → 11.202 | 138.4 → 22.4 | 9.970 → 8.730 |
| macOS 26 | 6/6 | 245.4 → 8.2 | 5.944 → 5.231 | 14.758 → 12.155 | 163.0 → 6.6 | 12.651 → 11.519 |

**读入后立即放大和平移。** 触发为选片后第一次观察到原尺寸细化的时间，常规路径已绑定 Reader，推迟绑定时仍显示适屏图。局部细节与整图接管均从放大操作开始计时，单位为秒。用绘制回调和像素读取检测视口内容。

| 平台 | JPEG触发 | JPEG细节 | JPEG接管 | DNG触发 | DNG细节 | DNG接管 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 12.028 → 12.213 | 21.015 → 21.201 | 30.577 → 30.678 | 12.106 → 12.283 | 21.011 → 21.147 | 30.405 → 30.351 |
| macOS 15 | 7.479 → 5.076 | 5.805 → 1.722 | 7.497 → 4.772 | 3.857 → 3.576 | 2.500 → 1.356 | 3.691 → 3.564 |
| macOS 26 | 8.075 → 7.125 | 6.198 → 2.667 | 8.246 → 6.175 | 4.256 → 5.346 | 3.398 → 2.024 | 4.376 → 5.559 |

**快速切图。** 第一组在细化触发时放大、平移，下一轮按向下键。场景、下一张 Film 提交、下一张适屏效果都从按键计时，单位为秒。复用指保留已初始化的渲染器。第二组从检测到原尺寸 Film 运行时开始相同操作。

| 平台 | 场景 | 提交 | 适屏 | 复用次数 | 第二组场景 | 第二组适屏 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0.174 → 0.138 | 1.735 → 1.820 | 3.040 → 3.132 | 2/2 → 2/2 | 0.385 → 0.248 | 1.431 → 1.680 |
| macOS 15 | 0.083 → 0.079 | 1.471 → 0.620 | 2.032 → 1.119 | 2/2 → 2/2 | 0.096 → 0.080 | 2.156 → 1.341 |
| macOS 26 | 0.088 → 0.083 | 1.573 → 0.724 | 2.236 → 1.325 | 2/2 → 2/2 | 0.092 → 0.080 | 2.850 → 1.951 |

**交互与合成。** 中间合成列统计从细化返回至 Film 完成间采样发现合成或渲染忙的用例数。采样可能漏掉极短任务。区域先显示只统计由全图扫描提供的区域。Windows 使用独立图块。心跳 P95 和最长间隔为第一组切图每次完整测试的测量值取中位数，单位为毫秒。

| 平台 | 中间合成 | 区域先显示 | 心跳P95 | 最长间隔 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 6/6 → 6/6 | 0/3 → 0/3 | 39.9 → 42.1 | 502.0 → 495.6 |
| macOS 15 | 6/6 → 0/6 | 3/3 → 3/3 | 38.8 → 35.5 | 163.0 → 143.0 |
| macOS 26 | 6/6 → 0/6 | 3/3 → 3/3 | 41.2 → 36.4 | 246.5 → 161.9 |

**原尺寸 JPEG 的交付。** 首列是同一安装包上参考实现和系统实现的独立校验耗时，其余列继续比较两版。绑定只计 Film 结果本身，完成是从选片到 Film 交付的时间，尚需等待 Viewer。心跳测量包含测试的读回开销。

| 平台 | 参考与系统校验ms | 直方图接收ms | Film计算s | 绑定s | Film完成s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 40.6613 → 2.5983 | 5.60 → 5.70 | 21.418 → 21.431 | 0.159 → 0.159 | 37.090 → 37.090 |
| macOS 15 | 38.5814 → 1.849 | 4.88 → 4.14 | 3.963 → 1.827 | 0.082 → 0.049 | 11.891 → 8.270 |
| macOS 26 | 45.4719 → 2.0679 | 5.57 → 5.02 | 3.843 → 2.101 | 0.183 → 0.092 | 13.093 → 8.691 |

| 平台 | 适屏P95毫秒 | 适屏最长毫秒 | 放大P95毫秒 | 放大最长毫秒 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 37.2 → 37.6 | 503.0 → 530.0 | 42.5 → 42.0 | 2920.6 → 2922.1 |
| macOS 15 | 57.5 → 38.4 | 346.0 → 1159.2 | 74.9 → 42.7 | 3985.4 → 4414.4 |
| macOS 26 | 58.0 → 35.8 | 540.7 → 1289.8 | 71.2 → 43.3 | 3411.3 → 3491.7 |

**从头渲染。** 使用 2304×1536，单位为秒。各列只测一对，首次初始化开销可能较大。

| 平台 | JPEG默认 | JPEG人像 | DNG默认 | DNG人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 12.938 → 12.914 | 15.076 → 14.659 | 12.686 → 12.712 | 14.559 → 14.645 |
| macOS 15 | 4.690 → 1.946 | 4.569 → 3.687 | 1.489 → 1.895 | 3.079 → 3.596 |
| macOS 26 | 5.119 → 1.774 | 4.408 → 4.206 | 1.891 → 2.384 | 4.271 → 3.457 |

三个系统各 88 个 Blender 进程，合计 264 个，包含基线。退出码和 Python 上下文警告均为 0。18 对正常时序的全幅 Film 与 Viewer 浮点摘要分别一致。新版 9 次放大交接最大焦点偏移 0.0000 像素。12 对六节点冷导出通过同平台像素校验。复用与重新渲染对比使用解码后的 EXR 浮点 RGBA，另验证调整 Auto Level 后可复用 Film 和改变曝光后拒绝旧 Film。

### 将交付停顿与测试读回分开

常规测试中，首次交付的最长定时器间隔变大。为判断这些间隔是否真实，在[独立任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53081839142)分别运行 Windows 与 macOS 26 各八组 JPEG 跟踪，另在[两版 macOS](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53082347189)各跑四组直到计时停止才读取和校验像素的实验。使用同一对安装包。[24 条跟踪记录](benchmarks/1.5.1-beta.22-gaps.csv)与主表分开。每两条在相同任务内配对，Film 和 Viewer 分别按 float32 全图摘要比对。

- 在带像素校验的 1:1 测试里，macOS 26 新版两条最长间隔为 2.60 和 2.95 秒，其中整图摘要占 2.54 和 2.77 秒。Windows 新版两条约 1.55 秒，摘要均占约 1.49 秒。剔除所有包含取样或摘要的区间，也会一起剔除其中真实的绘制成本。不能把差值当作流畅度收益。
- Windows 软件 Vulkan 的新版适屏跟踪仍出现 415 和 772 毫秒的长间隔。后一条包含约 447 毫秒的 Film 任务处理，其中绑定结果约 195 毫秒。此平台沿用了原调度，不能据此推断硬件 Vulkan 的表现。
- Mac 的无读取对照按旧、新、新、旧顺序。下表是每次完整测试的心跳 P95 和最长间隔分别取两次中位数，单位毫秒。计时内保持正常插件绘制和缓存，测试不读取像素。停止计时后检查中心取样、Film 和 Viewer 浮点摘要。就绪时间与主表实际像素出现时间口径不同。

| 平台 | P95 | 最长间隔 | 新版两次读取视口状态 | 新版两次恢复构图 |
| --- | ---: | ---: | ---: | ---: |
| macOS 15 | 67.7 → 44.3 | 391.2 → 439.5 | 177.87 / 178.52 | 0.45 / 0.62 |
| macOS 26 | 40.6 → 30.4 | 175.1 → 448.7 | 189.02 / 189.27 | 0.17 / 0.27 |

四次新版最长间隔都发生在首次原尺寸 Viewer 完成时。计时显示 [preview_view.capture_views](../blender_raw/preview_view.py) 读取视口状态占其中一部分。此时包括对 Viewer 数据、尺寸和编辑区状态的访问。尚未确定具体哪个 Blender 属性或内部同步造成等待。表中函数时间嵌套在定时器间隔里，不能累加。macOS 26 新版两次 Film 结果绑定所在的完整间隔为 97 和 127 毫秒。简单地拆开 Reader 与 Film 加载未必能减小更晚发生的视口等待。

### 另做的本地加载实验

在临时 Linux 配置中放行相同的提前提交条件，用 `--six-stages --trace-gaps` 记录定时器。诊断用软件 Vulkan，仅用来查找界面长间隔的来源。以下每组只测一次。最长间隔排除了包含测试像素读取或摘要计算的回调。

| 3600×2400 JPEG | 发现忙的采样 | 最长间隔 ms | Film 计算 s | 完整 Viewer s |
| --- | ---: | ---: | ---: | ---: |
| beta.21 | 208/2423 | 598 | 50.58 | 64.01 |
| beta.22 | 0/2383 | 861 | 47.85 | 60.98 |
| 收到完整结果后分两轮载入 | 0/2402 | 784 | 49.04 | 64.06 |
| 在写入期间载入 Reader | 0/2544 | 366 | 53.16 | 67.30 |

两项实验仅修改隔离环境的临时副本，未进入安装包。第一项在 `done.json` 出现时先用 `catalog._cached_image` 预读原尺寸 Reader，下轮再绑定。第二项在 `native-finished` 出现、`done.json` 还未出现时执行预读。四次 JPEG 的 Film 与 Viewer 浮点摘要分别一致。第二项的两个主要间隔分别为 366 和 359 毫秒，但 Film 本身多用了 5.31 秒，单次测量不能证明整体提速。DNG 放大实验中两种拆分的最长间隔分别为 411 和 437 毫秒，交接偏移均为零。写入期间的读取可能先于局部区域绘制，仍可能推迟首块细节。优先评估适屏空闲时的按需加载，并保留交互优先和文件身份校验。

### 本轮结论与余项

- 两版 Mac 的六组样本均只提交一次原尺寸 Film，等待期间没有采到中间合成。macOS 26 从提前切图到下一张适屏的中位数缩短 0.91 秒，其中下一张 Film 请求提前约 0.85 秒。macOS 15 也缩短约 0.91 秒。两台 Mac 的首次 JPEG 预览和 1:1 细节出现均有改善。Film 本身耗时也在波动，不能将全部收益归因于调度。
- macOS 26 的 DNG 放大先看到细节，但整图接管单次慢 1.18 秒。两版 Mac 的自动细化在交接时有更长的单次停顿。优先查清 Viewer 首次访问的等待来源，尤其是 `preview_view._viewers` 和 `_snapshot` 访问图像数据与尺寸的时点。优化时仍需保留用户在后台渲染期间做的最新平移、缩放与撤销。
- Windows 软件 Vulkan 的 JPEG 完整预览、放大和切图没有明显改善。两组 JPEG 全图扫描本身平均约 21.4 秒。软件渲染下更换 Portra 400 的临时反馈和完成分别是 17.68、29.13 秒。Mac 更换胶卷复用了原设备进程，macOS 15 和 26 分别在 3.73、4.46 秒完成。没有 Windows 独立显卡实测数据。
- 本次没有修改 1200 万像素以上照片的自动调度，也未用 2400 万像素以上实拍原片验证提速。保留为测试版本。尚未发布正式版。

## 2027-01-01 · 1.5.1-beta.23 · 减少 Viewer 尺寸查询造成的整帧回读

### 为什么查看尺寸也可能让界面停顿

beta.22 的被动测试中，Mac 从适屏切到完整预览时，`capture_views` 最长一次约 178–189 毫秒。即使测试本身没有读取像素也会出现。Blender 5.3.1 的 `Image.size` 可以要求取得 CPU 缓冲，GPU 合成后首次访问可能需要同步纹理。实际缩放比例和 View2D 坐标已经包含两轴的尺寸信息。相关 Blender 源码、回退条件和复测命令见[开发交接](development.md#检查-viewer-尺寸时避免整图回读151-beta23)。

- `c5eea83` 在 [preview_view.py](../blender_raw/preview_view.py) 统一检查当前 Viewer。仅在几何结果与两轴场景尺寸吻合时省去一次原生取图。适屏、焦点恢复、缩略图复用、局部纹理绘制和标题栏都走同一检查。[背景绘制](../blender_raw/viewer_background.py) 直接使用已绘制的合成 Viewer 边界。遇到新旧画幅不同、未加载、极端缩放、低分辨率或非标准视图，保留实际图像尺寸检查。
- `e6f862d` 修正一个只在重绘顺序交错时出现的问题。把编辑区从 539 增到 540 像素，同时让缓冲从场景宽度变成 540。旧 View2D 遮罩和新窗口宽度的比例恰好抵消了差异。标题栏先读到 539，主区域重绘后才变为 540。检查窗口内外半像素处的裁剪状态后，两次都是 540。首个候选构建的测试已取消，没有混入下列结果。
- [尺寸单测](../tests/viewer_resolution.py) 覆盖四个方向的单像素偏差、缩放设置和实际绘制不同步等情况。[双视口测试](../tests/preview_view_ui.py) 覆盖多个独立编辑器和缓冲在重绘前改变的情况。另在 Linux Blender 5.3.0 虚拟显示器的默认布局上用 `--resize-header` 复现并回归标题栏问题。五张测试图固定焦点切换时最大偏移 0.003 像素。
- 本次没有改变胶片原生库、着色器、颗粒、输出色彩或导出计算。照片、效果、编辑器、Viewer 和解码键的身份校验仍然生效。需要像素的直方图、局部图块、缩略图和导出仍可读回数据。本次没有建立跨 Blender 进程的共享 GPU 纹理。

### 安装版对比方法

[三平台运行记录](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53084395201)使用同一个安装包。候选版 SHA-256 为 `e63b8898447d24a7c5858a1b13b111e44f60d857e50393a220666cc68428a5b1`，对照版 beta.22 为 `be294f0c542e5c9c2e52bab19f99692b4c235e0a278377557b4c95184cb81ce2`。[逐项数据](benchmarks/1.5.1-beta.23-pipeline.csv)由 [six_node_records.py](../tests/six_node_records.py) 校验。

Blender 5.3.1 用不同配置分别安装两版，每对在同一任务中运行。Windows Server 2025 x64 使用 Mesa llvmpipe 软件 Vulkan，Apple Silicon macOS 15.8.3 和 26.7.3 使用 Metal。六节点依次为 Raw Reader、Raw Developer、Retouch、Transform、Film Simulation 和 Auto Level。预览用合成的 3600×2400 JPEG 或 Bayer DNG，使用 Fujifilm Eterna 250 和 Production 颗粒。默认预览不触发人像美肤，冷导出另测带人像蒙版的工作流。

以下箭头从 beta.22 指向 beta.23。常规 JPEG 适屏、放大与切图各取两对顺序相反的中位数，DNG 每项一对。心跳为 Blender 定时器两次运行的间隔，能反映主线程长时间未返回事件循环的情况，但不能直接推算帧率或鼠标输入延迟。

### beta.23 六节点结果

**探针不读取像素时的绘制与响应。** 在同一任务中按旧、新、新、旧顺序连续启动四个独立进程。下表为每版两次的中位数。绘制时间从选片到观测就绪前一次匹配当前图像与构图的 POST_PIXEL 回调。最慢查询只统计适屏稳定后等待原尺寸的阶段。两版使用相同的被动探针。停止心跳后再验证实际画面。

| 平台 | 适屏绘制s | 全图绘制s | 最慢视口查询ms | 心跳P95毫秒 | 最长间隔ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 20.024 → 20.456 | 62.899 → 63.281 | 0.17 → 0.22 | 38.3 → 37.7 | 673.5 → 684.6 |
| macOS 15 | 4.636 → 4.806 | 9.199 → 9.336 | 90.64 → 0.84 | 29.9 → 30.5 | 275.6 → 208.3 |
| macOS 26 | 4.321 → 4.397 | 9.011 → 9.018 | 82.63 → 0.46 | 32.7 → 28.0 | 245.8 → 186.6 |

**首次预览。** 合并次数指新版三个适屏与三个放大用例中，将 Reader 和 Film 一起交付的次数。提交时间以本次细化开始为起点，计至调用 Film。完整预览从选片计至 Viewer 画面就绪。

| 平台 | 合并次数 | JPEG提交ms | JPEG适屏s | JPEG完整s | DNG提交ms | DNG完整s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0/6 | 2363.2 → 2417.1 | 10.916 → 11.120 | 38.624 → 39.700 | 2174.4 → 2057.3 | 61.698 → 61.746 |
| macOS 15 | 6/6 | 18.6 → 12.3 | 5.652 → 5.765 | 12.488 → 12.064 | 13.2 → 5.5 | 9.841 → 8.980 |
| macOS 26 | 6/6 | 11.0 → 20.5 | 6.549 → 5.200 | 15.102 → 11.386 | 11.7 → 13.8 | 12.955 → 7.305 |

**读入后立即放大和平移。** 触发为选片后第一次观察到原尺寸细化的时间。两版在 Mac 上仍显示适屏图，在 Windows 软件 Vulkan 上已绑定 Reader。局部细节与整图接管均从放大操作开始计时，单位为秒。用绘制回调和像素读取检测视口内容。

| 平台 | JPEG触发 | JPEG细节 | JPEG接管 | DNG触发 | DNG细节 | DNG接管 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 16.187 → 13.023 | 22.705 → 21.565 | 31.924 → 31.706 | 11.541 → 11.625 | 20.235 → 20.344 | 29.429 → 29.757 |
| macOS 15 | 6.209 → 5.764 | 2.723 → 2.098 | 5.886 → 4.809 | 4.557 → 4.503 | 1.541 → 1.713 | 3.979 → 4.305 |
| macOS 26 | 8.893 → 6.734 | 4.216 → 2.676 | 8.489 → 6.268 | 5.832 → 7.103 | 2.284 → 3.413 | 5.247 → 6.913 |

**快速切图。** 第一组在细化触发时放大、平移，下一轮按向下键。场景、下一张 Film 提交、下一张适屏效果都从按键计时，单位为秒。复用指保留已初始化的渲染器。第二组从检测到原尺寸 Film 运行时开始相同操作。

| 平台 | 场景 | 提交 | 适屏 | 复用次数 | 第二组场景 | 第二组适屏 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0.123 → 0.167 | 1.667 → 1.715 | 3.276 → 2.974 | 2/2 → 2/2 | 0.535 → 0.469 | 1.320 → 1.355 |
| macOS 15 | 0.080 → 0.080 | 0.786 → 0.797 | 1.381 → 1.389 | 2/2 → 2/2 | 0.080 → 0.080 | 1.206 → 1.071 |
| macOS 26 | 0.080 → 0.080 | 0.707 → 0.750 | 1.285 → 1.329 | 2/2 → 2/2 | 0.084 → 0.080 | 1.129 → 1.063 |

**交互与合成。** 中间合成列统计从细化返回至 Film 完成间采样发现合成或渲染忙的用例数。采样可能漏掉极短任务。区域先显示只统计由全图扫描提供的区域。Windows 软件 Vulkan 可能另行调度图块。心跳 P95 和最长间隔为第一组切图每次完整测试的测量值取中位数，单位为毫秒。

| 平台 | 中间合成 | 区域先显示 | 心跳P95 | 最长间隔 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 6/6 → 6/6 | 0/3 → 0/3 | 41.5 → 41.0 | 639.7 → 518.1 |
| macOS 15 | 0/6 → 0/6 | 3/3 → 3/3 | 42.0 → 38.6 | 209.1 → 198.1 |
| macOS 26 | 0/6 → 0/6 | 3/3 → 3/3 | 35.8 → 44.9 | 160.1 → 186.8 |

**原尺寸 JPEG 的交付。** 第一列单独比较同一安装版的参考校验和系统校验耗时，不参与版本对比。绑定只计 Film 结果本身，完成是从选片到 Film 交付的时间，尚需等待 Viewer。心跳测量包含测试的读回开销。

| 平台 | 参考校验 → 系统校验 ms | 直方图接收ms | Film计算s | 绑定s | Film完成s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 19.7572 → 1.8269 | 5.64 → 5.62 | 21.102 → 21.128 | 0.153 → 0.162 | 35.872 → 36.857 |
| macOS 15 | 40.1293 → 1.9274 | 4.10 → 3.88 | 2.472 → 2.106 | 0.068 → 0.066 | 9.409 → 9.460 |
| macOS 26 | 40.4074 → 1.9745 | 5.96 → 3.89 | 2.984 → 1.854 | 0.074 → 0.071 | 10.954 → 8.336 |

| 平台 | 适屏P95毫秒 | 适屏最长毫秒 | 放大P95毫秒 | 放大最长毫秒 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 38.0 → 37.2 | 566.7 → 566.6 | 44.5 → 42.2 | 2914.1 → 3112.2 |
| macOS 15 | 41.8 → 37.5 | 1049.2 → 529.6 | 49.6 → 49.4 | 3957.0 → 3976.9 |
| macOS 26 | 47.5 → 35.0 | 1445.5 → 1117.2 | 55.6 → 50.5 | 3984.9 → 4184.1 |

**从头渲染。** 使用 2304×1536，单位为秒。各列只测一对，首次初始化开销可能较大。

| 平台 | JPEG默认 | JPEG人像 | DNG默认 | DNG人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 12.884 → 12.869 | 14.784 → 14.342 | 12.423 → 12.339 | 14.198 → 14.211 |
| macOS 15 | 5.071 → 2.245 | 3.862 → 3.592 | 2.628 → 2.205 | 5.801 → 4.735 |
| macOS 26 | 5.897 → 2.147 | 4.711 → 4.362 | 2.165 → 2.416 | 4.076 → 4.509 |

三个系统各 94 个 Blender 进程，合计 282 个，包含基线。退出码和 Python 上下文警告均为 0。18 对正常时序的全幅 Film 与 Viewer 浮点摘要分别一致。另有 6 对被动跟踪在计时后读取，Film 与 Viewer 全幅浮点摘要各自一致。新版 9 次放大交接最大焦点偏移 0.0000 像素。12 对六节点冷导出通过同平台像素校验。复用与重新渲染对比使用解码后的 EXR 浮点 RGBA，另验证调整 Auto Level 后可复用 Film 和改变曝光后拒绝旧 Film。

### 提前载入 Reader 的独立试验

[macOS 26 试验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53085092781)使用相同的 beta.23 安装包和生成图。第一次轮询观察到 Film 写出 `native-claim` 后，等待至少 0.75 秒。这个时点不等同于 GPU 开始工作的时间。仅当同一张照片仍处于原来的适屏位置、没有交互且原生任务未完成时，[测试脚本](../tests/fit_reader_probe.py)在主线程提前载入原尺寸 Reader 的浮点 EXR。预读后让出本次轮询，两组都由原有流程重验和绑定后再显示。未修改文件格式或渲染设置。首次运行测试脚本拒绝了 DNG 与被动计时的参数组合，放行该组合后从头重跑八次。

[八次记录](benchmarks/1.5.1-beta.23-idle.csv)单独归档。每种输入按正常、预读、预读、正常各测一次，两次取中位数。交付间隔取本轮细化中包含 Film 绑定的最长心跳间隔。Reader 的两列只统计加载函数，完整绘制还包含解码、Film 计算和合成时间。

| 输入 | 预读用时 ms | 交付时 Reader 加载 ms | 交付间隔 ms | 全程最长间隔 ms | 心跳 P95 ms | 完整绘制 s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| JPEG | 0 → 176.12 | 44.77 → 0.21 | 235.28 → 128.00 | 304.10 → 247.44 | 37.00 → 34.75 | 15.82 → 11.07 |
| DNG | 0 → 212.22 | 44.23 → 0.22 | 175.40 → 152.65 | 363.88 → 311.10 | 37.15 → 39.50 | 12.05 → 12.27 |

两组各自的全幅 Film 和 Viewer 浮点摘要均一致。提前载入缩短了最后交付时的停顿，但单次预读本身占用主线程 114–310 毫秒。JPEG 的首屏在预读开始前已存在很大差异，Film 计算中位数也从 3.21 秒变成 2.10 秒。DNG 的 Film 计算中位数从 2.05 秒变成 2.66 秒。不能把总耗时变化归因于这次预读。考虑到用户可能随时放大或切图，本次仅保留测量脚本。

Linux 的开发配置允许软件 Vulkan 走相同的提前提交条件。普通版 JPEG 的最长间隔 559 毫秒中，载入缓存图像的回调合计约 402 毫秒。预读时最长间隔为 430 毫秒，但在扫描期间多了一个 287 毫秒间隔。两次 Film 和 Viewer 全幅摘要一致。DNG 渲染中放大、平移、切图也通过，交接漂移为零。Linux 是诊断环境，未计入安装版验收。

### 放大和回看时的变慢复测

主对照中，macOS 26 的 DNG 放大和缓存回看均变慢。在[另一个任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53086251909)使用完全相同的两个安装包、相同脚本，按新、旧、旧、新分别启动独立进程。DNG 用 `--reader-zoom --raw-dng`，回看 JPEG 用 `--learn-scan --serial-reader --trace-gaps --trace-passive`。第二项是固定 Reader 顺序的回归测试。第一次绘制指缓存纹理画完的回调，后续完整画面按就绪时点计。以下复测与原始记录分开统计，[八条复测数据](benchmarks/1.5.1-beta.23-retest.csv)各两对，单位为秒。

| 系统与轮次 | DNG 放大后出现细节 | DNG 整图接管 | 回看首次缓存绘制 | 回看全图就绪 |
| --- | ---: | ---: | ---: | ---: |
| macOS 26 主对照 | 2.284 → 3.413 | 5.247 → 6.913 | 0.234 → 0.647 | 4.510 → 5.325 |
| macOS 26 复测 | 1.590 → 2.854 | 4.150 → 5.620 | 0.186 → 0.244 | 3.943 → 4.361 |
| macOS 15 主对照 | 1.541 → 1.713 | 3.979 → 4.305 | 0.105 → 0.400 | 2.878 → 3.622 |

- macOS 26 的三对 DNG 中局部细节都晚到。复测中完整 Film 计算中位数也从 1.224 增至 2.306 秒。这个计时包含设备负载差异，不能仅凭同时变化就把原因归给尺寸检查。四对回看全部命中 Reader、Film 和适屏缓存，复测中新版未调用 `_read_small`，复用缩略图各用 4.12、7.37 毫秒。需要继续分开检查按键、窗口重绘、纹理上传与合成等待。
- 两对复测的 DNG 均先显示局部区域，交接无可测偏移。四对复测的 Film 和 Viewer 全帧浮点数据在两版间分别一致。连同加载实验，主任务外另外归档了 16 条进程记录。三个归档合计 298 条，无 Python 上下文警告。

### 结论与未解决的问题

- 在被动适屏对照中，Mac 单次最慢的视口查询从数十毫秒缩短至约一毫秒以内，最长心跳间隔的中位数都减少约 24%。新版两台 Mac 的四次测试在首次自动细化时均未回退读取原尺寸。计时内仍有耗时较长的缓存加载。macOS 26 两次最长间隔分别为 196、177 毫秒，其中加载图像约 121、137 毫秒。macOS 15 的一次峰值出现在适屏阶段。不要把相互嵌套的耗时相加。
- 常规 JPEG 放大在三平台更快。主对照 macOS 26 的缩短伴随 Film 耗时下降。两台 Mac 的被动适屏整图绘制仍约 9 秒，Windows 软件 Vulkan 约 63 秒。Windows 上的视口查询原本就很快，未见整体提速。主对照与被动对照使用不同任务与虚拟机，不宜跨组比较绝对秒数。
- 已验证的改进集中于减少合成后尺寸查询的阻塞。仍然存在 DNG 放大、回看、首次完整预览的等待。后续先检测 `compositor.check_viewer_pixels` 在切图后延迟检查的回读，排查焦点缓存命中之前的 `viewer.size`，再做相同负载下的软件与硬件对照。保留必要的图像有效性判断和真实像素校验。本轮没有 Windows 物理独显、2400 万像素以上实拍 RAW 或 Capture One 同机数据。保留为开发测试版，未发布正式版。

## 2027-01-01 · 1.5.1-beta.24 · 让 Film 局部画面和缓存回看先显示

### 出发点与实现

beta.23 在 Mac 上减少了读 Viewer 尺寸的开销，但 macOS 26 的 DNG 放大和两台 Mac 的适屏回看都出现退步。上轮记录里，DNG 的主要等待来自原生全图计算，复制一个小区域只需约 6–20 毫秒。切回已完成照片时，位置检查只有毫秒量级，首绘前原生合成却可能已经开始。分别处理两个可以独立验证的等待点。

- `2eb7dc0` 在 [Film 输出校验](../blender_raw/film_backend.py) 中同时测量不透明交互式扫描的完整 RGB 范围，验证成功就能给 [区域通道](../blender_raw/film_session.py) 发布实际裁切。原实现要等直方图采样、摘要和文件写入。现在 [直方图](../blender_raw/film_scope.py) 直接寻址自下而上的样本，避免再次对整帧分块求极值。全幅仍按原精度输出，原生 Film、配方、色彩和颗粒算法均未改变。Auto Level 仍使用全部像素的黑白点，即使极值在窗口外或正好不在采样位置。
- [切图操作](../blender_raw/operators.py) 只在已有合适缓存时向 [合成器](../blender_raw/compositor.py) 提示延后主动刷新。单窗口、未固定焦点、无其他渲染且画幅超过 400 万至多 1200 万像素时，[回看缓存](../blender_raw/focus_cache.py) 重新验证源文件、Reader、节点和显示状态。[视口交接](../blender_raw/edited_preview.py) 给有效缓存一次绘制机会，首次画出后主动请求合成。没有绘制时等待预算为 100 毫秒。若 Blender 自行完成合成，则跳过这次主动请求。对 Blender 已经启动的工作不做强制抢占。
- 在评审中发现，历史条目存在但校验不通过时，首版仍会推迟到下一次定时器。在同一次切图操作中加入立即恢复，并排除正在拖动的窗口。画廊鼠标松开时会先选片再退出自己的模态操作，保留这个入口。等待中取消覆盖、导出抢占、旧屏幕销毁和原生合成先完成都有 [交接回归测试](../tests/focus_handoff.py)。开发时的测试还捕获了首版计时分支缩进错误，打包前已修复。
- [视图快照](../blender_raw/preview_view.py) 只查一次尺寸。无需采样时不读 Viewer，延迟空图检查与固定焦点沿用 beta.23 的尺寸保护。保留需要核对真实像素的场景。
- [视口计时](../tests/adaptive_preview_ui.py) 在两版都记录切图到验证、定位、绘制及原生接管的时间，用于区分插件检查、等待重绘和纹理提交。绘制回调没有读取文件，也没有改动照片的色彩空间。

### 校验和直方图的独立实验

Linux x86_64，Python 3.13.13，NumPy 2.3.4，[复测脚本](../tests/film_scope_benchmark.py)。每种合成浮点输入先预热一对，再按旧新、新旧、新旧、旧新取四次中位数。时间从收到原生输出开始，单位为毫秒。旧版的区域必须等直方图写出。表中不含 GPU、区域复制、EXR 或显示。

| 输入 | 旧版就绪 | 新版极值就绪 | 新版完成直方图 |
| --- | ---: | ---: | ---: |
| 3600×2400 SDR | 116.32 | 66.16 | 87.06 |
| 3600×2400 HDR | 89.61 | 36.59 | 57.97 |
| 7008×4672 SDR | 499.81 | 241.24 | 266.42 |
| 7008×4672 HDR | 331.98 | 142.59 | 176.62 |

各轮均检查黑白点、直方图全部字节和摘要。另一次随机交叉验证覆盖 12 种尺寸和 11 种像素或布局组合，132 组均匹配，86 组走新路径。9 组非有限值均拒收。[区域测试](../tests/film_region.py) 还检查先有正确的裁切再写直方图、完整 EXR 浮点逐字节一致，以及真实 Film 工作进程中的 Auto。Linux Blender 5.3.0 开发副本启用本地原生库和软件图形后端，仅用于功能交叉检查。

### 三平台验收设置

- 用 Blender 5.3.0 构建一份安装包，SHA-256 为 `c117df2d5f307f95ace89db78eabce05490615b89a58bec5c6682fc863fd06af`。与 beta.23 的原包 `e63b8898447d24a7c5858a1b13b111e44f60d857e50393a220666cc68428a5b1` 同机比较。测试分支仅重建并校验两个 ZIP，未触发发布。
- [三平台主测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53087991892) 使用 Blender 5.3.1。Windows Server 2025 使用 Mesa llvmpipe 软件 Vulkan，macOS 15 和 26 为 Apple Silicon Metal。分别安装两版，流程为 Raw Reader、Raw Developer、Retouch、Transform、Film Simulation、Auto Level。基准预览使用脚本生成的 3600×2400 图像、Fujifilm Eterna 250 和 Production 颗粒。六个节点都在场，默认参数下 Retouch 与 Transform 可直通。另有实际人像导出。
- [独立交错复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53088077885) 在 macOS 26 按新、旧、旧、新重复 DNG 放大和 JPEG 被动回看。两项也交换顺序。保留[主表](benchmarks/1.5.1-beta.24-pipeline.csv)和[复测表](benchmarks/1.5.1-beta.24-retest.csv)，[校验脚本](../tests/six_node_records.py) 可核对包、退出码、时序与图像摘要。下表均按 beta.23 → beta.24 展示，除特殊说明外每版两次取中位数，DNG 主对照每版一次。

### beta.24 六节点结果

**测试脚本不主动读像素时的绘制与响应。** 在同一任务中按旧、新、新、旧顺序连续启动四个独立进程。下表为每版两次的中位数。绘制时间从选片到观测就绪前一次匹配当前图像与构图的 POST_PIXEL 回调。最慢查询只统计适屏稳定后等待原尺寸的阶段。两版使用相同的被动探针。停止心跳后再验证实际画面。

| 平台 | 适屏绘制s | 全图绘制s | 最慢视口查询ms | 心跳P95毫秒 | 最长间隔ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 18.732 → 17.937 | 61.228 → 59.992 | 0.31 → 0.23 | 37.6 → 37.9 | 643.1 → 533.8 |
| macOS 15 | 4.365 → 4.045 | 8.334 → 8.136 | 2.31 → 0.55 | 29.1 → 27.1 | 184.3 → 207.1 |
| macOS 26 | 5.027 → 4.974 | 11.733 → 12.060 | 2.85 → 1.84 | 30.5 → 30.6 | 444.7 → 393.1 |

**首次预览。** 合并次数取新版三个适屏与三个放大用例。提交时间以本次细化开始为起点，计至调用 Film。完整预览从选片计至 Viewer 画面就绪。

| 平台 | 合并次数 | JPEG提交ms | JPEG适屏s | JPEG完整s | DNG提交ms | DNG完整s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0/6 | 1879.2 → 1837.8 | 9.668 → 9.520 | 37.505 → 38.636 | 2482.5 → 2519.3 | 68.095 → 68.417 |
| macOS 15 | 6/6 | 15.1 → 8.9 | 5.871 → 5.074 | 12.409 → 11.371 | 14.1 → 5.8 | 11.141 → 11.541 |
| macOS 26 | 6/6 | 9.1 → 16.6 | 6.804 → 5.745 | 15.105 → 13.377 | 10.2 → 11.7 | 8.496 → 9.922 |

**读入后立即放大和平移。** 触发为选片后第一次观察到原尺寸细化的时间。两版在 Mac 上仍显示适屏图，在 Windows 软件 Vulkan 上已绑定 Reader。局部细节与整图接管均从放大操作开始计时，单位为秒。用绘制回调和像素读取检测视口内容。

| 平台 | JPEG触发 | JPEG细节 | JPEG接管 | DNG触发 | DNG细节 | DNG接管 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 12.437 → 12.072 | 21.006 → 21.066 | 30.883 → 30.066 | 17.734 → 15.017 | 30.955 → 21.457 | 38.993 → 30.715 |
| macOS 15 | 5.397 → 4.444 | 2.439 → 1.524 | 4.902 → 3.857 | 5.978 → 6.694 | 1.788 → 2.383 | 4.578 → 5.840 |
| macOS 26 | 7.919 → 6.021 | 3.565 → 2.473 | 7.505 → 6.035 | 4.699 → 4.250 | 1.599 → 1.852 | 3.759 → 4.025 |

**快速切图。** 第一组在细化触发时放大、平移，下一轮按向下键。场景、下一张 Film 提交、下一张适屏效果都从按键计时，单位为秒。复用指保留已初始化的渲染器。第二组从检测到原尺寸 Film 运行时开始相同操作。

| 平台 | 场景 | 提交 | 适屏 | 复用次数 | 第二组场景 | 第二组适屏 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0.144 → 0.146 | 1.154 → 1.043 | 2.502 → 2.221 | 2/2 → 2/2 | 0.159 → 0.169 | 1.234 → 1.258 |
| macOS 15 | 0.080 → 0.080 | 0.731 → 0.699 | 1.302 → 1.260 | 2/2 → 2/2 | 0.081 → 0.080 | 1.361 → 1.593 |
| macOS 26 | 0.080 → 0.081 | 0.959 → 1.006 | 1.841 → 1.737 | 2/2 → 2/2 | 0.080 → 0.115 | 2.008 → 1.941 |

**交互与合成。** 中间合成列统计从细化返回至 Film 完成间采样发现合成或渲染忙的用例数。采样可能漏掉极短任务。区域先显示只统计由全图扫描提供的区域。Windows 软件 Vulkan 可能另行调度图块。心跳 P95 和最长间隔为第一组切图每次完整测试的测量值取中位数，单位为毫秒。

| 平台 | 中间合成 | 区域先显示 | 心跳P95 | 最长间隔 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 6/6 → 6/6 | 0/3 → 0/3 | 68.8 → 62.5 | 331.4 → 325.1 |
| macOS 15 | 0/6 → 0/6 | 3/3 → 3/3 | 43.7 → 43.0 | 200.4 → 186.2 |
| macOS 26 | 0/6 → 0/6 | 3/3 → 3/3 | 42.2 → 42.0 | 207.5 → 188.4 |

**原尺寸 JPEG 的交付。** 第一列数值在同一次候选版测试内比较参考实现和系统摘要，其他列比较两个版本。 绑定只计 Film 结果本身，完成是从选片到 Film 交付的时间，尚需等待 Viewer。心跳测量包含测试的读回开销。

| 平台 | 校验参考与系统ms | 直方图接收ms | Film计算s | 绑定s | Film完成s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 40.658 → 2.6238 | 4.78 → 137.57 | 22.317 → 23.640 | 0.130 → 0.191 | 35.424 → 36.467 |
| macOS 15 | 42.3758 → 1.9989 | 4.79 → 4.33 | 2.308 → 2.263 | 0.066 → 0.068 | 9.507 → 8.680 |
| macOS 26 | 38.8895 → 1.857 | 5.17 → 8.54 | 2.953 → 2.539 | 0.099 → 0.095 | 11.108 → 9.732 |

| 平台 | 适屏P95毫秒 | 适屏最长毫秒 | 放大P95毫秒 | 放大最长毫秒 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 37.1 → 39.2 | 469.9 → 680.2 | 42.0 → 42.0 | 2935.6 → 2911.9 |
| macOS 15 | 38.7 → 37.0 | 930.3 → 672.8 | 53.4 → 42.0 | 3328.5 → 3219.2 |
| macOS 26 | 42.3 → 34.9 | 1068.4 → 1213.7 | 59.7 → 55.7 | 3954.1 → 3724.4 |

**从头渲染。** 使用 2304×1536，单位为秒。各列只测一对，首次初始化开销可能较大。

| 平台 | JPEG默认 | JPEG人像 | DNG默认 | DNG人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 11.493 → 12.181 | 11.429 → 11.384 | 10.334 → 9.854 | 11.049 → 11.412 |
| macOS 15 | 4.868 → 1.744 | 3.606 → 3.577 | 1.594 → 1.728 | 2.968 → 3.500 |
| macOS 26 | 7.987 → 3.626 | 6.953 → 6.148 | 3.096 → 3.275 | 6.477 → 5.255 |

三个系统各 94 个 Blender 进程，合计 282 个，包含基线。退出码和 Python 上下文警告均为 0。18 对正常时序的全幅 Film 与 Viewer 浮点摘要分别一致。另有 6 对静止和 6 对回看的被动跟踪在计时后读取，Film 与 Viewer 全幅浮点摘要各自一致。新版 9 次放大交接最大焦点偏移 0.0000 像素。12 对六节点冷导出通过同平台像素校验。复用与重新渲染对比使用解码后的 EXR 浮点 RGBA，另验证调整 Auto Level 后可复用 Film 和改变曝光后拒绝旧 Film。

### 回看首绘、整图交接和 DNG 波动

以下表格的时间单位为毫秒。每次从切换照片开始计时，分段值为累计时间。原生就绪在被动测试中按完成标记计时，有像素检查的测试按可读画面计时。定位时合成中是那一次查询的状态，并非整个区间的合成占用率。绘制返回对应提交纹理绘制，显示器实际呈现还可能更晚。

**被动回看**

| 平台 | 缓存检查 | 首次定位 | 开始绘制 | 绘制返回 | 原生就绪 | 延后请求 | 定位时合成中 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 36 → 36 | 56 → 41 | 71 → 48 | 71 → 48 | 1566 → 1666 | 0/2 → 2/2 | 2/2 → 0/2 |
| macOS 15 | 22 → 19 | 173 → 100 | 207 → 115 | 238 → 116 | 2554 → 2332 | 0/2 → 2/2 | 2/2 → 0/2 |
| macOS 26 | 30 → 40 | 762 → 436 | 870 → 506 | 1028 → 512 | 4751 → 5694 | 0/2 → 2/2 | 2/2 → 0/2 |

**带读回检查的回看**

| 平台 | 缓存检查 | 首次定位 | 开始绘制 | 绘制返回 | 原生就绪 | 延后请求 | 定位时合成中 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 35 → 36 | 53 → 41 | 60 → 49 | 60 → 49 | 1573 → 1670 | 0/1 → 1/1 | 1/1 → 0/1 |
| macOS 15 | 24 → 20 | 220 → 96 | 250 → 108 | 316 → 109 | 2861 → 2163 | 0/1 → 1/1 | 1/1 → 0/1 |
| macOS 26 | 32 → 30 | 709 → 242 | 742 → 355 | 750 → 381 | 5658 → 5422 | 0/1 → 1/1 | 1/1 → 0/1 |

**macOS 26 独立复测**

| 平台 | DNG 触发 | Film | 局部 | 整图 |
| --- | ---: | ---: | ---: | ---: |
| macOS 26 | 5960 → 7674 | 1363 → 3025 | 1875 → 3695 | 4796 → 8539 |

| 平台 | 缓存检查 | 首次定位 | 开始绘制 | 绘制返回 | 原生就绪 | 延后请求 | 定位时合成中 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| macOS 26 | 45 → 32 | 760 → 233 | 1205 → 294 | 1257 → 295 | 4804 → 4240 | 0/2 → 2/2 | 2/2 → 0/2 |

- 两台 Mac 和 Windows 的被动回看中，六次旧版首次定位时合成都在运行。六次新版都在 Blender 报告合成空闲时定位，缓存提交均提前。Windows 和 macOS 26 主测的原生就绪分别多等了约 0.10 秒和 0.94 秒。macOS 26 独立复测却提前约 0.56 秒。100 毫秒只限制主动让出首绘的等待预算，无法约束 Blender 下一次回调或整图完成时间。
- 本地 Linux 软件渲染的临时开发环境中，先跑新版再跑旧版，每版一次 `--auto-look`。两版均通过三次连续回看和上下键检查。三次首绘分别为旧版 142/120/120 毫秒和新版 177/91/276 毫秒，该环境未复现三平台的稳定收益。
- macOS 15 主测 DNG 放大增加 595 毫秒，其中原生 Film 调用增加 570 毫秒。macOS 26 增加 253 毫秒，原生调用增加 261 毫秒。macOS 26 混合负载独立复测放大增加约 1820 毫秒，原生调用增加约 1662 毫秒。这几组均保留，不能仅凭计时确认是哪一层导致 Metal 波动。原生调用结束后才会运行新增的极值测量。

**只测 DNG 的独立对照。** [另一台 macOS 26 运行器](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53088862475) 采用旧新新旧、新旧旧新的顺序，启动八个 Blender 进程，不交替插入 JPEG 回看。两版都使用 `--reader-zoom --raw-dng --trace-gaps`。[原始结果](benchmarks/1.5.1-beta.24-dng.csv) 逐对检查 Film 和 Viewer 全幅浮点摘要。第一轮旧版耗时也计入中位数。

| 每版四次的中位数 | beta.23 | beta.24 |
| --- | ---: | ---: |
| 选片至放大触发（秒） | 5.804 | 5.836 |
| 全图原生 Film（秒） | 1.547 | 1.579 |
| 放大至看见区域（秒） | 1.971 | 1.999 |
| 放大至整图接管（秒） | 5.333 | 5.260 |
| 心跳 P95（毫秒） | 42.5 | 54.0 |
| 排除测试读图和摘要后的最长间隔（毫秒） | 271.94 | 327.14 |

新版两次超过 400 毫秒的最长间隔都发生在首次适屏。一次两端都检测到合成任务，另一次两端都未检测到，已跟踪的 Python 函数覆盖不到 2 毫秒。另一次在放大交接时，约 252 毫秒间隔里有约 175 毫秒与结果轮询重叠，其中读取缓存图像约 121 毫秒。各层可能嵌套，不能相加。下一步应分别测量适屏时 Blender 主线程重绘、原生图像首次绑定和 GPU 队列等待。

### 本轮结论与限制

- 缓存回看的第一张可见画面提前是这次最一致的收益。三个系统的主测分别提前约 23、122、516 毫秒。六次都在原生合成空闲时完成首次定位。对照结果不支持所有照片的原生整图都能更早接管。两台 Mac 的 JPEG 首次放大更快，但原生调用占大头，不能把整个差值归给直方图调整。
- 静止等待、立即放大、混合回看三种负载要分开看。被动等待 JPEG 整图绘制，macOS 26 仍约 12 秒。首次预览带读回检查时，macOS 26 的 JPEG 整图略快，DNG 较慢。Windows 的直方图接收出现孤立慢样本。新版 `new_2` 为 271 毫秒，旧版 `zoom-old2`、`idle-old2` 也出现 272 和 297 毫秒。样本数小，不能据此判定常态读取性能。
- 三平台主测和两组独立复测共 298 个进程，包含对照和候选，全部成功，无 Python 上下文警告。另在本地检查取消覆盖、画廊松开和导出抢占的补充单测。所测画面一致不能覆盖任意源文件、预设和驱动。没有在 Windows 实体独显或 Mac 上用 2400 万像素以上相机原片重复实际工作站测试。32.7 MP 合成帧数据只反映 CPU 处理。未测到与 Capture One 相同硬件、同一图像的直接对照。
- 本版仍经原生 Film 扫描与 Blender 图像交接，没有实现跨进程共享 GPU 纹理。未改变输出精度、色彩或导出设置，也没有发布正式版。后续重点是缩短首次原生 Film 等待，隔离首次适屏的主线程长间隔，尤其要控制连续 DNG 和 JPEG 混用时的波动。

## 2027-01-01 · 1.5.1-beta.25 · 首次显示、全分辨率接管与 Film 启动

**目标与改动。** 版本 `10950f2`，基线为 beta.24（`59541dd`）。六节点在照片选择后原先需要启动一个后台 Blender 才能执行直接 EXR 扫描。现在 `film_preview.py` 在 Reader 繁忙时重试预热，允许无须渲染上游场景的预览使用独立 Python 进程。它调用相同的原生 Film 引擎，保留可复用的 GPU 设备与管线。已有后台 Blender 可直接复用。预热判断不决定渲染输入。实际任务需要场景快照时转回后台 Blender，独立进程失败时有界重试。保留原来的色彩管理、Production 颗粒、全幅统计、精度与导出路径。仍有 EXR 文件往返和 Viewer 合成，跨进程未共享 GPU 纹理。

**交互。** `focus_cache.py` 在显示回调记录匹配的适屏绘制。`edited_preview.py` 判断是否仅有一个未移动的视口、原图已开始准备、适屏图不超过 400 万像素且已绘制。满足时可以提前提交缩略图并唤醒调度器。先查同一完成对象，再查当前构图、照片、任务与解码状态，最后重新验证签名、磁盘和内存。拖动、导出、取消、图像或视口变化都会阻止提前提交。普通 350 毫秒路径仍可用。设置没有增加选项。

**测试条件。** 按 Raw Reader、Raw Developer、Retouch、Transform、Film Simulation、Auto Level 顺序运行。适屏、缩放和切换测试保留恒等的 Retouch、Transform，启用 Eterna 250 和 Production 颗粒。另有人像导出覆盖实际修饰。所有云端用例只使用测试图。Blender 5.3.1，Windows Server 2025 x64 使用 Mesa llvmpipe 软件 Vulkan，两个 macOS 系统使用 Apple Silicon Metal。短样本为同任务内比较，不跨机器比较绝对时间。下文箭头为 beta.24 到 beta.25，另有注明的除外。

- 安装包 SHA-256 为 `0ed8f252663650e721622648da1086c7d2e85eb27c983d0d7d2d744135065d73`，旧包为 `c117df2d5f307f95ace89db78eabce05490615b89a58bec5c6682fc863fd06af`。
- [三系统对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53090865095) 和 [逐进程记录](benchmarks/1.5.1-beta.25-pipeline.csv)。
- [Mac 混合复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53090919616) 和 [记录](benchmarks/1.5.1-beta.25-retest.csv)，[DNG 单独复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53090899779) 和 [记录](benchmarks/1.5.1-beta.25-dng.csv)。
- [Metal 线程组](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53090282770) 和 [记录](benchmarks/1.5.1-beta.25-metal.csv)，[并行解码试验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53091558334) 和 [记录](benchmarks/1.5.1-beta.25-trial.csv)。

**首轮失败与重测范围。** 主任务的 macOS 15 和 Windows 矩阵各有一个作业失败。[超时记录](benchmarks/1.5.1-beta.25-timeouts.csv) 保留了三个断言失败的进程。小图完成时，`observe_look` 已核验当前 Film、场景签名、像素和构图。脚本还要求 80 毫秒后的第二次轮询继续看到稳定的小图，原尺寸已接管时就会在错误阶段等满 480 秒。三个进程均有 `LOOK_FIT` 与 `LOOK_NATIVE`，最后 Blender 正常退出。包装脚本遇到 Python 断言会把结果标为 -4。Windows 大图用例后续的回看检查因前一断言未进入切图而一并失败。

- macOS 15 在 4.990 秒和 11.029 秒记录到两级画面。[使用原脚本重跑](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53093039585) 完整首轮 JPEG 预览及切图组的 6 个进程，归档使用该组的所有结果，原任务其余 59 个成功进程及另一作业 29 个进程照常保留。
- Windows 大图两级画面为 7.073、56.157 秒，换胶卷前为 6.377、14.156 秒。修正 `tests/adaptive_preview_ui.py`，在验证首个有效适屏画面后立即开始观察原尺寸。保留像素、签名、原图稳定、构图误差、切图及切换胶片的断言。[用同一安装包复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53093320096) 这两个用例和 Mac 首轮组。Windows 采用复测中这两个进程的数据。修正后的两次 Windows 复测和 6 个 Mac 进程均通过。Mac 补测不重复计入主表。
- 下列 282 项是按上述规则归档的可比样本，包含基线与候选。主任务的首次失败并未计作通过。额外试验、诊断和相机文件测试均单列。

### beta.25 六节点结果

**不读像素时的绘制与响应。** 在同一任务中按旧、新、新、旧顺序连续启动四个独立进程。下表为每版两次的中位数。绘制时间从选片到观测就绪前一次匹配当前图像与构图的 POST_PIXEL 回调。最慢查询只统计适屏稳定后等待原尺寸的阶段。两版使用相同的被动探针。停止心跳后再验证实际画面。

| 平台 | 适屏绘制s | 全图绘制s | 最慢视口查询ms | 心跳P95毫秒 | 最长间隔ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 11.726 → 9.037 | 43.284 → 39.350 | 0.17 → 0.20 | 39.5 → 37.6 | 512.8 → 461.8 |
| macOS 15 | 4.175 → 2.985 | 9.311 → 8.954 | 0.45 → 0.33 | 29.1 → 30.7 | 251.9 → 508.8 |
| macOS 26 | 4.682 → 3.647 | 9.205 → 9.443 | 0.36 → 0.43 | 30.1 → 35.7 | 202.2 → 590.7 |

**首次预览。** 合并次数取新版三个适屏与三个放大用例。提交时间以本次细化开始为起点，计至调用 Film。完整预览从选片计至 Viewer 画面就绪。

| 平台 | 合并次数 | JPEG提交ms | JPEG适屏s | JPEG完整s | DNG提交ms | DNG完整s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0/6 | 1911.9 → 1994.9 | 15.720 → 13.823 | 52.828 → 50.814 | 1749.7 → 1867.0 | 40.773 → 45.588 |
| macOS 15 | 6/6 | 14.8 → 5.6 | 6.418 → 4.587 | 12.206 → 11.318 | 7.6 → 5.6 | 11.999 → 8.697 |
| macOS 26 | 6/6 | 14.4 → 7.1 | 6.957 → 4.210 | 14.355 → 10.625 | 23.2 → 5.5 | 12.698 → 8.879 |

**读入后立即放大和平移。** 触发为选片后第一次观察到原尺寸细化的时间。两版在 Mac 上仍显示适屏图，在 Windows 软件 Vulkan 上已绑定 Reader。局部细节与整图接管均从放大操作开始计时，单位为秒。用绘制回调和像素读取检测视口内容。

| 平台 | JPEG触发 | JPEG细节 | JPEG接管 | DNG触发 | DNG细节 | DNG接管 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 25.122 → 19.155 | 36.049 → 35.727 | 48.754 → 48.867 | 20.521 → 19.203 | 36.280 → 35.805 | 48.718 → 48.736 |
| macOS 15 | 6.147 → 6.094 | 2.508 → 2.003 | 5.270 → 4.605 | 5.402 → 4.869 | 2.116 → 1.817 | 4.860 → 4.207 |
| macOS 26 | 8.321 → 6.130 | 3.655 → 1.996 | 6.978 → 4.913 | 5.504 → 4.508 | 2.799 → 1.301 | 5.753 → 2.599 |

**快速切图。** 第一组在细化触发时放大、平移，下一轮按向下键。场景、下一张 Film 提交、下一张适屏效果都从按键计时，单位为秒。复用指保留已初始化的渲染器。第二组从检测到原尺寸 Film 运行时开始相同操作。

| 平台 | 场景 | 提交 | 适屏 | 复用次数 | 第二组场景 | 第二组适屏 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0.119 → 0.127 | 1.240 → 1.387 | 2.470 → 2.650 | 2/2 → 2/2 | 0.190 → 0.191 | 1.397 → 1.345 |
| macOS 15 | 0.080 → 0.080 | 0.770 → 0.169 | 1.359 → 0.623 | 2/2 → 2/2 | 0.080 → 0.084 | 1.413 → 1.833 |
| macOS 26 | 0.080 → 0.083 | 0.714 → 0.238 | 1.324 → 0.721 | 2/2 → 2/2 | 0.080 → 0.091 | 1.433 → 1.036 |

**交互与合成。** 中间合成列统计从细化返回至 Film 完成间采样发现合成或渲染忙的用例数。采样可能漏掉极短任务。区域先显示只统计由全图扫描提供的区域。Windows 软件 Vulkan 可能另行调度图块。心跳 P95 和最长间隔为第一组切图每次完整测试的测量值取中位数，单位为毫秒。

| 平台 | 中间合成 | 区域先显示 | 心跳P95 | 最长间隔 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 6/6 → 6/6 | 0/3 → 0/3 | 54.2 → 76.7 | 388.1 → 343.7 |
| macOS 15 | 0/6 → 0/6 | 3/3 → 3/3 | 36.6 → 52.2 | 179.4 → 527.2 |
| macOS 26 | 0/6 → 0/6 | 3/3 → 3/3 | 36.6 → 47.4 | 169.9 → 503.9 |

**原尺寸 JPEG 的交付。** 首列在同一新版内比较参考与系统校验，其他列比较新旧版。绑定只计 Film 结果本身，完成是从选片到 Film 交付的时间，尚需等待 Viewer。心跳测量包含测试的读回开销。

| 平台 | 校验参考与系统ms | 直方图接收ms | Film计算s | 绑定s | Film完成s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 20.9586 → 1.9372 | 4.10 → 4.10 | 31.610 → 31.633 | 0.199 → 0.142 | 50.766 → 48.728 |
| macOS 15 | 42.8703 → 2.0525 | 3.85 → 5.34 | 2.217 → 1.866 | 0.056 → 0.073 | 9.866 → 8.748 |
| macOS 26 | 36.6399 → 1.7903 | 5.40 → 6.88 | 2.509 → 1.572 | 0.063 → 0.104 | 10.673 → 7.378 |

| 平台 | 适屏P95毫秒 | 适屏最长毫秒 | 放大P95毫秒 | 放大最长毫秒 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 37.8 → 37.9 | 670.0 → 451.6 | 43.5 → 42.9 | 3781.1 → 2973.2 |
| macOS 15 | 34.0 → 48.2 | 564.0 → 680.9 | 52.5 → 58.6 | 3487.8 → 3677.6 |
| macOS 26 | 48.0 → 46.0 | 1486.8 → 968.6 | 45.8 → 58.8 | 3667.1 → 3545.2 |

**从头渲染。** 使用 2304×1536，单位为秒。各列只测一对，首次初始化开销可能较大。

| 平台 | JPEG默认 | JPEG人像 | DNG默认 | DNG人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 12.900 → 12.544 | 13.926 → 13.918 | 12.392 → 12.453 | 14.349 → 15.417 |
| macOS 15 | 5.534 → 1.896 | 4.126 → 3.636 | 1.823 → 1.848 | 3.435 → 3.318 |
| macOS 26 | 5.195 → 1.946 | 4.184 → 4.354 | 2.275 → 2.490 | 4.647 → 5.001 |

归档样本中三个系统各 94 个 Blender 进程，合计 282 个，包含基线。退出码和 Python 上下文警告均为 0。18 对正常时序的全幅 Film 与 Viewer 浮点摘要分别一致。另有 6 对静止和 6 对回看的被动跟踪在计时后读取，Film 与 Viewer 全幅浮点摘要各自一致。新版 9 次放大交接最大焦点偏移 0.0000 像素。12 对六节点冷导出通过同平台像素校验。复用与重新渲染对比使用解码后的 EXR 浮点 RGBA，另验证调整 Auto Level 后可复用 Film 和改变曝光后拒绝旧 Film。

### 首次出现、Film 工作与回看

以下均为毫秒，次数除外。静止组中的进程启动、首次提交、代理返回与两次绘制从选片计时。首次提交的时点以调用开始为准，可能略早于该调用内部的进程启动请求。绘制至提交原图先在同一进程内求差，再取中位数。Metal 表仅为新版。命令缓冲区总时间包含 GPU 时间，二者不能相加。Fit、整图的尺寸不同，适屏首次扫描还承担初始化开销。

| 静止 JPEG | 启动进程 | 首次提交 Film | 适屏 Film 返回 | 适屏绘制 | 绘制至提交原图 | 整图绘制 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 1412 → 310 | 1407 → 1196 | 11557 → 8888 | 11726 → 9037 | 2560 → 2038 | 43284 → 39350 |
| macOS 15 | 863 → 375 | 859 → 861 | 4070 → 2892 | 4175 → 2985 | 504 → 1537 | 9311 → 8954 |
| macOS 26 | 920 → 359 | 916 → 1181 | 4504 → 3463 | 4682 → 3647 | 505 → 1458 | 9205 → 9443 |

| 新版平台及场景 | 适屏 Film | 适屏 GPU | 原尺寸 Film | 提交至返回 | 原尺寸 GPU |
| --- | ---: | ---: | ---: | ---: | ---: |
| macOS 15 JPEG 静止 | 1728 | 40 | 1481 | 1337 | 471 |
| macOS 15 JPEG 放大 | 2536 | 41 | 1616 | 1373 | 436 |
| macOS 15 DNG 放大 | 1734 | 108 | 1362 | 1170 | 565 |
| macOS 26 JPEG 静止 | 1990 | 146 | 1623 | 1435 | 771 |
| macOS 26 JPEG 放大 | 2149 | 130 | 1646 | 1456 | 787 |
| macOS 26 DNG 放大 | 1842 | 98 | 991 | 882 | 680 |

| macOS 26 DNG | 适屏 Film | 原图 Film | 触发 1∶1 | 局部绘制 | 整图交接 | 选中至看见细节 | 选中至整图交接 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 单独运行 | 2249 → 1852 | 1292 → 1615 | 5001 → 5111 | 1576 → 2026 | 4588 → 5084 | 6577 → 7159 | 9589 → 10522 |

独立 DNG 组的心跳 P95 中位数由 46.8 增至 51.7 毫秒。排除测试读回和摘要计算后，各次最长间隔的中位数由 210.5 增至 548.8 毫秒。

回看统计从切回已缓存照片起算。主测试被动回看每版两次，带读回每版一次。另在 macOS 26 独立运行各两对 DNG 放大与 JPEG 回看。

**被动回看**

| 平台 | 缓存检查 | 首次定位 | 开始绘制 | 绘制返回 | 原生就绪 | 延后请求 | 定位时合成中 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 44 → 44 | 50 → 52 | 59 → 64 | 59 → 64 | 2056 → 1988 | 2/2 → 2/2 | 0/2 → 0/2 |
| macOS 15 | 40 → 31 | 206 → 136 | 232 → 153 | 240 → 155 | 3472 → 3514 | 2/2 → 2/2 | 0/2 → 0/2 |
| macOS 26 | 48 → 35 | 336 → 148 | 435 → 172 | 439 → 174 | 5403 → 4014 | 2/2 → 2/2 | 0/2 → 0/2 |

**带读回检查的回看**

| 平台 | 缓存检查 | 首次定位 | 开始绘制 | 绘制返回 | 原生就绪 | 延后请求 | 定位时合成中 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 42 → 44 | 48 → 51 | 54 → 62 | 54 → 63 | 1985 → 2089 | 1/1 → 1/1 | 0/1 → 0/1 |
| macOS 15 | 46 → 34 | 178 → 130 | 196 → 145 | 198 → 146 | 3256 → 2359 | 1/1 → 1/1 | 0/1 → 0/1 |
| macOS 26 | 40 → 29 | 264 → 158 | 318 → 174 | 322 → 176 | 4718 → 4030 | 1/1 → 1/1 | 0/1 → 0/1 |

**macOS 26 独立复测**

| 平台 | DNG 触发 | Film | 局部 | 整图 |
| --- | ---: | ---: | ---: | ---: |
| macOS 26 | 6520 → 7525 | 2114 → 3050 | 2559 → 3705 | 6058 → 7521 |

| 平台 | 缓存检查 | 首次定位 | 开始绘制 | 绘制返回 | 原生就绪 | 延后请求 | 定位时合成中 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| macOS 26 | 48 → 34 | 319 → 345 | 369 → 525 | 371 → 526 | 5664 → 5238 | 2/2 → 2/2 | 0/2 → 0/2 |

### 独立实验与限制

**线程组。** 在 beta.24 的同一份 Metal 引擎上，`tests/metal_grain_parity.py` 覆盖不同胶片、画幅与颗粒条件。`tests/metal_preview_groups.py` 每个平台按平衡次序创建 8 个独立会话，每个会话先做一次适屏，再做 3600×2400 Eterna 250 Production 与同尺寸重复渲染。比较完整的 RGBA 浮点字节，自动和强制 32×8 的对应结果一致。强制 32×8 后，macOS 15 的原尺寸首次渲染中位数从 1.007 秒增加到 1.162 秒，重复渲染从 0.755 秒增加到 0.866 秒。macOS 26 分别为 1.651 → 1.743 和 1.204 → 1.341 秒。保留默认自动选择。

**原尺寸解码时机。** 独立 DNG 测试在同一任务内按旧新新旧、新旧旧新次序运行。另在 beta.25 相同安装包上用 `tests/film_decode_trial.py` 单独控制解码起点。仅在诊断进程中对六节点合成 DNG，在小图 Film 提交后立即启动原尺寸解码，结果先写独立临时目录。仍由普通调度器校验后发布，参数、构图、视口接管和自动电平均不变。每一对的 Film 和 Viewer 浮点摘要分别相同。表中选中到绘制的时间是单次相加后取中位数。心跳列是各进程 P95 或排除测试读回、摘要后的最长间隔取中位数，单位为毫秒。

| macOS 26 合成 DNG | 解码开始 s | 放大触发 s | 选中至细节 s | 选中至整图 s | 心跳 P95 | 最长间隔 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| beta.25 默认 | 4.486 | 5.499 | 7.480 | 10.828 | 53.2 | 751.0 |
| 提前解码试验 | 0.799 | 4.705 | 6.613 | 9.760 | 56.9 | 695.2 |

4 对试验中，提前解码均更早显示局部与整图。试验的第一对中仍有一次 1105.54 毫秒的长间隔，位于 1∶1 交接，前后两个采样点均无合成任务。视图恢复与调度调用只占数毫秒。计时区间中有一次绘制，单凭这条记录不能归因给 GPU 或 Blender。两次 macOS 26 静止 JPEG 较长间隔则落在第一张适屏图合成期间，分别为 554 和 627 毫秒，两次都未执行提前提交。可见首次合成与交接需要分开分析。该并行策略尚未在安装包中默认启用。需先加入切图、取消、低内存、照片被替换和导出测试。

**绘制区间复测。** [在独立任务中](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53092630537) 启用 `--trace-draw`，在同一图像编辑器注册 PRE_VIEW、POST_VIEW、POST_PIXEL，把相邻区间与心跳重叠时长写入 [绘制记录](benchmarks/1.5.1-beta.25-draw.csv)。回调间仅计主机墙钟，不读帧缓冲也不强制同步。4 对 DNG 的选中至细节为 6.404 → 5.414 秒，选中至整图为 9.057 → 8.149 秒，心跳 P95 为 46.9 → 58.9 毫秒，各次最长非探针间隔的中位数为 517.5 → 537.7 毫秒。所有进程的最长非探针间隔都发生在首次适屏时，区间两端均处于合成中，范围为 472 至 628 毫秒。两段绘制回调之间的累计重叠最多约 0.21 毫秒。未再现上一批超过一秒的交接停顿。结论限于这些长间隔不在已测绘制阶段内，不能排除其他 Blender 调度、GPU 同步或宿主系统负载。

### 相机文件与大图等待

以下在隔离的 Linux Blender 5.3.0 测试配置中运行。软件 Vulkan、测试用本地原生库和解码依赖，均非发行目标。使用 `tests/adaptive_preview_ui.py --camera-source`，顺序为新版、旧版，各一遍。两张图的 Film 和 Viewer 全幅浮点摘要均分别一致。单次测试观察不代表目标机器的耗时。原始文件和缓存均未放入源码或上传到 CI。

| 输入 | 适屏绘制 s | 原尺寸绘制 s | 全幅 Film 计算 s | 心跳 P95 ms | 最长间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| DNG 3840×2160 | 6.94 → 5.39 | 76.84 → 60.63 | 59.95 → 46.23 | 37.20 → 23.10 | 1700.70 → 746.60 |
| ARW 7008×4672 | 12.83 → 7.73 | 333.19 → 341.69 | 263.01 → 273.58 | 23.70 → 22.70 | 1278.20 → 1265.40 |

首次 ARW 基线遇到临时磁盘空间不足。空闲细化在原图解码后保持适屏，清理旧测试缓存后继续工作，但总时间超过测试的 480 秒上限。这次超时保留在此说明中，表中使用空间充足后重跑的两版数据。相机测试增加了临时盘和内存预检，并为大图按实际像素数预留超时。未降低插件保护阈值。

在新版 ARW 上，原尺寸 Film 输入读取、写出耗时分别为 1.26 和 1.73 秒。两次 `catalog._cached_image` 在 Reader 与 Film 绑定阶段分别占用约 769 与 772 毫秒，对应的心跳间隔为 1068 与 1265 毫秒。后台渲染解决不了主线程的这部分阻塞。两次长间隔都早于最终画面完成，不能从总渲染时间或平均帧率推断交互表现。

### 验证边界及后续

- 三个平台静止 JPEG 的适屏图都更早出现。Windows 的两个被动样本都命中绘制后提前提交，macOS 15 与 26 的被动样本均未命中。Mac 适屏到提交原图的时间反而多了约 1 秒。使用者在意的整图接管在 macOS 26 从 9.21 秒到 9.44 秒，macOS 15 从 9.31 秒到 8.95 秒。不能单凭首张小图或首个回调判断全分辨率体验。
- macOS 26 的 DNG 结果受负载影响很大。主测放大后局部绘制从 2.80 秒降到 1.30 秒，单独复测从 1.58 秒升到 2.03 秒。缓存回看也有类似波动。提前解码的两批试验能缩短选片至细节的时间，但心跳 P95 都变长。下一步应在同一预算下限制后台工作，核对主线程载入与首次合成的长尾，再决定何时允许并行。
- 以上校验固定 49 个原生引擎、着色器、数据及授权文件。校验工具为 `tests/six_node_records.py`，源码包由 `tools/verify_distribution.py` 核对。没有 Windows 独显实测，也没有把云端软件 Vulkan 数据当作本地独显速度。保留 beta 状态，未发布正式版本。

## 2027-01-01 · 1.5.1-beta.26 · 适屏预读、原尺寸缓存与放大等待

**现象与改动。** 基线 beta.25（`10950f2`）缩短了打开首图的部分等待，但 Mac 的适屏画面出现后仍常常需要等待原图解码。大图在 Blender 主线程载入缓存时还会出现明显停顿。版本 `1139823` 在 `film_preview.py`、`adaptive_preview.py` 中让兼容的 Mac 六节点工作流在首轮 Film 提交后尝试预读原图。沿用同一 Reader 槽位，只在适合直接扫描、两份解码请求一致、估计 200 万至 1200 万像素且内存和磁盘允许时创建短时请求。初版时限 750 毫秒在本地负载较高时会错过约 900 毫秒后才出现的调度空档，改为 2 秒。交互、切图、撤销、修改或导出等优先级检查仍在。后台工作只生成可复用的缓存文件，绑定由正常视口逻辑决定。

**取舍。** `reader_exchange.py`、`raw_backend.py`、`worker.py` 和 `film_preview.py` 允许符合条件的 Mac 原尺寸 JPEG 及相机 RGB 使用无压缩 32 位浮点 EXR，省去主线程上的一次 ZIP 解压。与 Film 共用 2 GiB 的每会话新增无压缩文件额度。实际尺寸上限为 3300 万像素。设备资源不足、打包缓存或没有剩余额度时仍可使用 ZIP。限额和取消路径见[开发交接](development.md)。普通缓存和历史文件另计。没有改 Film 计算、颗粒、曝光、色彩处理或导出精度。Windows 保留原调度。测试固定核对引擎、着色器、数据、许可等 49 个文件的摘要。

**环境。** 同一对 ZIP 在 Windows Server 2025 x64、macOS 15 和 macOS 26 Apple Silicon 的独立配置中安装。Blender 5.3.1 运行 Raw Reader、Raw Developer、Retouch、Transform、Film Simulation、Auto Level。使用 Fuji Eterna 250 与 Production 颗粒，常规视口输入为 3600×2400 JPEG 或合成 Bayer DNG。冷导出为 2304×1536，覆盖默认及人像。测试含真实窗口、后台导出和模拟事件的逻辑检查。Mac 使用 Metal。Windows 的 Film 设备为 Mesa llvmpipe 软件 Vulkan，不能推断独显速度。所有左右对照均为同平台 beta.25 → beta.26。云机器负载与主机差异可使小样本反向波动。

- 安装包 SHA-256 为 `7f3a2b596f549d5795c437d26f12d16465363ec45f667705dad100229e0cd37b`，基线为 `0ed8f252663650e721622648da1086c7d2e85eb27c983d0d7d2d744135065d73`。
- [三平台主测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53094439095) 和[进程记录](benchmarks/1.5.1-beta.26-pipeline.csv)。
- macOS 26 [独立 DNG](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53094473191) 及[记录](benchmarks/1.5.1-beta.26-dng.csv)，[交替 DNG 与回看](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53094502634) 及[记录](benchmarks/1.5.1-beta.26-retest.csv)。
- 两代 Mac [3274 万像素 Reader 对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53094704978) 及[记录](benchmarks/1.5.1-beta.26-reader.csv)，[2439 万像素六节点放大](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53096435228) 及[记录](benchmarks/1.5.1-beta.26-large.csv)。

### beta.26 六节点结果

**不读像素时的绘制与响应。** 在同一任务中按旧、新、新、旧顺序连续启动四个独立进程。下表为每版两次的中位数。绘制时间从选片到观测就绪前一次匹配当前图像与构图的 POST_PIXEL 回调。最慢查询只统计适屏稳定后等待原尺寸的阶段。两版使用相同的被动探针。停止心跳后再验证实际画面。

| 平台 | 适屏绘制s | 全图绘制s | 最慢视口查询ms | 心跳P95毫秒 | 最长间隔ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 9.234 → 8.929 | 34.993 → 33.428 | 0.17 → 0.17 | 37.0 → 37.5 | 489.5 → 596.5 |
| macOS 15 | 3.623 → 3.340 | 9.582 → 8.524 | 0.67 → 1.27 | 36.0 → 36.0 | 681.5 → 636.6 |
| macOS 26 | 3.043 → 3.061 | 8.288 → 7.744 | 4.70 → 0.61 | 32.5 → 35.0 | 546.7 → 619.0 |

**首次预览。** 合并次数取新版三个适屏与三个放大用例。提交时间以本次细化开始为起点，计至调用 Film。完整预览从选片计至 Viewer 画面就绪。

| 平台 | 合并次数 | JPEG提交ms | JPEG适屏s | JPEG完整s | DNG提交ms | DNG完整s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0/6 | 1805.9 → 1879.9 | 8.704 → 9.133 | 34.344 → 35.160 | 2736.4 → 2784.5 | 41.007 → 41.601 |
| macOS 15 | 6/6 | 7.5 → 6.8 | 4.002 → 3.454 | 10.840 → 8.576 | 4.7 → 11.8 | 7.969 → 9.063 |
| macOS 26 | 6/6 | 7.1 → 5.9 | 5.623 → 3.613 | 13.939 → 10.003 | 9.0 → 49.1 | 11.715 → 10.078 |

**读入后立即放大和平移。** 触发为选片后第一次观察到原尺寸细化的时间。两版在 Mac 上仍显示适屏图，在 Windows 软件 Vulkan 上已绑定 Reader。局部细节与整图接管均从放大操作开始计时，单位为秒。用绘制回调和像素读取检测视口内容。

| 平台 | JPEG触发 | JPEG细节 | JPEG接管 | DNG触发 | DNG细节 | DNG接管 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 8.182 → 8.839 | 15.842 → 17.188 | 29.437 → 30.683 | 7.292 → 7.853 | 16.273 → 14.856 | 31.009 → 28.266 |
| macOS 15 | 5.480 → 3.883 | 2.455 → 1.910 | 4.773 → 4.244 | 5.419 → 4.256 | 1.579 → 1.855 | 3.868 → 4.667 |
| macOS 26 | 7.064 → 4.925 | 3.446 → 2.681 | 7.251 → 6.570 | 5.848 → 4.503 | 1.892 → 1.936 | 4.973 → 4.794 |

**快速切图。** 第一组在细化触发时放大、平移，下一轮按向下键。场景、下一张 Film 提交、下一张适屏效果都从按键计时，单位为秒。复用指保留已初始化的渲染器。第二组从检测到原尺寸 Film 运行时开始相同操作。

| 平台 | 场景 | 提交 | 适屏 | 复用次数 | 第二组场景 | 第二组适屏 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0.160 → 0.179 | 2.220 → 2.087 | 3.698 → 3.401 | 2/2 → 2/2 | 0.432 → 0.433 | 1.240 → 1.226 |
| macOS 15 | 0.083 → 0.085 | 0.783 → 0.974 | 1.429 → 1.861 | 2/2 → 2/2 | 0.081 → 0.080 | 0.548 → 1.417 |
| macOS 26 | 0.081 → 0.081 | 0.249 → 0.238 | 0.748 → 0.864 | 2/2 → 2/2 | 0.081 → 0.080 | 0.667 → 1.131 |

**交互与合成。** 中间合成列统计从细化返回至 Film 完成间采样发现合成或渲染忙的用例数。采样可能漏掉极短任务。区域先显示只统计由全图扫描提供的区域。Windows 软件 Vulkan 可能另行调度图块。心跳 P95 和最长间隔为第一组切图每次完整测试的测量值取中位数，单位为毫秒。

| 平台 | 中间合成 | 区域先显示 | 心跳P95 | 最长间隔 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 6/6 → 6/6 | 0/3 → 0/3 | 49.0 → 56.3 | 472.9 → 527.5 |
| macOS 15 | 0/6 → 0/6 | 3/3 → 3/3 | 51.8 → 61.1 | 774.3 → 775.3 |
| macOS 26 | 0/6 → 0/6 | 3/3 → 3/3 | 56.0 → 60.0 | 509.0 → 538.9 |

**原尺寸 JPEG 的交付。** 首列在同一新版内比较参考与系统校验，其他列比较新旧版。绑定只计 Film 结果本身，完成是从选片到 Film 交付的时间，尚需等待 Viewer。心跳测量包含测试的读回开销。

| 平台 | 校验参考与系统ms | 直方图接收ms | Film计算s | 绑定s | Film完成s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 40.5092 → 2.6203 | 5.10 → 4.96 | 20.583 → 21.070 | 0.130 → 0.126 | 32.395 → 33.159 |
| macOS 15 | 43.7553 → 2.0345 | 4.16 → 4.26 | 2.006 → 1.442 | 0.062 → 0.057 | 8.323 → 6.477 |
| macOS 26 | 46.4927 → 1.9279 | 4.63 → 4.50 | 2.840 → 1.651 | 0.092 → 0.066 | 10.736 → 6.879 |

| 平台 | 适屏P95毫秒 | 适屏最长毫秒 | 放大P95毫秒 | 放大最长毫秒 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 38.2 → 37.7 | 454.2 → 417.9 | 46.7 → 48.0 | 1607.2 → 1578.0 |
| macOS 15 | 36.5 → 39.9 | 662.8 → 514.9 | 59.0 → 48.7 | 3647.1 → 2984.6 |
| macOS 26 | 47.2 → 38.6 | 1080.4 → 1123.7 | 57.6 → 62.2 | 3643.9 → 3538.6 |

**从头渲染。** 使用 2304×1536，单位为秒。各列只测一对，首次初始化开销可能较大。

| 平台 | JPEG默认 | JPEG人像 | DNG默认 | DNG人像 |
| --- | ---: | ---: | ---: | ---: |
| Windows | 11.235 → 11.126 | 12.765 → 12.915 | 10.708 → 11.233 | 12.301 → 12.307 |
| macOS 15 | 5.692 → 2.539 | 4.947 → 5.687 | 1.996 → 2.381 | 3.619 → 3.797 |
| macOS 26 | 5.012 → 1.790 | 4.467 → 3.946 | 2.306 → 2.001 | 3.701 → 4.050 |

归档样本中三个系统各 96 个 Blender 进程，合计 288 个，包含基线。退出码和 Python 上下文警告均为 0。18 对正常时序的全幅 Film 与 Viewer 浮点摘要分别一致。另有 6 对静止和 6 对回看的被动跟踪在计时后读取，Film 与 Viewer 全幅浮点摘要各自一致。新版 9 次放大交接最大焦点偏移 0.0000 像素。12 对六节点冷导出通过同平台像素校验。复用与重新渲染对比使用解码后的 EXR 浮点 RGBA，另验证调整 Auto Level 后可复用 Film 和改变曝光后拒绝旧 Film。

### 从选中照片开始计时

提前请求列统计由这版新增的提示启动的次数，下一列统计所有在代理 Film 提交至返回期间开始解码的次数。旧版 Windows 在此期间已经可以正常调度 Reader。时间重叠包含进程启动、磁盘和主机等待。GPU 计算并行度不能从这两列推导出来。每次放大先把触发时间和触发后的等待相加，再取中位数。

| 静止 JPEG | 提前请求 | 适屏扫描中发起解码 | 开始解码 s | 适屏绘制 s | 原图绘制 s | 心跳 P95 ms | 最长间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 0/2 → 0/2 | 2/2 → 2/2 | 2.525 → 2.404 | 9.234 → 8.929 | 34.993 → 33.428 | 36.950 → 37.450 | 489.500 → 596.500 |
| macOS 15 | 0/2 → 2/2 | 0/2 → 2/2 | 4.533 → 1.120 | 3.623 → 3.340 | 9.582 → 8.524 | 36.000 → 36.000 | 681.450 → 636.600 |
| macOS 26 | 0/2 → 2/2 | 0/2 → 2/2 | 3.845 → 1.068 | 3.043 → 3.061 | 8.288 → 7.744 | 32.450 → 35.050 | 546.700 → 619.000 |

| 放大至原尺寸 | 提前请求 | 适屏扫描中发起解码 | 开始解码 s | 选片到细节 s | 选片到整图 s | 心跳 P95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows JPEG | 0/2 → 0/2 | 2/2 → 2/2 | 1.955 → 1.821 | 24.024 → 26.027 | 37.618 → 39.522 | 46.650 → 48.000 |
| Windows DNG | 0/1 → 0/1 | 1/1 → 1/1 | 1.708 → 1.706 | 23.565 → 22.709 | 38.301 → 36.119 | 51.200 → 43.800 |
| macOS 15 JPEG | 0/2 → 2/2 | 0/2 → 2/2 | 4.798 → 1.069 | 7.935 → 5.793 | 10.253 → 8.127 | 59.000 → 48.700 |
| macOS 15 DNG | 0/1 → 1/1 | 0/1 → 1/1 | 4.473 → 0.932 | 6.998 → 6.111 | 9.287 → 8.923 | 53.200 → 62.000 |
| macOS 26 JPEG | 0/2 → 2/2 | 0/2 → 2/2 | 6.369 → 1.539 | 10.510 → 7.606 | 14.314 → 11.495 | 57.600 → 62.150 |
| macOS 26 DNG | 0/1 → 1/1 | 0/1 → 1/1 | 4.785 → 1.242 | 7.740 → 6.440 | 10.821 → 9.297 | 40.900 → 48.100 |
| macOS 26 DNG 混合复测 | 0/2 → 2/2 | 0/2 → 2/2 | 4.935 → 1.411 | 8.227 → 8.605 | 11.562 → 12.289 | 45.900 → 59.600 |
| macOS 26 DNG 单独复测 | 0/4 → 4/4 | 0/4 → 4/4 | 4.584 → 1.432 | 8.136 → 7.811 | 12.519 → 11.979 | 54.200 → 59.200 |

以下两组分别拆分选片后的静止等待和 Metal 命令，均用毫秒表示。原尺寸 Film 计算含原生调用中的其他操作，Metal 命令和 GPU 时长是其中的部分。独立 DNG 复测用两个相反顺序的四样本区组，每版四个进程。混合复测在 DNG 放大与缓存回看之间切换，每类每版两个进程。

| 静止 JPEG | 启动进程 | 首次提交 Film | 适屏 Film 返回 | 适屏绘制 | 绘制至提交原图 | 整图绘制 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 275 → 261 | 1441 → 1341 | 9056 → 8759 | 9234 → 8929 | 2610 → 2529 | 34993 → 33428 |
| macOS 15 | 486 → 280 | 1032 → 918 | 3505 → 3210 | 3623 → 3340 | 1632 → 798 | 9582 → 8524 |
| macOS 26 | 267 → 213 | 886 → 963 | 2879 → 2905 | 3043 → 3061 | 1412 → 765 | 8288 → 7744 |

| 新版平台及场景 | 适屏 Film | 适屏 GPU | 原尺寸 Film | Metal 命令 | 原尺寸 GPU |
| --- | ---: | ---: | ---: | ---: | ---: |
| macOS 15 JPEG 静止 | 1947 | 46 | 1433 | 1212 | 490 |
| macOS 15 JPEG 放大 | 1693 | 51 | 1629 | 1494 | 427 |
| macOS 15 DNG 放大 | 2008 | 44 | 1224 | 1031 | 511 |
| macOS 26 JPEG 静止 | 1636 | 126 | 1348 | 1146 | 753 |
| macOS 26 JPEG 放大 | 2130 | 137 | 2152 | 1938 | 823 |
| macOS 26 DNG 放大 | 2395 | 154 | 1584 | 1376 | 911 |

| macOS 26 DNG | 适屏 Film | 原图 Film | 触发 1∶1 | 局部绘制 | 整图交接 | 选中至看见细节 | 选中至整图交接 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 单独运行 | 2336 → 2321 | 1804 → 2449 | 5761 → 4816 | 2385 → 2995 | 6758 → 7002 | 8136 → 7811 | 12519 → 11979 |

独立 DNG 复测排除测试探针后的最长心跳间隔中位数从 778.4 毫秒增至 875.5 毫秒。适屏更早开始和用户按下放大后更快见图是两个不同的问题。这里从选片计时，细节和整图分别早约 325 和 540 毫秒。按下放大后的局部等待却由 2.39 增至 3.00 秒。混合复测中这两个选片计时也都变慢。并行工作可能与 Film 争用资源，尚无充分证据把波动归于某一个 GPU 内核。

回看从切回已缓存照片计时。下表为毫秒，计数项除外。被动回看在计时后才读回像素。带读回检查的测试包含同步开销，单独报告。

**被动回看**

| 平台 | 缓存检查 | 首次定位 | 开始绘制 | 绘制返回 | 原生就绪 | 延后请求 | 定位时合成中 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 43 → 43 | 51 → 49 | 61 → 60 | 61 → 60 | 1961 → 1982 | 2/2 → 2/2 | 0/2 → 0/2 |
| macOS 15 | 51 → 42 | 204 → 105 | 221 → 124 | 222 → 126 | 3154 → 2880 | 2/2 → 2/2 | 0/2 → 0/2 |
| macOS 26 | 34 → 31 | 343 → 257 | 401 → 326 | 404 → 329 | 4976 → 3960 | 2/2 → 2/2 | 0/2 → 0/2 |

**带读回检查的回看**

| 平台 | 缓存检查 | 首次定位 | 开始绘制 | 绘制返回 | 原生就绪 | 延后请求 | 定位时合成中 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 54 → 43 | 61 → 49 | 70 → 56 | 70 → 56 | 2765 → 1994 | 1/1 → 1/1 | 0/1 → 0/1 |
| macOS 15 | 62 → 30 | 74 → 35 | 91 → 64 | 92 → 66 | 2585 → 2751 | 1/1 → 1/1 | 0/1 → 0/1 |
| macOS 26 | 32 → 36 | 584 → 314 | 642 → 397 | 653 → 401 | 5725 → 4629 | 1/1 → 1/1 | 0/1 → 0/1 |

**macOS 26 独立复测**

| 平台 | DNG 触发 | Film | 局部 | 整图 |
| --- | ---: | ---: | ---: | ---: |
| macOS 26 | 5927 → 5646 | 1814 → 2425 | 2300 → 2958 | 5635 → 6642 |

| 平台 | 缓存检查 | 首次定位 | 开始绘制 | 绘制返回 | 原生就绪 | 延后请求 | 定位时合成中 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| macOS 26 | 67 → 66 | 289 → 345 | 329 → 379 | 333 → 384 | 4912 → 5485 | 2/2 → 2/2 | 0/2 → 0/2 |

### 大图的写出、载入和显示

**Reader。** `tests/reader_transport_benchmark.py --large-original` 在每台 Mac 上用同一份 JPEG 解码数据和一份已去马赛克的模拟相机 RGB 分别运行 ZIP、无压缩、无压缩、ZIP。各条路径两次，分别核对 Blender 全幅 RGBA、释放后重读的像素、元数据和两套测光结果。数据为 7008×4672 的中位数，不含解码和 Film。

|系统|输入|格式|写出 ms|首次载入 ms|写出＋首次载入 ms|释放后重载 ms|文件 MiB|
|---|---|---|---:|---:|---:|---:|---:|
|15.8.3|JPEG|ZIP|2243.0|886.7|3129.7|737.1|113.3|
|15.8.3|JPEG|无压缩|1287.5|534.4|1821.9|863.3|374.8|
|15.8.3|模拟相机 RGB|ZIP|3250.4|771.0|4021.4|985.7|349.8|
|15.8.3|模拟相机 RGB|无压缩|1423.7|469.8|1893.5|424.7|374.8|
|26.7.3|JPEG|ZIP|2005.7|682.7|2688.4|592.6|113.3|
|26.7.3|JPEG|无压缩|1106.4|1357.7|2464.2|690.1|374.8|
|26.7.3|模拟相机 RGB|ZIP|2266.1|911.8|3177.9|584.3|349.8|
|26.7.3|模拟相机 RGB|无压缩|892.6|235.8|1128.4|253.8|374.8|

JPEG 从 113.3 MiB 增至 374.8 MiB，模拟相机 RGB 从 349.8 MiB 增至 374.8 MiB。macOS 26 的无压缩 JPEG 首次载入分别为 2443 和 272 毫秒，存在明显长尾。两代 Mac 的 JPEG 释放后重载都没有稳定加快。不要用写出速度代替主线程停顿。模拟相机 RGB 写出加首次载入的改善更一致。

**2439 万像素完整六节点。** [首次静止对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53095072863)中 macOS 26 在第一张 beta.25 到达适屏后等待原尺寸超时。该进程运行 494.54 秒，测试返回 -4，未得到完整帧和新版样本。这个失败没有计入成功次数，也没有证据可以把超时直接归因于内存。[macOS 15 的四个静止样本](benchmarks/1.5.1-beta.26-idle-large.csv)均通过浮点核对。按运行顺序，旧、新、新、旧开始解码分别为 181.63、4.48、4.93、4.10 秒，整图绘制为 223.88、33.54、28.53、25.04 秒。首轮多出来的约三分钟主要在请求发出前，不能归因于 File I/O 或 Film 计算。

下表另行使用 6048×4032 JPEG，在 Fit 已显示后调用插件本身的 1∶1 操作。验证一次原图解码、稳定焦点以及 Film 和 Viewer 全幅像素。两版本各两次，时间从选片计。Reader 载入和 Film 载入统计各自所有原尺寸 `_cached_image` 调用，Film 进程读取只表示后台读取输入。没有关闭内存或磁盘保护。

| 平台 | 适屏绘制 s | Reader 载入 ms | Film 载入 ms | Film 进程读取 s | Film 计算 s | 全图绘制 s | 心跳 P95 ms | 最长间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| macOS 15 | 5.085 → 4.372 | 135.784 → 191.678 | 196.763 → 158.246 | 1.231 → 0.835 | 21.117 → 18.925 | 40.223 → 34.423 | 82.400 → 68.300 | 1084.750 → 750.600 |
| macOS 26 | 6.178 → 4.061 | 240.782 → 206.572 | 180.755 → 422.058 | 1.607 → 0.890 | 26.652 → 21.345 | 48.924 → 42.432 | 73.350 → 87.900 | 2490.450 → 1458.650 |

两代 Mac 的首次旧版进程在主动放大时都不满足自动细化的内存条件，其余进程都满足。主动放大仍能完成，原生 Film 与 Viewer 摘要均逐对一致。macOS 15 全图显示中位数由 40.22 降至 34.42 秒，macOS 26 由 48.92 降至 42.43 秒。每版仅有两次，先启动的旧版同时承受了冷启动和更低的内存余量。Film 内部耗时也不同，不能把全部差值归给 Reader。macOS 26 的心跳 P95 仍从 73.35 升至 87.90 毫秒，Film 结果载入也变慢。适屏到放大的首要成本仍是原生 Film 扫描和随后的整图合成。

### 本地相机样片

真实 DNG 和 Sony ARW 只在隔离的 Linux Blender 5.3.0 中运行。临时扩展副本启用本地 LibRaw、色彩库、软件 Vulkan 以及 Mac 调度和 EXR 代码。没有上传照片、原始路径或像素摘要。每版每张各一次，先新后旧。两张文件的 Film 和 Viewer 全幅浮点像素分别一致。主机上还有间歇性测试与构建工作，单次耗时仅用于发现风险。不能把这两组时间作为 macOS 或 Windows 的结果。

| 输入 | 适屏绘制 s | 原尺寸绘制 s | 全幅 Film 计算 s | 心跳 P95 ms | 最长间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| DNG 3840×2160 | 4.42 → 9.43 | 88.00 → 97.74 | 71.28 → 75.89 | 25.20 → 33.00 | 1120.50 → 1038.20 |
| ARW 7008×4672 | 18.42 → 13.99 | 396.14 → 499.81 | 306.27 → 419.65 | 24.60 → 31.00 | 1874.30 → 1709.20 |

两张照片的全图时间都变长。新版 ARW 原图的 Reader 文件为 392972046 字节。超过提前预读的像素上限，走普通调度。最长心跳间隔中约 1.11 秒处于 Film 结果的 `catalog._cached_image` 调用，表明仍需要解决 Blender 绑定时的主线程等待。

### 结论与限制

- 兼容 Mac 的主测各有 6/6 次在适屏扫描完成前启动 Reader，均写出了无压缩原图文件。静止 JPEG 的完整预览中位数在两代 Mac 分别缩短约 1.06 和 0.54 秒。macOS 26 的心跳 P95 和最长间隔均上升。Windows 未启用这两项策略，JPEG 放大至细节的中位数也出现反向波动。
- 在补充故障注入中发现一个独立缺陷。首次预读被用户的 1∶1 请求接管后，若解码进程返回错误，原有的 30 秒退避会连同第一次正常请求一起延后。另需限制尚未被前台请求的 ZIP 文件。这两点由后续补丁处理。
- 对照采用安装包运行，归档检查由 `tests/six_node_records.py` 执行，源码包另经 `tools/verify_distribution.py` 验证。保留测试版状态，没有发布。

## 2027-01-01 · 1.5.1-beta.27 · 预读失败与显式放大

**问题。** 在 beta.26 的 `tests/original_overlap.py` 中注入预读进程失败，且在进程结束前调用 `request_actual_pixels`。因为两次请求的意图相同，`wants_decode` 返回 False，正常重试会被 30 秒保护期阻挡。另一个风险是用户快速浏览时已经完成的预读会产生无人使用的文件。旧的 2 GiB 配额只计算无压缩文件。

**修复。** `adaptive_preview.py` 在 `_Decode` 中记录预读来源，进程失败和暂存文件发布失败都作为预读未命中。正常调度器复查视口、当前意图和优先级后可以提交普通解码。普通任务连续失败仍按原逻辑退避。新增未被请求的预读限额，最多 8 个文件和 512 MiB，剩余小于 150 MiB 时停止新提示。无压缩与 ZIP 都计费，匹配的原图请求会释放相应计费，正常细化与导出不消耗该额度。若文件被外部删除，未使用的名额可能在本次会话保守保留。与 beta.26 相比安装包只改变 `adaptive_preview.py` 和 `blender_manifest.toml`。

**验证。** 安装包 SHA-256 为 `5a6df6825b47aa7e3d32f35364e428ad2ef8bfc065324010ac3e54a4a30af5ac`。与 beta.26 的 `7f3a2b596f549d5795c437d26f12d16465363ec45f667705dad100229e0cd37b` 在同一任务内配对。沿用上一节的 Blender 5.3.1、系统、六节点、测试输入与设备类型。[针对性复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53095736849)及[记录](benchmarks/1.5.1-beta.27-pipeline.csv)覆盖每平台 29 个进程，含对照，共 87 个。另有 [Mac 资源检查与放大](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53096699179)及[记录](benchmarks/1.5.1-beta.27-guard.csv)，每台各两个进程。其中增强的故障注入测试让调度器自行提交一次普通解码，再次失败后没有重复提交。窗口测试用真实解码，不注入故障。91 个进程退出码和 Python 上下文警告均为零。

12 对冷导出的 Film 浮点像素、输入、设置与解码后的 JPEG 相同，人像遮罩也一致。各平台静止、放大和平移时的 Film 和 Viewer 浮点摘要均逐对一致。缓存复用及修改后重新计算的 EXR 各自通过核对。原生引擎和授权文件继续固定校验。以下为 beta.26 → beta.27。静止 JPEG 每版各两次，放大与冷导出每种各一对。放大时间从选中照片起计，整图为完成接管。不同工作队列的耗时不可与上一节直接相减。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 19.216 → 18.499 | 61.850 → 63.690 | 38.400 → 40.200 | 524.700 → 534.300 |
| macOS 15 | 3.342 → 2.671 | 8.767 → 7.063 | 31.750 → 35.550 | 307.350 → 578.900 |
| macOS 26 | 5.614 → 6.101 | 13.999 → 13.651 | 53.650 → 51.800 | 940.600 → 724.550 |

|平台|JPEG 至细节 s|至整图 s|DNG 至细节 s|至整图 s|
|---|---:|---:|---:|---:|
| Windows | 57.511 → 52.254 | 72.093 → 66.797 | 70.649 → 54.728 | 84.690 → 74.003 |
| macOS 15 | 5.736 → 5.256 | 8.118 → 7.550 | 5.433 → 5.856 | 8.286 → 8.229 |
| macOS 26 | 8.581 → 7.924 | 13.113 → 11.996 | 8.600 → 7.342 | 12.719 → 11.307 |

|平台|JPEG 默认 s|JPEG 人像 s|DNG 默认 s|DNG 人像 s|
|---|---:|---:|---:|---:|
| Windows | 12.420 → 12.630 | 14.235 → 14.254 | 12.413 → 12.526 | 13.846 → 14.178 |
| macOS 15 | 3.060 → 1.645 | 3.469 → 3.705 | 1.655 → 1.704 | 3.059 → 3.501 |
| macOS 26 | 5.650 → 3.551 | 5.403 → 5.531 | 3.052 → 3.211 | 5.107 → 4.498 |

**大图保护。** 在 6048×4032 JPEG 上等待适屏后最多 15 秒。没有启动自动读取时才模拟一次主动放大。表中的检查包含按键前最后一次探测，内存来自插件读取的可用页数和压力状态，磁盘取最低值。时间从选中照片开始计，Film 为单次原生渲染时长。

| 系统 | 检查次数 | 可用内存 GiB | 磁盘 GiB | 解码触发方式 | 适屏 s | Reader 启动 s | Film s | 原图显示 s |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| macOS 15.8.3 | 6 | 2.88–3.00 | 43.2 | 按 Z（22.88 s） | 7.73 | 22.91 | 22.33 | 60.67 |
| macOS 26.7.3 | 6 | 2.84–2.94 | 94.9 | 按 Z（22.66 s） | 7.53 | 22.72 | 30.07 | 75.51 |

两台 Apple Silicon Mac 均采用统一内存，插件只把系统报告的空闲与非活跃页计入可用量。两次大图验证都观测到同一限制。自动细化要求约 3.29 GiB，即 768 MiB 加每像素 112 字节。两台的实际可用量都没有达到这条线，磁盘充足。首次适屏后 15 秒内均未自动开始。模拟按 Z 后，macOS 15 和 26 分别用 34 和 64 毫秒提交 Reader，距离全图显示仍需 37.80 和 52.86 秒。两者 Film、Viewer 全幅像素均与原平台 beta.26 样本一致。这提供了一条可复现的自动细化等待路径。早期 beta.25 超时没有记录相同的探针，具体触发原因仍未确定。

**判断。** 本补丁针对失败恢复与资源上限，没有修改渲染算法。普通 JPEG 静止预览在两台 Mac 上的整图时间下降，Windows 却上升。macOS 15 最长心跳间隔上升，macOS 26 首次适屏也慢了约半秒。各组样本不足以确认稳定提速。Windows 仍是软件 Vulkan。本地使用真实相机文件的对照见上一节，beta.27 的三平台使用可复现测试输入。没有发布正式版。

下一步应在可用内存略低于自动细化门槛时，分开测量已缓存图像、Film 常驻内存及 Blender 绑定峰值。优先尝试释放能重新生成的后台缓冲，再复查内存。没有降低现有保护阈值。按键后的首次可见区域与整图等待要分别记录，仍需覆盖大图连续切换、还原和色彩管理变化。

## 2027-01-01 · 1.5.1-beta.28 · 大图适屏后先准备原图，区分首次细节和完整合成

**问题与选择。** beta.27 在两台 Mac 上都观察到 6048×4032 JPEG 适屏后可用内存低于整图预算（约 3.29 GiB）。先在 beta.27 [单独停止空闲 Film 进程](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53097529698)，观察 11 秒内的[可用内存变化](benchmarks/1.5.1-beta.28-footprint.csv)。macOS 15 和 26 的最大增量约为 184 MiB 和 173 MiB，11 秒时只剩约 117 MiB 和 58 MiB。两台都没有自动升级到整图，按 Z 后还需重启 Film。这些差值包含系统其他活动，无法作为进程的独占内存。产品保留常驻 Film。

**实现。** 基线 `e58db2d`，候选 `fe730bd`。`viewer_resolution.py` 与 `adaptive_preview.py` 只在稳定适屏且未通过资源检查时尝试恢复。`catalog.py` 一次最多释放一个可重新载入的、非当前照片的干净 EXR 缓冲，最多三次，每次间隔至少 350 ms 并重新测量。可见画面、未保存修改、打包图像与链接文件均受保护。若仍不够，满足条件的六节点 JPEG 可以低优先级预读至磁盘，暂不让 Blender 载入全图。仅考虑估算超过 1200 万且不超过 3300 万像素的照片。Reader 与 Developer 需要相同解码键，采用原始曝光设置，Retouch 和 Transform 允许直接生成图块。`worker.py`、`raw_backend.py` 及 `raster.py` 传递独立像素上限，分配前检查实际文件格式、尺寸和通道。继续使用原来的资源门槛、浮点数据、发布检查和未使用缓存限额。没有改变 Film 内核、图像配方、自动黑白点或导出计算。

**环境。** 同一安装包 SHA-256 为 `2f56a8d108a0215cdf01dfb595a7e4ce6a4b5c4691de5c1f2ee5022b32a3f692`。对照 beta.27 为 `5a6df6825b47aa7e3d32f35364e428ad2ef8bfc065324010ac3e54a4a30af5ac`。Blender 5.3.1，在 Windows Server 2025 x64、macOS 15.8.3 与 26.7.3 Apple Silicon 上安装。两台 Mac 使用 Metal，Windows 使用 Mesa 25.3.6 的 llvmpipe 软件 Vulkan，无法推算独显表现。使用可复现的 JPEG 和合成 Bayer DNG。本轮未将用户的相机原片送上云端。每张照片都走 Raw Reader、Raw Developer、Retouch、Transform、Film Simulation、Auto Level。测试默认和人像配置，含 Fuji Eterna 250 与 Production 颗粒。大图预读只针对兼容 JPEG。

**测试故障。** [主测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53097968515)中 macOS 15 首次任务的 `tests/staged_detail.py` 在模拟 Windows 十秒截止时失败。可用 `t = 121.0000002` 复现，`(t + 10) - t` 为 9.999999999999986。原日志没有记录该次实际时钟值。测试改用精确可表示的起点 128，同时检查 2.5 秒和 10 秒两条边界的前后及等号，产品超时逻辑未动。macOS 15 [整套重跑](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53098875981)，不混入首次任务的任何样本。[主测记录](benchmarks/1.5.1-beta.28-pipeline.csv)按平台各 31 个进程计，包含旧版对照。另在本地 Blender 5.3.0 开发副本模拟达到三次释放上限、A → B → A 快速往返及取消后旧进程仍返回成功，验证不会发布旧文件。该补充断言未计入跨平台进程数。

### 常规六节点预览和导出

下表均为 beta.27 → beta.28。3600×2400 静止 JPEG 按旧、新、新、旧的顺序启动独立 Blender 进程。每版两次取中位数，时间从选中照片起计，心跳为测试定时器间隔，最长间隔列也是两次独立峰值的中位数。第二表在放大及平移中测量可见细节与完整 Viewer，包含从选片到触发放大的时间。第三表是 2304×1536 冷导出。放大及导出各场景各一对。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 17.080 → 17.043 | 59.372 → 59.481 | 37.800 → 37.900 | 491.950 → 579.700 |
| macOS 15 | 5.751 → 3.608 | 11.982 → 8.921 | 48.100 → 40.250 | 706.950 → 677.950 |
| macOS 26 | 4.441 → 3.617 | 11.405 → 9.258 | 56.700 → 36.250 | 480.950 → 710.350 |

|平台|JPEG 至细节 s|至整图 s|DNG 至细节 s|至整图 s|
|---|---:|---:|---:|---:|
| Windows | 26.813 → 26.543 | 41.940 → 42.101 | 27.359 → 26.943 | 42.863 → 42.388 |
| macOS 15 | 8.806 → 6.548 | 12.276 → 9.063 | 7.021 → 6.212 | 10.538 → 8.895 |
| macOS 26 | 6.001 → 5.034 | 8.721 → 7.312 | 5.950 → 5.665 | 9.463 → 8.435 |

|平台|JPEG 默认 s|JPEG 人像 s|DNG 默认 s|DNG 人像 s|
|---|---:|---:|---:|---:|
| Windows | 12.020 → 11.763 | 10.636 → 10.818 | 9.979 → 9.588 | 10.696 → 10.693 |
| macOS 15 | 4.607 → 2.478 | 4.033 → 4.113 | 1.861 → 2.016 | 3.804 → 4.442 |
| macOS 26 | 4.579 → 2.140 | 4.975 → 4.727 | 2.223 → 2.431 | 3.971 → 4.031 |

主测归档的 93 个进程退出码与 Python 上下文警告均为零。12 对冷导出的 Film 输入、设置、全幅浮点摘要和解码后的 JPEG 均相同，人像遮罩相同。静止视口与放大平移的 Film 和 Viewer 全幅浮点摘要分别逐对相同，缓存复用与修改后回退的 EXR 通过核对。49 个原生 Film 引擎、数据及许可文件的组合摘要与既有基准相同。

常规预览中两台 Mac 的完整 JPEG 预览中位数下降。Windows 约为 59 秒，变化很小。Windows 和 macOS 26 的最长心跳间隔中位数增加。macOS 15 的 DNG 人像冷导出从 3.804 增至 4.442 秒。常规视口仅 864 万像素，未进入新增的大图分支。这几组增减都不能作为大图策略的直接收益或代价。

### 6048×4032 JPEG 的实际可用内存与受控比较

[大图任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53098043527)包含[系统原值](benchmarks/1.5.1-beta.28-guard.csv)与[限制可用量](benchmarks/1.5.1-beta.28-reserve.csv)。使用系统原值时，先跑的新版都处在整图门槛以下，只自动准备磁盘文件。后跑的旧版都已有充足内存，直接自动合成整图。缺失的 Z 表示没有按键，缺失的写好时间表示未走磁盘预读分支。除 Z 至首块外，时间均从选片开始。按键前测试还会额外探测一次资源。无法把两次总耗时之差归因于版本。

| 系统 | 版本 | 可用内存 GiB | 适屏 s | 原图写好 s | 按 Z s | Z 至首块 s | 全图 s | Reader 载入 ms | 最长心跳间隔 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 15 | 28 | 2.91–3.00 | 7.037 | 9.472 | 22.141 | 1.728 | 59.496 | 1468.6 | 1608.4 |
| 15 | 27 | 4.31–4.35 | 4.954 | — | — | — | 33.993 | 190.5 | 1004.2 |
| 26 | 28 | 2.75–2.87 | 4.175 | 5.934 | 19.265 | 0.770 | 38.750 | 483.4 | 515.9 |
| 26 | 27 | 3.83–3.83 | 2.721 | — | — | — | 20.503 | 94.9 | 489.0 |

**受控放大。** 测试把内存读数限制为实际可用量与 3 GiB 中较小者，没有占用额外内存。其余系统负载、缓存和压力未固定。停留组在适屏后等待 15 秒再按 Z，这是测试动作。提前组在新版首次观察到已提交但尚未发布的预读后按 Z，旧版在适屏就绪约一秒后按 Z。提交至文件发布区间含任务启动和调度，无法证明按键时解码器正在计算。两组都核对每张原图只提交一次解码。[提前放大](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53098557536)有[独立记录](benchmarks/1.5.1-beta.28-during-read.csv)。每个平台又[交换执行顺序](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53098998098)，分别存档[停留](benchmarks/1.5.1-beta.28-reserve-reverse.csv)与[提前放大](benchmarks/1.5.1-beta.28-during-read-reverse.csv)。27、28 代表对应测试版。每格均按旧版 → 新版排列。

首块为当前视口首次完成图块绘制调用的时刻，全图为完成合成的原尺寸 Viewer 绘制回调。两者都不测显示器实际扫描输出。首块可能仍沿用适屏版 Auto Level，不能用首块替代完整画质校验。

| 系统 | 操作 | 先运行 | Z 至首块 s | 选片至首块 s | Z 至全图 s | 选片至全图 s | 最长心跳间隔 ms |
|---|---|---|---:|---:|---:|---:|---:|
| 15 | 停留 | 27 | 2.345 → 0.641 | 24.260 → 19.602 | 46.061 → 33.089 | 67.976 → 52.050 | 803.3 → 2012.8 |
| 15 | 停留 | 28 | 2.228 → 1.265 | 20.610 → 21.202 | 41.174 → 37.303 | 59.556 → 57.240 | 2280.1 → 960.7 |
| 15 | 停留 | 中位数 | 2.286 → 0.953 | 22.435 → 20.402 | 43.618 → 35.196 | 63.766 → 54.645 | 1541.7 → 1486.8 |
| 15 | 提前 | 27 | 2.325 → 1.546 | 9.807 → 7.372 | 42.173 → 31.747 | 49.655 → 37.572 | 3509.2 → 2760.8 |
| 15 | 提前 | 28 | 1.799 → 2.512 | 7.432 → 10.262 | 33.407 → 45.155 | 39.040 → 52.904 | 723.7 → 2998.8 |
| 15 | 提前 | 中位数 | 2.062 → 2.029 | 8.619 → 8.817 | 37.790 → 38.451 | 44.347 → 45.238 | 2116.4 → 2879.8 |
| 26 | 停留 | 28 | 2.203 → 1.994 | 22.645 → 25.814 | 45.739 → 44.184 | 66.182 → 68.003 | 1186.3 → 2289.0 |
| 26 | 停留 | 27 | 2.817 → 0.571 | 24.784 → 20.359 | 39.754 → 32.313 | 61.721 → 52.102 | 779.0 → 6488.7 |
| 26 | 停留 | 中位数 | 2.510 → 1.282 | 23.714 → 23.087 | 42.747 → 38.248 | 63.951 → 60.053 | 982.6 → 4388.9 |
| 26 | 提前 | 28 | 1.189 → 1.820 | 5.638 → 7.276 | 28.760 → 30.463 | 33.209 → 35.920 | 734.6 → 1004.2 |
| 26 | 提前 | 27 | 2.478 → 1.948 | 10.569 → 7.435 | 45.748 → 41.240 | 53.839 → 46.727 | 2565.6 → 1015.7 |
| 26 | 提前 | 中位数 | 1.833 → 1.884 | 8.104 → 7.356 | 37.254 → 35.852 | 43.524 → 41.323 | 1650.1 → 1010.0 |

**拆分主线程等待。** 反序复测在 `catalog._cached_image` 内分别记录 `ensure_cache_pixels` 与 `decode_metadata`。每项选同一轮中载入最慢的原尺寸 Reader 调用，内部时间已计入载入总耗时。像素检查可能触发 Blender 实际载入 EXR。Film 计算为单次原生渲染墙钟时间，最后一列从主线程处理完 Film 结果起计，包含 Blender 合成和绘制等待。

| 系统 | 操作 | 版本 | Reader 载入 ms | 像素检查 ms | 元数据 ms | Film 载入 ms | Film 计算 s | Film 完成至 Viewer s |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 15 | 停留 | 28 | 910.4 | 908.3 | 0.4 | 108.1 | 21.422 | 10.609 |
| 15 | 停留 | 27 | 286.2 | 282.2 | 0.3 | 203.0 | 26.531 | 8.505 |
| 15 | 提前 | 28 | 852.3 | 847.5 | 1.2 | 213.5 | 25.410 | 9.368 |
| 15 | 提前 | 27 | 234.5 | 230.7 | 0.6 | 240.8 | 22.024 | 6.754 |
| 26 | 停留 | 27 | 452.9 | 448.4 | 0.7 | 219.8 | 22.071 | 9.584 |
| 26 | 停留 | 28 | 212.9 | 209.4 | 0.3 | 205.4 | 20.821 | 7.308 |
| 26 | 提前 | 27 | 486.8 | 481.0 | 0.7 | 176.4 | 29.926 | 8.677 |
| 26 | 提前 | 28 | 267.0 | 262.2 | 0.7 | 328.3 | 24.645 | 11.712 |

**结论与后续。** 7 份 CSV 共 115 个进程，含对照、复测和两次旧版内存诊断。归档记录的退出码与 Python 上下文警告数均为零。10 对大图测试的完整 Film 与 Viewer 全幅浮点摘要在各自平台上均与旧版和该平台诊断参考一致。初次失败的 macOS 15 任务另见上文。没有发布正式版。

1. 预读完成后，四对受控测试中按键至首块及按键至整图均缩短。macOS 15、26 的按键至首块中位数分别下降约 58% 与 49%。提前放大的四对结果受执行顺序影响，先跑者均更慢。新版从按键至文件可用仍需约 0.91 至 1.52 秒。每个系统每种情形只有两个样本，无法断言稳定提速。时间从选片算起时部分样本仍慢于旧版。
2. 反序复测中，Reader 载入的主要时间花在检查并载入像素，元数据读取均小于 1.3 ms。macOS 26 停留组首轮新版最长心跳间隔 2289 ms 与图片载入重叠约 2016 ms。另一次反序新版出现 6488.7 ms 心跳间隔，期间没有绘制回调，两端均检测到 Blender COMPOSITE 活动。此时已完成 Reader 绑定，处在已提交 Film 至处理完 Film 结果的时间段内，监测到的测试函数只占约 7 ms。无法仅凭该记录区分 GPU 同步、内存压力、Blender 内部等待或测试机调度，心跳间隔也不等同于键鼠响应时间。
3. 下一步应独立验证首块可见后推迟 Reader 整图绑定与中间合成，记录按键、平移输入到下一次绘制的时延，并同步采集系统内存压力和 Metal 等待。针对预读尚未完成的放大，研究从同一次解码先交付可见区域及足够的边缘像素。需要保留全局曝光、颗粒坐标、自动黑白点、色彩管理和原图缓存的完整性检查。当前没有验证这两种方案。

## 2027-01-01 · 1.5.1-beta.29 · 已绘制首块后延迟 Reader 绑定

**现象。** beta.28 的 6048×4032 JPEG 已经能从适屏预读复用全精度 EXR。放大后，插件仍会在 Film 整图扫描前绑定新的 Reader。Blender 可在等待 Film 时合成一次中间整图。上轮最慢心跳间隔为 6.49 秒，发生在原生扫描提交之后，单次计时不能确定根因。

**选择。** 提交 `2cf35fa`。在单窗口、单视口、兼容的六节点 Mac JPEG、实际面积大于 2400 万且不超过 3300 万像素、首块已绘制、之前的串行平移已交付且有足够内存时，`viewport_tile.defer_painted` 让原来的 Film 进程直接读取刚准备好的全精度 EXR。此时保留放大后的代理和图块。`film_preview._warm_fit` 对这条路径独立检查原尺寸开销，按实际面积标记重负载会话。原有自动适屏门槛和并发进程限制不变。`adaptive_preview.publish_native` 核对照片选择序号、EXR 与源文件、节点、视口、曝光、控制项及 Film 配方。在一次回调中更新 Reader 与 Film，交给 Blender 做最终合成。首块没画出、工作进程已退出或条件不满足则走普通绑定。这会把两次文件载入集中到最终交接阶段。

**方法。** [Windows 与两代 Mac](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53100112657)，[常规六节点记录](benchmarks/1.5.1-beta.29-pipeline.csv)。同一份安装包 SHA-256 为 `dd469061b7e9bb02a8e13650d163d411e3892d158439459fe5b0cde9c81cb232`，上版为 `2f56a8d108a0215cdf01dfb595a7e4ce6a4b5c4691de5c1f2ee5022b32a3f692`。与 beta.28 同样使用 Blender 5.3.1，Windows Server 2025 x64 为 Mesa llvmpipe 软件 Vulkan，macOS 15.8.3 和 26.7.3 为 Apple Silicon Metal。测试顺序为 Raw Reader、Raw Developer、Retouch、Transform、Film Simulation、Auto Level。常规用 3600×2400 的 JPEG 与合成 Bayer DNG，冷导出用 2304×1536，含人像及 Fuji Eterna 250 Production 颗粒。没有将用户相机原片传给测试机。

### 大图从按 Z 到原尺寸接管

[首次配对](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53100088384)、[交换顺序](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53100248860)、[平移对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53100321351)和[全部大图记录](benchmarks/1.5.1-beta.29-handoff.csv)。测试限制可用内存读数上限为 3 GiB，没有额外占用内存。停留组适屏后等 15 秒，提前组两版均在主机观察到 JPEG 预读已提交但文件尚未发布时按 Z。每版每种情况两次。先运行列的 28 与 29 对应版本。每格均按 beta.28 → beta.29，时间单位为秒，心跳间隔为毫秒。首块指当前视口第一次图块绘制调用返回。全图指原尺寸合成 Viewer 的匹配绘制回调。均不计显示器扫描延迟。

| 系统 | 操作 | 先运行 | Z 至首块 s | 选片至首块 s | Z 至全图 s | 选片至全图 s | 心跳 P95 ms | 最长间隔 ms |
|---|---|---|---:|---:|---:|---:|---:|---:|
| 15 | 停留 | 28 | 1.702 → 0.422 | 22.063 → 18.785 | 37.453 → 21.621 | 57.814 → 39.984 | 48.8 → 28.1 | 890.5 → 849.3 |
| 15 | 停留 | 29 | 0.686 → 1.688 | 20.105 → 23.412 | 33.233 → 30.660 | 52.653 → 52.383 | 49.0 → 32.7 | 511.4 → 1442.6 |
| 15 | 停留 | 中位数 | 1.194 → 1.055 | 21.084 → 21.099 | 35.343 → 26.140 | 55.233 → 46.184 | 48.9 → 30.4 | 701.0 → 1145.9 |
| 15 | 提前 | 28 | 2.553 → 1.891 | 9.955 → 7.446 | 36.618 → 24.225 | 44.020 → 29.781 | 65.9 → 43.7 | 607.3 → 833.4 |
| 15 | 提前 | 29 | 1.247 → 1.707 | 5.411 → 7.444 | 27.248 → 24.238 | 31.413 → 29.975 | 62.3 → 35.7 | 677.6 → 1518.5 |
| 15 | 提前 | 中位数 | 1.900 → 1.799 | 7.683 → 7.445 | 31.933 → 24.231 | 37.716 → 29.878 | 64.1 → 39.7 | 642.5 → 1176.0 |
| 26 | 停留 | 28 | 1.938 → 0.476 | 24.526 → 19.271 | 38.274 → 20.153 | 60.862 → 38.948 | 71.9 → 33.2 | 1609.2 → 1892.6 |
| 26 | 停留 | 29 | 0.914 → 2.416 | 21.480 → 26.277 | 43.176 → 40.908 | 63.742 → 64.770 | 79.6 → 41.0 | 1257.6 → 3333.4 |
| 26 | 停留 | 中位数 | 1.426 → 1.446 | 23.003 → 22.774 | 40.725 → 30.530 | 62.302 → 51.859 | 75.8 → 37.1 | 1433.4 → 2613.0 |
| 26 | 提前 | 28 | 2.528 → 2.079 | 9.726 → 6.929 | 41.151 → 26.483 | 48.349 → 31.332 | 88.0 → 44.1 | 1380.5 → 1128.4 |
| 26 | 提前 | 29 | 1.518 → 2.283 | 6.186 → 11.409 | 33.863 → 29.243 | 38.531 → 38.369 | 72.7 → 42.2 | 864.2 → 1598.5 |
| 26 | 提前 | 中位数 | 2.023 → 2.181 | 7.956 → 9.169 | 37.507 → 27.863 | 43.440 → 34.850 | 80.3 → 43.2 | 1122.3 → 1363.5 |

**工作重叠。** 下表按场景汇总两次采样次数，其他列用中位数。Film 计算是原生调用的墙钟时长。忙采样表示从已绘首块且全图任务已提交到主机观察到完成文件期间，20 ms 定时器回调看到 COMPOSITE 活动的次数。计数受定时器实际频率影响，不能换算成占用时长。两版的 Reader 载入分别发生在整图提交前与结果交接时。

| 系统 | 操作 | 合成忙采样数 / 总数 | Film 的整图计算 s | 收到结果至绑定结束 s | 绑定结束至 Viewer s | Reader 载入 ms |
|---|---|---|---:|---:|---:|---:|
| 15 | 停留 | 1515/1568 → 0/1147 | 23.494 → 10.364 | 0.162 → 0.982 | 7.077 → 11.446 | 593.0 → 727.7 |
| 15 | 提前 | 1287/1336 → 0/1016 | 19.374 → 8.847 | 0.209 → 1.072 | 6.914 → 10.290 | 268.7 → 811.5 |
| 26 | 停留 | 1236/1268 → 0/1220 | 25.643 → 12.324 | 0.280 → 2.063 | 9.119 → 12.375 | 974.0 → 1693.5 |
| 26 | 提前 | 1351/1373 → 0/1107 | 24.287 → 10.308 | 0.308 → 1.220 | 7.572 → 12.044 | 339.2 → 871.2 |

在不含平移的八对大图测试中，整图扫描时观察到 Blender 正在合成的采样从 5389/5545 降至 0/4490。八对的放大至完整预览时间都缩短。Mac 26 停留和提前两组的中位数分别减少约 25% 和 26%。首块在八对中有四对较慢，恰好都是先跑新版的组。新逻辑在绘出首块之后才生效，无法据此判断首块提速。选片至整图也有一次变慢。

交接仍有问题。四组的心跳 P95 都下降，但最长间隔的中位数都上升。Mac 26 停留组最长一次达到 3333.4 ms，与 Reader 载入 2164.9 ms 重叠，其中 2087.2 ms 用于加载或检查像素。两次载入和最终合成会把等待集中到最后。心跳间隔包括系统等待，无法全部归因于代码，也不代表每次鼠标操作的实际时延。

**平移。** 用 Blender 自己的图像编辑器操作往返两次，观察视口中心第一次实际移动的 POST_PIXEL。每次平移量为正负 12 个代理图像像素。调用至绘制从发起操作算起，预定至绘制还包含定时器调度误差与前次输入积压。操作和绘制列为四次的中位数，另列最慢一次。该实验只能说明画面移动的响应，无法验证新视野全部像素已经高清，也不能取代物理鼠标端到端测试。

| 系统 | 先运行 | 操作调用 ms | 调用至绘制 ms | 预定至绘制 ms | 最慢一次预定至绘制 ms | 计算期合成忙采样数 / 总数 |
|---|---|---:|---:|---:|---:|---:|
| 15 | 29 | 0.1 → 0.1 | 2.9 → 2.1 | 69.5 → 77.6 | 87.3 → 541.7 | 606/622 → 0/396 |
| 26 | 28 | 0.4 → 0.1 | 13.6 → 1.5 | 82.2 → 25.9 | 91.2 → 76.2 | 579/613 → 0/471 |

Mac 26 在该对测试中的最长心跳间隔从 7118.1 ms 缩短至 1911.7 ms。Mac 15 从 4277.2 ms 缩短至 1187.1 ms，但新版第三次平移从调用到画面移动等了 519.1 ms。单组四次移动不足以证明持续平移一定更流畅。

### 常规预览及冷导出

静止 JPEG 每版两次，按旧、新、新、旧运行后取中位数。第二表从选片计时，含用户放大前的等待。放大和平移、默认和人像冷导出每类各一对。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 10.882 → 11.102 | 43.990 → 44.420 | 37.800 → 37.900 | 748.550 → 565.750 |
| macOS 15 | 4.008 → 3.822 | 10.199 → 9.037 | 44.450 → 41.150 | 518.500 → 564.750 |
| macOS 26 | 3.729 → 3.216 | 9.312 → 8.092 | 42.050 → 33.200 | 432.850 → 547.150 |

|平台|JPEG 至细节 s|至整图 s|DNG 至细节 s|至整图 s|
|---|---:|---:|---:|---:|
| Windows | 28.930 → 27.843 | 45.973 → 43.770 | 28.081 → 32.443 | 43.984 → 48.226 |
| macOS 15 | 6.282 → 6.124 | 9.144 → 9.143 | 6.065 → 6.996 | 8.795 → 10.226 |
| macOS 26 | 5.509 → 5.270 | 7.879 → 8.282 | 5.396 → 5.263 | 8.354 → 8.067 |

|平台|JPEG 默认 s|JPEG 人像 s|DNG 默认 s|DNG 人像 s|
|---|---:|---:|---:|---:|
| Windows | 12.593 → 12.679 | 14.469 → 14.233 | 13.535 → 13.462 | 14.161 → 14.348 |
| macOS 15 | 4.023 → 2.727 | 4.464 → 4.055 | 1.811 → 1.949 | 3.287 → 4.002 |
| macOS 26 | 3.197 → 1.454 | 3.463 → 3.916 | 1.629 → 1.876 | 3.168 → 2.981 |

普通图尺寸不触发新增分支。常规结果有升有降，例如 Windows 的 DNG 选片至完整预览从 43.984 增到 48.226 秒，macOS 15 从 8.795 增到 10.226 秒。不能把这些波动当成新调度机制的效果。

本节记录 96 个常规进程和 20 个大图进程，包含对照。12 对冷导出的输入、参数、Film、解码后 JPEG 像素和适用的人像蒙版摘要在各自平台上逐对一致。大图的 10 对完整 Film 与 Viewer 浮点摘要也都和同平台 beta.28 参考一致。各大图进程均只解码一次原图、提交一次整图 Film、绑定一次 Reader。归档记录中的退出码和 Python 上下文警告数均为零。

**发现的新问题。** 上述测试没有在原生扫描执行期间缩回适屏。代码复查和针对性测试发现快速往返会重复提交，修复和补测见下一节。

## 2027-01-01 · 1.5.1-beta.30 · 渲染期间快速往返适屏与 1∶1

**复现。** beta.29 将大图的首块和进行中的整图扫描关联。此时若按 Z 回适屏、经过一次调度轮询再按 Z 放大，原来的 `viewport_tile.poll` 看到缩小就清掉图块。`_NativeFit.invalidated` 随即把同一照片的请求也判为失效。若设备已进入原生渲染，旧计算可能需要完全结束，此后还要再次提交全图。原来的单步缩回测试只检查最后处于适屏时拒绝发布，未经过中间轮询。新增 `tests/staged_detail.py` 的跨轮询检查在 beta.29 的本地副本复现失败。

**改动。** 提交 `83c6bf9`。只在同一视口、同一张照片已有有效首块及其对应的原生扫描时，缩回后才允许暂存 1.5 秒。清除平移需求并隐藏旧图块，不发起另一条计算。期限按单调时钟首次观察到缩回时固定，反复轮询不能续期。缩回时完成的结果仍不强行绑定。再次放大时复查图像、签名、控制项和文件。过期、离开视口、换图、撤销、调整参数或原图被替换都会走清理和普通请求流程。本次改动与 beta.29 的安装包相比只涉及 `viewport_tile.py` 和版本清单。

**验证。** 候选安装包 SHA-256 为 `9a9eba8c871442ecb2fef50e3480ded64809f40b5a154fc7a2f5c988713bef44`，对照为 beta.29 的 `dd469061b7e9bb02a8e13650d163d411e3892d158439459fe5b0cde9c81cb232`。同上节的 Blender 5.3.1、平台、输入和六节点。Windows 仍用软件 Vulkan。[三平台安装包对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53100824093)和[进程记录](benchmarks/1.5.1-beta.30-pipeline.csv)。另见[原生渲染期间的往返窗口测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53100933285)和[记录](benchmarks/1.5.1-beta.30-return.csv)。

**操作方法。** 6048×4032 JPEG，继续使用 3 GiB 的测试读数上限。在预读任务已提交但文件尚未发布时放大，确认首块已经绘制，且工作进程已取得 `native-claim`，随后缩回适屏，从按键起等待至少 350 ms 并确认处于适屏，再按 Z 回原尺寸。原生渲染权标记表明该请求已进入不可随意取消的阶段，不直接测量 GPU 的开始和结束时间。下表每台每版一次。首块重绘只记录同一图块再次调用绘制，横线表示没有观察到复用。整图等待从第二次放大开始，最后核对还原中心、Film 和 Viewer 全幅浮点摘要。

| 系统 | 版本 | 两次按键间隔 s | Reader 解码次数 | 原尺寸 Film 提交次数 | 重用同一图块 ms | 再放大至完整预览 s | 最长心跳间隔 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| 15 | 30 | 0.606 | 1 | 1 | 753.5 | 26.541 | 1908.5 |
| 15 | 29 | 0.400 | 1 | 2 | — | 27.551 | 558.6 |
| 26 | 29 | 0.403 | 1 | 2 | — | 35.170 | 1606.6 |
| 26 | 30 | 0.400 | 1 | 1 | 5.1 | 16.103 | 1094.2 |

两个系统均在 beta.29 观察到同一张照片的整图提交两次，在 beta.30 各一次。Mac 26 等待时间缩短约 54%，Mac 15 缩短约 4%。Mac 15 从第一次放大开始计算则从 30.441 秒增至 30.696 秒。Mac 26 先跑旧版，Mac 15 先跑新版。每台只有一对数据，无法外推典型耗时。

Mac 15 新版第二次放大后约 58 ms 已经读到原尺寸的视口比例，约 753 ms 才记录到同一图块的绘制调用。期间有一次 706.5 ms 的心跳间隔，两端均未观察到合成活动。该进程的最长间隔为 1908.5 ms，与最终 Reader、Film 两次载入重叠约 1727 ms。Mac 26 新版 5.1 ms 是图块绘制调用的时间，不等于显示器输出延迟。这两台都只验证了返回时扫描尚未结束的情况。若在适屏期间计算已完成，仍会放弃该次绑定，再次放大可能重算。

### 快速返回修复前后的常规六节点

下表为 beta.29 → beta.30。与上一节一样，静止 JPEG 表示每版两次的中位数，放大及冷导出每种情形各一对。不同任务的机器调度与缓存状态不相同，不跨任务拼接耗时。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 12.662 → 10.147 | 41.124 → 41.186 | 40.100 → 40.900 | 537.100 → 1063.150 |
| macOS 15 | 3.037 → 2.347 | 6.855 → 5.785 | 42.150 → 33.050 | 307.750 → 433.300 |
| macOS 26 | 6.445 → 3.863 | 15.657 → 10.063 | 45.650 → 45.850 | 898.100 → 685.150 |

|平台|JPEG 至细节 s|至整图 s|DNG 至细节 s|至整图 s|
|---|---:|---:|---:|---:|
| Windows | 51.970 → 52.126 | 66.441 → 66.393 | 71.360 → 52.749 | 84.209 → 70.000 |
| macOS 15 | 3.786 → 4.121 | 5.712 → 5.526 | 4.082 → 4.054 | 5.510 → 5.501 |
| macOS 26 | 6.591 → 6.564 | 10.351 → 10.024 | 6.273 → 6.362 | 10.137 → 10.285 |

|平台|JPEG 默认 s|JPEG 人像 s|DNG 默认 s|DNG 人像 s|
|---|---:|---:|---:|---:|
| Windows | 11.996 → 12.104 | 13.944 → 13.844 | 12.037 → 11.945 | 13.844 → 13.767 |
| macOS 15 | 2.520 → 1.239 | 2.607 → 2.575 | 1.246 → 1.297 | 2.510 → 2.243 |
| macOS 26 | 4.140 → 2.346 | 6.327 → 5.847 | 2.399 → 2.865 | 4.445 → 4.649 |

**验收。** 本节 96 个常规进程和四个大图进程全部通过。三平台各四对冷导出的 Film 和 JPEG 像素、参数、输入及适用的人像蒙版摘要分别一致。新旧版大图的 Film、Viewer 全幅浮点摘要与各自系统上一节的参考一致。复用导出还检查了调整电平或曝光后的 EXR 与全新计算结果。两节合计四份 CSV、216 个进程，含对照。归档记录没有非零退出码或 Python 上下文警告。Film 引擎、着色器、数据等 49 个随附文件的组合摘要保持不变。没有发布正式版。

**限制与后续。** 新路径只在部分 Mac 大图放大场景生效。Windows 常规 JPEG 完整预览中位数为 41.124 → 41.186 秒，最长心跳间隔中位数为 537.1 → 1063.2 ms。普通尺寸有涨有跌，不能据此归因于大图路径。软件 Vulkan 的数据不能代表 Windows 独显。优先研究如何让主线程避免在同一轮连续载入两份大图，分别统计首次图块、最终交接时的输入响应和合成完成时间。若扫描在适屏期间结束，检查能否只保留经过验证的结果引用，避免临近完成时重算。必须保留切图、文件变更、调参、撤销、色彩管理和内存压力下的失效检查。

## 2027-01-01 · 1.5.1-beta.31 · 推迟 Reader 像素读取，保留适屏期间完成的整图

**原因。** 上版在等待整图渲染时已经可以浏览局部，但交接时主线程仍同步读取 Reader 和 Film 两张大图。独立 Blender 实验发现，仅避开 `Image.size` 还不够，给合成节点的 `image` 直接赋值也会触发读取。再现用的 Linux 软件 Vulkan 环境放宽了首块和热进程时限，只用于定位。Reader 从 1462.95 降到 3.04 ms，心跳最大间隔仍有约 2.43 秒，全幅 Film 和 Viewer 的浮点摘要分别一致。

**改动。** 提交 `72e9cfa`，测量补充 `5f9d785`。仅在已有 Mac 延后接管路径、相同六节点原图、无 Retouch 或 Transform 实质调整、完整 EXR 已由 Film 读取时使用已验证的几何信息。`catalog` 保存有上限的会话尺寸记录，按文件、ID、缓存键和色彩属性复查。无效记录进入常规恢复流程。`adaptive_preview` 将三个已核实的节点先绑定到新建的占位 ID，只重映射这个临时 ID，异常时还原。占位图不用于计算。工程载入清空提示，导出和实际取像素继续完整读取。`viewport_tile` 和 `film_preview` 允许缩回适屏的剩余 1.5 秒窗口内复用已经结束的任务，重新放大需复核同一照片与参数。没有新增 Film 算法、后台进程或用户选项。

**平台。** 候选 SHA-256 为 `1b4041f4490bc53eeb98d7b60b43f9d12870cb65d8c3bf1ade7926764ca0e062`，对照 beta.30 为 `9a9eba8c871442ecb2fef50e3480ded64809f40b5a154fc7a2f5c988713bef44`。GitHub 托管 Windows Server 2025 x64 使用 Mesa llvmpipe 软件 Vulkan，macOS 15.8.3 和 26.7.3 使用 Apple Silicon 虚拟机的 Metal。均为 Blender 5.3.1 新配置安装。使用生成的 JPEG、Bayer DNG 和仓库人像夹具，不上传用户原片。常规工作流为 Raw Reader → Raw Developer → Retouch → Transform → Film Simulation → Auto Level。3600×2400 窗口测试的静止 JPEG 每版两次取中位数，放大来自选中照片到绘制的时间。2304×1536 冷导出计渲染至写入和元数据，排除安装和启动，各种输入各一对。以下各表均为 beta.30 → beta.31。

### 大图交接及用户操作

[停留与往返 A](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53102999833)、[反序 B](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53103071248)、[平移](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53103151315) · [24 个进程的时序和摘要](benchmarks/1.5.1-beta.31-reader.csv)。6048×4032 JPEG，在测试进程中将空闲内存判断的可用读数限制到最多 3 GiB，没有额外占用这些内存。停留组在适屏 15 秒后放大。往返、平移组在后台读取过程中按 Z。每个系统每个动作均有一对先测新版和一对先测旧版。每行两版使用同一任务和输入，避免把不同机器当作一对。

Reader 读取取原图缓存调用的最大耗时，交接回调从主机看到整图完成到 Film 绑定结束。提前回落的 Reader 会在交接回调前就已读完。首表对各进程取中位数，最右一列另列最大值。心跳目标间隔为 20 ms。平移测到视口中心变化，不能代表新区域所有细节都已完成。

| 系统 | 样本对数 | Reader 读取 ms | Film 读取 ms | 交接回调 ms | 结果就绪至全图 s | 心跳 P95 ms | 最长间隔 ms | 最慢间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 6 | 946.4 → 3.3 | 320.4 → 150.7 | 1213.6 → 197.0 | 11.452 → 9.598 | 37.6 → 45.7 | 1299.7 → 889.8 | 2275.9 → 2871.5 |
| 26 | 6 | 1175.5 → 21.1 | 205.6 → 186.7 | 1502.3 → 274.7 | 13.074 → 13.569 | 42.9 → 44.5 | 1873.5 → 2137.0 | 2359.7 → 7070.2 |
| 合计 | 12 | 1113.0 → 7.7 | 216.4 → 160.0 | 1407.9 → 206.7 | 12.627 → 11.965 | 41.8 → 44.5 | 1608.2 → 1654.5 | 2359.7 → 7070.2 |

| 系统 | 动作 | 先测 | 放大至首块 s | 放大至整图 s | 选片至整图 s | 交接回调 ms | 结果就绪至全图 s | 最长间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 停留 | 30 | 1.170 → 0.302 | 20.883 → 15.626 | 40.683 → 34.194 | 1119.6 → 192.1 | 10.479 → 9.136 | 1218.0 → 888.9 |
| 15 | 停留 | 31 | 1.021 → 5.774 | 25.280 → 44.414 | 45.080 → 65.390 | 1307.6 → 162.2 | 12.064 → 7.504 | 1381.4 → 2871.5 |
| 15 | 往返 | 30 | 2.606 → 1.343 | 28.812 → 19.623 | 36.707 → 23.948 | 1533.7 → 207.1 | 13.315 → 10.060 | 1649.3 → 558.0 |
| 15 | 往返 | 31 | 1.986 → 2.093 | 21.960 → 31.715 | 27.170 → 39.359 | 521.0 → 202.0 | 10.841 → 15.032 | 624.9 → 2270.9 |
| 15 | 平移 | 30 | 2.486 → 2.701 | 38.244 → 23.345 | 45.298 → 28.572 | 2140.1 → 227.3 | 15.020 → 7.690 | 2275.9 → 890.6 |
| 15 | 平移 | 31 | 2.183 → 1.959 | 24.251 → 23.498 | 31.720 → 29.898 | 794.1 → 167.1 | 10.274 → 11.529 | 890.2 → 794.5 |
| 26 | 停留 | 30 | 1.626 → 0.718 | 26.522 → 27.029 | 47.882 → 46.703 | 1528.8 → 312.5 | 9.645 → 14.163 | 1817.5 → 1580.4 |
| 26 | 停留 | 31 | 0.538 → 10.527 | 24.463 → 43.429 | 44.075 → 65.143 | 1818.9 → 167.0 | 12.645 → 9.298 | 1929.6 → 7070.2 |
| 26 | 往返 | 30 | 2.673 → 1.803 | 32.208 → 22.485 | 40.593 → 27.007 | 1820.6 → 206.3 | 13.833 → 12.401 | 2359.7 → 1054.1 |
| 26 | 往返 | 31 | 1.847 → 2.205 | 22.385 → 29.264 | 27.375 → 36.194 | 1184.5 → 236.8 | 12.609 → 12.976 | 1567.2 → 1728.5 |
| 26 | 平移 | 30 | 2.303 → 2.761 | 31.056 → 47.337 | 37.679 → 53.130 | 1340.0 → 1180.1 | 14.506 → 19.470 | 1471.3 → 3550.6 |
| 26 | 平移 | 31 | 1.568 → 3.210 | 27.249 → 39.828 | 32.407 → 48.614 | 1475.8 → 366.8 | 13.504 → 15.926 | 2086.9 → 2545.5 |

| 系统 | 先测 | 返回至同一图块 ms | 返回至整图 s | 整图请求次数 |
| --- | ---: | ---: | ---: | ---: |
| 15 | 30 | 1050.9 → 11.3 | 24.582 → 16.780 | 1 → 1 |
| 15 | 31 | 10.8 → 40.9 | 18.400 → 27.909 | 1 → 1 |
| 26 | 30 | 1146.9 → 8.3 | 27.832 → 19.192 | 1 → 1 |
| 26 | 31 | 12.9 → 1433.7 | 19.041 → 25.455 | 1 → 1 |

| 系统 | 先测 | 平移调用至绘制 ms | 预定至绘制 ms | 最慢平移 ms | 就绪至下一次心跳 ms | 就绪至下一次绘制 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 30 | 2.3 → 3.0 | 56.2 → 33.2 | 301.6 → 81.7 | 2253.8 → 887.6 | 2196.7 → 862.4 |
| 15 | 31 | 1.9 → 4.3 | 33.9 → 53.6 | 76.1 → 100.3 | 873.8 → 785.6 | 842.6 → 761.2 |
| 26 | 30 | 8.8 → 2.7 | 64.4 → 41.8 | 880.3 → 71.8 | 1447.9 → 3492.9 | 1387.9 → 3114.2 |
| 26 | 31 | 2.8 → 5.4 | 39.0 → 64.3 | 56.6 → 1573.9 | 2040.5 → 2536.2 | 1858.7 → 2435.4 |

**结果。** 12 对都有且仅有一次原图解码、一次整图扫描和一次绑定。10 次推迟读取，Reader 在缓存、绑定和 Film 结束时均未驻留，但到完整 Viewer 帧绘制前已有像素。10 次的 Reader 调用都变快。计入两次回落后放大到首块中位数 1.917 → 2.149 秒，放大到整图 25.901 → 28.147 秒，只有 5 对整图更快。整图就绪至下一次实际绘制的四对平移只有两对变快。Mac 15 和 26 分别有一次停留组错过原 2.5 秒时限，Reader 用了 2747.6 和 6611.3 ms，按 Z 至首块分别 5.774 和 10.527 秒。两组均保留在统计中。全幅 Film、Viewer 与同平台的参考一致。反序 B 和平移的八对还在计时后核验了原始 Reader 浮点像素，首轮四对当时尚未启用这一项。

macOS 26 的一次返回图块耗时 1433.7 ms。第 10.686 秒开始有 1417.87 ms 心跳空档，两端 COMPOSITE 标记均为假，已计时的操作和绘制合计只有几十毫秒。主机到第 23.218 秒才看到 Film 完成文件。无法据此将空档归因到 GPU、文件读写或外部调度中的某一个环节。

### 锁定焦点切图及历史

[真实窗口和上下文探针](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53103452464) · [每次绘制记录](benchmarks/1.5.1-beta.31-history.csv)。1920×1280 测试图，键盘交替切换六次，核对焦点、照片和条纹像素，随后更改 Auto Level、撤销、重做，每步均生成新的裁切。首次切换与已有缓存的回访分开统计。

| 系统 | 首次切换 s | 其余五次中位数 ms | 最慢回访 ms | 工作线程 Python 回调 |
|---|---:|---:|---:|---:|
| Windows | 2.189 | 153.1 | 171.1 | 0 |
| macOS 15 | 1.177 | 66.0 | 109.9 | 0 |
| macOS 26 | 3.167 | 129.9 | 198.5 | 0 |

三个受支持平台的探针均未检测到工作线程进入插件 Python。一次 Linux 5.3.0 诊断在旧测试等待条件下超时，出现大量 Python 上下文警告。该环境默认没有启用受支持平台的原生预览保护。改为也接受已先到达并核实的完整帧后，隔离配置下两次复测都通过且没有出现警告，未开启保护时仍捕获 7 个函数共 129 次工作线程调用，启用后为零。调用计数与警告数量不能等同，仍需跟踪 [Blender 上游修复](https://github.com/blender/blender/commit/9d682848c12243d88dfc419f17b1321b3f865050)。

### 常规六节点

[三平台安装包对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53102972246) · [逐进程记录](benchmarks/1.5.1-beta.31-pipeline.csv)。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 7.545 → 7.615 | 33.207 → 34.307 | 37.950 → 38.050 | 581.200 → 400.950 |
| macOS 15 | 3.269 → 2.547 | 8.361 → 7.142 | 34.250 → 34.850 | 367.150 → 507.550 |
| macOS 26 | 3.484 → 2.934 | 8.781 → 8.170 | 40.750 → 37.450 | 408.200 → 511.250 |

|平台|JPEG 至细节 s|至整图 s|DNG 至细节 s|至整图 s|
|---|---:|---:|---:|---:|
| Windows | 61.831 → 59.092 | 71.432 → 69.615 | 60.385 → 62.442 | 71.040 → 74.100 |
| macOS 15 | 5.487 → 6.810 | 7.927 → 10.006 | 6.311 → 6.970 | 9.398 → 10.100 |
| macOS 26 | 8.663 → 6.802 | 12.487 → 10.605 | 6.724 → 7.597 | 10.458 → 12.301 |

|平台|JPEG 默认 s|JPEG 人像 s|DNG 默认 s|DNG 人像 s|
|---|---:|---:|---:|---:|
| Windows | 16.201 → 16.538 | 18.101 → 18.008 | 16.000 → 16.192 | 17.867 → 17.966 |
| macOS 15 | 3.230 → 1.597 | 3.051 → 3.157 | 1.350 → 1.469 | 2.924 → 2.861 |
| macOS 26 | 3.295 → 1.760 | 3.866 → 4.072 | 1.685 → 1.600 | 3.292 → 3.382 |

本轮 96 个常规、24 个大图和 3 个历史进程均正常退出，没有记录到 Python 上下文警告。每个平台 JPEG、DNG 的默认与人像四对冷导出都核对了 Fuji Eterna 250 Production 颗粒、完整 Film 浮点输出、解码后的 JPEG、参数及适用的人像蒙版。编辑后的 EXR 复用测试也通过。Windows 使用软件 Vulkan，不能用这些计时评估独显性能。

## 2027-01-01 · 1.5.1-beta.32 · 等待已被同一渲染器接手的大图首块

**复现与修正。** beta.31 在两代 macOS 各有一次首块尚未绘出就到达 2.5 秒的回退判断，主线程加载完整 Reader，另一轮 Blender 合成随之启动。提交 `286ad79` 在 `viewport_tile.wait_for_paint` 复核同一热进程、已领取请求、六个卡片、JPEG、2400 万以上至 3300 万像素、尚未绘制且未失效。条件全部满足才允许等待到首块调度起点后 4 秒。使用现有定时器，不睡眠，不启动额外进程。换片、编辑、导出和原有内存保护仍优先。首块已显示、无人领取或者进程已退出时不增加等待。这个上限只约束调度决策，Blender 仍可能更晚才执行回调。

**方法。** 同前节的三平台、输入和安装流程。对照 beta.31 的 SHA-256 为 `1b4041f4490bc53eeb98d7b60b43f9d12870cb65d8c3bf1ade7926764ca0e062`，候选为 `656fa025152d54b5c8ba8ea37800ffe5d0668894e71686b58658f027e27de01c`。以下各表为 beta.31 → beta.32。安装包只有版本和 `viewport_tile.py` 与上一版不同，Film 的 49 个引擎、参数及归属文件集合摘要与此前的参考版一致。

### 2444 万像素 JPEG

[首块延迟](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53103989450)、[无额外延迟](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53104022228)、[渲染时往返与绘制计时](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53104446802) · [16 个进程记录](benchmarks/1.5.1-beta.32-reader.csv)。仍在测试中限制空闲内存读数。控制延迟在适屏停留 15 秒后放大，让真实渲染正常运行，只把收取首块的动作推迟到开始后 2.65 秒。如果调度器先决定回落，立即结束拦截，下一次回调可能在同步读取后才到。其余两组不加任何人为延时。延后绑定列中 1 表示先见到图块，等整图完成再更新 Reader。扫描时合成忙采样是心跳观察到合成活动的次数与总采样次数，不能当作 CPU 占用率。

| 系统 | 场景 | 先测 | 延后绑定 | 放大至首块 s | 放大至完整绘制 s | Reader 调用 ms | 扫描时合成忙采样 | 最长心跳间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 控制延迟 | 32 | 0 → 1 | 2.903 → 2.836 | 36.153 → 42.074 | 286.9 → 1.7 | 585/622 → 0/1083 | 1853.1 → 1666.9 |
| 15 | 控制延迟 | 31 | 0 → 1 | 4.615 → 2.704 | 38.650 → 26.135 | 1524.6 → 2.8 | 707/749 → 0/547 | 1625.4 → 955.3 |
| 15 | 停留 | 31 | 0 → 1 | 7.497 → 0.350 | 43.709 → 16.474 | 4412.9 → 3.0 | 699/736 → 0/360 | 4600.7 → 802.7 |
| 15 | 往返 | 32 | 1 → 1 | 1.747 → 1.758 | 25.735 → 27.175 | 2.7 → 1.4 | 0/478 → 0/527 | 1296.9 → 2065.1 |
| 26 | 控制延迟 | 31 | 0 → 1 | 5.322 → 2.675 | 48.023 → 25.824 | 1872.4 → 19.7 | 599/602 → 0/311 | 2424.6 → 2611.8 |
| 26 | 控制延迟 | 32 | 0 → 1 | 2.814 → 2.825 | 41.840 → 27.332 | 219.8 → 30.1 | 762/792 → 0/633 | 811.4 → 1152.7 |
| 26 | 停留 | 32 | 1 → 1 | 0.346 → 0.749 | 12.979 → 15.502 | 18.4 → 21.3 | 0/240 → 0/294 | 1206.1 → 926.9 |
| 26 | 往返 | 31 | 1 → 1 | 2.808 → 1.818 | 40.221 → 27.399 | 6.1 → 2.2 | 0/810 → 0/467 | 2738.3 → 1579.6 |

| 系统 | 放大命令返回 ms | 首次 PRE_VIEW ms | 再次绘制同一图块 ms | 下次心跳 ms | 就绪至轮询结束 ms | 就绪至首次 PRE_VIEW ms | 该次 Reader 驻留 | 就绪至下次心跳 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 0.8 → 0.3 | 3.4 → 1.9 | 213.9 → 562.4 | 215.2 → 573.4 | 149.2 → 337.0 | 1251.2 → 1919.0 | 1 → 1 | 1288.7 → 2050.6 |
| 26 | 0.9 → 0.3 | 9.4 → 1.4 | 31.1 → 9.4 | 12.4 → 12.2 | 754.4 → 249.1 | 2592.5 → 1486.7 | 1 → 1 | 2725.8 → 1574.6 |

**控制延迟。** 四对先后顺序各半，采用延后绑定的次数为 0 → 4。按 Z 至首块中位数 3.759 → 2.765 秒，至完整绘制 40.245 → 26.733 秒，最长心跳间隔的中位数 1739.2 → 1409.8 ms。首块有 3 对变快，完整绘制有 3 对变快。该场景用于复现时限问题，不能推算正常使用中遇到它的频率。

四组旧版都有大量整图扫描与 Blender 合成重叠的采样，新版均为零。原生渲染调用的中位数从 25.058 降到 11.377 秒。两代系统也都有例外。macOS 15 先测新版的一对，原生调用 23.796 → 22.140 秒，主机发现完成至完整绘制却从 7.221 增至 14.725 秒，导致整图更慢。macOS 26 先测旧版的一对，新版最长心跳间隔 2611.8 ms，跨越 Film 交接，前后合成状态从空闲变成运行。轮询占 343.9 ms，仍有大量时间在已记录的 Python 调用以外。

**普通停留。** 两代系统各一对。按 Z 至首块中位数 3.922 → 0.550 秒，至完整绘制 28.344 → 15.988 秒，最长心跳间隔的中位数 2903.4 → 864.8 ms。macOS 15 的对照自然回落，Reader 占用约 4.41 秒。候选该次首块 0.350 秒，本来也在原时限内，无法仅凭这一对推断由放宽时限带来的收益。macOS 26 两版均没有回落，候选首块和整图均较慢。两组心跳最大间隔都缩短。样本偏少，不能把控制延迟下的提升外推到所有图像。

**渲染中往返。** 两代系统各一对。按 Z 至首块中位数 2.277 → 1.788 秒，至完整绘制 32.978 → 27.287 秒，最长心跳间隔的中位数 2017.6 → 1822.3 ms。第二张表前四个时间从再次放大命令开始，后四列从主机观察到整图完成文件开始。PRE_VIEW 表示开始绘制图像编辑器，图块绘制表示插件已发出该块的实际绘制命令，两者均未强制等待显示器刷新。没有做同步 GPU 读回。

**下一处等待。** 查看[往返时的详细绘制记录](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53104446802/job/164444479640)。macOS 15 上新旧两版的按键操作不到 1 ms，重新绘出同一图块分别用 562.4 和 213.9 ms。对应的心跳空档内，PRE_VIEW 到 POST_VIEW 的累计时间分别为 550.94 和 197.61 ms，图块绘制函数本身分别占 0.12 和 0.18 ms。macOS 26 上同一操作只有 31.1 → 9.4 ms。下一步需区分 Blender 绘制基础图像、图形队列竞争与提交时等待。不能把 PRE_VIEW 到 POST_VIEW 全部算成 GPU 执行。

在两代 Mac 四个往返进程中，Film 回调结束时 Reader 尚无像素，之后首次 PRE_VIEW 时已有像素。新版轮询返回后到首次 PRE_VIEW 仍间隔约 1.58 秒和 1.24 秒。延后绑定没有消除 Blender 随后读取整图的成本。后续应验证能否让已经有完整 Film 输出的预览在合成时避免提前访问上游 Reader，显式编辑、曲线与蒙版变化、撤销、保存和导出都要保留完整图和正确的依赖关系。

### 六节点常规预览与冷导出

[三平台窗口与导出](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53103960919) · [96 个进程记录](benchmarks/1.5.1-beta.32-pipeline.csv)。静止预览每版两次，其他单项每版一次。常规图片不满足此次大图分支的像素门槛，时间变化不可归因于新时限。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 18.660 → 18.549 | 63.057 → 61.350 | 39.250 → 38.300 | 797.450 → 996.250 |
| macOS 15 | 4.105 → 4.013 | 10.561 → 9.536 | 46.050 → 50.650 | 476.800 → 540.550 |
| macOS 26 | 6.831 → 3.740 | 14.565 → 10.094 | 59.350 → 45.650 | 970.950 → 688.650 |

|平台|JPEG 至细节 s|至整图 s|DNG 至细节 s|至整图 s|
|---|---:|---:|---:|---:|
| Windows | 56.851 → 57.820 | 69.000 → 69.064 | 55.699 → 56.894 | 68.789 → 69.570 |
| macOS 15 | 5.674 → 6.157 | 8.970 → 9.158 | 5.945 → 6.661 | 8.875 → 9.471 |
| macOS 26 | 7.732 → 6.942 | 11.539 → 11.246 | 6.707 → 7.709 | 9.460 → 11.105 |

|平台|JPEG 默认 s|JPEG 人像 s|DNG 默认 s|DNG 人像 s|
|---|---:|---:|---:|---:|
| Windows | 12.460 → 11.566 | 12.442 → 13.043 | 10.136 → 10.544 | 11.074 → 10.945 |
| macOS 15 | 3.480 → 1.825 | 3.565 → 3.867 | 2.219 → 1.883 | 4.294 → 4.780 |
| macOS 26 | 4.668 → 2.231 | 5.986 → 4.469 | 2.407 → 2.947 | 3.486 → 2.941 |

**验收。** 三平台每平台四对冷导出的完整 Film、JPEG 像素和适用的人像蒙版一致。大图每次只解码一次、提交一次原尺寸扫描并绑定一次。每对全幅 Reader、Film 和 Viewer 的浮点摘要分别相同，且与同平台前一轮参考值一致。96 个常规和 16 个大图进程全部正常退出，未记录到 Python 上下文警告。Linux 5.3.0 另跑 11 个诊断脚本，包含临时 ID 用户数不符时回滚、色彩空间变化后撤销尺寸提示、替换同路径 EXR 后仅在空闲时请求一次恢复。色彩空间赋值本身可能把 EXR 载入内存，测试显式释放像素后再检查尺寸提示失效。外部替换缓存的检查针对提示和调度，不能保证任意外部写入都能被阻止。

**限制。** Windows 这组静止 JPEG 完整绘制中位数 63.057 → 61.350 秒，最长心跳间隔中位数 797.5 → 996.3 ms。DNG 放大到首块在三平台均有变慢，Mac 15 为 5.945 → 6.661 秒，Mac 26 为 6.707 → 7.709 秒，Windows 为 55.699 → 56.894 秒。它们不走此次新增的首块判断，需增加重复测量后再归因。没有 Windows 实体独显或用户原机的计时数据。这一轮只形成测试包。

## 2027-01-01 · 1.5.1-beta.33 · 大图显示全幅 Film 结果时避免重复读取

**复现。** beta.32 已让新 Reader 在绑定和 Film 完成时保持未载入状态，首次全幅绘制前却又读入了整张图。Blender 5.3 对每个启用的场景效果分别求值。只让 Film 的位置输入不再依赖前级，或仅跳过 Reader、Developer 中之一，仍会触发读取。在单独的两卡实验中，两个临时代理必须同时跳过，Reader 才能保持未载入。

**处理。** `0742a3a` 在 macOS 现有大 JPEG 首块移交流程中加入 `scan_preview.py`。验证六卡顺序、两组开关、独立根组、曝光、画布、文件身份和已载入的全幅 Film 后，只暂时静音 Raw Reader 与 Raw Developer 的隐藏原生代理。编辑卡片、用户的预览和渲染开关保持原值。标准输出和位置链判断与 `film_bake.py` 共用，实际改写子图仍要求独占。初版因默认工作区含节点编辑器而无法触发，现只排除正在编辑效果根组的情形。新建卡片的子图也可能报告三个用户，故只读检查与可写性检查分开。改动未触及胶片配方、颗粒、着色器或导出算法。

**恢复验证。** `film_node.py` 在更换结果时恢复代理，`native_effects.py` 配合依赖图、保存、渲染和撤销等回调重新检查状态。切换后不保留 Blender 对象引用。`native_preview.restore_tree` 同时清除快照里的标记。新增 `tests/scan_preview.py` 在 Blender 中生成不对称测试图并运行真实 Film 后端，检查 64×48 的普通、代理跳过、渲染时恢复三次输出，逐个比较 12,288 个 RGBA 浮点值，另外覆盖手动静音、共享根组、改曝光、改视图、载入带标记的状态和保存副本。

Linux Blender 5.3.0 上的 12 组本地回归通过。独立软件 Vulkan 窗口诊断用 2400×1600 JPEG，临时放宽平台、像素、资源和等待条件以复现 Mac 的路径。开启、关闭、重新开启 Film 后，Viewer 整帧摘要先后等于对照 Viewer、原图、对照 Viewer。该诊断只检查机制，未纳入下列计时。

**安装包验证。** 对照 beta.32 的 SHA-256 为 `656fa025152d54b5c8ba8ea37800ffe5d0668894e71686b58658f027e27de01c`，候选为 `20d77055a77a7080607f6f4064bec012ba5744ce0ce45345f83bdd34fd305cd2`。使用 Blender 5.3.1。[三平台六节点](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53109148315) 的[逐进程记录](benchmarks/1.5.1-beta.33-pipeline.csv)与 [Mac 第一轮](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53109169115)、[交换顺序](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53109202003)的[大图记录](benchmarks/1.5.1-beta.33-reader.csv)分别留档。Windows Server 2025 x64 使用 Mesa 软件 Vulkan，Apple Silicon 虚拟机使用虚拟化 Metal。数值从 beta.32 到 beta.33，均为测试图，同机配对。

### 6048×4032 JPEG

每个系统两组往返和两组平移。读取时立即放大，测试进程将可用内存读数上限设为 3 GiB。往返是在扫描中适屏停留至少 350 ms，再回到 1∶1。动作至重绘为返回时再绘同一图块的耗时，平移则取四次命令发出至视口移动的中位数。心跳取主机首次处理扫描完成文件至下一次计时器回调。全幅绘制取 Blender 的绘制回调。各列起点不同，不能相加。停止计时后先核对 Film 和 Viewer，若代理跳过已生效则关闭 Film 的预览开关并更新视图层，再明确请求原图像素。

| 系统 | 动作 | 先测 | 首块 s | 动作至重绘 ms | 扫描就绪至下次心跳 ms | 就绪至完整绘制 s | 放大至完整绘制 s | 最长心跳间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 往返 | 33 | 1.626 → 2.544 | 178.0 → 30.0 | 408.5 → 331.4 | 9.681 → 2.237 | 19.546 → 23.168 | 938.9 → 1135.1 |
| 15 | 往返 | 32 | 1.773 → 1.694 | 853.6 → 84.3 | 1215.5 → 315.1 | 12.068 → 2.048 | 26.617 → 11.098 | 1219.6 → 618.0 |
| 15 | 平移 | 32 | 2.611 → 1.198 | 2.3 → 0.8 | 1289.4 → 331.8 | 14.359 → 2.269 | 31.572 → 12.337 | 1293.2 → 650.7 |
| 15 | 平移 | 33 | 2.239 → 2.030 | 2.9 → 2.3 | 591.0 → 319.7 | 9.592 → 3.144 | 21.324 → 23.735 | 604.4 → 628.4 |
| 26 | 往返 | 32 | 2.867 → 2.166 | 57.5 → 7.4 | 1951.0 → 498.5 | 15.776 → 2.975 | 37.877 → 14.698 | 1963.8 → 682.8 |
| 26 | 往返 | 33 | 2.394 → 2.632 | 13.2 → 1088.3 | 1294.4 → 1022.9 | 16.275 → 3.574 | 29.709 → 21.302 | 1302.9 → 1633.1 |
| 26 | 平移 | 33 | 1.886 → 2.590 | 1.9 → 9.0 | 1705.2 → 691.7 | 14.119 → 3.271 | 26.882 → 21.350 | 1718.7 → 1583.1 |
| 26 | 平移 | 32 | 4.807 → 1.759 | 2.9 → 1.3 | 1929.4 → 299.2 | 16.175 → 1.986 | 44.857 → 13.917 | 1949.9 → 597.7 |

**结论与限制。** 八对中每次只解码一次、提交一次全幅 Film 并绑定一次。旧版在第一次实际绘制时加载 Reader，新版八次均保持未载入，恢复后 Reader 与对照的完整浮点摘要一致。Film、Viewer 同样一致。就绪至下次心跳的中位数从 1292 ms 降至 332 ms，就绪至全幅绘出从 14.239 秒降至 2.622 秒，八对均改善。放大到全幅绘出从 28.296 秒降至 18.000 秒，六对改善。Mac 15 先跑新版的两对总耗时增加 3.62 秒和 2.41 秒，Film 渲染本身由 6.50、7.34 秒变为 16.37、16.51 秒。放大到首块中位数 2.317 → 2.098 秒。此优化始于扫描完成，不能把之前的速度变化归因于它。

**残留问题。** Mac 26 有一次返回 1∶1 后重绘用了 1088 ms，按键命令返回只需 0.604 ms。对应 1195 ms 心跳间隔内，PRE_VIEW 到 POST_VIEW 占 1064 ms，绘制图块函数约 0.52 ms。`view_gap_calls` 保存报告的心跳样本中该绘制区间累计最长的一次，可能与最长心跳不同。当前计时无法继续区分驱动等待、Blender 底图绘制或其他调度因素。另一次平移中 `adaptive_preview.tick` 与 1583 ms 间隔重叠 1534 ms。仍需区分图块加载、纹理上传和其他等待。

### 常规六节点流程

各平台 33 次进程启动，含新加的 `scan_preview` 恢复测试。第一表是 3600×2400 JPEG 停留在适屏，旧、新、新、旧各两次取中位数。第二表为选片后主动放大到 1∶1，从选片计时。第三表为 2304×1536 单次冷导出。使用 Fujifilm Eterna 250、Production 颗粒和未降采样的导出设置。小图、DNG 和 Windows 不启用本次大图捷径，这些单次对照用于检查回归，不能用于推断新路径的提速比。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 10.419 → 9.395 | 44.073 → 41.134 | 40.150 → 37.950 | 468.650 → 402.450 |
| macOS 15 | 5.279 → 4.565 | 13.083 → 11.784 | 44.400 → 41.800 | 518.250 → 810.750 |
| macOS 26 | 4.147 → 3.235 | 10.930 → 8.475 | 44.000 → 36.900 | 580.400 → 574.200 |

|平台|JPEG 至细节 s|至整图 s|DNG 至细节 s|至整图 s|
|---|---:|---:|---:|---:|
| Windows | 28.622 → 28.974 | 48.511 → 49.888 | 28.110 → 31.744 | 44.153 → 48.276 |
| macOS 15 | 6.634 → 5.411 | 9.723 → 7.837 | 7.065 → 6.277 | 9.949 → 9.264 |
| macOS 26 | 7.168 → 6.570 | 10.660 → 9.361 | 5.370 → 6.091 | 8.003 → 9.262 |

|平台|JPEG 默认 s|JPEG 人像 s|DNG 默认 s|DNG 人像 s|
|---|---:|---:|---:|---:|
| Windows | 9.993 → 9.899 | 10.790 → 10.802 | 9.453 → 9.612 | 10.771 → 10.573 |
| macOS 15 | 3.347 → 2.441 | 5.257 → 5.310 | 2.855 → 2.817 | 5.377 → 6.363 |
| macOS 26 | 2.504 → 1.796 | 5.123 → 4.120 | 1.606 → 2.093 | 3.727 → 3.954 |

各平台四对冷导出的全幅 Film、成片像素和适用的人像蒙版在同机对照中一致。Windows 主动放大 DNG 至整图从 44.153 秒增至 48.276 秒，Mac 26 从 8.003 秒增至 9.262 秒。Mac 15 静止 JPEG 的最长心跳间隔中位数从 518 ms 增至 811 ms。虚拟机运行存在波动。Windows 未测试实体独显，测试图不能代表所有相机、真实人像和编辑组合。

## 2027-01-01 · 1.5.1-beta.34 · 视口进度和中心优先的局部预览（诊断版）

**需求。** 打开照片和缩放时，用户需要知道系统还在做什么。优先让当前关注点显示原生细节，平移时跟随当前视野。画面不能因切块重新测光、改变颗粒坐标或出现内接缝。

**交互。** `b5294bd` 与 `029c744` 加入 `preview_progress.py`。照片工作区的图像编辑器左上角显示活动条，下面显示节点或阶段、已用时和可核实的分块计数。任务有真实数量时只向已完成的比例平滑插值。无数量时亮条按单调时钟移动。Raw Reader 和 Raw Developer 的后台读取分别标记。可识别的 Retouch 和 Film 任务按所属节点标记，Blender 仅报告整次合成的阶段显示 Compositing。撤销、切图、导出及完成后停止原进度。请求间隔 25 ms，最多一个未响应的重绘。宿主主线程或 GPU 阻塞仍会暂停绘制，不提供剩余秒数预测。

**渲染。** `viewport_tile.py` 沿用原局部配方、曝光、原图坐标与物理滤镜边界。只有按完整视口能安全继续、且中心含边界的像素量不超过原计划 65% 才优先提交中心。静止后用同一可用渲染器扩展。若用户平移，最新区域优先。覆盖计划 `viewport_coverage.py` 对一个视口最多分五块。支持一侧或两侧已碰到图像边界的情形。已经使用整图求解的光晕、扩散等效果仍从原生结果取区域。自动电平沿用既有整幅视野统计流程。正常渲染和导出不读取进度条、临时图块或它们的显示纹理。

**问题与修复。** [首次 Windows 画质检查](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53111303891/job/164465804443) 使用候选包 `38b0e66e2797878348da217be0a2f3818683add00bfeb832b3191b7ec320fa28`。五次实际 Film 区域对照最大差均为 0，但分别绘制多张纹理时，D3D12 软件显示在 1.31 倍的棋盘图出现 0.003548 的最大差，超过 0.0003。Linux 上两种软件图形后端小于 0.000085 的观察无法代表 Windows。保留原验收线，改为 `viewport_texture.py` 每批将可见部分按 1∶1 最近邻写入同一张线性 RGBA16F 纹理，最后只采样、缩放和显示一次。每批目标 3 ms，保留最新焦点优先级。中心与周边移交时沿用同一个总块数，修复 1/2 跳到 1/5 的现象。旧包只用于诊断，下表仅收修正包的独立复测和配对基线。

**本地诊断。** 在 Linux Blender 5.3.0，OpenGL、Vulkan 软件后端的三档缩放最大差均为 0。用 2400×1600 测试图和 1510×910 窗口，临时调整平台识别、像素门槛、资源和等待期限以覆盖 Mac 路径。请求 926×929 视口时首个原生区域为 512×512。随后五块按 1、1、1、2 的批次上传。原图、Film 和 Viewer 全幅浮点摘要均匹配上一轮对照。截图和本地诊断不用于下述计时。

**版本与机器。** Blender 5.3.1，[常规、精度及大图测试](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53111878823)和[大图交换顺序](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53111923395)使用 beta.33 `20d77055a77a7080607f6f4064bec012ba5744ce0ce45345f83bdd34fd305cd2` 与修正后 beta.34 `dc835726678653336672cd6b6357b5423ba65c39eedcbca3baeca56fe2427290`。Windows Server 2025 x64 采用软件图形后端，Apple Silicon macOS 15、26 为虚拟化 Metal。验收脚本在 Blender 完成窗口启动前调用退出，导致三台机器虽然打印了画质结果，进程仍在 180 秒后超时。`77a425b` 把对照与退出移到主事件循环开始后。三端精度数据均来自[独立复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53112467513)，插件字节未变。下表按旧版到新版列出。见[主流程](benchmarks/1.5.1-beta.34-pipeline.csv)、[大图](benchmarks/1.5.1-beta.34-reader.csv)、[精度](benchmarks/1.5.1-beta.34-precision.csv)各次进程、任务、环境与安装包摘要。

**实测问题。** 以下数据以 3600×2400 JPEG、Eterna 250 Production、六节点、两次交换顺序的中位数比较。心跳指事件循环采样间隔。后表单独统计进度条两次真实绘制间隔，以及 Python 绘制函数耗时。各列先在每次进程内取相应分位数，再取组内中位数。常规、质量、大图分别记录 108、15、16 次进程，包含对照组。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 17.825 → 25.952 | 60.732 → 70.027 | 38.100 → 209.600 | 746.450 → 674.300 |
| macOS 15 | 3.365 → 2.630 | 8.320 → 7.029 | 40.100 → 41.600 | 353.100 → 467.750 |
| macOS 26 | 4.778 → 4.090 | 11.429 → 10.031 | 49.600 → 72.500 | 845.650 → 664.200 |

|平台和场景|次数|绘制间隔中位数 ms|间隔 P95 ms|进度条绘制调用 ms|
|---|---:|---:|---:|---:|
| Windows 常规 | 2 | 58.514 | 213.526 | 0.175 |
| macOS 15 常规 | 2 | 25.687 | 123.231 | 0.123 |
| macOS 26 常规 | 2 | 26.374 | 151.695 | 0.162 |
| macOS 15 大图 | 4 | 25.414 | 167.889 | 0.139 |
| macOS 26 大图 | 4 | 25.776 | 348.125 | 0.159 |

Windows 固定频率通知即使只发给一个 WINDOW，也会使 Blender 重绘照片。两次适屏原生 Film 计算时间从 15.05–16.27 秒变成 23.86–24.01 秒，空闲事件间隔 P95 明显增加。不能用 0.175 ms 的进度条函数调用推断整次窗口重绘便宜。macOS 15 一次平移的最长心跳间隔达 4.69 秒。没有足够的主机调度数据把这段空档归到某个绘制函数。

[macOS 26 新版先测的往返](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53111878823/job/164467516706)在 12.608 秒切到适屏，14.234 秒请求返回，15.606 秒观察到放大。超过 1.5 秒等待期，首个原生扫描在 11.468 秒提交，36.812 秒又提交一次。放大到全幅耗时 53.243 秒，原图、Film 和 Viewer 摘要仍与对照一致。保留该样本，不接受该版本通过单次提交验收。

三端 1、1.31、1.125 倍显示纹理对比最大差均为零。Eterna 250 原生局部及带颗粒的对照测试，Windows 最大差为零，Mac 最大绝对差为 0.00000403 以内。所有精度检查在原阈值内。以上为问题定位记录，后续版本仍以 beta.33 作为基线。

## 2027-01-01 · 1.5.1-beta.35 · 根据实际绘制节奏刷新，标记并行任务，保留延迟往返的扫描

**修改。** `1b6d46b`。进度显示在照片工作区的 Viewer 左上方。图块完成比例只向实际计数过渡。浅色标记表示正在处理，无确定总量时不提供百分比或剩余时间。操作期间优先使用 Blender 本来就会绘制的画面。只有停留时才由 `preview_progress.py` 主动请求补帧。一次主动请求包含整幅视口的代价，所以跟踪到绘制后的下一次事件循环。超过 45 ms 主动让出处理输入的时间，低于 35 ms 逐步恢复。25 ms 为最快请求周期，200 ms 为主动退让的间隔上限。主线程阻塞时实际空档可能更长。一次请求超过 1 秒仍未响应时重新标记同一可见区域，保留计时起点。切换、撤销、导出继续清理旧状态。

**节点名称。** `film_preview.py` 在派发时保存所属场景、外层效果树和实际节点类型的标量，避免嵌套 Retouch 错标为 Film。并行任务使用紧凑名称，例如 Reader + Film。有分块时 Film 排在前面。排队、已结束待绑定和推测性读取不遮挡活跃节点。Blender 只提供原生合成任务的整体状态，故仍用 Compositing。进度绘制不读取像素、等待工作进程或打开文件。

**往返缩放。** `viewport_tile.py` 允许已显示原生局部、且全幅计算仍在运行的任务在适屏等待至多 4 秒。已完成任务最多保留 1.5 秒且不能延长原期限。只有原图、编辑状态、任务令牌、场景和视图仍匹配才能复用。切换、输入文件被替换、导出、竞争工作或编辑均按既有规则处理。`tests/staged_detail.py` 以模拟时钟覆盖 3.2 秒才返回的正常与原图被替换的分支，`tests/preview_progress.py` 覆盖重绘合并、慢帧退让、恢复、并行、过期和嵌套节点归属。

**本地窗口。** Linux Blender 5.3.0 软件渲染采用与 beta.34 相同的诊断设置，单独记录五次可见区域上传。中心 512×512 先绘出，再补足 926×929。全幅原图、Film 及 Viewer 浮点摘要与 beta.34 完全匹配。单独的窗口录屏保留真实播放速度，不列入比较。OpenGL 和 Vulkan 的三档显示误差均为 0。

**平台与统计。** [同包验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53113219884) 用 Blender 5.3.1 安装 beta.35 `99553f9ba4839fb0ae0c10b7eb7cbd8fe4665b9014b9f117993c5bea8eaf3441`，对照组仍是 beta.33 `20d77055a77a7080607f6f4064bec012ba5744ce0ce45345f83bdd34fd305cd2`。Windows Server 2025 x64 无独显，窗口为 D3D12 软件光栅化，Film 为软件 Vulkan。macOS 15 与 26 是 Apple Silicon 虚拟化 Metal。每组仅比较同一任务内两次安装，不把跨任务差值解释为同机提速。逐进程记录见[六节点](benchmarks/1.5.1-beta.35-pipeline.csv)、[大图](benchmarks/1.5.1-beta.35-reader.csv)、[精度](benchmarks/1.5.1-beta.35-precision.csv)。

**常规六节点。** 箭头表示 beta.33 到 beta.35。首表是 3600×2400 JPEG 的两次交换顺序中位数。第二张表是从选择照片开始计时，包括放大请求前的等待，各一次。第三张表是 2304×1536 的独立进程冷渲染，各一次。使用 Fujifilm Eterna 250、Production 颗粒。计时期间不回读图像，结束后再核对像素。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 9.207 → 9.359 | 39.802 → 40.365 | 37.700 → 150.700 | 429.650 → 413.950 |
| macOS 15 | 4.200 → 3.300 | 10.441 → 8.703 | 42.050 → 38.350 | 250.650 → 635.600 |
| macOS 26 | 4.430 → 3.623 | 10.628 → 8.987 | 51.300 → 38.800 | 588.350 → 674.250 |

|平台|JPEG 至细节 s|至整图 s|DNG 至细节 s|至整图 s|
|---|---:|---:|---:|---:|
| Windows | 27.864 → 28.205 | 44.055 → 44.125 | 28.623 → 28.155 | 45.640 → 44.769 |
| macOS 15 | 6.973 → 6.275 | 10.492 → 9.043 | 6.486 → 6.387 | 9.393 → 8.858 |
| macOS 26 | 6.336 → 6.628 | 10.337 → 9.985 | 5.661 → 5.794 | 8.553 → 8.257 |

|平台|JPEG 默认 s|JPEG 人像 s|DNG 默认 s|DNG 人像 s|
|---|---:|---:|---:|---:|
| Windows | 12.028 → 12.053 | 13.855 → 14.015 | 11.992 → 11.951 | 13.784 → 13.974 |
| macOS 15 | 2.108 → 2.148 | 5.623 → 5.246 | 2.572 → 2.373 | 4.312 → 3.801 |
| macOS 26 | 2.913 → 2.365 | 4.360 → 4.337 | 2.015 → 2.048 | 3.746 → 3.271 |

**进度刷新。** 每次试验仅采样同一个活动会话内的连续进度条绘制。间隔和绘制函数用时分别取中位数，另记间隔的 P95。表中为每组各次试验统计量的中位数。间隔测量包含GPU 与主线程阻塞。调用耗时只覆盖进度条函数，不能代表整个视口代价。心跳另测主线程能否处理输入。

|平台和场景|次数|绘制间隔中位数 ms|间隔 P95 ms|进度条绘制调用 ms|
|---|---:|---:|---:|---:|
| Windows 常规 | 2 | 239.274 | 307.370 | 0.142 |
| macOS 15 常规 | 2 | 61.168 | 282.378 | 0.174 |
| macOS 26 常规 | 2 | 70.352 | 252.890 | 0.233 |
| macOS 15 大图 | 4 | 50.172 | 356.461 | 0.159 |
| macOS 26 大图 | 4 | 50.105 | 378.592 | 0.203 |

**6048×4032 JPEG。** 在受限内存情景下于 Reader 读取期间放大到 1:1。每组分别以两种安装顺序测试。往返指返回适屏再回 1:1，平移行为四次输入。动作至重绘在往返场景取再次请求到首块重绘，在平移场景取四次输入到绘制的中位数。最后一列是各次测试最长事件循环空档。

| 系统 | 动作 | 先测 | 首块 s | 动作至重绘 ms | 扫描就绪至下次心跳 ms | 就绪至完整绘制 s | 放大至完整绘制 s | 最长心跳间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 往返 | 35 | 1.749 → 3.475 | 12.6 → 305.7 | 250.6 → 265.7 | 2.565 → 1.412 | 15.251 → 22.446 | 446.9 → 3364.9 |
| 15 | 往返 | 33 | 2.736 → 1.619 | 12.7 → 81.6 | 516.5 → 260.5 | 2.652 → 1.838 | 18.440 → 13.663 | 1210.0 → 1560.3 |
| 15 | 平移 | 35 | 1.547 → 2.487 | 1.6 → 1.8 | 308.4 → 229.0 | 2.348 → 2.439 | 12.785 → 18.855 | 583.0 → 2420.9 |
| 15 | 平移 | 33 | 2.585 → 2.960 | 8.4 → 1.4 | 456.9 → 426.5 | 2.894 → 2.505 | 18.734 → 17.418 | 466.1 → 1495.0 |
| 26 | 往返 | 33 | 2.662 → 2.848 | 1327.3 → 50.4 | 534.3 → 444.1 | 2.805 → 3.216 | 21.992 → 25.063 | 1334.5 → 3808.5 |
| 26 | 往返 | 35 | 2.337 → 2.847 | 6.2 → 40.9 | 319.6 → 496.0 | 1.634 → 3.011 | 10.449 → 29.018 | 336.4 → 4786.8 |
| 26 | 平移 | 33 | 2.601 → 2.713 | 8.9 → 11.3 | 266.3 → 495.0 | 2.293 → 3.521 | 26.165 → 22.356 | 1175.1 → 1490.5 |
| 26 | 平移 | 35 | 1.119 → 2.470 | 1.5 → 1.8 | 272.5 → 365.8 | 1.804 → 1.905 | 8.945 → 13.763 | 438.8 → 1254.4 |

**结果与不足。** 108 次常规、15 次精度和 16 次大图进程退出正常，上下文警告计数为零。各平台 4 对冷渲染的 Film 和导出像素与对照相同。8 对大图均仅一次全幅提交，原图、Film 和 Viewer 浮点摘要匹配。macOS 26 某次返回请求晚到 2.169 秒，仍能复用。另一次[旧版先测的往返](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53113219884/job/164471722077)在第二次缩放前未采到 unconfirmed 标记，但原局部对象在 50.379 ms 后重新绘出，延后绑定和单次提交都成立。只采样一次的等待标记无法区分未轮询和原结果丢失。验收保留未采到的提示，要求每个系统每个包至少一次观测到等待，所有样本都要绘出原局部并且仅提交一次。

Windows 适屏差距变小，但进度绘制间隔中位数达 239 ms。Mac 8 对大图的放大至全幅中位数由 16.846 变为 20.605 秒，最长心跳间隔的中位数由 525 ms 增至 1991 ms。一次 macOS 26 往返的最长心跳间隔为 4787 ms。单纯调低刷新频率仍会引起整块图像重绘。下一步是让顶部活动条单独刷新。

## 2027-01-01 · 1.5.1-beta.36 · 独立绘制活动条

**改动。** `debf827`。单独测试 Image Editor 的上栏能否独立重绘。在本地窗口中观测到 54 次 HEADER 和 1 次 WINDOW 绘制。于是 `preview_progress.py` 在上栏与图像上沿相邻时把 3 像素高的活动条画在上栏下边缘，节点、计数和整秒时钟留在它正下方。没有新增面板或移动原按钮。动画计时器只通知上栏，阶段、已绘块数或整秒变化才请求更新下方标签。不重绘侧栏和节点编辑器。上栏隐藏或下置时沿用 beta.35 的视口内绘制和慢帧退让。插件卸载时解除两处绘制回调。改动不涉及原图、颜色变换、Film 或导出算法。

**诊断。** `tests/preview_progress.py` 检查单独的上栏补帧、阶段变更、计数和退出。`tests/adaptive_preview_ui.py` 分别计数活动条、实际文字绘制，另记单会话最长刷新间隔。Linux Blender 5.3.0 仍用 beta.34 的隔离测试配置。本地先沿用大图绘制的退让逻辑，活动条间隔中位数仍有 202 ms。让上栏单独使用 25 ms 时钟并合并未应答请求后，中位数为 56.8 ms。单独录屏中实测 456 次活动条、51 次标签绘制，中心 512×512 后扩到 926×929，原图、Film 和 Viewer 浮点摘要与先前诊断相同。额外隐藏上栏实测时，全部 152 次标签随原视口回调绘制，HEADER 为零次，五块正常完成，全幅三个摘要仍相同。录屏与 Linux 模拟均未计入下表。

**平台与统计。** [三端验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53114263824) 使用 Blender 5.3.1。beta.36 `046d9ba2063cf0ffb5123dad1a01875d67b92f047ddc13256f032a68dfc5f73e` 与 beta.33 `20d77055a77a7080607f6f4064bec012ba5744ce0ce45345f83bdd34fd305cd2` 直接配对。Windows Server 2025 为 D3D12 软件窗口、软件 Vulkan Film，两个 macOS 系统为 Apple Silicon 虚拟化 Metal。逐次记录见[六节点](benchmarks/1.5.1-beta.36-pipeline.csv)、[大图](benchmarks/1.5.1-beta.36-reader.csv)、[精度](benchmarks/1.5.1-beta.36-precision.csv)。各列口径同上一节，箭头从 beta.33 到 beta.36。三轮验证分配的机器不同，不能把跨轮次绝对时间的差异都归因于代码。

**表格口径。** 常规测试是 3600×2400 JPEG，启用六节点和 Eterna 250 Production，按两次交换安装顺序的中位数记录。缩放测试从选择图片计时，包含触发 1:1 前的等待，每个场景各一次。冷渲染分别使用 2304×1536 的 JPEG、DNG 默认与人像设置，每组各一次。样本量和虚拟机负载限制了速度结论。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 10.911 → 12.250 | 38.483 → 40.578 | 37.550 → 150.100 | 824.750 → 500.700 |
| macOS 15 | 4.430 → 4.422 | 10.835 → 10.777 | 44.850 → 68.350 | 584.950 → 737.950 |
| macOS 26 | 3.211 → 2.645 | 8.841 → 7.472 | 36.900 → 51.300 | 413.900 → 596.750 |

|平台|JPEG 至细节 s|至整图 s|DNG 至细节 s|至整图 s|
|---|---:|---:|---:|---:|
| Windows | 73.588 → 61.050 | 84.746 → 73.895 | 56.473 → 59.036 | 69.660 → 73.381 |
| macOS 15 | 6.829 → 6.077 | 9.520 → 9.292 | 6.514 → 6.955 | 9.653 → 10.421 |
| macOS 26 | 7.905 → 6.403 | 12.204 → 9.225 | 6.868 → 6.198 | 10.005 → 8.811 |

|平台|JPEG 默认 s|JPEG 人像 s|DNG 默认 s|DNG 人像 s|
|---|---:|---:|---:|---:|
| Windows | 12.409 → 12.377 | 13.904 → 13.766 | 12.340 → 12.439 | 13.786 → 13.708 |
| macOS 15 | 2.845 → 2.132 | 4.843 → 4.589 | 2.056 → 2.672 | 4.309 → 4.192 |
| macOS 26 | 2.331 → 1.677 | 3.849 → 3.501 | 2.100 → 1.890 | 3.553 → 3.070 |

**进度刷新。** 每次试验仅采样同一个活动会话内的连续进度条绘制。间隔和绘制函数用时分别取中位数，另记间隔的 P95。表中汇总各次试验的绘制次数，间隔与调用时间列给出组内中位数，最长空档列为最大值。间隔测量包含 GPU 与主线程阻塞。调用耗时只覆盖进度条函数，不能代表整个视口代价。心跳另测主线程能否处理输入。

|平台和场景|次数|进度条绘制次数|文字绘制次数|刷新间隔中位数 ms|间隔 P95 ms|最长空档 ms|活动条调用 ms|
|---|---:|---:|---:|---:|---:|---:|---:|
| Windows 常规 | 2 | 931 | 107 | 80.925 | 164.084 | 348.207 | 0.138 |
| macOS 15 常规 | 2 | 260 | 39 | 27.519 | 154.722 | 842.124 | 0.144 |
| macOS 26 常规 | 2 | 209 | 33 | 26.402 | 107.124 | 638.546 | 0.102 |
| macOS 15 大图 | 4 | 1656 | 169 | 25.613 | 215.445 | 6380.675 | 0.134 |
| macOS 26 大图 | 4 | 1409 | 154 | 25.512 | 236.334 | 2340.601 | 0.115 |

**6048×4032 JPEG。** 在受限内存情景下于 Reader 读取期间放大到 1:1。每组分别以两种安装顺序测试。往返指返回适屏再回 1:1，平移测试包括四次输入。动作至重绘在往返场景取再次请求到首块重绘，在平移场景取四次输入到绘制的中位数。最后一列是各次测试最长事件循环空档。

| 系统 | 动作 | 先测 | 首块 s | 动作至重绘 ms | 扫描就绪至下次心跳 ms | 就绪至完整绘制 s | 放大至完整绘制 s | 最长心跳间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 往返 | 36 | 2.094 → 2.933 | 6.3 → 19.2 | 475.4 → 406.8 | 2.541 → 3.146 | 16.755 → 20.676 | 494.8 → 2485.8 |
| 15 | 往返 | 33 | 1.987 → 3.088 | 774.8 → 286.5 | 467.5 → 456.0 | 2.835 → 3.124 | 16.597 → 19.058 | 779.7 → 1109.3 |
| 15 | 平移 | 33 | 2.323 → 1.348 | 2.1 → 5.6 | 146.9 → 135.3 | 1.858 → 1.531 | 15.597 → 9.280 | 548.7 → 507.7 |
| 15 | 平移 | 36 | 2.328 → 3.416 | 2.5 → 3.3 | 309.3 → 307.5 | 4.289 → 2.637 | 23.959 → 33.660 | 677.8 → 6283.7 |
| 26 | 往返 | 36 | 1.489 → 2.096 | 15.3 → 11.3 | 323.8 → 838.4 | 2.655 → 2.974 | 15.896 → 13.356 | 394.7 → 1153.4 |
| 26 | 往返 | 33 | 3.678 → 2.006 | 1644.8 → 425.2 | 528.7 → 441.0 | 3.013 → 2.888 | 25.682 → 18.488 | 1646.1 → 2329.3 |
| 26 | 平移 | 33 | 2.720 → 1.592 | 2.8 → 12.9 | 423.7 → 299.7 | 2.390 → 2.301 | 22.195 → 12.416 | 634.4 → 917.3 |
| 26 | 平移 | 36 | 1.495 → 2.923 | 2.4 → 19.3 | 367.6 → 1078.1 | 2.663 → 3.481 | 17.095 → 26.451 | 438.9 → 1948.6 |

**画质与稳定性。** 108 次常规、15 次精度、16 次大图进程（包括基线）均正常退出，未记录 Python 上下文警告。12 对六节点冷渲染的 Film 和成片像素摘要一致。三端各 3 档显示纹理对照最大差为 0。Eterna 250 Production 局部与全图对比，Windows 最大绝对差为 0，Mac 最大绝对差约 0.00000402。8 对大图的原图、Film 与 Viewer 摘要分别匹配，每次只提交一次全幅扫描。两次往返未采到中间等待标记，均复用了同一原始局部对象，返回请求到原块重绘分别为 11.3 和 19.2 ms，仍按 beta.35 的规则单独提示。

**仍有停顿。** 8 对大图放大至首块的中位数由 2.208 秒变为 2.509 秒，至全幅由 16.925 秒变为 18.773 秒，4 对加快。macOS 15 全幅中位数从 16.676 变为 19.867 秒，macOS 26 从 19.645 变为 15.922 秒。8 对的心跳间隔 P95 中位数由 37.75 ms 变为 155.05 ms。分离上栏明显减少了照片区域随动绘制次数，仍不能保证不阻塞输入。常规 Windows 对照中全幅预览也多用约 2.1 秒。

[macOS 15 平移](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53114263824/job/164474954249)的活动条最长空档 6.381 秒，主循环最长心跳间隔 6.284 秒，落在本次扫描提交与就绪之间，合成忙采样为零。该段记录的 tick 为 8.13 ms，draw_texture_2d 为 0.37 ms，不能解释其余时间。此轮 Metal 为内存保护模式 1，已经分段提交。全幅扫描的命令耗时累计 20.155 秒，GPU 时间戳累计 3.886 秒，两者不是同一种计时。仅据这些数据不能判定空档发生在显示提交、虚拟机调度还是 GPU 排队。应在实体机上同步采集 Blender 主线程和 Metal 时间线，保留现有硬件、输入与画质对照，避免据此改变采样或着色器。

## 2027-01-01 · 1.5.1-beta.37–38 · 首次全分辨率预览、连续平移与全幅图块交接

**现象和定位。** 六节点首次预览依次涉及适屏 Film、原图读取、全幅 Film 及 Viewer 绘制。适屏时原图解码有机会和 Film 重叠。Mac 在全幅 Film 已由同一份 EXR 计算完成之后，仍可能在主线程为上游两个节点重复读入原图。放大时临时块优先显示，但它可能使用适屏的整图黑白点。快速平移时还需区分当前请求、已经发出的旧请求和正在绘制的块。

**第一轮。** `422123b` 在 `film_preview.py`、`adaptive_preview.py`、`jobs.py`、`reader_exchange.py` 和 `viewer_resolution.py` 中把空闲预读及有额度的无压缩 float32 交换扩展到 Windows。当前选择的原图提前就绪才缩短等待。Mac 在完成原图、配方和扫描身份验证后也对适屏路径延后加载 Reader。关闭 Film 或再次需要原图时恢复读取。六节点顺序、曝光和最终输出不变。

`preview_progress.py` 给每个上栏独立的绘制期限，复用已有重绘，合并等待中的节点名、计数和时间变化。绘制应答超过 50 ms 时让出一次 8 ms 的输入机会。25 ms 是常态调度目标。实际刷新还取决于 Blender 主循环和 GPU 呈现。平移先检查缓存覆盖，命中时跳过 Film 配方复制。仅在前景纹理完整且不透明区域已覆盖视口时省略旧块绘制，保留边界的羽化和插值范围。

[第一轮试验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53127644169) 使用 beta.37 `781c9d3115cce922e4767bc9882d4aff6865262b6bbe0e85fce72cec1133d45a`，保留[常规](benchmarks/1.5.1-beta.37-pipeline.csv)、[大图](benchmarks/1.5.1-beta.37-reader.csv)和[精度](benchmarks/1.5.1-beta.37-precision.csv)记录。141 个进程正常退出。Mac 常规静置全图从 10.754 和 10.890 秒降至 7.407 和 7.498 秒。Windows 从 36.166 增至 37.708 秒。Mac 八对受限内存大图从放大至全幅的中位数由 18.233 增至 20.332 秒。下文的第二轮重新测量了基线，分开报告。

**第二轮。** 检查 `viewport_tile.py` 的交接时发现两种风险。请求 B 替换 A 后，若后台只写了 A，原先已经画出的临时块可能被错认成 B 的完成结果。另一个问题是提前移除旧块会让新纹理上传期间局部退回模糊适屏图。`ec1a39b` 在 `finish_region` 复核最后一次请求的文件身份，缺失、过期或写入失败时退回正常 Viewer。`_follow_scan` 在可见区域稳定且原全幅扫描即将完成时直接从该次扫描取块。先用全幅统计求黑白点，再复制选区。已有临时细节时 `viewport_texture.py` 分批上传替换纹理，整组就绪后才切换。大图仅在原有延迟绑定及内存条件允许时取出小区域，避免再开一个渲染进程。

**验证方法。** 在隔离配置的 Linux Blender 5.3.0 中用临时平台适配检查交接，观察到 512×512 首块、扩展块和 927×929 全幅选区依次就绪，最后整组切换。该诊断不计入下面的平台数据。正式对照使用 Blender 5.3.1 和同一个安装包。Windows Server 2025 的窗口为 D3D12 软件设备，Film 为软件 Vulkan。macOS 15 与 26 为 Apple Silicon 虚拟化 Metal。均为 GitHub 托管机器，未覆盖实体独显。

[第二轮三端验证](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53128016467) 使用 beta.38 `44f6544dbf12492d9e5f9457f7c65537f008d22b170b4b18d844c7ffa89305b8`，两轮对照均为 beta.36 `046d9ba2063cf0ffb5123dad1a01875d67b92f047ddc13256f032a68dfc5f73e`。逐次记录见[六节点](benchmarks/1.5.1-beta.38-pipeline.csv)、[大图](benchmarks/1.5.1-beta.38-reader.csv)和[精度](benchmarks/1.5.1-beta.38-precision.csv)。以下箭头均为 beta.36 → beta.38。

**常规尺寸。** 测试按 Raw Reader、Raw Developer、Retouch、Transform、Film Simulation 和 Auto Level 的顺序运行。窗口测试使用 3600×2400 合成输入，Eterna 250 Production，Retouch 与 Transform 保持直通。静置按旧、新、新、旧的次序各测两次，列出每版中位数。缩放从选片计时，包含触发 1:1 前的等待。冷渲染使用 2304×1536 JPEG 和 Bayer DNG，另开人像处理验证真实蒙版。缩放和冷渲染每个组合各一次。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 13.498 → 12.545 | 60.519 → 61.028 | 168.700 → 157.250 | 900.800 → 685.200 |
| macOS 15 | 5.200 → 3.823 | 12.495 → 8.210 | 71.200 → 48.800 | 646.900 → 731.350 |
| macOS 26 | 5.469 → 3.950 | 13.132 → 8.396 | 82.500 → 44.700 | 766.800 → 641.250 |

|平台|JPEG 至细节 s|至整图 s|DNG 至细节 s|至整图 s|
|---|---:|---:|---:|---:|
| Windows | 34.190 → 33.065 | 50.636 → 50.087 | 34.892 → 32.378 | 52.488 → 50.447 |
| macOS 15 | 7.642 → 6.461 | 11.282 → 7.315 | 7.047 → 6.394 | 10.522 → 7.555 |
| macOS 26 | 6.972 → 6.436 | 10.361 → 7.268 | 10.997 → 7.104 | 14.919 → 9.011 |

|平台|JPEG 默认 s|JPEG 人像 s|DNG 默认 s|DNG 人像 s|
|---|---:|---:|---:|---:|
| Windows | 16.487 → 16.362 | 18.245 → 18.309 | 16.101 → 16.266 | 18.255 → 18.087 |
| macOS 15 | 3.656 → 1.792 | 4.292 → 5.649 | 1.828 → 2.467 | 4.181 → 4.467 |
| macOS 26 | 2.914 → 2.936 | 6.236 → 6.170 | 2.874 → 3.152 | 3.919 → 3.030 |

**Windows 独立复测。** 主试验中的四次平移均在原生扫描期间发生。输入至重绘中位数由 58.65 降至 51.89 ms，包含发出输入之前调度等待的总耗时由 116.90 增至 124.71 ms。为检查静置等全图的 0.51 秒差异，在另外[两台 Windows 托管机](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53129016482)各跑四次交替安装。[复测明细](benchmarks/1.5.1-beta.38-fit-recheck.csv)分别给出 66.787 → 65.118 秒和 43.211 → 44.519 秒。两台的 Film 和 Viewer 浮点摘要都与主试验相同。三组主循环心跳 P95 均有改善，进度条绘制间隔 P95 则分别由 177.64、162.13 和 134.38 增至 208.64、180.20 和 154.47 ms。数据显示 50 ms 退让门槛过于频繁，未发现稳定的全图提速。

**大图。** 在 Reader 读取时放大 6048×4032 JPEG，测试进程将可用内存估计限制在 3 GiB。每个 Mac 系统各测两对往返和两对连续平移，交换安装顺序。8 对首块中位数从 1.778 增至 2.270 秒，全幅从 13.183 增至 16.453 秒。四次旧版先跑时新版较快，四次新版先跑时旧版较快。两次运行共享宿主的热状态，不能将这组绝对差异归因于代码。完成扫描至全幅显示有 7 对缩短，中位数 2.267 → 2.112 秒。4 对平移输入到绘制的中位数从 8.90 降至 6.82 ms。最长一次活动条停顿 5.747 秒，同一进程心跳停顿 5.723 秒，均出现在 macOS 26 的大图扫描阶段。该作业没有观察到合成任务忙碌，现有记录仍不足以区分窗口呈现、原生 GPU 排队与虚拟机调度。

**精度。** 110 个常规、16 个大图和 15 个精度进程均正常退出。12 对导出的输入、设置、Film 和 JPEG 像素摘要全匹配，人像另验蒙版。大图每次只有一次全幅扫描，原始数据、Film 和 Viewer 摘要均匹配。Windows 额外 8 次复测独立验证。三端全幅复制出的区域与相同统一色阶和羽化的浮点参照逐位相同，三档显示拼合误差为 0。单独计算的早期 Metal 图块仍有小差异。

**定位早期图块差异。** 以 Eterna 250 Production 比对两种尺寸和三个视口中心，在两个 macOS 系统上改变滤镜输入区域的起点与边界。[96 个对照](benchmarks/1.5.1-beta.38-alignment.csv)中，1、2、4 和 8 像素的对齐间距仍有差异。16、32、64 和 128 像素时各位置最大差全部为 0。保持原有可见范围、全幅物理像距和配方。用 `tests/film_tile.py -- --installed --real-film --check-alignment` 可重测这一现象。

## 2027-01-01 · 1.5.1-beta.39 · Metal 输入网格与边缘定位

**改动。** `b8f5268`。在 `film_tile.py` 按左上原点向外对齐输入，固定内部平移时的缓冲区大小，实际照片边缘允许截短。先确定覆盖范围，再按真实面积执行原有内存与像素上限。单为对齐每个轴最多多读 30 像素。额外检查 12 万组随机轴长、起点和区间，全部覆盖原始范围且没有越界。Mac 关闭颗粒时也通过 `spektrafilm_engine.py` 已有的原生局部入口传入全幅尺寸，避免按局部长边再次补偿物理像距。该入口仍只允许预览会话使用，导出禁止。底层库、着色器和胶片数据没有改动。

[三端重测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53129960810) 使用 beta.39 `84a8bd7bb6343d6fcd0874178850782fa6fe1f2cd1b1ea6b53b8bd7d939d1459` 对照新一轮 beta.36。详见[常规](benchmarks/1.5.1-beta.39-pipeline.csv)、[大图](benchmarks/1.5.1-beta.39-reader.csv)和[精度](benchmarks/1.5.1-beta.39-precision.csv)。Eterna 250 Production 三个位置在 Windows 和两代 Mac 上的最大误差均为 0。Mac 关闭颗粒后，Portra 中心测试仍有 1.7881393432617188e-7 的最大绝对误差。两代 Mac 结果一致。

**定位残差。** [另一次 macOS 26 实验](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53130329184)使用相同安装包，在 1280×768、1537×1057 和 2414×1350 三档尺寸各测 4 个位置，对比无颗粒和 Production。每组把输入边缘再分别向外扩展 0、16、32 和 64 像素。[96 项结果](benchmarks/1.5.1-beta.39-support.csv)中，仅关闭颗粒的 1280×768 图在 (0.57, 0.41) 且没有额外边缘时有 3 个通道值不同，差异全部在 48 像素羽化带。增加 16 像素后所有样本的差异均为 0。

**调度复盘。** 这轮把独立上栏的退让门槛从 50 改为 100 ms。Windows 静置等全幅从 36.180 到 40.228 秒，第二次新版的原生 Film 本身用了 31.38 秒，另三次在 21.82 至 25.02 秒之间。Windows 进度条间隔 P95 由 126.67 增至 167.74 ms。Mac 8 对大图从放大到首块的中位数为 2.211 → 1.965 秒，至整图为 15.512 → 16.742 秒。两代 Mac 大图活动条间隔 P95 也都增加。于是下轮保留每编辑器的刷新期限、合并重绘与隐藏上栏时的保护，取消单独上栏在慢帧恢复后的二次等待。

**往返覆盖。** 141 次主试验进程全部正常退出，输出摘要匹配。macOS 26 两次 beta.39 往返均在轮询间隔内完成，观察到原块重绘，但未采到适屏中的暂挂标记。原始表保持不动。[独立复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53133139996)让测试在返回 1:1 前等待插件应答适屏，未改动安装包。额外两次进程均观察到暂挂、同一图块重绘、一次全幅提交及相同输出。[补测](benchmarks/1.5.1-beta.39-fit-hold.csv)仅用于覆盖核验，未计入性能统计。第一次排队的相同任务尚未分配执行机，在替代任务启动后已取消。

## 2027-01-01 · 1.5.1-beta.40 · 保护羽化边缘，恢复慢帧后的进度更新

**改动。** `2de3be8`。Metal 在关闭颗粒且 DIR 有效时向四周各多读取一格 16 像素的滤镜输入。开启颗粒时已有滤镜边缘，沿用 beta.39 的对齐。所有路径均保留实际面积上限。`tests/film_tile.py` 对固定测试图的早期计算结果改为逐值相等，`tests/six_node_records.py` 额外要求五个位置的最大误差全为零。活动条慢帧恢复后只请求一次当前状态，使用单调时间跳过错过的帧。仅在实际进展确认后推进已完成计数。

**实测。** [Windows 与两代 Mac 的六节点对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53130785631)。beta.40 `99b311213d2ae68d3c44101f81681dbea4722c16e8d05ce6eb6ca8b1885f8b9a` 对照 beta.36 `046d9ba2063cf0ffb5123dad1a01875d67b92f047ddc13256f032a68dfc5f73e`。逐次数据见[常规](benchmarks/1.5.1-beta.40-pipeline.csv)、[大图](benchmarks/1.5.1-beta.40-reader.csv)和[精度](benchmarks/1.5.1-beta.40-precision.csv)。测试设备和统计方法同 beta.38。使用 Blender 5.3.1，Windows Server 2025 软件 Vulkan 与 Apple Silicon 虚拟化 Metal，不能外推至实体独显。以下均为同一次对照的 beta.36 → beta.40。

**常规尺寸。** 3600×2400 JPEG 静置，按两种安装次序的中位数计算。两种格式的 1:1 从选片开始计时，各一次。2304×1536 JPEG、DNG 按默认及人像设置各单独冷渲染一次。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 10.762 → 10.841 | 43.531 → 43.806 | 128.300 → 129.750 | 559.850 → 495.350 |
| macOS 15 | 4.400 → 4.282 | 12.134 → 8.594 | 57.600 → 59.500 | 857.750 → 660.250 |
| macOS 26 | 5.540 → 4.054 | 12.555 → 7.977 | 79.850 → 63.400 | 775.100 → 805.700 |

|平台|JPEG 至细节 s|至整图 s|DNG 至细节 s|至整图 s|
|---|---:|---:|---:|---:|
| Windows | 57.905 → 60.233 | 72.168 → 73.775 | 76.356 → 57.854 | 89.034 → 72.529 |
| macOS 15 | 10.498 → 8.407 | 14.677 → 10.095 | 8.625 → 7.957 | 11.963 → 9.755 |
| macOS 26 | 6.863 → 7.804 | 9.663 → 9.461 | 7.571 → 7.191 | 10.990 → 8.608 |

|平台|JPEG 默认 s|JPEG 人像 s|DNG 默认 s|DNG 人像 s|
|---|---:|---:|---:|---:|
| Windows | 10.055 → 9.660 | 11.328 → 10.721 | 9.709 → 9.613 | 10.787 → 10.659 |
| macOS 15 | 2.677 → 2.071 | 5.239 → 4.920 | 2.231 → 2.860 | 3.797 → 3.496 |
| macOS 26 | 3.240 → 2.287 | 6.043 → 4.449 | 3.026 → 2.525 | 5.489 → 6.168 |

**刷新。** 每个进程只比较同一活动会话中的相邻绘制，汇总刷新间隔中位数、P95 和活动条调用耗时的中位数，最长空档取最大值。主循环心跳与实际活动条绘制分别计时。常规 Windows 和 macOS 26 的 P95 有改善，macOS 15 变慢。

|平台和场景|次数|进度条绘制次数|文字绘制次数|刷新间隔中位数 ms|间隔 P95 ms|最长空档 ms|活动条调用 ms|
|---|---:|---:|---:|---:|---:|---:|---:|
| Windows 常规 36 | 2 | 1124 | 117 | 77.502 | 135.866 | 500.789 | 0.119 |
| Windows 常规 40 | 2 | 1152 | 114 | 73.738 | 133.743 | 361.708 | 0.120 |
| macOS 15 常规 36 | 2 | 308 | 37 | 26.765 | 140.984 | 1006.358 | 0.128 |
| macOS 15 常规 40 | 2 | 187 | 34 | 29.963 | 157.079 | 695.276 | 0.147 |
| macOS 26 常规 36 | 2 | 321 | 38 | 26.843 | 158.668 | 901.814 | 0.157 |
| macOS 26 常规 40 | 2 | 178 | 32 | 28.035 | 133.352 | 980.987 | 0.135 |
| macOS 15 大图 36 | 4 | 1658 | 160 | 25.641 | 187.505 | 5510.277 | 0.131 |
| macOS 15 大图 40 | 4 | 1531 | 180 | 26.628 | 218.126 | 7252.064 | 0.141 |
| macOS 26 大图 36 | 4 | 1766 | 180 | 25.730 | 306.978 | 6995.435 | 0.138 |
| macOS 26 大图 40 | 4 | 1548 | 186 | 27.180 | 296.015 | 5393.109 | 0.139 |

**大图与平移。** 内存估计受限的 6048×4032 JPEG，读取原图期间放大。往返指从 1:1 回适屏再放大，动作至重绘从再次放大算起。平移列为每次试验四次已发出指令到重绘的中位数。计时从插件发出 Blender 操作指令开始时不含等待主线程接受指令的时间。单独计入这段等待的结果见下一段。

| 系统 | 动作 | 先测 | 首块 s | 动作至重绘 ms | 扫描就绪至下次心跳 ms | 就绪至完整绘制 s | 放大至完整绘制 s | 最长心跳间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 往返 | 36 | 2.543 → 1.877 | 266.7 → 443.9 | 378.4 → 297.5 | 2.472 → 2.281 | 24.242 → 15.392 | 5480.3 → 1361.9 |
| 15 | 往返 | 40 | 1.575 → 2.470 | 356.1 → 41.4 | 301.8 → 291.6 | 2.189 → 2.357 | 14.777 → 16.066 | 882.8 → 1142.6 |
| 15 | 平移 | 36 | 2.526 → 2.976 | 7.8 → 8.8 | 445.7 → 375.4 | 2.881 → 2.674 | 16.662 → 16.558 | 1654.8 → 1091.4 |
| 15 | 平移 | 40 | 2.582 → 3.099 | 6.8 → 10.4 | 643.5 → 530.1 | 3.537 → 2.979 | 19.133 → 29.222 | 1516.7 → 7229.6 |
| 26 | 往返 | 40 | 2.583 → 3.257 | 13.0 → 55.5 | 727.7 → 548.8 | 3.784 → 3.452 | 24.894 → 28.493 | 3554.5 → 4794.0 |
| 26 | 往返 | 36 | 3.688 → 2.189 | 57.6 → 28.6 | 1026.8 → 292.8 | 3.899 → 2.388 | 31.410 → 22.523 | 3074.8 → 5381.8 |
| 26 | 平移 | 40 | 2.775 → 3.270 | 9.2 → 16.1 | 343.8 → 907.6 | 2.395 → 3.565 | 27.100 → 24.559 | 6974.2 → 2254.5 |
| 26 | 平移 | 36 | 2.878 → 1.827 | 11.3 → 6.8 | 772.0 → 565.1 | 3.846 → 4.077 | 26.538 → 24.070 | 1829.6 → 4117.9 |

**响应与限制。** Windows 3600×2400 的四次平移，已发出指令至重绘为 47.09 → 42.61 ms，含排队的总时间为 94.17 → 120.03 ms。两个 Mac 的 16 次大图平移按每次动作合并计算，已发出指令至重绘为 7.61 → 7.40 ms，含排队为 302.18 → 103.66 ms。macOS 15 含排队为 296.38 → 103.66 ms，最慢一次由 1.605 增至 2.494 秒。macOS 26 含排队为 374.23 → 200.73 ms，最慢一次由 3.382 降至 1.843 秒。四次往返从再次放大请求到重新显示原图块的中位数由 162.15 降至 48.45 ms。最大值、各试验的中位数和逐次合并的中位数描述不同情形，不能互相代替。

8 对大图从放大到首块的中位数 2.583 → 2.723 秒，至全幅 24.568 → 23.297 秒，5 对更快。扫描就绪到下次心跳在 7 对中缩短，中位数 544.58 → 452.79 ms。常规静置时，macOS 15 与 26 全幅分别节省 29% 和 36% 的时间，Windows 基本持平。主动缩放时 DNG 的整图绘制在三个系统上均较快。Windows 和 macOS 26 的 JPEG 首块分别晚了 2.328 秒和 0.941 秒。macOS 15 默认 DNG 及 macOS 26 人像 DNG 冷渲染也有回退，每项仅一对，不作普遍提速承诺。

[macOS 15 平移](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53130785631/job/164526739343)最长活动条空档 7.252 秒，对应 7.230 秒主循环空档，旧版该系统最长活动条空档 5.510 秒。[macOS 26 往返](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53130785631/job/164526739304)最长活动条空档 5.393 秒，对应 5.382 秒主循环空档。两次均在全幅提交与就绪之间，未采到合成忙或局部绘制。被计时的 Python 函数累计分别不足 7 和 2 ms。两轮原生命令累计耗时为 18.363 和 14.992 秒，GPU 时间戳累计 3.643 和 3.579 秒。该现象与主循环长时间没有执行绘制回调一致，凭虚拟机上的分段计时无法把原因进一步分配到窗口呈现、GPU 排队或宿主调度。需要在实体设备同步采集主线程、窗口和设备时间线。活动条仍不能在事件循环停顿时独立前进。

**画质和稳定性。** 110 次常规、16 次大图与 15 次精度进程含基线全部正常退出。未记录 Python 上下文警告。三端 12 对默认及人像成片的原图、设置、Film 和解码后的 JPEG 像素摘要均匹配，人像另验蒙版。大图原图、Film 和 Viewer 的浮点摘要均匹配，每次只发起一次全幅扫描。Mac 26 的两次往返分别有一侧未采到中间暂停，两个版本均在另一次往返中采到暂停。两次都复用了原先的块，没有二次扫描。

全部三端上，Portra 无颗粒两处及 Eterna 250 Production 三处独立局部计算和全幅参照的最大差为 0。1、1.31 和 1.125 倍的纹理拼合最大差为 0。全幅扫描取块也与相同色阶和羽化的参照逐位匹配。固定图表的验证覆盖空间滤镜、颗粒坐标和拼合。全图黑白点尚未就绪时，先行细节仍可沿用适屏图已有的全景测量，边缘还有过渡混合，不能推断任意照片在每个中间帧都等同于最终成片。全幅接管和导出不读取临时叠加纹理。不要为降低首块耗时裁掉滤镜边缘、减少颗粒采样或对当前视口单独测光。

## 2027-01-01 · 1.5.1-beta.41–42 · 区分窗口停顿、重复扫描和设备等待

**起点。** beta.40（`3637669`）已把 Film 的计算放到独立进程，但在渲染 6048×4032 JPEG 时，Blender 的 20 ms 心跳仍会消失数秒。窗口呈现、设备命令、系统调度和同步文件读取都可能让主线程迟迟没有机会处理输入。只看工作进程用时难以区分它们。

**beta.41 诊断。** 安装包 `fe9adf735aeaa60b75a94afb9e048a9554d12f0198965a119e184af6d490ce8c`。在 [Windows 对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53137273867)中，把适屏照片保留到整图 Film 就绪，让工作进程直接使用已经核验的 JPEG 原尺寸解码。Windows 三组均通过，两次静置预览的完整绘制中位数从 66.025 降到 64.807 秒，主循环心跳 P95 中位数从 166.2 降到 65.55 ms。主动放大 JPEG 时，从选择到整图 47.617 → 45.049 秒。上述计时只比较同一组任务内的两个版本。

首次 [Mac 采样](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53137004116) 和包含 Windows 的混合工作流里，Mac 测试解释器没有 `time.thread_time`，导入失败。修复后单独记录 CPU 计时缺失并保留心跳。[同一安装包复测](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53137479130)完成三对，另一项未获执行机。采样会带来额外开销，不能与正式成绩混合。记录中的 `main` 各类别可以重叠。

- [macOS 15 往返](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53137479130/job/164547611078)中，用户在适屏后 1.30 秒发出再次放大请求，窗口恢复到 1:1 却经过了 4.62 秒。过期检查丢弃了正在进行的扫描，又提交了一次。4.073 秒心跳空档内，`_cached_image` 占 3.960 秒，独立采样在该空档内完成，24 个主线程样本中 19 个带 I/O 调用。另一次 5.080 秒空档不具备同样的证据，不能合并归因为文件读取。
- 试过把整张全幅照片分为三个有重叠的水平条带，独立跑所有滤镜。三对大图在逐位检查重复行时都发现差异，保护机制退回原始整幅，未发布有接缝的图像。该方案增加等待且无法保证内部像素相同，已放弃。

**beta.42 定位。** [原生库构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53138399470)和[横竖图对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53138633914)，安装包 `9c8f94fabbbbbf17c5684c004250c3c0dda2d0eaf870d6e832814875ee1ede35`。在整幅缓冲上只拆逐像素的颗粒生成。保留每个平面的跨度，把起始行加入底片绝对坐标。6048×4032 的颗粒分 13 次提交，4033×6049 分 14 次。两种尺寸分别与单次提交的标准导出逐位相同。

macOS 15 往返时最长心跳从 1289 降到 823 ms，放大至完整预览从 15.251 降到 11.500 秒。macOS 26 平移时最长心跳从 2438 降到 1887 ms，放大至整图从 15.432 增至 18.340 秒。两次在预览中最慢的原生命令都是 `spektrafilm_final_from_film_density`，各为 1.192 和 1.874 秒。其索引仅用于同一像素的输入和输出，能继续在不改变采样、表格和计算顺序的前提下分批。命令耗时与心跳空档接近不能单独证明因果。

## 2027-01-01 · 1.5.1-beta.43 · 原生预览分批、Windows 首次 JPEG 和交互交接

**实现。** `db08470`。基线为 beta.40 `99b311213d2ae68d3c44101f81681dbea4722c16e8d05ce6eb6ca8b1885f8b9a`。候选 ZIP 为 `030023bba03aa00da3a867e264cb450a57106a64d06d7f34f2acfb566316cb69`。在 [Windows 和两代 Mac 的安装包对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53139415156)中，每个任务从各自的打包记录复原两个 ZIP，校验摘要后分别安装到独立配置。下列测量使用 Blender 5.3.1。

- [Metal 构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53139264967)的 arm64 动态库 SHA-256 为 `5ed5dcf46ccd01923bfbe80994072c55e0f02bb7213e247022fa3dc437f61f4a`。在保护中的全幅预览，最终密度转色也分行提交。两端缓冲移动相同的字节距离，所有光谱、颜色和控制参数保持原位。空间滤镜仍读全幅，最后的后处理只运行一次。分批不适用于标准导出、原有局部请求或普通小图。预览仍在独立子进程中运行。新增的统计来自同步命令本身，界面不轮询设备。
- Windows DLL SHA-256 为 `c1f606663973e00cb0c810894ac8004b4bbeb0eb0f7b8f672a2d5829d1595174`。Vulkan 在图像边缘重新分配每块的有效输出。3600×2400、320 px 边缘且设备预算允许的案例由 12 块减为 6 块。含滤镜边缘的面积从 20,313,600 降到 14,835,200 像素，最大单块从 2,234,880 增至 2,480,640 像素。保留内存检查和原有回退路径。这也适用于符合条件的 Windows 导出，必须验证完整输出。两端着色器、胶片数据、颗粒模型和采样精度没有更改。原生库修改随附对应源码和[重建说明](../blender_raw/vendor/spektrafilm/NOTICE.md)。
- `adaptive_preview.py`、`film_preview.py`、`viewport_tile.py` 负责验证 Windows JPEG 的适屏交接。近期完成的冷图块进程能继续响应平移。只有原位置与需求相符才接收整幅渲染回传的区域。Mac 在完成定时器和视口定时器两端都先判断当前位置，再决定是否清理超时的适屏状态。切图、编辑、源文件、视图和总寿命的检查仍然生效。
- `preview_progress.py` 用上栏驱动活动亮条。原尺寸扫描时，下方显示节点及目标像素尺寸，窄窗口优先显示节点名。只有显示内容变化才为文字请求一次图像区刷新。
- 本地 Linux 验证包括 Blender 5.3.0 调度、失效、取消和平移测试，3,072 组 Metal 缓冲检查，以及从 Windows 真实补丁重建的 Vulkan 网格、内存回退和显式尺寸测试。软件 Vulkan 的 3600×2400、2191×1379 和 1379×2191 高反差样片在更改前后全幅浮点摘要一致。3600×2400 交替测试新旧各赢一次，不能用面积差推断实际提速。

**六节点实测方法。** [主批次](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53139415156)使用 GitHub 托管的 Windows Server 2025 和 Apple Silicon macOS 15、26 虚拟机。Windows 上 Film 走软件 Vulkan，不能代替 NVIDIA、AMD 独显或实体 Mac 的帧时间。每组在同一台执行机分别安装旧版和新版。六个节点按 Raw Reader、Raw Developer、Retouch、Transform、Film Simulation、Auto Level 排列。基准预览使用 Fujifilm Eterna 250、Production 颗粒和无调整的 Retouch、Transform，导出另测人像蒙版。预览从选片计至 Viewer 的实际绘制，计时窗口内不读取像素。心跳是 Blender 主循环定时器间隔。进度条取相邻绘制的间隔，无法反映操作系统最终显示帧的时间。

**计时脚本修复。** [Windows 首轮平移](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53139415156/job/164553633177)在第 8.426 秒已完成适屏图的签名、像素与构图校验。全幅扫描在第 8.516 秒启动，第 31.077 秒得到全幅图，测试仍在等待适屏图第二次稳定，最终超时。该次主循环最长间隔 308.6 ms，不能把脚本超时当成 Blender 卡死。修复前[独立重跑](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53140528127)通过。将 `tests/adaptive_preview_ui.py` 的 Reader 导航测试改为核验适屏首帧后立刻等待扫描信号。保留像素、签名、就绪、构图及四次实际平移断言。[同一安装包的新旧平移对照](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53140816201)通过，主表取这组有效结果，未将超时试次计入。另将相同处理用于切图后对第二张适屏图的等待，本地 Blender 窗口验证首次预览、四次平移、交接及切图通过。

**Windows 3600×2400 JPEG。** 下面均为 beta.40 → beta.43。两次各按旧、新、新、旧顺序打开独立配置，使用每版两次的中位数。最后一列取每版两次中最大值。

| Windows 批次 | 适屏 s | 首次完整预览 s | 心跳 P95 ms | 进度条间隔中位数 ms | 进度条间隔 P95 ms | 进度条最大间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 主批次 | 7.680 → 7.577 | 33.561 → 28.394 | 112.35 → 47.95 | 70.60 → 35.92 | 118.41 → 93.31 | 470.60 → 183.98 |
| 独立复测 | 12.447 → 13.058 | 40.491 → 34.187 | 148.05 → 60.80 | 75.33 → 49.63 | 161.35 → 141.91 | 544.76 → 393.60 |

完整预览分别缩短 15.4% 和 15.6%。每次都在扫描中连续平移四次，交接漂移均低于 0.001 像素。从发出操作到重绘的中位数为 70.36 → 42.04 和 37.13 → 64.60 ms。把等候主循环发出操作的时间也算进去则为 141.13 → 161.67 和 72.13 → 144.44 ms。连续操作的等待仍需优化。冷导出单次在主批次变慢，独立复测普通 JPEG 9.605 → 9.386 秒，人像 10.761 → 10.381 秒，无法确认稳定提速。

**同机对照。** 常规图静置时每版两张，表中为两次结果的中位数。最长间隔取各次最大值后再求中位数。主动放大与冷导出各一对。主动放大从选片算起，含前置适屏等待。冷导出尺寸 2304×1536。不能用跨执行机的秒数比较平台性能。

|平台|适屏绘制 s|完整预览 s|心跳 P95 ms|最长间隔 ms|
|---|---:|---:|---:|---:|
| Windows | 7.680 → 7.577 | 33.561 → 28.394 | 112.350 → 47.950 | 600.500 → 328.250 |
| macOS 15 | 4.114 → 3.523 | 7.805 → 6.846 | 55.700 → 46.500 | 273.200 → 416.750 |
| macOS 26 | 4.651 → 3.869 | 9.062 → 8.418 | 58.400 → 59.300 | 489.650 → 593.300 |

|平台|JPEG 至细节 s|至整图 s|DNG 至细节 s|至整图 s|
|---|---:|---:|---:|---:|
| Windows | 31.665 → 24.877 | 40.111 → 28.986 | 26.219 → 25.766 | 33.672 → 31.632 |
| macOS 15 | 6.078 → 8.478 | 7.366 → 9.817 | 10.080 → 9.325 | 11.900 → 11.077 |
| macOS 26 | 6.830 → 7.097 | 8.242 → 8.870 | 6.422 → 7.321 | 7.517 → 8.770 |

|平台|JPEG 默认 s|JPEG 人像 s|DNG 默认 s|DNG 人像 s|
|---|---:|---:|---:|---:|
| Windows | 12.555 → 14.790 | 15.717 → 17.704 | 12.707 → 12.357 | 14.366 → 13.958 |
| macOS 15 | 3.020 → 2.034 | 4.604 → 4.768 | 2.054 → 1.867 | 3.724 → 3.900 |
| macOS 26 | 3.150 → 1.911 | 3.841 → 3.906 | 2.198 → 2.007 | 3.628 → 4.377 |

两台 Mac 的静置完整 JPEG 预览变快，主动放大至 JPEG 整图均变慢。macOS 26 的常规 JPEG 进度条重绘间隔 P95 从 91.57 增至 127.06 ms，macOS 15 从 127.95 降到 121.51 ms。25 ms 是目标唤醒周期，实际无法保证连续 40 帧。

**Mac 6048×4032 大图。** 低内存保护，固定原图读取阶段发出放大请求。往返为 1:1 → 适屏 → 1:1，平移执行四个方向交替的偏移。每组先测版本列于表中，结果列仍为旧版 → 新版。动作至重绘分别统计再次放大后的画面或四次平移的中位数。

| 系统 | 动作 | 先测 | 首块 s | 动作至重绘 ms | 扫描就绪至下次心跳 ms | 就绪至完整绘制 s | 放大至完整绘制 s | 最长心跳间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 往返 | 43 | 1.942 → 2.659 | 374.3 → 291.4 | 204.1 → 1149.8 | 2.368 → 4.298 | 16.096 → 30.701 | 2160.3 → 6493.1 |
| 15 | 往返 | 40 | 2.752 → 2.356 | 46.2 → 330.6 | 317.0 → 297.4 | 2.873 → 2.755 | 21.895 → 17.593 | 3189.6 → 1829.3 |
| 15 | 平移 | 43 | 1.229 → 2.353 | 18.5 → 9.2 | 192.1 → 253.4 | 2.084 → 1.981 | 14.029 → 15.704 | 2321.1 → 1543.7 |
| 15 | 平移 | 40 | 4.490 → 2.298 | 4.6 → 3.4 | 289.3 → 244.5 | 2.414 → 2.853 | 26.832 → 17.886 | 5580.1 → 2060.6 |
| 26 | 往返 | 40 | 2.608 → 2.508 | 24.6 → 35.2 | 566.9 → 337.4 | 2.732 → 2.485 | 22.354 → 18.466 | 2211.1 → 1686.6 |
| 26 | 往返 | 43 | 1.617 → 2.455 | 145.0 → 38.4 | 275.6 → 510.4 | 1.734 → 2.506 | 12.957 → 18.468 | 1094.1 → 1663.2 |
| 26 | 平移 | 43 | 2.061 → 3.171 | 11.9 → 3.2 | 813.8 → 1364.1 | 2.650 → 5.018 | 17.357 → 48.610 | 1330.7 → 6816.6 |
| 26 | 平移 | 40 | 3.530 → 1.866 | 2.0 → 9.7 | 1298.0 → 407.6 | 4.242 → 3.045 | 32.578 → 18.157 | 3241.5 → 1406.7 |

八对均仅提交一次全幅扫描。各次最长心跳间隔的中位数从 2266 降到 1758 ms，整幅绘制从 19.626 降到 18.312 秒，首块从 2.335 增至 2.406 秒。四组平移的输入至重绘从 8.24 降到 6.34 ms。往返动作至重绘从 95.62 增到 164.90 ms。整图等待八对仅四对缩短。

**未解决的长停顿。** macOS 15 往返和 macOS 26 平移各有一次极端情况。主循环最长间隔为 6493 和 6817 ms，活动条最长间隔为 6588 和 6934 ms。对应工作进程最慢命令都是最终密度转色，提交至完成分别为 6753 和 6906 ms，而各自任意单个命令最长 GPU 执行时间为 487 和 891 ms。GPU 时间和命令墙钟时间的差值包含排队、调度、内存压力等因素，不能直接认定为某一项。把原生调用移出主进程和缩短单批计算不能保证 Blender 在共享设备上实时刷新。

**提前回收临时显存的实验，未合入。** [Metal 构建](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53140015067)，[四对测量](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53140490082)。试验包 beta.44 `e419f1b0a3f64783865fab22b2c2f6badb199c73f99ed226ea667b09d7ee15dd` 在内存保护开启时将竖幅已有的临时缓冲回收策略扩展到横幅全尺寸预览，等上个同步命令结束后释放不再使用的 DIR 和颗粒存储。以下为 beta.40 → 实验包，与 beta.43 分开测量。

| 系统 | 动作 | 先测 | 首块 s | 动作至重绘 ms | 扫描就绪至下次心跳 ms | 就绪至完整绘制 s | 放大至完整绘制 s | 最长心跳间隔 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 往返 | 40 | 1.951 → 2.065 | 9.8 → 259.3 | 246.9 → 213.2 | 1.864 → 1.953 | 13.797 → 12.793 | 985.8 → 742.9 |
| 15 | 平移 | 44 | 1.734 → 1.704 | 5.3 → 11.0 | 124.6 → 190.4 | 1.427 → 1.504 | 9.074 → 11.457 | 464.7 → 935.4 |
| 26 | 往返 | 40 | 2.692 → 2.154 | 36.3 → 499.5 | 1114.6 → 262.0 | 3.927 → 2.316 | 33.025 → 16.313 | 8720.3 → 1760.6 |
| 26 | 平移 | 44 | 2.054 → 2.285 | 16.0 → 12.7 | 328.4 → 330.4 | 2.232 → 2.630 | 13.815 → 15.997 | 1220.9 → 1741.4 |

四对画面校验通过。最慢原生命令两次为 DIR 基线、两次为 DIR 纵向模糊。两次往返的最长间隔下降，两次平移的最长间隔反而上升。首块和完整预览中位数分别为 2.003 → 2.110 和 13.806 → 14.395 秒。往返动作至重绘两次都更慢，不据此扩大提前释放范围。

**画质与覆盖。** 原矩阵中的 macOS 26 精度任务排队取消，已在[相同 ZIP 的独立任务](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53141538864)中补齐。18 组有效任务合计 141 条进程记录，含对照版。另有独立 Windows 复测 30 条。这些进程退出码及已检测的 Python 上下文警告数均为零。13 条原生对照单列，不把它们当成另外 13 次工作流。

- 三个平台同机新旧对照，常规预览和 Mac 大图的 Film、Viewer 浮点摘要一致。12 对冷导出的输入、设置、Film、解码后的 JPEG 一致，启用人像时蒙版也一致。Windows 复测与主批次的对应摘要相同。不同平台不互相比对浮点摘要。
- 三个平台中，原生 Film 区域、Production 颗粒和 1.0、1.31、1.125 倍 GPU 显示纹理的最大绝对误差均为 0。Windows 的 1621×1301、887×1291、2385×1153 各用全幅、自适应及限制网格，三种布局全幅浮点 RGBA 相同。Mac 的 6048×4032 和 4033×6049 分别分为 13 和 14 批生成颗粒和显色，预览与同一张图单批标准导出的浮点 RGBA 相同。
- 结果仅覆盖这些输入、设备、配方和动作。请使用 `python3 -B tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.43.zip` 核验安装包、厂商文件摘要和[工作流](benchmarks/1.5.1-beta.43-pipeline.csv)、[大图交接](benchmarks/1.5.1-beta.43-reader.csv)、[精度](benchmarks/1.5.1-beta.43-precision.csv)、[原生布局](benchmarks/1.5.1-beta.43-native.csv)、[Windows 独立复测](benchmarks/1.5.1-beta.43-recheck.csv)。

**独立主线程采样。** 在[同一 beta.43 安装包的两组诊断](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/53141614747)中加入 `--trace-stalls`，不纳入上表。macOS 15 往返最长空档 2550 ms，已记录的扩展定时器耗时 14 ms，测试回调耗时 9 ms。macOS 26 平移最长空档 3863 ms，已记录的测试回调耗时 16 ms。两个区间均无图像绘制，端点均未观察到 Blender 合成任务。工作进程显色最长命令各为 2600、3810 ms。macOS 15 最长空档的采样未成功，macOS 26 最长空档没有完整采样。在后者另一个 1421 ms 间隔里，20 个样本都涉及 Metal 和窗口呈现，但采样跨越空档结束，不能用来断定最长停顿的原因。未在测试之外启用采样器。

安装包通过 `tools/verify_distribution.py` 的 187 个条目、开源许可及源码一致性检查。此次更新仅用于 `develop`，无正式发布。
