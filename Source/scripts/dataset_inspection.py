"""Read-only ArcPy metadata inspection; missing raster tables are normal."""
from pathlib import Path
import itertools

def inspect_dataset(path, sample_rows=0):
    import arcpy
    path=str(path);sample_rows=max(0,min(int(sample_rows),40))
    d=arcpy.Describe(path);sr=getattr(d,'spatialReference',None)
    out={'path':path,'data_type':d.dataType,'exists':bool(arcpy.Exists(path))}
    if sr:out.update(crs=sr.name,wkid=sr.factoryCode,wkt=sr.exportToString())
    extent=getattr(d,'extent',None)
    if extent:out['extent']=[extent.XMin,extent.YMin,extent.XMax,extent.YMax]
    is_raster='raster' in d.dataType.lower()
    if is_raster:
        raster=arcpy.Raster(path)
        out.update(width=raster.width,height=raster.height,cell_size=[raster.meanCellWidth,raster.meanCellHeight],bands=raster.bandCount,pixel_type=raster.pixelType,nodata=raster.noDataValue,has_attribute_table=bool(raster.hasRAT))
        # ListFields may return synthetic Value/Count for a TIFF without a RAT.
        if not raster.hasRAT:
            out.update(table_fields=[],table_rows=[],table_status='absent; valid raster, no table scan required')
            return out
    fields=[f for f in arcpy.ListFields(path) if f.type not in ('Geometry','Blob','Raster')]
    out['table_fields']=[{'name':f.name,'type':f.type} for f in fields]
    if sample_rows and fields:
        try:
            with arcpy.da.SearchCursor(path,[f.name for f in fields]) as rows:out['table_rows']=list(itertools.islice(rows,sample_rows))
        except RuntimeError as exc:
            if not is_raster:raise
            out.update(table_status='unreadable; raster metadata remains valid',table_error=str(exc))
    return out
