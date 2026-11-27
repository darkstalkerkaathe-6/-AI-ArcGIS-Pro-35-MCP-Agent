"""Final layout QA and reusable variants for the study-area recipe."""
from pathlib import Path
import arcpy


def polish_layout(project,layout,config):
    if config.get('paper')=='A3':
        return apply_a3(project,layout,config)
    frames={f.name:f for f in layout.listElements('MAPFRAME_ELEMENT')}
    for name,x in [('Relief_Frame',102),('Landcover_Frame',210)]:
        frame=frames.get(name)
        if frame:
            frame.elementPositionX=x
            frame.elementWidth=94
    if 'Landcover_Frame' in frames:
        frames['Landcover_Frame'].camera.setExtent(frames['Relief_Frame'].camera.getExtent())
    for e in layout.listElements('TEXT_ELEMENT'):
        if e.text=='(c) Land cover': e.elementPositionX=210
        if e.text.startswith('Boundary / city units:'):
            e.name='Data_Credits'
            e.fontStyleName='Regular'
    for frame in frames.values():
        definition=frame.getDefinition('V3')
        for grid in getattr(definition,'grids',[]) or []:
            # Keep the live graticule labels/ticks, but do not draw across the data.
            grid.gridLines=[line for line in grid.gridLines if line.elementType!='Line']
        frame.setDefinition(definition)
    for e in layout.listElements('MAPSURROUND_ELEMENT'):
        definition=e.getDefinition('V3')
        if hasattr(definition,'division'):
            definition.labelFrequency='Divisions'
            definition.divisionsBeforeZero=0
            e.setDefinition(definition)
        if e.name.startswith('Landcover_Frame_'):
            # Absolute placement makes repeated finalization idempotent.
            e.elementPositionX=214 if hasattr(definition,'division') else 300.994
    locator=frames.get('Locator_Frame')
    if locator:
        definition=locator.getDefinition('V3')
        definition.grids=[]
        locator.setDefinition(definition)
        boundary=arcpy.Extent(73,15,136,55,spatial_reference=arcpy.SpatialReference(4326)).polygon
        extents=[]
        with arcpy.da.SearchCursor(config['provinces'],['SHAPE@']) as cursor:
            for (shape,) in cursor:
                part=shape.intersect(boundary,4)
                if part and part.pointCount:
                    extents.append(part.projectAs(locator.map.spatialReference).extent)
        if extents:
            extent=arcpy.Extent(min(e.XMin for e in extents),min(e.YMin for e in extents),
                max(e.XMax for e in extents),max(e.YMax for e in extents))
            locator.camera.setExtent(extent)
            locator.camera.scale*=1.06


def resize_text(obj,size):
    if isinstance(obj,(str,int,float,bool,type(None))): return
    if isinstance(obj,list):
        for v in obj: resize_text(v,size)
    elif hasattr(obj,'__dict__'):
        if obj.__class__.__name__=='CIMTextSymbol':
            obj.height=size
            obj.fontFamilyName='Times New Roman'
        for v in obj.__dict__.values():
            if not isinstance(v,(property,type)): resize_text(v,size)


def apply_a3(project,layout,config):
    """420 x 297 mm, physical point sizes; never shrink legends to fit."""
    layout.changePageSize(420,297,False)
    sizes={'graticule':22,'legend':22,'legend_title':24,'city':22,'panel':24,'title':26,'scale':22,'credits':20}
    sizes.update(config.get('font_sizes',{}))
    positions={'Locator_Frame':(8,184,120,90),'Sea_Inset':(105,187,21,26),
               'Relief_Frame':(143,27,128,247),'Landcover_Frame':(279,27,128,247)}
    frames={e.name:e for e in layout.listElements('MAPFRAME_ELEMENT')}
    relief=frames['Relief_Frame']
    boundary=next(l for l in relief.map.listLayers() if l.name=='Study boundary')
    # Project real vertices, not the corners of a geographic bounding box;
    # projecting that box left excessive empty space on conic map panels.
    extents=[]
    with arcpy.da.SearchCursor(boundary.dataSource,['SHAPE@']) as cursor:
        for (shape,) in cursor:extents.append(shape.projectAs(relief.map.spatialReference).extent)
    relief_extent=arcpy.Extent(min(e.XMin for e in extents),min(e.YMin for e in extents),
        max(e.XMax for e in extents),max(e.YMax for e in extents))
    for name,(x,y,w,h) in positions.items():
        frame=frames.get(name)
        if frame is None:continue
        extent=frame.camera.getExtent()
        frame.elementPositionX=x;frame.elementPositionY=y
        frame.elementWidth=w;frame.elementHeight=h
        frame.camera.setExtent(relief_extent if name in ('Relief_Frame','Landcover_Frame') else extent)
        definition=frame.getDefinition('V3')
        grids=getattr(definition,'grids',[]) or []
        if name in ('Locator_Frame','Sea_Inset'):definition.grids=[]
        else:
            for grid in grids:
                grid.gridLines=[line for line in grid.gridLines if line.elementType!='Line']
                edges=[]
                # Rectangle vertices run bottom-left -> top-left -> top-right
                # -> bottom-right. Restrict lat/lon labels to appropriate edges.
                for index in range(4):
                    edge=arcpy.cim.CreateCIMObjectFromClassName('CIMMapGridEdge','V3')
                    edge.partIndex=0;edge.segmentIndices=[index];edges.append(edge)
                grid.mapGridEdges=edges
                for line in grid.gridLines:
                    for tick in (getattr(line,'fromTick',None),getattr(line,'toTick',None)):
                        if tick:
                            # Shared regional panels need no repeated latitude
                            # labels in the narrow central gutter.
                            tick.edgeAffinity=([0] if name=='Relief_Frame' else [2]) if line.gridLineOrientation=='EastWest' else ([1] if line.elementType=='Label' else [1,3])
                resize_text(grid,sizes['graticule'])
        frame.setDefinition(definition)
    frames['Relief_Frame'].camera.setExtent(relief_extent)
    frames['Relief_Frame'].camera.scale*=1.045
    frames['Landcover_Frame'].camera.setExtent(frames['Relief_Frame'].camera.getExtent())
    clip=arcpy.Extent(73,15,136,55,spatial_reference=arcpy.SpatialReference(4326)).polygon
    country_extents=[]
    with arcpy.da.SearchCursor(config['provinces'],['SHAPE@']) as cursor:
        for (shape,) in cursor:
            part=shape.intersect(clip,4)
            if part and part.pointCount:country_extents.append(part.projectAs(frames['Locator_Frame'].map.spatialReference).extent)
    locator=frames['Locator_Frame']
    locator.camera.setExtent(arcpy.Extent(min(e.XMin for e in country_extents),min(e.YMin for e in country_extents),
        max(e.XMax for e in country_extents),max(e.YMax for e in country_extents)))
    locator.camera.scale*=1.025
    for m in project.listMaps():
        for layer in m.listLayers():
            if layer.name=='City boundaries' and layer.supports('SHOWLABELS'):
                for label in layer.listLabelClasses():
                    c=label.getDefinition('V3')
                    c.textSymbol.symbol.height=sizes['city']
                    # Automatic reduction would defeat the user's print-size request.
                    props=getattr(c,'maplexLabelPlacementProperties',None)
                    if props and hasattr(props,'canReduceFontSize'):props.canReduceFontSize=False
                    label.setDefinition(c)
    for e in layout.listElements('TEXT_ELEMENT'):
        if e.name=='Study_Title':e.elementPositionX=8;e.elementPositionY=288;e.textSize=sizes['title']
        elif e.text.startswith('(a)'):e.elementPositionX=8;e.elementPositionY=280;e.textSize=sizes['panel']
        elif e.text.startswith('(b)'):e.elementPositionX=143;e.elementPositionY=284;e.textSize=sizes['panel']
        elif e.text.startswith('(c)'):e.elementPositionX=279;e.elementPositionY=284;e.textSize=sizes['panel']
        elif e.name=='Locator_Caption':e.elementPositionX=8;e.elementPositionY=172;e.textSize=sizes['legend_title']
        elif e.text.startswith('Boundary / city units:'):
            e.name='Data_Credits';e.fontStyleName='Regular';e.textSize=sizes['credits']
            e.elementPositionX=8;e.elementPositionY=7
    for e in layout.listElements('LEGEND_ELEMENT'):
        cover=e.name=='Land cover_Legend'
        e.elementPositionX=8;e.elementPositionY=103 if cover else 158
        e.elementWidth=124;e.elementHeight=54 if cover else 46
        e.fittingStrategy='AdjustColumns';e.columnCount=2
        definition=e.getDefinition('V3')
        definition.autoAdd=False;definition.autoFonts=False
        definition.minFontSize=sizes['legend']
        definition.items=[i for i in definition.items if i.name==('Land cover' if cover else 'Elevation (m)')]
        resize_text(definition,sizes['legend'])
        if getattr(definition,'titleSymbol',None):definition.titleSymbol.symbol.height=sizes['legend_title']
        for item in definition.items:
            item.patchWidth=15;item.patchHeight=9
            item.showLayerName=False;item.showHeading=False;item.showDescription=False
        e.setDefinition(definition)
    for e in layout.listElements('MAPSURROUND_ELEMENT'):
        definition=e.getDefinition('V3')
        prefix='Landcover_Frame' if e.name.startswith('Landcover_Frame') else 'Relief_Frame'
        x=279 if prefix=='Landcover_Frame' else 143
        if hasattr(definition,'division'):
            definition.labelFrequency='Divisions';definition.divisionsBeforeZero=0
            definition.division=50;resize_text(definition,sizes['scale'])
            e.setDefinition(definition)
            e.elementPositionX=x+72;e.elementPositionY=34
        else:
            e.elementWidth=7;e.elementPositionX=x+18;e.elementPositionY=236
    return sizes


def make_two_panel(project,source_layout_name,output_folder):
    name=source_layout_name+'_Two_Panel'
    if any(l.name==name for l in project.listLayouts()):
        raise ValueError('Two-panel layout already exists; reuse or choose a new name.')
    sources=[l for l in project.listLayouts() if l.name==source_layout_name]
    if len(sources)!=1: raise ValueError('Source layout name must be unique.')
    layout=project.copyItem(sources[0],name)
    for e in list(layout.listElements()):
        if e.name.startswith('Landcover_Frame') or e.name=='Land cover_Legend' or (e.type=='TEXT_ELEMENT' and e.text.startswith('(c)')):
            layout.deleteElement(e)
    layout.changePageSize(220,180,False)
    for e in layout.listElements('TEXT_ELEMENT'):
        if e.name=='Data_Credits': e.text='Boundary / city units: supplied vector data; terrain: supplied NASA DEM'
    target=Path(output_folder)
    layout.exportToPNG(str(target/'two_panel_preview.png'),resolution=140)
    layout.exportToPDF(str(target/'two_panel_map.pdf'),resolution=300,embed_fonts=True)
    layout.exportToPAGX(str(target/'two_panel_layout.pagx'))
    return {'name':layout.name,'preview':str(target/'two_panel_preview.png'),'pdf':str(target/'two_panel_map.pdf')}


if __name__=='__main__':
    import argparse,json
    parser=argparse.ArgumentParser()
    parser.add_argument('project')
    parser.add_argument('--config',required=True)
    args=parser.parse_args()
    config=json.loads(Path(args.config).read_text(encoding='utf-8'))
    project=arcpy.mp.ArcGISProject(args.project)
    layout=project.listLayouts(config['layout_name'])[0]
    polish_layout(project,layout,config)
    folder=Path(args.project).parent
    project.save()
    layout.exportToPNG(str(folder/'preview.png'),resolution=140)
    layout.exportToPDF(str(folder/'study_map.pdf'),resolution=300,embed_fonts=True)
    layout.exportToPAGX(str(folder/'study_layout.pagx'))
    print('Polished layout and updated exports',flush=True)
