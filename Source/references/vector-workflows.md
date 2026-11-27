两个工具共用 agent_call.py local 入口。使用 Pro 自带的 python.exe，参数文件采用 UTF-8 JSON。

批量质检入库
python agent_call.py local batch_ingest --args-json ingest.json
{"input_root":"D:/data/delivery","output_folder":"D:/results/check-01","rules":{"roads.shp":{"id_field":"road_id","field_types":{"road_id":"String"},"rename":{"road_id":"business_id"}}}}
目录递归扫描矢量要素类。rules 的键是相对于输入目录的路径，使用 / 分隔；类型用 ArcPy 字段类型名。按数据集检查坐标系和空几何，按规则检查业务编号、字段类型与重命名。问题数据整层跳过，其余写入 delivery.gdb。report.json 记录状态、数量和错误。partial 表示存在拒收项。

分区统计
python agent_call.py local zonal_measure --args-json stats.json
{"zones":"D:/data/city.gdb/districts","features":"D:/data/city.gdb/roads","group_field":"road_type","output_folder":"D:/results/length-01"}
同坐标系下逐区裁切，线长按测地线千米、面按测地线公顷统计。相互重叠的分区分别计数，重叠业务要素按各自几何累计；相邻分区的共边线可以同时命中两区。zone_totals.csv 保留零命中分区，zone_groups.csv 输出类别明细。输出目录须为新路径。

MCP：在支持 MCP 的独立 Python 环境安装 mcp[cli] 1.x，使用 python 和 scripts/server.py 的绝对路径启动 stdio 服务。server.py 自动定位本机 Pro Python。客户端调用 pro_batch_ingest 或 pro_zonal_measure，使用上面的 JSON 参数对象。无需在 ArcPy 环境安装 mcp。
Codex：codex mcp add arcgis-pro -- "MCP环境的python.exe" "Source目录/scripts/server.py"
Claude Code：claude mcp add --transport stdio arcgis-pro -- "MCP环境的python.exe" "Source目录/scripts/server.py"
2.2.4 · ArcGIS Pro 3.7
质检预演：batch_ingest 支持 dry_run；实际入库可检查预期坐标系和几何问题。
分区统计：可指定 zone_id_field，汇报零命中和分区重叠。
人口覆盖：agent_call.py local population_estimate --args-json args.json
示例 {"ranges":"D:/data/test.gdb/zones","population":"D:/data/test.gdb/units","population_field":"pop","output_folder":"D:/results/pop-01"}
人口面按面积比例分摊，假设单元内人口均匀分布；人口栅格须为每像元人数，需要 Spatial Analyst。
可使用 source 与 distance_m 生成缓冲范围；covered_population 为合并范围内估算值，sum_of_ranges 是各范围之和。
离线设施统计：coverage_analysis 可通过 local 和 MCP 调用。
自测：使用 ArcGIS Pro Python 运行 agent_call.py selftest --output 新目录。
