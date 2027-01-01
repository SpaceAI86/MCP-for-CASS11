# MCP for CASS11

在 Codex 里用中文操作南方 CASS11。可以检查测量点、绘制高程块、读写 SJW 三角网、生成等高线和注记，也可以计算挖填方、比较两期地形、导出计算书。

> **仅在本机测试过。** 测试环境为 Windows x64、CASS11 For AutoCAD 2021、Python 3.12。其他电脑、CAD 宿主及版本尚未验证。请先用随包样例和图纸副本试用。工程出图、验收或结算前，请独立复核坐标、高程基准、边界和工程量。

**服务名** `cass11` · **版本** `2026.12.30-sjw.3` · **26 个工具** · [下载版本安装包](https://github.com/SpaceAI86/MCP-for-CASS11/releases/download/v2026.12.30-sjw.3/MCP-for-CASS11-2026.12.30-sjw.3.zip) · [下载含最新教程的仓库 ZIP](https://github.com/SpaceAI86/MCP-for-CASS11/archive/refs/heads/main.zip)

## 从这里开始

| 你想做什么 | 直接跳到 |
| --- | --- |
| 第一次安装，检查软件和命令行 | [1. 下载和安装](#install) |
| 确认注册成功，跑第一个样例 | [2. 验收安装](#check) |
| 了解图纸、坐标、边界和保存规则 | [3. 动手前的约定](#rules) |
| 找图、切图、看图层、查坐标、量距离和查编码 | [4. 连接与查询](#drawing) |
| 检查 DAT、展点、高程块、范围线和内插高程 | [5. 测量点与边界](#points) |
| 从点建网、展绘 SJW、按网组导出、回读核对 | [6. 三角网](#tin) |
| 等高线、三次样条、自动标高 | [7. 等高线](#contours) |
| 三角网法、方格网法、两期对比、计算书 | [8. 土方计算](#volume) |
| 排错、检查旧安装、升级、取消注册 | [9. 故障排查与维护](#help) |

**阅读方法**  命令框里的安装和自检命令在 Windows PowerShell 里执行。以“发给 Codex”开头的内容复制到 Codex 对话框。下文的英文工具名便于核对调用记录，日常使用直接说中文即可。示例路径请换成自己电脑上的实际路径。

<a name="install"></a>

## 1. 下载和安装

### 1.1 准备环境

在运行 CASS 的同一台 Windows 电脑上操作。用日常 Windows 账户，尽量让 CASS 和 Codex 都以普通权限启动。安装包包含 MCP 源码、依赖清单、样例和脚本，CAD、CASS、授权及 Python 运行环境需要另外准备。

| 需要什么 | 怎么准备 | 怎样算准备好了 |
| --- | --- | --- |
| CASS11 For AutoCAD 2021 | 使用已授权的本机安装，先独立启动一次 | 能进入 CASS 菜单并打开 DWG。独立副本读写还需要 AutoCAD 核心控制台 `accoreconsole.exe` |
| Codex 命令行 | 按 [Codex CLI 官方安装指南](https://developers.openai.com/codex/cli/) 的 Windows 步骤安装并完成登录 | PowerShell 能找到 `codex.exe` 或 `codex.cmd`。随包三角网自检需找到 `codex.exe` |
| Python 环境，二选一 | 推荐 [uv](https://docs.astral.sh/uv/getting-started/installation/)，它可为脚本准备 Python 3.12。也可自行安装带 `py` 启动器的 64 位 Python 3.12 | 能运行 `uv --version`，或能运行 `py -3.12 --version` |

如果选 uv 并已安装 WinGet，可以运行以下命令。安装后关闭并重新打开 PowerShell。

```powershell
winget install --id=astral-sh.uv -e
```

用以下命令检查当前窗口能找到哪些程序。没有安装的候选命令会被略过，**不要求四个都出现**。

```powershell
Get-Command codex.exe, codex.cmd, uv.exe, py.exe -ErrorAction SilentlyContinue |
    Select-Object Name, Source
```

只有 Codex 桌面窗口、上面却找不到任何 Codex 命令时，先按官方指南把命令行配置好。若采用 `py` 方案，还要执行 `py -3.12 --version`，确认输出为 3.12.x。

### 1.2 下载，解压，找到脚本

1. 从页面顶部任选一个 ZIP 下载。也可以进入 [Releases](https://github.com/SpaceAI86/MCP-for-CASS11/releases/latest)，在 **Assets** 中选择 `MCP-for-CASS11-2026.12.30-sjw.3.zip`。
2. 右键 ZIP，选择“全部解压”。不要在压缩包预览窗口里运行脚本。继续进入子文件夹，直到能同时看到 `setup.ps1`、`server.py`、`requirements.txt`、`gc200-seed.dwg` 和 `三角网自检.ps1`。
3. 在这个文件夹的资源管理器地址栏输入 `powershell` 并回车。执行下列命令。第一行显示当前目录，第二行应返回 `True`。后文假设这个目录是 `D:\测绘练习\MCP-for-CASS11`。

```powershell
Get-Location
Test-Path -LiteralPath .\setup.ps1
```

<details>
<summary>可选：核对版本安装包的 SHA-256</summary>

在 ZIP 所在文件夹中执行。这里的校验值只适用于上面带版本号的发布附件，仓库源码 ZIP 内容会随更新而变化。

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\MCP-for-CASS11-2026.12.30-sjw.3.zip
```

预期为 `B8DC392BCCEEF5403BC98CFC642EBDD32F8520CEDCC5E2FAC4ADC6766ADCFDD6`。不一致时先核对下载文件和版本。

</details>

### 1.3 首次安装

在上一步含 `setup.ps1` 的目录中，先检查脚本内容和来源，再执行以下命令。已有安装请直接看[维护说明](#maintain)。

```powershell
.\setup.ps1 -Install
```

脚本会创建独立的 Python 3.12 环境，按 `requirements.txt` 安装依赖，复制程序与样例，运行测试，最后通过 Codex CLI 注册 `cass11`。初次安装通常需要联网。只有 uv 已缓存所需 Python 和全部依赖时才使用 `.\setup.ps1 -Install -Offline`。

- 默认安装到 `%USERPROFILE%\.codex\mcp\cass11`。设置过 `CODEX_HOME` 时，实际位置为该目录下的 `mcp\cass11`。
- 原有 `config.toml` 存在时，注册前会留备份。脚本遇到已有安装目录或同名注册会停止。
- 保留解压目录，后续自检和维护会用到这里的脚本。已安装目录内的 `gc200-seed.dwg` 是高程块模板，请保留。
- 本版本在本机安装时显示 `Ran 61 tests`、`OK`、`MCP tools: 26`，最后显示“本地程序和注册检查通过”。出现报错先查[第 9 节](#help)，避免连续重复安装。

<a name="check"></a>

## 2. 验收安装

### 2.1 先确认 Codex 认识服务

在 PowerShell 执行以下命令。有 `codex.exe` 时用第一行，只有 `codex.cmd` 时改用第二行注释中的命令。

```powershell
codex.exe mcp get cass11
# codex.cmd mcp get cass11
```

检查 `enabled: true`、`transport: stdio`，以及 `command` 指向安装目录内的 `.venv\Scripts\python.exe`、`args` 中有 `server.py`。首次安装脚本配置的启动超时为 30 秒，工具超时为 900 秒。注册成功后新开 Codex 会话，必要时完全退出并重新启动 Codex。

### 2.2 不写图，先算一个有标准答案的例子

找到解压目录里的 `slope.sjw`，复制文件完整路径。这个例子只用文件计算，可以先不开 CASS。

> **发给 Codex**
>
> 请使用 cass11 的 inspect_sjw 检查 `D:\测绘练习\MCP-for-CASS11\slope.sjw`。用返回的 sha256 调用 earthwork，设计标高 15 米。报告网片数、顶点数、水平面积和挖填方。只计算，不写图、不生成文件。

| 网片 | 顶点 | 高程范围 | 水平面积 | 挖方 | 填方 | 净挖方 |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 5 | 10–20 m | 100 m² | 125 m³ | 125 m³ | 0 m³ |

`inspect_sjw` 返回 `drawn=0` 是正常的。这一步只检查文件。看到上述结果，说明 Codex 已能调用本地服务并读取样例。

### 2.3 连接 CASS，确认目标图

启动 CASS11，打开一张练习图并另存为 `D:\测绘练习\练习副本.dwg`。切到模型空间、世界坐标系，结束当前命令并关闭模态对话框。

> **发给 Codex**
>
> 用 cass11 调用 list_drawings，再用 status 核对练习副本。告诉我完整路径、进程号、是否加载 CASS、是否只读、服务版本和模型空间实体数。只查询，不切图、不画图。

同时看到 `connected=true`、`cass_loaded=true` 且 `path` 正确才继续实时操作。准备写图时再确认 `read_only=false`。界面里看得到窗口标题、结果里却没有可用 `target` 时，请看[连接故障](#help)。

### 2.4 可选：自动验证 SJW 读写

在解压目录中运行。需要本机能找到 `codex.exe`、可用的 AutoCAD 2021 核心控制台和相应许可。脚本使用随包模板生成新副本，当前打开的工程图不会被写入。

```powershell
.\三角网自检.ps1
```

正常结果为读入 4 片、导出 4 片、5 个顶点、坐标差为零、文件逐字节一致。结果目录默认建在“文档”下，路径见命令末尾。打开 `复测记录.json` 可查看 `passed`、`source_preserved` 和 `identical_bytes`。其中防止覆盖旧文件、阻止重复展网的用例会显示预期拒绝。

需要复测含负高程的 **9,600 片**大网时，另运行 `.\三角网自检.ps1 -Large`。也可以用 `-OutputDirectory 'D:\测绘练习\自检01'` 指定一个尚不存在的新目录。详见[自检与实机回归说明](验证脚本/说明.md)。

<a name="rules"></a>

## 3. 动手前的约定

| 场景 | 交给 Codex 的信息 | 会影响什么 |
| --- | --- | --- |
| 只算文件 | 本地绝对路径 `path`，先检查再用返回的 `sha256` | 可不打开 CAD，例如检查 DAT、SJW、计算土方 |
| 操作已打开的图 | 指定完整图名和路径，让 Codex 取最新 `target` | 实时读到未保存的图面。写入后不会自动保存 DWG，检查效果后自行另存 |
| 操作已保存的 DWG | 用 `drawing_path`，由检查结果取得 `drawing_sha256` | 只读磁盘版本。SJW 展图另给全新 `output_dwg`，不包含尚未保存的编辑 |
| 导出网或计算书 | SJW 用新文件 `output_path`，计算书用新文件夹 `report_dir` | 父目录要存在。目标文件或报告目录不能已存在 |

- **坐标和单位**  CAD 三维点按 `[东 E, 北 N, 高 H]`，对应测量记录中的 `[Y, X, H]`。平面点用 `[东,北]`。示例长度和高程用米，面积为水平投影面积，体积用立方米。
- **图元和文件**  `handles` 是 CAD 图元句柄。让 Codex 记录刚生成的句柄，后续只处理那一批。每个地形选择一个来源，即 DAT、SJW 或同类图元句柄。文件变更后重新检查校验值，换图或另存后刷新 `target`。
- **预览和落图**  支持 `preview` 的工具可先设为 `true`，确认后改为 `false` 执行一次。带 `draw` 的计算工具默认只算，指定 `report_dir` 仍会生成文件。操作中途断开时先查已写图元，再决定是否续做。
- **使用样例**  后续指令中的文件名都指解压目录。建议先给 Codex 发送下面这段背景。每次开始新对话时重新说明实际路径。

> **发给 Codex**
>
> 本次只使用 cass11。样例目录是 `D:\测绘练习\MCP-for-CASS11`，工作图是 `D:\测绘练习\练习副本.dwg`。文件先检查并使用最新校验值，写图前核对目标全路径。目标不可达就停止写图，不要改别的图。所有输出使用新名称。每次告诉我实际新增数量、所在图层和跳过原因，不自动保存当前图。

<a name="drawing"></a>

## 4. 连接与查询

### 找到正确的图纸

| 工具 | 用法 | 重点看什么 |
| --- | --- | --- |
| `list_drawings` | 列出已打开的图纸，区分 CAD 进程 | 看 `pid`、`path`、`active`、`target`。同名图纸按完整路径区分 |
| `status` | 查询当前连接。多开时指定 `pid` | 看 `connected`、`cass_loaded`、`drawing`、`read_only`、`entities` 和 `copy_engine` |
| `activate_drawing` | 把上一步找到的完整 `target` 切到前台 | 只切图不加网片。定位已有三角网再加 `zoom_sjw=true`，多组网指定 `mesh_id` 或 `handles` |

> **发给 Codex**
>
> 列出所有 CASS 图纸。只激活 `D:\测绘练习\练习副本.dwg`，再用 status 确认活动路径和模型空间实体数。若有多个同名图，先按路径筛选。不要保存或关闭其他图。

### 看图层、查图元、测量和查简码

| 工具 | 可以直接发给 Codex 的示例 | 使用要点 |
| --- | --- | --- |
| `layers` | 查找名称含 GCD 的图层，告诉我开关、冻结、锁定状态和颜色。 | `contains` 为名称筛选词，留空可列出更多图层 |
| `entities` | 读取 GCD 层前 20 个实体，列出句柄、块名、点号、高程和 SOUTH 编码。 | 传 `layer` 或指定 `handles`。每次最多返回 100 个，按 `next_start` 继续翻页。长线只预览部分坐标 |
| `survey_coordinate` | 用 CASS 原生命令查询世界坐标 `[103,104,15]` 对应的测量坐标，明确指出哪个是北坐标。 | `point` 为三维点。调用 `CXZB`，注意测量 X 与 CAD X 的含义不同 |
| `distance_azimuth` | 从 `[100,100,0]` 到 `[103,104,0]` 量距离和方位角，保留起终点顺序。 | `first` 指向 `second`，调用 `distuser`。样例平距应为 5 m。平面位置不能相同 |
| `lookup_code` | 查询关键词“高程”，分别报告简码表和要素分类的匹配行。没有匹配的表请标明。 | `keyword` 可用名称、简码或编码，读取本机 `JCODE.DEF` 和 `Feature.txt`，每个文件最多 40 条 |

原生测量命令需要 CASS 处于空闲、模型空间和世界坐标系。查不到图元时先看图层名和分页结果，再确认是否在正确的模型空间。

<a name="points"></a>

## 5. 测量点与边界

### 5.1 检查 DAT，再选择展点方式

DAT 每行依次为 **点号、编码、东坐标、北坐标、高程**，使用英文逗号分隔。编码可以为空，两个逗号仍要保留。支持 UTF-8 和 GB18030。随包 `example.dat` 如下。

```text
P1,,100.000,100.000,12.345
P2,,103.000,100.000,13.250
P3,,103.000,104.000,15.125
```

| 工具 | 适合场景 | 参数和输出 |
| --- | --- | --- |
| `inspect_dat` | 展点前检查，不用开 CAD | 输入 `path`，可用 `limit` 控制预览行数。检查 `count`、`duplicate_ids`、东/北/高范围及 `sha256`。单文件最多 16 MiB |
| `plot_dat` | 只需普通 CAD 三维点或点号 | 提供 `target`、`path`、`sha256`。默认图层 `MCP_SURVEY`，`label_height=0` 只画点，大于 0 时增加点号。单批最多 2,000 点 |
| `plot_cass_heights` | 需要 CASS 专用高程块，或后续要按块建网 | 输入同上。`scale=500` 表示 1∶500，`decimals=2` 表示显示两位小数，原始 Z 保留。写入 `GCD` 层的 GC200 块，带点号、height 属性和 SOUTH 202101。单批最多 1,000 点 |

> **发给 Codex**
>
> 先用 inspect_dat 检查 slope.dat，报告点数、重复点号和范围。如果是 5 点、东和北均在 100 到 110 米之间、高程 10 到 20 米，就在练习副本中用 plot_cass_heights 按 1∶500 展点，保留两位小数。记下 5 个新块的句柄，再用 entities 抽查其中两个点的标高和 SOUTH 编码。

只想查看散点时，可以在另一张练习图中把上面的绘制步骤换成“使用 plot_dat，图层叫练习点，点号字高 0.5 米”。两种展点都会添加实体，重复执行会叠加。普通点后续需要建网时可直接使用原 DAT。

### 5.2 画范围线并读取面积

`draw_polyline` 接收同一高程的三维顶点 `vertices`。设置 `closed=true` 返回闭合线的 `handle`、`length` 和 `area`。省略闭合开关会生成开口线。

> **发给 Codex**
>
> 在练习副本的“练习范围”层用 draw_polyline 依次连接 `[[101,101,0],[109,101,0],[109,109,0],[101,109,0]]`，闭合。报告句柄、周长和面积。保留范围线，暂不计算土方。

预期周长 **32 m**，面积 **64 m²**。后续指定计算范围时，可以给支持边界的工具传这个闭合直线段多段线句柄，或按下面的格式直接传二维坐标，免去画线步骤。

```json
{
  "boundary": [[101,101],[109,101],[109,109],[101,109]],
  "holes": [[[104,104],[106,104],[106,106],[104,106]]]
}
```

`boundary` 是外环，`holes` 是要扣除的内环列表。上例扣除 4 m²，剩余 **60 m²**。仅在需要扣除区域时传 `holes`。请先处理自交、圆弧、未闭合或超出地形的范围。**画了范围线后仍要在计算时明确指定它**，否则工具会按默认覆盖区计算。

### 5.3 在指定位置内插高程

`spot_heights` 接收 `positions`，一次输入 1 至 500 个二维坐标。默认返回点号和实际高程。需要绘图时传 `draw=true`、当前 `target`，并可设 `prefix`、`scale`、`decimals`。网外位置不外推。

> **发给 Codex**
>
> 使用 slope.sjw，对 `[[101.125,102],[105,105]]` 两点调用 spot_heights。先只报原始高程。我确认后，再把这两点按 1∶500、前缀 SP、两位小数绘成专用高程块。

第一点的内插高程应为 **11.125 m**，第二点为 **15 m**。核对时先看原始数值，图面显示受小数位设置影响。

<a name="tin"></a>

## 6. 三角网：建网、读入、写出与核验

### 6.1 根据手里的数据选择工具

| 手里有什么 | 想得到什么 | 用哪个工具 |
| --- | --- | --- |
| DAT 或图上 GCD 高程块 | 从点生成新的三角关系 | `build_tin` |
| 文本 SJW | 先查片数、范围和面积 | `inspect_sjw` |
| 文本 SJW | 保留现有网形，展绘到 DWG，即 CASS“读出文件” | `read_sjw` |
| 一张 DWG | 查模型空间里已有的网片、网组和异常 | `inspect_drawing_tin` |
| 图上已编辑的网 | 把实际网片保存成新 SJW，即 CASS“写入文件” | `write_sjw` |
| SJW 和一张 DWG | 比较每个三角形的三个顶点及高程 | `verify_sjw` |
| DAT、SJW 或指定图元 | 从数据生成新 SJW，或裁切后另存 | `export_sjw` |

**如果已经人工修改过网形，选择图面网组进行导出。** 从原 DAT 再建网会重新决定连边，无法保留人工调整。

### 6.2 从 DAT 或高程块建网

`build_tin` 用 Delaunay 方法连接测量点，默认外边界为测点凸包。凹形地块、孔洞或分离区域需核对覆盖范围，必要时指定 `boundary` 和 `holes` 或分区处理。

> **发给 Codex**
>
> 对 slope.dat 做 inspect_dat，再用 build_tin 预览，不落图。预期 4 片、水平面积 100 平方米。先查练习副本的 SJW 层是否已有网。若为空且预览正确，再正式建网一次，记录图元句柄并回读片数。不保存图纸。

如果已经展好了 5 个高程块，就把数据来源改成“刚才 5 个 GCD 块的句柄”。网片在 `SJW` 层上是闭合三维多段线。下面练习读入同一范围的 `slope.sjw` 时，请换一张**没有这些网片的副本**。

### 6.3 把现有 SJW 读入当前图

`inspect_sjw` 接受南方文本格式，每片为三个顶点的东、北、高共 9 个数，文件以 `nil` 结束。大小上限为 32 MiB。先看范围和高程是否与底图相符，退化或重复覆盖的网片需先检查。

> **发给 Codex**
>
> 对 slope.sjw 执行 inspect_sjw。用 list_drawings 和 status 核对已打开的练习副本，再用 inspect_drawing_tin 查有没有旧网。若目标区域没有网，先用 read_sjw 预检，通过后只展绘一次。中心标“练习地块”，字高 0.65 米，缩放到网区。报告 drawn、verified 和所在图名，暂不保存。

实时方式用 `target` 和 `expected_drawing` 核实目标。`preview=true` 只检查，正式执行用 `preview=false`。`label` 为可选中心文字，`label_height` 控制字高，标注在 `MCP_SJW_LABEL` 层。`zoom=true` 默认定位网区。单次实时展网最多 5,000 片。

### 6.4 把 SJW 读入另一个 DWG 副本

若不希望改动活动图，或当前连接无法到达目标窗口，可让本机 CAD 核心控制台处理**已保存**的 DWG。原图如果有未保存的修改，请先另存一份，再使用新路径。

> **发给 Codex**
>
> 读取磁盘文件 `D:\测绘练习\空白底图.dwg` 和样例 slope.sjw。先用 inspect_drawing_tin 检查底图，用 inspect_sjw 检查网，再调用 read_sjw 预检。通过后输出新文件 `D:\测绘练习\练习展网01.dwg`。中心标注“练习地块”。最后从新图回读并与原始 SJW 核对。不要改动已打开的图纸。

需要先准备好空白底图。底图的 `drawing_path` 和 `drawing_sha256` 配对，网文件的 `path` 和 `sha256` 配对，新图用 `output_dwg`。不要混用两种校验值或同时传 `target`。独立模式上限为 100,000 片、DWG 1 GiB，实际耗时受机器和图纸复杂度影响。

### 6.5 看不到网、多组网或分地块导出

先用 `inspect_drawing_tin` 检查 `triangles`、`mesh_count`、`invalid_count` 和各组 `mesh_id`。需要具体图元时用 `include_handles=true`，分组较多时用 `offset` 和 `limit` 分页。

- **有片数，屏幕上看不到**  先查 SJW 层是否关闭或冻结。对已打开图用 `activate_drawing` 并指定 `zoom_sjw=true` 和目标网组。缩放可能改变图纸的修改标记，不会新增网片。
- **同一张图有多个网组**  逐个核对范围和片数。导入的网按分组标记识别，未标记的原生网按共用三维边分组，一个地块可能被拆成多组。不要只按列表顺序推断地块名称。
- **有旧网或多期重叠**  默认会拦截冲突。只有确认需要不同时期叠加时才考虑 `allow_overlap=true`，完全重复的网片仍会被拒绝。重叠地块面积不能简单相加。

> **发给 Codex**
>
> 只查询练习副本的图面网。列出每组 mesh_id、范围、片数和面积，以及异常数量。只有一组时定位到这组，有多组时先等我指定。不要重复展网。

### 6.6 从图面写回 SJW，再核对

> **发给 Codex**
>
> 在刚才的练习副本中找到与 slope.sjw 对应的网组。先用 write_sjw 预览，同一组写出到 `D:\测绘练习\图面回读01.sjw`。分别检查原文件和新文件，用 verify_sjw 将它们各自与同一图面网组逐片核对。报告片数、顶点数、最大坐标差和面积差。不要重新建网，也不要覆盖现有文件。

`write_sjw` 的 `output_path` 必须是新路径。一个有效网组可自动选择，多组时用 `mesh_id` 或 `handles` 之一。只有明确合并且各组不重叠时才用 `mesh_id="all"`。图面网片变更后重新扫描分组。

核验时看 `verified`、`file_triangles`、`drawing_triangles`、`max_coordinate_error_m` 和 `area_difference_m2`。如果 `verified=false`，先读 `reason`。网片排序、顶点起点或绕向变化可能导致文件字节不同，核验重点是三维顶点和连边。未改动的随包小样自检还要求文件字节一致。

### 6.7 只生成网文件或裁切范围

`export_sjw` 支持从 DAT、SJW、GCD 句柄或 SJW 句柄生成新文件。适合不落图的转换和指定范围裁切。

> **发给 Codex**
>
> 检查 slope.sjw。外环为 `[[101,101],[109,101],[109,109],[101,109]]`，扣除区为 `[[[104,104],[106,104],[106,106],[104,106]]]`。用 export_sjw 裁切另存为 `D:\测绘练习\裁切网01.sjw`，再用 inspect_sjw 复核输出面积应为 60 平方米。不要写入 CAD。

<a name="contours"></a>

## 7. 等高线、样条平滑和自动高程注记

### 7.1 从地形一次生成

`generate_contours` 支持 DAT、SJW 或指定的一批 GCD 块或 SJW 网片。已有人工调网结果时，选已调整的网。默认生成 DGX 折线，启用平滑或注记时需要当前图纸来检查邻线和文字避让，预览也要连接 CASS。

> **发给 Codex**
>
> 检查 hills.dat 的 187 个测点。在练习副本中用 generate_contours 先预览。等高距 0.5 米，基准标高 0 米，每 5 条一根计曲线。启用三次样条和自动高程注记，平面容差 0.4 米，字高 1.2 米，注记间距约 60 米，保留一位小数。先报告总线数、计曲线数、平滑回退和注记跳过情况。等我确认再落图。

确认后可以回复“按刚才参数正式生成一次，分别记录等高线和文字句柄，先不保存”。使用 `handles` 查曲线、`label_handles` 查文字。若只想快速校验普通折线，可另用 `slope.sjw`、`interval=2`、`base=0`、`index_every=5` 做预览，本机得到 5 条线，其中 1 条计曲线。

| 参数 | 含义和选法 |
| --- | --- |
| `interval`、`base`、`index_every` | 等高距、基准标高和计曲线倍数。等高距 0.5 m、倍数 5 时，计曲线高差为 2.5 m |
| `smooth`、`tolerance` | 开启三次样条，限制平面偏移。默认容差 0.35 m。检测到越界、交叉或偏移过大时，生成流程保留折线 |
| `auto_label`、`text_height`、`decimals` | 开启自动标高，设置文字高度和小数位。图纸 1∶500 时，模型中 1 m 对应纸上 2 mm |
| `spacing`、`index_only` | 间距为 0 时每条尽量标一次。只标计曲线用 `index_only=true` |
| `orientation`、`label_offset` | `uphill` 依据邻线判断上坡方向，证据不足按易读方向处理。`readable` 优先易读。偏移量按米计 |

### 7.2 已有折线，只做平滑

`smooth_contours` 以已有等高折线的 `handles` 为输入，保留原线，在默认图层 `MCP_DGX_FIT` 生成可编辑的三次样条副本。可以传 `boundary` 和 `holes` 限制越界。未通过检查的线会跳过。

> **发给 Codex**
>
> 用 entities 查 DGX 图层，分开列出等高折线、样条和文字。只对我指定的折线句柄调用 smooth_contours，容差 0.35 米，先预览。确认后把平滑副本放到 MCP_DGX_FIT，列出成功和跳过的原线句柄。

出图前检查原线与拟合线有没有重叠显示，特别留意未能平滑的线。平滑仅影响制图，土方量仍应基于原始地形计算。

### 7.3 已有线，只补文字

`label_contours` 对选定的 DGX 折线或样条进行标注，在 DGX 层生成编码为 201200 的文字。已有平滑副本时，传拟合线句柄，避免把原线和副本一起标注。

> **发给 Codex**
>
> 在刚才选定的等高线中，只给计曲线补标高。使用 label_contours，字高 1 米，保留一位小数，每条尽量标一次，字头尽量朝上坡。先预览并列出跳过原因，确认后再写入。

短线、密集区或已有文字附近可能找不到位置。先查预览中的跳过原因，再按出图比例调整字高、间距或偏移，避免整图重复注记。

<a name="volume"></a>

## 8. 土方计算与计算书

### 8.1 先选计算方法

| 任务 | 工具 | 计算范围与结果 |
| --- | --- | --- |
| 比较现状地形和水平面或斜面 | `earthwork` | 三角网法，只返回数值。给出挖填面积、体积和净挖方 |
| 按格统计，输出节点、分区图和报表 | `grid_earthwork` | 方格网法，支持设计标高、斜面或另一张设计地形，可画图、导出报告 |
| 比较两次实测地形 | `compare_epochs` | 两网按平面相交分片，在共同覆盖区比较同一位置的两期标高，可画图、导出报告 |

**符号约定**  现状减设计，或一期减二期。正值计挖、负值计填。净挖方等于挖方减填方，负数表示净填方。计算为几何方，未加松胀、压实、表土、边坡或运输系数。先确认两套数据采用相同平面坐标系、高程基准和单位。

### 8.2 三角网法

> **发给 Codex**
>
> 对 slope.sjw 用 earthwork 做两次只读计算。第一次整个网，设计标高 15 米。第二次取东、北坐标均在 101 至 109 米的正方形，扣除东、北坐标均在 104 至 106 米的内方形，设计标高仍为 15 米。对比计算范围、挖填面积、挖填方和净挖方，不出图。

全网面积应为 100 m²，挖、填各 125 m³。限定外环并扣除内方形后，面积为 60 m²，挖、填各 63 m³。需要斜面时给出设计基点 `origin=[东,北]`、该点设计标高 `design_height` 和东西、南北坡度 `slope_e`、`slope_n`。例如基点 `[100,100]` 为 15 m，向东升高 2%，向北不变，则 `slope_e=0.02`、`slope_n=0`。东移 10 m 后的设计高程为 15.20 m。

### 8.3 方格网法

> **发给 Codex**
>
> 用 slope.sjw 作为现状面，调用 grid_earthwork。格长 5 米，格网原点 [97,97]，旋转角 0 度，平场标高 15 米。先只计算，不出图、不生成报告。列出完整格、裁切格、挖方、填方和净方。

样例应得到 **1 个完整格、8 个裁切格**，挖方和填方各 125 m³，净方约为零。换成原点 `[100,100]` 会得到 4 个完整格。实际起伏地形对格长与格网位置敏感，应按项目口径固定参数。

- `cell_size` 是格长，`grid_origin` 是方格网定位点，`angle_deg` 从正东逆时针计。设计斜面的基点 `origin` 和格网原点可不同。
- 若设计面也是测量文件，先检查它，再使用 `design_path` 与 `design_sha256`，或传 `design_handles`。此时不要同时指定设计标高、坡度或设计基点。
- 需要在 CAD 分色时用 `draw=true`，`shading` 控制填色，`annotate_nodes` 控制节点注记，`text_height` 调整字高。

### 8.4 两期土方对比

> **发给 Codex**
>
> 一期用 slope.sjw，二期用 epoch2.sjw。分别 inspect_sjw 并保留各自校验值。调用 compare_epochs，只比较共同范围，不外推。报告一期和二期总面积、共同面积、各自独有面积、挖方、填方和净挖方。暂不出图。

本机样例的共同面积为 **100 m²**，两期独有面积均为 0，挖方 **245 m³**，填方 **45 m³**，净挖方 **200 m³**。顺序颠倒会使挖、填方向反过来。

- 文件方式分别使用 `first_path`、`first_sha256` 和 `second_path`、`second_sha256`。图面方式传 `target` 以及 `first_handles`、`second_handles`，不要混淆两批图元。
- 可用 `before.dat` 和 `after.dat` 练习测点不同的情况。重点看 `overlap_m2`、`first_only_m2` 与 `second_only_m2`，单期独有范围不计入两期变化量。

### 8.5 出图与生成计算书

方格网和两期对比的出图、导出报告是两个独立开关。只需要计算书时用 `draw=false` 并设置 `report_dir`。需要同时画图时，再提供已核对的 `target` 和 `draw=true`。

> **发给 Codex**
>
> 用 slope.sjw 计算方格网，格长 5 米、格网原点 [97,97]、角度 0 度、设计标高 15 米。在练习副本里按挖填分色，显示节点标高。把计算书导出到全新的 `D:\测绘练习\方格网报告01`。完成后给出 index.html 的路径、挖填合计、分界线和出图数量，先不保存图纸。

| 文件 | 如何使用 |
| --- | --- |
| `index.html` | 用浏览器打开，查看计算结果、分区和明细入口 |
| `summary.json`、`zero.csv` | 核对计算参数和汇总、挖填分界线坐标 |
| `cells.csv`、`nodes.csv`、`totals.csv` | 方格网专用，查看各格明细、节点高程及行列统计 |
| `overlay.csv` | 两期对比专用，查看叠加分片、对应标高与工程量 |

转交计算书时保留整个目录。图上拥挤处的文字可能被跳过，复核数量时以明细表为准。

<a name="help"></a>

## 9. 故障排查与维护

### 9.1 按现象查找

| 遇到的问题 | 建议处理顺序 |
| --- | --- |
| 提示找不到 `setup.ps1` | 检查 ZIP 是否已解压。用 `Get-Location` 看当前位置，进入能同时看到脚本和 `server.py` 的目录 |
| 找不到 Codex、uv 或 Python | 重新打开 PowerShell，执行第 1.1 节的命令检查路径。`py` 方案要能找到 64 位 3.12。只装了 `codex.cmd` 时安装脚本可使用它，三角网自检还需 `codex.exe` |
| 提示下载的脚本被阻止 | 先核对来源、校验值和脚本内容。若是下载标记且当地策略允许，按 [Microsoft 的 Unblock-File 说明](https://learn.microsoft.com/zh-cn/powershell/module/microsoft.powershell.utility/unblock-file) 仅解除已核实脚本的标记。组织策略禁止运行时请联系管理员 |
| 依赖安装失败，重试提示目录已存在 | 检查网络、Python 版本和首条报错。先确认是否有可用注册和旧程序，再备份本次未完成的安装目录并移到别处，避免误删原服务。缺少依赖缓存时不要加 `-Offline` |
| 已注册但对话里找不到 cass11 | 检查 `mcp get cass11` 的路径和启用状态。确认安装时与当前 Codex 使用相同账户和 `CODEX_HOME`，完全退出并重新打开 Codex，再建会话 |
| 只能看到标题，或 `connected=false` | 确认启动的是 CASS11，核对两个程序的权限、进程和目标路径。退出当前 CAD 命令、关闭模态窗口，再用 `list_drawings` 和 `status`。无法连接时，已保存 DWG 的 SJW 任务可试第 6.4 节 |
| `copy_engine=false` 或简码表找不到 | 检查核心控制台或 CASS 系统目录，按第 9.2 节设置对应变量 |
| 校验值、图名、句柄或网组不匹配 | 先重新检查文件和活动图，刷新对应的 `sha256`、`drawing_sha256`、`target` 和 `mesh_id`，核实是否换了文件 |
| 图面没有新增内容 | 查是否只调用了 `inspect_sjw`、仍处于 `preview=true`、使用了 `draw=false`，或结果在新 `output_dwg`。有网片时按第 6.5 节定位，避免重复绘制 |
| 计算面积异常、挖填相反 | 先查东西和南北坐标、单位、高程基准、期次顺序，再查外环与扣除区、格网原点、设计坡度、两期实际重叠范围 |

### 9.2 自定义安装路径

自动定位失败时，在 Windows 搜索“编辑账户的环境变量”，按实际情况添加用户变量。只添加需要的项，路径以自己电脑为准。

| 变量名 | 值应指向 |
| --- | --- |
| `CASS11_SYSTEM` | 包含 `JCODE.DEF` 和 `Feature.txt` 的 CASS `system` 文件夹 |
| `CASS11_CORE_CONSOLE` | AutoCAD 2021 的 `accoreconsole.exe` 完整文件路径，包含文件名 |

设置后重启 Codex 和 PowerShell，重新执行 `status` 或 `lookup_code`。只有前台图纸可达时，才对该图进行实时写入。

<a name="maintain"></a>

### 9.3 检查、升级与取消注册

在下载解压目录的 PowerShell 中，按需要**选择一项**。不要依次执行所有操作。

| 目的 | 命令 | 说明 |
| --- | --- | --- |
| 检查现有安装 | `.\setup.ps1` | 测试已安装程序、工具数量和注册情况，不执行全新安装 |
| 升级配套旧版 | `.\setup.ps1 -Upgrade` | 仅用于对应的早期 SJW 版本。先自行备份。脚本还会测试并备份要替换的文件，仅更新指定模块，不负责通用依赖迁移 |
| 取消注册 | `codex.exe mcp remove cass11` | 仅有 `codex.cmd` 时改用 `codex.cmd mcp remove cass11`。保留安装文件和图纸 |

需要进一步了解参数与计算方法，请查阅[工具参考](使用说明.md)、[本机自检与高级回归说明](验证脚本/说明.md)和 [Codex MCP 配置文档](https://developers.openai.com/codex/mcp/)。反馈问题时请注明 Windows、CAD、CASS、服务版本、出错步骤和脱敏后的报错。请勿上传真实工程图、测量坐标、密钥或账户配置。
