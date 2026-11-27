# Research-area maps

Latest size preference: the user found the 60-pt ArcGIS North Arrow 17 marker too small on the Shaanxi A3 three-panel layout. Use a 90-pt CIM marker (1.5 times the earlier size) for that layout and inspect its clearance from graticule labels; change the actual marker size rather than relying only on the surround frame width.

The second Shaanxi recording independently verified three 90-pt arrows and correct saved renderers, but an extra in-Pro `exportToPAGX` stalled after PNG export. The saved APRX and reviewed PNG were recovered successfully. Do not include optional PAGX export in the live recording's completion path; use the editable APRX, and export a template separately only when requested. The live worker now gates this behind `export_layout_template` (default false). Evidence is in `Automatic_Shaanxi_Recording_02`.

Shaanxi three-panel acceptance (2026-10-15) produced an editable APRX/PAGX, a reviewed preview and a verification report. Set `RasterClassifyColorizer.classificationMethod` before assigning bounds, colors and labels: setting it last reset all three. For CIM graphic fills/strokes, assign a `CIMRGBColor` object; a plain RGB dictionary was silently omitted on serialization and left the legend swatches invisible. Large manual vector legends generated from the same class configuration avoided automatic legend clipping; keep them synchronized when changing classes. Correct Tongchuan (铜川), not the reference image's Tongren.

In this run the display rasters were already valid and had statistics, but redundant in-Pro `CalculateStatistics` stalled. Reuse verified display outputs rather than repeating it; set parallel processing to zero for this machine. Saved-project renderer, layout and validation phases need separate processes to release retained ArcPy APRX locks. After a cold Pro launch, startup view restoration overrode the first SDK layout activation; wait for startup to settle and verify the visible layout before reporting completion.

`assets/shanxi-study-map.json` names source boundary/city/province layers, label field, DEM, categorical land cover, national/maritime sources, reference APRX, layout name, projection WKID, display cell size, font and DPI. Preserve UTF-8 Chinese paths.

Call `pro_build_study_map` with this configuration and a new output folder. It writes an APRX, GDB, hillshade, PAGX, PDF, PNG and validation/log files. Read the report's `project` field rather than assuming a filename. Construction uses the installed Pro interpreter. A separate finalizer reopens the saved APRX and verifies registered layouts: exporting an unregistered in-memory layout is not sufficient.

The author's editable tutorial projects (Fenwei, Shanxi/Shaanxi/Guizhou/Pearl River examples) establish useful conventions: national locator plus regional panels, live graticule labels, linked kilometer scale bars, restrained boundary strokes, Times New Roman English labels, white halos, sequential elevation colors, categorical cover colors and aligned panels. This is extraction of templates/styles, not model-weight training. Sources remain read only; not every supplied package has been reconstructed.

The Shanxi default is **A3 landscape, 420 × 297 mm**, with 22 pt graticule/legend/city/scale labels, 24 pt legend/panel titles, a 26 pt page title and 20 pt source credits. The user prefers large type and compact layouts. `paper` and `font_sizes` in the JSON configure this profile. Disable automatic legend font shrinking and automatic addition of unrelated layers. Check actual exported PDF sizes, not only CIM metadata. Fit columns while preserving type size. Graticule edge affinity keeps latitude labels on vertical edges and longitude labels on horizontal edges. Fit regional panels to projected study-boundary vertices: projecting a geographic bounding box introduced excessive blank space.

The former 320 × 180 mm figures and 220 × 180 mm two-panel helper are legacy examples. Do not apply that helper to an A3 layout without adapting the geometry and rechecking type sizes. Save the project after deriving any variant.

Geographic and visual checks:

- Inspect shape type: “国界线” in the supplied data is polygon data. Use transparent fill and an outline, with the highlighted region above it.
- A CRS named `unknown` can have valid projected Albers WKT. The supplied CLCD is WGS84 Albers, central meridian 105°, standard parallels 25°/47°. Do not redefine it merely because the name is unknown.
- The test output uses Asia Lambert Conformal Conic, WKID 102012. Choose an appropriate CRS/transformation for other regions. Fixed China locator extents are recipe-specific.
- DEM display resampling is bilinear; categorical cover uses nearest-neighbor. Test 300 m layers are for display, not replacements for original 30 m scientific analysis.
- CLCD codes: 1 cropland, 2 forest, 3 shrub, 4 grassland, 5 water, 6 snow/ice, 7 barren, 8 impervious, 9 wetland. Show actual classes and verify the codebook for another dataset.
- This hillshade recipe needs a local 3D license. Isolate raster processing in a short child process; validate dimensions/min/max and process errors.
- Check fonts, label collisions, physical sizes and graticule corner crowding at final publication size. Keep scale bars linked to the right frame and real distance units. Legends must not overflow.
- Save and independently reopen the APRX. Keep user inputs unchanged; use a working GDB and retain source dependencies for live layers.
- Use `project_resources.ensure_resources` to assign real local home/GDB/ATBX defaults. Snapshot-relative missing defaults triggered Pro's repair dialog. The finalizer rejects Map/Layout index entries whose CIM type disagrees: the earlier delete-all/create sequence left a map URI pointing to a layout. The clean-base recipe retains a map while allocating new items.

Deliver the APRX and its dependencies as well as the exported image.
