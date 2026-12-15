# libmpv 放置目录

把 `libmpv-2.dll` 放在本目录，程序启动时会自动加入 DLL 搜索路径。

来源：https://github.com/shinchiro/mpv-winbuild-cmake/releases
下载 `mpv-dev-x86_64-*.7z`（需要插帧时选带 VapourSynth 支持的构建，P0 核实），解压后只需要 `libmpv-2.dll`。

也可以用环境变量 `INKPLAYER_MPV_DIR` 指向其他目录。
