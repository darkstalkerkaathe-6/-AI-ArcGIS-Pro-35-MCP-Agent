"""Extract only project definitions from user teaching packages, not their datasets."""
import json,zipfile
from pathlib import Path
import py7zr
ROOT=Path(__file__).resolve().parents[1]
index=json.loads((ROOT/'assets/library-index.json').read_text(encoding='utf-8'))
out=ROOT/'artifacts/source-projects';out.mkdir(parents=True,exist_ok=True)
report=[]
for t in index['templates']:
    for f in t['files']:
        if f['type']!='.ppkx':continue
        p=Path(index['root'])/f['path'];dest=out/t['id'];dest.mkdir(exist_ok=True)
        with py7zr.SevenZipFile(p) as archive:
            names=[n for n in archive.getnames() if n.startswith('p30/') and n.endswith('.aprx')]
            for n in names:
                if not (dest/n).resolve().is_relative_to(dest.resolve()):raise ValueError('Unsafe archive path')
            archive.extract(dest,targets=names)
        for n in names:
            project=dest/n;entries=[]
            with zipfile.ZipFile(project) as z:
                for item in z.namelist():
                    if not item.endswith('.json'):continue
                    value=json.loads(z.read(item))
                    if value.get('type')!='CIMLayout':continue
                    layout_dir=ROOT/'assets/templates'/t['id'];layout_dir.mkdir(parents=True,exist_ok=True)
                    target=layout_dir/(Path(item).stem+'.json');target.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
                    entries.append({'definition':str(target.relative_to(ROOT)),'name':value.get('name'),'page':value.get('page'),'elements':[{'name':e.get('name'),'type':e.get('type')} for e in value.get('elements',[])]})
            report.append({'template':t['id'],'source_package':f['path'],'layouts':entries,'status':'source-layout-extracted-not-live-verified'})
            print(t['id'],len(entries),flush=True)
(ROOT/'assets/learned-layouts.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
