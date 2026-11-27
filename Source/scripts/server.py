"""Portable MCP frontend for the local native ArcGIS Pro bridge."""
import asyncio
import json
import os
import uuid
import subprocess
from pathlib import Path
from mcp.server.fastmcp import FastMCP
from transport import request, discover, process_alive

mcp = FastMCP('Automatic ArcGIS Pro', instructions=(
    'Operate the CURRENT ArcGIS Pro session through its native SDK. '
    'For live application operations call pro_status first and select layers by URI, since names can be duplicated. '
    'Raster tools default to finite in-Pro execution with floating progress, visible outputs and save without closing. Offline execution requires an explicit request. Inspect metadata first. '
    'These tools do not require a Python-window listener. Save only within the authorized task; dataset edits persist separately from project saves. '
    'A state response verifies the API result; inspect the visible map for drawing changes. '
    'Do not retry a timed-out mutation until its current state has been inspected. '
    'Only Pro 3.6 has been used for the initial build; other versions require matching builds and validation.'
))


async def invoke(op, **fields):
    result = await asyncio.to_thread(request, op, **fields)
    return json.dumps(result, ensure_ascii=False)


async def raster_job(operation,arguments,execution='live',map_uri=''):
    if execution=='live':
        from live_raster_tool import run_live_tool
        return json.dumps(await run_live_tool(operation,arguments,map_uri),ensure_ascii=False)
    if execution!='offline':raise ValueError('execution must be live or explicitly requested offline.')
    from environment import find_pro_python
    folder=Path(os.environ['LOCALAPPDATA'])/'ProLiveBridge/raster-jobs'/uuid.uuid4().hex
    folder.mkdir(parents=True,exist_ok=False)
    job=folder/'job.json';result=folder/'result.json'
    job.write_text(json.dumps({'operation':operation,'arguments':arguments,'result_path':str(result)},ensure_ascii=False),encoding='utf-8')
    process=await asyncio.create_subprocess_exec(find_pro_python(),'-u',str(Path(__file__).with_name('raster_worker.py')),str(job),
        stdin=asyncio.subprocess.DEVNULL,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    try:stdout,stderr=await asyncio.wait_for(process.communicate(),timeout=600)
    except BaseException:
        if process.returncode is None:process.terminate();await process.wait()
        raise
    (folder/'process.log').write_text(stdout.decode('utf-8',errors='replace')+'\n'+stderr.decode('utf-8',errors='replace'),encoding='utf-8')
    payload=json.loads(result.read_text(encoding='utf-8')) if result.exists() else None
    if process.returncode or not payload or not payload.get('ok'):
        raise RuntimeError((payload or {}).get('error','Raster worker failed/crashed')+'; diagnostics: '+str(folder))
    return json.dumps({'result':payload['value'],'diagnostics':str(folder)},ensure_ascii=False)


@mcp.tool()
async def pro_raster_info(paths: list[str], execution: str = 'live') -> str:
    """Read raster CRS, cell size, origin/extent, pixel type, NoData and bands. For two rasters also discover installed datum transformations. Default live mode keeps Pro open; explicitly requested offline mode also works with Pro closed."""
    return await raster_job('inspect',{'paths':paths},execution)


@mcp.tool()
async def pro_clip_raster(input_path: str, output_path: str, extent: list[float] | None = None, mask_path: str = '', execution: str = 'live', map_uri: str = '') -> str:
    """Clip to an input-CRS bbox and/or polygon geometry. Preserve native grid/type/NoData, refuse overwrite; a mask requires matching CRS. Default live mode keeps Pro open; explicitly requested offline mode also works with Pro closed."""
    return await raster_job('clip',{'input_path':input_path,'output_path':output_path,'extent':extent,'mask_path':mask_path},execution,map_uri)


@mcp.tool()
async def pro_mosaic_rasters(input_paths: list[str], output_path: str, method: str = 'FIRST', execution: str = 'live', map_uri: str = '') -> str:
    """Mosaic aligned rasters with matching CRS/cell size/pixel type/bands/NoData. Preserve signed/float pixel types explicitly and reject shifted grids or implicit datum conversions."""
    return await raster_job('mosaic',{'input_paths':input_paths,'output_path':output_path,'method':method},execution,map_uri)


@mcp.tool()
async def pro_align_raster(input_path: str, template_path: str, output_path: str, resampling: str = 'NEAREST', transformation: str = '', execution: str = 'live', map_uri: str = '') -> str:
    """Reproject/resample to a template grid/extent. Use BILINEAR for continuous DEM, NEAREST for classes. Different datums require an explicit installed transformation; never relabel CRS to force a match."""
    return await raster_job('align',{'input_path':input_path,'template_path':template_path,'output_path':output_path,'resampling':resampling,'transformation':transformation},execution,map_uri)


@mcp.tool()
async def pro_task_progress(action: str = 'status', task_id: str = '', title: str = '', steps: list[str] | None = None,
                            step_index: int = 0, state: str = 'running', message: str = '') -> str:
    """Show/control the native floating task window. begin/update/finish/cancel/show/status; log appends a real execution event. Keep Chinese steps separate from actual English SDK/ArcPy traces. Use a unique task ID and honor paused/stop_requested between steps. Closing the window hides it but does not cancel work."""
    return await invoke('progress',action=action,task_id=task_id,title=title,steps=steps or [],step_index=step_index,state=state,message=message)


@mcp.tool()
async def pro_service_layer_credits(layout_name: str) -> str:
    """Insert or inspect off-page dynamic service-layer credits through the native SDK without a Python GP job. Saves/exports are separate."""
    return await invoke('service_credits',layout_name=layout_name)


@mcp.tool()
async def pro_open_map(map_uri: str) -> str:
    """Open a map view by exact URI so processing and layer updates are visible."""
    return await invoke('open_map',map_uri=map_uri,timeout_seconds=60)


@mcp.tool()
async def pro_zoom_to_extent(extent: list[float]) -> str:
    """Navigate the active map to xmin,ymin,xmax,ymax in that map's CRS."""
    return await invoke('zoom_extent',extent=extent)


@mcp.tool()
async def pro_demo_raster_workflow(spec_path: str, output_folder: str) -> str:
    """Run a seven-stage visible in-Pro DEM demo: sources, two native-grid clips, mosaic, polygon clip, 2x bilinear alignment, numerical check/save. Show floating progress, honor between-step pause/stop, preserve all layers and leave Pro open. The demo reconstructs two windows from one source for exact pixel validation."""
    from live_workflow import run_live_rasters
    return json.dumps(await run_live_rasters(spec_path,output_folder),ensure_ascii=False)


@mcp.tool()
async def pro_sessions() -> str:
    """List running native bridge sessions; does not modify projects."""
    return json.dumps(await asyncio.to_thread(discover), ensure_ascii=False)


@mcp.tool()
async def pro_status() -> str:
    """Inspect CURRENT project, map, scale, layer URIs, visibility and simple symbol colors."""
    return await invoke('status')


@mcp.tool()
async def pro_set_visibility(layer_uri: str, visible: bool) -> str:
    """Change one active-map layer's visibility using the URI returned by pro_status."""
    return await invoke('visibility', layer_uri=layer_uri, visible=visible)


@mcp.tool()
async def pro_set_color(layer_uri: str, red: float, green: float, blue: float, alpha: float = 100) -> str:
    """Set a simple feature symbol color: RGB 0..255, opacity 0..100. Reject classified renderers."""
    if not all(0 <= v <= 255 for v in (red, green, blue)) or not 0 <= alpha <= 100:
        raise ValueError('RGB must be 0..255, alpha 0..100.')
    return await invoke('color', layer_uri=layer_uri, rgba=[red, green, blue, alpha])


@mcp.tool()
async def pro_zoom_to_layer(layer_uri: str) -> str:
    """Navigate the current map view to a layer extent; await native navigation completion."""
    return await invoke('zoom', layer_uri=layer_uri)


@mcp.tool()
async def pro_redraw() -> str:
    """Request a full redraw of the active map view without a Python polling loop."""
    return await invoke('redraw')


@mcp.tool()
async def pro_execute_python(code: str, timeout_seconds: float = 180) -> str:
    """Execute one finite ArcPy operation INSIDE Pro via a GP runner. Fresh namespace per call; no polling listener. Supports map/layout/label/data workflows with full local Python access. Inspect state before retrying a timed-out change."""
    if not 1 <= timeout_seconds <= 600:
        raise ValueError('timeout_seconds must be 1..600.')
    return await invoke('python', code=code, timeout_seconds=timeout_seconds)


@mcp.tool()
async def pro_open_layout(name: str) -> str:
    """Open exactly one registered layout in the live application."""
    return await invoke('open_layout',name=name,timeout_seconds=120)


@mcp.tool()
async def pro_create_layout(name: str, width_mm: float = 420, height_mm: float = 297) -> str:
    """Create a new empty layout using the native SDK, safe with a layout view active. Open it with pro_open_layout."""
    return await invoke('layout_create',name=name,width_mm=width_mm,height_mm=height_mm)


@mcp.tool()
async def pro_add_layout_element(layout_name: str, definition_path: str, map_uri: str = '', update: bool = False, extent: list[float] | None = None) -> str:
    """Create one editable layout element from local CIM JSON using the native SDK. Optional map_uri binds a map frame. update=True replaces an existing element definition. Redraw and visibly inspect each change."""
    fields={'layout_name':layout_name,'definition_path':definition_path,'update':update}
    if map_uri:fields['map_uri']=map_uri
    if extent is not None:fields['extent']=extent
    return await invoke('layout_element',**fields)


@mcp.tool()
async def pro_inspect_layout(layout_name: str) -> str:
    """Inspect live layout elements without entering the GP Python runner."""
    return await invoke('layout_inspect',layout_name=layout_name)


@mcp.tool()
async def pro_draw_state() -> str:
    """Read native draw-start/draw-complete counters, timestamps, pane caption and readiness. Combine with a visible hold/screenshot; readiness alone is not proof of completed rendering."""
    return await invoke('draw_state')


@mcp.tool()
async def pro_open_project(path: str, save_current: bool = True) -> str:
    """Open an existing local .aprx. Preserve/save the current project first; Pro may prompt about unsaved changes."""
    if save_current:
        saved=await asyncio.to_thread(request,'save_project',timeout_seconds=60)
        if saved.get('saved') is not True: raise RuntimeError('Current project was not saved; no switch attempted.')
    return await invoke('open_project', path=path, timeout_seconds=120)


@mcp.tool()
async def pro_save_project() -> str:
    """Save the CURRENT project when saving is authorized by the active task."""
    return await invoke('save_project', timeout_seconds=60)


@mcp.tool()
async def pro_save_and_close() -> str:
    """When closing Pro is requested, confirm project save and a readable on-disk APRX before normal WM_CLOSE. Never force-kill Pro; report dialogs/timeouts for inspection."""
    import zipfile
    import win32gui
    import win32process
    import win32con
    state=await asyncio.to_thread(request,'status',timeout_seconds=30)
    saved=await asyncio.to_thread(request,'save_project',timeout_seconds=60)
    if saved.get('saved') is not True: raise RuntimeError('Save failed; Pro was left open.')
    confirmed=await asyncio.to_thread(request,'status',timeout_seconds=30)
    if confirmed['project']!=state['project'] or confirmed['pid']!=state['pid']:
        raise RuntimeError('The current project changed while saving; Pro was left open for inspection.')
    project=Path(state['project'])
    with zipfile.ZipFile(project) as archive:
        if archive.testzip(): raise RuntimeError('Saved APRX failed its archive check; Pro was left open.')
    windows=[]
    def visit(hwnd,_):
        if win32process.GetWindowThreadProcessId(hwnd)[1]==state['pid'] and win32gui.IsWindowVisible(hwnd):
            title=win32gui.GetWindowText(hwnd)
            if win32gui.GetClassName(hwnd).startswith('HwndWrapper') and title and title not in ('ActiproWindowChromeShadow','ArcGISNotifications'):
                windows.append(hwnd)
    win32gui.EnumWindows(visit,None)
    if not windows: raise RuntimeError('No Pro project window found; saved but not closed.')
    hwnd=max(windows,key=lambda h:(win32gui.GetWindowRect(h)[2]-win32gui.GetWindowRect(h)[0])*(win32gui.GetWindowRect(h)[3]-win32gui.GetWindowRect(h)[1]))
    win32gui.PostMessage(hwnd,win32con.WM_CLOSE,0,0)
    for _ in range(120):
        if not process_alive(state['pid']):
            return json.dumps({'saved':True,'closed':True,'project':str(project),'bytes':project.stat().st_size})
        await asyncio.sleep(0.5)
    return json.dumps({'saved':True,'closed':False,'project':str(project),'reason':'Normal close is pending; inspect dialogs. Process was left intact.'})


def _select_map(map_uri: str) -> str:
    return ("p = arcpy.mp.ArcGISProject('CURRENT')\n"
            "matches = [m for m in p.listMaps() if m.URI == " + repr(map_uri) + "] if " + repr(bool(map_uri)) + " else [p.activeMap]\n"
            "if len(matches) != 1 or matches[0] is None: raise ValueError('Specify an exact map URI or activate a map view.')\n"
            "m = matches[0]\n")


@mcp.tool()
async def pro_list_maps_layouts() -> str:
    """Inventory maps, layer URIs, layouts, frames and editable text in CURRENT project."""
    return await invoke('inventory')


@mcp.tool()
async def pro_add_layer(data_path: str, map_uri: str = '', name: str = '') -> str:
    """Add a dataset to a selected map, reusing an existing matching data source to avoid duplicates."""
    code = _select_map(map_uri) + """import os
source = DATA_PATH
existing = [l for l in m.listLayers() if l.supports('DATASOURCE') and os.path.normcase(l.dataSource) == os.path.normcase(source)]
layer = existing[0] if len(existing) == 1 else None
if len(existing) > 1: raise ValueError('Multiple layers already reference this source; choose a URI instead of adding again.')
if layer is None: layer = m.addDataFromPath(source)
if LAYER_NAME: layer.name = LAYER_NAME
{'name':layer.name,'uri':layer.URI,'reused':bool(existing)}
""".replace('DATA_PATH', repr(data_path)).replace('LAYER_NAME', repr(name))
    return await invoke('python', code=code, timeout_seconds=120)


@mcp.tool()
async def pro_set_labels(layer_uri: str, expression: str, engine: str = 'ARCADE', enabled: bool = True,
                         font_size: float = 9, font_family: str = 'Times New Roman', map_uri: str = '') -> str:
    """Configure a feature layer's first label class and font using an explicit expression language."""
    if engine.upper() not in ('ARCADE','PYTHON','VBSCRIPT','JSCRIPT') or not 1 <= font_size <= 100:
        raise ValueError('Unsupported label engine or font size.')
    code = _select_map(map_uri) + f"""layers = [l for l in m.listLayers() if getattr(l,'URI',None) == {layer_uri!r}]
if len(layers) != 1: raise ValueError('Layer URI not found.')
layer = layers[0]
if not layer.supports('SHOWLABELS'): raise ValueError('Layer does not support labels.')
classes = layer.listLabelClasses()
c = classes[0] if classes else layer.createLabelClass('Study labels', {expression!r}, labelclass_language={engine.upper()!r})
cim = c.getDefinition('V3')
cim.expression = {expression!r}
cim.expressionEngine = {{'ARCADE':'Arcade','PYTHON':'Python','VBSCRIPT':'VBScript','JSCRIPT':'JScript'}}[{engine.upper()!r}]
cim.textSymbol.symbol.height = {font_size!r}
cim.textSymbol.symbol.fontFamilyName = {font_family!r}
c.setDefinition(cim)
c.visible = {enabled!r}
layer.showLabels = {enabled!r}
{{'layer_uri':layer.URI,'enabled':layer.showLabels,'expression':c.expression}}
"""
    return await invoke('python', code=code, timeout_seconds=120)


@mcp.tool()
async def pro_export_layout(layout_name: str, output_path: str, dpi: int = 300, overwrite: bool = False) -> str:
    """Export one exact layout to PDF/PNG/JPG at 72..1200 dpi. Refuse an existing file unless overwrite is explicit."""
    if not 72 <= dpi <= 1200:
        raise ValueError('DPI must be 72..1200.')
    code = f"""import os
p = arcpy.mp.ArcGISProject('CURRENT')
layouts = [l for l in p.listLayouts() if l.name == {layout_name!r}]
if len(layouts) != 1: raise ValueError('Layout name must match exactly one layout.')
path = {output_path!r}
if os.path.exists(path) and not {overwrite!r}: raise FileExistsError(path)
extension = os.path.splitext(path)[1].lower()
if extension not in ('.pdf','.png','.jpg','.jpeg'): raise ValueError('Use PDF, PNG or JPG.')
os.makedirs(os.path.dirname(os.path.abspath(path)),exist_ok=True)
layout = layouts[0]
if extension == '.pdf': layout.exportToPDF(path,resolution={dpi},embed_fonts=True)
elif extension == '.png': layout.exportToPNG(path,resolution={dpi})
else: layout.exportToJPEG(path,resolution={dpi},jpeg_quality=95)
{{'output':path,'bytes':os.path.getsize(path),'dpi':{dpi},'layout':layout.name}}
"""
    return await invoke('python', code=code, timeout_seconds=300)


@mcp.tool()
async def pro_gp_tool(tool: str, parameters: dict | None = None, timeout_seconds: float = 180) -> str:
    """Inspect or execute an installed ArcPy GP tool by module.name. Omit parameters for usage; use actual installed parameter names."""
    pieces = tool.split('.')
    if len(pieces) != 2 or not all(p.isidentifier() and not p.startswith('_') for p in pieces):
        raise ValueError('Use module.Tool, such as analysis.Buffer.')
    module, name = pieces
    code = f"""func = getattr(getattr(arcpy,{module!r}),{name!r})
if not callable(func): raise ValueError('Not a GP callable.')
"""
    if parameters is None:
        code += f"{{'tool':{tool!r},'usage':arcpy.Usage({(name+'_'+module)!r}),'documentation':func.__doc__}}\n"
    else:
        code += f"result = func(**{parameters!r})\n{{'tool':{tool!r},'outputs':[str(result.getOutput(i)) for i in range(result.outputCount)],'messages':arcpy.GetMessages()}}\n"
    return await invoke('python', code=code, timeout_seconds=timeout_seconds)


@mcp.tool()
async def pro_build_study_map(config_path: str, output_folder: str, base_project: str = '') -> str:
    """Build an editable study map into a new folder. A recipe with clean_project=true uses the installed verified blank base and persistent local defaults, without launching Pro. Otherwise an omitted base_project snapshots CURRENT. The A3 recipe preserves large fonts and checks saved item types, defaults and legend overflow."""
    from environment import find_pro_python
    config=Path(config_path).resolve()
    output=Path(output_folder).resolve()
    if not config.is_file(): raise FileNotFoundError(str(config))
    if output.exists(): raise FileExistsError('Choose a new output directory: '+str(output))
    snapshot=None
    recipe=json.loads(config.read_text(encoding='utf-8-sig'))
    if recipe.get('clean_project',False):
        base_project=str(Path(find_pro_python()).parents[4]/'Resources/ArcToolBox/Services/routingservices/data/Blank.aprx')
        if not Path(base_project).is_file():
            raise FileNotFoundError('This installation needs a verified clean base_project; the bundled blank project was not found.')
    if not base_project:
        snapshots=Path(os.environ['LOCALAPPDATA'])/'ProLiveBridge/snapshots'
        snapshots.mkdir(parents=True,exist_ok=True)
        snapshot=snapshots/(uuid.uuid4().hex+'.aprx')
        await invoke('python',code=f"arcpy.mp.ArcGISProject('CURRENT').saveACopy({str(snapshot)!r})",timeout_seconds=120)
        base_project=str(snapshot)
    command=[find_pro_python(),'-u',str(Path(__file__).with_name('build_study_map.py')),
             '--config',str(config),'--base-project',str(Path(base_project).resolve()),'--output',str(output)]
    process=None
    try:
        process=await asyncio.create_subprocess_exec(*command,stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
        stdout,stderr=await asyncio.wait_for(process.communicate(),timeout=600)
        if output.exists():
            (output/'process.log').write_text(stdout.decode('utf-8',errors='replace')+'\n'+stderr.decode('utf-8',errors='replace'),encoding='utf-8')
        if process.returncode: raise RuntimeError('Map build failed. Inspect '+str(output/'process.log'))
        report=json.loads((output/'build-report.json').read_text(encoding='utf-8'))
        process=await asyncio.create_subprocess_exec(find_pro_python(),'-u',str(Path(__file__).with_name('finalize_study_map.py')),
            report['project'],'--config',str(config),stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
        stdout,stderr=await asyncio.wait_for(process.communicate(),timeout=240)
        (output/'finalize.log').write_text(stdout.decode('utf-8',errors='replace')+'\n'+stderr.decode('utf-8',errors='replace'),encoding='utf-8')
        if process.returncode: raise RuntimeError('Saved project validation failed; inspect '+str(output/'finalize.log'))
        report=json.loads((output/'build-report.json').read_text(encoding='utf-8'))
        return json.dumps(report,ensure_ascii=False)
    except BaseException:
        if process is not None and process.returncode is None:
            process.terminate(); await process.wait()
        raise
    finally:
        if snapshot and snapshot.exists(): snapshot.unlink()


@mcp.tool()
async def pro_update_attributes(layer_uri: str, updates: dict, where_clause: str = '', max_features: int = 1000) -> str:
    """Edit authorized attributes of a file-GDB feature layer in a transaction. Preflight row count, reject required/geometry fields, and preserve old values in a local JSON backup. Dataset changes persist independently of project saves."""
    if not updates or not 1 <= max_features <= 100000:
        raise ValueError('Provide field updates and max_features 1..100000.')
    backup=Path(os.environ['LOCALAPPDATA'])/'ProLiveBridge/edit-backups'/(uuid.uuid4().hex+'.json')
    code=f"""import os, json
p=arcpy.mp.ArcGISProject('CURRENT')
layers=[l for m in p.listMaps() for l in m.listLayers() if getattr(l,'URI',None)=={layer_uri!r}]
if len(layers)!=1: raise ValueError('Feature layer URI must be unique.')
layer=layers[0]
path=arcpy.Describe(layer).catalogPath
workspace=path
while workspace and not workspace.lower().endswith('.gdb'):
    parent=os.path.dirname(workspace)
    if parent==workspace: break
    workspace=parent
if not workspace.lower().endswith('.gdb'): raise ValueError('Transactional attribute editing currently requires a file geodatabase. Copy shapefile inputs into a working GDB first.')
fields={{f.name:f for f in arcpy.ListFields(path)}}
updates={updates!r}
for field in updates:
    if field not in fields or fields[field].required or fields[field].type in ('OID','Geometry','Blob','Raster'): raise ValueError('Field is missing or not editable: '+field)
names=list(updates)
with arcpy.da.SearchCursor(path,['OID@']+names,{where_clause!r}) as cursor:
    old=[]
    for row in cursor:
        old.append(list(row))
        if len(old)>{max_features}: raise ValueError('Edit would exceed max_features; narrow the filter before retrying.')
backup={str(backup)!r}
os.makedirs(os.path.dirname(backup),exist_ok=True)
with open(backup,'w',encoding='utf-8') as stream: json.dump({{'dataset':path,'fields':['OID@']+names,'rows':old}},stream,ensure_ascii=True,default=str)
changed=0
with arcpy.da.Editor(workspace):
    with arcpy.da.UpdateCursor(path,names,{where_clause!r}) as cursor:
        for row in cursor:
            cursor.updateRow([updates[n] for n in names]); changed+=1
{{'updated_features':changed,'backup':backup,'dataset':path}}
"""
    return await invoke('python',code=code,timeout_seconds=180)


async def vector_workflow(operation, args):
    from environment import find_pro_python
    proc = await asyncio.create_subprocess_exec(
        find_pro_python(), str(Path(__file__).with_name("agent_call.py")), "local", operation,
        "--args-json", "-", stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    stdout, stderr = await proc.communicate(json.dumps(args, ensure_ascii=False).encode("utf-8"))
    lines = stdout.decode("utf-8", errors="replace").strip().splitlines()
    if not lines:
        raise RuntimeError(stderr.decode("utf-8", errors="replace")[-2000:])
    result = json.loads(lines[-1])
    if proc.returncode:
        raise RuntimeError(result.get("error", "ArcGIS workflow failed"))
    return result


@mcp.tool()
async def pro_batch_ingest(input_root: str, output_folder: str, rules: dict | None = None,
                           defaults: dict | None = None, dry_run: bool = False) -> dict:
    """Inspect vector deliveries and import passing feature classes to a new file GDB (qc_report.csv lists every dataset).
    Rules keyed by relative POSIX dataset path, and `defaults` applied to every dataset, support id_field, field_types,
    rename, expected_wkid, required_fields, not_null and check_geometry. dry_run=true checks without importing.
    Report rejected datasets even when the status is partial."""
    return await vector_workflow("batch_ingest", dict(input_root=input_root, output_folder=output_folder, rules=rules or {},
                                                      defaults=defaults or {}, dry_run=dry_run))


@mcp.tool()
async def pro_zonal_measure(zones: str, features: str, output_folder: str, group_field: str = "",
                            zone_id_field: str = "") -> dict:
    """Measure intersecting lines (geodesic km, density km/km2) or polygons (geodesic hectares, coverage %) per zone and
    optional category; zone_id_field labels zones. Reports zones_overlap/overlap_hectares: overlapping zones count shared
    parts in each zone. Use absolute paths and a new output folder."""
    return await vector_workflow("zonal_measure", dict(zones=zones, features=features, output_folder=output_folder,
                                                       group_field=group_field, zone_id_field=zone_id_field))


@mcp.tool()
async def pro_coverage_analysis(source: str, facilities: str, output_folder: str, distance_m: float | None = None,
                                facility_id_field: str = "", group_field: str = "", r_report: bool = False) -> dict:
    """Point facilities within geodesic buffers (distance_m around points/lines/polygons) or existing polygons, from local
    files without the Pro window. unique_facilities is deduplicated; range_facility_pairs counts each range match.
    r_report=true adds R/ggplot2 charts. output_folder must be a new absolute folder whose parent exists."""
    args = dict(source=source, facilities=facilities, output_folder=output_folder, r_report=r_report)
    args.update({k: v for k, v in dict(distance_m=distance_m, facility_id_field=facility_id_field,
                                       group_field=group_field).items() if v not in (None, "")})
    return await vector_workflow("coverage_analysis", args)


@mcp.tool()
async def pro_population_estimate(population: str, output_folder: str, ranges: str = "", source: str = "",
                                  distance_m: float | None = None, population_field: str = "",
                                  range_id_field: str = "") -> dict:
    """Population inside impact ranges. Ranges: existing polygons (`ranges`) or `source` + distance_m geodesic buffer.
    Population: polygon units with numeric population_field (geodesic area-weighted) or a persons-per-cell raster
    (cell-centre sum, Spatial Analyst). Returns per-range population, covered_population of the union (deduplicated)
    and overlap_double_count. Never invent a population source."""
    args = dict(population=population, output_folder=output_folder)
    args.update({k: v for k, v in dict(ranges=ranges, source=source, distance_m=distance_m, population_field=population_field,
                                       range_id_field=range_id_field).items() if v not in (None, "")})
    return await vector_workflow("population_estimate", args)

if __name__ == '__main__':
    mcp.run()

