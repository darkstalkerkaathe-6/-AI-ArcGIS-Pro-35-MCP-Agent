"""Finite ArcPy raster jobs, isolated from Pro UI and MCP's stdin."""
import argparse
import json
import math
import traceback
from pathlib import Path
import arcpy

PIXELS={'U1':'1_BIT','U2':'2_BIT','U4':'4_BIT','U8':'8_BIT_UNSIGNED','S8':'8_BIT_SIGNED',
        'U16':'16_BIT_UNSIGNED','S16':'16_BIT_SIGNED','U32':'32_BIT_UNSIGNED',
        'S32':'32_BIT_SIGNED','F32':'32_BIT_FLOAT','F64':'64_BIT'}


def info(path):
    raster=arcpy.Raster(path)
    s=raster.spatialReference;e=raster.extent
    return {'path':str(path),'width':raster.width,'height':raster.height,'bands':raster.bandCount,
        'pixel_type':raster.pixelType,'nodata':raster.noDataValue,
        'cell':[raster.meanCellWidth,raster.meanCellHeight],
        'extent':[e.XMin,e.YMin,e.XMax,e.YMax],
        'crs':{'name':s.name,'wkid':s.factoryCode,'wkt':s.exportToString().split(';')[0]}}


def same_crs(a,b):
    return a['crs']['wkt']==b['crs']['wkt']


def run(job):
    operation=job['operation'];args=job['arguments']
    arcpy.env.addOutputsToMap=False
    arcpy.env.overwriteOutput=False
    if operation=='inspect':
        result={'rasters':[info(p) for p in args['paths']]}
        if len(args['paths'])==2:
            a,b=[arcpy.Raster(p) for p in args['paths']]
            result['transformations_second_to_first']=arcpy.ListTransformations(b.spatialReference,a.spatialReference,a.extent)
        return result
    output=Path(args['output_path']).resolve()
    if output.suffix.lower() not in ('.tif','.tiff'):raise ValueError('Raster outputs must be GeoTIFF.')
    if output.exists() or arcpy.Exists(str(output)):raise FileExistsError('Choose a new output: '+str(output))
    output.parent.mkdir(parents=True,exist_ok=True)
    if operation=='clip':
        source=args['input_path'];meta=info(source)
        extent=args.get('extent')
        mask=args.get('mask_path')
        if not extent and not mask:raise ValueError('Supply an extent in input CRS or a polygon mask.')
        if extent and (len(extent)!=4 or not all(math.isfinite(v) for v in extent) or extent[2]<=extent[0] or extent[3]<=extent[1]):
            raise ValueError('Extent must be finite xmin,ymin,xmax,ymax in input CRS.')
        if mask:
            desc=arcpy.Describe(mask)
            if getattr(desc,'shapeType',None)!='Polygon':raise ValueError('Clip mask must be polygon data.')
            if desc.spatialReference.exportToString().split(';')[0]!=meta['crs']['wkt']:
                raise ValueError('Mask and raster CRS differ. Explicitly project the mask first.')
            if not extent:extent=[desc.extent.XMin,desc.extent.YMin,desc.extent.XMax,desc.extent.YMax]
        requested=list(extent)
        dx,dy=meta['cell'];x0,y0=meta['extent'][:2]
        def near_integer(value):
            rounded=round(value)
            return rounded if abs(value-rounded)<1e-6 else value
        col0=max(0,math.floor(near_integer((extent[0]-x0)/dx)))
        row0=max(0,math.floor(near_integer((extent[1]-y0)/dy)))
        col1=min(meta['width'],math.ceil(near_integer((extent[2]-x0)/dx)))
        row1=min(meta['height'],math.ceil(near_integer((extent[3]-y0)/dy)))
        if col1<=col0 or row1<=row0:raise ValueError('Clip extent does not intersect the input raster.')
        snapped=[x0+col0*dx,y0+row0*dy,x0+col1*dx,y0+row1*dy]
        # GP Clip expands an exact floating-point boundary by a cell on some
        # datasets. Request just inside the selected outer cell edges; preserve
        # the native grid rather than MAINTAIN_EXTENT's resampling.
        rectangle=[snapped[0]+dx*1e-5,snapped[1]+dy*1e-5,snapped[2]-dx*1e-5,snapped[3]-dy*1e-5]
        with arcpy.EnvManager(snapRaster=source,cellSize=source,outputCoordinateSystem=arcpy.Raster(source).spatialReference):
            arcpy.management.Clip(source,' '.join(map(str,rectangle)),str(output),
                mask or '#',str(meta['nodata']) if meta['nodata'] is not None else '#',
                'ClippingGeometry' if mask else 'NONE','NO_MAINTAIN_EXTENT')
    elif operation=='mosaic':
        paths=args['input_paths']
        if len(paths)<2:raise ValueError('Mosaic requires at least two input rasters.')
        meta=[info(p) for p in paths];first=meta[0]
        for m in meta[1:]:
            if not same_crs(first,m):raise ValueError('CRS mismatch. Explicitly align/reproject inputs before mosaicking.')
            if m['bands']!=first['bands'] or m['pixel_type']!=first['pixel_type']:
                raise ValueError('Band count or pixel type mismatch; convert explicitly first.')
            if any(abs(a-b)>abs(a)*1e-8 for a,b in zip(first['cell'],m['cell'])):
                raise ValueError('Cell sizes differ; align to a template first.')
            if m['nodata']!=first['nodata']:raise ValueError('NoData definitions differ; normalize explicitly first.')
            for coord,origin,cell in zip(m['extent'][:2],first['extent'][:2],first['cell']):
                offset=(coord-origin)/cell
                if abs(offset-round(offset))>1e-5:raise ValueError('Input grids are shifted; align to a template first.')
        method=args.get('method','FIRST').upper()
        if method not in ('FIRST','LAST','MEAN','MINIMUM','MAXIMUM','SUM'):raise ValueError('Unsupported mosaic method.')
        pixel=PIXELS.get(first['pixel_type'])
        if not pixel:raise ValueError('Unsupported pixel type: '+first['pixel_type'])
        with arcpy.EnvManager(snapRaster=paths[0],cellSize=paths[0],outputCoordinateSystem=arcpy.Raster(paths[0]).spatialReference):
            arcpy.management.MosaicToNewRaster(paths,str(output.parent),output.name,
                arcpy.Raster(paths[0]).spatialReference,pixel,'#',first['bands'],method,'FIRST')
    elif operation=='align':
        source=args['input_path'];template=args['template_path']
        source_r=arcpy.Raster(source);target=arcpy.Raster(template)
        if not math.isclose(target.meanCellWidth,target.meanCellHeight,rel_tol=1e-8):
            raise ValueError('The alignment wrapper currently requires a square-cell template.')
        transformation=args.get('transformation','')
        source_gcs=source_r.spatialReference.GCS.exportToString().split(';')[0]
        target_gcs=target.spatialReference.GCS.exportToString().split(';')[0]
        if source_gcs!=target_gcs:
            available=arcpy.ListTransformations(source_r.spatialReference,target.spatialReference)
            if not transformation or transformation not in available:
                raise ValueError('Different datums require an explicit installed geographic transformation. Available: '+str(available))
        resampling=args.get('resampling','NEAREST').upper()
        if resampling not in ('NEAREST','BILINEAR','CUBIC'):raise ValueError('Choose NEAREST, BILINEAR or CUBIC explicitly.')
        with arcpy.EnvManager(snapRaster=template,cellSize=template,extent=target.extent,outputCoordinateSystem=target.spatialReference):
            source_info=info(source);target_info=info(template)
            same_extent=all(abs(a-b)<target.meanCellWidth*1e-6 for a,b in zip(source_info['extent'],target_info['extent']))
            if same_crs(source_info,target_info) and same_extent:
                # ProjectRaster on this installed version returned nearest-like
                # values for a same-CRS 2x downsample despite BILINEAR. Use the
                # actual resampling tool for a pure resolution change.
                arcpy.management.Resample(source,str(output),str(target.meanCellWidth)+' '+str(target.meanCellHeight),resampling)
            else:
                arcpy.management.ProjectRaster(source,str(output),target.spatialReference,resampling,
                    target.meanCellWidth,transformation or '#')
    else:raise ValueError('Unknown raster operation.')
    result=info(str(output))
    if operation=='clip':
        grid_repaired=False
        if result['width']!=col1-col0 or result['height']!=row1-row0:
            # Some geographic rasters still expand in GP despite an inset
            # rectangle. For bounded windows, export the exact source cells.
            # For masks read the masked intermediate so outside NoData survives.
            if (col1-col0)*(row1-row0)*meta['bands']*8>256*1024*1024:
                raise RuntimeError('GP returned an unexpected clip grid. Exact-window fallback exceeds its 256 MiB budget; use smaller tiled windows.')
            intermediate=output.with_name(output.stem+'_gp_intermediate.tif')
            if intermediate.exists():raise FileExistsError(str(intermediate))
            arcpy.management.Rename(str(output),str(intermediate))
            source_window=str(intermediate) if mask else source
            lower_left=arcpy.Point(snapped[0]+dx*.25,snapped[1]+dy*.25)
            array=arcpy.RasterToNumPyArray(source_window,lower_left,col1-col0,row1-row0,
                nodata_to_value=meta['nodata'])
            exact=arcpy.NumPyArrayToRaster(array,arcpy.Point(snapped[0],snapped[1]),dx,dy,value_to_nodata=meta['nodata'])
            exact.save(str(output))
            arcpy.management.DefineProjection(str(output),arcpy.Raster(source).spatialReference)
            del exact,array
            arcpy.management.Delete(str(intermediate))
            result=info(str(output));grid_repaired=True
        result['requested_extent']=requested
        result['snapped_extent']=snapped
        result['exact_source_cell_fallback']=grid_repaired
        if result['width']!=col1-col0 or result['height']!=row1-row0:
            raise RuntimeError('Clip output grid differs from selected source cells; inspect the partial output before retrying.')
    result['operation']=operation
    result['messages']=arcpy.GetMessages()
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('job');args=parser.parse_args()
    job=json.loads(Path(args.job).read_text(encoding='utf-8'))
    result_path=Path(job['result_path'])
    try:
        value=run(job)
        result_path.write_text(json.dumps({'ok':True,'value':value},ensure_ascii=False,indent=2),encoding='utf-8')
    except Exception as exc:
        result_path.write_text(json.dumps({'ok':False,'error':str(exc),'traceback':traceback.format_exc()},ensure_ascii=False,indent=2),encoding='utf-8')
        raise
