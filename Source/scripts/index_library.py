"""Index user-owned teaching sources; never unpack or change originals."""
import argparse,json,re
from pathlib import Path

KINDS={1:('coastal-sampling','沿海多省与采样点','single'),2:('province-pair','省级区位与研究区','double'),3:('terrain-landcover','区位、高程与土地利用','triple'),4:('terrain-landcover-shaanxi','区位、高程与土地利用','triple'),5:('province-shadow','省级地形与边界阴影','double'),6:('watershed','流域与多尺度区位','watershed'),7:('district','区县与多级行政区位','district')}
SUFFIXES={'.shp','.tif','.lyrx','.ppkx','.aprx','.pagx','.jpg','.png','.xlsx','.txt','.geojson'}
def scan(root,resource_root=None):
    root=Path(root); templates=[]; resources=[]
    for folder in sorted(root.glob('研究区图*')):
        if not folder.is_dir():continue
        files=[]
        for p in folder.rglob('*'):
            if any(x.startswith('Automatic_') or x.endswith('.gdb') for x in p.relative_to(folder).parts):continue
            if p.is_file() and p.suffix.lower() in SUFFIXES:
                files.append({'path':str(p.relative_to(root)),'type':p.suffix.lower(),'bytes':p.stat().st_size})
        if folder.name=='研究区图资源包':resources=files;continue
        m=re.match(r'研究区图(\d+)',folder.name)
        if not m:continue
        n=int(m[1]);key,title,kind=KINDS.get(n,(folder.name,folder.name,'custom'))
        notes=[]
        for f in files:
            if f['type']=='.txt':
                raw=(root/f['path']).read_bytes()
                for enc in ('utf-8-sig','gb18030'):
                    try:notes.append(raw.decode(enc));break
                    except UnicodeError:pass
        templates.append({'id':key,'title':title,'family':kind,'source_folder':folder.name,'files':files,'source_notes':notes,
                          'validation':'live-verified-shaanxi-2026-10-16' if n==4 else 'source-indexed-layout-review-required'})
    pack=Path(resource_root) if resource_root else root/'Automatic_arcgispro_resources'
    if pack.is_dir():
        resources=[{'path':str(p.relative_to(pack)),'type':p.suffix.lower(),'bytes':p.stat().st_size} for p in sorted(pack.rglob('*')) if p.is_file() and p.suffix.lower() in SUFFIXES]
    else:pack=root
    dem=[r for r in resources if r['type']=='.tif' and 'dem' in r['path'].lower()]
    return {'schema_version':2,'root':str(root),'resource_root':str(pack),'templates':templates,'resources':resources,'dem_file_count':len(dem),'dem_status':'files_present_coverage_requires_validation' if dem else 'not_indexed'}
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('root');ap.add_argument('output');ap.add_argument('--resource-root');a=ap.parse_args()
    result=scan(a.root,a.resource_root);p=Path(a.output);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'templates':len(result['templates']),'resources':len(result['resources']),'output':str(p)},ensure_ascii=True))
