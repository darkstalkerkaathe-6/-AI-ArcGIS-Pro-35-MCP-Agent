"""Build an editable three-panel research map using real local data and learned grid style.

Run with ArcGIS Pro's Python. Original datasets and source projects are read only.
"""
import argparse
import copy
import datetime
import json
import math
import subprocess
import sys
from pathlib import Path
import arcpy
from cartography_style import polish_layout
from project_resources import ensure_resources

ROOT = Path(__file__).resolve().parent.parent
_PALETTES=json.loads((ROOT/'assets/cartography-profile.json').read_text(encoding='utf-8'))['default_palettes']
DEM_COLORS = [tuple(c) for c in _PALETTES['dem']['colors_rgb']]
LANDCOVER = {int(k):(v['label'],tuple(v['rgb'])) for k,v in _PALETTES['clcd'].items()}


def rgb(values, alpha=100):
    return {'RGB':list(values)+[alpha]}


def rectangle(x,y,width,height):
    return arcpy.Polygon(arcpy.Array([arcpy.Point(x,y),arcpy.Point(x,y+height),
        arcpy.Point(x+width,y+height),arcpy.Point(x+width,y),arcpy.Point(x,y)]))


def add(map_, path, name):
    layer = map_.addDataFromPath(str(path))
    layer.name = name
    return layer


def polygon_style(layer, fill=None, outline=(70,70,70), width=0.7):
    sym=layer.symbology
    sym.updateRenderer('SimpleRenderer')
    sym.renderer.symbol.color=rgb(fill or (255,255,255),100 if fill else 0)
    sym.renderer.symbol.outlineColor=rgb(outline)
    sym.renderer.symbol.outlineWidth=width
    layer.symbology=sym


def line_style(layer,color,width):
    if getattr(arcpy.Describe(layer),'shapeType',None)=='Polygon':
        polygon_style(layer,None,color,width)
        return
    sym=layer.symbology
    sym.renderer.symbol.color=rgb(color)
    sym.renderer.symbol.width=width
    layer.symbology=sym


def text(project,layout,value,x,y,size=9,bold=False,name=None):
    return project.createTextElement(layout, arcpy.Point(x,y), 'POINT', value,
        size, 'Times New Roman','Bold' if bold else 'Regular',name=name or value)


def set_text_symbols(obj,size):
    """Adjust only CIM text objects, leaving geometry/units untouched."""
    if isinstance(obj,(str,int,float,bool,type(None))): return
    if isinstance(obj,list):
        for value in obj: set_text_symbols(value,size)
        return
    if obj.__class__.__name__=='CIMTextSymbol':
        obj.height=size
        obj.fontFamilyName='Times New Roman'
    if hasattr(obj,'__dict__'):
        for value in obj.__dict__.values():
            if not isinstance(value,(property,type)): set_text_symbols(value,size)


def learned_grid(project,frame,reference,interval):
    grid=None
    if hasattr(frame,'addGrid'):
        styles=project.listStyleItems('ArcGIS 2D','GRID')
        style=next((s for s in styles if '黑色水平标注经纬网' in s.name or 'Black Horizontal Label Graticule' in s.name),None)
        if style:
            frame.addGrid(style)
            grid=frame.getDefinition('V3').grids[0]
    for layout in reference.listLayouts():
        for source in layout.listElements('MAPFRAME_ELEMENT'):
            source_grids=getattr(source.getDefinition('V3'),'grids',None)
            if source_grids and grid is None:
                grid=copy.deepcopy(source_grids[0])
                break
        if grid: break
    if grid is None: raise RuntimeError('Reference project contains no reusable graticule.')
    grid.name='Study_Graticule'
    grid.isAutoScaled=False
    major_ticks=set()
    filtered=[]
    for line in grid.gridLines:
        if line.elementType=='Tick':
            if line.gridLineOrientation in major_ticks: continue
            major_ticks.add(line.gridLineOrientation)
        if getattr(line,'pattern',None): line.pattern.interval=interval
        for tick_name in ('fromTick','toTick'):
            tick=getattr(line,tick_name,None)
            if not tick: continue
            if tick_name=='toTick': tick.isVisible=False
            endpoint=getattr(tick,'gridEndpoint',None)
            if endpoint and getattr(endpoint,'gridLabelTemplate',None):
                direction='N' if line.gridLineOrientation=='EastWest' else 'E'
                endpoint.gridLabelTemplate.dynamicStringTemplate='<dyn type="grid" units="dms" decimalPlaces="0" showDirections="False" showZeroMinutes="False" showZeroSeconds="False"/>'+direction
                endpoint.drawLabelsParallel=line.gridLineOrientation=='EastWest'
                endpoint.offset=1.2
        filtered.append(line)
    grid.gridLines=filtered
    set_text_symbols(grid,7)
    cim=frame.getDefinition('V3')
    cim.grids=[grid]
    frame.setDefinition(cim)


def surround(project,layout,frame,x,y,width,division_km):
    arrows=project.listStyleItems('ArcGIS 2D','NORTH_ARROW')
    arrow=layout.createMapSurroundElement(arcpy.Point(x+width-7,y+119),'NORTH_ARROW',frame,arrows[0] if arrows else None,frame.name+'_North')
    arrow.elementWidth=5
    styles=project.listStyleItems('ArcGIS 2D','SCALE_BAR')
    chosen=next((s for s in styles if '黑白相间比例尺 1' in s.name),styles[0] if styles else None)
    bar=layout.createMapSurroundElement(rectangle(x+4,y+4,33,3),'SCALE_BAR',frame,chosen,frame.name+'_Scale')
    cim=bar.getDefinition('V3')
    # Set a unit object cloned from a known, linked kilometer scale bar.
    cim.division=division_km
    cim.fittingStrategy='AdjustFrame'
    cim.divisions=2
    cim.divisionsBeforeZero=0
    cim.subdivisions=1
    cim.unitLabel='km'
    set_text_symbols(cim,7)
    bar.setDefinition(cim)
    return bar


def frame(project,layout,map_,name,x,y,w,h,target,reference,interval):
    mf=layout.createMapFrame(rectangle(x,y,w,h),map_,name)
    mf.camera.setExtent(mf.getLayerExtent(target,False,True))
    mf.camera.scale*=1.10
    learned_grid(project,mf,reference,interval)
    return mf


def legend(project,layout,frame_,layer,x,y,w,h,title,columns=2):
    leg=layout.createMapSurroundElement(rectangle(x,y,w,h),'LEGEND',frame_,None,title+'_Legend')
    leg.title=title
    leg.fittingStrategy='AdjustFontSize'
    leg.columnCount=columns
    for item in list(leg.items):
        if item.name!=layer.name: leg.removeItem(item)
    cim=leg.getDefinition('V3')
    cim.showTitle=True
    cim.autoAdd=False
    for item in cim.items:
        item.showLayerName=False
        item.showHeading=False
        item.patchWidth=10
        item.patchHeight=6
    set_text_symbols(cim,7)
    if getattr(cim,'titleSymbol',None): cim.titleSymbol.symbol.height=8
    leg.setDefinition(cim)
    return leg


def build(config,base_project,output_dir):
    output_dir=Path(output_dir).resolve()
    output_dir.mkdir(parents=True,exist_ok=False)
    def checkpoint(stage):
        print(stage,flush=True)
        with (output_dir/'progress.log').open('a',encoding='utf-8') as stream: stream.write(stage+'\n')
    report={'region':config['name'],'sources':config,'warnings':[],'source_access_policy':'read-only inputs; new output project'}
    for key in ['boundary','cities','dem','landcover','provinces']:
        if not arcpy.Exists(config[key]): raise FileNotFoundError(config[key])
    lc_sr=arcpy.Describe(config['landcover']).spatialReference
    report['landcover_crs']={'name':lc_sr.name,'type':lc_sr.type,'wkt':lc_sr.exportToString()}
    if lc_sr.type=='Unknown' or not lc_sr.exportToString().startswith(('PROJCS','GEOGCS')):
        raise ValueError('Landcover CRS is undefined. Supply verified projection metadata before building.')
    if lc_sr.name.lower()=='unknown':
        report['warnings'].append('Landcover CRS has the name unknown, but contains a valid projected WKT; parameters were used instead of the name.')
    project_path=output_dir/(config['name']+'_automated.aprx')
    source=arcpy.mp.ArcGISProject(str(base_project))
    source.saveACopy(str(project_path))
    del source
    project=arcpy.mp.ArcGISProject(str(project_path))
    original_maps=list(project.listMaps())
    original_layouts=list(project.listLayouts())
    reference=arcpy.mp.ArcGISProject(config['reference_project'])
    report['project_defaults']=ensure_resources(project,output_dir)
    gdb=str(output_dir/'study.gdb')
    target_sr=arcpy.SpatialReference(config.get('projected_wkid',102012))
    report['map_projection']=target_sr.name
    arcpy.env.addOutputsToMap=False
    arcpy.env.overwriteOutput=False
    for key,resampling in [('dem','BILINEAR'),('landcover','NEAREST')]:
        output=gdb+'/'+key
        arcpy.management.ProjectRaster(config[key],output,target_sr,resampling,config.get('raster_cell_m',300))
        report[key+'_display_raster']=output
        print('Prepared '+key,flush=True)
    shade_available=False
    shade_path=str(output_dir/'hillshade.tif')
    if arcpy.CheckExtension('3D')=='Available':
        process=subprocess.run([sys.executable,str(Path(__file__).with_name('create_hillshade.py')),gdb+'/dem',shade_path],
            stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW,
            capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
        (output_dir/'hillshade.log').write_text(process.stdout+'\n'+process.stderr,encoding='utf-8')
        if process.returncode:
            raise RuntimeError('Hillshade worker failed/crashed; partial rasters are not accepted. Inspect hillshade.log and ESRI/ErrorReports.')
        shade_available=arcpy.Exists(shade_path)
        if shade_available:
            raster=arcpy.Raster(shade_path)
            shade_available=raster.width>0 and raster.height>0 and raster.minimum is not None and raster.maximum>raster.minimum
            report['hillshade_validation']={'return_code':process.returncode,'width':raster.width,'height':raster.height,'minimum':raster.minimum,'maximum':raster.maximum,'valid':shade_available}
        if not shade_available: report['warnings'].append('Hillshade preprocessing failed; see hillshade.log. Elevation colors remain available.')
    checkpoint('Preprocessed hillshade: '+str(shade_available))
    # Keep an existing map alive while allocating new maps/layouts. Deleting the
    # last item first caused a reused URI to be serialized with the wrong type.
    locator=original_maps[0] if original_maps else project.createMap('Locator','MAP')
    locator.name='Locator'
    relief=project.createMap('Relief','MAP')
    land=project.createMap('Land_cover','MAP')
    checkpoint('Created maps')
    for m in (locator,relief,land):
        for layer in list(m.listLayers()): m.removeLayer(layer)
        m.spatialReference=target_sr
    provinces=add(locator,config['provinces'],'Province boundaries')
    polygon_style(provinces,(246,246,239),(130,135,139),0.35)
    highlighted=add(locator,config['boundary'],'Study area')
    polygon_style(highlighted,(218,126,62),(88,66,48),0.75)
    for key in ['national_boundary','maritime_line']:
        if config.get(key) and arcpy.Exists(config[key]):
            line_style(add(locator,config[key],key.replace('_',' ')),(70,74,76),0.55)
    locator.moveLayer(locator.listLayers()[0],highlighted,'BEFORE')
    checkpoint('Styled locator')
    dem=add(relief,gdb+'/dem','Elevation (m)')
    sym=dem.symbology
    sym.updateColorizer('RasterClassifyColorizer')
    sym.colorizer.classificationMethod='NaturalBreaks'
    sym.colorizer.breakCount=len(DEM_COLORS)
    breaks=[]
    lower=sym.colorizer.lowerBound
    for item,color in zip(sym.colorizer.classBreaks,DEM_COLORS):
        item.color=rgb(color)
        item.label=f'{round(lower):,}–{round(item.upperBound):,}'
        breaks.append({'minimum':lower,'maximum':item.upperBound,'color':color,'label':item.label})
        lower=item.upperBound
    dem.symbology=sym
    checkpoint('Styled DEM')
    report['elevation_classes']=breaks
    if shade_available:
        hill=add(relief,shade_path,'Hillshade')
        hill.transparency=76
    checkpoint('Built hillshade')
    cover=add(land,gdb+'/landcover','Land cover')
    sym=cover.symbology
    sym.updateColorizer('RasterUniqueValueColorizer')
    seen=[]
    for group in sym.colorizer.groups:
        for item in group.items:
            code=int(item.values[0][0])
            if code not in LANDCOVER: raise ValueError('Unexpected CLCD class '+str(code))
            label,color=LANDCOVER[code]
            item.label=label
            item.color=rgb(color)
            seen.append({'value':code,'label':label,'color':color})
    cover.symbology=sym
    checkpoint('Styled land cover')
    report['landcover_classes']=seen
    targets=[]
    for m in (relief,land):
        border=add(m,config['boundary'],'Study boundary')
        polygon_style(border,None,(49,56,61),1.0)
        cities=add(m,config['cities'],'City boundaries')
        polygon_style(cities,None,(87,93,94),0.45)
        field=config.get('city_label_field')
        if field:
            labelclass=cities.listLabelClasses()[0]
            labelclass.expression='$feature.'+field
            c=labelclass.getDefinition('V3')
            c.expressionEngine='Arcade'
            c.textSymbol.symbol.height=8
            c.textSymbol.symbol.fontFamilyName=config.get('font','Times New Roman')
            c.textSymbol.symbol.fontStyleName='Bold'
            # Plain text, no white halo (owner's standard since 2026-11-02).
            c.textSymbol.symbol.haloSymbol=None
            c.textSymbol.symbol.haloSize=0
            labelclass.setDefinition(c)
            cities.showLabels=True
        targets.append(border)
    checkpoint('Styled boundaries and labels')
    layout=project.createLayout(320,180,'MILLIMETER',config.get('layout_name','Study_Area'))
    for old in original_layouts: project.deleteItem(old)
    for old in original_maps[1:]: project.deleteItem(old)
    mf0=frame(project,layout,locator,'Locator_Frame',8,105,80,58,provinces,reference,20)
    china_extent=arcpy.Extent(73,17,136,55,spatial_reference=arcpy.SpatialReference(4326)).polygon.projectAs(target_sr).extent
    mf0.camera.setExtent(china_extent)
    mf0.camera.scale*=1.04
    sea=layout.createMapFrame(rectangle(68,107,18,22),locator,'Sea_Inset')
    sea.camera.setExtent(arcpy.Extent(109,0,125,25,spatial_reference=arcpy.SpatialReference(4326)).polygon.projectAs(target_sr).extent)
    text(project,layout,config['name']+', China',10,92,9,True,'Locator_Caption')
    mf1=frame(project,layout,relief,'Relief_Frame',102,19,98,144,targets[0],reference,2)
    mf2=frame(project,layout,land,'Landcover_Frame',214,19,98,144,targets[1],reference,2)
    # Same extent/scale for side-by-side regional comparisons.
    mf2.camera.setExtent(mf1.camera.getExtent())
    checkpoint('Created layout and graticules')
    for x,value in [(8,'(a) Location'),(102,'(b) Elevation'),(214,'(c) Land cover')]:
        text(project,layout,value,x,170,11,True)
    text(project,layout,config['name']+' study area',8,176,10,True,'Study_Title')
    # Kilometer units cloned from the reference project, preserving physical linkage.
    reference_bar=next(e for l in reference.listLayouts() for e in l.listElements('MAPSURROUND_ELEMENT') if hasattr(e.getDefinition('V3'),'division'))
    for mf,x in [(mf1,102),(mf2,214)]:
        bar=surround(project,layout,mf,x,19,98,50)
        cim=bar.getDefinition('V3'); cim.units=copy.deepcopy(reference_bar.getDefinition('V3').units); cim.division=50; cim.fittingStrategy='AdjustFrame'; bar.setDefinition(cim)
    dem_legend=legend(project,layout,mf1,dem,9,47,78,26,'Elevation (m)',2)
    cover_legend=legend(project,layout,mf2,cover,9,11,78,31,'Land cover',2)
    text(project,layout,'Boundary / city units: supplied vector data; terrain: supplied NASA DEM; land cover: CLCD '+str(config.get('landcover_year','')),8,4,6,name='Data_Credits')
    polish_layout(project,layout,config)
    report['legend_overflow']={e.name:e.isOverflowing for e in [dem_legend,cover_legend]}
    report['maps']=[{'name':m.name,'uri':m.URI,'layers':len(m.listLayers())} for m in project.listMaps()]
    report['layout']={'name':layout.name,'width':layout.pageWidth,'height':layout.pageHeight,'units':layout.pageUnits,'frames':4,'elements':len(layout.listElements())}
    report['project']=str(project_path)
    checkpoint('Created map surrounds and legends')
    project.save()
    layout.exportToPAGX(str(output_dir/'study_layout.pagx'))
    if not any(l.name==layout.name for l in project.listLayouts()):
        project.importDocument(str(output_dir/'study_layout.pagx'),include_layout=True,reuse_existing_maps=True)
        project.save()
    layout.exportToPNG(str(output_dir/'preview.png'),resolution=140)
    print('Exported preview',flush=True)
    layout.exportToPDF(str(output_dir/'study_map.pdf'),resolution=config.get('dpi',300),embed_fonts=True)
    project.save()
    report['outputs']={'preview':str(output_dir/'preview.png'),'pdf':str(output_dir/'study_map.pdf'),'layout_template':str(output_dir/'study_layout.pagx')}
    report['generated_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
    (output_dir/'build-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'project':str(project_path),'outputs':report['outputs'],'legend_overflow':report['legend_overflow']},ensure_ascii=True),flush=True)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',required=True)
    parser.add_argument('--base-project',required=True)
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    try:
        report=build(json.loads(Path(args.config).read_text(encoding='utf-8')),args.base_project,args.output)
        # Exit this process before reopening: ArcPy holds the APRX write lock
        # through map/layout references even after the project variable is deleted.
        # The MCP coordinator launches finalize_study_map.py after process exit.
    except BaseException:
        import traceback
        detail=traceback.format_exc()
        print(detail,flush=True)
        out=Path(args.output)
        if out.exists(): (out/'error.txt').write_text(detail,encoding='utf-8')
        raise
