"""Compact recipes for the user-approved, fixed resource pack; no ArcPy scans."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def signature(path):
    p=Path(path)
    paths=[p]
    if p.suffix.lower()=='.shp':paths=[p.with_suffix(s) for s in ('.shp','.shx','.dbf','.prj')]
    return {x.name:[x.stat().st_size,x.stat().st_mtime_ns] for x in paths}
def same_signature(current,recorded):
    """Compare by file sizes only: copying or unzipping the delivered resource pack changes modification
    times on the user's computer, while a replaced or edited dataset changes its size."""
    return set(current)==set(recorded) and all(current[k][0]==recorded[k][0] for k in current)
def catalog(root):
    root=Path(root);meta=json.loads((ROOT/'assets/resource-metadata.json').read_text(encoding='utf-8'))
    fingerprints=json.loads((ROOT/'assets/builtin-fingerprints.json').read_text(encoding='utf-8'))
    return root,meta,fingerprints
def _province_plan(root,region,year=2023):
    root,meta,fingerprints=catalog(root);region=region.strip()
    def normalize(s):
        for suffix in ('维吾尔自治区','壮族自治区','回族自治区','自治区','省','市'):s=s.removesuffix(suffix)
        return s
    choices=[d for d in meta['datasets'] if d['path'].startswith('全国分省dem') and normalize(Path(d['path']).name.split('_DEM')[0])==normalize(region)]
    if len(choices)!=1:raise ValueError('内置省级配方未找到唯一匹配；市县请定位上级省，不要猜测路径。')
    dem=choices[0];region=Path(dem['path']).name.split('_DEM')[0]
    paths={'dem':dem['path'],'cover':f'土地利用/CLCD_v01_{int(year)}_albert.tif','province':'行政区划/2.省/省.shp','city':'行政区划/3.市/市.shp','base':'底图/World Topographic Map - No Labels.lyrx','hillshade':'底图/World Hillshade.lyrx'}
    resolved={}
    for key,rel in paths.items():
        rel=rel.replace('\\','/');p=root/rel
        if not p.exists() and rel in fingerprints['files']:
            # The large resource pack (DEM, land cover) is an optional separate download.
            raise ValueError(f'资源包未安装（缺少 {rel}）：研究区图需要单独下载的“Automatic ArcGISPro_资源包”。请告诉用户：把它解压到插件所在的同一位置后重新运行 手动安装\\安装.cmd，或在插件“设置”里选择资源包文件夹。不要用其他数据代替。')
        if rel not in fingerprints['files'] or not p.exists() or not same_signature(signature(p),fingerprints['files'][rel]):
            raise ValueError(f'内置资源已改变或尚未登记，需要仅检查该文件：{p}')
        resolved[key]=str(p)
    return {'recipe':'province-study-v1','region':region,'year':int(year),'sources':resolved,
        'verified_metadata_reused':True,'validation':'Only local size/mtime and required shapefile components checked; no repeated ArcPy scans',
        'selection':{'province_name_field':'省名','province_code_field':'省代码','city_name_field':'市名','city_parent_code_field':'省代码'},
        'projection_wkid':102012,'display_cell_m':300,
        'known_facts':['CLCD name unknown has valid WGS84 Albers WKT; do not redefine projection','DEM may have no RAT; no table scan needed','NoData 0 is recorded source metadata, not a reason for repeated source scans'],
        'sequence':['select_boundary','project_dem','clip_dem','window_cover','project_cover','clip_cover'],
        'instructions':'Use builtin_process for one step at a time. Reuse same folder and recipe for this task. Use 300 m display copies unless user explicitly requests original analysis resolution; report resolution. Show each completed output in the intended map before next step. Styling/layout follow the existing cartography profile. Never project the national CLCD at full resolution for a provincial map.'}

def plan(root,region,year=2023,level='province',province=None,city=None,county=None,code=None,boundary_only=False,display_cell_m=None,landcover=True):
    from admin_catalog import resolve,ALIASES
    level=ALIASES.get(level,level)
    if level=='province' and not boundary_only and not code:
        result=_province_plan(root,region,year)
        result.update(level='province')
        result['selection'].update(name=result['region'],feature_count=1)
    else:
        selected,source=resolve(root,region,level,province,city,county,code)
        if boundary_only:
            result={'recipe':'admin-boundary-v2','year':int(year),'sources':{},'projection_wkid':102012,'display_cell_m':None,'sequence':['select_boundary']}
        else:
            if not selected.get('province'):raise ValueError('乡镇所属县省未匹配；可先 boundary_only=true 提取边界，不猜测 DEM 来源')
            result=_province_plan(root,selected['province'],year)
            result['recipe']='admin-study-v2'
            if level!='province':
                result['sequence'].insert(1,'window_dem')
                result['display_cell_m']=100 if level=='city' else 30
        result.update(region=selected['name'],level=level,administration=selected,verified_metadata_reused=True)
        result['sources']['administrative']=str(Path(root)/source['path'])
        result['selection']={k:source[k] for k in ('name_field','code_field','code_is_text')}
        result['selection'].update(name=selected['name'],code=selected['code'],feature_count=selected['feature_count'])
        result['instructions']='Show administrative source, select exact code/name, extract, display, then style. Run sequence one step at a time. All output validation remains required. Lower-level rasters use a physical source window before projection. Unresolved administrative hierarchy must not be guessed.'
    if not landcover and not boundary_only:
        # Terrain-only figures (inset/pair templates) skip the three land-cover steps.
        result['sequence']=[s for s in result['sequence'] if not s.endswith('_cover')]
    if display_cell_m is not None:
        import math
        cell=float(display_cell_m)
        if not math.isfinite(cell) or cell<=0:raise ValueError('display_cell_m must be finite and positive')
        result['display_cell_m']=cell
    return result

def process(recipe,folder,step):
    """One deterministic, checkpointed ArcPy data step. Invoked inside Pro."""
    import arcpy
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    for name in ('processing','rasters','vectors','evidence'): (folder/name).mkdir(exist_ok=True)
    if step not in recipe['sequence']:raise ValueError('Unsupported built-in step')
    record=folder/'processing/builtin-state.json';state=json.loads(record.read_text(encoding='utf-8')) if record.exists() else {'recipe':recipe,'steps':{}}
    if state['recipe']!=recipe:raise ValueError('Recipe differs from existing task; use a new folder')
    if step in state['steps']:
        item=state['steps'][step]
        if arcpy.Exists(item['output']):return dict(item,reused=True)
        raise ValueError('Checkpoint output is missing; inspect before retrying')
    gdb=str(folder/'study.gdb');boundary=gdb+'/boundary';sr=arcpy.SpatialReference(recipe['projection_wkid']);cell=recipe['display_cell_m'];src=recipe['sources']
    outputs={'select_boundary':boundary,'window_dem':str(folder/'processing/dem_window.tif'),'project_dem':str(folder/'processing/dem_projected.tif'),'clip_dem':str(folder/'rasters/dem.tif'),'window_cover':str(folder/'processing/cover_window.tif'),'project_cover':str(folder/'processing/cover_projected.tif'),'clip_cover':str(folder/'rasters/cover.tif')}
    out=outputs[step]
    if arcpy.Exists(out) or Path(out).exists():raise ValueError('Uncheckpointed output exists; inspect partial result, do not overwrite: '+out)
    # Explicit environment avoids expensive inherited parallel/pyramid settings.
    with arcpy.EnvManager(overwriteOutput=False,addOutputsToMap=False,parallelProcessingFactor='0',compression='LZ77',pyramid='NONE'):
        if step=='select_boundary':
            if not arcpy.Exists(gdb):arcpy.management.CreateFileGDB(str(folder),'study.gdb')
            from admin_catalog import where_clause
            from uuid import uuid4
            admin=src.get('administrative',src.get('province'));selection=dict(recipe['selection'],name=recipe['region'])
            selected=arcpy.management.MakeFeatureLayer(admin,'builtin_admin_'+uuid4().hex,where_clause(arcpy,admin,selection));cities=None
            try:
                if int(arcpy.management.GetCount(selected)[0])!=selection.get('feature_count',1):raise ValueError('Administrative selection count differs from verified index')
                arcpy.management.Project(selected,boundary,sr)
                if recipe.get('level','province')=='province' and 'city' in src:
                    code=next(arcpy.da.SearchCursor(selected,['省代码']))[0]
                    cities=arcpy.management.MakeFeatureLayer(src['city'],'builtin_cities_'+uuid4().hex,arcpy.AddFieldDelimiters(src['city'],'省代码')+' = '+str(int(code)))
                    arcpy.management.Project(cities,gdb+'/cities',sr)
                arcpy.management.CopyFeatures(boundary,str(folder/'vectors/study_boundary.shp'))
            finally:
                arcpy.management.Delete(selected)
                if cities is not None:arcpy.management.Delete(cities)
        elif step=='project_dem':arcpy.management.ProjectRaster(outputs['window_dem'] if 'window_dem' in recipe['sequence'] else src['dem'],out,sr,'BILINEAR',cell)
        elif step in ('window_cover','window_dem'):
            raster=src['cover' if step=='window_cover' else 'dem'];description=arcpy.Describe(raster)
            with arcpy.da.SearchCursor(boundary,['SHAPE@']) as rows:
                shapes=[row[0].projectAs(description.spatialReference) for row in rows]
            bounds=[s.extent for s in shapes];r=arcpy.Raster(raster)
            padx=abs(r.meanCellWidth)*8;pady=abs(r.meanCellHeight)*8
            window=arcpy.Extent(min(e.XMin for e in bounds)-padx,min(e.YMin for e in bounds)-pady,max(e.XMax for e in bounds)+padx,max(e.YMax for e in bounds)+pady)
            # Inside Pro, Clip with a rectangle ignored the rectangle on the national CLCD and wrote the
            # full 161378x135079 raster (minutes, ERROR 999999). An extent environment on CopyRaster,
            # snapped to the source grid, reads only the window.
            with arcpy.EnvManager(extent=window,snapRaster=raster,outputCoordinateSystem=description.spatialReference):
                arcpy.management.CopyRaster(raster,out)
            r=arcpy.Raster(out)
            if step=='window_cover' and r.width>=arcpy.Raster(raster).width and r.height>=arcpy.Raster(raster).height:raise ValueError('Window extraction returned the full source extent; output kept for inspection: '+out)
        elif step=='project_cover':
            with arcpy.EnvManager(snapRaster=outputs['clip_dem']):arcpy.management.ProjectRaster(outputs['window_cover'],out,sr,'NEAREST',cell)
        # CLCD 0 is outside the classification: write it as NoData so it never becomes a legend class.
        else:arcpy.management.Clip(outputs['project_dem' if step=='clip_dem' else 'project_cover'],'#',out,boundary,'#' if step=='clip_dem' else '0','ClippingGeometry','NO_MAINTAIN_EXTENT')
        item={'output':out,'step':step,'reused':False}
        if step!='select_boundary':
            r=arcpy.Raster(out)
            if str(arcpy.management.GetRasterProperties(out,'ALLNODATA')[0])!='0':raise ValueError('Output is all NoData')
            geographic=r.spatialReference.type=='Geographic'
            item.update(width=r.width,height=r.height,cell_size=r.meanCellWidth,cell_units=r.spatialReference.angularUnitName if geographic else r.spatialReference.linearUnitName,cell_m=None if geographic else r.meanCellWidth,wkid=r.spatialReference.factoryCode)
        state['steps'][step]=item;tmp=record.with_suffix('.tmp');tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(record)
    return item
