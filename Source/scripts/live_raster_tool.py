"""Default interactive execution for the four structured raster tools."""
import asyncio
from pathlib import Path
import uuid
from transport import request


async def run_live_tool(operation,arguments,map_uri=''):
    async def rpc(op,**fields):return await asyncio.to_thread(request,op,**fields)
    status=await rpc('status')
    if not status.get('project'):raise RuntimeError('Live mode requires the intended ArcGIS Pro project to be open. Offline processing must be explicitly requested.')
    if 'progress' not in status.get('capabilities',[]):raise RuntimeError('Live raster tools need the 0.3.0 native progress bridge.')
    state=await rpc('progress',action='status')
    owns_progress=state.get('state')!='running'
    task_id=uuid.uuid4().hex if owns_progress else state['task_id']
    names={'inspect':'检查栅格数据','clip':'栅格裁剪','mosaic':'栅格拼接','align':'网格对齐与重采样'}
    async def update(index,state,message):
        if owns_progress:await rpc('progress',action='update',task_id=task_id,step_index=index,state=state,message=message)
    async def control():
        while True:
            s=await rpc('progress',action='status')
            if s.get('stop_requested'):raise InterruptedError('用户要求停止后续步骤')
            if not s.get('paused'):break
            await asyncio.sleep(.5)
    if owns_progress:await rpc('progress',action='begin',task_id=task_id,title=names[operation],steps=['在 Pro 内执行处理','显示结果并保存工程'])
    index=0
    try:
        await control();await update(0,'running','正在当前 Pro 会话内执行 '+names[operation])
        helper=str(Path(__file__).with_name('raster_worker.py'))
        code=f"""import importlib.util
spec=importlib.util.spec_from_file_location('automatic_live_raster',{helper!r})
worker=importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
worker.run({{'operation':{operation!r},'arguments':{arguments!r}}})
"""
        result=await rpc('python',code=code,timeout_seconds=600)
        if result.get('ok') is False:raise RuntimeError(str(result))
        value=result['value']
        await update(0,'done','处理完成，准备显示结果')
        await control();index=1
        await update(1,'running','正在将结果加入地图并刷新显示')
        if operation!='inspect':
            output=arguments['output_path']
            code=f"""p=arcpy.mp.ArcGISProject('CURRENT')
maps=[m for m in p.listMaps() if m.URI=={map_uri!r}] if {bool(map_uri)!r} else ([p.activeMap] if p.activeMap else [])
if len(maps)>1:raise ValueError('Map URI is not unique.')
if {bool(map_uri)!r} and not maps:raise ValueError('The requested map URI was not found.')
m=maps[0] if maps else p.createMap('Automatic Raster Results')
layer=m.addDataFromPath({output!r})
{{'map_uri':m.URI,'layer_uri':layer.URI,'layer_name':layer.name}}
"""
            addition=await rpc('python',code=code,timeout_seconds=120)
            if addition.get('ok') is False:raise RuntimeError(str(addition))
            added=addition['value']
            if status.get('map_uri')!=added['map_uri']:await rpc('open_map',map_uri=added['map_uri'],timeout_seconds=60)
            await rpc('visibility',layer_uri=added['layer_uri'],visible=True)
            native=await rpc('status')
            if not any(l['uri']==added['layer_uri'] and l['visible'] for l in native['layers']):
                raise RuntimeError('Output was computed but native layer visibility was not confirmed.')
            await rpc('zoom',layer_uri=added['layer_uri'])
            await rpc('redraw');await asyncio.sleep(1)
            saved=await rpc('save_project',timeout_seconds=60)
            if saved.get('saved') is not True:raise RuntimeError('The current project save was not confirmed.')
            value.update(added);value['saved']=True;value['left_open']=True
        await update(1,'done','已显示结果；Pro 页面保持打开')
        if owns_progress:await rpc('progress',action='finish',task_id=task_id,message='完成 · 页面保持打开'+('，工程已保存' if operation!='inspect' else ''))
        return {'result':value,'execution':'live','project':status['project'],'left_open':True}
    except InterruptedError:
        if owns_progress:await rpc('progress',action='cancel',task_id=task_id,message='已按要求停止后续步骤，页面保持打开')
        return {'cancelled':True,'execution':'live','left_open':True}
    except Exception as exc:
        await update(index,'failed','处理失败：'+str(exc)[:220])
        raise
