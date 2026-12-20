#!/bin/bash
# Offline update for the user_default Blender extension repository.
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
fail() { printf '\n%s\n' "$1" >&2; exit 1; }

cd "$(dirname "$0")"
export RPE_ZIP="$PWD/raw_photo_editor-1.1.2.zip"
digest=d6eb2b2aa53b7371198e11c3758ce19b090f47b8b76f6f79e5a5917b005225fd
[[ $(uname -s) == Darwin ]] || fail '此安装器仅适用于 Apple 芯片的 Mac。'
[[ -f "$RPE_ZIP" ]] || fail '请完整解压安装包，保留旁边的插件 ZIP 文件。'
[[ $(shasum -a 256 "$RPE_ZIP") == "$digest  $RPE_ZIP" ]] || fail '插件 ZIP 校验失败，请重新下载。'
if pgrep -ix Blender >/dev/null; then
    fail '请保存工作并退出 Blender，再运行安装器。'
fi

app=/Applications/Blender.app
[[ -d "$app" ]] || app="$HOME/Applications/Blender.app"
blender="$app/Contents/MacOS/Blender"
[[ -x "$blender" ]] || fail '未找到 Blender.app，请在 Blender 的偏好设置中选择从磁盘安装插件 ZIP。'

echo "检查 $app 和已安装的版本…"
"$blender" -b --offline-mode --python-exit-code 1 --python-expr '
import bpy, platform, tomllib
from pathlib import Path
if platform.machine() != "arm64" or bpy.app.version < (5, 3, 0):
    raise RuntimeError("请使用 Apple 芯片原生版 Blender 5.3 或更新版本。")
prefs = bpy.context.preferences
if any(a.module.split(".")[-1] in {"blender_raw", "raw_photo_editor"}
       and a.module != "bl_ext.user_default.raw_photo_editor" for a in prefs.addons):
    raise RuntimeError("发现其他位置的同名插件。请先在 Blender 中检查启用的版本。")
repo = next((r for r in prefs.extensions.repos if r.enabled and r.module == "user_default"), None)
if not repo or not repo.directory:
    raise RuntimeError("请先在 Blender 中启用 User Default 扩展库。")
manifest = Path(repo.directory) / "raw_photo_editor" / "blender_manifest.toml"
if manifest.is_file():
    v = tomllib.loads(manifest.read_text(encoding="utf-8"))["version"]
    print("已安装版本", v)
    if tuple(map(int, v.split("-")[0].split("+")[0].split("."))) > (1, 1, 2):
        raise RuntimeError("已安装更新版本，已停止以避免降级。")
' || fail '检查未通过，未执行安装。'

echo '正在离线安装 RAW Photo Editor 1.1.2…'
"$blender" -b --offline-mode --command extension install-file --repo user_default --enable "$RPE_ZIP" \
    || fail '安装失败，请检查上方的 Blender 输出。'

echo '正在重新载入并核对插件…'
"$blender" -b --offline-mode --python-exit-code 1 --python-expr '
import addon_utils, os, sys, zipfile
from pathlib import Path
module = "bl_ext.user_default.raw_photo_editor"
if addon_utils.check(module) != (True, True):
    raise RuntimeError("插件未启用，请在 Blender 偏好设置中检查。")
root = Path(sys.modules[module].__file__).parent
with zipfile.ZipFile(os.environ["RPE_ZIP"]) as package:
    for name in ("blender_manifest.toml", "spot_meter.py"):
        if (root / name).read_bytes() != package.read(name):
            raise RuntimeError("安装后的文件与 ZIP 不一致。")
' || fail '未能确认安装成功，请检查上方的 Blender 输出。'
echo 'RAW Photo Editor 1.1.2 已安装并启用。重新打开 Blender 即可使用。'
