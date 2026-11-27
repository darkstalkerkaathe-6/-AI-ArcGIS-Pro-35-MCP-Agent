"""Visible, finite in-Pro raster stages with an owned native progress window."""
import asyncio
import json
import os
import subprocess
import uuid
from pathlib import Path
from transport import request


async def run_live_rasters(spec_path,output_folder):
    spec=json.loads(Path(spec_path).read_text(encoding='utf-8-sig'))
    if spec['source_a']!=spec['source_b']:
        raise ValueError('This numerical demo reconstructs two windows from one verified source. Use individual live tools for independent tiles.')
    folder=Path(output_folder).resolve()
    if folder.exists():raise FileExistsError('Use a new workflow output folder: '+str(folder))
    current=await asyncio.to_thread(request,'status')
    if not current.get('project'):raise RuntimeError('Open the intended project in ArcGIS Pro first.')
    if 'progress' not in current.get('capabilities',[]):raise RuntimeError('This workflow needs native bridge 0.3.0 or newer.')
    folder.mkdir(parents=True,exist_ok=False)
    task_id=uuid.uuid4().hex
    steps=['加载数据与坐标系检查','裁剪区域 A','裁剪区域 B','拼接两块栅格','按多边形裁剪','双线性重采样与网格对齐','像元核验、保存并保留页面']
    evidence=[]
    async def rpc(operation,**fields):return await asyncio.to_thread(request,operation,**fields)
    async def python(code):
        result=await rpc('python',code=code,timeout_seconds=300)
        if result.get('ok') is False:raise RuntimeError(str(result))
        return result.get('value')
    async def progress(action,**fields):
        return await rpc('progress',action=action,task_id=task_id,**fields)
    async def show_layers(uris):
        # GP can restore layer visibility when its execution scope ends.
        # Apply and verify the final state through the native CIM thread.
        state=await rpc('status')
        for layer in state['layers']:
            await rpc('visibility',layer_uri=layer['uri'],visible=layer['uri'] in uris)
        state=await rpc('status')
        actual={layer['uri'] for layer in state['layers'] if layer['visible']}
        if actual!=set(uris):raise RuntimeError('Native layer visibility verification failed.')
        return state['layers']
    async def control():
        while True:
            state=await progress('status')
            if state.get('stop_requested'):raise InterruptedError('User stopped the workflow after its current step.')
            if not state.get('paused'):return
            await asyncio.sleep(.5)
    async def stage(index,message):
        await control()
        await progress('update',step_index=index,state='running',message=message)
    async def completed(index,result):
        await rpc('redraw')
        # Yield outside Pro so rendering actually happens before the next stage.
        await asyncio.sleep(1.5)
        evidence.append({'step':index+1,'name':steps[index],'result':result})
        capture_python=os.environ.get('PRO_LIVE_CAPTURE_PYTHON')
        if capture_python:
            process=await asyncio.create_subprocess_exec(capture_python,str(Path(__file__).with_name('capture_pro.py')),
                str(folder/f'step_{index+1:02d}.png'),stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
            _,errors=await process.communicate()
            evidence[-1]['screenshot']=str(folder/f'step_{index+1:02d}.png') if process.returncode==0 else errors.decode(errors='replace')
        (folder/'live-workflow.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
        await progress('update',step_index=index,state='done',message=steps[index]+' · 完成')
    await progress('begin',title=spec.get('title','栅格处理 · 实时演示'),steps=steps)
    map_uri=None;active_index=0
    try:
        await stage(0,'加载原始数据，检查坐标系；结果将逐步加入当前工程')
        source_a=spec['source_a'];source_b=spec['source_b']
        paths=list(dict.fromkeys([source_a,source_b]+([spec['reference_source']] if spec.get('reference_source') else [])))
        setup=f"""p=arcpy.mp.ArcGISProject('CURRENT')
m=next((m for m in p.listMaps() if m.URI=={spec.get('map_uri','')!r}),None)
if m is None:m=p.createMap('Automatic Raster Workflow {task_id[:6]}','MAP')
for layer in list(m.listLayers()):m.removeLayer(layer)
m.spatialReference=arcpy.Raster({source_a!r}).spatialReference
layers=[]
for index,path in enumerate({paths!r}):
 layer=m.addDataFromPath(path)
 layer.name=('原始 DEM · '+arcpy.Raster(path).spatialReference.name)
 layer.visible=index==0
 layers.append({{'name':layer.name,'uri':layer.URI,'source':path}})
camera=m.defaultCamera
camera.setExtent(arcpy.Extent(*{spec['view_extent']!r}))
m.defaultCamera=camera
{{'map_uri':m.URI,'layers':layers,'project':p.filePath}}
"""
        initial=await python(setup);map_uri=initial['map_uri']
        if (await rpc('status')).get('map_uri')!=map_uri:await rpc('open_map',map_uri=map_uri,timeout_seconds=60)
        await rpc('zoom_extent',extent=spec['view_extent'])
        initial['native_layers']=await show_layers([initial['layers'][0]['uri']])
        await completed(0,initial)
        if spec.get('note'):await progress('update',step_index=0,state='done',message=spec['note'])
        helper=str(Path(__file__).with_name('raster_worker.py'))
        async def execute(operation,args,layer_name,visible_names):
            code=f"""import importlib.util
spec=importlib.util.spec_from_file_location('automatic_raster_job',{helper!r})
worker=importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
result=worker.run({{'operation':{operation!r},'arguments':{args!r}}})
p=arcpy.mp.ArcGISProject('CURRENT')
m=next(m for m in p.listMaps() if m.URI=={map_uri!r})
layer=m.addDataFromPath({args['output_path']!r})
layer.name={layer_name!r}
sym=layer.symbology
sym.updateColorizer('RasterClassifyColorizer')
sym.colorizer.classificationMethod='NaturalBreaks';sym.colorizer.breakCount=7
sym.colorizer.lowerBound=0
for item,upper,color in zip(sym.colorizer.classBreaks,[1000,1500,2000,2500,3000,4500,7000],
 [(32,112,78),(80,158,91),(145,193,118),(211,222,148),(230,204,149),(167,125,92),(245,242,235)]):
 item.upperBound=upper;item.label=str(upper);item.color={{'RGB':list(color)+[100]}}
layer.symbology=sym
for item in m.listLayers():item.visible=item.name in {visible_names!r}
{{'raster':result,'layer_uri':layer.URI,'layer_name':layer.name}}
"""
            value=await python(code)
            state=await rpc('status')
            value['native_layers']=await show_layers([l['uri'] for l in state['layers'] if l['name'] in visible_names])
            await rpc('zoom_extent',extent=spec['view_extent'])
            return value
        a=str(folder/'clip_A_wgs84.tif');b=str(folder/'tile_B_wgs84.tif')
        mosaic=str(folder/'mosaic_verified.tif');masked=str(folder/'polygon_clip.tif');aligned=str(folder/'aligned_2x.tif')
        jobs=[('clip',{'input_path':source_a,'output_path':a,'extent':spec['extent_a']},'02 · 裁剪 A',['02 · 裁剪 A']),
              ('clip',{'input_path':source_b,'output_path':b,'extent':spec['extent_b']},'03 · 裁剪 B',['02 · 裁剪 A','03 · 裁剪 B']),
              ('mosaic',{'input_paths':[a,b],'output_path':mosaic,'method':'FIRST'},'04 · 拼接结果',['04 · 拼接结果']),
              ('clip',{'input_path':mosaic,'output_path':masked,'mask_path':spec['mask_path']},'05 · 多边形裁剪',['05 · 多边形裁剪']),
              ('align',{'input_path':mosaic,'template_path':spec['template_path'],'output_path':aligned,'resampling':'BILINEAR'},'06 · 双线性对齐',['06 · 双线性对齐'])]
        for index,(operation,args,name,visible) in enumerate(jobs,1):
            active_index=index
            await stage(index,'正在执行 '+steps[index]+' · 地图将在本步完成后刷新')
            value=await execute(operation,args,name,visible)
            await completed(index,value)
        active_index=6
        await stage(6,'逐像元验证拼接和重采样，保存工程；完成后保持打开')
        proof=await python(f"""import numpy as np
p=arcpy.mp.ArcGISProject('CURRENT')
m=next(m for m in p.listMaps() if m.URI=={map_uri!r})
r=arcpy.Raster({mosaic!r})
source=arcpy.RasterToNumPyArray({source_a!r},arcpy.Point(r.extent.XMin,r.extent.YMin),r.width,r.height)
actual=arcpy.RasterToNumPyArray(r)
assert np.array_equal(source,actual),'Mosaic differs from original pixels.'
small=arcpy.RasterToNumPyArray({aligned!r})
assert actual.shape[0]%2==0 and actual.shape[1]%2==0,'Demo requires even dimensions for its 2x reference.'
expected=actual.astype(float).reshape(actual.shape[0]//2,2,actual.shape[1]//2,2).mean(axis=(1,3))
error=float(np.abs(small-expected).max())
assert error<=1,'Bilinear numerical reference failed.'
for layer in m.listLayers():layer.visible=layer.name=='04 · 拼接结果'
{{'mosaic_pixels_checked':int(actual.size),'mosaic_error':0,'bilinear_max_error':error,
 'layers':[{{'name':l.name,'uri':l.URI,'visible':l.visible}} for l in m.listLayers()]}}
""")
        proof['layers']=await show_layers([l['uri'] for l in proof['layers'] if l['name']=='04 · 拼接结果'])
        saved=await rpc('save_project',timeout_seconds=60)
        if saved.get('saved') is not True:raise RuntimeError('Project save was not confirmed.')
        proof['saved']=True;proof['project']=current['project'];proof['left_open']=True
        await completed(6,proof)
        final=await progress('finish',message='全部完成 · 工程已保存，图层与页面保持打开')
        result={'project':current['project'],'map_uri':map_uri,'output_folder':str(folder),'validation':proof,'progress':final}
        (folder/'live-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        return result
    except InterruptedError as exc:
        saved=await rpc('save_project',timeout_seconds=60)
        await progress('cancel',message='已停止后续步骤 · 已完成图层保留，工程保存状态：'+str(saved.get('saved')))
        return {'cancelled':True,'project':current['project'],'output_folder':str(folder),'saved':saved.get('saved')}
    except Exception as exc:
        try:await progress('update',step_index=active_index,state='failed',message='本步失败：'+str(exc)[:220])
        except Exception:pass
        raise
