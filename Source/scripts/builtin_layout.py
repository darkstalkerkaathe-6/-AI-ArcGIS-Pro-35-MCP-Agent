"""Deterministic A3 study-area figures built from the tutorial series.

Templates
- triple: (a) location, (b) elevation, (c) land cover            (Shaanxi series)
- inset:  one large elevation map with the China locator inset     (Guizhou series)
- pair:   China locator beside the elevation map, connector lines  (Yunnan series)

Runs inside Pro in finite stages (maps -> native layer adds by the host -> style -> layout),
before the layout view is opened. Layers are never created here: the host adds them natively.
Typography follows the cartography profile: Chinese in SimSun, Latin and numbers in Times New Roman.
"""
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WKID = 102012
PAGE = (420.0, 297.0)
MARGIN = 8.0
CJK = re.compile(r'([⺀-鿿　-〿＀-￯]+)')
TEMPLATES = {
    'triple': ('locator', 'relief', 'cover'),
    'inset': ('locator', 'relief'),
    'pair': ('locator', 'relief'),
}
MAP_SUFFIX = {'locator': '_区位', 'relief': '_高程', 'cover': '_土地利用'}
NOTES = {
    'triple': '(b) and (c) share one extent and scale; (a) shows all of China with the study area highlighted.',
    'inset': 'One elevation map; the China locator (with the South China Sea) is an inset in the least covered corner.',
    'pair': '(a) China locator with the study area highlighted, linked by connector lines to (b) the elevation map.',
    'panels': 'Equal panels sharing one extent, scale and classification.',
}


# Optional figure settings (builtin_layout args). Defaults keep the profile standard.
LAYOUT_OPTIONS = ('english', 'dem_style', 'dem_colors', 'north_arrow', 'north_arrow_size', 'graticule_sides',
                  'locator_style', 'outline_color', 'outline_width')
DEM_RAMPS = {
    # low -> high
    'purple_green': [[108, 40, 165], [205, 170, 225], [248, 248, 205], [150, 210, 105], [14, 125, 36]],
    'terrain': [[76, 115, 0], [166, 205, 97], [239, 241, 145], [221, 172, 82], [160, 88, 0]],
    'green_brown': [[56, 128, 54], [168, 210, 120], [250, 240, 180], [205, 150, 80], [130, 70, 30]],
}
NORTH_ARROWS = {
    'default': ('ArcGIS 指北针 3', 'ArcGIS North 3', 'ArcGIS North Arrow 3'),
    'compass': ('罗盘北 1', 'Compass North 1'),
    'compass_rose': ('EVC 罗盘玫瑰', 'EVC Compass Rose'),
}
LAYER_EN = {'高程 (m)': 'Elevation', '市界': 'City boundary', '省界': 'Province boundary', '研究区边界': 'Study area',
            '土地利用': 'Land cover', '研究区': 'Study area', '十段线': 'Decadal line', '国界线': 'National boundary'}
TEXT_EN = {'图例': 'Legend', '高程 (m)': 'Elevation (m)', '土地利用': 'Land cover', '(a) 研究区区位': '(a) Location',
           '(b) 高程': '(b) Elevation', '(c) 土地利用': '(c) Land cover'}


def check_options(options):
    """Validate builtin_layout options; unknown keys and bad values are errors the caller can fix."""
    options = dict(options or {})
    unknown = set(options) - set(LAYOUT_OPTIONS)
    if unknown:
        raise ValueError('unknown layout options: %s (allowed: %s)' % (', '.join(sorted(unknown)), ', '.join(LAYOUT_OPTIONS)))
    if options.get('dem_style', 'classes') not in ('classes', 'stretch'):
        raise ValueError('dem_style must be classes or stretch')
    if options.get('graticule_sides', 'left_bottom') not in ('left_bottom', 'all'):
        raise ValueError('graticule_sides must be left_bottom or all')
    if options.get('locator_style', 'basemap') not in ('basemap', 'plain'):
        raise ValueError('locator_style must be basemap or plain')
    colors = options.get('dem_colors')
    if colors is not None:
        if isinstance(colors, str):
            if colors not in DEM_RAMPS:
                raise ValueError('dem_colors must be one of %s or a list of [r,g,b] from low to high' % ', '.join(DEM_RAMPS))
        elif not (isinstance(colors, list) and len(colors) >= 2 and all(isinstance(c, list) and len(c) == 3 for c in colors)):
            raise ValueError('dem_colors must be a preset name or at least two [r,g,b] colours from low to high')
    outline = options.get('outline_color')
    if outline is not None and not (isinstance(outline, list) and len(outline) == 3):
        raise ValueError('outline_color must be [r,g,b]')
    for key in ('outline_width', 'north_arrow_size'):
        if key in options and not (isinstance(options[key], (int, float)) and options[key] > 0):
            raise ValueError(key + ' must be a positive number')
    return options


def dem_ramp(options):
    colors = (options or {}).get('dem_colors')
    if colors is None:
        return DEM_RAMPS['purple_green' if (options or {}).get('dem_style') == 'stretch' else 'terrain']
    return DEM_RAMPS[colors] if isinstance(colors, str) else colors


_NAMES_EN = None


def english_name(name):
    """Short English label for a province or prefecture name of the resource pack (assets/admin-names-en.json)."""
    global _NAMES_EN
    if _NAMES_EN is None:
        path = ROOT / 'assets/admin-names-en.json'
        table = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        _NAMES_EN = dict(table.get('city', {}), **table.get('province', {}))
    return _NAMES_EN.get(name)


def _vb():
    # Pro keeps imported modules for its whole session; reload so an updated helper is used.
    import importlib
    import visible_builtin
    return importlib.reload(visible_builtin)


def _profile():
    return json.loads((ROOT / 'assets/cartography-profile.json').read_text(encoding='utf-8'))


def mixed(text):
    """Times New Roman text with Chinese runs switched to SimSun via formatting tags."""
    return CJK.sub(r'<FNT name="SimSun">\1</FNT>', text)


def template_for(recipe, requested=None):
    """Explicit choice wins; otherwise three panels when land cover was processed, else the inset map."""
    if requested:
        if requested not in TEMPLATES:
            raise ValueError('template must be one of ' + ', '.join(TEMPLATES))
        return requested
    return 'triple' if 'clip_cover' in recipe.get('sequence', []) else 'inset'


def sources(recipe, folder, template='triple'):
    folder = Path(folder)
    src = recipe.get('sources', {})
    province = src.get('province')
    if not (src.get('dem') and province):
        raise ValueError('builtin_layout needs a terrain recipe (not boundary_only)')
    if template == 'triple' and 'clip_cover' not in recipe.get('sequence', []):
        raise ValueError('template triple needs land cover; plan with landcover=true or choose inset/pair')
    lines = Path(province).parents[1] / '6.十段线_中国陆上边界线_海岸线_国界线'
    paths = {
        'boundary': str(folder / 'study.gdb' / 'boundary'),
        'cities': str(folder / 'study.gdb' / 'cities'),
        'dem': str(folder / 'rasters' / 'dem.tif'),
        'cover': str(folder / 'rasters' / 'cover.tif'),
        'provinces': province,
        'national': str(lines / '国界线.shp'),
        'tenline': str(lines / '十段线.shp'),
        'base': src.get('base'),
        'hillshade': src.get('hillshade'),
    }
    needed = ('boundary', 'dem', 'cover') if template == 'triple' else ('boundary', 'dem')
    for key in needed:
        if not Path(paths[key]).exists() and not Path(paths[key]).parent.suffix == '.gdb':
            raise FileNotFoundError('Run builtin_run first; missing ' + key + ': ' + paths[key])
    return paths


BASEMAPS = {'topo': 'World Topographic Map - No Labels.lyrx', 'terrain': 'World_Terrain_Base.lyrx',
            'terrain2': 'World_Terrain_Base2.lyrx'}


def basemap_layers(recipe, choice='topo'):
    """Profile default: the base map with World Hillshade over it, for every map.
    choice: 'topo' (default), 'terrain' (World Terrain Base), 'terrain2' (World_Terrain_Base2),
    'hillshade' (World Hillshade alone, opaque grey relief) or 'none'.
    Both go to the bottom: hillshade first, then the base below it."""
    if choice in (None, '', 'none', False):
        return []
    src = recipe.get('sources', {})
    if choice == 'hillshade':
        return [{'path': src['hillshade'], 'position': 'bottom', 'transparency': 0}] if src.get('hillshade') and Path(src['hillshade']).exists() else []
    if choice not in BASEMAPS:
        raise ValueError('basemap must be topo, terrain, terrain2, hillshade or none')
    folder = Path(src['base']).parent if src.get('base') else None
    base = folder / BASEMAPS[choice] if folder else None
    layers = []
    if src.get('hillshade') and Path(src['hillshade']).exists():
        layers.append({'path': src['hillshade'], 'position': 'bottom', 'transparency': _profile().get('hillshade_transparency_percent', 48)})
    if base and base.exists():
        layers.append({'path': str(base), 'position': 'bottom'})
    return layers


def _has_cities(recipe, p):
    return Path(p['cities']).parent.exists() and recipe.get('level', 'province') == 'province'


def layer_plan(recipe, folder, basemap='topo', template='triple', options=None):
    """Native add order per map (each add goes on top unless position=bottom)."""
    p = sources(recipe, folder, template)
    exists = lambda key: p.get(key) and (Path(p[key]).exists() or Path(p[key]).parent.suffix == '.gdb')
    plan = {key: list(basemap_layers(recipe, basemap)) for key in TEMPLATES[template]}
    if (options or {}).get('locator_style') == 'plain':
        plan['locator'] = []  # white locator: provinces on a white background, no basemap
    plan['locator'] += [{'path': p['provinces'], 'name': '省界'}]
    plan['locator'] += [{'path': p[k], 'name': n} for k, n in (('national', '国界线'), ('tenline', '十段线')) if exists(k)]
    plan['locator'] += [{'path': p['boundary'], 'name': '研究区'}]
    rasters = (('relief', 'dem', '高程 (m)'), ('cover', 'cover', '土地利用'))
    for key, raster, name in rasters:
        if key not in plan:
            continue
        if template != 'triple' and key == 'relief':
            # Single-map templates show the neighbouring provinces with their names.
            plan[key].append({'path': p['provinces'], 'name': '省界'})
        plan[key].append({'path': p[raster], 'name': name})
        if _has_cities(recipe, p):
            plan[key].append({'path': p['cities'], 'name': '市界'})
        plan[key].append({'path': p['boundary'], 'name': '研究区边界'})
    return plan


def _rect(arcpy, x, y, w, h):
    return arcpy.Polygon(arcpy.Array([arcpy.Point(x, y), arcpy.Point(x, y + h), arcpy.Point(x + w, y + h), arcpy.Point(x + w, y), arcpy.Point(x, y)]))


def _map(project, uri):
    found = [m for m in project.listMaps() if m.URI == uri]
    if len(found) != 1:
        raise ValueError('Map not found: ' + uri)
    return found[0]


def make_maps(recipe, template='triple'):
    import arcpy
    project = arcpy.mp.ArcGISProject('CURRENT')
    keys = TEMPLATES[template]
    names = [recipe['region'] + MAP_SUFFIX[k] for k in keys]
    existing = {m.name for m in project.listMaps()}
    suffix, index = '', 1
    while any(n + suffix in existing for n in names):
        index += 1
        suffix = '_%d' % index
    result = {}
    for key, name in zip(keys, names):
        m = project.createMap(name + suffix, 'MAP')
        for layer in list(m.listLayers()):
            m.removeLayer(layer)
        # New maps default to Web Mercator; frames are computed in the study CRS.
        m.spatialReference = arcpy.SpatialReference(WKID)
        result[key] = m.URI
    return {'maps': result, 'suffix': suffix}


def _line(layer, color, width):
    import arcpy
    if arcpy.Describe(layer.dataSource).shapeType == 'Polygon':
        # e.g. 国界线.shp is a polygon: draw only its outline.
        _vb()._polygon(layer, None, color, width)
        return
    sym = layer.symbology
    if hasattr(sym, 'renderer'):
        sym.renderer.symbol.color = {'RGB': list(color) + [100]}
        sym.renderer.symbol.size = width
        layer.symbology = sym


def _layer(m, path, name=None):
    import os
    want = os.path.normcase(os.path.normpath(path))
    for layer in m.listLayers():
        if layer.supports('DATASOURCE') and os.path.normcase(os.path.normpath(layer.dataSource)) == want and (name is None or layer.name == name):
            return layer
    raise ValueError('Layer missing from map %s: %s' % (m.name, path))


def _labels(layer, field, size, color, where=None, italic=False, english=False):
    """Names in SimSun (English: Times New Roman bold from assets/admin-names-en.json), plain text without
    a halo (owner's standard since 2026-11-02); never shrunk below the profile size.
    Returns a warning text or None."""
    import arcpy
    if field not in [f.name for f in arcpy.ListFields(layer.dataSource)]:
        return 'label field %s missing in %s' % (field, layer.name)
    label = layer.listLabelClasses()[0]
    warning = None
    if english:
        names = sorted({row[0] for row in arcpy.da.SearchCursor(layer.dataSource, [field]) if row[0]})
        pairs = [(n, english_name(n)) for n in names]
        missing = [n for n, e in pairs if not e]
        if missing:
            warning = 'no English name for %s (kept Chinese; add it to assets/admin-names-en.json)' % ', '.join(missing)
        cases = ', '.join('"%s", "%s"' % (n, e) for n, e in pairs if e)
        label.expression = ('Decode($feature.%s, %s, $feature.%s)' % (field, cases, field)) if cases else '$feature.' + field
    else:
        label.expression = '$feature.' + field
    if where:
        label.SQLQuery = where
    cim = label.getDefinition('V3')
    cim.expressionEngine = 'Arcade'
    symbol = cim.textSymbol.symbol
    symbol.height = size
    symbol.fontFamilyName = 'Times New Roman' if english else 'SimSun'
    symbol.fontStyleName = ('Bold Italic' if italic else 'Bold') if english else ('Italic' if italic else 'Regular')
    symbol.symbol.symbolLayers[0].color.values = list(color) + [100]
    symbol.haloSymbol = None
    symbol.haloSize = 0
    props = getattr(cim, 'maplexLabelPlacementProperties', None)
    if props is not None and hasattr(props, 'canReduceFontSize'):
        props.canReduceFontSize = False
    label.setDefinition(cim)
    layer.showLabels = True
    return warning


def _rgb_cim(arcpy, color, alpha=100):
    value = arcpy.cim.CreateCIMObjectFromClassName('CIMRGBColor', 'V3')
    value.values = list(color) + [alpha]
    return value


def _strokes(layer, strokes, fill=None):
    """Replace a simple renderer's symbol by stacked strokes [(rgb, width), ...] (first on top) and an
    optional fill: e.g. a dark line over a wide grey one gives the haloed national boundary."""
    import arcpy
    cim = layer.getDefinition('V3')
    parts = []
    for color, width in strokes:
        stroke = arcpy.cim.CreateCIMObjectFromClassName('CIMSolidStroke', 'V3')
        stroke.color, stroke.width, stroke.enable = _rgb_cim(arcpy, color), width, True
        stroke.capStyle, stroke.joinStyle = 'Round', 'Round'
        parts.append(stroke)
    if fill is not None:
        solid = arcpy.cim.CreateCIMObjectFromClassName('CIMSolidFill', 'V3')
        solid.color, solid.enable = _rgb_cim(arcpy, fill), True
        parts.append(solid)
    cim.renderer.symbol.symbol.symbolLayers = parts
    layer.setDefinition(cim)


def _stretch_dem(arcpy, layer, path, colors, english=False):
    """Continuous elevation: standard-deviation stretch (2.5) over a multi-stop ramp, legend labelled with
    the real minimum and maximum."""
    sym = layer.symbology
    sym.updateColorizer('RasterStretchColorizer')
    layer.symbology = sym
    minimum = int(math.floor(float(arcpy.management.GetRasterProperties(path, 'MINIMUM')[0])))
    maximum = int(math.ceil(float(arcpy.management.GetRasterProperties(path, 'MAXIMUM')[0])))
    cim = layer.getDefinition('V3')
    colorizer = cim.colorizer
    ramp = arcpy.cim.CreateCIMObjectFromClassName('CIMMultipartColorRamp', 'V3')
    parts = []
    for low, high in zip(colors, colors[1:]):
        part = arcpy.cim.CreateCIMObjectFromClassName('CIMLinearContinuousColorRamp', 'V3')
        part.fromColor, part.toColor = _rgb_cim(arcpy, low), _rgb_cim(arcpy, high)
        parts.append(part)
    ramp.colorRamps, ramp.weights = parts, [1.0] * len(parts)
    colorizer.colorRamp = ramp
    colorizer.stretchType = 'StandardDeviations'
    colorizer.standardDeviationParam = 2.5
    high_label = 'High:%d(m)' % maximum if english else '%d' % maximum
    low_label = 'Low:%d(m)' % minimum if english else '%d' % minimum
    for item in colorizer.stretchClasses or []:
        if item.label:
            item.label = high_label if item.value >= (minimum + maximum) / 2.0 else low_label
    layer.setDefinition(cim)
    return {'dem_style': 'stretch', 'range_m': [minimum, maximum], 'stretch': 'standard deviations 2.5', 'ramp': colors}


def _english_cover(layer):
    """Land-cover legend labels in English (CLCD labels of the profile)."""
    clcd = _profile()['default_palettes']['clcd']
    to_en = {zh: clcd[str(code)]['label'] for code, zh in _vb().CLCD_ZH.items() if str(code) in clcd}
    sym = layer.symbology
    for group in sym.colorizer.groups:
        for item in group.items:
            item.label = to_en.get(item.label, item.label)
    layer.symbology = sym


def style(recipe, folder, maps, template='triple', options=None):
    import arcpy
    options = check_options(options)
    english = bool(options.get('english'))
    vb = _vb()
    project = arcpy.mp.ArcGISProject('CURRENT')
    p = sources(recipe, folder, template)
    locator, relief = _map(project, maps['locator']), _map(project, maps['relief'])
    if options.get('locator_style') == 'plain':
        # White locator: white provinces with black lines, national boundary and ten-dash line with a grey
        # casing, the study area in green with a red outline.
        definition = locator.getDefinition('V3')
        definition.backgroundColor = _rgb_cim(arcpy, (255, 255, 255))
        locator.setDefinition(definition)
        _strokes(_layer(locator, p['provinces']), [((0, 0, 0), 0.5)], (255, 255, 255))
        _strokes(_layer(locator, p['boundary']), [((230, 0, 0), 0.8)], (146, 208, 30))
        for key in ('national', 'tenline'):
            try:
                _strokes(_layer(locator, p[key]), [((40, 40, 40), 1.0), ((175, 175, 175), 3.4)])
            except ValueError:
                pass
    else:
        vb._polygon(_layer(locator, p['provinces']), (246, 246, 239), (150, 150, 150), 0.4)
        vb._polygon(_layer(locator, p['boundary']), (218, 126, 62), (110, 60, 30), 0.6)
        for key in ('national', 'tenline'):
            try:
                _line(_layer(locator, p[key]), (60, 60, 60), 1.0)
            except ValueError:
                pass
    report, warnings = {}, []
    dem = _layer(relief, p['dem'])
    if options.get('dem_style') == 'stretch':
        report.update(_stretch_dem(arcpy, dem, p['dem'], dem_ramp(options), english))
    else:
        report.update(vb._style_dem(arcpy, dem, p['dem']))
    targets = [relief]
    if template == 'triple':
        cover = _map(project, maps['cover'])
        report.update(vb._style_cover(cover, _layer(cover, p['cover']), project))
        if english:
            _english_cover(_layer(cover, p['cover']))
        targets.append(cover)
    labels_pt = _profile()['fonts'].get('labels_pt', 22)
    selection = recipe.get('selection', {})
    outline = options.get('outline_color', (35, 35, 35))
    width = options.get('outline_width', 2.0 if template != 'triple' else 1.5)
    for m in targets:
        vb._polygon(_layer(m, p['boundary']), None, outline, width)
        try:
            cities = _layer(m, p['cities'])
            vb._polygon(cities, None, (110, 110, 110), 0.8 if template != 'triple' else 0.5)
            if template != 'triple':
                warnings.append(_labels(cities, selection.get('city_name_field', '市名'), labels_pt,
                                        (0, 0, 0) if english else (25, 25, 25), english=english))
        except ValueError:
            pass
    if template != 'triple':
        # Neighbouring province names are placed as layout text by the figure, clear of insets and legends.
        vb._polygon(_layer(relief, p['provinces']), None, (95, 95, 95), 0.8)
    if english:
        # Layer names feed the legends.
        for m in [locator] + targets:
            for layer in m.listLayers():
                if layer.name in LAYER_EN:
                    layer.name = LAYER_EN[layer.name]
    report['warnings'] = [w for w in warnings if w]
    report['options'] = options
    return report


def _nice(value, steps):
    return min(steps, key=lambda s: abs(s - value))


def _fonts(obj, size=None, family='Times New Roman', seen=None):
    """Set every CIMTextSymbol below obj."""
    seen = seen if seen is not None else set()
    if isinstance(obj, (str, int, float, bool, type(None))) or id(obj) in seen:
        return
    seen.add(id(obj))
    if isinstance(obj, list):
        for value in obj:
            _fonts(value, size, family, seen)
        return
    if obj.__class__.__name__ == 'CIMTextSymbol':
        if size:
            obj.height = size
        obj.fontFamilyName = family
        obj.fontStyleName = 'Regular'
    if hasattr(obj, '__dict__'):
        for value in list(obj.__dict__.values()):
            if not isinstance(value, (property, type)):
                _fonts(value, size, family, seen)


def _anchor(element, name):
    try:
        element.setAnchor(name)
    except Exception:
        pass


def _box(element):
    _anchor(element, 'BOTTOM_LEFT_CORNER')
    return [element.elementPositionX, element.elementPositionY, element.elementWidth, element.elementHeight]


def _extent_to(arcpy, extent, aspect, pad=1.06):
    """Grow the extent to the frame aspect (width/height) around its centre."""
    cx, cy = (extent.XMin + extent.XMax) / 2, (extent.YMin + extent.YMax) / 2
    w, h = extent.width * pad, extent.height * pad
    if w / h < aspect:
        w = h * aspect
    else:
        h = w / aspect
    return arcpy.Extent(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, spatial_reference=arcpy.SpatialReference(WKID))


def arrange(aspect, pad=1.06):
    """Triple template: side-by-side or stacked main panels, whichever draws the region larger.
    Each frame takes the region's shape (plus padding) so no panel is mostly empty background."""
    # The right margin leaves room for a longitude label centred on the frame's right edge.
    left, right, top, bottom = 141.0, PAGE[0] - MARGIN - 9.0, PAGE[1] - MARGIN - 12.0, MARGIN + 13.0
    gutter = 17.0  # room for latitude labels left of a panel
    def fit(w, h):
        return (w, min(h, w / aspect)) if w / h <= aspect else (h * aspect, h)
    candidates = []
    w, h = fit((right - left - 2 * gutter - 3) / 2, top - bottom)
    # Side by side reads best for comparing panels: keep it unless stacking is clearly larger.
    candidates.append(('side', h * 1.1, [(left + gutter, top - h, w, h), (left + 2 * gutter + w + 3, top - h, w, h)]))
    w2, h2 = fit(right - left - gutter, (top - bottom - 25.0) / 2)
    x2 = left + gutter + (right - left - gutter - w2) / 2  # centred in the free width
    candidates.append(('stacked', h2, [(x2, top - h2, w2, h2), (x2, top - 2 * h2 - 25.0, w2, h2)]))
    return max(candidates, key=lambda c: c[1])


def arrange_pair(aspect, china_aspect=1.3):
    """Pair template: locator and elevation panels side by side at one height, centred on the page."""
    gutter, gap = 17.0, 18.0
    usable = PAGE[0] - 2 * MARGIN - 2 * gutter - gap - 9.0
    height = min(PAGE[1] - 2 * MARGIN - 12.0 - 13.0, usable / (china_aspect + aspect))
    wl, wr = height * china_aspect, height * aspect
    x = MARGIN + gutter + (usable - wl - wr) / 2
    y = MARGIN + 13.0 + (PAGE[1] - 2 * MARGIN - 25.0 - height) / 2
    return [(x, y, wl, height), (x + wl + gap + gutter, y, wr, height)]


CORNERS = ('TOP_RIGHT', 'TOP_LEFT', 'BOTTOM_LEFT', 'BOTTOM_RIGHT')


class Figure:
    """Shared layout machinery for all templates."""

    def __init__(self, recipe, folder, maps, template, options=None):
        import arcpy
        self.arcpy = arcpy
        self.options = check_options(options)
        self.recipe, self.folder, self.template = recipe, Path(folder), template
        self.profile = _profile()
        self.fonts = self.profile['fonts']
        self.latin = self.fonts.get('latin', 'Times New Roman')
        self.project = arcpy.mp.ArcGISProject('CURRENT')
        self.p = sources(recipe, folder, template)
        self.maps = {k: _map(self.project, uri) for k, uri in maps.items()}
        self.sr = arcpy.SpatialReference(WKID)
        name = recipe['region'] + '研究区图'
        taken = {l.name for l in self.project.listLayouts()}
        base, index = name, 1
        while name in taken:
            index += 1
            name = '%s_%d' % (base, index)
        self.name = name
        self.layout = self.project.createLayout(PAGE[0], PAGE[1], 'MILLIMETER', name)
        self.warnings, self.legends = [], []
        # Study extent and footprint from the projected boundary geometry itself.
        shapes = [row[0] for row in arcpy.da.SearchCursor(self.p['boundary'], ['SHAPE@'], spatial_reference=self.sr)]
        self.study = arcpy.Extent(min(s.extent.XMin for s in shapes), min(s.extent.YMin for s in shapes),
                                  max(s.extent.XMax for s in shapes), max(s.extent.YMax for s in shapes))
        area = shapes[0]
        for shape in shapes[1:]:
            area = area.union(shape)
        self.area = area

    @property
    def opts(self):
        # builtin_figure builds a Figure without __init__ and may set options itself.
        return getattr(self, 'options', None) or {}

    def t(self, text):
        """Fixed figure text in English when requested (titles, legend headings)."""
        if not self.opts.get('english'):
            return text
        for zh, en in TEXT_EN.items():
            if text.startswith(zh):
                return en + text[len(zh):]
        return text

    def ln(self, name):
        """Layer name as it appears in the map (style() renames layers for English figures)."""
        return LAYER_EN.get(name, name) if self.opts.get('english') else name

    # --- frames ----------------------------------------------------------------------------
    def frame(self, key, box, name, extent=None, pad=1.06):
        x, y, w, h = box
        frame = self.layout.createMapFrame(_rect(self.arcpy, x, y, w, h), self.maps[key], name)
        frame.camera.setExtent(_extent_to(self.arcpy, extent or self.study, w / h, pad))
        return frame

    def china(self, south=15):
        arcpy = self.arcpy
        clip = arcpy.Extent(73, south, 136, 55, spatial_reference=arcpy.SpatialReference(4326)).polygon
        parts = []
        with arcpy.da.SearchCursor(self.p['provinces'], ['SHAPE@'], spatial_reference=arcpy.SpatialReference(4326)) as rows:
            for (shape,) in rows:
                part = shape.intersect(clip, 4)
                if part and part.pointCount:
                    parts.append(part.projectAs(self.sr).extent)
        return arcpy.Extent(min(e.XMin for e in parts), min(e.YMin for e in parts), max(e.XMax for e in parts), max(e.YMax for e in parts))

    def sea_inset(self, parent):
        x, y, w, h = _box(parent)
        sw = max(18.0, min(26.0 if w < 200 else 34.0, w * 0.2))  # larger on a single big map
        sh = sw * 33.0 / 24.0
        sea = self.layout.createMapFrame(_rect(self.arcpy, x + w - sw - 1.5, y + 1.5, sw, sh), parent.map, '南海诸岛')
        extent = self.arcpy.Extent(106, 3, 123, 24, spatial_reference=self.arcpy.SpatialReference(4326)).polygon.projectAs(self.sr).extent
        sea.camera.setExtent(_extent_to(self.arcpy, extent, sw / sh, 1.0))
        return sea

    # --- text, legends, surrounds -----------------------------------------------------------
    def title(self, text, x, y, size=None):
        element = self.project.createTextElement(self.layout, self.arcpy.Point(x, y), 'POINT', mixed(self.t(text)),
                                                 size or self.fonts['panel_title_pt'], self.latin, 'Regular', name=text)
        _anchor(element, 'BOTTOM_LEFT_CORNER')
        element.elementPositionX, element.elementPositionY = x, y
        return element

    def legend(self, frame, layer_names, heading, columns=1, chinese_labels=False, x=0.0, top=100.0):
        arcpy = self.arcpy
        name = heading.strip() + '图例'
        if name == '图例' or self.layout.listElements('LEGEND_ELEMENT', name):
            name = frame.name + '_图例'  # one legend per panel: names must differ (reveal order uses them)
        element = self.layout.createMapSurroundElement(_rect(arcpy, x, top - 60, 125, 60), 'LEGEND', frame, None, name)
        layer_names = [self.ln(n) for n in layer_names]
        stretch = self.opts.get('dem_style') == 'stretch'
        dem_name = self.ln('高程 (m)')
        for item in list(element.items):
            if item.name not in layer_names:
                element.removeItem(item)
        element.title = mixed(self.t(heading))
        cim = element.getDefinition('V3')
        cim.showTitle = True
        cim.autoAdd = False
        cim.autoFonts = False
        cim.fittingStrategy = 'AdjustFrame'
        cim.columns = columns
        _fonts(cim, self.fonts['legend_pt'], self.latin)
        if getattr(cim, 'titleSymbol', None):
            cim.titleSymbol.symbol.height = self.fonts['legend_title_pt']
            if self.opts.get('english'):
                cim.titleSymbol.symbol.fontStyleName = 'Bold'
        order = {n: i for i, n in enumerate(layer_names)}
        cim.items = sorted(cim.items, key=lambda i: order.get(i.name, 99))
        for item in cim.items:
            # The classified raster gets its layer name as heading over its classes;
            # simple outline layers (市界/省界) are a single patch labelled with the layer name.
            item.showLayerName = item.name == layer_names[0] and len(layer_names) > 1
            item.showHeading = False
            item.showDescription = False
            item.patchWidth = 15
            item.patchHeight = 9
            if stretch and item.name == dem_name:
                # A continuous colour bar: English labels carry the unit ("High:2833(m)"); Chinese ones are
                # plain numbers under the layer name "高程 (m)".
                item.showLayerName = not self.opts.get('english') and len(layer_names) > 1
                item.patchWidth, item.patchHeight = 16, 46
            elif stretch:
                item.patchWidth, item.patchHeight = 30, 14
            for attr in ('labelSymbol', 'layerNameSymbol'):
                symbol = getattr(item, attr, None)
                # Layer names in Chinese get SimSun; an English heading stays in the Latin font.
                cjk_name = any('一' <= ch <= '鿿' for ch in item.name)
                if symbol is not None and (chinese_labels or (attr == 'layerNameSymbol' and cjk_name)):
                    symbol.symbol.fontFamilyName = self.fonts.get('chinese', 'SimSun')
        element.setDefinition(cim)
        _anchor(element, 'TOP_LEFT_CORNER')
        element.elementPositionX, element.elementPositionY = x, top
        self.legends.append(element)
        return element

    def grid(self, frame, interval, latitude_edge=0, latitudes=True, longitudes=True, all_sides=False, longitude_edge=3, size=None):
        """latitudes/longitudes False: no labels on that axis (small multiples label only the outer
        panels: latitudes in the left column, longitudes in the bottom row). all_sides: latitudes left and
        right, longitudes top and bottom."""
        arcpy = self.arcpy
        style = [s for s in self.project.listStyleItems('ArcGIS 2D', 'GRID') if s.name in ('黑色水平标注经纬网', 'Black Horizontal Label Graticule')]
        if not style:
            self.warnings.append('graticule style not found')
            return
        frame.addGrid(style[0])
        cim = frame.getDefinition('V3')
        grid = cim.grids[-1]
        grid.isAutoScaled = False
        kept, ticks = [], set()
        for line in grid.gridLines:
            if line.elementType == 'Line':
                continue  # ticks and labels only; no lines across the data
            if not (latitudes if line.gridLineOrientation == 'EastWest' else longitudes):
                continue
            if line.elementType == 'Tick':
                if line.gridLineOrientation in ticks:
                    continue
                ticks.add(line.gridLineOrientation)
            if getattr(line, 'pattern', None):
                line.pattern.interval = interval
            latitude = line.gridLineOrientation == 'EastWest'
            for name in ('fromTick', 'toTick'):
                tick = getattr(line, name, None)
                if not tick:
                    continue
                # Rectangle edges: 0 left, 1 top, 2 right, 3 bottom.
                if all_sides:
                    tick.edgeAffinity = [0, 2] if latitude else [1, 3]
                else:
                    tick.edgeAffinity = [latitude_edge] if latitude else [longitude_edge]
                endpoint = getattr(tick, 'gridEndpoint', None)
                if endpoint and getattr(endpoint, 'gridLabelTemplate', None):
                    # Directions off: a Chinese Pro otherwise adds 北/东 itself ("30°北°N").
                    endpoint.gridLabelTemplate.dynamicStringTemplate = '<dyn type="grid" units="dms" decimalPlaces="0" showDirections="False" showZeroMinutes="False" showZeroSeconds="False"/>' + ('N' if latitude else 'E')
                    endpoint.drawLabelsParallel = latitude
                    endpoint.offset = 1.5
            kept.append(line)
        grid.gridLines = kept
        edges = []
        for index in range(4):
            edge = arcpy.cim.CreateCIMObjectFromClassName('CIMMapGridEdge', 'V3')
            edge.partIndex = 0
            edge.segmentIndices = [index]
            edges.append(edge)
        grid.mapGridEdges = edges
        _fonts(grid, size or self.fonts['graticules_pt'], self.latin)
        frame.setDefinition(cim)

    def interval(self, frame, target=4.0):
        shown = frame.camera.getExtent().polygon.projectAs(self.arcpy.SpatialReference(4326)).extent
        return _nice(max(shown.width, shown.height) / target, [0.25, 0.5, 1, 2, 3, 5, 10, 20])

    def arrow_style(self):
        """Owner's standard since 2026-10-19: ArcGIS North Arrow 3 (ArcGIS 2D; black, ESRI, true north, layout).
        Option north_arrow picks any north arrow of Pro's ArcGIS 2D style by its name (Chinese or English
        Pro) or an alias (compass, compass_rose); an unknown name lists the available ones."""
        items = self.project.listStyleItems('ArcGIS 2D', 'NORTH_ARROW')
        wanted = self.opts.get('north_arrow') or 'default'
        names = NORTH_ARROWS.get(wanted, (wanted,))
        found = [s for s in items if s.name in names] or [s for s in items if s.name.lower() == str(wanted).lower()]
        if not found:
            if wanted == 'default':
                self.warnings.append('north arrow style ArcGIS North 3 not found')
                return None
            raise ValueError('north_arrow %r not found in ArcGIS 2D; available: %s' % (wanted, ', '.join(s.name for s in items)))
        return found[0]

    def arrow(self, frame, max_height=None):
        style = self.arrow_style()
        if style is None:
            return None
        size = self.opts.get('north_arrow_size') or self.profile['north_arrow'].get('marker_size_pt', 60) * 25.4 / 72
        if max_height and not self.opts.get('north_arrow_size'):
            size = min(size, max_height)
        arrow = self.layout.createMapSurroundElement(self.arcpy.Point(0, 0), 'NORTH_ARROW', frame, style, frame.name + '_指北针')
        ratio = arrow.elementWidth / arrow.elementHeight
        arrow.elementHeight = size
        arrow.elementWidth = size * ratio
        return arrow

    def scalebar(self, frame, divisions=2, fraction=0.2):
        bars = [s for s in self.project.listStyleItems('ArcGIS 2D', 'SCALE_BAR') if s.name in ('公制黑白相间比例尺 1', 'Alternating Scale Bar 1 Metric')]
        ground_km = frame.camera.getExtent().width / 1000.0
        # fraction: share of the frame width the whole bar should span.
        division = _nice(ground_km * fraction / divisions, [5, 10, 20, 25, 50, 100, 150, 200, 250, 500, 1000])
        bar = self.layout.createMapSurroundElement(_rect(self.arcpy, 0, 0, 60, 8), 'SCALE_BAR', frame, bars[0] if bars else None, frame.name + '_比例尺')
        cim = bar.getDefinition('V3')
        cim.division = division
        cim.divisions = divisions
        cim.subdivisions = 0
        cim.divisionsBeforeZero = 0
        cim.unitLabel = 'km'
        cim.unitLabelPosition = 'AfterLabels'
        cim.unitLabelGap = 2
        cim.labelFrequency = 'Divisions'
        cim.fittingStrategy = 'AdjustFrame'
        _fonts(cim, self.fonts['labels_pt'], self.latin)
        bar.setDefinition(cim)
        return bar

    # --- placement in the least covered frame corners -----------------------------------------
    def footprint(self, element):
        """Element box with a small margin (North Arrow 3 draws inside its box; other arrows such as the
        compass draw their N/E/S/W letters outside it)."""
        w, h = _box(element)[2:]
        if not element.name.endswith('_指北针'):
            return (w, h)
        grow = 1.08 if self.opts.get('north_arrow', 'default') == 'default' else 1.35
        return (w * grow, h * grow)

    def overlap(self, frame, corner, w, h, inset=4.0, footprint=None):
        arcpy = self.arcpy
        fx, fy, fw, fh = _box(frame)
        shown = frame.camera.getExtent()
        per_mm = shown.width / fw
        x = fx + inset if 'LEFT' in corner else fx + fw - inset - w
        y = fy + inset if 'BOTTOM' in corner else fy + fh - inset - h
        x0, y0 = shown.XMin + (x - fx) * per_mm, shown.YMin + (y - fy) * per_mm
        box = arcpy.Extent(x0, y0, x0 + w * per_mm, y0 + h * per_mm, spatial_reference=self.sr).polygon
        geometry = footprint if footprint is not None else self.area
        part = geometry.intersect(box, 4)
        return (part.area if part else 0.0) / box.area, x, y

    def place(self, frames, groups, footprint=None, limit=0.03, grow=True, max_growth=2):
        """groups: one list of elements per frame (same order of roles in each). Roles take distinct
        corners chosen on the first frame, largest element first; frames sharing an extent grow together."""
        first = groups[0]
        order = sorted(range(len(first)), key=lambda i: -(self.footprint(first[i])[0] * self.footprint(first[i])[1]))
        preferences = {'_指北针': CORNERS, '_比例尺': ('BOTTOM_LEFT', 'BOTTOM_RIGHT', 'TOP_LEFT', 'TOP_RIGHT'),
                       # Standard national maps put the South China Sea inset in the bottom-right corner.
                       '南海诸岛': ('BOTTOM_RIGHT', 'BOTTOM_LEFT', 'TOP_RIGHT', 'TOP_LEFT')}
        # Large items (locator inset, legend) must not hide any of the study area; the small compass and
        # scale bar may touch a sliver of it.
        tolerance = lambda e: limit if e.name.endswith(('_指北针', '_比例尺')) else min(limit, 0.005)
        chosen, growth = {}, 0
        for attempt in range(6):
            chosen, worst, excess, taken = {}, 0.0, 0.0, set()
            for i in order:
                element = first[i]
                w, h = self.footprint(element)
                prefs = next((v for k, v in preferences.items() if element.name.endswith(k)), CORNERS)
                options = [c for c in CORNERS if c not in taken]
                corner = min(options, key=lambda c: (round(self.overlap(frames[0], c, w, h, footprint=footprint)[0], 2), prefs.index(c)))
                taken.add(corner)
                chosen[i] = corner
                covered = self.overlap(frames[0], corner, w, h, footprint=footprint)[0]
                worst = max(worst, covered)
                excess = max(excess, covered - tolerance(element))
            if excess <= 0 or attempt == 5 or not grow:
                break
            if self.pan(frames, first, chosen, tolerance, footprint):
                continue
            # Zooming out shrinks the data; at most two small steps (the map must stay filled).
            if growth >= max_growth:
                break
            growth += 1
            grown = _extent_to(self.arcpy, frames[0].camera.getExtent(), frames[0].elementWidth / frames[0].elementHeight, 1.12)
            for f in frames:
                f.camera.setExtent(grown)
        for frame, group in zip(frames, groups):
            for i, element in enumerate(group):
                w, h = self.footprint(element)
                _, x, y = self.overlap(frame, chosen[i], w, h, footprint=footprint)
                _anchor(element, 'BOTTOM_LEFT_CORNER')
                element.elementPositionX = x + (w - element.elementWidth) / 2.0
                element.elementPositionY = y + (h - element.elementHeight) / 2.0
        result = {first[i].name.split('_')[-1] if '_' in first[i].name else first[i].name: chosen[i] for i in chosen}
        result['covered_fraction'] = round(worst, 3)
        result['extent_growth_steps'] = growth
        if excess > 0:
            self.warnings.append('corner items still cover %.0f%% of the study area' % (worst * 100))
        return result

    def neighbour_names(self, frame, occupied):
        """Names of neighbouring provinces as layout text, inside each province's visible part and clear
        of the study area and of the corner items (Maplex labels cannot see layout elements)."""
        arcpy = self.arcpy
        fx, fy, fw, fh = _box(frame)
        shown = frame.camera.getExtent()
        per_mm = shown.width / fw
        view = shown.polygon
        to_map = lambda x, y, w, h: arcpy.Extent(shown.XMin + (x - fx) * per_mm, shown.YMin + (y - fy) * per_mm,
                                                 shown.XMin + (x + w - fx) * per_mm, shown.YMin + (y + h - fy) * per_mm,
                                                 spatial_reference=self.sr).polygon
        margin = 14.0 * per_mm  # roughly half a name at the label size
        blocked = [self.area.buffer(margin)] + [to_map(*_box(e)).buffer(margin) for e in occupied if e is not None]
        edge = to_map(fx + 12, fy + 6, fw - 24, fh - 12)  # keep names off the frame border
        field = self.recipe.get('selection', {}).get('province_name_field', '省名')
        region = self.recipe.get('administration', {}).get('province') or self.recipe['region']
        if field not in [f.name for f in arcpy.ListFields(self.p['provinces'])]:
            self.warnings.append('province name field missing: ' + field)
            return []
        placed = []
        with arcpy.da.SearchCursor(self.p['provinces'], [field, 'SHAPE@'], spatial_reference=self.sr) as rows:
            for name, shape in rows:
                if not name or name == region:
                    continue
                part = shape.intersect(edge, 4)
                if not part or part.area < view.area * 0.015:
                    continue
                for block in blocked:
                    part = part.difference(block)
                    if not part or part.area <= 0:
                        break
                if not part or part.area < view.area * 0.004:
                    continue
                point = part.labelPoint
                x, y = fx + (point.X - shown.XMin) / per_mm, fy + (point.Y - shown.YMin) / per_mm
                english = self.opts.get('english') and english_name(name)
                if english:
                    # English figures: neighbours in black bold italic Times New Roman, a size above the city names.
                    text = self.project.createTextElement(self.layout, arcpy.Point(x, y), 'POINT', english,
                                                          self.fonts.get('panel_title_pt', 26), self.latin, 'Bold Italic', name='邻省_' + name)
                else:
                    if self.opts.get('english'):
                        self.warnings.append('no English name for ' + name)
                    text = self.project.createTextElement(self.layout, arcpy.Point(x, y), 'POINT', name,
                                                          self.fonts.get('labels_pt', 22), self.fonts.get('chinese', 'SimSun'), 'Regular', name='邻省_' + name)
                cim = text.getDefinition('V3')
                try:
                    cim.graphic.symbol.symbol.symbol.symbolLayers[0].color.values = [0, 0, 0, 100] if english else [95, 95, 95, 100]
                    text.setDefinition(cim)
                except AttributeError:
                    pass
                _anchor(text, 'CENTER_POINT')
                text.elementPositionX, text.elementPositionY = x, y
                placed.append(name)
        return placed

    def pan(self, frames, items, chosen, tolerance, footprint=None):
        """Shift the shared extent so the study area moves out of an occupied corner (into the empty
        space a cartographer would use), provided the whole study area stays inside the frame."""
        arcpy = self.arcpy
        frame = frames[0]
        fx, fy, fw, fh = _box(frame)
        shown = frame.camera.getExtent()
        per_mm = shown.width / fw
        gap = 3.0 * per_mm
        for i, corner in chosen.items():
            element = items[i]
            w, h = self.footprint(element)
            covered, x, y = self.overlap(frame, corner, w, h, footprint=footprint)
            if covered <= tolerance(element):
                continue
            bx0, by0 = shown.XMin + (x - fx) * per_mm, shown.YMin + (y - fy) * per_mm
            bx1, by1 = bx0 + w * per_mm, by0 + h * per_mm
            part = self.area.intersect(arcpy.Extent(bx0, by0, bx1, by1, spatial_reference=self.sr).polygon, 4)
            if not part or part.area <= 0:
                continue
            e = part.extent
            # Region shifts (positive = right/up) that clear the item horizontally or vertically.
            dx = (bx1 - e.XMin + gap) if 'LEFT' in corner else -(e.XMax - bx0 + gap)
            dy = -(e.YMax - by0 + gap) if 'TOP' in corner else (by1 - e.YMin + gap)
            for sx, sy in sorted([(dx, 0.0), (0.0, dy)], key=lambda v: abs(v[0]) + abs(v[1])):
                moved = arcpy.Extent(shown.XMin - sx, shown.YMin - sy, shown.XMax - sx, shown.YMax - sy, spatial_reference=self.sr)
                if (moved.XMin + gap <= self.study.XMin and moved.XMax - gap >= self.study.XMax and
                        moved.YMin + gap <= self.study.YMin and moved.YMax - gap >= self.study.YMax):
                    for f in frames:
                        f.camera.setExtent(moved)
                    return True
        return False

    def connector(self, locator, target):
        return draw_connectors(self.project, self.layout, locator, target, self.study)

    def locator_extras(self, loc):
        """White locator (locator_style plain): its own small legend (ten-dash line, study area, provinces)
        and a 0-1,000-2,000 km scale bar in its lower-left corner (south-west of China is empty there),
        graticule labels every 20 degrees on its right and bottom edges."""
        arcpy = self.arcpy
        self.grid(loc, 20, latitude_edge=2, size=15)
        x, y = _box(loc)[:2]
        bars = [s for s in self.project.listStyleItems('ArcGIS 2D', 'SCALE_BAR') if s.name in ('公制黑白相间比例尺 1', 'Alternating Scale Bar 1 Metric')]
        bar = self.layout.createMapSurroundElement(_rect(arcpy, 0, 0, 40, 6), 'SCALE_BAR', loc, bars[0] if bars else None, '区位图框_比例尺')
        cim = bar.getDefinition('V3')
        cim.division, cim.divisions, cim.subdivisions, cim.divisionsBeforeZero = 1000, 2, 0, 0
        cim.unitLabel, cim.unitLabelPosition, cim.unitLabelGap = 'km', 'AfterBar', 2
        cim.labelFrequency, cim.fittingStrategy = 'Divisions', 'AdjustFrame'
        _fonts(cim, 13, self.latin)
        bar.setDefinition(cim)
        _anchor(bar, 'BOTTOM_LEFT_CORNER')
        bar.elementPositionX, bar.elementPositionY = x + 2.0, y + 1.5
        names = [self.ln(n) for n in ('十段线', '研究区', '省界')]
        legend = self.layout.createMapSurroundElement(_rect(arcpy, 0, 0, 50, 30), 'LEGEND', loc, None, '区位图框_图例')
        for item in list(legend.items):
            if item.name not in names:
                legend.removeItem(item)
        legend.title = mixed(self.t('图例'))
        cim = legend.getDefinition('V3')
        cim.showTitle, cim.autoAdd, cim.autoFonts, cim.fittingStrategy = True, False, False, 'AdjustFrame'
        order = {n: i for i, n in enumerate(names)}
        cim.items = sorted(cim.items, key=lambda i: order.get(i.name, 99))
        _fonts(cim, 14, self.latin)
        cim.titleSymbol.symbol.height = 16
        cim.titleSymbol.symbol.fontStyleName = 'Bold'
        for item in cim.items:
            item.showLayerName = item.showHeading = item.showDescription = False
            item.patchWidth, item.patchHeight = 12, 6
            if not self.opts.get('english'):
                item.labelSymbol.symbol.fontFamilyName = self.fonts.get('chinese', 'SimSun')
        if not self.opts.get('english'):
            cim.titleSymbol.symbol.fontFamilyName = self.fonts.get('chinese', 'SimSun')
        legend.setDefinition(cim)
        _anchor(legend, 'BOTTOM_LEFT_CORNER')
        legend.elementPositionX, legend.elementPositionY = x + 2.0, bar.elementPositionY + bar.elementHeight + 1.0
        return [legend, bar]


    # --- finishing ------------------------------------------------------------------------------
    def centre(self):
        """Centre the composition vertically (tall regions otherwise leave the bottom empty)."""
        items = list(self.layout.listElements())
        tops, bottoms = [], []
        for element in items:
            x, y, w, h = _box(element)
            tops.append(y + h)
            bottoms.append(y - (13.0 if element.type == 'MAPFRAME_ELEMENT' and element.name != '南海诸岛' else 0.0))
        shift = ((PAGE[1] - MARGIN - max(tops)) - (min(bottoms) - MARGIN)) / 2.0
        if abs(shift) > 0.5:
            for element in items:
                element.elementPositionY += shift

    def finish(self, study_frames, inside_pairs, extra):
        arcpy = self.arcpy
        credits = self.project.createTextElement(self.layout, arcpy.Point(PAGE[0] + 10, PAGE[1] - 17), 'POINT',
            '<dyn type="layout" name="%s" property="serviceLayerCredits"/>' % self.name, 12, self.latin, 'Regular', name='Service_Layer_Credits_Off_Page')
        checks = dict(extra, warnings=self.warnings, outside_page=[], overlaps=[])
        boxes = {}
        for element in self.layout.listElements():
            if element.name == credits.name:
                continue
            x, y, w, h = _box(element)
            boxes[element.name] = (x, y, w, h)
            if x < -0.5 or y < -0.5 or x + w > PAGE[0] + 0.5 or y + h > PAGE[1] + 0.5:
                checks['outside_page'].append(element.name)
        def meets(a, b):
            ax, ay, aw, ah = boxes[a]
            bx, by, bw, bh = boxes[b]
            return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah
        for a, b in inside_pairs:
            if a in boxes and b in boxes and meets(a, b):
                checks['overlaps'].append(a + ' / ' + b)
        checks['legend_overflow'] = {e.name: bool(getattr(e, 'isOverflowing', False)) for e in self.legends}
        for frame in study_frames:
            shown = frame.camera.getExtent()
            if not (shown.XMin <= self.study.XMin and shown.YMin <= self.study.YMin and shown.XMax >= self.study.XMax and shown.YMax >= self.study.YMax):
                checks['overlaps'].append(frame.name + ' does not contain the study area')
            # Zoomed to the data: it must span at least 75% of the frame in its longer direction.
            fill = max(self.study.width / shown.width, self.study.height / shown.height)
            checks.setdefault('data_fill', {})[frame.name] = round(fill, 2)
            if fill < 0.75:
                checks['overlaps'].append('%s not zoomed to the data (fills %.0f%%)' % (frame.name, fill * 100))
        for frame in self.layout.listElements('MAPFRAME_ELEMENT'):
            if frame.map.spatialReference.factoryCode != WKID:
                checks['warnings'].append(frame.name + ' map CRS is not %d' % WKID)
        evidence = self.folder / 'evidence'
        evidence.mkdir(exist_ok=True)
        preview = evidence / (self.name + '_preview.png')
        self.layout.exportToPNG(str(preview), resolution=96)
        checks['preview'] = str(preview)
        checks['ok'] = not (checks['outside_page'] or checks['overlaps'] or any(checks['legend_overflow'].values()))
        return {'layout': self.name, 'template': self.template, 'note': NOTES[self.template], 'page_mm': list(PAGE),
                'boxes_mm': {k: [round(v, 1) for v in b] for k, b in boxes.items()}, 'checks': checks}


def reveal_plan(layout_name):
    """Hide every element of a finished layout and return the order to show them again, so the user
    watches the figure being put together: each map frame with its own title, legend, grid and corner
    items, panel by panel in reading order, then the shared items (north arrow, scale bar ...)."""
    import arcpy
    layout = arcpy.mp.ArcGISProject('CURRENT').listLayouts(layout_name)[0]
    elements = [e for e in layout.listElements() if e.name != 'Service_Layer_Credits_Off_Page']
    boxes = {e.name: _box(e) for e in elements}
    inside = lambda b, f: f[0] <= b[0] + b[2] / 2 <= f[0] + f[2] and f[1] <= b[1] + b[3] / 2 <= f[1] + f[3]
    frames = [e for e in elements if e.type == 'MAPFRAME_ELEMENT']
    # Insets (South China Sea, locator) sit inside a larger frame: they follow that frame.
    main = [f for f in frames if not any(g is not f and inside(boxes[f.name], boxes[g.name]) and boxes[g.name][2] > boxes[f.name][2] for g in frames)]
    main.sort(key=lambda f: (-round((boxes[f.name][1] + boxes[f.name][3]) / 25.0), boxes[f.name][0]))
    groups = [[f.name] for f in main]
    shared = []
    for e in elements:
        if e in main:
            continue
        b = boxes[e.name]
        cx, cy = b[0] + b[2] / 2, b[1] + b[3] / 2
        def gap(f):
            fx, fy, fw, fh = boxes[f.name]
            dx = max(fx - cx, 0, cx - fx - fw)
            dy = max(fy - cy, 0, cy - fy - fh)
            return (dx * dx + dy * dy) ** 0.5
        # A panel title sits just above its own frame (and may be just as close to the frame above it).
        below = [f for f in main if e.type == 'TEXT_ELEMENT' and 0 <= b[1] - (boxes[f.name][1] + boxes[f.name][3]) <= 15.0
                 and boxes[f.name][0] - 5.0 <= b[0] <= boxes[f.name][0] + boxes[f.name][2]]
        if below:
            groups[main.index(min(below, key=lambda f: b[1] - boxes[f.name][1] - boxes[f.name][3]))].append(e.name)
            continue
        nearest = min(main, key=gap) if main else None
        # Items belonging to one panel lie on it or right beside it (title above, legend strip right).
        if nearest is not None and gap(nearest) <= 18.0 and not e.name.endswith(('_指北针', '_比例尺')) or (nearest is not None and inside(b, boxes[nearest.name])):
            groups[main.index(nearest)].append(e.name)
        else:
            shared.append(e.name)
    if shared:
        groups.append(shared)
    for e in elements:
        e.visible = False
    return {'layout': layout_name, 'groups': groups}


def show(layout_name, names):
    import arcpy
    layout = arcpy.mp.ArcGISProject('CURRENT').listLayouts(layout_name)[0]
    shown = 0
    for e in layout.listElements():
        if e.name in names:
            e.visible = True
            shown += 1
    return shown


def draw_connectors(project, layout, locator, target, study):
    """Two grey lines from the study area in the locator to the left corners of the target frame."""
    import arcpy
    fx, fy, fw, fh = _box(locator)
    shown = locator.camera.getExtent()
    per_mm = shown.width / fw
    page = lambda X, Y: (fx + (X - shown.XMin) / per_mm, fy + (Y - shown.YMin) / per_mm)
    tx, ty, tw, th = _box(target)
    ends = [(page(study.XMax, study.YMax), (tx, ty + th)), (page(study.XMax, study.YMin), (tx, ty))]
    lines = []
    for index, (a, b) in enumerate(ends):
        line = arcpy.Polyline(arcpy.Array([arcpy.Point(*a), arcpy.Point(*b)]))
        element = project.createGraphicElement(layout, line, name='连接线_%d' % (index + 1))
        cim = element.getDefinition('V3')
        for layer in cim.graphic.symbol.symbol.symbolLayers:
            if hasattr(layer, 'color'):
                layer.color.values = [110, 110, 110, 100]
            if hasattr(layer, 'width'):
                layer.width = 1.5
        element.setDefinition(cim)
        lines.append(element)
    return lines


def _triple(fig):
    mode, _, panels = arrange(fig.study.width / fig.study.height)
    lx, lw, lh = MARGIN, 125.0, 95.0
    ly = PAGE[1] - MARGIN - 12.0 - lh
    loc = fig.frame('locator', (lx, ly, lw, lh), '区位图框', fig.china(), 1.03)
    fig.sea_inset(loc)
    frames = [fig.frame(key, box, name) for key, box, name in zip(('relief', 'cover'), panels, ('高程图框', '土地利用图框'))]
    frames[1].camera.setExtent(frames[0].camera.getExtent())
    interval = fig.interval(frames[0])
    for frame in frames:
        fig.grid(frame, interval)
    fig.title('(a) 研究区区位', lx, ly + lh + 2.5)
    for (x, y, w, h), text in zip(panels, ('(b) 高程', '(c) 土地利用 (%s)' % fig.recipe.get('year', ''))):
        fig.title(text, x, y + h + 2.5)
    dem_legend = fig.legend(frames[0], ['高程 (m)'], '高程 (m)', 1, False, lx, ly - 14.0)
    fig.legend(frames[1], ['土地利用'], '土地利用', 2, not fig.opts.get('english'), lx, _box(dem_legend)[1] - 8.0)
    groups = [[fig.arrow(f), fig.scalebar(f, fraction=0.4)] for f in frames]
    groups = [[e for e in g if e is not None] for g in groups]
    placement = fig.place(frames, groups)
    fig.centre()
    return fig.finish(frames, [('高程 (m)图例', '土地利用图例'), ('土地利用图例', '区位图框'), ('高程 (m)图例', '区位图框')],
                      {'mode': mode, 'interval_deg': interval, 'surrounds': placement})


def _inset(fig):
    # One large map filling the page; graticule labels need a left and bottom margin.
    box = (MARGIN + 17.0, MARGIN + 13.0, PAGE[0] - 2 * MARGIN - 17.0 - 9.0, PAGE[1] - 2 * MARGIN - 13.0 - 2.0)
    main = fig.frame('relief', box, '高程图框', pad=1.04)
    fig.grid(main, fig.interval(main), all_sides=fig.opts.get('graticule_sides') == 'all')
    # Locator inset: all of China including the South China Sea islands, no separate sea frame.
    china = fig.china(south=3)
    lw = box[2] * 0.27
    lh = lw * china.height / china.width
    loc = fig.frame('locator', (0, 0, lw, lh), '区位图框', china, 1.02)
    legend = fig.legend(main, ['高程 (m)', '市界', '省界'], '图例', 1, False, 0, 100)
    corner_items = [loc, legend, fig.arrow(main), fig.scalebar(main)]
    placement = fig.place([main], [[e for e in corner_items if e is not None]])
    if fig.opts.get('locator_style') == 'plain':
        placement['locator_items'] = [e.name for e in fig.locator_extras(loc)]
    names = fig.neighbour_names(main, corner_items)
    return fig.finish([main], [('区位图框', '图例图例')], {'interval_deg': fig.interval(main), 'surrounds': placement, 'neighbour_names': names})


def _pair(fig):
    china = fig.china(south=15)
    left, right = arrange_pair(fig.study.width / fig.study.height, china.width / china.height)
    loc = fig.frame('locator', left, '区位图框', china, 1.03)
    fig.sea_inset(loc)
    main = fig.frame('relief', right, '高程图框')
    fig.grid(main, fig.interval(main))
    fig.title('(a) 研究区区位', left[0], left[1] + left[3] + 2.5)
    fig.title('(b) 高程', right[0], right[1] + right[3] + 2.5)
    legend = fig.legend(main, ['高程 (m)'], '高程 (m)', 1, False, 0, 100)
    corner_items = [legend, fig.arrow(main), fig.scalebar(main)]
    placement = fig.place([main], [[e for e in corner_items if e is not None]])
    placement['neighbour_names'] = fig.neighbour_names(main, corner_items)
    # The locator's own surrounds avoid China rather than the study area.
    china_shape = None
    with fig.arcpy.da.SearchCursor(fig.p['provinces'], ['SHAPE@'], spatial_reference=fig.sr) as rows:
        for (shape,) in rows:
            china_shape = shape if china_shape is None else china_shape.union(shape)
    locator_placement = fig.place([loc], [[fig.scalebar(loc, fraction=0.3)]], footprint=china_shape, grow=False, limit=1.0)
    fig.centre()
    return fig.finish([main], [], {'interval_deg': fig.interval(main), 'surrounds': placement, 'locator_surrounds': locator_placement})


def build_layout(recipe, folder, maps, template='triple', options=None):
    fig = Figure(recipe, folder, maps, template, options)
    if template != 'inset':
        for key in ('graticule_sides',):
            if fig.opts.get(key) == 'all':
                fig.warnings.append('graticule_sides all is used by the inset template only (panel titles sit above the other frames)')
    return {'triple': _triple, 'inset': _inset, 'pair': _pair}[template](fig)


def connect(recipe, folder, layout_name):
    """Pair template, separate call: graphics created in the same call as the map frames end up
    underneath them, so the connector lines are drawn afterwards; the preview is exported again."""
    import arcpy
    project = arcpy.mp.ArcGISProject('CURRENT')
    layout = [l for l in project.listLayouts() if l.name == layout_name][0]
    frames = {e.name: e for e in layout.listElements('MAPFRAME_ELEMENT')}
    sr = arcpy.SpatialReference(WKID)
    shapes = [row[0] for row in arcpy.da.SearchCursor(sources(recipe, folder, 'pair')['boundary'], ['SHAPE@'], spatial_reference=sr)]
    study = arcpy.Extent(min(s.extent.XMin for s in shapes), min(s.extent.YMin for s in shapes),
                         max(s.extent.XMax for s in shapes), max(s.extent.YMax for s in shapes))
    lines = draw_connectors(project, layout, frames['区位图框'], frames['高程图框'], study)
    return {'connectors': [l.name for l in lines]}


def preview(folder, layout_name):
    """Separate final call: an export in the same call that added graphics renders a stale element stack
    (connector lines appeared under the map frames), while a fresh call shows the saved layout."""
    import arcpy
    layout = [l for l in arcpy.mp.ArcGISProject('CURRENT').listLayouts() if l.name == layout_name][0]
    path = Path(folder) / 'evidence' / (layout_name + '_preview.png')
    layout.exportToPNG(str(path), resolution=96)
    return {'preview': str(path)}


def stage(recipe, folder, action, maps=None, template='triple', options=None):
    if action == 'maps':
        return make_maps(recipe, template)
    if action == 'style':
        return style(recipe, folder, maps, template, options)
    if action == 'layout':
        return build_layout(recipe, folder, maps, template, options)
    if action == 'connect':
        return connect(recipe, folder, maps)
    if action == 'preview':
        return preview(folder, maps)
    raise ValueError('Unknown layout stage ' + action)
