"""Build once, resolve locally: administrative names, codes and verified parents."""
import json
from pathlib import Path
from builtin_resources import signature,same_signature
ROOT=Path(__file__).resolve().parents[1]
INDEX=ROOT/'assets/admin-catalog.json'
SPECS={
 'province':('行政区划/2.省/省.shp','省名','省代码',False),
 'city':('行政区划/3.市/市.shp','市名','市代码',False),
 'county':('行政区划/4.县/县.shp','县名','县代码',False),
 'town':('行政区划/5.乡镇/乡镇级行政区划合集.shp','Name','code',True),
}
ALIASES={'省':'province','市':'city','县':'county','区':'county','乡镇':'town','镇':'town','乡':'town','街道':'town'}
class AmbiguousRegion(ValueError):
    def __init__(self,candidates):
        self.candidates=candidates
        super().__init__('行政区不唯一；请提供上级省市县或行政代码')

def code_text(value):
    return str(int(value)) if isinstance(value,(int,float)) else str(value).strip()

def build(root,output=INDEX):
    import arcpy
    root=Path(root);records=[];sources={}
    for level,(rel,namefield,codefield,istext) in SPECS.items():
        path=root/rel;sources[level]={'path':rel,'signature':signature(path),'name_field':namefield,'code_field':codefield,'code_is_text':istext}
        fields=[namefield,codefield]
        if level in ('city','county'):fields+=['省名','省代码']
        if level=='county':fields+=['市名','市代码']
        grouped={}
        with arcpy.da.SearchCursor(str(path),fields) as rows:
            for row in rows:
                code=code_text(row[1]);key=(str(row[0]),code)
                item=grouped.setdefault(key,{'level':level,'name':str(row[0]),'code':code,'feature_count':0})
                item['feature_count']+=1
                if level=='province':item.update(province=item['name'],province_code=code)
                if level in ('city','county'):item.update(province=str(row[2]),province_code=code_text(row[3]))
                if level=='city':item.update(city=item['name'],city_code=code)
                if level=='county':item.update(city=str(row[4]),city_code=code_text(row[5]),county=item['name'],county_code=code)
        records.extend(grouped.values())
    counties={}
    for r in records:
        if r['level']=='county':counties.setdefault(r['code'],[]).append(r)
    for r in records:
        if r['level']!='town':continue
        parents=counties.get(r['code'][:6],[])
        if len(parents)==1:
            r.update({k:parents[0][k] for k in ('province','province_code','city','city_code','county','county_code')})
            r['parent_link']='code-prefix-matched-to-supplied-county'
        else:r['parent_link']='unresolved; datasets may have different administrative vintages'
    result={'schema':1,'sources':sources,'records':records,'note':'Town parent links require a unique existing six-digit county code. Unmatched codes are not guessed.'}
    output=Path(output);output.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    return {'counts':{k:sum(r['level']==k for r in records) for k in SPECS},'unresolved_town_parents':sum(r['level']=='town' and 'province' not in r for r in records)}

def resolve(root,region,level,province=None,city=None,county=None,code=None,index=None):
    level=ALIASES.get(level,level)
    if level not in SPECS:raise ValueError('level must be province/city/county/town')
    data=index or json.loads(INDEX.read_text(encoding='utf-8'))
    # Parent source changes also invalidate cached hierarchy links.
    for tier in list(SPECS)[:list(SPECS).index(level)+1]:
        source=data['sources'][tier]
        if not (Path(root)/source['path']).exists():
            # Base resources shipped with the plugin hold province/city/county only; towns need the resource pack.
            raise ValueError(f'资源包未安装（缺少 {source["path"]}）：乡镇等数据需要单独下载的“Automatic ArcGISPro_资源包”，解压到插件同一位置后重新运行 手动安装\\安装.cmd。')
        if not same_signature(signature(Path(root)/source['path']),source['signature']):raise ValueError('行政索引来源已变化，请重建该索引：'+source['path'])
    matches=[r for r in data['records'] if r['level']==level and (not region or r['name']==region) and (not code or r['code']==str(code))]
    for field,val in [('province',province),('city',city),('county',county)]:
        if val:matches=[r for r in matches if r.get(field)==val or r.get(field+'_code')==str(val)]
    if not matches:raise ValueError('未找到匹配行政区；请使用完整名称、正确层级与上级行政区，不猜选')
    if len(matches)>1:raise AmbiguousRegion([{k:r[k] for k in ('name','code','province','city','county') if k in r} for r in matches])
    return matches[0],data['sources'][level]

def where_clause(arcpy,path,selection):
    if 'code_field' not in selection:
        return arcpy.AddFieldDelimiters(path,selection['province_name_field'])+" = '"+selection['name'].replace("'","''")+"'"
    value=selection['code']
    literal="'"+value.replace("'","''")+"'" if selection['code_is_text'] else str(int(value))
    return arcpy.AddFieldDelimiters(path,selection['code_field'])+' = '+literal+' AND '+arcpy.AddFieldDelimiters(path,selection['name_field'])+" = '"+selection['name'].replace("'","''")+"'"

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('root');args=parser.parse_args()
    print(json.dumps(build(args.root),ensure_ascii=False))
