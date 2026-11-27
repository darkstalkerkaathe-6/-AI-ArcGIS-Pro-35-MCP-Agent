"""Runs the operations an agent plans (agent_call.py) against the running ArcGIS Pro: visible steps, checkpoints, saving."""
import datetime,json,os,re,sys,time,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OPS={'status','inventory','draw_state','python','open_map','zoom_extent','zoom','redraw','visibility','color','save_project','layout_create','layout_element','layout_inspect','open_layout','service_credits','template_inspect','template_prepare'}
OPS.add('dataset_inspect')
OPS.add('coverage_analysis')
OPS.update({'builtin_plan','builtin_process','builtin_run','builtin_layout','builtin_figure','add_layer'})
READ_ONLY={'status','inventory','draw_state','layout_inspect','dataset_inspect','builtin_plan'}
SCHEMA={'type':'object','additionalProperties':False,'required':['reply','calls'],'properties':{'reply':{'type':'string'},'calls':{'type':'array','maxItems':5,'items':{'type':'object','additionalProperties':False,'required':['op','args_json'],'properties':{'op':{'type':'string','enum':sorted(OPS|{'library'})},'args_json':{'type':'string'}}}}}}
RESULT_LIMIT=12000  # characters of one operation result sent back to the agent
HISTORY_LIMIT=24    # stored messages replayed to the planner
HISTORY_STEP=12     # older messages are dropped in blocks so the replayed prefix stays stable

def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def write(path,value):
    p=Path(path);temp=p.with_suffix(p.suffix+'.tmp');temp.write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str),encoding='utf-8');temp.replace(p)
def now():return datetime.datetime.now().isoformat(timespec='seconds')
def library(config,query=''):
    value=read(ROOT/'assets/library-index.json')
    from template_library import available
    usable=set(available())
    for item in value['templates']:item['executable_layout']=item['id'] in usable
    value['template_root']=value['root']
    value['root']=config.get('LibraryRoot') or value.get('resource_root',value['root'])
    if query:
        query=query.replace('\\','/').casefold()
        prefix=value['root'].replace('\\','/').casefold().rstrip('/')+'/'
        if query.startswith(prefix):query=query[len(prefix):]
        value['templates']=[t for t in value['templates'] if query in json.dumps(t,ensure_ascii=False).replace('\\\\','/').casefold()]
        value['resources']=[r for r in value['resources'] if query in r['path'].replace('\\','/').casefold()]
    return value
def profile():return read(ROOT/'assets/cartography-profile.json')
def output_root(config):
    """Task folders go to the configured OutputRoot, else the profile default (Documents on a new computer)."""
    root=config.get('OutputRoot') or profile()['output']['default_root']
    root=os.path.expandvars(os.path.expanduser(root))
    os.makedirs(root,exist_ok=True)
    return root
def prompt(config):
    cat=library(config)
    return '''You are Automatic ArcGIS Pro. Reply in Chinese. Produce only JSON matching this schema:
'''+json.dumps(SCHEMA)+'''
Use calls for real work; an empty calls array ends your turn. Never claim completion from a plan.
Each call contains op and args_json (a JSON-encoded object). Maximum five calls per response. Calls run in order, so a later call may rely on an earlier one in the same response.
COVERAGE ANALYSIS: For a buffer or an existing polygon with point-facility counts, use coverage_analysis {source, facilities, distance_m?, facility_id_field?, group_field?, map_uri?, r_report?}. Use absolute local feature paths. Source is point, line or polygon; omit distance_m only to use existing polygons directly. Use metres and a positive distance for a geodesic buffer. Facilities must be points. A custom facility ID must be unique; otherwise the source point OID is used. Select the group field from actual dataset metadata. Set r_report:true when the user asks for R or statistical charts. Report those charts only when r_report.status is completed; an unavailable R or failed report leaves the ArcGIS results intact. Results include count of unique facilities, per-range matches, summary tables and a map preview if export succeeds. This operation measures geometric proximity only. Inspect relevant inventory and fields first; never invent distance or input data.
STANDARD STUDY-AREA MAP (fastest path, finish it without asking): for a request such as "画江苏省研究区图（DEM+土地利用）" send ONE response with builtin_plan {"region":"江苏省","year":2023}, builtin_run {} and builtin_layout {} (template chosen from the request, see below). The user expects the finished figure from that single request; never stop after the data step to ask whether to make the layout. builtin_run executes every remaining recipe step with visible stages (national source → selection → extraction → each raster), applies the default styling (study outline, five-class DEM, CLCD palette), removes intermediate layers, adds the preferred basemap and zooms to the study area, without model round trips. Optional builtin_run args: folder (absolute; default is a new folder under the output root, or the folder already used in this conversation), map_uri (default: the active map), basemap ("topo" default = World Topographic Map - No Labels + World Hillshade; "terrain" = World Terrain Base + World Hillshade; "hillshade" = World Hillshade alone, opaque grey relief; "none"). Pass the same basemap to builtin_layout. If it stops, its error lists the completed checkpointed steps: fix the cause and call builtin_run again with the same folder; completed steps are reused.
builtin_layout {} (optional folder, template, basemap as above) is ONLY for study-area maps (研究区图) made from the resource pack; ordinary figures of user data always use builtin_figure equal panels (1x1, 1x2, 2x2 ...). It builds an A3 figure from the finished task folder. Templates from the author's tutorial series: "triple" (default when land cover was processed): (a) China location with South China Sea inset, (b) elevation, (c) land cover with identical extent and scale; "inset" (default for terrain-only): one large elevation map with city and neighbouring-province names and the China locator as an inset in its emptiest corner; "pair": China locator beside the elevation map with connector lines. Choose: DEM + land use -> triple; only terrain/DEM, "一张大图", "区位放在左上角/嵌入" -> inset; "两张组合", "左右两幅" -> pair. For terrain-only templates call builtin_plan with "landcover": false so the land-cover steps are skipped. Each figure uses dedicated maps in WKID 102012, native legends, km scale bars, ArcGIS North Arrow 3, graticule labels, panel titles, credits off the page; Chinese in SimSun and Latin/numbers in Times New Roman at profile sizes. It verifies element placement, legend overflow and study-area coverage, exports a preview PNG and opens the layout. Report its checks honestly. If checks.ok is false, fix only the listed problem with native layout_inspect/layout_element or python on that element. Never hand-build legends or scale bars from rectangles and text, and never create new maps for the standard figure yourself.
LAYOUT OPTIONS (builtin_layout args, all optional; use them to match a reference figure or the user's words instead of editing the layout afterwards): "english": true (English city and neighbour names from the built-in pinyin table, English legend/titles/land-cover classes, Times New Roman); "dem_style": "stretch" (continuous elevation, standard-deviation stretch, legend High:max(m)/Low:min(m)) with "dem_colors": "purple_green" (low purple -> cream -> high green, the default for stretch) | "terrain" | "green_brown" | [[r,g,b],... low to high]; "north_arrow": any north arrow of Pro's ArcGIS 2D style by name (e.g. "罗盘北 1", "ArcGIS 指北针 8") or "compass" / "compass_rose" (default ArcGIS North Arrow 3; an unknown name returns the list of available ones), "north_arrow_size": mm; "graticule_sides": "all" (labels on all four edges, inset template); "locator_style": "plain" (white locator without basemap: white provinces, haloed national boundary and ten-dash line, green study area with red outline, its own small legend and 0-2,000 km scale bar, graticule on its right/bottom edges); "outline_color": [r,g,b] and "outline_width": pt for the study-area outline (e.g. [112,168,40], 3.6 for a bold green border). Text never gets a white halo. Example reproducing an English Guizhou figure with a purple-green DEM, compass and white locator: builtin_plan {"region":"贵州省","year":2023,"landcover":false}, builtin_run {"basemap":"hillshade"}, builtin_layout {"template":"inset","basemap":"hillshade","english":true,"dem_style":"stretch","north_arrow":"compass","graticule_sides":"all","locator_style":"plain","outline_color":[112,168,40],"outline_width":3.6}.
FIXED RESOURCES: builtin_plan returns compact, already-approved metadata and a fixed recipe after cheap file-change checks. Do NOT rediscover files, fields, CRS, RAT, sidecars, or source coverage when it succeeds. builtin_process {"step":"one recipe step"} (same optional folder/map_uri) runs a single step; use it only to redo or inspect one step. An existing uncheckpointed output stops for inspection. A changed/missing source falls back to dataset_inspect for THAT source only. Default province cartography uses reported 300 m display copies; use a different resolution only when explicitly requested (display_cell_m). Never silently change the resolution of an existing 30 m task.
ADMINISTRATIVE LEVELS: builtin_plan accepts region (full name), level (province/city/county/town), optional province/city/county parent names or codes, code, boundary_only and display_cell_m. For extraction-only tasks set boundary_only=true: no DEM/landcover is required. Ambiguous matches return candidates: ask the user for the parent, never choose the first. City display default is 100 m; county/town 30 m; province 300 m. Disclose these defaults.
Use library with {"query":"..."} to find actual local assets; status and inventory before editing.
Use dataset_inspect {"path":"exact discovered local dataset path","sample_rows":0} for raster/vector metadata (sample_rows 0..40). A DEM without a raster attribute table is normal. ListFields can return synthetic Value/Count without a readable table: NEVER infer a raster table exists from ListFields. Garbled path text in errors does not prove a path problem; verify with Describe/Exists.
Use template_inspect {"template_id":"..."} for real source frame positions (only the executable templates listed below exist). Use template_prepare {"template_id":"...","frames":[{"source_name":"exact name from inspection","name":"new frame name","map_uri":"actual URI","extent":[xmin,ymin,xmax,ymax]}],"layout_name":"unique name"} after preparing maps. It writes new frame definitions and RETURNS native operations; execute those (up to five per response). It does NOT draw by itself. Location-specific labels/grids/legends are excluded; create them from current data using the typography profile.
python takes {"code":"finite ArcPy code"}, runs inside CURRENT, returns last expression. No shell, network, subprocess, deletion of source data or closing Pro. Inspect local datasets and CRS with ArcPy; never guess fields or paths. Do not run repeated statistics on rasters that have statistics. Do not run GP after opening a layout; use native layout operations. Check actual frame map URI.
USER DATA FIGURES (the user's own rasters/vectors, e.g. "这三个 tif 帮我美化出图", multi-period or scenario comparison): send ONE response with builtin_figure {"datasets":["path1","path2",...],"legend_title":"short Chinese name of the variable, e.g. 生境质量","titles":["2000年","2010年","2020年"] (optional; default from years in file names),"classes":5 (optional),"breaks":[...] (optional, includes lower bound),"colors":"quality"|"terrain"|"blues"|"reds"|"greens"|[[r,g,b],...] (optional),"basemap":"topo"|"terrain"|"none" (optional),"unique_values":[[1,"Low",[r,g,b]],...] (optional, for integer class rasters 1..n: one fixed colour per class even when a period lacks some classes; use with shared_classification, breaks and class_labels)}. It removes Pro's default basemap, adds World Topographic Map - No Labels + World Hillshade to every map, puts each dataset in an equal panel with one shared extent, scale, classification and legend (spare grid cell or band below), adds the national boundary, ten-dash line and South China Sea inset when the data covers most of China, graticules, ArcGIS North Arrow 3 (or "north_arrow"/"north_arrow_size" as for builtin_layout) and km scale bars in the least covered corners, SimSun/Times New Roman at profile sizes, checks and a preview, and opens the layout. Choose sensible defaults yourself and do not ask about region, panel count or layout. Never use the study-area templates (builtin_layout) for user data, and never hand-build layouts, legends or scale bars. Afterwards report checks honestly; fix only specific listed problems.
MOVING ONE LAYOUT ELEMENT: python {"code":"import arcpy\nlay=arcpy.mp.ArcGISProject('CURRENT').listLayouts('<layout>')[0]\ne=lay.listElements('', '<element name>')[0]\ne.elementPositionX,e.elementPositionY=<x_mm>,<y_mm>\n(e.elementPositionX,e.elementPositionY)"} (page A3 420 x 297 mm, origin bottom-left). layout_element only takes a definition_path written by template_prepare; never call it for ordinary moves.
FACTORS CUT TO A REGION (e.g. "提取拉萨市，从文件夹选 9 个因子裁剪投影，3*3 出图，英文"): first builtin_plan {"region":"拉萨市","level":"city","boundary_only":true} + builtin_run {} (visible boundary extraction; its result gives the folder and the boundary feature class, normally <folder>\\study.gdb\\boundary). List the folder with python (os.listdir) only to choose files, then ONE builtin_figure call does the rest: {"datasets":[original paths],"clip_to":"<boundary path>","columns":3,"basemap":"terrain2","english":true,"titles":["Elevation","Slope",...],"name":"Lhasa_factors"}. clip_to cuts every dataset by the boundary and projects it to 102012 (raster: mask then project, bilinear; integer classes nearest) as separate visible steps that appear in the active map, then draws the figure with the boundary outlined on every panel. Files of different variables (TEMP_2020, PRCP_2020, DEM ...) automatically become small multiples: large panels with shared extent and scale, graticule labels only on the outer edges, one stretched colour bar per panel (labelled with the 1-99 % values) in the emptiest corner of its map, all panels in ONE uniform blue-to-red ramp; a period series of one variable keeps one shared classification. Optional: "panel_colors" only when the user asks for specific colours (ramp names terrain, ylorrd, ylgnbu, ylgn, purples, oranges, rdylbu, magma, browns, blues, greens, reds), "legend_titles" (units such as "m" only when known; otherwise leave them out). If a dataset turns out to duplicate another (same value range), say so plainly in the report. Keep panel titles short enough for one column (about 20 characters at 3 columns: "PET 2020", not "Potential Evapotranspiration 2020"); a longer title is shrunk to fit and reported in warnings. Choose files of different years only when asked; never invent units. Basemaps: "topo" (default), "terrain" (World_Terrain_Base), "terrain2" (World_Terrain_Base2.lyrx), each with World Hillshade over it. Do not clip or project the factors yourself, and never call CalculateStatistics (it takes minutes inside Pro's runner).
BASEMAP IN THE REPLY: figure results carry "basemap": {"added": [...], "skipped_no_internet": [...]}. Name only the basemaps listed under added; if any were skipped, say the figure has no online basemap because the Esri service could not be reached, and that it can be redrawn once the connection works.
SPATIAL STATISTICS CALLS (exact arcpy signatures; keyword case differs between parameters, so pass them positionally): LISA arcpy.stats.ClustersOutliers(in_fc, field, out_fc, "K_NEAREST_NEIGHBORS", "EUCLIDEAN_DISTANCE", "ROW", None, None, "APPLY_FDR", 499, number_of_neighbors=8); hot spot arcpy.stats.HotSpots(in_fc, field, out_fc, "FIXED_DISTANCE_BAND", "EUCLIDEAN_DISTANCE", "NONE"); remove features whose field is NULL first (e.g. ExportFeatures with a where clause) and report how many were left out.
ANALYSIS RESULT FIGURES (vector fields, e.g. after hot spot / LISA / GWR / any attribute map): use builtin_figure with one panel per variable: {"datasets":[fc1, fc2, ...] (the same feature class may repeat),"fields":["Gi_Bin","COType","LocalR2","C1_耕地占比"],"titles":["热点分析","LISA 聚类","GWR 局部 R²","耕地占比系数"],"legend_titles":[...] (short)}. Styles are automatic: Gi_Bin -> 7 standard hot/cold spot classes (99/95/90%), COType -> HH/HL/LH/LL/不显著 standard colours, other numeric fields -> rounded natural breaks (diverging blue-red when values cross zero); override with "styles":["hotspot"|"lisa"|"graduated"] or "panel_colors". Panels with different variables get their own legend beside each panel; one shared north arrow and scale bar. When the user wants the figure in English, pass "english":true and write titles/legend_titles in English (class labels such as High-High cluster / Hot spot, 99% confidence then come out in English; a single panel gets no (a) letter). Always finish spatial statistics tasks with such a figure instead of leaving default renderers, and never hand-build legends.
LIVE PROCESS FOR ANALYSIS: the user watches Pro. Work in visible stages: one python call per stage (e.g. preprocess/clean -> forbidden zone -> each factor -> weighted overlay -> classes -> candidate parcels -> map), writing outputs into a task folder under the output root (create it in the first call). After every python call the host automatically adds the new datasets of that folder to the active map and zooms to them (see host_displayed in the result), so never batch the whole analysis into one call and do not add them again yourself. Open or create the working map first so outputs have somewhere to appear. Finish with styled final outputs (classified colours, legend-ready names) rather than leaving default renderers.
ADD DATA ONLY WITH add_layer {"map_uri":"actual URI","path":"dataset, raster or .lyrx path","name"?,"position"?:"top"|"bottom","transparency"?:0-100,"keep_on_top"?:"layer name","hollow"?:true}; "hollow":true draws a polygon as an outline only (always use it for a study-area boundary added over rasters: a filled polygon on top hides all data). STEP-BY-STEP RESULTS: layers stack and only the top one is visible, so add ONE result, style it with its final colours (the same classes/colours as the later figure), then add the next one (hide the previous if it covers it); never add several results first and restyle them afterwards. Raw inputs shown before an analysis get a stretch renderer as each is added. It reuses an existing layer of the same source. Never add layers from python (addDataFromPath/addLayer/addLayerToGroup): creating layers inside the geoprocessing runner can crash Pro, so such code is rejected.
Native calls: open_map {map_uri}; zoom_extent {extent:[xmin,ymin,xmax,ymax]}; zoom {layer_uri}; visibility {layer_uri,visible}; layout_create {name,width_mm,height_mm}; layout_element {layout_name,definition_path,map_uri?,update?}; layout_inspect {layout_name}; open_layout {name}; service_credits {layout_name}; save_project {}; redraw {}. If missing information is essential ask; do not fabricate data or a completed map. If a path the user gave does not exist, stop and ask the user (show what you found); NEVER substitute other files, folders or years on your own. Preserve original files. Do not overwrite user outputs.
The native host executes calls sequentially and checkpoints every five edits. It honors stop between calls. If a call fails, the remaining calls of that batch are skipped and you receive the error: diagnose it, inspect state if the failed call was a change, then fix and continue the user's task yourself instead of ending with the error; never repeat an identical failing call. Three consecutive failing turns stop the task. Large results are truncated; ask narrower questions instead of repeating them. Keep Pro open. Return short explanations and actual results.
Profile:
'''+json.dumps(profile(),ensure_ascii=False)+'\nFor external/changed data inspect CRS first, project local data to 102012, bilinear DEM / nearest categories, clip actual geometry, preserve sources, reject empty output. Online services dynamically reproject.\nOutput root for new task folders: '+output_root(config)+'\nResource root: '+cat['root']+'\nTeaching template root: '+cat['template_root']+'\nExecutable layout templates only: '+json.dumps([{k:t[k] for k in ('id','title','family','validation')} for t in cat['templates'] if t['executable_layout']],ensure_ascii=False)

def extract_json(content):
    """Accept the plan as bare JSON, fenced JSON or JSON surrounded by prose (common with chat APIs)."""
    if isinstance(content,dict):return content
    if not isinstance(content,str) or not content.strip():raise ValueError('模型返回为空')
    text=content.strip()
    fenced=re.search(r'```(?:json)?\s*(\{.*\})\s*```',text,re.S)
    if fenced:text=fenced.group(1)
    elif not text.startswith('{'):
        start,end=text.find('{'),text.rfind('}')
        if start<0 or end<start:raise ValueError('模型返回中没有 JSON')
        text=text[start:end+1]
    return json.loads(text)
CONTROL_ESCAPES={chr(13):'\\r',chr(9):'\\t',chr(10):'\\n',chr(8):'\\b',chr(12):'\\f'}
def repair_paths(value):
    """Models often write Windows paths in JSON without doubling backslashes, so a backslash-r arrives as a
    carriage return plus "esult". A short string starting with a drive letter cannot contain control
    characters, so turn them back into the backslash sequences they came from."""
    if isinstance(value,str):
        if re.match(r'^[A-Za-z]:',value) and len(value)<500 and any(c in value for c in CONTROL_ESCAPES):
            return ''.join(CONTROL_ESCAPES.get(c,c) for c in value)
        return value
    if isinstance(value,list):return [repair_paths(v) for v in value]
    if isinstance(value,dict):return {k:repair_paths(v) for k,v in value.items()}
    return value
def parse_plan(content):
    value=extract_json(content)
    if not isinstance(value,dict) or not isinstance(value.get('calls'),list) or len(value['calls'])>5 or not isinstance(value.get('reply',''),str):raise ValueError('模型未返回有效操作计划；未执行此轮操作。')
    calls=[]
    for c in value['calls']:
        if not isinstance(c,dict) or c.get('op') not in OPS|{'library'} or set(c)-{'op','args_json','args'}:raise ValueError('不支持的操作：'+str(c.get('op') if isinstance(c,dict) else c))
        # Some APIs return args as an object instead of an encoded string; both mean the same call.
        args=c.get('args_json',c.get('args',{}))
        if isinstance(args,str):args=json.loads(args) if args.strip() else {}
        if not isinstance(args,dict) or 'op' in args or 'timeout_seconds' in args:raise ValueError('无效操作参数')
        args=repair_paths(args)
        calls.append({'op':c['op'],'args_json':json.dumps(args,ensure_ascii=False)})
    return {'reply':value.get('reply',''),'calls':calls}

class Fatal(RuntimeError):
    """Safety guard failures: never handed back to the model for another attempt."""
MAX_FAILED_TURNS=3
# Errors meaning Pro itself is unreachable; the model cannot repair these.
BRIDGE_DOWN=('Pro bridge is unavailable','No native Pro bridge','Multiple Pro sessions','Bridge I/O timed out','Bridge closed without','Bridge communication failed')
def ask_provider(provider,config,messages,job,event,session):
    """A model request never mutates Pro, so one retry is safe."""
    for attempt in (1,2):
        try:return provider(config,messages,job,session)
        except (FileNotFoundError,InterruptedError):raise
        except Exception as exc:
            if attempt==2:raise RuntimeError('模型连续两次未返回有效计划：'+str(exc)[:600]) from exc
            event('status','模型返回异常，正在重试一次：'+str(exc)[:200])
            if isinstance(exc,(ValueError,json.JSONDecodeError)):
                messages.append({'role':'user','content':'Your previous answer was not a valid plan ('+str(exc)[:300]+'). Return only JSON matching the schema; use only listed ops.'})
def cap(value):
    text=json.dumps(value,ensure_ascii=False,default=str)
    return value if len(text)<=RESULT_LIMIT else {'truncated':True,'characters':len(text),'preview':text[:RESULT_LIMIT]}

# Conversations live in <home>/conversations/<id>/: meta.json (title; also renamed by the panel)
# and conversation.json (messages, agent session, task context; written only here).
CONVERSATION_ID=re.compile(r'^[A-Za-z0-9_-]{1,64}$')
def home_for(job):
    if os.environ.get('AUTOMATIC_ARCGIS_HOME'):return Path(os.environ['AUTOMATIC_ARCGIS_HOME'])
    return job.parent.parent if job.parent.name=='jobs' else None
class Conversation:
    def __init__(self,job,cid):
        home=home_for(job)
        self.dir=home/'conversations'/cid if home and cid and CONVERSATION_ID.match(cid) else None
        self.data={'messages':[],'agent_sessions':{},'context':{}}
        if self.dir:
            self.dir.mkdir(parents=True,exist_ok=True)
            if (self.dir/'conversation.json').exists():self.data.update(read(self.dir/'conversation.json'))
    def add(self,role,content,job):
        self.data['messages'].append({'role':role,'content':content,'time':now(),'job':job.name});self.save()
    def save(self):
        if self.dir:write(self.dir/'conversation.json',self.data)
    def ensure_meta(self,first_message,project):
        if self.dir and not (self.dir/'meta.json').exists():
            title=re.sub(r'\s+',' ',first_message).strip()[:24] or '新对话'
            write(self.dir/'meta.json',{'id':self.dir.name,'title':title,'created':now(),'project':project})

def run(job,provider,bridge=None):
    job=Path(job).resolve();request=read(job/'request.json');config=request['config']
    os.environ['PRO_LIVE_PID']=str(request['pid'])
    if bridge is None:
        from transport import request as bridge
    conversation=Conversation(job,request.get('conversation'))
    stored=[m for m in conversation.data['messages'] if m['role'] in ('user','assistant')]
    drop=max(0,len(stored)-HISTORY_LIMIT);drop=-(-drop//HISTORY_STEP)*HISTORY_STEP
    history=stored[drop:] if conversation.dir else [x for x in request.get('history',[])[-16:] if x['role'] in ('user','assistant')]
    messages=[{'role':'system','content':prompt(config)}]+[{'role':x['role'],'content':x['content']} for x in history]
    session={}
    messages.append({'role':'user','content':request['message']})
    conversation.add('user',request['message'],job)
    changes=0;events=[];task='chat-'+job.name;started=False;clock_start=time.perf_counter();project=None;last_results=[]
    def event(kind,text):
        events.append({'kind':kind,'text':text,'elapsed_seconds':round(time.perf_counter()-clock_start,3)});write(job/'events.json',events)
        if kind in ('assistant','error'):conversation.add('assistant' if kind=='assistant' else 'system',text,job)
    online={'checked':False,'ok':True,'last':0.0,'added':[],'skipped':[]}
    def basemap_report():
        """What really happened to the online basemaps, so the reply cannot claim a skipped basemap."""
        return {'added':sorted(set(online['added'])),'skipped_no_internet':sorted(set(online['skipped']))}
    def add_planned(map_uri,item):
        """Add a planned layer natively. Online basemaps (.lyrx services) are only added when the Esri
        service answers, and one at a time: Pro crashed (msxml3 access violation) when a service load
        timed out while several were loading at once."""
        if str(item.get('path','')).lower().endswith('.lyrx'):
            if not online['checked']:
                online['checked']=True
                # A proxy (e.g. a VPN client) can drop a single request: three tries before giving up.
                for attempt in range(3):
                    try:
                        with urllib.request.urlopen('https://services.arcgisonline.com/arcgis/rest/services/World_Hillshade/MapServer?f=json',timeout=10) as r:online['ok']=r.status==200
                    except Exception:online['ok']=False
                    if online['ok']:break
                    time.sleep(2)
                if not online['ok']:event('assistant','⚠ 无法访问 Esri 在线底图服务（需要科学上网），本次不加底图，其余照常完成。')
            if not online['ok']:
                online['skipped'].append(Path(item['path']).name)
                return None
            online['added'].append(Path(item['path']).name)
            wait=1.5-(time.perf_counter()-online['last'])
            if wait>0:time.sleep(wait)
            online['last']=time.perf_counter()
        return bridge('add_layer',timeout_seconds=120,map_uri=map_uri,**item)
    def soft(op,**kw):
        """Display-only operations (refresh, zoom, open a view) change no data: if Pro is too busy to answer
        (e.g. still drawing right after opening a project), note it and continue instead of stopping the task."""
        try:return bridge(op,**kw)
        except (InterruptedError,Fatal):raise
        except Exception as exc:
            event('status','显示操作 %s 未完成（Pro 正忙），数据不受影响，继续：%s'%(op,str(exc)[:120]))
            return None
    def remember(error=None):
        """Persist where this conversation stands so a follow-up message can resume it."""
        try:
            display=read(job/'builtin-display.json') if (job/'builtin-display.json').exists() else {}
            recipe=read(job/'builtin-recipe.json') if (job/'builtin-recipe.json').exists() else None
            previous=conversation.data.get('context') or {}
            conversation.data['context']={'project':project,'job':job.name,'request':request['message'][:500],'error':error,
                'map_uri':display.get('map_uri') or previous.get('map_uri'),'folder':display.get('folder') or previous.get('folder'),
                'recipe':recipe or previous.get('recipe'),'last_results':json.dumps(last_results,ensure_ascii=False,default=str)[-6000:]}
            conversation.save()
        except Exception:pass
    def check():
        while True:
            if (job/'cancel').exists():raise InterruptedError('已停止后续操作；当前步骤已返回。')
            s=bridge('progress',action='status')
            if s.get('stop_requested'):raise InterruptedError('已停止后续操作。')
            if not s.get('paused'):return
            time.sleep(.3)
    def visible(recipe,map_uri,action,output=None):
        nonlocal changes
        check()
        if bridge('status')['project']!=project:raise Fatal('活动工程已改变，已停止显示操作。')
        event('operation','DISPLAY >> '+action)
        bridge('progress',action='log',task_id=task,message='DISPLAY >> '+action)
        write(job/'pending-operation.json',{'op':'builtin_display','action':action,'state':'submitted'})
        # Layers are created natively (add_layer): creating raster layers from ArcPy inside the GP runner
        # intermittently broke Pro's GP host. Selection, styling and removal stay in ArcPy.
        if action=='source':
            source=recipe['sources'].get('administrative',recipe['sources'].get('province'))
            name={'province':'全国省界','city':'全国市界','county':'全国县界','town':'全国乡镇界'}.get(recipe.get('level','province'),'行政区界')+' · 提取来源'
            item=bridge('add_layer',timeout_seconds=120,map_uri=map_uri,path=source,name=name)
        elif action=='output':item=bridge('add_layer',timeout_seconds=120,map_uri=map_uri,path=output,keep_on_top='研究区边界')
        elif action=='basemap':
            from builtin_layout import basemap_layers
            added=[add_planned(map_uri,layer) for layer in basemap_layers(recipe,output or 'topo')]
            item={'added':[a['name'] for a in added if a]}
        else:
            display_helper=str(ROOT/'scripts/visible_builtin.py')
            display_code=f"import importlib.util,sys\nsys.path.insert(0,{str(ROOT/'scripts')!r})\nspec=importlib.util.spec_from_file_location('automatic_visible',{display_helper!r})\nhelper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)\nhelper.stage({recipe!r},{map_uri!r},{action!r},{output!r})"
            shown=bridge('python',timeout_seconds=1800,code=display_code)
            if not shown.get('ok'):raise RuntimeError(str(shown))
            item=shown['value']
        write(job/'pending-operation.json',{'op':'builtin_display','action':action,'state':'completed','result':item})
        changes+=1
        if changes%5==0:bridge('save_project')
        if action in ('source','output'):soft('zoom',layer_uri=item['layer_uri'])
        soft('redraw');time.sleep(.7)
        event('display_returned',action+' (draw requested; not a screenshot acceptance)')
        return item
    def builtin_target(args):
        if not (job/'builtin-recipe.json').exists():raise ValueError('没有已加载的内置配方：先调用 builtin_plan（它可能失败或需要用户确认地区）。')
        recipe=read(job/'builtin-recipe.json');map_file=job/'builtin-display.json'
        saved=read(map_file) if map_file.exists() else {}
        map_uri=args.get('map_uri') or saved.get('map_uri') or bridge('status').get('map_uri')
        if not map_uri:raise ValueError('没有活动地图：先打开或新建地图，再传入 map_uri。')
        # An explicit new map_uri switches the display target; that map gets its own first-time basemap cleanup.
        state=saved if saved.get('map_uri')==map_uri else {'map_uri':map_uri}
        folder=args.get('folder') or saved.get('folder')
        if not folder:
            root=Path(output_root(config))
            folder=root/(re.sub(r'[\\/:*?"<>|\s]+','_',recipe['region'])+'_'+str(recipe.get('year',''))+'_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S'))
        folder=Path(folder).resolve();pack=Path(library(config)['root']).resolve()
        if folder==pack or pack in folder.parents:raise ValueError('成果目录不能在资源包内部')
        state['folder']=str(folder);write(map_file,state)
        soft('open_map',map_uri=map_uri)
        if not state.get('initialized'):
            visible(recipe,map_uri,'clear_basemaps')
            state['initialized']=True;write(map_file,state)
        return recipe,map_uri,folder
    def run_step(recipe,map_uri,folder,step):
        nonlocal changes
        if step=='select_boundary':
            visible(recipe,map_uri,'source');visible(recipe,map_uri,'select')
        check()
        if bridge('status')['project']!=project:raise Fatal('活动工程已改变，已停止处理。')
        helper=str(ROOT/'scripts/builtin_resources.py')
        code=f"import importlib.util,sys\nsys.path.insert(0,{str(ROOT/'scripts')!r})\nspec=importlib.util.spec_from_file_location('automatic_builtin',{helper!r})\nhelper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)\nhelper.process({recipe!r},{str(folder)!r},{step!r})"
        event('operation','PROCESS >> '+step)
        write(job/'pending-operation.json',{'op':'builtin_process','step':step,'folder':str(folder),'state':'submitted'})
        value=bridge('python',timeout_seconds=1800,code=code)
        if not value.get('ok'):raise RuntimeError(str(value))
        write(job/'pending-operation.json',{'op':'builtin_process','step':step,'state':'completed','result':value})
        changes+=1
        if changes%5==0:bridge('save_project')
        processed=value['value']
        try:shown=visible(recipe,map_uri,'output',processed['output'])
        except (InterruptedError,Fatal):raise
        except Exception as exc:
            raise RuntimeError('Data step %s COMPLETED and is checkpointed (%s); only adding it to the map failed: %s. Running the step again with the same folder reuses the checkpoint and only retries the display.'%(step,processed['output'],exc)) from exc
        return {'step':step,'processed':processed,'displayed':shown}
    def builtin_run(args):
        recipe,map_uri,folder=builtin_target(args)
        outputs,done,warnings={},[],[]
        def decorate(action,output=None):
            # Styling is cosmetic: report a failure to the model but keep the data workflow going.
            try:return visible(recipe,map_uri,action,output)
            except (InterruptedError,Fatal):raise
            except Exception as exc:warnings.append(action+': '+str(exc)[:400])
        for step in recipe['sequence']:
            try:item=run_step(recipe,map_uri,folder,step)
            except (InterruptedError,Fatal):raise
            except Exception as exc:
                raise RuntimeError('builtin_run stopped at step %s: %s. Completed and checkpointed: %s. Folder: %s. Fix the cause, then call builtin_run again with this folder; completed steps are reused.'%(step,exc,[d['step'] for d in done],folder)) from exc
            outputs[step]=item['processed']['output']
            done.append({k:item['processed'].get(k) for k in ('step','output','reused','width','height','cell_size','cell_units','wkid')})
            if step=='select_boundary':decorate('style_boundary',outputs[step])
            elif step=='clip_dem':
                styled=decorate('style_dem',outputs[step])
                if styled:done[-1]['elevation_classes']=styled.get('elevation_classes')
                for old in ('window_dem','project_dem'):
                    if old in outputs:decorate('remove',outputs[old])
            elif step=='clip_cover':
                styled=decorate('style_cover',outputs[step])
                if styled:done[-1]['landcover_classes']=styled.get('landcover_classes')
                for old in ('window_cover','project_cover'):
                    if old in outputs:decorate('remove',outputs[old])
        choice=args.get('basemap','topo');choice='topo' if choice is True else choice
        if choice not in (False,None,'none') and recipe.get('sources',{}).get('base'):decorate('basemap',choice)
        if 'select_boundary' in outputs:
            layer=next((l for l in bridge('status').get('layers',[]) if l.get('name')=='研究区边界'),None)
            if layer:soft('zoom',layer_uri=layer['uri'])
        return {'folder':str(folder),'map_uri':map_uri,'steps':done,'warnings':warnings,'next':'Data and default styling are in the working map; call builtin_layout now unless already in this batch.'}
    def builtin_layout(args):
        nonlocal changes
        import builtin_layout as figure
        if not (job/'builtin-recipe.json').exists():raise ValueError('没有已加载的内置配方：先调用 builtin_plan 和 builtin_run。')
        recipe=read(job/'builtin-recipe.json');saved=read(job/'builtin-display.json') if (job/'builtin-display.json').exists() else {}
        folder=args.get('folder') or saved.get('folder')
        if not folder:raise ValueError('没有成果目录：先运行 builtin_run，或传入 folder。')
        template=figure.template_for(recipe,args.get('template'))
        options=figure.check_options({k:args[k] for k in figure.LAYOUT_OPTIONS if k in args})
        plan=figure.layer_plan(recipe,folder,args.get('basemap','topo'),template,options)
        def stage(action,maps=None):
            nonlocal changes
            check()
            if bridge('status')['project']!=project:raise Fatal('活动工程已改变，已停止制图。')
            event('operation','LAYOUT >> '+action);bridge('progress',action='log',task_id=task,message='LAYOUT >> '+action)
            helper=str(ROOT/'scripts/builtin_layout.py')
            code=f"import importlib.util,sys\nsys.path.insert(0,{str(ROOT/'scripts')!r})\nspec=importlib.util.spec_from_file_location('automatic_layout',{helper!r})\nhelper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)\nhelper.stage({recipe!r},{str(folder)!r},{action!r},{maps!r},{template!r},{options!r})"
            write(job/'pending-operation.json',{'op':'builtin_layout','action':action,'state':'submitted'})
            value=bridge('python',timeout_seconds=1800,code=code)
            if not value.get('ok'):raise RuntimeError(str(value))
            write(job/'pending-operation.json',{'op':'builtin_layout','action':action,'state':'completed'})
            changes+=1
            if changes%5==0:bridge('save_project')
            return value['value']
        maps=stage('maps')['maps']
        for key in plan:
            for item in plan[key]:
                check();event('operation','ADD >> '+key+' '+Path(item['path']).name)
                add_planned(maps[key],item);changes+=1
        styled=stage('style',maps)
        built=stage('layout',maps)
        if template=='pair':built['connectors']=stage('connect',built['layout'])
        assemble(built['layout'])
        built['checks']['preview']=stage('preview',built['layout'])['preview']
        bridge('save_project')
        return {'maps':maps,'styling':styled,'basemap':basemap_report(),'project_saved':True,**built}
    def assemble(layout):
        """The finished layout is shown being put together: every element hidden, the layout opened, then
        each panel (frame, title, legend, grid, corner items) appears in reading order, shared items last.
        Always part of figure drawing, so the user sees what was placed, step by step."""
        helper=str(ROOT/'scripts/builtin_layout.py')
        load=f"import importlib.util,sys\nsys.path.insert(0,{str(ROOT/'scripts')!r})\nmodule_spec=importlib.util.spec_from_file_location('automatic_layout',{helper!r})\nhelper=importlib.util.module_from_spec(module_spec);module_spec.loader.exec_module(helper)\n"
        plan=bridge('python',timeout_seconds=300,code=load+f"helper.reveal_plan({layout!r})")
        if not plan.get('ok'):raise RuntimeError(str(plan))
        soft('open_layout',name=layout);time.sleep(1.0)
        for index,names in enumerate(plan['value']['groups']):
            check()
            event('operation','PLACE >> '+', '.join(names[:4])+(' …' if len(names)>4 else ''))
            value=bridge('python',timeout_seconds=120,code=load+f"helper.show({layout!r},{names!r})")
            if not value.get('ok'):raise RuntimeError(str(value))
            soft('redraw');time.sleep(0.8)
    # Live display for free-form analysis: whatever a python step creates inside a task folder is added
    # to the active map by the host, so every stage is visible regardless of the model's habits.
    default_root=os.path.normcase(os.path.normpath(output_root(config)))
    def task_roots(code):
        roots=set()
        for raw in re.findall(r"[A-Za-z]:[\\/][^'\"\r\n]*",code):
            path=os.path.normcase(os.path.normpath(raw.replace('\\\\','\\')))
            if path==default_root:roots.add(default_root)
            elif path.startswith(default_root+os.sep):
                roots.add(os.path.join(default_root,path[len(default_root)+1:].split(os.sep)[0]))
        return sorted(roots)
    SNAPSHOT='''import os,arcpy
out={"datasets":[],"dirs":[]}
walk=[]
for r in ROOTS:
    if os.path.normcase(r)==HOME:
        d=[os.path.join(HOME,x) for x in os.listdir(HOME) if os.path.isdir(os.path.join(HOME,x))]
        out["dirs"]+=d
        if KNOWN is not None:walk+=[x for x in d if x not in KNOWN]
    elif os.path.isdir(r):walk.append(r)
for r in walk:
    for dp,dn,fn in arcpy.da.Walk(r,datatype=["FeatureClass","RasterDataset"]):
        out["datasets"]+=[os.path.join(dp,f) for f in fn]
out'''
    def snapshot(roots,known_dirs=None):
        code='ROOTS=%r\nHOME=%r\nKNOWN=%r\n'%(roots,default_root,known_dirs)+SNAPSHOT
        try:
            value=bridge('python',timeout_seconds=120,code=code)
            return value.get('value') if value.get('ok') else None
        except Exception:return None
    def show_new(roots,before):
        if not before:return []
        after=snapshot(roots,before['dirs'])
        if not after:return []
        old=set(before['datasets'])
        # Data only: previews/exports (png, jpg, pdf) and the evidence folder are not map layers.
        new=[d for d in after['datasets'] if d not in old and not re.search(r'(?i)(scratch|tmp|temp)',os.path.basename(d))
             and not re.search(r'(?i)\.(png|jpe?g|bmp|gif|pdf)$',d) and os.sep+'evidence' not in os.path.normcase(d)][:10]
        map_uri=bridge('status').get('map_uri')
        if not new or not map_uri:return []
        shown,last=[],None
        for path in new:
            check()
            event('operation','DISPLAY >> '+os.path.basename(path))
            try:
                last=bridge('add_layer',timeout_seconds=120,map_uri=map_uri,path=path)
                shown.append(last['name'])
            except Exception as exc:event('status','显示失败 '+os.path.basename(path)+': '+str(exc)[:120])
        try:
            if last:soft('zoom',layer_uri=last['layer_uri']);soft('redraw');time.sleep(.7)
        except Exception:pass
        return shown
    def builtin_figure(args):
        nonlocal changes
        import builtin_figure as figure
        paths=args.get('datasets') or []
        if not paths or not isinstance(paths,list):raise ValueError('builtin_figure 需要 datasets：一个或多个数据路径')
        lib=library(config)['root']
        def stage(spec,action):
            spec=dict(spec,projection_wkid=int(args.get('projection_wkid',102012)))
            check()
            if bridge('status')['project']!=project:raise Fatal('活动工程已改变，已停止制图。')
            event('operation','FIGURE >> '+action);bridge('progress',action='log',task_id=task,message='FIGURE >> '+action)
            helper=str(ROOT/'scripts/builtin_figure.py')
            code=f"import importlib.util,sys\nsys.path.insert(0,{str(ROOT/'scripts')!r})\nmodule_spec=importlib.util.spec_from_file_location('automatic_figure',{helper!r})\nhelper=importlib.util.module_from_spec(module_spec);module_spec.loader.exec_module(helper)\nhelper.stage({spec!r},{lib!r},{action!r})"
            value=bridge('python',timeout_seconds=1800,code=code)
            if not value.get('ok'):raise RuntimeError(str(value))
            return value['value']
        fields=args.get('fields')
        for key in ('fields','styles','legend_titles','titles','panel_colors'):
            if args.get(key) is not None and len(args[key])!=len(paths):raise ValueError(key+' 数量必须与 datasets 一致（每幅分图一项）')
        titles=args.get('titles') or ([f or Path(p).stem for p,f in zip(paths,fields)] if fields else figure.default_titles(paths))
        if len(set(titles))<len(titles):titles=[t+' '+(fields[i] if fields and fields[i] else str(i+1)) for i,t in enumerate(titles)]  # layer names must differ
        legend_title=args.get('legend_title') or (args.get('legend_titles') or [Path(paths[0]).stem])[0]
        name=args.get('name') or (legend_title+'对比图' if not fields else '分析结果图')
        folder=Path(args['folder']) if args.get('folder') else Path(output_root(config))/(re.sub(r'[\\/:*?"<>|\s]+','_',name)+'_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S'))
        (folder/'evidence').mkdir(parents=True,exist_ok=True)
        clip_to=args.get('clip_to')
        if clip_to:
            # Each dataset is cut to the boundary and projected in its own step and shown in the active
            # map as soon as it exists, so the user watches the data being prepared one by one.
            map_uri=bridge('status').get('map_uri')
            if map_uri:
                check();event('operation','DISPLAY >> '+Path(clip_to).name)
                try:bridge('add_layer',timeout_seconds=120,map_uri=map_uri,path=clip_to,name='Study area boundary');changes+=1
                except Exception as exc:event('status','显示失败 '+Path(clip_to).name+': '+str(exc)[:120])
            clipped=[]
            for path in paths:
                out=str(folder/'clipped'/(Path(path).stem+('.tif' if Path(path).suffix.lower() in ('.tif','.tiff','.img','') else '.shp')))
                event('operation','CLIP >> '+Path(path).name)
                done=stage({'path':path,'boundary':clip_to,'out':out},'clip');clipped.append(done['out'])
                if map_uri:
                    try:
                        shown=bridge('add_layer',timeout_seconds=120,map_uri=map_uri,path=done['out'],keep_on_top='Study area boundary')
                        soft('zoom',layer_uri=shown['layer_uri']);changes+=1;time.sleep(.4)
                    except Exception as exc:event('status','显示失败 '+Path(done['out']).name+': '+str(exc)[:120])
            paths=clipped
        facts=stage({'datasets':paths},'inspect')
        # Rasters of different variables (TEMP_2020, PRCP_2020 ...) are not one series: each panel gets its
        # own stretched colour bar; a period series (habitat_2000, habitat_2010 ...) keeps one classification.
        variables={re.sub(r'[_\-\s]*(19|20)\d{2}$','',Path(p).stem).lower() for p in paths}
        different=not fields and len(variables)>1 and all(d['kind']=='raster' for d in facts['datasets'])
        spec={'datasets':paths,'kinds':[d['kind'] for d in facts['datasets']],'titles':titles,'layer_names':titles,'legend_title':legend_title,
              'national':args.get('national',facts['national']),'name':name,'folder':str(folder),'basemap':args.get('basemap','topo')}
        spec.update({k:args[k] for k in ('classes','breaks','colors','min','max','unique_values','fields','styles','legend_titles','panel_colors','class_labels','projection_wkid') if k in args})
        spec['english']=bool(args.get('english'))
        spec.update({k:args[k] for k in ('north_arrow','north_arrow_size') if args.get(k)})
        # Panels showing different variables (or styles) each need their own legend.
        spec['per_panel_legends']=bool(fields and len({(f,(args.get('styles') or [None]*len(paths))[i]) for i,f in enumerate(fields)})>1) or bool(args.get('legend_titles') and len(set(args['legend_titles']))>1) or different or bool(args.get('separate_legends'))
        if args.get('shared_classification'):
            if fields or not args.get('breaks') or not args.get('class_labels'):
                raise ValueError('shared_classification requires raster breaks and class_labels')
            if len(args['class_labels']) != len(args['breaks'])-1:
                raise ValueError('class_labels must match breaks')
            spec['per_panel_legends']=False
        if spec['per_panel_legends'] and not fields and not args.get('legend_titles'):
            spec['legend_titles']=['']*len(paths)  # the panel title names the variable; the bar needs no heading
        if args.get('columns'):spec['columns']=int(args['columns'])
        outline=args.get('outline',clip_to)
        if outline:spec['outline']=outline
        if fields:
            styles=[figure.style_for(f,(args.get('styles') or [None]*len(paths))[i]) if f else None for i,f in enumerate(fields)]
            spec['legend_chinese']=[s in ('hotspot','lisa') and not spec['english'] for s in styles]
            if 'graduated' in styles:
                prepared=stage(spec,'prepare')
                spec.update(datasets=prepared['datasets'],fields=prepared['fields'],class_tables={str(k):v for k,v in prepared['class_tables'].items()})
        spec['maps']=stage(spec,'maps')['maps']
        for uri,plan in zip(spec['maps'],figure.layer_plan(spec,lib)):
            for item in plan:
                check();event('operation','ADD >> '+Path(item['path']).name)
                add_planned(uri,item);changes+=1
        styled=stage(spec,'style');spec['labels']=styled.get('labels')
        built=stage(spec,'layout')
        assemble(built['layout'])
        helper=str(ROOT/'scripts/builtin_layout.py')
        code=f"import importlib.util,sys\nsys.path.insert(0,{str(ROOT/'scripts')!r})\nmodule_spec=importlib.util.spec_from_file_location('automatic_layout',{helper!r})\nhelper=importlib.util.module_from_spec(module_spec);module_spec.loader.exec_module(helper)\nhelper.preview({str(folder)!r},{built['layout']!r})"
        shot=bridge('python',timeout_seconds=600,code=code)
        if shot.get('ok'):built['checks']['preview']=shot['value']['preview']
        bridge('save_project')
        return {'folder':str(folder),'inspection':facts,'styling':styled,'basemap':basemap_report(),'project_saved':True,**built}
    def coverage_analysis(args):
        nonlocal changes
        if 'r_report' in args and not isinstance(args['r_report'], bool):
            raise ValueError('r_report 须为 true 或 false。')
        check()
        current = bridge('status')
        if current['project'] != project:
            raise Fatal('活动工程已改变，已停止覆盖统计。')
        map_uri = args.get('map_uri') or current.get('map_uri')
        if not map_uri:
            raise ValueError('请先打开目标地图。')
        if current.get('map_uri') != map_uri:
            bridge('open_map', map_uri=map_uri, timeout_seconds=60)
        from uuid import uuid4
        folder = Path(output_root(config)) / ('coverage_' + uuid4().hex[:12])
        helper = str(ROOT / 'scripts' / 'coverage_analysis.py')
        load = (
            "import importlib.util\n"
            f"module_spec=importlib.util.spec_from_file_location('automatic_coverage',{helper!r})\n"
            "module=importlib.util.module_from_spec(module_spec);module_spec.loader.exec_module(module)\n"
        )
        event('operation', '覆盖统计：' + str(folder))
        write(job / 'coverage-output.json', {'folder': str(folder), 'map_uri': map_uri})
        result = bridge('python', timeout_seconds=1800, code=load + f"module.run({args!r},{str(folder)!r})")
        if not result.get('ok'):
            raise RuntimeError('覆盖统计失败：' + str(result.get('error', result)))
        value = result['value']
        check()
        if bridge('status')['project'] != project:
            raise Fatal('活动工程已改变。统计结果保存在 ' + str(folder))
        layer = bridge('add_layer', timeout_seconds=120, map_uri=map_uri,
                       path=value['ranges'], name='影响范围')
        changes += 1
        if value['unique_facilities']:
            bridge('add_layer', timeout_seconds=120, map_uri=map_uri,
                   path=value['facilities'], name='命中设施')
            changes += 1
        zoomed = soft('zoom', layer_uri=layer['layer_uri'])
        soft('redraw')
        saved = bridge('save_project')
        value['project_saved'] = saved.get('saved') is True
        if zoomed and zoomed.get('zoom_completed'):
            output = str(folder / '地图预览.png')
            try:
                preview = bridge('python', timeout_seconds=120, code=load + f"module.preview({map_uri!r},{output!r})")
                if preview.get('ok'):
                    value['preview'] = preview['value']
                else:
                    value['preview_warning'] = preview.get('error', '地图预览导出失败。')
            except Exception as exc:
                value['preview_warning'] = str(exc)
        else:
            value['preview_warning'] = '未确认地图缩放，跳过预览。'
        if args.get('r_report'):
            check()
            event('operation', 'R：生成覆盖统计图')
            from coverage_report import render
            from subprocess import TimeoutExpired
            try:
                value['r_report'] = {'status': 'completed', **render(value)}
            except (OSError, ValueError, RuntimeError, TimeoutExpired) as exc:
                value['r_report'] = {'status': 'unavailable' if isinstance(exc, FileNotFoundError) else 'failed',
                                     'message': str(exc)}
        write(folder / 'analysis.json', value)
        return value

    def execute(op,args):
        nonlocal changes
        if op=='library':value=library(config,args.get('query',''))
        elif op=='builtin_plan':
            from builtin_resources import plan as builtin_plan
            from admin_catalog import AmbiguousRegion
            previous=read(job/'builtin-recipe.json') if (job/'builtin-recipe.json').exists() else None
            if previous is not None:(job/'builtin-recipe.json').unlink()
            try:
                value=builtin_plan(library(config)['root'],args['region'],args.get('year',2023),**{k:args[k] for k in ('level','province','city','county','code','boundary_only','display_cell_m','landcover') if k in args});write(job/'builtin-recipe.json',value)
                if previous is not None and previous!=value and (job/'builtin-display.json').exists():
                    # A different recipe needs its own task folder; keep the map.
                    state=read(job/'builtin-display.json');state.pop('folder',None);write(job/'builtin-display.json',state)
            except AmbiguousRegion as exc:value={'ok':False,'needs_clarification':True,'candidates':exc.candidates,'error':str(exc)}
            except (ValueError,FileNotFoundError) as exc:value={'ok':False,'requires_targeted_inspection':True,'error':str(exc)}
        elif op=='builtin_run':value=builtin_run(args)
        elif op=='builtin_layout':value=builtin_layout(args)
        elif op=='builtin_figure':value=builtin_figure(args)
        elif op=='coverage_analysis':value=coverage_analysis(args)
        elif op=='builtin_process':
            if 'step' not in args:raise ValueError('builtin_process 需要 step；整套流程请用 builtin_run')
            value=run_step(*builtin_target(args),args['step'])
        elif op=='template_inspect':
            from template_library import inspect,available
            try:value=inspect(args['template_id'])
            except (ValueError,FileNotFoundError) as exc:value={'ok':False,'read_only':True,'recoverable':True,'error':str(exc),'available_templates':available()}
        elif op=='template_prepare':
            from template_library import prepare
            value=prepare(args['template_id'],args['frames'],job,args.get('layout_name','Research area'))
        elif op=='dataset_inspect':
            # Keep metadata failures recoverable and separate from uncertain mutations.
            helper=str(ROOT/'scripts/dataset_inspection.py')
            code=f"import importlib.util\nspec=importlib.util.spec_from_file_location('automatic_dataset_inspection',{helper!r})\nhelper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)\nhelper.inspect_dataset({args['path']!r},{max(0,min(int(args.get('sample_rows',0)),40))})"
            try:
                response=bridge('python',timeout_seconds=180,code=code)
                value=response.get('value',response) if response.get('ok') else response
            except Exception as exc:value={'ok':False,'path':args['path'],'error':str(exc),'read_only':True}
        else:
            if op=='python' and re.search(r'\.(addDataFromPath|addLayer|addLayerToGroup)\s*\(',args.get('code','')):
                raise ValueError('python 中不能添加图层（会导致 Pro 崩溃）；改用 add_layer {map_uri,path,...}。代码未执行。')
            roots=task_roots(args.get('code','')) if op=='python' else []
            before=snapshot(roots) if roots else None
            if op=='python':write(job/'pending-operation.json',{'op':op,'state':'submitted','code':args.get('code','')})
            if op in ('redraw','zoom','zoom_extent','open_map','open_layout'):
                value=soft(op,**args) or {'skipped':'Pro was busy; display-only step skipped, nothing changed'}
            elif op=='add_layer' and args.get('hollow'):
                # A study-area boundary over rasters must be an outline only: a default filled polygon on top hides everything.
                hollow=args.pop('hollow');value=bridge(op,timeout_seconds=60,**args)
                helper=str(ROOT/'scripts/builtin_layout.py');rgb=list(hollow) if isinstance(hollow,list) else [40,40,40]
                code='\n'.join(["import importlib.util,sys,arcpy",f"sys.path.insert(0,{str(ROOT/'scripts')!r})",
                    f"module_spec=importlib.util.spec_from_file_location('automatic_layout',{helper!r})",
                    "L=importlib.util.module_from_spec(module_spec);module_spec.loader.exec_module(L)",
                    f"m=[x for x in arcpy.mp.ArcGISProject('CURRENT').listMaps() if x.URI=={args.get('map_uri')!r}][0]",
                    f"layer=[x for x in m.listLayers() if x.name=={value.get('name')!r}][0]",
                    f"L._vb()._polygon(layer,None,{tuple(rgb)!r},1.2)","'outline'"])
                styled=bridge('python',timeout_seconds=120,code=code)
                if isinstance(value,dict):value=dict(value,hollow=styled.get('value',styled))
            else:value=bridge(op,timeout_seconds=1800 if op=='python' else 60,**args)
            if op=='python':write(job/'pending-operation.json',{'op':op,'state':'completed'})
            if isinstance(value,dict) and value.get('ok') is False:raise RuntimeError('ArcPy 操作失败：'+str(value.get('error',value))[:1200])
            if before is not None and isinstance(value,dict):value=dict(value,host_displayed=show_new(roots,before))
            if op not in READ_ONLY:
                changes+=1
                if changes%5==0:bridge('save_project')
                time.sleep(.7)
        return value
    try:
        state=bridge('progress',action='status')
        if state.get('state')=='running':raise RuntimeError('Pro 正在为 %s 执行“%s”：同一时间只能运行一个任务，等它结束再发送。'%(state.get('client') or '另一个 AI',state.get('title') or '任务'))
        bridge('progress',action='begin',task_id=task,title=request['message'][:60],steps=['处理对话请求']);started=True
        bridge('progress',action='update',task_id=task,step_index=0,state='running',message='正在执行')
        project=bridge('status')['project']
        conversation.ensure_meta(request['message'],project)
        messages.append({'role':'user','content':'Live project and inventory: '+json.dumps({'project':project,'inventory':cap(bridge('inventory'))},ensure_ascii=False)})
        context=conversation.data.get('context') or {}
        if context and context.get('project')==project:
            # Follow-up ("继续"/"自己修"): resume the earlier task of this conversation instead of rediscovering it.
            if context.get('recipe'):write(job/'builtin-recipe.json',context['recipe'])
            if context.get('map_uri') and context.get('folder'):write(job/'builtin-display.json',{'map_uri':context['map_uri'],'folder':context['folder'],'initialized':True})
            messages.append({'role':'user','content':'Saved state of the previous request in this conversation. If the user continues, fixes or refers to it, resume it: reuse the same folder and map; completed builtin steps are checkpointed and reused, not recomputed; its recipe is preloaded, so builtin_run/builtin_process work without builtin_plan for the same region. For an unrelated new request call builtin_plan, which starts a new folder: '+json.dumps({k:context.get(k) for k in ('request','error','map_uri','folder','last_results')},ensure_ascii=False)})
        failed_turns=0
        for turn in range(40):
            check();event('status','等待 Agent 的操作')
            provider_start=time.perf_counter()
            plan=ask_provider(provider,config,messages,job,event,session);event('timing','MODEL << %.2f s'%(time.perf_counter()-provider_start));check()
            if plan['reply']:event('assistant',plan['reply'])
            messages.append({'role':'assistant','content':json.dumps(plan,ensure_ascii=False)})
            if not plan['calls']:
                if changes:bridge('save_project')
                bridge('progress',action='update',task_id=task,step_index=0,state='done',message='请求处理完成')
                bridge('progress',action='finish',task_id=task,message='完成 · 页面保持打开')
                write(job/'result.json',{'ok':True,'reply':plan['reply'],'changes':changes});remember();return
            results=[];failure=None
            for index,call in enumerate(plan['calls']):
                check();op=call['op'];args=json.loads(call['args_json'])
                if bridge('status')['project']!=project:raise Fatal('活动工程已改变，已停止以避免改错工程。')
                event('operation',op);bridge('progress',action='log',task_id=task,message='AGENT >> '+op)
                try:value=execute(op,args)
                except (InterruptedError,Fatal):raise
                except Exception as exc:
                    message=str(exc)
                    # A timeout may still be running inside Pro: stop rather than issue more work.
                    if isinstance(exc,TimeoutError) or any(x in message for x in BRIDGE_DOWN):raise
                    mutation=op not in READ_ONLY|{'library','template_inspect'}
                    failure=message
                    results.append({'op':op,'args':args,'ok':False,'error':message[:2000],
                        'state':'May have partially applied. Inspect actual Pro/files state (status, inventory, dataset_inspect or read-only python) before any retry; never blindly repeat.' if mutation else 'Read-only; nothing changed.',
                        'skipped_calls':[c['op'] for c in plan['calls'][index+1:]]})
                    event('assistant','⚠ '+op+' 出错，正在根据错误自动修正：'+message.splitlines()[0][:240] if message else op)
                    bridge('progress',action='log',task_id=task,message='ERROR << '+op+': '+message[:300])
                    break
                results.append({'op':op,'result':cap(value)})
            last_results=results
            if failure:
                failed_turns+=1
                if failed_turns>=MAX_FAILED_TURNS:raise RuntimeError('连续 %d 轮操作出错，已停止，避免反复修改。最后错误：%s'%(failed_turns,failure[:800]))
                messages.append({'role':'user','content':'Actual results (an operation FAILED; later calls in that batch were NOT executed). Diagnose from the error, adjust the arguments or approach, and continue the user task. Do not repeat the identical failing call: '+json.dumps(results,ensure_ascii=False,default=str)})
                continue
            failed_turns=0
            messages.append({'role':'user','content':'Actual results: '+json.dumps(results,ensure_ascii=False,default=str)})
        raise RuntimeError('达到本轮 40 次模型调用上限；已停止后续操作，请查看当前结果后继续。')
    except Exception as exc:
        # Never retry an uncertain mutation. Report incomplete status instead of success.
        message=str(exc)
        if isinstance(exc,InterruptedError) and changes:
            try:bridge('save_project')
            except Exception:message+=' 当前保存未确认，请在 Pro 中检查。'
        if started:
            try:bridge('progress',action='cancel',task_id=task,message=message[:500])
            except Exception:pass
        event('error',message);write(job/'result.json',{'ok':False,'reply':message,'changes':changes});remember(message)
        raise

