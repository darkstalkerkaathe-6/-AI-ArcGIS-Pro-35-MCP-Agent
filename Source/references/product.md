# Product notes

Agents plan and the plugin executes (`scripts/agent_call.py`); there is no built-in model connection. The window behind Add-In > 连接状态 shows the connected AIs, task progress and the log.

This preview uses a source-indexed template library, not trained model weights. Seven teaching series and 95 resources are catalogued. Six original package layouts have been extracted as CIM, including inset frames. Only the Shaanxi triple panel has completed full-map live acceptance; other families need a complete rendered example before being marked verified.

Native camera acceptance exposed zero extents when merely copying CIM camera fields. Fixed by setting MapFrame.SetCamera(Envelope) after creation/update. `layout_inspect` returns actual SDK extents; tests require correct binding, center and coverage with floating-point tolerance. The GUI child process clears inherited PYTHONHOME/PYTHONPATH to avoid Pro's embedded runtime contaminating the companion interpreter.





The catalogue separates teaching root from resource_root. The resource pack root is `LibraryRoot` in `%LOCALAPPDATA%\AutomaticArcGISPro\settings.json` (the installer sets it to the delivered `resources` folder); resource paths are relative to this folder. Reindex with `scripts/index_library.py TEACHING_ROOT OUTPUT --resource-root RESOURCE_ROOT`. Provincial DEM and multi-year land-cover files are now supplied: current index has 70 entries including 35 DEM and 5 land-cover rasters. Read-only ArcPy metadata checks passed for 52 datasets. Coverage must still be verified for each requested region. Follow `standard-resource-workflow.md`, default Asia Lambert Conformal Conic (102012), and preserve original resources.

The delivered add-in is built for Pro 3.6; `scripts/build.ps1` rebuilds it for the installed Pro 3.x (see SKILL.md, "ArcGIS Pro below 3.6"). Keep the installed add-in backup for rollback.

