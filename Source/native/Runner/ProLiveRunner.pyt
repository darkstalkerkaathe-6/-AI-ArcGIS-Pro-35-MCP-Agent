"""Execute one finite in-Pro ArcPy operation, then return control to the UI."""
import ast
import contextlib
import io
import json
import os
import re
import sys
import traceback
import arcpy


class Toolbox:
    def __init__(self):
        self.label = 'Pro Live Runner'
        self.alias = 'proliverunner'
        self.tools = [Execute]


class Execute:
    def __init__(self):
        self.label = 'Execute finite Pro Live operation'
        self.canRunInBackground = False

    def getParameterInfo(self):
        return [arcpy.Parameter(displayName='Local job file', name='job_file', datatype='DEFile',
                                parameterType='Required', direction='Input')]

    def execute(self, parameters, messages):
        job_path = parameters[0].valueAsText
        with open(job_path, encoding='utf-8') as stream:
            job = json.load(stream)
        namespace = {'arcpy': arcpy, '__name__': '__pro_live_operation__'}
        capture = io.StringIO()
        result = {'ok': True}
        trace = open(job['trace'], 'a', encoding='utf-8', buffering=1) if job.get('trace') else None
        watched = {'Fill','FlowDirection','FlowAccumulation','Con','Basin','StreamOrder','StreamToFeature',
                   'RasterToPolygon','Dissolve','Select','CreateFeatureclass','AddField','Hillshade',
                   'createLayout','createMapFrame','createTextElement','createMapSurroundElement',
                   'addDataFromPath','addLayer','save','exportToPDF','exportToPNG','exportToPAGX','deleteElement','deleteItem'}
        previous_profile = sys.getprofile()
        def profile(frame,event,arg):
            if not trace:return
            if event == 'c_call':
                name=getattr(arg,'__name__','')
                if name in watched:
                    module=getattr(arg,'__module__','') or type(getattr(arg,'__self__',None)).__module__
                    trace.write('NATIVE >> '+module+'.'+name+'()\n');trace.flush()
                return
            if event != 'call':return
            module=frame.f_globals.get('__name__','');name=frame.f_code.co_name
            if not module.startswith('arcpy') or name not in watched:return
            args=[]
            for key in frame.f_code.co_varnames[:frame.f_code.co_argcount]:
                if key=='self' or re.search('token|secret|password|credential',key,re.I):continue
                value=frame.f_locals.get(key)
                if isinstance(value,(str,int,float,bool,type(None))):
                    text=repr(value)
                    if re.search('token=|password=|secret=',text,re.I):text="'<redacted>'"
                    args.append(key+'='+text[:160])
            trace.write('ARCPY >> '+module+'.'+name+'('+', '.join(args)+')\n');trace.flush()
        try:
            tree = ast.parse(job['code'])
            last = ast.Expression(tree.body.pop().value) if tree.body and isinstance(tree.body[-1], ast.Expr) else None
            with contextlib.redirect_stdout(capture), contextlib.redirect_stderr(capture):
                with arcpy.EnvManager(addOutputsToMap=False, overwriteOutput=False):
                    if trace:sys.setprofile(profile)
                    exec(compile(tree, '<pro-live>', 'exec'), namespace)
                    if last is not None:
                        value = eval(compile(last, '<pro-live>', 'eval'), namespace)
                        if value is not None:
                            result['value'] = value
        except BaseException as error:
            result = {'ok': False, 'error': type(error).__name__ + ': ' + str(error),
                      'traceback': traceback.format_exc(limit=12)}
        finally:
            sys.setprofile(previous_profile)
            if trace:
                trace.write('RESULT << '+('OK' if result['ok'] else result.get('error','ERROR'))+'\n');trace.close()
        result['stdout'] = capture.getvalue()
        result['messages'] = arcpy.GetMessages()
        temporary = job['output'] + '.tmp'
        with open(temporary, 'w', encoding='utf-8') as stream:
            json.dump(result, stream, ensure_ascii=True, default=str)
        os.replace(temporary, job['output'])
        messages.addMessage('Pro Live finite operation finished: ' + ('OK' if result['ok'] else 'ERROR'))
