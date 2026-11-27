# Automatic ArcGIS Pro

在 Windows 上用自然语言、命令行或 MCP 工具驱动 ArcGIS Pro。你可以把一批 GIS 数据质检后写入文件地理数据库，统计每个街区的管线长度、设施数量和受影响人口，也可以在打开的 Pro 工程中生成专题地图。

本文对应 **2.2.4 验收版，目标 ArcGIS Pro 3.7**。首次试用建议从下面的合成样例开始，全程使用插件自己创建的数据。

## 功能与入口

| 想完成的工作 | 怎么用 | 得到什么 |
|---|---|---|
| 检查和整理矢量交付数据 | 本地工作流 `batch_ingest`，先设 `dry_run=true` | 质检 CSV、逐层状态；正式入库时生成 `delivery.gdb` |
| 按区计算道路长度或用地面积 | `zonal_measure`，输入面分区及同坐标系的线或面 | 分区总表、分类明细、零命中与分区重叠提示 |
| 查找施工或事件影响范围内的设施 | `coverage_analysis`，输入范围、设施点和可选缓冲距离 | 范围和命中要素、去重清单、分类汇总、逐范围明细 |
| 估算服务范围内的人口 | `population_estimate`，输入范围及人口面或人口计数栅格 | 逐范围人口、合并范围人口、重复计入量、范围要素 |
| 输出覆盖统计图 | 在设施统计中启用 `r_report=true` | R 分类图、逐范围图、分页 PNG、运行版本记录 |
| 检查、裁剪和统一栅格 | MCP 调用 `pro_raster_info`、`pro_clip_raster`、`pro_align_raster`、`pro_mosaic_rasters` | 元数据、裁剪栅格、对齐或镶嵌结果 |
| 提取行政区与制作研究区图 | 在 Pro 工程中调用 `builtin_plan` → `builtin_run` → `builtin_layout` | 边界、处理后的专题数据、带定位图的布局及预览 |
| 用自己的数据制作专题图 | `builtin_figure`，指定数据、变量、图题和分图列数 | 多期或多因子分图，可按热点、LISA、GWR 等结果字段制图 |
| 调整与导出地图 | 通过 Agent 或 MCP 操作图层、标注、颜色、图例、布局、缩放与导出 | 可继续编辑的工程，PDF、PNG 或 JPEG |
| 执行其他 GIS 操作 | 查询已安装的 GP 工具参数，执行 ArcPy 或按筛选条件更新属性 | 所选工具的输出、消息和任务记录 |

## 安装与首次连接

1. 准备已获得许可的 ArcGIS Pro 3.7。将发行 ZIP 完整解压到固定目录，使 `Source`、`Upgrade.cmd`、`upgrade.ps1` 和 `ProLiveBridge-3.6.esriAddinX` 位于同一层。安装件文件名沿用旧版，包内清单指定 Pro 3.7。
2. 保存工程并退出 ArcGIS Pro，双击 `Upgrade.cmd`。脚本安装加载项并更新 Codex 技能，把被替换的文件备份到 `%LOCALAPPDATA%\AutomaticArcGISPro\upgrade-backup`。
3. 打开一个测试工程和地图，在 **加载项 → 连接状态** 查看插件。打开 PowerShell，切换到解压目录，执行下列命令。后文示例沿用这些变量。

~~~powershell
$root = (Get-Location).Path
$pro = (Get-ItemProperty 'HKLM:\SOFTWARE\ESRI\ArcGISPro').InstallDir
$py = Join-Path $pro 'bin\Python\envs\arcgispro-py3\python.exe'
$agent = Join-Path $root 'Source\scripts\agent_call.py'
& $py $agent --client "PowerShell" ping
~~~

实时操作需要打开 Pro 工程。本地四项文件分析使用 Pro 的 Python 和 ArcPy，可以关闭 Pro 窗口运行。研究区制图所需的行政区、DEM、土地利用等数据需单独配置。已有安装可沿用原资源路径；首次配置时将下面的示例路径换成实际资源目录。

~~~powershell
& $py (Join-Path $root 'Source\scripts\configure_plugin.py') --resources 'D:\GIS\resources' --output-root 'D:\GIS\results'
~~~

基础资源支持省、市、县边界提取。包含乡镇、分省 DEM 和土地利用的研究区流程需要相应完整资源。自有矢量数据的四项文件分析可直接使用自己的输入。

## 快速上手：用样例做一次完整分析

运行自测会创建数据和结果，可在文件资源管理器中逐项查看。完整自测包含人口栅格求和，需要 Spatial Analyst 许可。每次指定一个新的输出目录。

~~~powershell
$demo = Join-Path $env:TEMP ('arcgis-demo-' + [guid]::NewGuid().ToString('N'))
& $py $agent selftest --output $demo
Get-Content (Join-Path $demo 'selftest.json') -Raw -Encoding UTF8
~~~

验收机通过 **11 项检查**。样例有两个各含 1,000 人和 2,000 人的人口单元，多个范围彼此重叠。各范围估算人口之和约为 4,500 人，合并后的范围覆盖约 3,000 人。可据此核对两种统计口径。

下面的 PowerShell 函数把参数写为 UTF-8 JSON，再调用 CLI。直接接着上一步运行即可。换成自己的数据时，更换路径、字段名及单位；每次运行使用新的结果目录。

~~~powershell
$db = Join-Path $demo 'data\scene.gdb'
function Invoke-GisWorkflow($operation, $parameters) {
    $json = Join-Path $demo ([guid]::NewGuid().ToString('N') + '.json')
    $parameters | ConvertTo-Json -Depth 8 | Set-Content $json -Encoding UTF8
    & $py $agent local $operation --args-json $json
    if ($LASTEXITCODE -ne 0) { throw "工作流失败，请查看控制台和结果目录中的 report.json。" }
}
~~~

### 1. 先质检，再入库

~~~powershell
$params = @{
    input_root = Join-Path $demo 'data\delivery'
    output_folder = Join-Path $demo 'my-qc'
    dry_run = $true
    rules = @{
        'roads.shp' = @{ id_field = 'road_id'; rename = @{ road_id = 'business_id' } }
        'sub/pois.shp' = @{ id_field = 'poi_id' }
    }
}
Invoke-GisWorkflow 'batch_ingest' $params
$params.dry_run = $false
$params.output_folder = Join-Path $demo 'my-import'
Invoke-GisWorkflow 'batch_ingest' $params
~~~

先看 `qc_report.csv` 中每个图层的状态。`partial` 表示部分图层被拒收，应结合各层错误解释交付结果。样例包含重复编号、缺失坐标系和自相交面。规则键为相对于输入目录的路径，使用 `/` 分隔；可指定 `expected_wkid`、`required_fields`、`not_null`、`field_types`、`id_field` 和 `rename`。通用规则放在 `defaults`，各图层规则放在 `rules`。本版预演和实际入库都会检查几何。

### 2. 分区统计线长或面积

~~~powershell
Invoke-GisWorkflow 'zonal_measure' @{
    zones = Join-Path $db 'zones'; features = Join-Path $db 'roads'
    zone_id_field = 'name'; group_field = 'road_type'
    output_folder = Join-Path $demo 'my-road-length'
}
~~~

打开 `zone_totals.csv` 看各区总量，打开 `zone_groups.csv` 看各类道路长度。线按测地线千米统计，面按测地线公顷统计。演示面积统计时把 `features` 换成 `units`，并删去 `group_field` 或改为该面图层中实际存在的分类字段。两个输入须有相同坐标系。重叠分区分别统计，共边上的道路也可能计入多个区。

### 3. 管线周边设施与 R 图表

~~~powershell
Invoke-GisWorkflow 'coverage_analysis' @{
    source = Join-Path $db 'roads'; facilities = Join-Path $db 'facilities'
    distance_m = 1000; facility_id_field = 'fid_code'; group_field = 'kind'
    output_folder = Join-Path $demo 'my-facilities'; r_report = $false
}
~~~

`distance_m` 为米。点、线影响源需要正距离；已有范围面可省略距离直接统计。设施须为点，指定的设施编号须唯一，省略编号字段时使用 OID。样例中全局去重后有 **2 个设施**，分管段统计有 **3 条命中关系**。

需要图表时，安装 Windows 版 R，在 R 控制台运行 `install.packages("ggplot2")`，再将 `r_report` 改为 `$true` 并选择新的输出目录。插件支持通过 `AUTOMATIC_ARCGIS_RSCRIPT` 指定 `Rscript.exe` 的绝对路径。检查 `report.json` 中的 `r_report.status`，成功时在 `r-report` 中查看 PNG 和版本记录。图表每页最多 25 项。R 出图失败时，已生成的 GIS 成果可继续使用。

### 4. 估算人口覆盖

~~~powershell
Invoke-GisWorkflow 'population_estimate' @{
    ranges = Join-Path $db 'zones'; range_id_field = 'name'
    population = Join-Path $db 'units'; population_field = 'pop'
    output_folder = Join-Path $demo 'my-population'
}
~~~

`range_population.csv` 给出逐范围面积、估算人口和人口密度。`report.json` 中的 `covered_population` 是合并范围后的人口，`sum_of_ranges` 是各范围之和，`overlap_double_count` 是重复计入量。人口面按相交面积比例分摊，假设每个人口单元内分布均匀。

人口栅格使用每像元人数，采用像元中心规则求和，需要 Spatial Analyst。可把 `population` 换成 `Join-Path $demo 'data\pop_count.tif'` 并删除 `population_field`。人口密度栅格应先换算为每像元人数。要围绕设施估算，则用 `source` 和 `distance_m` 替代 `ranges`。无有效像元的范围可能返回零，应连同报告中的警告解读。

## 在 Codex、Claude Code 或其他 Agent 中使用

支持通过 MCP 接入兼容的 AI Agent 与客户端，并提供 Codex、Claude Code 配置示例。其他客户端可参照其 MCP 配置方式接入，兼容性以实际测试结果为准。

**能执行本地命令的 Agent** 可以直接读取 `Source/SKILL.md`，使用上述 CLI。连接实时工程时先运行 `ping`，再用 `guide` 查看当前操作参数。多开 Pro 时，在 `run` 命令使用 `--pid` 选择工程进程。需要只读检查时，可以这样做：

~~~powershell
$calls = Join-Path $demo 'inventory.json'
'[{"op":"inventory","args":{}}]' | Set-Content $calls -Encoding UTF8
& $py $agent --client 'PowerShell' run --new --request '读取当前工程图层目录' --calls $calls
~~~

可以直接对 Agent 说：

- **研究区图**：“用已配置的资源做江西省 2023 年研究区图，展示区位、高程和土地利用，并导出预览。” Agent 可依次调用 `builtin_plan`、`builtin_run`、`builtin_layout`。
- **专题图**：“把这三期 NDVI 栅格按相同范围、分级和配色做成并排图。” 提供每个输入路径，Agent 调用 `builtin_figure`。制图前核实日期和单位，看到预览后检查图例是否挡住数据。
- **栅格处理**：“检查这两幅影像的坐标系、像元大小和网格原点，把第二幅对齐到第一幅，再按研究区裁剪。” 类别数据选最近邻，连续值根据任务选择重采样方式。
- **布局导出**：“列出当前工程的布局，将指定布局以 300 DPI 导出 PDF。” 名称需唯一，导出还支持 PNG 和 JPEG。
- **工具调用**：“先查看 `analysis.Buffer` 在本机的参数，再对指定道路做 100 米缓冲并写入新要素类。” 使用实际工具参数及已许可的扩展。

**支持本地 MCP 的客户端** 可以通过 stdio 启动 `Source/scripts/server.py`。准备单独的 Python 3.11 或更高版本环境并安装 MCP 1.x；服务会定位本机 Pro Python 执行 ArcPy。以下命令在解压目录运行，需要 Windows Python 启动器，以及所选客户端的命令行程序。

~~~powershell
py -3.11 -m venv .venv-mcp
$mcpPy = (Resolve-Path '.venv-mcp\Scripts\python.exe').Path
& $mcpPy -m pip install 'mcp>=1.12,<2'
$server = (Resolve-Path 'Source\scripts\server.py').Path

# 按使用的客户端选择一条
codex mcp add arcgis-pro -- "$mcpPy" "$server"
claude mcp add --transport stdio arcgis-pro -- "$mcpPy" "$server"
~~~

其他 stdio 客户端将 `command` 设为该环境的 Python 绝对路径，`args` 设为仅含服务器脚本绝对路径的数组。在客户端列出工具，先用 `pro_sessions` 和 `pro_status` 检查实时连接；四项文件分析可以直接传入与 CLI 相同的参数对象。

### MCP 工具索引

| 工作内容 | 工具 |
|---|---|
| 会话、进度、绘制状态 | `pro_sessions`、`pro_status`、`pro_task_progress`、`pro_draw_state` |
| 工程与视图 | `pro_open_project`、`pro_save_project`、`pro_save_and_close`、`pro_list_maps_layouts`、`pro_open_map` |
| 图层与属性 | `pro_add_layer`、`pro_set_visibility`、`pro_set_color`、`pro_set_labels`、`pro_update_attributes` |
| 范围与刷新 | `pro_zoom_to_extent`、`pro_zoom_to_layer`、`pro_redraw` |
| 栅格 | `pro_raster_info`、`pro_clip_raster`、`pro_align_raster`、`pro_mosaic_rasters`、`pro_demo_raster_workflow` |
| 布局与研究区图 | `pro_build_study_map`、`pro_create_layout`、`pro_open_layout`、`pro_add_layout_element`、`pro_inspect_layout`、`pro_service_layer_credits`、`pro_export_layout` |
| 地理处理与脚本 | `pro_gp_tool`、`pro_execute_python` |
| 本地分析 | `pro_batch_ingest`、`pro_zonal_measure`、`pro_coverage_analysis`、`pro_population_estimate` |

实时修改前通过目录查询确认目标工程和图层 URI。同名图层可能指向不同数据集。`pro_gp_tool` 省略 `parameters` 时返回工具用法；属性更新、保存关闭工程和执行 Python 都会影响实际工程或数据。

## 常见问题

| 现象 | 如何处理 |
|---|---|
| `ping` 找不到会话 | 确认 Pro 已打开工程，在“加载项”查看“连接状态”。安装时正在运行的 Pro 需保存并重启。 |
| 本地工作流提示输出目录已存在 | `output_folder` 须为新的绝对路径。选一个新的任务目录，保留已有结果以便比对。 |
| 数据被拒收或结果为零 | 查 `report.json`、`qc_report.csv` 和逐范围明细。检查坐标系、单位、字段类型、几何和范围交集。 |
| R 图表缺失 | 检查报告中 R 的错误消息、`Rscript.exe` 路径和对应 R 环境的 `ggplot2`。 |
| 行政区或高程资源找不到 | 检查配置中的资源根目录和实际数据。自测使用合成数据，可先用自测定位环境问题。 |

## 二次开发与验证范围

`Source/native` 是 C# 加载项，`Source/scripts` 包含 CLI、MCP、ArcPy 和 R 实现，`Source/references` 提供操作参考。在装有匹配 .NET SDK 和 Pro 的 Windows 上运行 `.\Source\scripts\build.ps1`，输出位于 `Source/artifacts`。发布前核对包内 `Config.daml` 的插件版本和目标 Pro 版本，并在测试工程执行自测与界面联调。

2.2.4 验收覆盖本地文件工作流、人口面及人口栅格估算。此前标准 MCP 客户端已验证批量入库和分区统计。新增人口工具已在 MCP 服务中注册，Claude Code、Codex 对话和该工具的 MCP 端到端调用仍待独立验证。

本插件运行依赖用户自己的 ArcGIS Pro 许可，部分分析需要扩展许可。本仓库源码以 MIT 许可证发布，详见根目录 `LICENSE`。第三方数据与库请遵守其各自授权。ArcGIS Pro 本身仍需用户自行取得 Esri 许可。
