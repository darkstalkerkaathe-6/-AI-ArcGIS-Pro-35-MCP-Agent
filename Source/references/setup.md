# Local setup and evidence

Skill folder: the `automatic-arcgis-pro` folder of the delivery package (or its copy in the agent's skills folder).
MCP Python: any Python 3 with `mcp<2` and Windows `pywin32` installed (a separate environment; Pro's own Python is not changed).
Server entry point: `scripts/server.py`.

Build with `scripts/build.ps1` (no arguments: it reads the installed Pro 3.x from the registry; `-ProDir <installed Pro directory>` overrides). It declares that Pro's version and targets its .NET runtime before packaging. Artifact: `artifacts/ProLiveBridge-3.6.esriAddinX`. Install through Pro's add-in installer or copy to the current user's real Documents/ArcGIS/AddIns/ArcGISPro directory; restart Pro to load. Honor existing Pro add-in security settings rather than lowering them automatically.

The native module starts a current-user-only named pipe. A descriptor under `%LOCALAPPDATA%\ProLiveBridge\sessions\<pid>.json` advertises it; stale dead-process entries are ignored. Set `PRO_LIVE_PID` if multiple Pro sessions are open. Logs: `%LOCALAPPDATA%\ProLiveBridge\bridge.log`. The ribbon's Pro Live Bridge status button can restart a stopped server.

Codex registration:

```powershell
codex mcp add arcgis_pro_live -- '<MCP Python>' '<skill folder>\scripts\server.py'
```

Other local MCP clients use the same command and arguments. If a client has already loaded its tools, restart/reload that client session as needed. The server can initialize even when Pro is closed; `pro_status` then reports that no Pro bridge is available.

Version 0.3.3 exposes 27 MCP tools through the current frontend: native floating task progress with English execution traces, native off-page service credits, map open/extent navigation, visible raster demo, session/status, visibility/color/zoom/redraw, finite Python, project open/save/save-and-close, layout open/inventory, layer add, labels, export, GP tools, research-map generation, transactional attributes, raster inspection/clipping/mosaicking/template alignment. The draggable light blue window has the fixed title `Automatic ArcGISPro`, dynamic per-task content, 15-DIP log text and a 200-DIP log region. `Install/Runner/ProLiveRunner.pyt` runs finite authorized ArcPy jobs through Pro's GP framework. It has full local Python access; this trusted local bridge is not a sandbox. Separate map construction discovers installed Pro Python through the registry or `PRO_LIVE_ARCPY_PYTHON`.

Build evidence is written to `artifacts/build-report.json`. The bridge was validated on Pro 3.6.0.59527; other machines and versions need their own check. Compilation and tool discovery do not prove live loading/rendering.

The descriptor is published once per native server start to avoid replacement races. Windows readers still use `FILE_SHARE_DELETE`. Retry an absent/busy pipe only before sending; do not replay uncertain mutations. Child ArcPy processes use `stdin=DEVNULL` and `CREATE_NO_WINDOW` to avoid inheriting JSON-RPC stdin.

The skill display name is Automatic ArcGIS Pro; invoke `$automatic-arcgis-pro`. The installed skill junction uses `automatic-arcgis-pro`; the backend workspace and MCP configuration ID `arcgis_pro_live` remain unchanged for compatibility. Raster jobs do not require an open Pro session, but do require the installed licensed interpreter. See `references/rasters.md` and the root raster acceptance report.
