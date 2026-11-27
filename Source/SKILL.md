---
name: automatic-arcgis-pro
description: Create and edit research-area maps and layouts in the user's ArcGIS Pro session using local teaching templates and resources; inspect, clip, align and mosaic spatial data with ArcPy. Driven by any agent that can run local commands; no API needed.
---

# Automatic ArcGIS Pro

Use the live native bridge in the intended Pro PID. Confirm project path and inventory before editing. Select maps/layers by actual URI. Preserve source datasets, use new output paths, save every five edits and at completion, and leave Pro open by default.

## Using the plugin from an agent (recommended entry; no API key needed)

For impact ranges and point facilities use `coverage_analysis` with `source` and `facilities` absolute dataset paths. Pass `distance_m` for a geodesic buffer around a point, line or polygon, or omit it to use an existing polygon directly. Optional `facility_id_field` and `group_field` come from actual fields. Counts deduplicate each facility globally, while per-range counts retain each range–facility match. The operation returns GDB feature classes, CSV tables, a JSON record and a PNG when the active map exports successfully. Review the PNG visually before presenting it.

When asked for R charts, pass `r_report: true` in the same `coverage_analysis` call. R uses the existing CSV summaries, saves charts and package versions in `r-report`, and requires Rscript and ggplot2. If it fails, report the message and retain the already produced GIS outputs.

When the user asks to use the Automatic ArcGISPro plugin (e.g. "调用 automatic arcgispro 插件，帮我画江西省研究区图"), **you are the planner** and the plugin executes. Do not rebuild the workflow with your own ArcPy scripts; send the plugin's operations, which run the same built-in workflows as its chat panel, show every step in Pro, checkpoint and save, and store the conversation in the plugin's history:

1. ArcGIS Pro must be open with a project (ask the user to open it if the script reports no Pro).
2. Python: ArcGIS Pro's own interpreter, `<InstallDir>\bin\Python\envs\arcgispro-py3\python.exe` (InstallDir from `HKLM\SOFTWARE\ESRI\ArcGISPro`).
3. Once per task read the operation reference: `"<python>" "<this skill>\scripts\agent_call.py" guide` (ops, arguments, fast paths such as builtin_plan + builtin_run + builtin_layout for study-area maps, builtin_figure for the user's own data, cartography rules). Follow it as if it were your own instructions.
4. Write a batch (at most 5 operations) to a JSON file, e.g. `[{"op":"builtin_plan","args":{"region":"江西省","year":2023}},{"op":"builtin_run","args":{}},{"op":"builtin_layout","args":{}}]`, and run `"<python>" "<this skill>\scripts\agent_call.py" run --new --request "<the user's request verbatim>" --calls <file>`. Later batches of the same task omit `--new` (the folder, map and recipe carry over). With several Pro windows add `--pid <id>`.
5. The script prints the actual result of each operation (`failed: true` when one failed; later calls of that batch were skipped). Read it, fix arguments from the error, continue until done. Never claim a step you did not see succeed.
6. Before reporting, open the preview PNG in the task folder's `evidence` and look at it yourself: legend, scale bar or insets covering data, clipped extent, text off the page. Fix what you see, then tell the user what was done.

**Say your name.** Pass `--client "<your product name>"` on every call (`agent_call.py --client "Claude Code" run ...`, also `豆包`, `Codex`, `Cursor`, ...). The plugin's 连接状态 window (Add-In tab > 连接状态) lists connected AIs by that name with their command count and last step; unnamed clients appear as “未署名的 Agent”. `agent_call.py --client "<name>" ping` shows who is connected.

**Several AIs can be connected to one Pro.** Changes run one at a time and only one task runs at a time: `Pro 正在为 <name> 执行“<task>”` means another AI's task is still running. Wait for it to finish; do not close Pro or retry in a loop. Reading state stays open.

## ArcGIS Pro below 3.6 (test first, adapt only if needed)

The delivered add-in is built for Pro 3.6 (`desktopVersion="3.6"`, .NET 8). Pro loads an add-in only when Pro's own version is at least the declared version within 3.x, so 3.6+ normally works and 2.x is unsupported. For 3.0–3.5:

1. **Test first.** Read the Pro version (`HKLM\SOFTWARE\ESRI\ArcGISPro` → `Version`). Run the installer, ask the user to restart Pro and open a project, then check: `%LOCALAPPDATA%\ProLiveBridge\sessions\<Pro PID>.json` exists, and an `agent_call.py` batch such as builtin_plan {"region":"江西省","boundary_only":true} + builtin_run {} completes. If both work, stop: nothing to adapt.
2. **Adapt when the test fails** (no session file / no "连接状态" button / add-in load error):
   - Ensure a .NET SDK is installed (`dotnet --list-sdks`; install the current .NET SDK if missing — it builds net6.0 and net8.0 targets).
   - Run `scripts\build.ps1` (no arguments). It reads the installed Pro, declares `desktopVersion` = that 3.x version and targets that Pro's runtime (3.0–3.4 → net6.0-windows, 3.5 → net8.0-windows), then packages `artifacts\ProLiveBridge-3.6.esriAddinX` (file name kept for the installers).
   - If compilation fails, fix only the reported API differences in `native\*.cs` for that Pro version (consult the ArcGIS Pro SDK API reference for the version; prefer equivalents available in both versions), rebuild, and repeat.
   - Install the rebuilt package (`scripts\install.ps1`, or copy it into `手动安装\` and run the installer), ask the user to restart Pro, and repeat the test in step 1.
3. **Verify the built-in workflows**, because some ArcPy layout functions are newer than early 3.x: run a boundary extraction, then one study-area figure (agent_call.py: builtin_plan {"region":"江西省","year":2023} + builtin_run {} + builtin_layout {}). If a Python step fails on a missing ArcPy method or property, adapt only that call in `scripts\builtin_layout.py` / `builtin_figure.py` / `visible_builtin.py` with a version-safe alternative, and re-run.
4. Report to the user exactly what was changed and what was verified. Never modify the user's data or projects while adapting; keep the original add-in file as a backup.

## Layout choice (standard)

Study-area templates — `triple` (location / elevation / land cover), `inset`, `pair` via `builtin_layout` — are ONLY for study-area maps (研究区图). Every ordinary figure of the user's own data uses `builtin_figure`: one equal panel per dataset with shared extent, scale, classification and one legend, arranged 1×1, 1×2, 2×2 (three datasets: 2×2 with the legend in the spare cell, or 1×3 when larger), 2×3 and so on. Never put user data into a study-area template, and never ask the user which layout to use.

Spatial-statistics and attribute results (hot spot, LISA, GWR, any numeric field) also use `builtin_figure`, one panel per variable: `fields` per panel, optional `styles`/`legend_titles`/`panel_colors`. `Gi_Bin` gets the 7 standard hot/cold spot classes, `COType` the HH/HL/LH/LL/not-significant colours, other numeric fields rounded Jenks classes (a break at 0 and blue/red sides for signed values such as coefficients). Numeric classes are written to a copy in the task folder and drawn as unique values: a graduated-colour renderer created from ArcPy inside the runner kept no class breaks and drew nothing. Panels with different variables get their own legend beside each panel. For English figures pass `"english": true` (English class labels, Latin fonts); a single panel gets no (a) letter; national maps put the South China Sea inset bottom-right.

Step-by-step analyses (multi-year indices, risk assessments): layers stack and only the top one is visible. Add a study-area boundary over rasters with `add_layer` `"hollow": true` (outline only; a filled polygon on top hides all data). Show raw inputs one by one with a stretch as each is added; then for each result add ONE layer, style it at once with the final colours (the same classes as the figure) and hide what it covers before adding the next. Integer class rasters (1..n) in `builtin_figure`: pass `unique_values` [[1,"Low",[r,g,b]],...] with `breaks`, `class_labels` and `shared_classification`, so a period lacking some classes keeps the shared colours (a manual-interval colorizer collapsed such a raster to one colour).

Factors cut to a region: `builtin_figure` with `clip_to` (boundary from `builtin_run`, `boundary_only`) clips and projects every dataset itself, one visible step each; `columns` fixes the grid (3 for 3×3); `basemap` `terrain2` = World_Terrain_Base2. Rasters of different variables become small multiples: shared extent, outer-edge graticule labels, one uniform blue-to-red ramp, a stretched colour bar (1–99 %) in each map's emptiest corner, north arrow and a one-division scale bar in panel (a). Never call CalculateStatistics inside Pro's runner (minutes even for small rasters). Every figure (study-area templates included) is assembled visibly: all elements hidden, layout opened, then shown panel by panel, preview exported afterwards.

## Research maps

Start each new target map workflow by clearing automatic basemap layers only, preserving business data. builtin_process enforces this once per job/map before display/processing. Add intended basemaps after initialization; do not clear repeatedly between steps. Template catalogue entries without source layouts are references, not executable templates. Native chat exposes executable templates only; terrain-landcover is a documented alias to terrain-landcover-shaanxi. A missing read-only template inspection returns alternatives without aborting the whole workflow.

Built-in region recipes now support province/city/county/town. Read [programmatic study workflow](references/programmatic-study-workflow.md). Pass level and full region/parent names or codes to builtin_plan; use boundary_only=true for extraction-only tasks. Resolve ambiguity from cached administrative candidates, never choose the first match. Unmatched township parent links cannot select a provincial DEM automatically. Defaults are disclosed display copies: province 300 m, city 100 m, county/town 30 m; explicit user resolution wins. Lower-level recipes include a physical DEM window before projection. This is preprocessing/display support, not arbitrary-region complete-layout acceptance.

For boundary-first requests, visibly add the national province source, select the requested region, extract, add and zoom to the result before heavy raster processing. Native chat `builtin_process` now requires `map_uri` on its first invocation and performs these separate display stages automatically; later steps display their outputs in that same map. Style separately afterwards. Do not delay the first boundary display for optional basemap decoration. Provider timings are recorded in job events; first model inference still precedes this flow. Sequence tests do not establish live rendering acceptance.

For the supplied fixed resource pack, use `builtin_resources.plan` / chat `builtin_plan` first. The user-approved metadata is reused after cheap size/mtime/component checks; do not repeatedly inspect source fields, CRS, RAT, XML or unchanged coverage. `builtin_process` runs one of six checkpointed provincial preprocessing steps. Display each output before proceeding. Changed/external inputs alone need dataset inspection. This fixed path covers preprocessing, not a claim that all layouts are automated. Default province display copies are 300 m, explicitly disclosed; preserve source data and honor requested resolution. Split long GP steps; a bridge timeout does not cancel Pro processing and must never trigger blind replay.

Create a new independent output folder for every new mapping task. Keep its APRX, default GDB/toolbox, extracted boundaries, clipped TIFFs, processing parameters and validation together. Use the recorded default DEM and land-cover palettes in `assets/cartography-profile.json` unless the user specifies another scheme; derive elevation break values from the new region, not from Shaanxi.

Load `assets/cartography-profile.json` for typography and layout defaults. Read `assets/library-index.json` to locate resources; resolve relative paths against the configured library root. `assets/learned-layouts.json` references six original teaching layouts. Seven series are indexed; source extraction is not arbitrary-region acceptance. The Shaanxi triple-panel recording is the completed visual reference.

Use `scripts/template_library.py` to inspect source geometry and prepare independent frame skeletons. Supply actual map URI and extent in that map's CRS for EVERY frame, including insets. Native `layout_element` accepts `extent` and sets camera through the SDK. Never rely on copied camera metadata or source-region scale. Verify `layout_inspect` actual frame URI and extent. Skeletons exclude original region labels, legends and grids; build these from current data and the profile. Do not report a skeleton as a finished map.

Read [source image observations](references/template-observations.md) when selecting a family: coastal sampling, Guizhou inset, Yunnan paired panels, Pearl River globe/multiscale context and district context have different visual structures.

Clear automatic basemaps from each new map; add the selected basemap first; add layers and styling changes individually with short visible holds. Create an empty layout and add elements individually. Use finite ArcPy while map views are active, then native SDK operations after opening layout. Do not use a Python-window listener or batch an entire map into one reveal during demonstrations.

Default A3 landscape, 22 pt labels/graticules/legends, 24 pt legend titles, 26 pt panel headings, ArcGIS North Arrow 3 (ArcGIS 2D, standard; one shared arrow and scale bar beside the legend in multi-panel figures). Always zoom each frame to the data (data must fill at least 75% of the frame). SimSun for Chinese and Times New Roman for Latin text. Adjust placement before reducing type. Keep regional frames at matching extents. Place dynamic service credits outside the page; no boilerplate basemap footer. Ordered rivers have graded widths and colors.

The resource pack root is `LibraryRoot` in `%LOCALAPPDATA%\AutomaticArcGISPro\settings.json`; the installer sets it to the `resources` folder of the resource pack (a separate, optional download extracted next to the plugin) or, when that is absent, to the bundled `基础资源` (basemap .lyrx, province/city/county boundaries, national lines). Without the resource pack, user-data figures, analysis and province/city/county boundaries still work; study-area maps (DEM, land cover) and towns stop with "资源包未安装": tell the user to download `Automatic ArcGISPro_资源包.rar`, extract it next to the plugin and rerun `手动安装\安装.cmd` (or pick the folder in 设置). Never substitute other data. New task folders go to `OutputRoot` (default `Documents\Automatic_arcgispro_projects`). Provincial DEM and multi-year land-cover files are now present. Follow [standard resource workflow](references/standard-resource-workflow.md): inspect CRS first, extract the requested administrative area, standardize local data to Asia Lambert Conformal Conic, clip DEM/land cover by the actual boundary, validate and then symbolize. Use bilinear resampling for DEM and nearest-neighbor for categories. Distinguish resource_root from the teaching template_root. Verify actual coverage and metadata; file presence alone is not proof of complete national coverage. Report display resampling and lost tiny categories. Avoid redundant statistics.

## Installing for a user (configure, do not stop at copying files)

After `手动安装\install.ps1` and copying this folder into your skills directory (Claude Code `%USERPROFILE%\.claude\skills`, Codex `%USERPROFILE%\.codex\skills`; other agents such as WorkBuddy, DeepSeek-based agents, Trae, Cursor or Qoder: their own skills/rules folder, or remember this folder's path and read this file when the user says “调用 automatic arcgispro 插件”), finish the setup and check it:

1. Run `scripts\configure_plugin.py` (no arguments) with ArcGIS Pro's Python (`<InstallDir>\bin\Python\envs\arcgispro-py3\python.exe`, InstallDir from `HKLM\SOFTWARE\ESRI\ArcGISPro`). It writes `%LOCALAPPDATA%\AutomaticArcGISPro\settings.json` (resources, output folder). Agent use needs no API.
2. If Pro is open with a project, run one read-only batch to prove the connection: `agent_call.py run --new --request "安装检查" --calls <file with [{"op":"status","args":{}}]>`.
3. Report: `resources_kind` (`full` = resource pack, `base` = bundled base resources only), output folder, the status check result; remind the user to restart Pro if it was running during installation.

## Troubleshooting a user's error

Users are told to paste errors to you. Read the error, then the newest job under `%LOCALAPPDATA%\AutomaticArcGISPro\jobs` (events, result.json), the conversation under `...\conversations`, and the native log `%LOCALAPPDATA%\ProLiveBridge\bridge.log`. Typical causes: Pro not open or started as administrator (the bridge pipe rejects it), Pro below 3.6 (see above), no internet for Esri basemaps, for the in-Pro chat box only: wrong API address, model name or key (rerun `configure_plugin.py --endpoint ...`), a Python path set in 设置 that lacks the standard library pieces (leave it empty to use Pro's Python), the resource pack not installed (`资源包未安装`). Fix the cause in the plugin or settings, retest with `configure_plugin.py` or a small request such as an `agent_call.py` batch such as builtin_plan {"region":"江西省","boundary_only":true} + builtin_run {}, and tell the user what you changed.

## User customization (DIY workflows)

Users may ask you to turn the plugin into their own workflow (fixed palettes or fonts, their group's layout, one-sentence pipelines such as "NDVI 冷热点"). Change this skill folder (prompt rules in `scripts\chat_service.py`, figure code in `scripts\builtin_figure.py` / `builtin_layout.py`, standards in `assets\cartography-profile.json`), run the tests that exist, rebuild with `scripts\build.ps1` from this folder (it embeds the scripts next to it into the add-in), install, and verify with one real request whose preview you look at. Record every change in `我的改动.md` in this folder, because installing a newer plugin package overwrites the folder: back it up before an update and re-apply the recorded changes afterwards.

## Execution and installation

Read [product notes and evidence](references/product.md) for preview compatibility. `scripts/chat_service.py` takes structured operations from the calling agent (`agent_call.py`) and executes them sequentially against one Pro PID.

Build with `scripts/build.ps1` (auto-detects the installed Pro 3.x); install with `scripts/install-product.ps1` or `Install.cmd`. Replaced add-ins are backed up. Companion files are embedded in the add-in. This build targets Pro 3.6/.NET 8; other versions need matching SDK builds and runtime acceptance. External agents may continue using MCP.

After timed-out mutations inspect state before retrying. Honor pause/stop between finite steps. Validate persisted sources, frame geometry and visible appearance. Never put credentials in prompts, history, logs or packages.

Consult [cartography](references/cartography.md), [raster validation](references/rasters.md) or [bridge setup](references/setup.md) as needed. Older examples reference stable 0.3.x and sample paths; use current runtime and actual project instead.
## Vector deliveries and overlays
Use the local workflows described in references/vector-workflows.md for batch QC/import and per-zone line length or polygon area. Both workflows operate on local files, create a new output folder, and work without opening the Pro UI. For MCP use pro_batch_ingest and pro_zonal_measure. Report rejected inputs even when other datasets were imported.
2.2.4 · ArcGIS Pro 3.7
质检预演：batch_ingest 支持 dry_run；实际入库可检查预期坐标系和几何问题。
分区统计：可指定 zone_id_field，汇报零命中和分区重叠。
人口覆盖：agent_call.py local population_estimate --args-json args.json
示例 {"ranges":"D:/data/test.gdb/zones","population":"D:/data/test.gdb/units","population_field":"pop","output_folder":"D:/results/pop-01"}
人口面按面积比例分摊，假设单元内人口均匀分布；人口栅格须为每像元人数，需要 Spatial Analyst。
可使用 source 与 distance_m 生成缓冲范围；covered_population 为合并范围内估算值，sum_of_ranges 是各范围之和。
离线设施统计：coverage_analysis 可通过 local 和 MCP 调用。
自测：使用 ArcGIS Pro Python 运行 agent_call.py selftest --output 新目录。
