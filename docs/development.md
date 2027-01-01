# 在新电脑上接手开发

本文以公开版本 [v1.0.1](https://github.com/shawnyhu/RAW-Photo-Editor/releases/tag/v1.0.1) 为基线。继续开发请从公开仓库的 `main` 开分支；复现这次发布可检出标签 `v1.0.1`。公开仓库有独立的 Git 历史，早期迭代的技术背景见[开发日志](development-log.md)。界面操作见[用户指南](workflow.md)。

## 第一次构建和离线安装

需要 Git 和 Blender 5.3。1.4.0 的 Windows 测试使用 Blender 5.3.0，Mac 测试使用 Blender 5.3.1。支持 Windows x64 和 macOS 14 及以上的 Apple Silicon。以下命令从同一个终端执行，先克隆仓库：

```sh
git clone https://github.com/shawnyhu/RAW-Photo-Editor.git
cd RAW-Photo-Editor
git switch -c codex/my-change
```

源码目录为 `blender_raw/`。干净克隆包含[清单](../blender_raw/blender_manifest.toml)列出的六个 wheel，可直接离线打包。要改 Windows 解码器，再参考[专用构建流程](../.github/workflows/prepare-decoder.yml)。胶片渲染使用内置 Spektrafilm Lite。

**Windows · PowerShell**。在仓库根目录运行。按实际安装位置调整第一行。使用临时 Blender 配置，以便确认载入的是刚构建的 ZIP。

```powershell
$blender = 'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe'
$session = New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString()))
$env:BLENDER_USER_RESOURCES = (New-Item -ItemType Directory -Path (Join-Path $session.FullName 'profile')).FullName
$zip = Join-Path $session.FullName 'raw_photo_editor.zip'
& $blender -b --factory-startup --offline-mode --command extension build --source-dir blender_raw --output-filepath $zip
& $blender -b --factory-startup --offline-mode --command extension install-file --repo user_default --enable $zip
& $blender -b --offline-mode --python-exit-code 1 --python tests/native_install_smoke.py
& $blender -b --offline-mode --python-exit-code 1 --python tests/batch_export_format.py -- --installed
& $blender -b --offline-mode --python-exit-code 1 --python tests/crop_perspective.py
```

**macOS · Terminal**。在仓库根目录运行。Blender 安装于其他位置时调整第一行。

```sh
blender=/Applications/Blender.app/Contents/MacOS/Blender
session_dir=$(mktemp -d)
export BLENDER_USER_RESOURCES="$session_dir/profile"
mkdir -p "$BLENDER_USER_RESOURCES"
zip="$session_dir/raw_photo_editor.zip"
"$blender" -b --factory-startup --offline-mode --command extension build --source-dir blender_raw --output-filepath "$zip"
"$blender" -b --factory-startup --offline-mode --command extension install-file --repo user_default --enable "$zip"
"$blender" -b --offline-mode --python-exit-code 1 --python tests/native_install_smoke.py
"$blender" -b --offline-mode --python-exit-code 1 --python tests/batch_export_format.py -- --installed
"$blender" -b --offline-mode --python-exit-code 1 --python tests/crop_perspective.py
```

三项测试分别检查已安装扩展与 EXR 像素、整批 JPEG 编码和裁切几何及输出。每条命令应以状态码 0 退出；第一项会打印 `PASS installed ZIP`。安装与测试要沿用同一配置。安装后的测试需要已启用的扩展，所以测试命令省略了 `--factory-startup`。修改源码后，重新构建并在新的临时配置中安装即可验证新代码。

如果正在修改源码，希望先快速验证照片绑定，可直接加载 checkout。在上述 Windows 终端执行：

```powershell
& $blender -b --factory-startup --offline-mode --python-exit-code 1 --python tests/native_source_binding.py
```

macOS 将命令开头的 `& $blender` 换成 `"$blender"`。这条命令使用出厂配置；脚本自行注册源码中的扩展。测试发布包时再走上面的安装路径。

## 从症状定位代码

| 要修改或排查的行为 | 先看这里 | 如何验证 |
| --- | --- | --- |
| 切图、打开照片、增删或排序效果 | [compositor.py](../blender_raw/compositor.py) 的 `ensure_photo_scene` 创建照片 Scene；[scene_pipeline.py](../blender_raw/scene_pipeline.py) 的 `effects` 和 `upstream` 遍历启用的效果及嵌套节点。 | [原生 Scene](../tests/native_photo_scenes.py)、[源图绑定](../tests/native_source_binding.py)。切图残影需在真实窗口做 A → B → A，再读取 [Viewer 像素](../tests/native_photo_switch_ui.py)。 |
| 批量粘贴后串图，或修改副本影响原图 | [adjustments.py](../blender_raw/adjustments.py) 复制 Reader 之后的效果，保留目标原片；[native_effects.py](../blender_raw/native_effects.py) 处理可变节点组的独立副本。 | [批量调整回归](../tests/native_adjustments.py)检查来源、目标和保存重开。涉及 Undo/Redo 时另跑真实窗口模式。 |
| JPEG、PNG、TIFF、BMP 和 WebP 导入 | [raster.py](../blender_raw/raster.py) 处理方向、位深和色彩。[raw_backend.py](../blender_raw/raw_backend.py) 按来源选择解码流程。[naming.py](../blender_raw/naming.py) 避免覆盖图库原片。 | 运行[像素与 ICC](../tests/raster_pixels.py) 和[混合导入导出](../tests/photo_import.py)，加 `-- --installed`。 |
| 预览正确，导出分辨率或颜色异常 | [catalog.py](../blender_raw/catalog.py) 的 `request` 和 `_full_request` 管理预览及全尺寸缓存。[jobs.py](../blender_raw/jobs.py) 的 `start_export` 冻结批次；[worker.py](../blender_raw/worker.py) 的 `export_batch` 读取快照、渲染临时文件并写入目标。 | 先跑上面的批量编码测试，再按 [worker 测试](../tests/native_worker_export.py)传入一张可用的真实 RAW。检查最终文件尺寸、像素及各照片自己的设置。 |
| 自动曝光、高光和人脸 | [smart_exposure.py](../blender_raw/smart_exposure.py) 分区测光、加权人脸并限制提亮幅度。[smart_preview.py](../blender_raw/smart_preview.py) 管理交互队列。[compositor.py](../blender_raw/compositor.py) 写入 Meter Offset。 | 跑[测光和真实模型](../tests/smart_exposure.py)、[控制项和兼容性](../tests/developer_meter_controls.py)。实拍用 [smart_exposure_raw.py](../tests/smart_exposure_raw.py) 加 `-- "photo.dng" --export`。 |
| 低内存导出和中断恢复 | [export_memory.py](../blender_raw/export_memory.py) 判断能否省略三维层。[export_recovery.py](../blender_raw/export_recovery.py) 维护恢复目录、锁、原始计划和进度记录。 | 从干净配置运行 [low_memory_export.py](../tests/low_memory_export.py) 加 `-- --real-film`，再跑[跨进程恢复](../tests/export_resume.py)。实拍组合测试见[复测方式](render-audit.md#复测方式)。 |
| Film Simulation 预览拖动或过期输入 | [film_preview.py](../blender_raw/film_preview.py) 调度进程及草稿。[film_session.py](../blender_raw/film_session.py) 串行接收请求，分别管理高清和草稿渲染。 | [film_interactive.py](../tests/film_interactive.py) 加 `-- --real-film`，逐次检查高清预览与单次渲染的差异。 |
| 胶片颗粒偏色 | [grain_layout.py](../blender_raw/vendor/spektrafilm/grain_layout.py) 按实测密度曲线确定色层排列。两个着色器和粒径标定共用这一判断，构建见[第三方说明](../blender_raw/vendor/spektrafilm/NOTICE.md)。 | 安装后运行 [film_grain_layout.py](../tests/film_grain_layout.py)。加 `-- --pixels` 对比开启和关闭颗粒时的实际渲染。 |
| 合成器占用图像和后台快照 | [preview_guard.py](../blender_raw/preview_guard.py) 延后回收已替换的图像。[film_preview.py](../blender_raw/film_preview.py) 只写入当前照片场景和依赖项。 | [preview_guard.py](../tests/preview_guard.py) 加 `-- --installed`，验证合成忙时延迟、重新绑定、回收和场景隔离。 |
| Transform 方向、裁切边缘、透视与输出尺寸 | [八种朝向](../tests/transform.py) 比对旋转和镜像后的 HDR 像素与透明度。 [crop_geometry.py](../blender_raw/crop_geometry.py) 求坐标变换，[crop_node.py](../blender_raw/crop_node.py) 的 `terminal_dimensions` 按当前预览或导出尺寸计算最终画幅。[crop_editor.py](../blender_raw/crop_editor.py) 处理窗口交互，[crop_detect.py](../blender_raw/crop_detect.py) 处理自动找线。 | 像素与几何用上面的裁切测试。改手柄后另跑[窗口测试](../tests/crop_perspective_ui.py)；真实鼠标事件和完成标记的命令见[发布工作流](../.github/workflows/release.yml)。 |
| 胶片预览、预乘 Alpha、旧工程 | [film_bake.py](../blender_raw/film_bake.py) 取得渲染输入，[film_backend.py](../blender_raw/film_backend.py) 调用内置 Lite。[node_recovery.py](../blender_raw/node_recovery.py) 在加载时识别并旁路旧节点。 | 运行 [原生流程](../tests/native_scene_pipeline.py)、[Lite 组恢复](../tests/spektrafilm_recovery.py)、[旧节点旁路](../tests/retired_film.py)，追加 `-- --installed`。原生流程加 `--real-film` 需可用的 Metal 或 Vulkan 设备。 |
| Auto Level 自动取点、手动直方图、复制后适配 | [levels_node.py](../blender_raw/levels_node.py) 保持 Auto 的黑白端点线性映射。手动调整中间点后才生成分段映射。[levels_ui.py](../blender_raw/levels_ui.py) 在卡片内绘制 RGB 直方图、五条引导线及拖动控件。 | [实际像素与复制](../tests/auto_level.py)、[黑白位和旧图迁移](../tests/auto_level_black_floor.py)、[输入色域](../tests/auto_level_colorspace.py)、[GPU AUTO Viewer 和真实拖动](../tests/auto_level_ui.py)。Mac 见[beta.8 交接](auto-level-beta8-mac-handoff.md)。 |
| Retouch 磨皮、美白、均匀肤色 | [retouch_node.py](../blender_raw/retouch_node.py) 在合成器中分频处理。[人脸定位](../blender_raw/portrait_faces.py) 和 [皮肤分割](../blender_raw/portrait_mask.py) 输出三通道遮罩。模型来源与重建命令见 [NOTICE](../blender_raw/vendor/portrait/NOTICE.md)。 | [像素与控制](../tests/retouch.py)、[人像与眼下校正](../tests/retouch_ai.py)、[后台预览与缓存](../tests/retouch_preview.py) 均可在上述安装配置下加 `-- --installed` 运行。 |
| Retouch 逐脸遮罩与画笔 | [编辑器](../blender_raw/retouch_editor.py)和[绘制](../blender_raw/retouch_draw.py)处理临时会话，[选区与笔画](../blender_raw/retouch_mask.py)重放归一化坐标，[遮罩缓存](../blender_raw/retouch_maps.py)分别生成预览与导出遮罩。 | 后台运行 [人脸数据](../tests/portrait_people.py)、[画笔](../tests/retouch_mask_math.py)及[原生渲染](../tests/retouch_mask.py)，追加 `-- --installed`。窗口模式加 `--enable-event-simulate` 跑[交互测试](../tests/retouch_mask_ui.py)。[预设对照](../tests/retouch_calibration.py)可在 `--installed` 后接 sRGB 人像路径。 |
| 添加或调整菜单项 | [adjust_effects.py](../blender_raw/adjust_effects.py) 的 `NODES` 只收录 Blender 原生 Compositor 的 **Color → Adjust** 节点。照片工作区从 **Add Scene Effect → System Effects → Adjust** 进入。插件自研节点都由 [native_effects.py](../blender_raw/native_effects.py) 放在 **Add Scene Effect** 主菜单。保持画幅的自研调整节点列在 `PHOTO_NODES`。 | [菜单回归](../tests/adjust_effect_cards.py) 对照运行中的 Blender 检查节点类型和顺序。 |
| 一键补齐工作流 | [native_effects.py](../blender_raw/native_effects.py) 的 `_WORKFLOW_ENTRIES` 同时定义六种效果的菜单和排序顺序。仅按照片场景顶层卡片的类型标记匹配。 | 安装后运行 [photo_workflow.py](../tests/photo_workflow.py)。有可用的 Spektrafilm 后端时加 `-- --real-film`，逐像素对比一键和逐个添加的导出。 |
| 从 ZIP 首装失败，直接运行源码却正常 | [扩展注册](../blender_raw/__init__.py)和[原生面板](../blender_raw/native_effects.py)涉及 Blender 的受限注册上下文与注销顺序。 | [Extension Manager 测试](../tests/native_extension_install_ui.py)有 fresh、upgrade 和 restart 等模式；用独立配置和真实窗口复现。 |

**缓存与原片。** `Embed Originals` 随项目保存原始文件，`Pack Cache Images` 随项目保存已解码的预览。排查换机问题时，先确认原片是否可读，以及外部 DCP、ICC、LUT 是否仍能定位。导出需要匹配的全尺寸数据；若只有低分辨率预览，worker 需要重新读取原片。

**选择测试。** 仓库保留了早期实现的测试。例如 [packed_decode_cache.py](../tests/packed_decode_cache.py)、[cache_storage_policy.py](../tests/cache_storage_policy.py) 和 [spektrafilm_switch.py](../tests/spektrafilm_switch.py) 仍使用旧接口 `compositor.ensure_tree` 或 `photo.tree`。它们记录了需要保留的行为。要恢复这部分自动化覆盖，应先把用例移植到 `photo.scene` 和原生效果栈。真实 RAW、真实 GPU、窗口事件各有不同的前置条件，详见对应测试脚本和工作流。

## 渲染性能与稳定性

[双平台渲染审查](render-audit.md)记录了测试设备、同包校验值、计时范围、复测命令及尚未覆盖的硬件。请区分操作系统、图形 API 和实际设备。托管虚拟机可以验证原生库输出，不能用于推算用户显卡的性能。

修改胶片桥接后要重编对应的原生库，按 [Lite 构建说明](../blender_raw/vendor/spektrafilm/NOTICE.md) 检查资源和签名。在每个平台使用[批次对照](../tests/film_export_session.py)核对单帧与批次输出，再运行[后台渲染](../tests/film_worker_render.py)确认照片切换和实际 EXR 写入。Windows 托管机单独使用 Mesa 25.3.6 软件 Vulkan 驱动。验证用的驱动不会随插件分发。

### 连续大图导出和新建菜单

在 1.4.2-beta.1 及后续版本排查单张越来越慢时，先按下面的方法复测。旧版本的对照包也要用同一份测试脚本。两版分别装入干净的 Blender 配置目录，使用同一台设备，交换启动顺序再测一轮。保留首次用时和每个后续样本。命令中的大图为独立的 ICC 测试图，非同一文件的重复导出。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed --icc --width 6000 --repeat 7 --sequence --verify-float --resources --check-cleanup
blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed --icc --width 7008 --repeat 4 --sequence --verify-float --resources --check-cleanup
python3 tests/metal_scratch.py
```

- 逐张检查 `film_sha256` 和 `sha256`。前者覆盖原生 RGBA FP32，后者覆盖 JPEG 解码 RGB。人像另用 `--portraits` 代替 `--sequence`，同时核对非空遮罩的 `mask_sha256`。
- `capture_seconds` 是 Blender 捕获耗时，`film_seconds` 是原生调用耗时，两者均包含在 `capture_and_film` 内。整张计时已扣除像素摘要和测试用的遮罩读取时间。不要把有包含关系的列再相加。
- Mac 的 `before_film`、`after_film` 和 `after_export` 是进程当前物理内存占用，`peak_rss_bytes` 是历史峰值。已分配临时缓冲、避免的分配量、进程占用和系统可用内存含义不同。系统压缩、解压、换入和换出计数来自每次导出前后的 `vm_stat`，按实际页大小换算为字节，包含其他进程。进程读写计数来自 Darwin 的 `RUSAGE_INFO_V2`，也不能直接当成文件大小。
- `loaded_decodes` 与 `loaded_after` 只看插件缓存的 `Image.has_data`。在探针里访问 `Image.size` 可能重新加载文件。区分图像 ID 和已加载的像素，检查原始节点组标识和暂存 EXR。清理共享资源前先确认归属。
- 在 7 GiB 测试机上可加跑 `tests/film_mixed_batch.py -- --installed --expect-protection`。有更高工作集预算的机器可以省去该断言。用 `tests/metal_batch_factors.py` 做同进程对照时，脚本在 `--` 后只接受已校验的 1.4.1 原生库路径，在同一张照片上分别切换 Metal 缓冲复用与显影缓冲释放及结果交接。只在已触发保护的 Mac 测。
- 新建入口用独立配置的 Blender 窗口测试，先确保没有正在编辑的工程。执行 `blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/new_photo_editor.py -- /path/to/new-marker.txt`，使用本次专用的全新文件路径，检查标记文件内容为 `PASS`。覆盖原生保存提示、取消、普通新建、连续新建及保存重开。

### 自适应预览和 1:1 检查

在 1.5.0 测试版中，照片库界面已移除分辨率选项。保留隐藏的旧字段供旧工程和后台脚本读取。交互预览选档见 [adaptive_preview.py](../blender_raw/adaptive_preview.py)，视野和画布恢复见 [preview_view.py](../blender_raw/preview_view.py)。仅在主线程切换图像。缩放期间用原先的可用帧。不同尺寸的 Reader 与有独立白平衡或 LUT 的 Developer 需要同时就绪。后台导出仍然请求 `full`，禁止从 Viewer 取样代替原文件。

在临时配置中安装并启用同一份 ZIP 后执行以下测试。每次窗口测试使用不同的、尚不存在的标记路径，检查进程退出码为零、文件内容为 `PASS`，并搜索控制台的异常或上下文错误。窗口脚本会清空当前会话，请用独立 Blender 进程。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/adaptive_preview.py -- --installed
blender -b --offline-mode --python-exit-code 1 -P tests/adaptive_preview_decode.py -- --installed
blender -b --offline-mode --python-exit-code 1 -P tests/sony_arw6_synthetic.py
blender -b --offline-mode --python-exit-code 1 -P tests/raw_preview_resize.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/preview_view_ui.py -- /path/to/view-marker.txt
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/photo-marker.txt
```

在最后一条命令的标记路径后追加 `--rapid-switch` 可单独检查放大后解码未结束就切图、再返回的情形。与 1.4.2-beta.1 对照时，在旧安装包独立配置中运行最后一条命令，在新的标记路径后追加 `--baseline`。对照脚本自动选取旧版分辨率，计时不包含人工操作。两组使用相同的 3600×2400 JPEG 测试图。分别记录首个尺寸和中心像素匹配的画面、六节点就绪并稳定至少 650 毫秒的画面、焦点偏移和切图结果。两组画布缩放和实际处理量可以不同。另用下节的浮点值与输出像素对照验证导出画质。

#### 图块、切图与 Python 上下文检查

从 1.5.0-beta.4 起，[viewport_tile.py](../blender_raw/viewport_tile.py) 只在标准色彩管理和已验证的直通路径上请求图块。[film_tile.py](../blender_raw/film_tile.py) 用全幅底片宽度还原 DIR 扩散半径，预留边缘，再按 EXR 行方向裁回原始分辨率。[film_session.py](../blender_raw/film_session.py) 复用独立的交互预览会话。读取上一张完整适屏扫描的黑白点时，每次最多读 128 行。临时图块只在对应的 Image Editor 中绘制。检查旧缓存命中、切图、撤销、停用 Film 或改变参数后图块是否及时消失。

[gallery_prefetch.py](../blender_raw/gallery_prefetch.py) 最多预取过滤结果中相邻的一张 8 位 RGB 外链 JPEG，上限 2400 万像素。预取只产生暂存文件。真正选中后仍需核对当前解码键。以下脚本在启用插件的独立配置中运行。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/film_tile.py -- --installed --real-film
blender -b --offline-mode --python-exit-code 1 -P tests/gallery_prefetch.py -- --installed
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/deferred_viewer_ui.py -- /path/to/resume.txt
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/detail.txt --detail
```

在 1.5.0-beta.3 配置中，将最后一行的 `--detail` 换成 `--reference` 并更换标记路径。两组都在平移后的焦点附近放置两像素宽的明暗条纹，全幅通过 Viewer 浮点像素检查对比度。图块通过实际绘制后的帧缓冲检查对比度。`1:1 drawn` 是首次可辨条纹的时间，新版必须在旧尺寸 Viewer 上画出图块。原生 Viewer 和 POST_PIXEL 可能分属不同帧缓冲，无法读回旧版屏幕条纹时，单独报告 `1:1 Viewer` 的全幅就绪时间。另记 `zoom settled`、首次切到下一张和回看的耗时。全幅原图的 Reader 解码仍然需要完成，只有后续 Film 和显示能先处理局部。

1.5.0-beta.6 的平移测试使用 Eterna 250 和 Production 颗粒。先在新配置用 `--pan-grain` 记录初次放大、平移 30% 图宽和返回，再在 beta.5 用 `--grain-reference` 测相同条纹图到全幅清晰的等待时间。旧版没有两次额外平移，不能据此计算平移加速比。无颗粒对照两版均使用 `--detail`。每个窗口测试都用全新的标记路径。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/viewport_queue.py
blender -b --offline-mode --python-exit-code 1 -P tests/film_parallel_preview.py -- --installed --real-film
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/focus_zoom_ui.py -- /path/to/focus.txt
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/pan.txt --pan-grain
```

平移过程中完整扫描可能先于第二块到达。`PAN_GRAIN` 里的 `source viewer` 表示已切到整幅 Viewer，脚本会检查 1:1 缩放、平移中心误差和该处的两像素条纹。`source tile` 表示在绘制后的帧缓冲读到了局部结果。要单独验证第二块与返回缓存，在 `--pan-grain` 后增加 `--hold-full`。该检查会延迟绑定已完成的整幅扫描，强制验证两块真实纹理和第一块的复用。结果只用于功能验证，不能用于性能对比。

1.5.0-beta.7 与 beta.6 比较时，两版都用 `--pan-grain`，保持图卡、颗粒、平移距离一致，另在两个独立安装配置中交换运行顺序。记录 `PAN_WORKER` 和 `PAN_GRAIN`。后者为 `source tile` 时，`shared` 表示首个渲染进程也完成了第二块，`secondary` 表示另启了进程。诊断新版调度时另跑一次 `--pan-grain --trace-pan`。检查 `PAN_TRACE` 中的图块文件年龄、主线程取回、绘制、合成忙碌状态、平移防抖及提交时序。文件年龄依赖系统时钟，其他时间以进入 1:1 为起点，带探针的样本单列。

beta.8 起，主线程在首次绘制后的定时器回调中删除首块数组文件作为确认。前台渲染请求已经在队列中时，子进程最多给绘制留 700 毫秒，随后保留 320 毫秒接收平移。beta.9 起，如果此时连整幅请求都还未入队，则允许空闲进程继续接收平移。新的整幅或图块请求到达即可结束额外空闲，空闲总时限 15 秒。合成期间只能向已有进程提交上次已核对数据的裁片，不得访问节点树或启动新进程。带探针时检查 `offer True busy True`，代表确实在合成期间完成了提交。使用 `tests/viewport_queue.py` 验证错过接收窗口、延迟绘制、隐藏区域、撤销、取消以及请求到达后无需再次等待。

在启用插件的独立配置中检查方向键、按需检测、编辑遮罩和取消操作。前两条分别需要全新标记文件，后两条分别检查标准输出中的 `RETOUCH_MASK_UI_PASS` 和 `RETOUCH_STATUS_UI_PASS`。检查窗口退出码及 Python 异常，不能只看进程退出码。另用 `--browse` 在两个完整六节点场景之间交替模拟 12 次方向键。首个切换包含相关预取状态，另外 11 次检查重复浏览。脚本记录从注入按键到 Viewer 颜色和尺寸匹配的时间，定时器采样间隔为 80 毫秒，另报稳定时间。它不测量显示器实际扫描输出。

```sh
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/viewer_navigation_ui.py -- /path/to/arrows.txt
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/browse.txt --browse
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/retouch_mask_ui.py -- --installed
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/retouch_status_ui.py -- --installed
```

beta.11 的图块半径检查和查焦复测使用以下命令。图块半径检查从源码包读取胶片曲线，在修改胶片数据后重新运行。其余窗口用例需要新的标记文件。

```sh
python tests/film_density_bound.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/viewer_keep_focus_ui.py -- /path/to/focus-pin.txt
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/pinned.txt --pinned
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/early.txt --detail --early-zoom
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/trace.txt --pan-grain --trace-pan
```

用 `--pinned` 检查两张 1920×1280 图像在六节点下的连续查焦。第一次切到新照片，随后五次在已看过的两张照片之间切换。每次检查原尺寸 Viewer 的目标颜色、解码键和可视区域中心偏差。记录中的 `first` 是原尺寸 Viewer 首次具备目标颜色，`aligned` 还要求视野已经恢复到 1:1 且中心偏差小于一个像素，`settled` 则需处理结束且视野连续稳定。beta.13 的对照表开始记录两版的 `aligned`，更早的记录只检查最终定位。

改用 `--pinned-detail` 可以测锁定 1:1 后首次切图的局部清晰时间。只有第二张图卡有两像素条纹。脚本要求在屏幕绘制后看到该条纹，再检查最终 Viewer 的同一区域。看 `PINNED_DETAIL` 的 `tile_s`，单独记录整幅 Viewer 的 `first` 和 `aligned`。这组图卡与 `--pinned` 略有不同，不能混算。

用 `--pinned-paint` 单独验证锁定查焦。红图横纹和蓝图竖纹位于相同位置。脚本只在场景正确、达到 1:1、中心偏差小于一个像素且条纹方向正确时记录 `PINNED_PAINT`。原生 Viewer 和叠加层可能处于不同的帧缓冲中。`unobserved` 表示绘制回调未读到目标条纹，不能解读为图像没有显示。最终仍检查原生 Viewer 的颜色、条纹和焦点。对照应用用[录屏工具](benchmarks/preview-comparison.md)中的 `pin-blue` 和 `pin-red` 事件。

从 beta.20 开始，`focus_cache.py` 在 1200 万像素以内沿用缩略图的读回缓冲，更大的画面在 1:1 稳定后先由 `focus_memory.py` 检查余量。暂存区最多 1 GiB，分配后至少还需保留 512 MiB 或另一个暂存区的空间，取较大者。内存信息不可用时跳过。只保留可见部分，单份最多 32 MiB，总计最多四份、64 MiB。`focus_stamp.py` 核对来源、节点、显影和 Film 文件。任何新节点或显示变换在未经验证时应沿用原生 Viewer。回归测试沿用上面的界面命令，每次使用新的退出标记和独立 Blender 进程。

- `--pinned-reuse` 在首次访问后反复重绘，要求此后五次返回均在原生合成完成前看到正确条纹，交接后叠加层已释放。额外重绘会影响计时，单独统计。
- `--pinned-follow` 等原尺寸图稳定后再打开图钉，检查缓存建立，然后平移 27 像素，要求视区重新采集并能正确回看。平移期间不读回，停止约 700 毫秒后再核对已完成的场景和源图。
- `--pinned-large` 使用两张 6048×4032 图卡。要求四次切换的视区与最终 Viewer 的浮点数据逐值相等，检查回看时的条纹，且插件总共只读回两次大图。独立校验也需要整图读取，请给测试机留足内存。用 `tests/focus_cache_limits.py` 单独验证内存不足时跳过缓存。
- `--pinned-rapid` 连续按九次方向键。每次仅等待场景切换，检查已绘制区域、最终 Viewer 条纹、焦点和时间线帧号。
- `--pinned-sequence` 从第一张连续向右翻到第五张，再逐张返回。图卡通过条纹方向、间距和颜色区分。按窗口实际占用计算可保留的照片数，检查每次的命中和淘汰。最早被淘汰的照片必须重新从原生 Viewer 取得画面。
- 在 `-P tests/adaptive_preview_ui.py` 前加 `-P tests/focus_cache_guards.py`，末尾用 `--pinned-paint`。核对五处原始浮点值，修改显示设置、画布、曝光、色阶以及临时 JPEG 的时间戳。每次更改都必须阻止使用旧缓存。换成 `-P tests/focus_history_ui.py` 可复查真实撤销、重做和重新捕获。
- 后台运行 `blender -b --offline-mode --python-exit-code 1 -P tests/focus_cache_limits.py` 复核内存上限、淘汰顺序、边界、透明度和多窗口限制。将脚本换成 `tests/focus_handoff.py` 可复查旧完成通知和超时回退。

单独运行 `viewer_keep_focus_ui.py` 检查侧栏、跳过照片、不同尺寸、反射和纵横画幅。用 `blender -b --offline-mode --python-exit-code 1 -P tests/focus_handoff.py` 验证仅匹配的合成唤醒查焦，合成繁忙时有重试上限，缺少签名时回退适屏。用 `--early-zoom` 观察首次适屏时的放大，记录触发时的 Film 状态。用 `--trace-pan` 把解码完成、绑定、发出图块请求、主线程发现文件及其上传显示分开。带探针的时间用来定位等待，不合并到正常速度对照。

从 beta.17 的测试脚本开始，`PAN_PAINT` 在目标中心误差小于 3 个原图像素、上传的纹理覆盖取样区、帧缓冲能分辨两像素条纹时计时。`PAN_GRAIN` 仍记录测试定时器恢复后的时间。两者都从执行平移命令后算起，`0` 是平移到新区，`1` 是返回。若整幅合成先到，`source viewer` 表示改用 Viewer 像素检查，无法推断实际屏幕绘制时刻。

`--trace-pan` 还会让测试子进程通过 `tests/trace_pan_worker.py` 运行已安装的入口。父子进程共用单调时钟。`PAN_TRACE` 后第一列为相对放大操作的秒数。`worker` 行记录调用开始时间及该调用持续的毫秒数。`_detail` 包含 `_read_window`、`render_rgba` 和处理后写盘等操作，部分耗时重叠。`render_rgba` 包含原生调用及等待，不能当作纯 GPU 时间。测试探针随源码分发，日常预览不启用。

从 beta.21 开始，在 Mac 的单一标准彩色 Viewer 上，用 `--pan-grain --trace-pan` 检查首次放大。外链 JPEG 的 Reader 和 Developer 共用刚解码的同一份全幅 EXR、自动曝光关闭且适屏 Film 已就绪时，`request staged` 应早于 `bind reader`。若绑定后的输入仍匹配，`adopted` 表示沿用已绘制的图块。记录首次绘制、两次平移和整图稳定四个时间。用相同的两份安装包在独立进程按旧、新、新、旧、新、旧、旧、新的顺序运行不带探针的 `--pan-grain`，保留所有样本。Windows 将前后四次拆成两组。切勿把提前绘制当作整幅合成完成。

在安装包配置下运行 `blender -b --offline-mode --python-exit-code 1 -P tests/staged_detail.py`。脚本用临时图像和模拟的 Mac 任务测试提前请求、平移、超时、显示状态和输入失效。它不能代替 Metal 实测。换成 `tests/film_exchange.py` 检查可重新载入的显影图和临时蒙版在 Film 接收像素之后的释放条件及重新读取。

若要定位切图等待，在上面的 `-P tests/adaptive_preview_ui.py` 前加 `-P tests/switch_probe.py`，末尾选择 `--pinned` 或 `--browse`。同时保存标准错误流。每次进入 `gallery._activate` 时重新计时。`SWITCH_PROBE` 行给出主线程调用的开始偏移和耗时，单位均为毫秒。嵌套调用会重复计入时间，不能相加。合成结束回调、恢复查焦位置、缩略图读回和屏幕上实际显示的时间应分别查看。

可用自有的大尺寸原片复测实际画幅。第一条命令在后台比较旧、新颗粒边距，临时目录需要能容纳全幅浮点 EXR。第二条命令在窗口核对定点查焦，最后两个参数为已知的实际显影宽、高。请使用横向照片，避免在日志或仓库内提交私人照片。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/film_tile_raw.py -- /path/to/example.arw /path/to/example.dng
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/focus_zoom_ui.py -- /path/to/new-marker.txt /path/to/example.dng 3840 2160
```

#### RAW 首次放大、共享读回与人像内存

beta.23 在普通 LibRaw 外链原片上也能提前显示首个 1:1 图块。要求单一彩色 Viewer、标准显示、启用 View as Render、无平铺，且 Reader 与 Developer 的请求键和显影参数完全相同。默认 AUTO 校准、相机白平衡、无外观和 AS_SHOT 曝光才尝试。切换视图、曝光、显示设置或文件时丢弃不再匹配的请求。Mac 交接等待上限为 2.5 秒。Windows 工作较慢时若仍有局部任务在途或已有可绘制结果，最多可等到 10 秒。观察正常交接应在显示后尽快完成，超时则检查绑定后是否仍沿用同一请求。多个 Viewer、Apple RAW、自定义校准、实时美肤改变输入或实际几何变换继续按原有方式求值。

在已安装并启用插件的全新 Blender 配置下运行。窗口测试需要独立进程，每次换用空的标记路径。第二条可追加 `--trace-pan` 定位读回、上传及 Reader 交接，带探针的数据应单列。第三条只在本机读取自有原片，检查全幅线性像素、白平衡、相机校准、测光及平移读回，临时目录需能放下两份全尺寸 EXR。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/adaptive_preview_decode.py -- --installed
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/new-marker.txt --pan-grain --raw-dng
blender -b --offline-mode --python-exit-code 1 -P tests/raw_preview_io.py -- /path/to/photo.arw /path/to/photo.dng
blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed --width 4242 --repeat 2 --raw-dng --portraits --verify-float --resources --check-cleanup
```

`tests/dng_chart.py` 以未压缩 RGGB 传感器数据生成 DNG，不带内嵌预览。上述最后一条使用两张位置不同的人像，输出为质量 95 的 JPEG。替换 `--raw-dng` 为 `--icc` 可复测原来的 JPEG 输入。两版每张均核对非空蒙版、Film 浮点输出和 JPEG 解码像素。不要将计时与 JPEG 或不同尺寸的预览样本混合。

Mac 后台标准人像若满足条件，在原生调用前读取当前进程占用并查询设备建议工作集。检查 `metal_mode` 和 `scratch_saved_bytes`，同时记录 `scratch_allocated_bytes`、进程峰值及系统压缩量。内存节省按实际分配核对。系统计数包含其他任务。策略测试可用 `c++ -std=c++17 tests/metal_memory.cpp -o /tmp/metal-policy && /tmp/metal-policy`。修改 Metal 源码后按随库提供的 `build_macos.py` 重建 arm64 库并核验签名。

#### 跨尺寸预览和最终输出校验

在已安装并启用插件的空白配置中运行。前三项用于 Windows 和 Mac，最后一项要求能触发大图保护的 Apple Silicon 测试机。测试较早版本时去掉 `--require-reuse`。在内存预算较高的 Mac 上也去掉 `--expect-protection`。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/film_preview_session.py
blender -b --offline-mode --python-exit-code 1 -P tests/film_export_session.py -- --exact
blender -b --offline-mode --python-exit-code 1 -P tests/film_preview_exr.py
blender -b --offline-mode --python-exit-code 1 -P tests/film_mixed_batch.py -- --installed --expect-protection --compare-preview --require-reuse
```

用 `PREVIEW_GEOMETRY` 检查同一帧复用、换帧重建和独立渲染的浮点结果。EXR 用例可加 `-- /path/to/rgba.exr`，隔离测量已处理图像的读写和字节数。`--compare-preview` 对同一 Film 输入先做一次独立的预览渲染，再继续原有导出。核对 `PREVIEW_MIXED` 和 `MIXED_BATCH_ITEM` 的浮点摘要及保护模式。此项会改变设备负载，正常导出测速须另跑。

用 `blender -b --offline-mode --python-exit-code 1 -P tests/film_window_read.py` 单独复测显影 EXR 的图块读取。默认使用平滑渐变和随机浮点数据。追加 `-- /path/to/file.jpg /path/to/file.arw` 可对比自有原片，显影后的尺寸至少为 2048×1536。每张图取 10 处矩形，每处交错运行已安装的读取逻辑和按 ZIP 块对齐的四种批次，检查浮点位模式一致。计时包含打开和关闭文件，不包含生成测试文件、Film 渲染或图像上传。该实验不修改扩展行为。

若要在同一进程内排除两次启动间系统负载变化的影响，改用 `-- --paired 24 /path/to/file.arw /path/to/file.jpg`。每张图取 24 个位置，每个位置用 beta.17 固定 128 行的读法和已安装实现各读一次。读取顺序按 AB、BA、BA、AB 循环，左右区域交错，要求每个浮点数的位模式相同。次数可改为 4 的正整数倍。不清理系统文件缓存。这个对照只覆盖读取策略，两个完整安装包仍要各自验证。

用以下命令可在普通 Python 环境复核已提交的两平台对照表。安装包路径为可选参数。脚本校验版本与安装包摘要、按键顺序、预览时间先后、焦点漂移、相同平台和输入的胶片浮点、最终 JPEG 解码像素及人像蒙版摘要。它会列出有警告的测试，并在记录存在失败时退出非零。例如 beta.11 会报告 Windows 提前放大的失败。复核记录不能代替重新运行 Blender。

```sh
python tests/preview_records.py 1.5.0-beta.13 dist/raw_photo_editor-1.5.0-beta.13.zip
python tests/preview_records.py 1.5.0-beta.16 dist/raw_photo_editor-1.5.0-beta.16.zip
python tests/preview_records.py 1.5.0-beta.17 dist/raw_photo_editor-1.5.0-beta.17.zip
python tests/preview_records.py 1.5.0-beta.18 dist/raw_photo_editor-1.5.0-beta.18.zip
python tests/preview_records.py 1.5.0-beta.19 dist/raw_photo_editor-1.5.0-beta.19.zip
python tests/preview_records.py 1.5.0-beta.20 dist/raw_photo_editor-1.5.0-beta.20.zip
python tests/preview_records.py 1.5.0-beta.21 dist/raw_photo_editor-1.5.0-beta.21.zip
python tests/preview_records.py 1.5.0-beta.23 dist/raw_photo_editor-1.5.0-beta.23.zip
python tests/preview_records.py 1.5.0-beta.24 dist/raw_photo_editor-1.5.0-beta.24.zip
```

beta.23 的记录保留 macOS 15 的三次切图超时。校验历史数据时应区分记录完整性与产品是否通过测试。beta.24 增加同机四次独立的 6048×4032 JPEG 回访，每次在两张照片间切换四次。用 `tests/adaptive_preview_ui.py` 的 `--pinned-large` 模式，分别核对绘制时的条纹、原生 Viewer 的中心颜色、锁定位置和局部浮点像素。若超时，查看 `busy_ticks`、`mismatches`、`last_pixel` 和当前场景。两张图尺寸相同时，单看 Reader 和 Viewer 分辨率无法识别串图。

#### Windows 和 macOS 合成线程与人像导出

在 Blender 5.3 的 Windows 和 Mac 图形界面上，`native_preview.py` 让内置组与原控制卡共享处理树，保持相同输入，图形界面仍通过原卡片调整参数。副本、保存和独立渲染快照需要恢复原始链接。自定义结构、动画、静音和手动编辑要分别检查。用 `-P tests/context_probe.py -P tests/viewer_keep_focus_ui.py` 检查标准卡的工作线程 Python 调用次数，同时检查完整日志中的 `Python context internal state bug`。以下检查分别覆盖原生执行组的全浮点输出与保存重开、栈签名失效、遮罩边缘与后台预热。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/native_preview.py
blender -b --offline-mode --python-exit-code 1 -P tests/stack_signature.py
blender -b --offline-mode --python-exit-code 1 -P tests/portrait_mask_export.py -- --installed
blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed --width 4242 --repeat 1 --icc --verify-float --resources --check-cleanup --portraits --trace-setup
```

最后一项测量独立进程内第一张人像。每次都用全新 Blender 进程和对应版本的独立安装配置，不清空系统的驱动或文件缓存。`film_setup_wait_s` 是调用 Film 前仍需等待设备准备的时间，包含在 `film_seconds` 中。它无法测量后台准备的总成本，也不包含原生渲染调用内部的延迟初始化。常规对照不加 `--trace-setup`。

针对 Windows 软件 Vulkan 的计时差异，去掉上述最后一条命令的 `--portraits --trace-setup`，改用 `--trace-film-input` 单独启动八次。参数顺序为旧、新、新、旧、新、旧、旧、新。脚本在 Film 写入结果前计算输入 RGBA 和参数的 SHA-256，与输出摘要一并核对。计时排除哈希计算，但读取输入会改变缓存状态，故与普通测速分开。`film_cpu_seconds` 为原生调用期间整个进程内各线程的 CPU 时间之和，不能当成用户等待时间或 GPU 时间。

在同一台 Mac 上用两个版本的独立安装配置分别执行 `blender -b --offline-mode --python-exit-code 1 -P tests/metal_grain_parity.py`。逐项比较 `GRAIN_CHECK` 中所有浮点 RGBA 的 SHA-256。更改 `metal-grain.patch`、`metal_pipelines.py` 或 Metal 内核后，须按第三方声明重新构建并验证内核、动态库和对应源码的一致性。生产颗粒按实际 RGB 层数存储，光谱曲线表和 Synthesis 仍为原布局。

在 `--resources` 下，从 1.5.1-beta.1 起，Metal 计时来自同一次成功渲染。记录 `metal_setup_ms`（提交前准备）、`metal_command_ms`（指令耗时，分段时为各次同步计时之和）、`metal_gpu_ms`（设备时间戳，缺失时为 0）。这些值可能重叠，不能直接相加，也不能把两者之差全部归因于等待队列。比较首张耗时时交替版本顺序，逐台机器统计中位数、绝对偏差中位数与最长耗时。用 `scratch_allocated_bytes` 比较累计分配，用 `peak_rss_bytes` 单独评估进程峰值。

Windows 的 `native_install_smoke.py --require-gpu` 输出 `FILM_DEVICE`。面板和测试复用同一次 Vulkan 探测。设备名称反映当前进程的选择，并非独立导出进程的实时负载。用 `blender -b --factory-startup --offline-mode --python-exit-code 1 -P tests/film_devices.py` 从检出目录测试设备显示、缺驱动和软件渲染提示。

1.5.1-beta.3 修复了颗粒平面比 DIR 缓冲区小时复用量偏高的问题。用 `python3 tests/metal_scratch.py` 验证从实际补丁生成的 3、9、12 平面分配和生存期。用 `python3 tests/portrait_records.py dist/raw_photo_editor-1.5.1-beta.4.zip` 核对安装包 SHA-256、Windows 5.3.0 与 5.3.1 工作线程探针、两平台导出记录与同机像素一致性。该脚本验证已提交的 CSV，不启动 Blender。历史超时保留原始进程结果，区别于最终安装包的验收。macOS 15 与 26 的大图回访共用延迟刷新逻辑。在相同视域、相同参数和没有发生撤销的前提下，复用的选区只用于临时显示。切换结束仍要核对原生 Viewer 的像素。

#### 照片视口自动细化和方向键（1.5.1-beta.6）

在启用安装包的新配置里测试。每个窗口脚本使用独立且此前不存在的标记文件，退出后核对文件内容为 `PASS`，同时检查日志和退出码。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/gallery_filter_scope.py
blender -b --offline-mode --python-exit-code 1 -P tests/viewer_resolution.py
blender -b --offline-mode --python-exit-code 1 -P tests/viewer_priority.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/viewer_navigation_ui.py -- /path/to/arrows.txt
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/fit.txt --auto-full
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/dng.txt --auto-full --raw-dng
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/takeover.txt --auto-takeover --raw-dng
```

`viewer_resolution.IdleCanvas` 等待当前照片和视图稳定，再检查可用内存、缓存卷余量、原片和调整状态。适屏细化沿用 `adaptive_preview` 的原尺寸解码与视图恢复机制。第一遍 Film 忙时只允许提前读取，等校验通过才切换。连按方向键时检查当前照片的优先级和旧任务的退出。检查筛选、首尾边界、时间轴帧号、已有快捷键和临时工具时使用真实窗口事件。

`--auto-full` 的第一步应在没有任何缩放命令时完成。检查 Reader、Viewer、目标照片颜色、两像素线对和焦点，等待超过旧的降档延时后再按 1:1、回到适屏、向下和向上切换。每张图只允许发起一次原尺寸 Reader 解码。`--auto-takeover` 暂停接收解码结果，在尚未切换时放大和平移，然后恢复接收以检查焦点和任务数量。日志中的 first 是脚本首次读到匹配像素，settled 还包含防抖和稳定观察期。两者都受测试轮询、读回和画面合成影响。

默认导入时只有 Reader 和 Developer。在 `--auto-full` 后加 `--default-stack` 覆盖这条路径。用 `--auto-switch --raw-dng --default-stack` 替换 `--auto-full`，在首次原尺寸读取尚未提交时切走，验证旧任务取消、第二张图独立完成、切回后重新读取。验收包的记录可用 `python3 tests/viewer_records.py dist/raw_photo_editor-1.5.1-beta.6.zip` 核对。

Quick Cull 已在 beta.6 移除。历史验证命令 `python3 tests/quick_cull_records.py dist/raw_photo_editor-1.5.1-beta.5.zip` 只检查当时归档的 CSV 和安装包。

#### 六节点胶片预览分段测试（1.5.1-beta.7）

使用已安装扩展和独立配置。以下每行启动一个新进程，每次选择尚不存在的标记文件。确保不设置改变渲染路径的诊断环境变量。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/film_draft_source.py -- --installed
blender -b --offline-mode --python-exit-code 1 -P tests/fit_cache.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/all.txt --six-stages
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/grain-off.txt --six-stages --omit-grain
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/film-off.txt --six-stages --omit-film
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/raw.txt --six-stages --raw-dng
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/fit_revisit_ui.py -P tests/adaptive_preview_ui.py -- /path/to/fit-returns.txt --auto-look
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/stock.txt --edit-look
```

- `LOOK_FIT` 和 `LOOK_NATIVE` 都从选中照片开始，要求当前合成结果、照片身份、解码键、胶片签名、视野和像素相符。两列是累计时间。记录原始 Reader 到达的日志不可用于代替这两列。
- `STAGE_RESULT` 使用 3600×2400 图卡、Eterna 250、默认 Retouch 与 Transform、开启的 Auto Level。旁路只改胶片预览标志。跨进程差值含调度、缓存及后续合成变化。人像蒙版耗时另看 `jpeg_workflow_render`。
- `PERF_PASS` 由测试请求启用，分开记录输入、原生渲染与输出。主线程 `PERF_FILM _finish` 包含 `_bind_result`，不能相加。并行阶段可能重叠。
- `FIT_PAINT` 从照片激活开始，读取绘制后的屏幕中心 4×4 像素，核对当前照片。此时间只代表回访的临时画面。完整像素另看 `LOOK_NATIVE`。
- `LOOK_EDIT` 在 2304×1536 原尺寸任务进行时切到 Portra 400，分别量第一次有新参数的画面与最终完成。对比旧版本使用相同测试文件和独立用户配置。

归档后用 `python3 tests/film_preview_records.py dist/raw_photo_editor-1.5.1-beta.7.zip` 核对测试包、回访、换胶片以及四组同机人像导出。另在 Windows 用外部 Python 执行 `python tests/film_tile_size_compare.py C:/path/to/blender.exe`，指定已安装候选扩展的隔离配置。这个诊断脚本分别启动全新的 Blender 进程，只对子进程改变 Vulkan 图块宽高。输出依次为扩展版本、图宽、分块、Film 耗时、整图耗时、进程工作集峰值字节数、蒙版、胶片与成片像素摘要。进程工作集不能代表独显显存占用。

#### 渲染期间的交互与画质回归（1.5.1-beta.8）

在独立 Blender 用户目录安装上一版与本轮 ZIP。每次窗口测试使用未创建过的标志文件，退出码为零、标志存在且没有异常栈才算通过。带原生模块的测试必须用同一设备、相同驱动、相同脚本分别运行两份安装包。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/interactive_workers.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/live.txt --during-film
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/cancel.txt --cancel-export
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/fit_large_ui.py -P tests/fit_revisit_ui.py -P tests/adaptive_preview_ui.py -- /path/to/large.txt --large-fit
blender -b --offline-mode --python-exit-code 1 -P tests/film_stock_frames.py
```

- `--during-film` 在原尺寸 Film 尚未完成时放大到 1:1 并平移，再发送向下键。分别读 `RESPONSIVE` 的视图变化时间、场景切换时间、按键时任务状态和下一张的 `LOOK_FIT`。每次观察间隔约 80 毫秒。另一路 `HEARTBEAT` 以 20 毫秒为目标记录 Blender 定时器实际调度间隔，含截图核对、图像载入与绘制成本。不可当作帧率或把最长间隔归因于单个渲染节点。
- `--cancel-export` 在两张照片的六节点导出进入 Rendering 后切到第二张并取消。要求后台进程结束，临时目录释放，切图不回跳。后台单测另模拟进程拒绝退出、重复取消、取消后写完的最后一条进度、预览校验后文件变化。
- `--large-fit` 使用 4320×2880，检查 12 MP 以上不再为适屏缓存额外读完整张图。两个 `FIT_PROMOTE` 确认已完成的适屏图与原尺寸结果对应。三次 `FIT_PAINT` 必须核对实际屏幕颜色。再用 `LOOK_NATIVE` 检查原生接管。
- `film_stock_frames.py` 覆盖全部胶片和五组 Eterna 250 设置，按同一平台逐行比较两版的 `FILM_PIXELS`。Windows 测试的两个进程都设置 `SPEKTRAFILM_VULKAN_TILE_MODE=tiled`。测试后清除此环境变量。在 Windows 安装版的同一用户配置下，用外部 Python 依次执行 `python tests/film_dir_compare.py C:/path/to/blender.exe` 和 `python tests/film_pipeline_cache.py C:/path/to/blender.exe`。全幅、自动与低预算的浮点摘要要相同。若缓存只有驱动头，不能据此断言热启动加速。
- 六节点导出运行 `blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed --width 2304 --repeat 1 --icc --portraits --verify-float --resources --trace-setup --check-cleanup`。再替换为 `--raw-dng`，并把 JPEG 的宽度增至 3600 复测。三组均比较同机新旧版的蒙版、Film 浮点、成片解码像素。跨平台只在各自设备上比较两版，不能混用摘要。

#### 六节点分段与画面验证（1.5.1-beta.9）

在两个独立配置中分别启用 beta.8 和 beta.9，使用同一套脚本和同一台机器。各跑一次下列测试，保留原始 `JPEG_WORKFLOW_RESULT`。再将 `--icc` 换成 `--raw-dng`，将 `--identity` 换成 `--portraits`，交叉覆盖四种组合。可追加 `--trace-stages` 分别记录 Reader、Developer 和最终合成加文件写出。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed --width 2304 --repeat 1 --icc --identity --verify-float --trace-film-input --trace-setup --resources --check-cleanup
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/new-marker.txt --six-stages
```

- `--identity` 保留六个节点，前四个不调整图像，Film 使用 Eterna 250 和 Production 颗粒，最后启用 Auto Level。对照组应该仍有捕获，新版跳过捕获。人像对照开启 8 级平滑、98 级纹理、−0.25 EV 和水平翻转，两版都应有非空蒙版和中间捕获。
- 同机同输入比对原生 Film 入口 RGBA、渲染参数、出口 RGBA、解码后 JPEG 像素的 SHA-256。人像另外比对皮肤蒙版。保持 `capture_seconds` 与 `film_seconds` 分列，它们都包含在 `capture_and_film` 内。捕获涵盖上游合成和 EXR 写盘，不能归到单独的 Transform 上。硬件时间戳也不能直接与应用的墙钟时间相加。
- `--six-stages` 在最终画面就绪后比较新版直方图快速读取和强制读取整图的结果，输出 `SCOPE`。核对最低值、最高值、样本总量和 RGB 字节。对照计时会阻塞一次主线程，分析 `HEARTBEAT` 应优先使用不含该操作的 `--during-film`。
- 新版分别运行后台的 `tests/film_scope.py`、`tests/film_bake_fast.py`、`tests/levels_reductions.py -- --installed`、`tests/retouch_prune.py -- --installed` 和 `tests/film_parallel_preview.py -- --installed --real-film`。最后一项要检查真实快照和同源蒙版的 Film 输入，变更 EV、手绘、文件替换、打包以及历史操作的回退路径。GPU 对比可在窗口模式下运行 `tests/levels_reductions.py -- --installed --gpu` 并加 `--enable-event-simulate`。
- 平移测试按 1:1 首次显示时覆盖中心的那块纹理检查复用。立即放大后平移时，视口居中和实际平移可能各有一块纹理。要求移出时只新增一块，返回时命中原纹理。用 `--pan-grain --hold-full` 暂缓整幅图接管来验证缓存，速度另测。

归档后运行 `python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.9.zip`，校验安装包摘要、同机配对、分段时间、直方图数据上限、成片和中间浮点摘要。

#### 原尺寸 Film 复用与视口调度（1.5.1-beta.10）

先复跑上一节的四组六节点导出和 `--six-stages`。两版的前四卡直通时都应跳过中间捕获。再对新包运行下列测试，每次使用新的标志文件。把 `--raw-dng` 去掉可以验证 JPEG。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/film_reuse.py
blender -b --offline-mode --python-exit-code 1 -P tests/film_interactive.py -- --real-film
blender -b --offline-mode --python-exit-code 1 -P tests/portrait_mask_export.py -- --installed
blender -b --offline-mode --python-exit-code 1 -P tests/staged_detail.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/new-reuse.txt --reuse-export --raw-dng
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/new-edits.txt --reuse-edits
```

- `--reuse-export` 在 2304×1536 原尺寸处理完成后启动两个独立的导出进程，第一次允许复用，第二次强制移除候选。两行 `SCAN_EXPORT` 的命中标志依次为 True 和 False，SHA-256 必须相同。记录的是解码后的 32 位浮点 RGBA 和含启动、保存项目快照的整次导出耗时。该指标与 `jpeg_workflow_render.py` 在后台工作函数内的耗时口径不同。
- `--reuse-edits` 在此基础上改用手动黑白点再导出一对。Film 仍可命中，结果必须反映新电平。随后暂停实况，增加 1/3 EV，故意给第五次导出提供旧凭据。新输入必须拒绝旧扫描，并与第六次无候选对照逐位相同。
- `film_reuse.py` 另外验证单个 float32 像素变化、帧、设备标识、透明输入、草稿、损坏或删除的文件和历史回退。`film_interactive.py` 验证同一请求再次入队时仅合并已经成功验证的结果。`staged_detail.py` 模拟即时缩放值与实际画幅更新不同步，检查未重绘时不会发出旧中心图块。窗口回归另用 `--pan-grain --hold-full` 检查返回时纹理身份。
- `PERF_DIGEST` 在同一个 3600×2400 连续 RGBA 数组上比较 Blender 的 Python 默认实现与当前实现。两者必须得到完全相同的 SHA-256。窗口的 `identify_s` 包含设备、资源和像素校验，`hash_s` 是其中仅针对像素的时间。
- `portrait_mask_export.py` 将双轴滑动平均与原版转置实现逐位对照，并检查真实双人人像的面部几何和蒙版。不要更改双精度累加的次序或中间浮点舍入。
- 当前最终包可用 `python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.10.zip --platform Windows` 核对 41 条 Windows 记录与同版 Spektrafilm 原生资源。省略平台参数会同时要求 macOS 26 的同包数据，当前应报告缺失。Mac 中间构建在另一份 CSV，不能用于最终包验收。

#### 渲染中放大、设备复用与整帧传输（1.5.1-beta.11）

用两个独立的 Blender 配置安装 beta.10 和 beta.11，在同一台机器按旧、新和新、旧两个顺序运行六节点测试。下列窗口测试各自使用新的标志文件。用同一份测试脚本测两版。Windows 托管机用 OpenGL 显示界面、Mesa 软件 Vulkan 执行 Film，Apple Silicon 使用 Metal。性能数据只能在同一环境内配对。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/film_transport.py
blender -b --offline-mode --python-exit-code 1 -P tests/viewport_queue.py
blender -b --offline-mode --python-exit-code 1 -P tests/staged_detail.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/stages.txt --six-stages
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/zoom.txt --zoom-in-flight
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/switch.txt --during-film
```

- `PERF_READER` 是相对选片时间的原尺寸解码启动点。`PERF_PASS` 分开记录进程内部的输入、签名、Film、写入与校验耗时。`created` 和 `reused` 是同一会话累计值。它们只能证明设备会话复用，无法证明整条 Blender 合成链无 CPU 传输。
- `--six-stages` 在 Fit 和原尺寸计时结束后输出两个 `PERF_FRAME`。逐项核对整个 Film 图像和 Viewer 的 float32 RGBA 摘要。不要跨驱动要求同一摘要。原尺寸 EXR 的 `file_bytes` 是文件实际大小，和减少的未压缩通道字节数分开统计。
- `--zoom-in-flight` 在原尺寸 Film 开始后放大并平移，从帧缓冲读取目标位置 48×4 像素的两像素线对。如果 POST_PIXEL 只能看到覆盖层，在合成完成的原尺寸 Viewer 中读取同一目标位置的 48 个像素。首个清晰区域相对放大指令的耗时见 `PERF_ZOOM`。记录来源 `tile`、`viewer` 或 `viewer_pixels`。最后一种只代表 Viewer 像素可用，不能当作屏幕呈现时间。等到原尺寸画面接管，检查 `PERF_HANDOFF` 的中心偏移小于 3 像素、图块已退出，再用下键切图。另用 `--during-film` 在全图计算期间立即切图，核对是否仍在渲染、下一张 Fit 和心跳间隔。区分按键响应和可看见的清晰画面。
- 单独做 `--pan-grain --hold-full` 和 `--pinned-rapid` 时，测试在第一张缩略图稳定前暂停自动升档，随后恢复调度再手动放大。前者还故意延迟全图绑定，用于检查图块，不用于首屏或原尺寸计时。其余三种窗口性能测试不使用这些限制。
- `film_transport.py` 还检查 HDR、负值、行序、不透明通道还原、半透明回退、空间不足、项目打包、文件映射失败和未标记 RGB 文件拒用。保留 beta.10 的导出复用与改参对照。用 `python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.11.zip` 校验 Windows、macOS 26 与 macOS 15。另加 `--platform macOS-15` 可以单独核对 macOS 15。

#### 整图剩余时间、提前切图与图像绑定（1.5.1-beta.12）

在 beta.11 和 beta.12 两份独立配置复用上一节的 `--six-stages`、`--zoom-in-flight` 和 `--during-film`。每组跑旧→新和新→旧两个顺序。以下前三项只在新配置跑，第四项在两版分别跑。第五项只测新版，标志文件路径必须是新的。最后两条在仓库根目录校验已完成的记录。macOS 26 暂未分配到测试机。保留不带平台参数的三系统检查，缺少数据时它会明确失败。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/film_timing.py
blender -b --offline-mode --python-exit-code 1 -P tests/film_switch.py -- --real-film
blender -b --offline-mode --python-exit-code 1 -P tests/preview_binding.py
blender -b --offline-mode --python-exit-code 1 -P tests/preview_binding_benchmark.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/learn.txt --learn-scan
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.12.zip --platform Windows
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.12.zip --platform macOS-15
```

- `film_timing.py` 用可控时钟检查近期中位数、尺寸与配方隔离、无效样本、重叠、内存检查顺序及文件写入边界。进程重启会清掉统计。独立窗口首轮验证的是对应设备类别的初值。另用 `--learn-scan` 在同一会话先完成蓝色测试图，再在第二张红图的原尺寸 Film 处理中放大。检查 `PERF_TRAINING` 中的实际耗时扣除已过时间后与 `PERF_PRIORITY` 的剩余时间一致，随后按方向键返回蓝图。
- `--zoom-in-flight` 的 `PERF_PRIORITY` 以秒记录估算的整图剩余时间和第二进程从启动到首次绘制的预算。预算含保护余量。只有前者严格大于后者才考虑并发，仍需符合尺寸、内存及视口限制。`PERF_COLD_PROCESS` 记录实际启动。未到调度点就结束的案例没有估算值。比较 `drawn_s` 时务必附上 `draw_source`，再检查 `zoom_viewer_s` 和接管时位移。
- `film_switch.py` 校验提交前撤销、已提交回退、超时、快速 A→B→A 和改参。加 `--real-film` 在两次实际 GPU 调用之间撤销一个请求，核对设备复用及逐位相同的 RGBA。`--during-film` 区分下一张场景激活、正确 Fit 就绪、是否抢先取消、进程是否终止和下次设备复用次数。一次切图可能发生在提交之后。
- `preview_binding.py` 检查负值、HDR、半透明、草稿覆盖和恢复、蒙版首次读取与手绘修正。可选计时脚本每组用相同内容的 1024×640 ZIP EXR 运行 10 次，报告主线程绑定中位数（毫秒）与旧图回读次数。该脚本不包含渲染、窗口重绘和磁盘冷启动。
- macOS 15 另有 4 对同一安装包的放大实验。按 [测试分支](https://github.com/shawnyhu/RAW-Photo-Editor/tree/fbeb9b852cc83b7f67b448003ba8917fb395e04b) 在诊断组先运行 `tests/allow_cold_detail.py` 再运行 `--zoom-in-flight`，对照组只运行后者。诊断覆盖只在测试进程内生效。记录与新旧版本配对数据分开校验。

#### Film 原尺寸画面直接显示局部（1.5.1-beta.15）

在独立配置安装 beta.12 和 beta.15。用同一份 `adaptive_preview_ui.py` 跑 `--six-stages`、`--zoom-in-flight`、`--learn-scan` 和 `--during-film`。新增以下检查只在 beta.15 跑。每次界面测试都需要独立标志文件。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/film_region.py -- --real-film
blender -b --offline-mode --python-exit-code 1 -P tests/viewport_region.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/region.txt --zoom-in-flight --region-only
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/region-dng.txt --zoom-in-flight --region-only --raw-dng
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/region-switch.txt --zoom-in-flight --region-switch
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/region-controls.txt --zoom-in-flight --region-controls
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/region-fit.txt --zoom-in-flight --region-fit
```

- `--region-only`、`--region-switch`、`--region-controls` 与 `--region-fit` 仅在探针内抬高额外进程的时间预算，禁止额外冷启动。除提前回到 Fit 的探针外，均要求真实窗口已在小图上绘制当前原尺寸区域。不能用这四项来代替实际调度的版本对照。常规 `--zoom-in-flight` 和 `--learn-scan` 保留原时间判断。
- `--region-only` 等待整图接管并确认焦点偏差小于 3 像素，然后才读取完整的 `PERF_FRAME`。同机旧版 JPEG 对照用 `--six-stages`，DNG 对照用 `--six-stages --raw-dng`。分别核对两种输入的 Film 和 Viewer 摘要。不要跨设备比较哈希。
- `--region-switch` 在局部刚绘出时按下方向键，检查旧区域已经退出和下一张首屏颜色。此项故意不等整图，可能没有原任务的 `PERF_PASS` 和整图摘要。另用 `--during-film` 单独检查设备提交前切图。
- `--region-controls` 在原尺寸区域已经画出、Blender 仍在合成时关闭最后一个 Auto Level 节点，强制多次重绘。必须打印 `PERF_CONTROL live_edits=1 stale_draws=0` 并核对最后的 Film 与 Viewer 浮点摘要一致。未触发编辑也算测试失败。
- `--region-fit` 在扫描期间收到局部请求后立刻回到 Fit。检查请求消失、当前 Film 任务未终止、完整结果只生成一次、没有写局部或绘制旧区域，最后记录两份 `PERF_FRAME`。
- `PERF_ZOOM` 中 `region` 指已从全图浮点结果直接截取并实测绘出的区域。`tile` 是单独进行 Film 计算的图块。`viewer_pixels` 只证明原尺寸 Viewer 已有目标像素。`region_s` 只计工作进程内裁切、应用电平、羽化和文件发布的秒数，不含整图 Film 计算、已有的直方图统计、主线程读取或绘制。
- `tests/film_region.py` 和 `tests/viewport_region.py` 覆盖全图测光、手动五点、行序、透明度、空间限制、取消、编辑失效、平移时旧响应和交接竞争。Fit、导出和调参需撤回尚未被读取的 region.json，若文件已被占用，应直接丢弃结果。合成期间切换照片不等待工作进程退出。绘制前只读当前卡片与曝光等少量属性，完整签名和文件校验在定时器中完成。
- 校验归档中的单系统数据可用 `python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.15.zip --platform Windows`，或将平台替换为 `macOS-15`、`macOS-26`。不指定平台时要求三个系统全部有记录。

#### 直通扫描结束时切图（1.5.1-beta.16）

在两个独立配置中安装 beta.15 与 beta.16。所有窗口测试均使用本版 `tests/adaptive_preview_ui.py`，每次重启 Blender，使用新的标志文件。先跑上面各项的两个版本对照。再执行以下项目。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/film_switch.py -- --real-film
blender -b --offline-mode --python-exit-code 1 -P tests/film_transport.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/key.txt --zoom-in-flight --region-switch
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/key-dng.txt --zoom-in-flight --region-switch --raw-dng
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.16.zip
```

- 后台回归使用新版。覆盖设备提交前、设备计算中、刚返回、写出中途、导出抢占、超时、旧作业完成和快速切回。主进程和工作进程只在当前作业私有目录交换信号。未收到完成标志之前，不复用该进程或清理它的输入输出。
- 两张图各有标准六节点，开启 Eterna 250 Production 和 Auto Level。用 JPEG 为第一张，按旧版、新版、新版、旧版运行，再以 DNG 为第一张补一对。第二张始终为另一张 JPEG。探针固定选择原尺寸区域以覆盖切换时机，日常默认调度另测。
- `PERF_REGION_WORKER` 中 `start_s`、`submit_s` 记录从按键到发起和完成派发下一张 Film 的时间，`bind_s`、`bound_s` 为其开始和完成绑定。场景变化时间与 `LOOK_FIT switch` 的首屏时间单列。按键时旧任务未完成，不代表事件真正送达时它仍在运行。确认两个进程对象相同、设备仅创建一次、累计至少复用两次，另查 `killed` 与 `cancelled`。
- `PERF_SWITCH_FRAME` 比较同机下一张可见适屏图的完整 Film 与 Viewer 摘要。记录颜色、分辨率、图像身份与签名后再读回，仅用于测试。读取时间不计入首屏时间。正常整图及导出仍由上面的独立测试分别核对。

#### 切回照片、主线程间隔与 Reader 交换（1.5.1-beta.17）

在 Blender 5.3.1 两个独立配置中安装 beta.16 和 beta.17。先让蓝色测试卡完成六节点原尺寸预览，再打开红色卡，在 Film 扫描中放大和平移，等细节接管，再按方向键返回蓝色卡。两张均为 3600×2400 JPEG，开 Eterna 250、Production 颗粒和 Auto Level。每次重启 Blender 并给窗口测试一个新的标记文件路径。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/cache_buffers.py
blender -b --offline-mode --python-exit-code 1 -P tests/reader_transport_benchmark.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/ready.txt --learn-scan --trace-gaps --trace-passive
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/sample.txt --learn-scan --trace-gaps
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.17.zip
```

- `cache_buffers.py` 在后台使用真实 EXR 和隔离的窗口状态验证缓存清理。旧版可以丢掉仍有余量保留的 Reader。另测图像丢失、非缓存图像、内存上限、活跃与已修改图像、合成忙碌及无窗口模式。
- `--trace-passive` 按旧、新、新、旧顺序运行。计时中禁止测试脚本切片读取 Blender Image。仍检查场景、图像归属、预览签名、尺寸、焦点及局部帧缓冲的线对。若整图先就绪，只报告 `PERF_ZOOM_READY`。回到蓝色卡后继续观察至少 1.15 秒，停掉心跳，再读完整 Film 和 Viewer 浮点数据，验证有限值、中心颜色和两种摘要。同机四组必须分别相同。
- 省略 `--trace-passive` 时按旧、新各跑一次，保留每次颜色、画布和对比度验证。`LOOK_*` 包含实际读回成本。`PERF_READY_*` 记录满足检查的时刻，不能与前者直接比较。`PERF_RETURN_PAINT` 是按键至缓存纹理绘制调用返回的时间，无法测量显示器何时呈现。`PERF_RETURN_COST` 对同一次切换分别统计打开照片和读取尺寸的调用次数与总毫秒数，存在嵌套。
- 定时器目标间隔 20 毫秒。`PERF_GAP` 最多列出 24 个大于等于 80 毫秒的长间隔，附起止阶段、合成任务状态、重绘回调次数及函数重叠耗时。重叠时间不能相加，边界状态不能证明整段都在合成。最长间隔不等同于可见卡顿时长。`probe_read` 只统计测试脚本的 Image 切片，插件自己的读回始终保留。
- `reader_transport_benchmark.py` 单独按 ZIP、无压缩、无压缩、ZIP 各写一次全浮点 EXR。输入为含噪纹理经 JPEG 编解码后的图像和模拟解马赛克后的相机 RGB。记录写入、创建 Blender Image 并读入、释放缓冲后重载及字节数。对比完整 RGBA、白平衡和测光数据。未清除系统页缓存，不能据此推算冷磁盘速度。此实验不修改插件的存储格式。

#### 已保存缩略图的适屏回访（1.5.1-beta.18）

沿用上一节切图测试，改为同机 beta.17 对 beta.18，使用本版探针。普通读回与被动计时均保留。增加以下窗口检查。

```sh
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/fit_revisit_ui.py -P tests/adaptive_preview_ui.py -- /path/to/look.txt --auto-look
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/fit_large_ui.py -P tests/fit_revisit_ui.py -P tests/adaptive_preview_ui.py -- /path/to/large.txt --large-fit
blender -b --offline-mode --python-exit-code 1 -P tests/fit_cache.py
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.18.zip
```

- 窗口测试对每张卡使用原生 Viewer 完成检查，再往返切换三次。缓存绘制需通过当前照片、朝向和真实帧缓冲颜色验证。1244 万像素的大图检查两次从适屏代理到原尺寸的缓存升级，确认大图读回上限不变。
- 记录 `PERF_RETURN_COST` 中按键后的 `_read_small` 和 `reuse_thumbnail` 次数与毫秒数。仅当 `PERF_GALLERY_REUSE True` 出现时才能认定主动复用。只看 `_read_small` 为零会把结束过早、作业忙碌或被取消混进来。普通读回测试可能早于缩略图定时器退出，优先检查被动计时。
- `fit_cache.py` 覆盖同值但属于另一轮的合成结果、同尺寸换图、缩略图替换或缺失、另一个视口、合成中断、再次调参、导出、忙碌、残留覆盖层与空帧恢复。计时测试完成后再独立核对整幅浮点摘要。切换场景的事件时间、GPU 绘制提交、完整合成就绪与实际像素取样分列记录。

#### Reader 合成与原尺寸 Film 提交（1.5.1-beta.21）

在 Blender 5.3.1 的两个独立配置中分别安装 beta.18、beta.21，始终运行同一份 beta.21 探针。每个场景使用新进程和单独的标记文件。JPEG 两组交换运行顺序，DNG 各一组。同机比较同一用例的完整 Film、Viewer 浮点摘要。

```sh
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/native.txt --six-stages
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/zoom.txt --reader-zoom
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/switch.txt --during-film
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/reader-key.txt --reader-switch
blender -b --offline-mode --python-exit-code 1 -P tests/viewport_region.py
blender -b --offline-mode --python-exit-code 1 -P tests/film_switch.py -- --real-film
blender -b --offline-mode --python-exit-code 1 -P tests/viewer_resolution.py
blender -b --offline-mode --python-exit-code 1 -P tests/staged_detail.py
blender -b --offline-mode --python-exit-code 1 -P tests/film_scope.py
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.21.zip
```

- 前两条命令加 `--raw-dng` 重复。正常适屏测试从选中照片计至完整 Viewer 通过检查。`PERF_BIND first` 记录原尺寸 Reader 绑定，`PERF_REFINE first` 覆盖这一轮发布及调度。后者返回时已持有同场景的 Film 作业记为 `launched=True`。以第二次 `PERF_FILM first _start scan` 入口减绑定结束计算提交等待。这是主线程调度间隔，设备仍需读入、渲染及交接。
- `--reader-zoom` 在原尺寸 Reader 首次可见于测试定时器时放大并平移，允许 Blender 正在合成，也允许 Film 尚未提交。记录 `PERF_READER_ZOOM` 的触发时刻及两个任务状态。目标区域绘制及完整 Viewer 接管均从操作计时，验证交接焦点。比较时同时看从选片到操作的时间。`--during-film` 在全幅扫描已派发且未完成时放大、平移、切图，检查按键时任务状态和下一张照片的归属及颜色。
- `--reader-switch` 在两版同一个 Reader 事件后放大、平移并于下一轮切图。按旧、新、新、旧顺序。与 `--during-film` 分开报告，旧版后者会比 Reader 绑定晚一次合成。窗口内按键响应取按下至场景变化，下一张适屏以完成的真实 Viewer 为准。不要因场景已切换就认为已显示下一张完整效果。
- 仅 beta.20 实验记录了 `PERF_CLAIM_WINDOW`。重载时即使额外留出时间仍可能在切图前进入设备调用。beta.21 已移除固定等待，Windows 软件或未知 Vulkan 设备保留常规调度。验收时必须同时检查设备名与 `refine_launched`。`PERF_REGION_OFFER` 报告请求局部时是否仍在合成。只有 `PERF_ZOOM` 的 `source=region` 表示它确实先被用户看到。运行 `viewport_region.py` 验证预读数据在签名复核前禁止显示。
- 在 `--reader-zoom` 或 `--six-stages` 后另加 `--trace-gaps` 可诊断长间隔。原始最大值含测试过程，`probe_read` 和 `probe_digest` 分别记录当前测试的像素切片与整幅摘要。`max_no_probe_ms` 只统计至少 80 毫秒且不与上述操作重叠的间隔，无法由此推断视频帧率。测完后等待测试进程回收完所有子进程再移除输入图片。
- 为复现旧窗口，`--learn-scan` 和 `--zoom-in-flight` 的局部竞争、撤回、改参、切图、被动回访测试单独加 `--serial-reader`。只在测试中关闭提前提交，结果记录 `PERF_SERIAL_READER`。这些数据用于验证回退路径，不能混入正常时序的性能统计。
- `viewer_resolution.py` 与 `staged_detail.py` 约束尺寸、内存、会话、视口和修订号等前提。`film_scope.py` 用同一份包含表头的 4,000,012 字节数据检查系统和回退校验，交错各四次记录中位数，并拒绝单比特损坏。窗口内的 `PERF_SCOPE` 还包括文件读取及样本检查，不应与独立校验耗时相加。

#### 让 Reader 和 Film 一起交给视口（1.5.1-beta.22）

对比 beta.21 和 beta.22 时沿用上节的两套独立配置、相同的 Blender、UI 探针与配对顺序。两边都使用 beta.22 的测试脚本。保留 `--six-stages`、`--reader-zoom`、`--reader-switch`、`--during-film`，前两项还要加 `--raw-dng`。额外检查渲染中更换胶卷和安装包对应的数据。

```sh
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/stock.txt --edit-look
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.22.zip
```

- 单窗口、单个标准 sRGB Viewer、六节点可直接读相同的线性 EXR、原尺寸 200 万至 1200 万像素、设备会话可复用并且内存足够时，才有机会走这条路径。当前以 Mac 上的普通图片和默认相机白平衡的 LibRaw，以及 Windows 上硬件 Vulkan 的同类 LibRaw 为限。Retouch 与 Transform 必须不改变输入，自动曝光须为 As Shot。其他情况沿用常规处理，包括 Windows 软件或未知 Vulkan 设备。大图的内存保护继续生效。
- `viewport_tile.stage` 只接收本次刚完成的解码。适屏时，`adaptive_preview.native_snapshot` 冻结文件身份、选择序号、配方、曝光和视口信息。`film_preview.defer_native_fit` 使用已有队列和工作进程，保持适屏 Reader 与 Film 不变。1:1 可以申请正在计算的全图中的可见区域。手势结束后，`publish_native` 重建请求并核实文件与视图，再绑定原尺寸 Reader、根据实际图重新签名。同一轮定时器完成 Film 交付。后续模板、导出和缓存仍需原来的完整校验。
- 预览探针将 `PERF_DEFER first` 或 `PERF_REFINE first` 的开始时刻作为本轮细化的共同起点。前者是推迟绑定的路径，后者是原有路径。`native_from_refine_ms` 到 Film 提交为止。推迟绑定时 `native_dispatch_gap_ms` 留空，因为 Reader 原图在扫描后才绑定。以选片到 `LOOK_NATIVE first` 判断完整预览，避免把后台完成误作屏幕已更新。
- `--reader-zoom` 和 `--reader-switch` 取首次观察到推迟扫描或原尺寸 Reader 的定时器回调，记录 `trigger_elapsed`。另记操作到局部像素、完整 Viewer、下一张照片适屏的时间。检查在 `PERF_BIND` 前发起的放大能接回整图。比较 Film 与 Viewer 的 float32 数组摘要、构图漂移和重复请求次数。只在 `--six-stages` 与 `--reader-zoom` 下采集 `PERF_INTERMEDIATE`，记录本轮细化返回后到 Film 交付前采样时检测到合成器或渲染忙的次数，不能排除采样间的短任务。
- `staged_detail.py` 覆盖切到另一张再返回、原片和 EXR 原位替换、曝光和胶卷变化、绑定时原片被换以及保留最新平移中心。`film_switch.py` 覆盖手势中保持已完成的任务、导出抢占、工作进程退出和损坏的交付证明。仅当 Reader 已切换且 Film 绑定失败时才让正常队列补算原尺寸扫描。失败发生在切换前时保留已验证的适屏状态，由正常细化流程接管。

#### 单独量出交付时的界面停顿

```sh
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/gaps.txt --six-stages --trace-gaps
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/passive.txt --six-stages --trace-gaps --trace-passive
```

- 第一条在 Windows 与 macOS 26 上运行，另把 `--six-stages` 换为 `--reader-zoom`。两种操作各测两对，交换顺序。对应 `1.5.1-beta.22-gaps.csv` 的 `sample` 行。首轮用 `ebcdd69` 的探针。
- 第二条使用 `20a2d68` 的探针。只在两版 macOS 上按旧、新、新、旧测四次，对应 `passive` 行。计时中使用签名、尺寸、构图和稳定状态，不让测试主动读取浮点像素。停止计时后校验 Film 和 Viewer。两版均用同一个探针。确认 `read_count` 和 `digest_count` 都为零。
- `PERF_GAP` 保留最长的 24 个至少 80 毫秒的定时器间隔，`PERF_GAPS` 汇总所有间隔。`max_no_probe_ms` 完全排除带有取样和摘要的区间。绑定与恢复列只列出跟踪中出现的对应间隔，缺失表示未观察到，不代表耗时为零。各回调可嵌套，勿把父子耗时相加。测试中单条长间隔也不等同于输入延迟。

#### 检查 Viewer 尺寸时避免整图回读（1.5.1-beta.23）

Blender 5.3.1 的 [Image.size](https://github.com/blender/blender/blob/v5.3.1/source/blender/makesrna/intern/rna_image.cc#L509-L528) 会[请求 CPU 缓冲](https://github.com/blender/blender/blob/v5.3.1/source/blender/blenkernel/intern/image.cc#L5043-L5074)。如果合成器刚改写了 GPU 纹理，取得尺寸也可能触发[等待和下载整帧](https://github.com/blender/blender/blob/v5.3.1/source/blender/imbuf/intern/allocimbuf.cc#L282-L307)。[编辑器的实际缩放比例](https://github.com/blender/blender/blob/v5.3.1/source/blender/editors/space_image/image_edit.cc#L244-L302) 可以使用 GPU 缓冲。升级 Blender 后要重新检查这两条路径。

`preview_view.viewer_size` 用 [View2D 的窗口范围](https://github.com/blender/blender/blob/v5.3.1/source/blender/editors/space_image/space_image.cc#L681-L705) 和 `space.zoom` 反推当前缓冲的尺寸。横向为窗口宽度除以归一化视图跨度，再除以实际水平缩放比例。纵向同理。不要用刚设置的 `zoom_percentage` 替代。仅限已加载、处于查看模式的合成 Viewer，100% 渲染尺寸且短边超过 256 像素。两轴与场景尺寸的误差都必须小于 0.05 像素，否则仍读 `image.size`。同一场景与 Viewer 身份、照片解码键、调色签名和构图检查仍然独立执行。

渲染窗口大小刚发生变化时，标题栏可以在主区域之前先重绘。此时缩放比例使用新窗口尺寸，坐标换算还有可能使用旧的 [View2D mask](https://github.com/blender/blender/blob/v5.3.1/source/blender/editors/interface/view2d/view2d.cc#L1640-L1655)。用 `_current_bounds` 检查右上角内侧半像素是否仍可见，右边和上边外侧半像素是否分别被裁掉。若 Blender 更改 `V2D_IS_CLIPPED` 哨兵，两项快速路径测试应该失败，插件仍会回退。可在全新默认布局中为下方第一条命令的标记文件参数之后追加 `--resize-header`，验证同步改变 Viewer 缓冲尺寸和分区宽度时，标题栏首次读取也与实际尺寸相同。

沿用上一节的安装和六节点测试。三平台主对照两版都用 `e6f862d` 的测试脚本。另测 `--resize-header`、Reader 加载和被动 DNG 时，用本版源码包内增补后的脚本。用新的结果文件路径分别运行以下命令，最后一条在取得三平台记录后运行。

```sh
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/preview_view_ui.py -- /path/to/views.txt
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/viewer_keep_focus_ui.py -- /path/to/pinned.txt
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/idle.txt --six-stages --trace-gaps --trace-passive
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.23.zip
```

- 前两项用候选版验证两个编辑器、缓冲切换和跨照片焦点。第三项在同一台机器上按旧、新、新、旧分别启动 Blender。常规的 `--six-stages` 和 `--reader-zoom` 仍单独读取像素，计时不能与这组混用。
- 被动探针在当前编辑器的 `POST_PIXEL` 记录最近一次绘制时间、Viewer 身份、构图和完成标记对象。定时器核对同一个对象、照片、解码键、Film 签名和适屏构图后才记录就绪。它不主动读取 Viewer 尺寸和像素。保持完整预览至少 2.6 秒，停止心跳计时后再验证中心像素及 Film、Viewer 全帧浮点摘要。绘制回调无法测量显示器实际发光时间。
- `PERF_GEOMETRY` 只统计首次自动细化期间 `capture_views` 的次数、单次最长耗时和 `_read_size` 返回原尺寸的次数。旧版无这个入口，记作 `NA`。零回退不代表 GPU 与 CPU 之间没有其他传输。结合 `PERF_GAPS` 和 `PERF_GAP` 里的重叠回调区分视口查询、文件加载、交付和绘制的开销。

**复测静止时的 Reader 加载实验。** 在 macOS 26 的一次性配置中，每轮使用全新标记路径和脚本生成的输入。为 JPEG 跑以下命令，为 DNG 另加 `--raw-dng`。每类输入使用 `normal`、`idle`、`idle`、`normal` 顺序。实验脚本只在本次 Blender 进程中改变加载时机，不修改安装包。不要把脚本放入正常工作区的启动项。

```sh
RPE_FIT_READER=normal blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/fit_reader_probe.py -P tests/adaptive_preview_ui.py -- /path/to/reader.txt --six-stages --trace-gaps --trace-passive
```

检查 `PERF_IDLE_POINT` 在两种模式下都出现。只有 `idle` 应该出现一次 `PERF_LOAD idle photo idle`。同次加载与绑定的 Reader 图像 ID 应一致。按角色与阶段分别累加 `PERF_LOAD` 的最后一列毫秒值，另外记录心跳间隔和停止计时后的图像摘要。交付时加载变快还需结合扫描中途的停顿判断。

**复测放大与缓存回看。** 在同一台 macOS 26 机器上分别安装 beta.22 和 beta.23，按新、旧、旧、新启动。每轮各执行一次 `--reader-zoom --raw-dng` 和 `--learn-scan --serial-reader --trace-gaps --trace-passive`，相邻轮次对调两项顺序。用 `PERF_ZOOM`、`1:1 Viewer` 分别获取前一项放大后的局部与整图用时，后一项记录 `PERF_RETURN_PAINT`、`PERF_READY_NATIVE switch`。保存 `PERF_FRAME` 或 `PERF_PASSIVE_FRAME` 两个摘要和窗口漂移。三个归档文件都由 `six_node_records.py` 读取。

#### 优先显示已完成的 Film 区域与缓存照片（1.5.1-beta.24）

**原尺寸细节。** 过去交互式预览中的 Film 全图要先校验，再次扫描整张照片测量极值，采样、校验并写出直方图后，才可响应窗口请求。现在 `film_backend._validate_output` 在恢复不透明度并验证浮点输出时同步测量全图 RGB 极值。每次处理 64 行。RGBA 连续存储时可一起归约，极值恰为 1 时另查 RGB，排除填入的不透明度。负零可能导致同值异号，保守地让原实现按原顺序归约。异常浮点值仍然拒收，半透明、特殊布局等帧保留原检查逻辑。

`film_session._publish_region` 按完整扫描结果发布可见裁切，Auto Level 仍取全幅黑白点。随后写出完整图像，`film_scope.write_opaque` 按 Blender 的自下而上顺序只取所需的直方图样本。二进制头、采样步长和校验协议不变。导出不使用这条交互式测量路径。没有更改 Film 配方、原生库、Production Grain 或色调映射。该优化只能缩短原生计算**结束后**的部分等待。

**适屏回看。** 在单窗口、未固定焦点、已有解码且画幅相同的情况下，`focus_cache.fit_candidate` 可以提示一张超过 400 万、至多 1200 万像素的照片有缓存。这个提示只决定是否暂缓重设 `compositor_effects.active`。`show_fit` 继续验证文件、Reader、节点和显示状态，绘制前再次检查屏幕、视图和控制项。在安全且空闲的情况下，校验失败就立即恢复合成。成功时先给缓存一次绘制机会，由定时器在绘制后请求原生合成。等待预算为 100 毫秒，主线程忙时计时器会晚到。若 Blender 已完成相同合成，则不再重复请求。中断后切回、固定焦点、导出和多窗口等情况继续使用原恢复逻辑。

**复测。** 两版使用相同测试脚本、独立安装目录和新的标记文件。运行上一节的六节点测试，另检查以下项目。

```sh
blender --offline-mode -b --python-exit-code 1 -P tests/film_scope.py
blender --offline-mode -b --python-exit-code 1 -P tests/film_region.py -- --real-film
blender --offline-mode -b --python-exit-code 1 -P tests/focus_handoff.py
blender --offline-mode -b --python-exit-code 1 -P tests/fit_cache.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/new-dng.txt --reader-zoom --raw-dng
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/new-return.txt --learn-scan --serial-reader --trace-gaps --trace-passive
python3 tests/film_scope_benchmark.py
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.24.zip
```

- `PERF_RETURN_STAGES` 从切图开始计秒。`offered_s` 为完成缓存检查，`position_s` 为首个有效绘制位置，`draw_s` 为调用纹理绘制之前。`PERF_RETURN_PAINT` 记绘制调用返回时间，不等同于显示器扫描完成。`deferred` 记录是否采用暂缓刷新，`composite` 采样首次定位时原生合成是否在运行。
- macOS 26 在独立任务按新、旧、旧、新额外各跑一轮 DNG 与回看并交换两项顺序。比较同一对 Film 和 Viewer 摘要，单独保留这批结果。不要将被动回看和主动读回探针混为同一指标。
- 另开一台 macOS 26 运行器，只做 DNG 放大。为上述 `--reader-zoom --raw-dng` 加上 `--trace-gaps`。按旧、新、新、旧和新、旧、旧、新启动八个独立进程，分别记适屏、原尺寸原生调用、局部绘制、整图和心跳。
- `film_scope_benchmark.py` 需要 NumPy、OpenImageIO。它只测原生计算结束后的校验与直方图处理，断言脱离采样点的极值、文件字节与摘要完全一致。其计时不能代替 Blender 实际渲染。

#### Film 进程预热与适屏绘制确认（1.5.1-beta.25）

**首次打开。** `film_preview._likely_direct` 只决定预热哪个进程。六节点中的 Retouch 和 Transform 均为恒等变换时，可以在 Reader 运行期间启动扩展自带的 `worker.py`，使用 Blender 自带 Python 读入已验证的线性 EXR。提交时仍由 `film_bake.direct_raw_image` 判定实际输入。场景快照必须交给后台 Blender。已有可复用的 Blender 会话时沿用它。独立进程启动失败或意外退出时回退，不能无限重试。设备、管线和可复用资源留在同一 Film 会话内，进程之间仍通过文件传递完整输入和结果。

**显示顺序。** `edited_preview._after_paint` 仅处理已提前准备原图的单视口小图。绘制回调只标记匹配的窗口、场景、屏幕、区域、视口和 Viewer。计时器核对同一完成令牌、照片、解码、缩放与视图，排除忙碌、交互、切图及导出后，走原来的缩略图提交与细化路径。未命中保留原 350 毫秒等待。保留内存与磁盘检查。较大的缩略图读回仍可能阻塞主线程，排查时看无测试探针干扰的最长心跳间隔。

**测量。** `PERF_SESSION` 是请求启动 Film 进程的时刻。它不代表设备已经就绪。`PERF_PREPARED` 只在有提前提交候选时出现。诊断模式下 Mac 的 `PERF_PASS` 还包含同次扫描的 Metal 计时。GPU 时间包含在命令时间中，不能相加。线程组试验使用 beta.24 的原始二进制。DNG 提前解码试验只在专用进程用合成图运行。两者均不修改用户偏好。使用上一节的环境，按需追加以下检查。每次使用独立配置、充足临时空间和不存在的标记路径。

```sh
blender --offline-mode -b --python-exit-code 1 -P tests/film_interactive.py -- --real-film
blender --offline-mode -b --python-exit-code 1 -P tests/film_parallel_preview.py -- --installed --real-film
blender --offline-mode -b --python-exit-code 1 -P tests/metal_preview_groups.py
blender --offline-mode --enable-event-simulate --python-exit-code 1 -P tests/film_decode_trial.py -P tests/adaptive_preview_ui.py -- /tmp/trial-ok --reader-zoom --raw-dng --trace-gaps
blender --offline-mode --enable-event-simulate --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /tmp/camera-ok --camera-source "$PHOTO" 7008 4672
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.25.zip
```

`metal_preview_groups.py` 仅用于 Apple Silicon。`film_decode_trial.py` 对应 beta.25 的实验，复现该版时在 DNG 试验命令末尾可加 `--trace-draw`。同一视口的 `PRE_VIEW`、`POST_VIEW` 和 `POST_PIXEL` 给出两段主机墙钟时间，记录为 `PERF_DRAW`，长心跳中的交集记在 `PERF_GAP`。这些区间可能嵌套其他回调，不代表 GPU 执行时长。移除第一个 `-P tests/film_decode_trial.py` 即可获得相同测量下的默认行为。

相机文件模式只在本机复制样片，宽高改为实际解码后的方向和尺寸。它在适屏和原图绘制计时结束后核验有限值、有效细节和两个浮点摘要。比较同平台同图两版的摘要。保留日常合成图测试对颜色、构图和切图的断言。不要把私有样片、衍生缓存或绝对路径加入公开测试包。

#### 原图预读与 Reader 交换（1.5.1-beta.26）

**调度。** `film_preview._interactive` 在 Mac 和 Windows（自 beta.37 起）首次提交适屏直接扫描后调用 `adaptive_preview.offer_original`。六个效果槽位、可直通的上游、Reader 与 Developer 使用相同解码键、按拍摄曝光且预计 200 万至 1200 万像素才会产生提示。提示只包含标识、时间、文件状态和请求数据，2 秒后过期。它不会读取 Viewer 或改变显示尺寸。`jobs.tick` 分配空闲时隙后 `_read_original` 复查当前选择、修改版本、视口交互、其他作业及空间。低优先级进程只写原有缓存键对应的文件，结束后仍由正常预览逻辑按当前意图决定是否绑定。换片、撤销或导出时沿用已有取消和清理路径。

**磁盘。** `reader_exchange.offer` 只对 Mac 和 Windows（自 beta.37 起）自适应原尺寸 JPEG 和相机 AUTO 路径报价。Film 和 Reader 在同一 Blender 会话内累计新发布的无压缩文件大小，额度 2 GiB。Reader 申请 400 MiB 前需要至少 1200 MiB 剩余额度，活动预约从后续 Film 申请中扣除。解码进程在私有 `.refine-` 目录检查实际 RGB 大小、条带宽度、200 万至 3300 万像素和空闲磁盘至少 2 GiB 加每像素 96 字节。条件不足、含透明度、打包缓存或普通代理使用 ZIP。普通缓存和旧文件另计。两种 EXR 都保留 32 位浮点。缓存键、测光元数据、Film 配方、输出流程不变。

**复测。** 安装同一个扩展包后运行下列命令。大图交换测试仅在 Mac 上运行。窗口测试使用全新配置和互不相同的完成标记，并按旧、新、新、旧的顺序交替启动。Windows 测试窗口可另加 `--gpu-backend opengl`，该选项只选择 Blender 显示后端。记录 Film 在独立进程实际报告的设备。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/original_overlap.py
blender -b --offline-mode --python-exit-code 1 -P tests/reader_exchange.py
blender -b --offline-mode --python-exit-code 1 -P tests/reader_transport_benchmark.py -- --large-original
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /tmp/large-ok --six-stages --native-large --large-zoom --trace-gaps --trace-passive --trace-draw
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /tmp/detail-ok --reader-zoom --raw-dng --trace-gaps --trace-draw
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.26.zip
```

`PERF_OVERLAP` 表示后台解码请求在首轮适屏扫描期间提交，不能由此推算设备并行时长。`PERF_READER_BUDGET` 仅表示预留，`PERF_READER_PLAIN` 才表示成功计入磁盘用量。`PERF_LARGE_LOAD` 在大图窗口测试记录原尺寸 `catalog._cached_image` 调用。单独核对从选片到首个适屏画面、可见细节及完整原图的总时长。只看放大触发后的耗时会漏掉触发时机的变化。

#### 预读失败后的前台重试（1.5.1-beta.27）

`adaptive_preview._Decode.speculative` 区分适屏提示触发的预读与普通请求。用户按 Z 可能让两种任务的意图相同。预读进程退出异常或暂存文件发布失败时不设置普通解码退避。下一个满足条件的调度时隙按当前实际需求决定是否重读。前台请求仍失败时保留 30 秒退避。不要在预读失败时直接启动新进程，否则会绕过撤销、切图、导出和资源检查。

`_unclaimed` 只记录预读完成但没有对应需求的路径和大小。最多 8 项、512 MiB，剩余少于 150 MiB 就暂停新提示。提交前再核对真实大小，过大只清理私有临时目录。正常原尺寸细化请求会解除相应计费，包括 prepare_only。该限制覆盖 ZIP 和无压缩 EXR，独立于较早的 2 GiB 计费。它不会删除已有缓存。跳过的键即使已被外部清理也可能继续占用名额，普通细化不受影响。

`tests/original_overlap.py` 注入一次预读失败、一次正常读取失败，验证调度器只重试一次。大图窗口测试将上节命令的 `--large-zoom` 改成 `--large-guard`，记录实际内存与磁盘决策。若适屏后 15 秒内无请求，则模拟用户主动放大。这是测试动作，产品内没有强制放大的定时器。用 `python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.27.zip` 校验该补丁与 beta.26 的对照记录。

#### Mac 大图适屏后的内存复查与 JPEG 预读（1.5.1-beta.28）

`viewer_resolution.IdleCanvas` 只在适屏稳定且真正检查过资源后才允许 `adaptive_preview._recover_fit` 工作。自动升级仍要求 768 MiB 加每像素 112 字节的可用内存。仅对估计超过 1200 万且不超过 3300 万像素的照片考虑恢复。按含长宽取整余量的像素上限，内存至少为 1 GiB 加每像素 32 字节，磁盘至少为 2 GiB 加每像素 96 字节。压力状态下返回零，直接跳过。单窗口、单视口、当前场景、稳定画面和编辑签名必须仍匹配，调参、导出、前台任务或其他预读期间不操作。

`catalog.release_inactive_buffer` 每次最多释放一张可从缓存 EXR 重载的浮点图像，最小估算容量 8 MiB。跳过显示中的场景及图像、未保存的更改、打包、链接、未加载或缺少文件的图像。最多三次，每次等待 350 ms 后按实测内存复查。估算容量不能直接加回可用量。

若仍无法自动升级，兼容六节点 JPEG 在本轮空闲期最多提交一次低优先级的原尺寸 Reader。需要可共用的 Reader 和 Developer 键、已完成的 Film 及可直接生成图块的节点设置。沿用预读限额与文件签名。仅在工作进程内传递 `idle_jpeg_pixels`，`raster._decode` 在分配像素前复核 JPEG、8 位、三通道和尺寸。此时只写磁盘，不申请整图合成。用户放大可接管同一任务或使用已完成文件。切勿将磁盘就绪当作全图已绘制。

安装同一个 ZIP 后，运行 `tests/memory_reclaim.py`、`tests/cache_buffers.py`、`tests/reader_exchange.py` 和 `tests/original_overlap.py`。大图沿用 beta.26 的窗口命令，将 `--large-zoom` 换成 `--large-guard`，可追加 `--large-reserve` 把可用量读数上限设为 3 GiB。该选项只存在于测试，不额外分配内存。追加 `--during-read` 可在预读提交后首次轮询时放大，旧版对照用 `--early-control` 在适屏约一秒时放大。核对原图只解码一次。`PERF_LARGE_DISK_READY` 记录文件可用，`PERF_LARGE_TILE` 记录当前视口首个图块绘制调用完成，`PERF_PASSIVE_DRAW native` 记录完整 Viewer 的绘制回调。按键前测试额外探测一次内存。反序复测的 `PERF_LARGE_LOAD` 增加了 `pixel_ms` 和 `metadata_ms`，记录单次载入内部的像素检查和元数据读取时间。两者已包含在载入时间内。用 `python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.28.zip` 重验归档记录。

#### 首块绘出后延迟绑定与快速返回原尺寸（1.5.1-beta.29–30）

`adaptive_preview._refine` 在首次图块已绘出、串行平移等待结束、Reader 和 Developer 仍共享同一线性 EXR 时尝试 `viewport_tile.defer_painted`。仅允许 macOS 上大于 2400 万且不超过 3300 万像素的 JPEG，单窗口、单视口、六节点、原始曝光、可直接计算的配方、足够内存和仍可用的渲染进程。沿用 `film_preview._session_headroom` 的原尺寸预算。适屏自动扫描的 1200 万像素上限保持不变。大图依旧不能启动第二个平移渲染进程。

首块成功移交后，`_NativeFit` 只保存文件身份、选择序号、配方与视口等可复查信息。Film 使用真实 EXR 和原尺寸，Blender 仍显示放大后的适屏图与已绘制图块。`publish_native` 重新取得当前视口，检查代理、全图、上轮 Film、节点与源文件。确认成功后才在同一次任务完成回调中更新 Reader 和 Film。更新前没有写入全图 Reader，在 beta.29 和 beta.30，更新时两次文件载入仍可能阻塞主线程。拒绝移交或提交失败时走常规流程，已消费的首次读取标记不会触发无限重试。

beta.30 在该路径增加短暂的适屏返回期。首次观测到缩回时起算 1.5 秒，立即隐藏图块并清空旧的平移目标。新输入、撤销、文件更换、切图、导出或超过期限均沿用失效流程。返回原尺寸时必须复核控制项与原图。如果在适屏时计算已经完成，发布检查仍拒绝此次原尺寸绑定。该时限不会延迟交互或阻塞任务退出。

beta.31 允许在上述 1.5 秒剩余窗口暂存恰好完成的任务。回到 1∶1 仍须复核同一图块、配方、原件、场景与视图。适屏时不发布，竞争请求优先。此处与下文的首块时限独立。

当 Film 已经读过同一全尺寸 EXR，且 Reader、Developer 和原片一致、图块已画出并且没有空间或修饰调整时，可由 `catalog.preview_size` 提供画布尺寸。单独给图像节点的 `image` 属性赋值也会触发 Blender 读取文件。`adaptive_preview._bind_unloaded` 用仅有三个已知用户的临时图像做重映射，不对共享旧图像做重映射。只为新的文件 ID 保存最多 64 条尺寸提示。绑定失败恢复原节点，打开工程清空提示，撤销、颜色空间和文件身份变化需重新核验。需要实际像素的编辑、导出和后台模式继续走完整读取。不要在几何检查、性能采样里访问未载入图像的 `size` 或 `pixels`。

beta.32 只为 Mac 上同一已热身进程接手的六节点大 JPEG 首块放宽期限。在 2.5 秒时若仍符合条件，调度器允许继续到图块首次绘制或起始后 4 秒，先到者为准。尚未领取、进程已退出、失效、已显示或独立进程的请求没有额外时间。这是调度检查，不保证操作系统会在期限内安排绘制。既有内存上限和常规 Reader 回落保持不变。

beta.33 处理全幅 Film 结果就绪后的另一次读取。Blender 5.3 会逐个执行启用的场景效果，单独绕开 Film Position 的位置输入仍会读取原图。只有按上述流程移交的完整图像、六张标准卡片和未修改的 Retouch、Transform 可以进入 `scan_preview.begin`。它核验已载入的 Film 尺寸、冷 Reader 文件、两个原生代理、连线和独占的效果根组。子图在此处只读，新建的根组和代理引用同一子图时，子图的用户计数可能为三。后台真正改动子图的 `_detach_centered` 仍检查独占性。

临时跳过只作用于 Reader 和 Developer 的两个隐藏代理，不能修改用户的卡片或效果开关。依赖图更新和空闲计时器复核当前场景、画面和控制值。Film 输出失效、保存和渲染会恢复代理。撤销、重做和加载后按标记清理，工作进程加载独立快照时也会恢复。不要跨回调保留节点或图像的 RNA 对象。

beta.34 在 `preview_progress.py` 中用 Image Editor 的 POST_PIXEL 绘制当前节点、活动条和已用时间。只在工作区的目标视口有可见任务时请求约 25 ms 一次的区域重绘。同一窗口只保留一个未处理的请求。重绘间隔取决于 Blender 的主线程和 GPU 调度。数字取自实际任务，分块计数不代表整次导出的百分比。合并合成时 Blender 没有提供内部节点进度。不要在绘制回调里读像素、轮询磁盘或等待子进程。

`viewport_tile._priority_plan` 沿用原裁切路径的配方、物理像素间距和滤镜外扩，在完整局部计算仍符合预算、中心含边界计算量不超过原计划 65% 时先请求中心。首次绘出后才允许静止视口自动请求周边。它只能复用当前串行窗口或仍在工作的同一冷启动进程。失效、短时适屏和旧任务仍走原有保护。`viewport_coverage.plan` 为一个已算出的画面划分至多五个互不重叠的区域。`viewport_texture.Mosaic` 以 1∶1 最近邻写入同一张可见区域的 RGBA16F 纹理。所有区域统一变换、采样和使用 Blender 内置的 Rec.709 到 sRGB 着色器。上传每批以 3 ms 为目标，单次 GPU 调用不能抢占。Auto Level 不以分块为单位测量，临时局部预览沿用先前整幅视野的端点，完整结果使用原生全幅统计。

beta.35 复用编辑器自发重绘。只在确实需要时追加一次请求，根据一次重绘到下一次事件循环的用时调节频率。目标间隔 25 ms，拥塞时主动请求间隔最多退到 200 ms，宿主阻塞时两次实际绘制之间还可能更长。并行任务从场景和外层效果树 ID、实际工作节点类型识别。未启动的任务不能覆盖正在执行的任务。已绘出局部的原生扫描仅在同一张图、同一控制状态下跨短暂适屏复用。执行中的上限是 4 秒，已完成的帧最多再等 1.5 秒，不能在适屏期间发布。beta.34 记录包含重复提交的诊断样本，验收直接用 beta.33 与 beta.35 比较。

beta.36 在上栏可见并与图像区域相邻时，把活动条放到上栏下边缘，在 HEADER 的 POST_PIXEL 阶段绘制。优先用区域本身的刷新，一个补帧请求等待确认后才允许下一次请求。节点名、计数和整秒计时放在紧接下方的图像区。只有文字变化时才主动刷新图片区域。隐藏或下置上栏会自动恢复同一区域内的绘制与退让策略。不能用标称刷新频率代替真实绘制间隔。核对 `PERF_OVERLAY` 的 `draws`、`headers`、`captions`、`interval_ms`、`p95_ms` 和 `max_ms`，计数以 WINDOW 的实际文字绘制为准。

beta.37–38 将直接适屏扫描期间的原图预读扩展到 Windows。只对带 `idle_original` 的后台读取降低进程优先级，保留原有软件 Vulkan 的扫描调度。提前完成且选择标识、场景、照片和解码键相同的原图可走 120 ms 的构图稳定检查。Mac 的单一 Reader 与 Developer 绑定，在已验证同一原图和 Film 全幅扫描的情况下也可推迟适屏读取。恢复节点、编辑、撤销和存盘检查见 `tests/scan_preview.py`。

上栏使用独立的 25 ms 刷新期限。beta.37–38 在一次应答耗时超过两个周期后，先给输入留一轮 8 ms 的间隙。beta.39 将门槛改为四个周期，减少软件显示设备在 50–100 ms 的普通帧上反复推迟进度绘制。beta.40 在独立上栏超过期限时直接显示当前进度，去掉额外等待。隐藏或下置上栏仍保留整幅重绘的退让。标签变化合并成一个等待中的 WINDOW 绘制请求。检查视口是否流畅时，同时比较实际进度绘制间隔、主循环心跳和输入至重绘时间。

平移先查可见框是否已由缓存块覆盖，再决定是否建立 Film 配方。仅当最新纹理已完整且不透明内区覆盖整个视口时才省略背景块。在预热平移槽关闭、另起一次局部渲染预计来不及时，`_follow_scan` 向当前进程提交可见框。24 MP 以上只允许已在延迟绑定中的首块请求，最大输入 33 MP、可见框 150 万像素，仍受内存和磁盘检查限制。全幅像素先完成统一测光，再复制选区。不在局部重新测光。若先前已有临时块，新区域在独立纹理中分批上传，完成后换掉整组旧纹理。缺失、过期或失败的区域不能作为最终扫描结果。测试用 `tests/viewport_region.py` 和 `tests/film_region.py`，分别验证最新请求身份、失败回退和区域浮点值。

从 beta.39 起，`film_tile._metal_axis` 按左上原点对齐额外读入的滤镜边缘。Metal 的计算格以 16 像素为步长，先按 EXR 的上边沿计算，再转回 Blender 下边沿。内部平移保持相同读入尺寸，单为对齐每轴最多多读 30 像素。beta.40 在关闭颗粒且 DIR 有效时还会对每个边缘多读 16 像素，保证羽化带也有足够的滤镜输入。可见框保持原样，仍按实际输入检查内存和像素上限。Mac 无颗粒的直通预览也使用原生局部入口，以全幅尺寸计算物理像距，保留原配方。不对这条路径重复缩放 DIR 半径。Windows 沿用原来的 Vulkan 预览。导出仍禁止使用 `_tile`。

### beta.43 原生扫描与视口调度

- Windows JPEG 与 Mac 共用 `full_source → defer_native_fit → publish_native` 的输入、配方、窗口、文件和缓存校验。适屏预览仅限 2–12 MP 的单窗口六节点直通路径。Windows 的软件 Vulkan 只给 JPEG 开放此提前提交。若 1:1 已可见，则走原有的优先图块流程。不能因为等到 EXR 就把未核验的文件交给 Blender。调参、切图、撤销、色彩管理与原文件更换都要走失效判断。
- `viewport_tile._follow_scan` 在冷图块已画出且整图预计剩余不超过 0.5 秒时，允许同一延迟绑定请求拿到全幅结果中的局部。新的平移可以撤销这个提示，回复与平移同时到达也要优先新范围。Mac 的 4 秒或完成后的 1.5 秒等待限制针对仍停留在适屏的情况。若下一次检查时已回到 1:1，两个定时器都必须先核对画面身份，保留 300 秒总上限。
- `preview_progress._caption_key` 把上栏动画和整图重绘分开。整图 Film 工作进行时显示目标尺寸。计数、节点和尺寸变化仍能触发图像区刷新。25 ms 是活动条的目标调度周期，实际刷新取决于 Blender 和窗口系统。不要在绘制函数里等待工作进程、读取原图或同步 GPU。
- Apple Silicon 在内存保护路径中对全幅预览分行提交逐像素的 Production 颗粒生成及最后的密度转色。颗粒要求直通 DIR 缓存复用。每批目标约 200 万像素，按 64 行对齐。图像尺寸与平面跨度仍是整幅，随机坐标包含起始行。滤镜、局部预览和普通导出保留原路径。Windows Vulkan 在保留 320 px 滤镜边缘及 16 px 网格的情况下把边缘空出的工作区用于有效输出。仍然检查存储上限、可用内存和用户覆盖值。两端的重建方法和源码见 [原生库说明](../blender_raw/vendor/spektrafilm/NOTICE.md)。
- `--trace-stalls` 仅用于独立的 `--trace-gaps --trace-passive` 诊断。在 macOS 上由辅助进程对当前 Blender 主线程采样，只输出分类统计。优先查看 `sample_exit=0` 且 `ended_in_gap=true` 的结果。采样跨越空档或失败时不能归因。正式计时不要启用它。

在 Blender 5.3.1 的独立配置安装目标 ZIP 后运行下列命令。大图窗口命令用 6048×4032 JPEG，测试用的内存读数上限只在测试进程内生效。去掉 `--during-read` 在适屏停留 15 秒。保留它可追加 `--large-pan` 或 `--large-roundtrip` 二选一。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/scan_preview.py
blender -b --offline-mode --python-exit-code 1 -P tests/preview_progress.py
blender -b --offline-mode --python-exit-code 1 -P tests/viewport_priority.py
blender -b --offline-mode --python-exit-code 1 -P tests/viewport_coverage.py
blender --offline-mode --python-exit-code 1 -P tests/viewport_texture.py
blender -b --offline-mode --python-exit-code 1 -P tests/film_tile.py -- --installed --real-film
blender -b --offline-mode --python-exit-code 1 -P tests/film_region.py -- --real-film
blender -b --offline-mode --python-exit-code 1 -P tests/staged_detail.py
blender -b --offline-mode --python-exit-code 1 -P tests/viewer_resolution.py
blender -b --offline-mode --python-exit-code 1 -P tests/film_switch.py
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /tmp/large-trip-ok --six-stages --native-large --large-guard --large-reserve --during-read --large-roundtrip --trace-gaps --trace-passive --trace-draw
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /tmp/large-late-ok --six-stages --native-large --large-guard --large-reserve --large-late --trace-gaps --trace-passive --trace-draw
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/context_probe.py -P tests/focus_history_ui.py -P tests/adaptive_preview_ui.py -- /tmp/keys-ok --pinned-paint
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.31.zip
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.32.zip
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.33.zip
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.35.zip
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.36.zip
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /tmp/move-ok --reader-zoom --measure-pan
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.37.zip
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.38.zip
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.39.zip
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.40.zip
python3 tests/six_node_records.py dist/raw_photo_editor-1.5.1-beta.43.zip
python3 tests/vulkan_tile_balance.py
python3 tests/metal_scratch.py
# 已安装扩展的 Apple Silicon Blender。在触发内存保护的测试机上加 --expect-split
blender -b --offline-mode --python-exit-code 1 -P tests/metal_grain_rows.py
blender -b --offline-mode --python-exit-code 1 -P tests/metal_grain_rows.py -- --portrait
# Windows，使用已安装扩展的 Blender
python tests/film_dir_compare.py C:/path/to/blender.exe
blender -b --offline-mode --python-exit-code 1 -P tests/film_tile.py -- --installed --real-film --check-alignment
```

- `PERF_OVERLAY` 记录真实绘制的阶段、计数、局部计算范围和纹理上传批次。间隔只取同一次活动中相邻的进度显示调用，时间分位数不能替代完整预览速度。
- `PERF_LARGE_PROXY` 在停止计时并核对 Film 和 Viewer 后记录六个代理的静音状态。`110000` 还要求关闭 Film 的预览开关后，通过一次正常的视图层更新恢复处理，再读取全幅 Reader 核对像素。对照包为 `000000`。
- `PERF_LARGE_HANDOFF` 以选片为零点。`submits` 含被废弃的整图请求。各 Film 时间对应最后一个原尺寸请求。`film_ready_s` 是主机首次处理完成文件的时间，包含调度延迟。`reader_bind_s` 只计 `apply_image` 调用，完整载入另见 `PERF_LARGE_LOAD`。
- `scan_samples` 和 `scan_busy` 从首块和最后一次整图提交均已发生时算起，截止主机处理完成文件之前。心跳名义间隔 20 ms。没有回调的停顿不会被计为忙样本，需另看 `max_ms` 与 `peak_calls`。
- `PERF_LARGE_PAN` 用 Blender 的平移操作，测量到首次 POST_PIXEL 中视口中心移动至少四个原图像素的时间。每步另计定时器调度和前一操作积压。它不能证明新区域已产生独立的高清图块。
- `PERF_LARGE_RETURN` 在工作进程已取得原生渲染权后按 Z，停留至少 350 ms，再按 Z。核对先后两次所见的图块身份、整图提交次数、完整 Viewer 的焦点和逐像素摘要。

- `PERF_LARGE_READER` 只采样 `has_data`，依次为首次命中、绑定结束、Film 回调结束、完整 Viewer 目标帧绘制前后和验收时。采样间的首次实际读取无法据此精确归因。随后 `PERF_LARGE_ORIGINAL` 在计时结束后核验 Reader 的完整浮点数据。
- `PERF_LARGE_REDRAW` 在往返测试中分别报告第二次放大操作返回、第一次 PRE_VIEW、同一图块再次绘制和下次心跳。后四列从整图完成文件被观察到时起算，记录轮询返回、第一次 PRE_VIEW、该时刻的 Reader 驻留状态及下次心跳。沿用已有回调，不做 GPU 同步。
- `PERF_LARGE_RESUME` 从观察到整图完成文件算至下一次心跳及视口绘制。与 `film_finished_s - film_ready_s` 对照，区分插件交接和 Blender 恢复绘制。
- `--large-late` 只用于停留测试。它将首次图块收取推迟到起始后 2.65 秒，若原有调度先退出则立即停止推迟。工作进程照常运行，不调用 sleep，不改内存上限。比较时同时跑去掉该参数的对照。记录 `held` 拦截次数、`ready` 文件已可见次数、最后拦截和实际解除时刻。不能从该组估算自然超时发生率。

#### Windows 颗粒与分块接缝

修改原生 Vulkan 分块或滤波时，先运行 `python tests/film_density_bound.py`。在干净的 Windows 安装中运行以下脚本，并在独立进程中给同一条命令设置环境变量 `SPEKTRAFILM_VULKAN_TILE_MODE=legacy` 再运行一次。只给这次诊断进程设置，普通渲染和计时应清除此变量。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/film_vulkan_support.py
blender -b --offline-mode --python-exit-code 1 -P tests/film_tile.py -- --installed --real-film
```

第一个用例用 7008×300 浮点输入触发内部切块。分别比较两种模式下 `GRAIN_SUPPORT` 对应的 `standard` 和 `extreme` 摘要。默认模式必须与整幅对照逐位一致。旧版 beta.13 只有极端参数与整幅对照不同。第二个用例检验图块内部、重叠区域和角落，在更换尺寸后再渲染整幅核对。普通照片在改版前后的成片对照仍需单独跑六节点导出。

#### 与 Capture One 做同机交互对照

[Capture One 与 Lightroom Classic 的公开数据和交互资料](benchmarks/public-preview-evidence.md)区分了预览生成、图库浏览和显影完成。记录插件测试时注明每个起止事件，以及是否等待全部处理完成。

在安装测试版的 Blender 中生成两张可重复使用的 JPEG。目录须尚未创建。用 `--oriented` 让左右两个区域分别使用横纹和竖纹，以便识别录屏中平移后短暂恢复的旧画面。省略该参数会生成内部平移测试使用的两处竖纹，省略 `--pan-grain --oriented` 则生成与普通放大测试一致的单区域图卡。用 RAW Photo Editor、Capture One 和 Lightroom 打开同一组文件。按[录屏计时指南](benchmarks/preview-comparison.md)记录首个可辨帧。用装有 FFmpeg 的电脑运行 `python tests/measure_preview.py` 可先验证工具，测试本身不需要这三款软件。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/adaptive_preview_ui.py -- /path/to/comparison --charts --pan-grain --oriented
python tools/build_preview_kit.py /path/to/comparison /path/to/new-kit.zip
```

1. 用同一台电脑、显卡、屏幕缩放比例和预览区域尺寸，记下软件版本、硬件加速状态、预览缓存设置以及是否已生成预览。先比较默认显影，另列六节点带颗粒工作负载。各软件的胶片算法不同，不能直接比较这两种负载的计算效率。
2. 同帧率录屏，记录输入事件。从适屏双击红图右侧条纹查看 100%，平移到左侧条纹，再回到起点。逐帧记下从输入到条纹可辨的时间、返回是否立即可辨、焦点漂移以及拖动时是否出现空白、颗粒跳动。用相同方式测切到蓝图和返回红图的第一帧，不能把切图前的旧画面计入。
3. 分开记录第一次与缓存后至少五次结果，交换测试先后次序，报告中位数、最慢一次和录屏时间分辨率。另用同一批高像素 RAW 和实际人像复测。用每个软件自己的完整导出作画质基准。下面的 Blender 上下文探针只用于诊断，计时期间应关闭。

#### Python 上下文诊断

排查 `Python context internal state bug` 时，用独立进程运行以下脚本。记录退出码、JSON 标记、第一条警告前的日志与警告行数。探针会改变线程时序，重复压力测试时还应去掉 `-P tests/context_probe.py`。应用层不能改变宿主进入 Python 前的加锁顺序。上游修复见 [Blender 9d682848](https://github.com/blender/blender/commit/9d682848c12243d88dfc419f17b1321b3f865050)。

```sh
blender --factory-startup --offline-mode --enable-event-simulate --python-exit-code 1 -P tests/context_control.py -- /path/to/custom.json
blender --factory-startup --offline-mode --enable-event-simulate --python-exit-code 1 -P tests/context_control.py -- /path/to/native.json --native
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/context_probe.py -P tests/preview_crash_stress.py -- /path/to/probe.json
```

在两个裸宿主命令的标记路径后追加 `--overlap`，可将每次运行增加到 96 次合成，并在绘制界面和轮询合成状态时重复调用测试操作的 `poll`。该脚本只在主线程上访问界面。脚本按宿主能力选择 5.3 的全局 Viewer 或 5.4 Alpha 的场景 Viewer。上游修复前后的比较应同时记录 Blender 构建号、轮询次数与独立进程数。

### 完整照片工作流的回归测试

在隔离配置中安装扩展，检查控制台中实际调用的版本。将下列命令的 `blender` 换成本机的可执行文件。Windows 托管机需要先按工作流配置 Vulkan。每轮记录相同输入尺寸、首次导出与后续导出的耗时。大图测试使用带 RGB ICC 的 JPEG。程序只计入工作进程从显影至最终 JPEG 保存和元数据写入的时间。

```sh
blender -b --offline-mode --python-exit-code 1 -P tests/film_grain_layout.py -- --pixels
blender -b --offline-mode --python-exit-code 1 -P tests/photo_workflow.py -- --installed --real-film
blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed --width 3072 --repeat 3
blender -b --offline-mode --python-exit-code 1 -P tests/jpeg_workflow_render.py -- --installed --width 4242 --repeat 3 --icc
```

在 Mac 上再运行有窗口的预览压力测试。通过时进程退出码为零，且新建的 JSON 文件中包含完整预览次数和两种快照计数。测试会快速切换两张临时 JPEG，并把 Transform 放在 Retouch 之前以同时覆盖两种后台快照。

```sh
marker="$(mktemp -d)/preview-stress.json"
blender --offline-mode --enable-event-simulate --window-geometry 30 30 1200 850 --python-exit-code 1 -P tests/preview_crash_stress.py -- "$marker" && test -s "$marker" && cat "$marker"
```

## 发行包与许可检查

从同一份工作树生成安装包和源码包。打包后在仓库根目录运行以下命令，替换示例版本号。将源码包与二进制安装包放在同一下载位置并标明对应版本。

```sh
python3 tools/verify_distribution.py dist/raw_photo_editor-1.4.0.zip dist/raw_photo_editor-source-1.4.0.zip
```

检查项包括项目及依赖的许可文件、源码归档、构建脚本、胶片数据署名、着色器、模型与运行时哈希，以及两个 ZIP 中扩展文件的逐字节一致性。检查拒绝旧 OFX 宿主和插件文件。保留 Lite 代码中的上游项目名、原始许可及 [胶片修改记录](../blender_raw/vendor/spektrafilm/CHANGELOG.txt)。更换依赖时需人工复核授权范围、来源、版本、修改日期及再分发要求，更新 [第三方声明](../blender_raw/vendor/THIRD_PARTY.md)。发布时核实外部对应源码（包括 [Exiv2](https://github.com/Exiv2/exiv2/archive/refs/tags/v0.28.9.tar.gz)）仍可下载，并在下载页提供源码指引。

## 版本与交接

发布候选包只构建一次。Windows x64 和 Apple Silicon Mac 上的 Codex 分别安装同一份 ZIP 并在本机运行测试。两端对同一 SHA-256 都记录 PASS，即完成版本验收。GitHub Release 使用这份已验收的 ZIP。仓库中的托管工作流只供手动排查问题。

1. 在构建端更新扩展清单和变更记录，从发布提交构建安装包。把 ZIP 原样交给另一台机器。在上面的安装示例中，将变量指向收到的 ZIP，从 `extension install-file` 开始执行。
2. 在 Windows 运行 `(Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash.ToLowerInvariant()`，在 macOS 运行 `shasum -a 256 "$zip"`。两端分别记录版本、提交、安装包 SHA-256、系统与 Blender 版本、测试项和结果。按本版变更选用对应的测试和交接说明。胶片 Metal 配对使用同一台 Mac 录制的基准。
3. 汇总两端结果。若需要修复并重新打包，以新 ZIP 的 SHA-256 为准，在两端重新验收。发布时上传已通过的安装包、与它对应的源码 ZIP，以及两份 SHA-256 校验文件。可在发布提交的 checkout 中用 `python3 tools/verify_distribution.py <安装包.zip> <源码包.zip>` 核对安装内容并生成源码包。
4. 将可重复的测试与结果记入[开发日志](development-log.md)，便于下次换机交接。

历史发布 [v1.0.1 的构建记录](https://github.com/shawnyhu/RAW-Photo-Editor/actions/runs/45360386980)保留了当时两端的测试范围及输出。
