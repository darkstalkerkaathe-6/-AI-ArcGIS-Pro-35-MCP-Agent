"""Assign persistent per-project defaults; never inherit snapshot-relative defaults."""
import json
from pathlib import Path
import zipfile
import arcpy


def ensure_resources(project,folder):
    folder=Path(folder).resolve()
    folder.mkdir(parents=True,exist_ok=True)
    gdb=folder/'study.gdb'
    if not arcpy.Exists(str(gdb)):
        arcpy.management.CreateFileGDB(str(folder),gdb.name)
    toolbox=folder/'StudyTools.atbx'
    if not toolbox.exists():
        # Native empty ATBX container (same schema produced by Pro).
        with zipfile.ZipFile(toolbox,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('toolbox.content',json.dumps({'version':'1.0','alias':'StudyTools',
                'displayname':'$rc:title','toolsets':{'<root>':{'tools':['']}}}))
            archive.writestr('toolbox.content.rc',json.dumps({'map':{'title':'Study Tools'}}))
    if not arcpy.Exists(str(toolbox)): raise RuntimeError('Project toolbox is invalid: '+str(toolbox))
    project.homeFolder=str(folder)
    project.defaultGeodatabase=str(gdb)
    project.defaultToolbox=str(toolbox)
    # Retain only the now valid default rather than stale snapshot connections.
    toolboxes=[t for t in project.toolboxes if Path(t['toolboxPath']).resolve()==toolbox]
    if len(toolboxes)!=1: raise RuntimeError('Default toolbox was not registered.')
    invalid=project.updateToolboxes(toolboxes,True)
    if invalid: raise RuntimeError('Invalid toolbox connection: '+str(invalid))
    project.updateFolderConnections([{'connectionString':str(folder),'isHomeFolder':True}],True)
    return {'home':project.homeFolder,'gdb':project.defaultGeodatabase,'toolbox':project.defaultToolbox}
