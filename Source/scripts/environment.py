"""Locate the licensed Pro Python without importing ArcPy in the MCP process."""
import os
from pathlib import Path
import winreg


def find_pro_python():
    override=os.environ.get('PRO_LIVE_ARCPY_PYTHON')
    if override:
        path=Path(override)
        if not path.is_file(): raise FileNotFoundError(override)
        return str(path)
    for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive,r'SOFTWARE\ESRI\ArcGISPro') as key:
                directory=winreg.QueryValueEx(key,'InstallDir')[0]
            path=Path(directory)/'bin/Python/envs/arcgispro-py3/python.exe'
            if path.is_file(): return str(path)
        except OSError: pass
    raise FileNotFoundError('ArcGIS Pro Python was not found. Set PRO_LIVE_ARCPY_PYTHON.')
