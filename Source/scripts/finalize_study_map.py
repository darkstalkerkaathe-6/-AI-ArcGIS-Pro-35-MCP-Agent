"""Reopen the saved APRX, register layout if needed, polish, and validate persistence."""
import argparse
import json
from pathlib import Path
import zipfile
import arcpy
from cartography_style import polish_layout
from project_resources import ensure_resources


def finalize(project_path,config):
    project_path=Path(project_path)
    folder=project_path.parent
    p=arcpy.mp.ArcGISProject(str(project_path))
    expected=config.get('layout_name','Study_Area')
    if not any(l.name==expected for l in p.listLayouts()):
        p.importDocument(str(folder/'study_layout.pagx'),include_layout=True,reuse_existing_maps=True)
    layouts=[l for l in p.listLayouts() if l.name==expected]
    if len(layouts)!=1: raise RuntimeError('Expected exactly one persisted study layout.')
    layout=layouts[0]
    defaults=ensure_resources(p,folder)
    for m in list(p.listMaps()):
        if not m.name:
            try: p.deleteItem(m)
            except RuntimeError: pass  # a stale view reference from the base APRX
    polish_layout(p,layout,config)
    p.save()
    with zipfile.ZipFile(project_path) as archive:
        index=json.loads(archive.read('Index.json'))
        for node in index['Nodes']:
            if node['NodeType'] in ('Map','Layout'):
                definition=json.loads(archive.read(node['FileName']))
                if definition.get('type')!='CIM'+node['NodeType']:
                    raise RuntimeError('Project item type mismatch: '+node['FileName'])
        if not any(n['NodeType']=='Layout' for n in index['Nodes']):
            raise RuntimeError('Saved APRX contains no layout node; output is not yet editable.')
    layout.exportToPNG(str(folder/'preview.png'),resolution=140)
    layout.exportToPDF(str(folder/'study_map.pdf'),resolution=config.get('dpi',300),embed_fonts=True)
    layout.exportToPAGX(str(folder/'study_layout.pagx'))
    p.save()
    check={'layout':layout.name,'frames':len(layout.listElements('MAPFRAME_ELEMENT')),
           'editable_text_elements':len(layout.listElements('TEXT_ELEMENT')),
           'legends':[{'name':e.name,'overflow':e.isOverflowing} for e in layout.listElements('LEGEND_ELEMENT')],
           'registered_layouts':[l.name for l in p.listLayouts()], 'saved_aprx_layout_node':True,
           'home_folder':p.homeFolder,'default_gdb':p.defaultGeodatabase,'default_toolbox':p.defaultToolbox,
           'defaults_exist':all(Path(v).exists() for v in defaults.values())}
    if any(e['overflow'] for e in check['legends']): raise RuntimeError('A legend overflows its frame.')
    report_path=folder/'build-report.json'
    report=json.loads(report_path.read_text(encoding='utf-8'))
    report['persistence_validation']=check
    report['final_style']={'paper_mm':[layout.pageWidth,layout.pageHeight],
        'font_sizes_pt':config.get('font_sizes',{})}
    report['project']=str(project_path)
    report['outputs']={'preview':str(folder/'preview.png'),'pdf':str(folder/'study_map.pdf'),
        'layout_template':str(folder/'study_layout.pagx')}
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'layout-validation.json').write_text(json.dumps(check,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(check,ensure_ascii=True),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('project')
    parser.add_argument('--config',required=True)
    args=parser.parse_args()
    finalize(args.project,json.loads(Path(args.config).read_text(encoding='utf-8')))
