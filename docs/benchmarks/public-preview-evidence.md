# Capture One 与 Lightroom Classic 的公开预览资料

截至 2026 年 12 月 28 日，能核实的公开资料支持把**选片、首次查焦、平移、重复查看、显影完成**分开计时。以下只列可查到原文的项目。没有找到两款软件在同一硬件、同一图像上，从按键或点击到目标像素出现的完整逐帧记录。这里的 Lightroom 数据来自 Lightroom Classic。

## 哪些数字有出处

| 软件与来源 | 公开数据 | 适用范围 |
|---|---|---|
| Capture One Pro 16.3 对 16.2，[官方预览设置](https://support.captureone.com/hc/en-us/articles/360002484457-Capture-One-Preferences-Settings-Image-tab)和[16.3 更新记录](https://support.captureone.com/hc/en-us/articles/14360621972509-Capture-One-Pro-16-3-release-notes) | 预览生成速度最多提高 45%，预览文件最多缩小 41% | 厂商公布的版本间上限。没有公布点击后等待多少毫秒。不能推算单张切图、放大或平移时间。 |
| Lightroom Classic 12.5，[Puget Systems 2023 年评测](https://www.pugetsystems.com/labs/articles/adobe-lightroom-classic-intel-core-14th-gen-vs-amd-ryzen-7000/)、[测试设备](https://www.pugetsystems.com/labs/articles/14th-gen-intel-core-processors-content-creation-review/)和[原始秒数表](https://wp-cdn.pugetsystems.com/2022/08/LR_Raw.png) | 4200 万像素 ARW 的 Library Loupe Scroll 用时 0.90 秒，Develop Loupe Scroll 用时 1.11 秒，Library 切到 Develop 用时 1.50 秒 | PugetBench 0.94 的测试项耗时。使用 Core i9-14900K、RTX 4080 16 GB、64 GB DDR5-5600、Samsung 980 Pro 和 Windows 11 Pro。原表没有提供逐帧的单次切图终点。 |

Puget 的数据取自表中 **Raw Results (Seconds)** 区域。相同 CPU 在 2200 万像素 CR2 上的三项结果依次是 0.90、1.01、1.41 秒，在 4500 万像素 NEF 上是 0.91、0.93、1.22 秒。滚动、切模块与放大 1:1 是不同操作，不能把这些数字拿来计算本插件比 Lightroom 快多少。当前的 [Puget Bench 项目说明](https://www.pugetsystems.com/pugetbench/creators/lightroom-classic/)也不能替代旧版的测试口径。

## 对标时应该看什么

| 操作 | 公开可验证的参照 | RAW Photo Editor 的做法和缺口 |
|---|---|---|
| 快速选片 | Capture One 的 [Import 和 Cull](https://support.captureone.com/hc/en-us/articles/7185822431645-Culling-images) 使用内嵌预览，色彩和显影结果可能有差异。[16.9 的 Contact Sheets](https://support.captureone.com/hc/en-us/articles/39723944605725-Capture-One-16-9-release-notes) 分批显示。 | 1.5.1-beta.5 的 [Quick Cull](../workflow.md#quick-cull) 在当前筛选范围内读取原图预览，标记后可以自动前进。测量时应区分缩略图、较大的预览和 Enter 后的显影完成。 |
| 第一次放大 | [Capture One 放大查看](https://support.captureone.com/hc/en-us/articles/360002473237-Viewing-a-magnified-image)支持双击 100%、拖动和再次双击适屏。[Adobe 查看照片](https://helpx.adobe.com/lightroom-classic/desktop/viewing-photos/view-photos.html)支持以点击处为中心缩放和按住空格临时查看。[Lightroom Classic 快捷键](https://helpx.adobe.com/lightroom-classic/help/keyboard-shortcuts.html)列出在放大视图与 1:1 间切换的 Z 键。 | 双击定点和 Z 键都能切换 1:1 与适屏。beta.17 在 Image Editor 已占用 Z 时让出这个快捷键。分别记录首块可辨、整幅可辨和焦点漂移。还需缩短首次全幅解码。 |
| 人像查焦 | [Capture One Focus Tool](https://support.captureone.com/hc/en-us/articles/360002477058-Focus-Tool-AI-Snap-to-Eye)在 100% 下提供含锐化的输出质量，支持眼睛或脸部居中。 | 本插件的图块是暂时显示层。皮肤识别按需运行，查焦点当前由用户指定。将来可利用已有且可信的脸部坐标，避免每次切图强制检测。 |
| 反复浏览 | [Adobe 性能指南](https://helpx.adobe.com/lightroom-classic/desktop/technical-support/performance-guidelines/optimize-performance-lightroom.html)将 Library 的标准或 1:1 预览与 Develop 使用的 Camera Raw 缓存分开说明。[Capture One 缓存说明](https://support.captureone.com/hc/en-us/articles/30111725200413-The-Cache-folder-in-Capture-One)区分缩略图和中等分辨率预览。 | 普通 Viewer 复用符合条件的近期图块。Quick Cull 只在本轮保留最多五份原图预览，独立于显影图块。记录首次、反向返回及连续重复按键三个结果。 |
| 同组对照 | [Lightroom Classic 比较视图](https://helpx.adobe.com/lightroom-classic/desktop/viewing-photos/browse-compare-photos.html)能联动缩放和焦点。 | beta.11 支持在单个 Viewer 中用图钉保留 1:1 位置，按方向键比较同构图连拍。遇到不兼容的方向或裁切恢复适屏。1.5.1-beta.5 的 Quick Cull 支持固定参照、交换候选和按住联动放大。两张照片按相对位置对齐，未跟踪移动主体。 |

### 2026-12-29 补充的操作用例

| 用户要做的事 | 公开资料 | 本插件的检查方法 |
| --- | --- | --- |
| 快速判定一组连拍 | [Capture One 评分和自动前进](https://support.captureone.com/hc/en-us/articles/360002743718-Rating-and-tagging)、[Lightroom Classic 标记与评分](https://helpx.adobe.com/lightroom-classic/desktop/organize-photos-in-lightroom-classic/flag-label-rate-photos.html) | 在 Quick Cull 按 P 一次，应该只标记当前照片并前进一张。长按不能标记多张。按住 Shift 时应临时反转自动前进。 |
| 保留最好的一张，继续看下一张 | [Capture One 固定参照](https://support.captureone.com/hc/en-us/articles/360002481017-Compare-Variant-Pro-Studio)、[digiKam 并排比较与评级](https://docs.digikam.org/en/light_table/lighttable_advanced.html) | 按 C，右侧换片，左侧保持。按 Tab 把新候选换到左侧。检查按住放大和松开复原都不打开另一场景。 |
| 给筛选结果降星后继续挑选 | [darktable 社区曾报告浏览位置跳回开头](https://github.com/darktable-org/darktable/issues/20939) | 设置最低四星，打开 Quick Cull，把中间一张降到一星。应前进到下一张。撤销后回到刚才的候选。提交才刷新图库的匹配范围。 |

下一项可独立验证的操作是[有选择地粘贴调整](https://docs.darktable.org/usermanual/5.8/en/module-reference/utility-modules/lighttable/history-stack/)。目前插件整组替换目标照片的效果。给已经逐张裁切或手绘蒙版的系列套用相同胶片时，理想的操作是只同步用户点选的效果并保留其他卡片。此项尚未实现。

## 怎样复测

使用[同机录屏指南](preview-comparison.md)的同一对图卡和同一套事件定义。新图卡右侧竖纹用来识别首次放大与返回，左侧横纹用来识别平移。首次与缓存后各自取样，场景依次覆盖无效果、编辑中和高像素原片。用同款软件自己的完整导出核对画质。记录 GPU、屏幕缩放、预览是否已生成、录屏帧率、最慢一次、未完成次数、崩溃和警告。

[beta.18 锁定查焦对照](1.5.0-beta.18-pinned.csv)将每组第 1 次打开新照片与后 5 次切回已看照片分列。以 `pinned0` 至 `pinned3` 结尾的四个进程按旧、新、新、旧交错运行。`-switch` 结尾的记录含额外[时间追踪](1.5.0-beta.18-switch-trace.csv)，不参与正常速度比较。锁定查焦的外部录屏用 `pinned/` 子目录下的横纹和竖纹图卡，要求上一张的条纹方向与目标相反。同尺寸的上一张照片即使已经清晰，也不会被当成切图完成。

[beta.17 平移对照](1.5.0-beta.17-preview.csv)增加了 `pan_paint_s` 和 `return_paint_s`，分别记录新区域和返回原区域的首次可辨时间。仅当来源为 `tile` 时表示帧缓冲读回，`viewer` 使用原生 Viewer 像素。[分段追踪](1.5.0-beta.17-pan-trace.csv)另列请求提交、EXR 读取、原生渲染调用和图块载入。它们反映插件内部各环节，用于解释等待时间。

本仓库的 [beta.16 颗粒与平移](1.5.0-beta.16-preview.csv)、[beta.13 适屏与放大](1.5.0-beta.13-preview.csv)和[按键记录](1.5.0-beta.13-browse.csv)适合比较插件版本。图块读取绘制后的帧缓冲，切图读取 Viewer 内容，输入由脚本触发。在按键记录中，`browse` 对应适屏浏览，`pinned` 对应锁定 1:1 查焦。两组的输入尺寸不同。锁定查焦时，`first_s` 记录原尺寸 Viewer 出现目标照片的时间，`aligned_s` 还要求原始焦点回到视野中心。局部图块可能更早可见。与其他应用做横向比较时，三款软件都应采用外部逐帧录屏。Windows 托管机上的软件显示驱动和 Mac 虚拟 Metal 也不能代替实际工作站。
