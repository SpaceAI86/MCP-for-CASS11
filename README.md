# MCP for CASS11

通过 Codex 调用南方 CASS11 和 AutoCAD，在本机处理测量点、三角网、等高线及土方计算。

> **仅在本机测试过。** 本机环境为 Windows x64、CASS11 For AutoCAD 2021 和 Python 3.12。其他电脑、CAD 宿主及软件版本的兼容性尚未验证。请先在工程副本上试用，正式出图或结算前请复核坐标、高程、范围及工程量。

**版本** `2026.12.30-sjw.3` · **服务名** `cass11` · [全部 26 个工具及示例](使用说明.md) · [三角网自检](验证脚本/说明.md)

| 任务 | 功能 |
| --- | --- |
| 图纸检查 | 列出 CASS 窗口，核对目标图、图层和图元 |
| 测量点 | 检查 DAT，展点，绘制 CASS 高程块，内插高程 |
| 三角网 | 从 DAT 建网，读入 SJW，按图面网组导出 SJW，逐片核对三维坐标 |
| 等高线 | 生成首曲线和计曲线，样条平滑，自动高程注记 |
| 土方计算 | 三角网法、方格网法、两期地形对比，生成计算书与挖填分区图 |

## 安装到 Codex

准备已授权的 CASS11 For AutoCAD 2021、可用的 Codex 命令行，以及 uv 或带 `py` 启动器的 64 位 Python 3.12。三角网端到端自检还需要 `codex.exe` 和 AutoCAD 2021 核心控制台。

1. 下载并解压 [发布包](https://github.com/SpaceAI86/MCP-for-CASS11/releases/latest)，或克隆本仓库。
2. 在包含 `setup.ps1` 的目录中打开 PowerShell，检查安装脚本后运行以下命令。

```powershell
.\setup.ps1 -Install
codex mcp get cass11
```

3. 启动 CASS11，打开图纸副本。用相同 Windows 用户和权限启动 Codex，在新会话中试用以下指令。

> 请用 cass11 调用 list_drawings 和 status，告诉我当前连接的图纸全路径、进程号和服务版本。先不要写图。

安装脚本会创建独立 Python 环境，安装依赖，运行单元测试并注册 MCP。默认位置为 `%USERPROFILE%\.codex\mcp\cass11`，设置过 `CODEX_HOME` 时使用该目录下的 `mcp\cass11`。已有安装时请用 `.\setup.ps1` 检查。仅对配套的早期版本使用 `.\setup.ps1 -Upgrade`，请先备份。

## 验证 SJW 读写

```powershell
.\三角网自检.ps1
# 可选，复测含负高程的 9,600 片网
.\三角网自检.ps1 -Large
```

默认自检会在“文档”下新建目录，将合成样例写入新的 DWG 副本，再从图面导出 SJW。预期得到 4 片、5 个顶点，三维坐标差为零，导出文件与样例逐字节一致。

## 使用提示

- 图面已有网时，先用 `inspect_drawing_tin` 检查。需要定位时用 `activate_drawing` 并指定 `zoom_sjw=true`。导出已有网使用 `write_sjw`。
- 实时绘制会修改当前模型空间。独立 DWG 模式只读取上次保存的内容。切换文档后重新取得目标标识。
- 坐标顺序为东、北、高，长度按米处理。两期比较应使用相同平面坐标系和高程基准。
- 无法自动找到安装目录时，可设置 `CASS11_SYSTEM` 指向 CASS 的 system 目录，`CASS11_CORE_CONSOLE` 指向 accoreconsole.exe，然后重启服务。
- 保留 `gc200-seed.dwg`，高程块及自检依赖此模板。仓库仅包含工具代码、模板、合成样例与测试，不包含实际工程数据、CAD 和 CASS 主程序或许可证。
- 运行 `codex mcp remove cass11` 可取消注册。安装文件和图纸仍保留在本机。
