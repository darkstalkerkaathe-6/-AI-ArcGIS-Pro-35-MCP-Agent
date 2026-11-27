"""Finite display stages; every invocation returns control to Pro for drawing."""
import json
import math
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAYER_NAMES = {'boundary': '研究区边界', 'dem': '高程 (m)', 'cover': '土地利用'}


def _palettes():
    return json.loads((ROOT / 'assets/cartography-profile.json').read_text(encoding='utf-8'))['default_palettes']


def _rgb(values, alpha=100):
    return {'RGB': list(values) + [alpha]}


def _same(layer, path):
    return layer.supports('DATASOURCE') and os.path.normcase(os.path.normpath(layer.dataSource)) == os.path.normcase(os.path.normpath(path))


def _polygon(layer, fill, outline, width):
    sym = layer.symbology
    if hasattr(sym, 'updateRenderer'):
        sym.updateRenderer('SimpleRenderer')
    sym.renderer.symbol.color = _rgb(fill or (255, 255, 255), 100 if fill else 0)
    sym.renderer.symbol.outlineColor = _rgb(outline)
    sym.renderer.symbol.outlineWidth = width
    layer.symbology = sym


def _style_dem(arcpy, layer, path):
    colors = [tuple(c) for c in _palettes()['dem']['colors_rgb']]
    sym = layer.symbology
    sym.updateColorizer('RasterClassifyColorizer')
    sym.colorizer.classificationMethod = 'NaturalBreaks'
    sym.colorizer.breakCount = len(colors)
    layer.symbology = sym
    sym = layer.symbology
    # Round natural breaks for readable legend labels; ManualInterval first, then thresholds and colours.
    bounds = [int(round(b.upperBound)) for b in sym.colorizer.classBreaks]
    minimum = int(math.floor(float(arcpy.management.GetRasterProperties(path, 'MINIMUM')[0])))
    maximum = int(math.ceil(float(arcpy.management.GetRasterProperties(path, 'MAXIMUM')[0])))
    bounds[-1] = maximum
    sym.colorizer.classificationMethod = 'ManualInterval'
    classes = []
    low = minimum
    for item, high, color in zip(sym.colorizer.classBreaks, bounds, colors):
        item.upperBound = high
        item.label = f'{low}–{high}'
        item.color = _rgb(color)
        classes.append({'lower': low, 'upper': high, 'rgb': list(color)})
        low = high
    layer.symbology = sym
    return {'elevation_classes': classes, 'range_m': [minimum, maximum]}


CLCD_ZH = {1: '耕地', 2: '森林', 3: '灌木', 4: '草地', 5: '水体', 6: '冰雪', 7: '裸地', 8: '不透水面', 9: '湿地'}


def _style_cover(m, layer, project=None):
    cover = {int(k): (CLCD_ZH.get(int(k), v['label']), tuple(v['rgb'])) for k, v in _palettes()['clcd'].items()}
    sym = layer.symbology
    if not hasattr(sym, 'updateColorizer'):
        # A TIFF with its own colour map exposes an unsupported colorizer; borrow a supported one first.
        import copy
        candidates = [x for mm in ([m] + (project.listMaps() if project else [])) for x in mm.listLayers()]
        donor = next((x for x in candidates if x.isRasterLayer and hasattr(x.symbology, 'updateColorizer')), None)
        if donor is None:
            raise ValueError('Land-cover colour map cannot be edited and no supported raster colorizer is available')
        definition = layer.getDefinition('V3')
        definition.colorizer = copy.deepcopy(donor.getDefinition('V3').colorizer)
        layer.setDefinition(definition)
        sym = layer.symbology
    sym.updateColorizer('RasterUniqueValueColorizer')
    seen, unknown = [], []
    for group in sym.colorizer.groups:
        for item in group.items:
            code = int(item.values[0][0])
            if code not in cover:
                item.color = _rgb((255, 255, 255), 0)
                unknown.append(code)
                continue
            label, color = cover[code]
            item.label = label
            item.color = _rgb(color)
            seen.append(code)
    layer.symbology = sym
    if unknown:
        # Codes outside the CLCD palette (0 = NoData) would otherwise appear as legend classes.
        definition = layer.getDefinition('V3')
        for group in definition.colorizer.groups:
            group.classes = [c for c in group.classes if int(float(c.values[0])) in cover]
        layer.setDefinition(definition)
    return {'landcover_classes': sorted(seen), 'removed_codes': sorted(unknown)}


def stage(recipe, map_uri, action, output=None):
    import arcpy
    project = arcpy.mp.ArcGISProject('CURRENT')
    maps = [m for m in project.listMaps() if m.URI == map_uri]
    if len(maps) != 1:
        raise ValueError('Target map URI must identify exactly one map')
    m = maps[0]
    if action == 'clear_basemaps':
        removed=[]
        for layer in list(m.listLayers()):
            if layer.isBasemapLayer and any(x.URI==layer.URI for x in m.listLayers()):
                removed.append(layer.name);m.removeLayer(layer)
        return {'map_uri':m.URI,'action':action,'removed_basemaps':removed}
    if action == 'remove':
        removed = []
        for layer in list(m.listLayers()):
            if _same(layer, output):
                removed.append(layer.name)
                m.removeLayer(layer)
        return {'map_uri': m.URI, 'action': action, 'removed': removed, 'path': output}
    if action == 'basemap':
        sources = recipe.get('sources', {})
        added = []
        present = {layer.name for layer in m.listLayers()}
        # Hillshade first to the bottom, then the base below it: base at the bottom, hillshade over it.
        for key in ('hillshade', 'base'):
            path = sources.get(key)
            if not path or not Path(path).exists():
                continue
            layer_file = arcpy.mp.LayerFile(path)
            names = [x.name for x in layer_file.listLayers()]
            if names and names[0] in present:
                continue
            m.addLayer(layer_file, 'BOTTOM')
            added.append(names[0] if names else key)
            if key == 'hillshade':
                for layer in m.listLayers():
                    if names and layer.name == names[0] and layer.supports('TRANSPARENCY'):
                        layer.transparency = 48
        return {'map_uri': m.URI, 'action': action, 'added': added}
    if action.startswith('style_'):
        kind = action[6:]
        layers = [layer for layer in m.listLayers() if _same(layer, output)]
        if not layers:
            raise ValueError('Display the output before styling it: ' + str(output))
        layer = layers[0]
        result = {'map_uri': m.URI, 'layer_uri': layer.URI, 'action': action, 'path': output}
        if kind == 'boundary':
            _polygon(layer, None, (45, 45, 45), 1.5)
            layer.name = LAYER_NAMES['boundary']
            source = recipe['sources'].get('administrative', recipe['sources'].get('province'))
            for other in m.listLayers():
                if source and _same(other, source):
                    other.setSelectionSet([], 'NEW')
                    _polygon(other, (246, 246, 239), (150, 150, 150), 0.4)
        elif kind == 'dem':
            result.update(_style_dem(arcpy, layer, output))
            layer.name = LAYER_NAMES['dem']
        elif kind == 'cover':
            result.update(_style_cover(m, layer))
            layer.name = LAYER_NAMES['cover'] + ' (' + str(recipe.get('year', '')) + ')'
        else:
            raise ValueError('Unknown style ' + kind)
        return result
    path = recipe['sources'].get('administrative',recipe['sources'].get('province')) if action in ('source', 'select') else output
    if not path:
        raise ValueError('Missing display source')
    layers = [layer for layer in m.listLayers() if _same(layer, path)]
    if action == 'select':
        if not layers:
            raise ValueError('Show national provinces before selecting the study area')
        layer = layers[0]
        from admin_catalog import where_clause
        selection=dict(recipe['selection'],name=recipe['region'])
        with arcpy.da.SearchCursor(path, ['OID@'], where_clause(arcpy,path,selection)) as rows:
            ids = [row[0] for row in rows]
        if len(ids) != selection.get('feature_count',1):
            raise ValueError('Selection differs from administrative index; no selection changed')
        layer.setSelectionSet(ids, 'NEW')
    else:
        layer = layers[0] if layers else m.addDataFromPath(path)
        layer.visible = True
        if action == 'source' and not layers:
            layer.name = {'province':'全国省界','city':'全国市界','county':'全国县界','town':'全国乡镇界'}.get(recipe.get('level','province'),'行政区界')+' · 提取来源'
        if action == 'output':
            m.moveLayer(m.listLayers()[0], layer, 'BEFORE') if m.listLayers()[0].URI != layer.URI else None
            # The study-area outline stays above rasters added after it.
            outline = [x for x in m.listLayers() if x.name == LAYER_NAMES['boundary'] and x.URI != layer.URI]
            if outline:
                m.moveLayer(layer, outline[0], 'BEFORE')
    return {'map_uri': m.URI, 'layer_uri': layer.URI, 'action': action, 'path': path}
