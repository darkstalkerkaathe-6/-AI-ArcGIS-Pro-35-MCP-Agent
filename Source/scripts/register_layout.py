"""Ensure an exported layout is registered in the saved project, then reopen to verify."""
import json
import sys
from pathlib import Path
import arcpy

project_path=Path(sys.argv[1])
layout_file=Path(sys.argv[2])
p=arcpy.mp.ArcGISProject(str(project_path))
print('Before import:',[l.name for l in p.listLayouts()],flush=True)
p.importDocument(str(layout_file),include_layout=True,reuse_existing_maps=True)
p.save()
del p
p=arcpy.mp.ArcGISProject(str(project_path))
names=[l.name for l in p.listLayouts()]
assert names,'Layout was not persisted after import/save.'
print(json.dumps({'layouts':names,'maps':[m.name for m in p.listMaps()]},ensure_ascii=True),flush=True)
