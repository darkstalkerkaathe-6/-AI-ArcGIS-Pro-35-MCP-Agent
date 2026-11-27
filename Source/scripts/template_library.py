"""Region-independent layout skeletons from the author's original CIM layouts."""
import copy,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ALIASES={'terrain-landcover':'terrain-landcover-shaanxi'}
def available():
    sources=json.loads((ROOT/'assets/learned-layouts.json').read_text(encoding='utf-8'))
    return [x['template'] for x in sources if x.get('layouts') and (ROOT/x['layouts'][0]['definition']).is_file()]
def flatten(elements):
    for e in elements:
        if e.get('type')=='CIMGroupElement':yield from flatten(e.get('elements',[]))
        else:yield e
def inspect(template_id):
    requested=template_id;template_id=ALIASES.get(template_id,template_id)
    sources=json.loads((ROOT/'assets/learned-layouts.json').read_text(encoding='utf-8'))
    record=next((x for x in sources if x['template']==template_id),None)
    if not record or template_id not in available():raise ValueError('模板没有可执行源布局；可用模板：'+', '.join(available()))
    layout=json.loads((ROOT/record['layouts'][0]['definition']).read_text(encoding='utf-8'))
    frames=[]
    for e in flatten(layout.get('elements',[])):
        if e['type']!='CIMMapFrame':continue
        xy=e['frame']['rings'][0];xs,ys=zip(*xy)
        frames.append({'source_name':e['name'],'rect_mm':[min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys)],'camera':e.get('view',{}).get('camera',{})})
    return {'template':template_id,'requested_template':requested,'alias_resolved':requested!=template_id,'page':layout['page'],'frames':frames,'verified':template_id=='terrain-landcover-shaanxi','source_definition':str(ROOT/record['layouts'][0]['definition'])}
def prepare(template_id,frames,folder,layout_name='Research area'):
    """Each supplied extent must be in the corresponding map's coordinate system."""
    info=inspect(template_id);source=json.loads(Path(info['source_definition']).read_text(encoding='utf-8'))
    lookup={e['name']:e for e in flatten(source['elements']) if e['type']=='CIMMapFrame'}
    if len(frames)!=len(lookup):raise ValueError('必须为源布局的每个图框提供地图 URI 和实际范围。')
    if {f['source_name'] for f in frames}!=set(lookup):raise ValueError('图框映射不完整或重名。')
    dest=Path(folder)/'layout-definitions';dest.mkdir(parents=True,exist_ok=True);calls=[]
    calls.append({'op':'layout_create','args':{'name':layout_name,'width_mm':source['page']['width'],'height_mm':source['page']['height']}})
    calls.append({'op':'open_layout','args':{'name':layout_name}})
    for i,f in enumerate(frames):
        e=copy.deepcopy(lookup[f['source_name']]);bounds=f['extent']
        if len(bounds)!=4 or bounds[2]<=bounds[0] or bounds[3]<=bounds[1]:raise ValueError('无效图框范围')
        e['name']=f.get('name',f['source_name']);e['uRI']=f['map_uri'];e['view']['viewableObjectPath']=f['map_uri'];e.pop('grids',None)
        e.pop('customProperties',None)
        xy=e['frame']['rings'][0];xs,ys=zip(*xy);ratio=(max(xs)-min(xs))/(max(ys)-min(ys))
        w,h=bounds[2]-bounds[0],bounds[3]-bounds[1];h=max(h,w/ratio)*1.04;w=h*ratio
        cam=e['view']['camera'];cam.update(x=(bounds[0]+bounds[2])/2,y=(bounds[1]+bounds[3])/2,viewportWidth=w,viewportHeight=h)
        # Stored scale from another region must not constrain this supplied extent.
        cam.pop('scale',None)
        path=dest/f'frame-{i}.json';path.write_text(json.dumps(e,ensure_ascii=False),encoding='utf-8')
        calls.append({'op':'layout_element','args':{'layout_name':layout_name,'definition_path':str(path),'map_uri':f['map_uri'],'extent':bounds}})
    return {'operations':calls,'notice':'Only new frames; no old region names, legends, grids or camera extents are reused. Add typography, grids and surrounds using the profile after verifying actual frames.'}
