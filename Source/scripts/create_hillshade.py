"""Isolate terrain preprocessing from ArcPy's map-rendering objects."""
import sys
import arcpy

arcpy.CheckOutExtension('3D')
arcpy.ddd.HillShade(sys.argv[1],sys.argv[2],315,45)
print('Hillshade completed',flush=True)
# This short-lived worker exits immediately; the process releases its license.
