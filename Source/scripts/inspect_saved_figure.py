"""Read-only independent inspection with installed Pro Python."""
import json
import sys
from pathlib import Path
import arcpy

folder=Path(sys.argv[1])
p=arcpy.mp.ArcGISProject(str(folder/'Shanxi_automated.aprx'))
result={'project':p.filePath,'read_only':p.isReadOnly,'layouts':[],
        'broken_sources':[{'map':m.name,'layer':l.name} for m in p.listMaps() for l in m.listLayers() if l.isBroken]}
for layout in p.listLayouts():
    result['layouts'].append({'name':layout.name,'width':layout.pageWidth,'height':layout.pageHeight,
        'frames':len(layout.listElements('MAPFRAME_ELEMENT')),
        'texts':len(layout.listElements('TEXT_ELEMENT')),
        'legend_overflow':any(e.isOverflowing for e in layout.listElements('LEGEND_ELEMENT'))})
assert len(result['layouts'])==2
assert not result['broken_sources']
assert not any(l['legend_overflow'] for l in result['layouts'])
assert sorted(l['frames'] for l in result['layouts'])==[3,4]
points=str(folder/'validation.gdb/Test_Points')
result['edited_rows']=list(arcpy.da.SearchCursor(points,['Name','Score']))
result['buffer_count']=int(arcpy.management.GetCount(str(folder/'validation.gdb/Test_Buffer'))[0])
assert result['buffer_count']==2
(folder/'independent-reopen.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=True))
