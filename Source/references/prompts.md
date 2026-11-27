# Example requests

Good prompts specify the scientific content and publication constraints; they cannot repair ambiguous datum metadata or substitute for visual/numerical checks. A3/large-type preferences already live in this skill, so the user need not repeat every styling parameter.

## Research map

“使用这个目录中的研究区边界、DEM 和采样点，参考我提供的研究区图，做定位图＋地形主图。A3 横版，主要文字 22 pt、标题 24–26 pt，字号差异小；地图框贴近研究区，图内和图间空白尽量少，标注不遮挡采样点。在 Pro 中逐步展示，使用悬浮进度窗。输出可编辑 APRX、PAGX、300 dpi PDF 和预览，检查后保存并保持 Pro 页面打开。原始数据保留。”

Specify which layers/points actually matter and whether names should be Chinese or English. Add a reference map or exact study boundary when style/extent is important. Font size must be assessed at final publication size, especially if the journal later reduces A3 artwork.

## Raster preprocessing

“检查这个目录中的两幅 DEM，分别按这个研究区多边形裁剪，再按统一网格拼接。保留原始像元分辨率、数值类型和 NoData，重叠区使用 FIRST，输出到新目录。先检查实际坐标系和网格；如果缺少经过核实的基准转换，说明问题并完成不依赖它的测试。给出范围、行列数、接缝和像元数值检查及对比图，不修改原文件。”

Use NEAREST for class codes and choose a suitable continuous-data method for DEM. State whether inputs represent adjacent spatial tiles, overlapping observations, different dates or different variables: those cases require different scientific operations. A mosaic is not automatically appropriate for two files with similar names.
