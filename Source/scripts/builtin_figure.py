"""Standard figure for the user's own datasets: one equal panel per dataset.

All panels share extent, scale, classification and one legend, so periods or scenarios compare
directly. Every map: Pro's default basemap removed, then the profile basemap + World Hillshade;
datasets covering most of China also get the national boundary, ten-dash line and a South China Sea
inset. Typography and surrounds come from builtin_layout (SimSun / Times New Roman, ArcGIS North Arrow 3 or the north_arrow option,
km scale bars, graticules, least-covered corners, checks, preview).
Stages run inside Pro: maps -> native layer adds by the host -> style -> layout -> preview.
"""
import math
import re
from pathlib import Path

import importlib

import builtin_layout as L

L = importlib.reload(L)  # Pro keeps modules for its whole session

RAMPS = {
    # Red (low) to green (high): quality / suitability style indices.
    'quality': [(215, 48, 39), (252, 141, 89), (254, 224, 139), (145, 207, 96), (26, 152, 80)],
    'terrain': None,  # profile DEM palette
    'blues': [(239, 243, 255), (189, 215, 231), (107, 174, 214), (49, 130, 189), (8, 81, 156)],
    'reds': [(254, 229, 217), (252, 174, 145), (251, 106, 74), (222, 45, 38), (165, 15, 21)],
    'greens': [(237, 248, 233), (186, 228, 179), (116, 196, 118), (49, 163, 84), (0, 109, 44)],
    # ColorBrewer sequential ramps for continuous factors (one per panel when variables differ).
    'ylorrd': [(255, 255, 178), (254, 204, 92), (253, 141, 60), (240, 59, 32), (189, 0, 38)],
    'ylgnbu': [(255, 255, 204), (161, 218, 180), (65, 182, 196), (44, 127, 184), (37, 52, 148)],
    'ylgn': [(255, 255, 204), (194, 230, 153), (120, 198, 121), (49, 163, 84), (0, 104, 55)],
    'purples': [(242, 240, 247), (203, 201, 226), (158, 154, 200), (117, 107, 177), (84, 39, 143)],
    'oranges': [(254, 237, 222), (253, 190, 133), (253, 141, 60), (230, 85, 13), (166, 54, 3)],
    'rdylbu': [(49, 54, 149), (116, 173, 209), (255, 255, 191), (244, 109, 67), (165, 0, 38)],  # cold to warm
    'browns': [(255, 247, 236), (253, 212, 158), (252, 141, 89), (215, 48, 31), (127, 0, 0)],
    'magma': [(0, 0, 4), (81, 18, 124), (183, 55, 121), (252, 137, 97), (252, 253, 191)],
}
# Different continuous variables share one ramp unless the request names colours: a figure reads as a
# set when every panel uses the same low (blue) to high (red) scheme.
PANEL_RAMPS = ['rdylbu']
LETTERS = 'abcdefghijklmnopqrstuvwxyz'
OUTLINE = 'Study area boundary'  # optional outline drawn over every panel (not in the legends)


def colours(ramp, n):
    base = RAMPS.get(ramp) if isinstance(ramp, str) else ramp
    if base is None:
        base = [tuple(c) for c in L._profile()['default_palettes']['dem']['colors_rgb']]
    base = [tuple(c) for c in base]
    if n == len(base):
        return base
    out = []
    for i in range(n):  # linear interpolation along the ramp
        t = i * (len(base) - 1) / max(1, n - 1)
        a, b = base[int(math.floor(t))], base[min(len(base) - 1, int(math.floor(t)) + 1)]
        f = t - math.floor(t)
        out.append(tuple(int(round(a[k] + (b[k] - a[k]) * f)) for k in range(3)))
    return out


def nice_breaks(lo, hi, n):
    """n equal classes over [lo, hi] with round numbers (upper bounds)."""
    span = hi - lo
    if span <= 0:
        return [hi]
    step = span / n
    magnitude = 10 ** math.floor(math.log10(step))
    step = min((m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= step), default=step)
    start = math.floor(lo / step) * step
    bounds, value = [], start
    while len(bounds) < 50:
        value += step
        bounds.append(round(value, 10))
        if value >= hi - 1e-12:
            break
    return [start] + bounds


def default_titles(paths):
    titles = []
    for index, path in enumerate(paths):
        stem = Path(path).stem
        year = re.findall(r'(?<!\d)(19\d{2}|20\d{2})(?!\d)', stem)
        label = (year[-1] + '年') if year else stem
        titles.append(label)
    return titles


def panel_titles(titles):
    # The letter is added here; drop one the caller may already have written ("(a) 2000年").
    # A single map needs no panel letter.
    clean = [re.sub(r'^\s*[(（][a-zA-Z][)）]\s*', '', t) for t in titles]
    return clean if len(clean) == 1 else ['(%s) %s' % (LETTERS[i], t) for i, t in enumerate(clean)]


def arrange(n, aspect, legend_size=(70.0, 60.0), strip=0.0, columns=None):
    """Equal panels on A3 landscape. Every column count is tried with the legend (plus the shared north
    arrow and scale bar) in a spare grid cell, in a band below, or in a column on the right; the
    largest panels win. columns fixes the column count (e.g. 3 for a requested 3x3).
    Returns panel boxes, the legend box and legend_mode ('cell'/'below'/'right')."""
    page_w, page_h = L.PAGE
    margin, gutter, gap, title_h, label_h = L.MARGIN, 17.0, 4.0, 12.0, 13.0
    best = None
    for cols in ([int(columns)] if columns else range(1, n + 1)):
        rows = math.ceil(n / cols)
        if rows * cols - n > 1 and not columns:
            continue  # at most one spare cell, and it holds the legend
        modes = ['cell'] if rows * cols > n else ['below', 'right']
        for mode in modes:
            band = legend_size[1] + 6.0 if mode == 'below' else 0.0
            column = legend_size[0] + 8.0 if mode == 'right' else 0.0
            cell_w = (page_w - 2 * margin - 9.0 - column - cols * (gutter + strip) - (cols - 1) * gap) / cols
            cell_h = (page_h - 2 * margin - band - rows * (title_h + label_h)) / rows
            if cell_w <= 20 or cell_h <= 20:
                continue
            w, h = (cell_w, cell_w / aspect) if cell_w / cell_h <= aspect else (cell_h * aspect, cell_h)
            if mode == 'cell' and (w < legend_size[0] * 0.8 or h < legend_size[1] * 0.6):
                continue
            if best is None or w * h > best[0] + 1e-6:
                best = (w * h, cols, rows, w, h, mode, band, column)
    _, cols, rows, w, h, mode, band, column = best
    block_w = cols * (gutter + w + strip) + (cols - 1) * gap
    block_h = rows * (title_h + label_h + h)
    # Centre panels (and the legend column) together on the page.
    x0 = margin + (page_w - 2 * margin - 9.0 - block_w - column) / 2
    y_top = page_h - margin - (page_h - 2 * margin - band - block_h) / 2
    boxes = []
    for i in range(rows * cols):
        r, c = divmod(i, cols)
        x = x0 + gutter + c * (gutter + w + strip + gap)
        y = y_top - (r + 1) * (title_h + h) - r * label_h
        boxes.append((x, y, w, h))
    if mode == 'cell':
        legend_box = boxes[n]
    elif mode == 'below':
        legend_box = (x0 + gutter, margin, block_w - gutter, band - 4.0)
    else:
        legend_box = (x0 + block_w + 8.0, y_top - block_h + label_h, legend_size[0], block_h - label_h - title_h)
    if mode == 'cell' and strip:
        legend_box = (legend_box[0], legend_box[1], legend_box[2] + strip, legend_box[3])
    strips = [(x + w + 3.0, y, strip - 3.0, h) for x, y, w, h in boxes[:n]] if strip else []
    return {'cols': cols, 'rows': rows, 'panels': boxes[:n], 'legend': legend_box, 'legend_mode': mode, 'legend_in_cell': mode == 'cell', 'strips': strips}


def arrange_shared(n, aspect, columns=None):
    """Small multiples with shared axes: latitude labels only left of the first column, longitude
    labels only under the bottom row, a title above each panel, legends and surrounds inside the maps.
    Panels as large as A3 landscape allows; returns panel boxes in reading order."""
    page_w, page_h = L.PAGE
    margin, gutter, label_h, title_h, col_gap, row_gap = L.MARGIN, 17.0, 13.0, 12.0, 6.0, 3.0
    best = None
    for cols in ([int(columns)] if columns else range(1, n + 1)):
        rows = math.ceil(n / cols)
        if rows * cols - n >= cols:
            continue
        cell_w = (page_w - 2 * margin - gutter - 9.0 - (cols - 1) * col_gap) / cols
        cell_h = (page_h - 2 * margin - label_h - rows * title_h - (rows - 1) * row_gap) / rows
        if cell_w <= 20 or cell_h <= 20:
            continue
        w, h = (cell_w, cell_w / aspect) if cell_w / cell_h <= aspect else (cell_h * aspect, cell_h)
        if best is None or w * h > best[0] + 1e-6:
            best = (w * h, cols, rows, w, h)
    _, cols, rows, w, h = best
    block_w = gutter + cols * w + (cols - 1) * col_gap
    block_h = label_h + rows * (title_h + h) + (rows - 1) * row_gap
    x0 = margin + (page_w - 2 * margin - block_w) / 2 + gutter
    y_top = page_h - margin - (page_h - 2 * margin - block_h) / 2
    boxes = []
    for i in range(n):
        r, c = divmod(i, cols)
        boxes.append((x0 + c * (w + col_gap), y_top - title_h - h - r * (title_h + h + row_gap), w, h))
    return {'cols': cols, 'rows': rows, 'panels': boxes}


# Standard classes for ArcGIS spatial-statistics outputs.
HOTSPOT = {-3: ('冷点 99%', (69, 117, 181)), -2: ('冷点 95%', (132, 158, 186)), -1: ('冷点 90%', (192, 204, 190)),
           0: ('不显著', (255, 255, 224)), 1: ('热点 90%', (250, 185, 132)), 2: ('热点 95%', (237, 117, 81)),
           3: ('热点 99%', (214, 47, 39))}
# ColorBrewer RdBu: softer than pure red/blue and prints well.
LISA = {'HH': ('高-高聚类', (214, 96, 77)), 'HL': ('高-低异常', (244, 165, 130)), 'LH': ('低-高异常', (146, 197, 222)),
        'LL': ('低-低聚类', (67, 147, 195)), '': ('不显著', (238, 238, 238))}
EN = {'高-高聚类': 'High-High cluster', '高-低异常': 'High-Low outlier', '低-高异常': 'Low-High outlier',
      '低-低聚类': 'Low-Low cluster', '不显著': 'Not significant', '其他': 'Other',
      '冷点 99%': 'Cold spot, 99% confidence', '冷点 95%': 'Cold spot, 95% confidence', '冷点 90%': 'Cold spot, 90% confidence',
      '热点 90%': 'Hot spot, 90% confidence', '热点 95%': 'Hot spot, 95% confidence', '热点 99%': 'Hot spot, 99% confidence'}


def in_english(table):
    out = {k: (EN.get(label, label), colour) for k, (label, colour) in table.items()}
    out['__other__'] = 'Other'
    return out
DIVERGING = [(33, 102, 172), (103, 169, 207), (209, 229, 240), (253, 219, 199), (239, 138, 98), (178, 24, 43)]


def style_for(field, requested=None):
    """auto: Gi_Bin -> hotspot, COType -> lisa, other numeric fields -> graduated colours."""
    if requested and requested != 'auto':
        return requested
    name = (field or '').lower()
    if name.startswith('gi_bin'):
        return 'hotspot'
    if name.startswith('cotype'):
        return 'lisa'
    return 'graduated'


def _round_bounds(values, lo, hi):
    span = hi - lo
    decimals = 0 if span >= 50 else (1 if span >= 2 else (2 if span >= 0.2 else 3))
    step = 10 ** -decimals
    out = []
    for v in values:
        r = round(v, decimals)
        if out and r <= out[-1]:
            r = out[-1] + step
        out.append(r)
    out[-1] = max(out[-1], math.ceil(hi / step - 1e-9) * step)
    return [round(v, decimals) for v in out], decimals


def _unique(layer, field, table, key):
    sym = layer.symbology
    sym.updateRenderer('UniqueValueRenderer')
    sym.renderer.fields = [field]
    layer.symbology = sym
    sym = layer.symbology
    seen = []
    for group in sym.renderer.groups:
        for item in group.items:
            k = key(item.values[0][0])
            label, colour = table.get(k, (table.get('__other__', '其他'), (200, 200, 200)))
            item.label = label
            item.symbol.color = {'RGB': list(colour) + [100]}
            item.symbol.outlineColor = {'RGB': [150, 150, 150, 100]}
            item.symbol.outlineWidth = 0.3
            seen.append(k)
    layer.symbology = sym
    # Legend order follows the table (cold to hot, HH..LL), and no "all other values" entry.
    order = [k for k in table if k != '__other__']
    definition = layer.getDefinition('V3')
    for group in definition.renderer.groups:
        group.classes = sorted(group.classes, key=lambda c: order.index(key(c.values[0].fieldValues[0])) if key(c.values[0].fieldValues[0]) in order else 99)
    definition.renderer.useDefaultSymbol = False
    layer.setDefinition(definition)
    return {'classes': [table[k][0] for k in order if k in seen]}


def crosses_zero(lo, hi):
    """Signed data (e.g. coefficients): both sides of zero hold at least 10% of the range.
    A few slightly negative values (local R2 down to -0.05) do not make a field diverging."""
    return lo < 0 < hi and min(-lo, hi) >= 0.1 * (hi - lo)


def zero_break(bounds, lo, hi):
    """For signed data, move the threshold nearest to zero onto zero, so no class mixes signs."""
    if not crosses_zero(lo, hi) or 0 in bounds:
        return bounds
    i = next(k for k, b in enumerate(bounds) if b > 0)
    candidates = [k for k in (i - 1, i) if 0 <= k < len(bounds) - 1]
    if not candidates:
        return bounds
    k = min(candidates, key=lambda j: abs(bounds[j]))
    out = list(bounds)
    out[k] = 0.0
    return sorted(set(out))


def jenks(values, k):
    """Jenks natural breaks (Fisher's dynamic programme). Returns the k upper bounds."""
    data = sorted(values)
    if len(data) > 1200:  # an even sample keeps the O(n^2 k) programme fast
        step = (len(data) - 1) / 1199.0
        data = [data[int(round(i * step))] for i in range(1200)]
    n = len(data)
    k = max(1, min(k, len(set(data))))
    lower = [[0] * (k + 1) for _ in range(n + 1)]
    cost = [[0.0] * (k + 1) for _ in range(n + 1)]
    for j in range(1, k + 1):
        lower[1][j] = 1
        for i in range(2, n + 1):
            cost[i][j] = float('inf')
    for l in range(2, n + 1):
        s1 = s2 = w = 0.0
        variance = 0.0
        for m in range(1, l + 1):
            i3 = l - m + 1
            value = data[i3 - 1]
            s1 += value
            s2 += value * value
            w += 1
            variance = s2 - s1 * s1 / w
            i4 = i3 - 1
            if i4:
                for j in range(2, k + 1):
                    if cost[l][j] >= variance + cost[i4][j - 1]:
                        lower[l][j] = i3
                        cost[l][j] = variance + cost[i4][j - 1]
        lower[l][1] = 1
        cost[l][1] = variance
    bounds = [0.0] * k
    bounds[k - 1] = data[-1]
    idx = n
    for j in range(k, 1, -1):
        cut = lower[idx][j] - 2
        bounds[j - 2] = data[cut]
        idx = lower[idx][j] - 1
    return bounds


def class_table(values, classes=5, ramp=None):
    """Rounded natural-break classes for a numeric field: [(code, label, rgb, upper), ...]."""
    lo, hi = min(values), max(values)
    bounds, decimals = _round_bounds(jenks(values, classes), lo, hi)
    bounds = zero_break(bounds, lo, hi)
    lower = [math.floor(lo * 10 ** decimals) / 10 ** decimals] + bounds[:-1]
    if ramp:
        cols = colours(ramp, len(bounds))
    elif crosses_zero(lo, hi):
        # Signed values (e.g. regression coefficients): blues at or below zero, reds above.
        neg = sum(1 for b in bounds if b <= 0)
        cols = [DIVERGING[max(0, 2 - (neg - 1 - i))] if i < neg else DIVERGING[min(5, 3 + (i - neg))] for i in range(len(bounds))]
    else:
        cols = colours('reds', len(bounds))
    fmt = lambda v: ('%.' + str(decimals) + 'f') % v
    return [(i + 1, '%s–%s' % (fmt(a), fmt(b)), tuple(c), b) for i, (a, b, c) in enumerate(zip(lower, bounds, cols))], [lo, hi]


def prepare(spec):
    """Numeric vector panels: write each feature's class into a copy in the task folder (the user's data
    is never changed); the panel is then drawn as unique values. Pro's graduated-colour renderer built
    from ArcPy inside the runner kept no class breaks and drew nothing."""
    import arcpy
    import bisect
    folder = Path(spec['folder'])
    gdb = folder / 'figure.gdb'
    if not arcpy.Exists(str(gdb)):
        arcpy.management.CreateFileGDB(str(folder), 'figure.gdb')
    datasets, fields, tables = list(spec['datasets']), list(spec.get('fields') or [None] * len(datasets)), {}
    styles = spec.get('styles') or [None] * len(datasets)
    ramps = spec.get('panel_colors') or [None] * len(datasets)
    for i, (path, kind) in enumerate(zip(spec['datasets'], spec['kinds'])):
        field = fields[i]
        if kind != 'vector' or not field or style_for(field, styles[i]) != 'graduated':
            continue
        values = [r[0] for r in arcpy.da.SearchCursor(path, [field]) if r[0] is not None]
        table, value_range = class_table(values, int(spec.get('classes', 5)), ramps[i])
        out = str(gdb / ('panel_' + LETTERS[i]))
        if arcpy.Exists(out):
            arcpy.management.Delete(out)
        arcpy.management.CopyFeatures(path, out)
        arcpy.management.AddField(out, 'CLASS', 'SHORT')
        uppers = [row[3] for row in table]
        with arcpy.da.UpdateCursor(out, [field, 'CLASS']) as rows:
            for value, _ in rows:
                code = 0 if value is None else min(len(uppers), bisect.bisect_left(uppers, value - 1e-12) + 1)
                rows.updateRow([value, code])
        datasets[i] = out
        fields[i] = 'CLASS'
        tables[i] = {'source_field': field, 'range': value_range, 'classes': [[c, label, list(rgb)] for c, label, rgb, _ in table]}
    return {'datasets': datasets, 'fields': fields, 'class_tables': tables}


def clip(spec):
    """One dataset cut to the study boundary and put into WKID 102012 (raster: mask first, then project,
    so only the small piece is resampled; bilinear for continuous values, nearest for integer classes).
    The source is only read. No CalculateStatistics: inside Pro's runner it took over two minutes even
    for a small raster; statistics come from a NumPy read instead."""
    import arcpy
    arcpy.CheckOutExtension('Spatial')
    arcpy.env.overwriteOutput = True
    src, boundary, out = spec['path'], spec['boundary'], spec['out']
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    sr = arcpy.SpatialReference(L.WKID)
    d = arcpy.Describe(src)
    if d.dataType not in ('RasterDataset', 'RasterBand'):
        arcpy.analysis.Clip(src, boundary, 'memory/clip_v')
        arcpy.management.Project('memory/clip_v', out, sr)
        arcpy.management.Delete('memory/clip_v')
        return {'out': out, 'kind': 'vector'}
    raster = arcpy.Raster(src)
    masked = arcpy.sa.ExtractByMask(src, boundary)
    if raster.spatialReference.factoryCode == L.WKID:
        masked.save(out)
    else:
        masked.save('memory/clip_r')
        method = 'NEAREST' if raster.isInteger else 'BILINEAR'
        arcpy.management.ProjectRaster('memory/clip_r', out, sr, method, raster.meanCellWidth if raster.spatialReference.type == 'Projected' else None)
        arcpy.management.Delete('memory/clip_r')
    lo, hi = value_range(out)
    if lo is None:
        raise ValueError('%s has no data inside the boundary' % Path(src).name)
    return {'out': out, 'kind': 'raster', 'min': lo, 'max': hi}


def value_range(path, clip_percent=0.0):
    """Min/max of the valid cells (optionally the clip_percent / 100-clip_percent percentiles)."""
    import arcpy
    import numpy
    raster = arcpy.Raster(path)
    values = arcpy.RasterToNumPyArray(raster, nodata_to_value=numpy.nan).astype('float64').ravel()
    values = values[numpy.isfinite(values)]
    if raster.noDataValue is not None:
        values = values[values != float(raster.noDataValue)]
    if not values.size:
        return None, None
    if clip_percent:
        return float(numpy.percentile(values, clip_percent)), float(numpy.percentile(values, 100 - clip_percent))
    return float(values.min()), float(values.max())


def number(value, span):
    """Readable legend value: digits from the data range, thousands separators for large values."""
    decimals = 0 if span >= 50 else (1 if span >= 2 else (2 if span >= 0.2 else 3))
    return format(round(value, decimals), ',.%df' % decimals)


def _cim_ramp(rgbs):
    """Multipart continuous ramp through the given colours (equal weights)."""
    import arcpy
    def colour(c):
        cim = arcpy.cim.CreateCIMObjectFromClassName('CIMRGBColor', 'V3')
        cim.values = [float(c[0]), float(c[1]), float(c[2]), 100.0]
        return cim
    parts = []
    for a, b in zip(rgbs[:-1], rgbs[1:]):
        part = arcpy.cim.CreateCIMObjectFromClassName('CIMLinearContinuousColorRamp', 'V3')
        part.fromColor, part.toColor = colour(a), colour(b)
        parts.append(part)
    ramp = arcpy.cim.CreateCIMObjectFromClassName('CIMMultipartColorRamp', 'V3')
    ramp.colorRamps = parts
    ramp.weights = [1.0 / len(parts)] * len(parts)
    return ramp


def _stretch(layer, path, ramp, clip_percent=1.0):
    """Continuous factor: min-max stretch over the 1-99 % range of the valid cells along the panel's
    ramp; the legend bar is labelled with those two values."""
    sym = layer.symbology
    if not hasattr(sym, 'updateColorizer'):
        return {'warning': 'colorizer not editable'}
    sym.updateColorizer('RasterStretchColorizer')
    layer.symbology = sym
    lo, hi = value_range(path, clip_percent)
    full = value_range(path)
    if hi <= lo:
        lo, hi = full
    definition = layer.getDefinition('V3')
    c = definition.colorizer
    c.colorRamp = _cim_ramp(colours(ramp, 5))
    # Linear min-max on purpose: a histogram-equalised stretch turned night light and population (zero
    # almost everywhere) red across the whole region, which misrepresents them.
    c.stretchType = 'MinimumMaximum'
    try:
        c.resamplingType = 'Bilinear'  # display only: continuous fields without blocky coarse cells
    except AttributeError:
        pass
    c.useCustomStretchMinMax = True
    c.customStretchMin, c.customStretchMax = lo, hi
    for k, item in enumerate(c.stretchClasses or []):
        item.label = ''
        item.value = lo + (hi - lo) * k / max(1, len(c.stretchClasses) - 1)
    if c.stretchClasses:
        c.stretchClasses[0].value, c.stretchClasses[-1].value = lo, hi
        c.stretchClasses[0].label = number(lo, hi - lo)
        c.stretchClasses[-1].label = number(hi, hi - lo)
    layer.setDefinition(definition)
    return {'stretch': [lo, hi], 'range': list(full), 'labels': [number(lo, hi - lo), number(hi, hi - lo)], 'ramp': ramp if isinstance(ramp, str) else 'custom',
            'stretch_type': 'min-max (1-99 %)', 'display_resampling': 'bilinear'}


def lines_folder(library_root):
    return Path(library_root) / '行政区划' / '6.十段线_中国陆上边界线_海岸线_国界线'


# --- stages inside Pro ----------------------------------------------------------------------------

def inspect(paths, library_root):
    """Type, value range and footprint facts for each dataset; whether it covers most of China."""
    import arcpy
    sr = arcpy.SpatialReference(L.WKID)
    info, extents = [], []
    for path in paths:
        d = arcpy.Describe(path)
        item = {'path': path, 'kind': 'raster' if d.dataType in ('RasterDataset', 'RasterBand') else 'vector'}
        if item['kind'] == 'raster':
            r = arcpy.Raster(path)
            item.update(min=float(r.minimum), max=float(r.maximum), integer=r.isInteger, cell=r.meanCellWidth,
                        colormap=bool(getattr(d, 'colormap', None)) if hasattr(d, 'colormap') else False)
            extent = r.extent
            source_sr = r.spatialReference
        else:
            extent = d.extent
            source_sr = d.spatialReference
            item['shape'] = d.shapeType
            item['fields'] = [f.name for f in arcpy.ListFields(path) if f.type in ('Double', 'Single', 'Integer', 'SmallInteger', 'String')][:60]
        projected = arcpy.Extent(extent.XMin, extent.YMin, extent.XMax, extent.YMax, spatial_reference=source_sr).polygon.projectAs(sr).extent
        extents.append(projected)
        geographic = projected.polygon.projectAs(arcpy.SpatialReference(4326)).extent
        item['lonlat'] = [round(v, 2) for v in (geographic.XMin, geographic.YMin, geographic.XMax, geographic.YMax)]
        info.append(item)
    lon0 = min(i['lonlat'][0] for i in info); lon1 = max(i['lonlat'][2] for i in info)
    lat0 = min(i['lonlat'][1] for i in info); lat1 = max(i['lonlat'][3] for i in info)
    # Nationwide data (most of China's longitude span, reaching the south coast) needs the sea inset.
    national = (lon1 - lon0) > 40 and lat0 < 25 and lon0 < 90 and lon1 > 118
    return {'datasets': info, 'national': national, 'lonlat': [lon0, lat0, lon1, lat1]}


def make_maps(name, count):
    import arcpy
    project = arcpy.mp.ArcGISProject('CURRENT')
    existing = {m.name for m in project.listMaps()}
    uris = []
    for i in range(count):
        label = '%s_%s' % (name, LETTERS[i])
        base, k = label, 1
        while label in existing:
            k += 1
            label = '%s_%d' % (base, k)
        m = project.createMap(label, 'MAP')
        for layer in list(m.listLayers()):  # Pro's own basemap goes first
            m.removeLayer(layer)
        m.spatialReference = arcpy.SpatialReference(L.WKID)
        uris.append(m.URI)
    return {'maps': uris}


def layer_plan(spec, library_root):
    """Native add order per map: basemap + hillshade at the bottom, data, then national lines."""
    recipe = {'sources': {'base': str(Path(library_root) / '底图' / 'World Topographic Map - No Labels.lyrx'),
                          'hillshade': str(Path(library_root) / '底图' / 'World Hillshade.lyrx')}}
    lines = lines_folder(library_root)
    plans = []
    for path, name in zip(spec['datasets'], spec['layer_names']):
        plan = list(L.basemap_layers(recipe, spec.get('basemap', 'topo')))
        plan.append({'path': path, 'name': name})
        if spec.get('outline'):
            plan.append({'path': spec['outline'], 'name': OUTLINE})
        if spec.get('national'):
            plan += [{'path': str(lines / f), 'name': n} for f, n in (('国界线.shp', '国界线'), ('十段线.shp', '十段线')) if (lines / f).exists()]
        plans.append(plan)
    return plans


def unique_raster(layer, table):
    """table: [[value, label, [r, g, b]], ...] for an integer class raster."""
    lookup = {int(v): (label, rgb) for v, label, rgb in table}
    sym = layer.symbology
    sym.updateColorizer('RasterUniqueValueColorizer')
    sym.colorizer.field = 'Value'
    layer.symbology = sym
    sym = layer.symbology
    present = []
    for group in sym.colorizer.groups:
        for item in group.items:
            v = int(float(item.values[0]))
            if v in lookup:
                item.label, rgb = lookup[v]
                item.color = {'RGB': list(rgb) + [100]}
                present.append(v)
    layer.symbology = sym
    return {'unique_values': sorted(present)}


def style(spec):
    """One classification for all rasters (shared breaks and colours); simple outlines for vectors."""
    import arcpy
    vb = L._vb()
    project = arcpy.mp.ArcGISProject('CURRENT')
    maps = [L._map(project, uri) for uri in spec['maps']]
    rasters = [p for p, k in zip(spec['datasets'], spec['kinds']) if k == 'raster']
    report = {}
    # Different continuous variables (per-panel legends): each raster gets its own stretched ramp.
    stretched = bool(spec.get('per_panel_legends'))
    ramps = spec.get('panel_colors') or [PANEL_RAMPS[i % len(PANEL_RAMPS)] for i in range(len(spec['datasets']))]
    if rasters and not stretched:
        lo = spec.get('min') if spec.get('min') is not None else min(float(arcpy.Raster(p).minimum) for p in rasters)
        hi = spec.get('max') if spec.get('max') is not None else max(float(arcpy.Raster(p).maximum) for p in rasters)
        bounds = spec.get('breaks') or nice_breaks(lo, hi, int(spec.get('classes', 5)))
        n = len(bounds) - 1
        cols = colours(spec.get('colors', 'quality'), n)
        span = bounds[-1] - bounds[0]
        decimals = 0 if span >= 50 else (1 if span >= 2 else (2 if span >= 0.2 else 3))
        fmt = lambda v: ('%.' + str(decimals) + 'f') % v
        labels = spec.get('class_labels') or ['%s–%s' % (fmt(a), fmt(b)) for a, b in zip(bounds[:-1], bounds[1:])]
        if len(labels) != n:
            raise ValueError('class_labels must match the number of classes')
        report.update(breaks=bounds, labels=labels, colors=[list(c) for c in cols])
    for m, path, kind, name in zip(maps, spec['datasets'], spec['kinds'], spec['layer_names']):
        layer = L._layer(m, path)
        index = spec['layer_names'].index(name)
        if kind == 'raster' and stretched:
            report.setdefault('panels', {})[name] = _stretch(layer, path, ramps[index] or PANEL_RAMPS[index % len(PANEL_RAMPS)])
        elif kind == 'raster' and spec.get('unique_values'):
            # Integer class rasters (1..n): one colour per value, so a period that lacks some classes
            # keeps the shared colours (a manual-interval colorizer collapsed such a raster to one class).
            report.setdefault('panels', {})[name] = unique_raster(layer, spec['unique_values'])
        elif kind == 'raster':
            sym = layer.symbology
            if not hasattr(sym, 'updateColorizer'):
                report.setdefault('warnings', []).append(name + ': colorizer not editable')
                continue
            sym.updateColorizer('RasterClassifyColorizer')
            sym.colorizer.classificationMethod = 'EqualInterval'
            sym.colorizer.breakCount = n
            layer.symbology = sym
            sym = layer.symbology
            # ManualInterval first, then thresholds, colours and labels (later calls would reset them).
            sym.colorizer.classificationMethod = 'ManualInterval'
            for item, upper, colour, label in zip(sym.colorizer.classBreaks, bounds[1:], cols, labels):
                item.upperBound = upper
                item.color = {'RGB': list(colour) + [100]}
                item.label = label
            layer.symbology = sym
        else:
            field = (spec.get('fields') or [None] * len(spec['datasets']))[index]
            if field:
                kind_style = style_for(field, (spec.get('styles') or [None] * len(spec['datasets']))[index])
                prepared = (spec.get('class_tables') or {}).get(str(index)) or (spec.get('class_tables') or {}).get(index)
                if prepared:
                    table = {int(c): (label, tuple(rgb)) for c, label, rgb in prepared['classes']}
                    panel = _unique(layer, field, table, lambda v: int(float(v)) if v is not None else 0)
                    panel.update(source_field=prepared['source_field'], range=prepared['range'])
                    kind_style = 'classes'
                elif kind_style == 'hotspot':
                    table = in_english(HOTSPOT) if spec.get('english') else HOTSPOT
                    panel = _unique(layer, field, table, lambda v: int(float(v)) if str(v).strip() not in ('', 'None') else 0)
                elif kind_style == 'lisa':
                    table = in_english(LISA) if spec.get('english') else LISA
                    panel = _unique(layer, field, table, lambda v: (str(v).strip().upper() if v is not None else ''))
                else:
                    raise ValueError('numeric vector panel %s was not prepared' % name)
                report.setdefault('panels', {})[name] = dict(panel, field=field, style=kind_style)
            elif arcpy.Describe(path).shapeType == 'Polygon':
                vb._polygon(layer, (120, 170, 120), (60, 60, 60), 0.6)
        for other in m.listLayers():
            if other.name in ('国界线', '十段线') and other.supports('DATASOURCE'):
                L._line(other, (40, 40, 40), 1.0)
            elif other.name == OUTLINE and other.isFeatureLayer:
                vb._polygon(other, None, (50, 50, 50), 1.0)
    return report


def footprint(spec):
    """Where the data actually is (not its rectangle), so corner items avoid it."""
    import arcpy
    from arcpy.sa import Raster, Con, IsNull
    arcpy.CheckOutExtension('Spatial')
    sr = arcpy.SpatialReference(L.WKID)
    shapes = []
    for path, kind in zip(spec['datasets'], spec['kinds']):
        if kind == 'vector':
            shapes += [row[0] for row in arcpy.da.SearchCursor(path, ['SHAPE@'], spatial_reference=sr) if row[0]]
            continue
        r = Raster(path)
        cell = max(r.extent.width, r.extent.height) / 250.0
        coarse = 'memory/fp_coarse'
        arcpy.management.Resample(path, coarse, cell, 'NEAREST')
        mask = Con(IsNull(Raster(coarse)), 0, 1)
        arcpy.conversion.RasterToPolygon(mask, 'memory/fp_poly', 'SIMPLIFY', 'Value')
        shapes += [row[0].projectAs(sr) for row in arcpy.da.SearchCursor('memory/fp_poly', ['SHAPE@', 'gridcode']) if row[1] == 1]
        for item in ('memory/fp_coarse', 'memory/fp_poly'):
            arcpy.management.Delete(item)
        break  # panels share one domain; the first raster is representative
    area = shapes[0]
    for shape in shapes[1:]:
        area = area.union(shape)
    return area


def colour_bar(element, box, titled, fraction=0.7):
    """Stretched raster legend: a bar of fraction x the panel height, labelled at both ends, centred
    vertically in box. No heading when the panel title names the variable."""
    target = box[3] * fraction
    cim = element.getDefinition('V3')
    cim.showTitle = titled
    for item in cim.items:
        item.patchWidth = 12
        item.patchHeight = 60.0
    element.setDefinition(cim)
    # Pro draws the stretched bar taller than patchHeight alone suggests: measure, then scale to the target.
    for _ in range(3):
        height = L._box(element)[3]
        if height <= 0 or abs(height - target) < 1.0:
            break
        cim = element.getDefinition('V3')
        for item in cim.items:
            item.patchHeight = max(10.0, item.patchHeight * target / height)
        element.setDefinition(cim)
    x, y, w, h = L._box(element)
    L._anchor(element, 'BOTTOM_LEFT_CORNER')
    element.elementPositionX, element.elementPositionY = box[0], box[1] + max(0.0, (box[3] - h) / 2)


def fit_title(fig, element, max_width, smallest=18.0):
    """A panel title wider than its column (up to the next title) loses size step by step, down to
    18 pt; anything still too long is reported so the reply can suggest a shorter title."""
    while L._box(element)[2] > max_width and element.textSize > smallest:
        element.textSize = max(smallest, element.textSize - 1.0)
    if L._box(element)[2] > max_width:
        fig.warnings.append('title too long for its panel: ' + element.name)
    elif element.textSize < fig.fonts['panel_title_pt']:
        fig.warnings.append('title reduced to %g pt to fit its panel: %s' % (element.textSize, element.name))
    return element


def build_shared(fig, spec, maps):
    """Different continuous variables as small multiples: equal panels with one shared extent and scale,
    graticule labels only on the outer edges, a colour bar per panel in its emptiest corner, the north
    arrow in panel (a) and the scale bar in the last panel. Panels take all the page they can."""
    arcpy = fig.arcpy
    n = len(maps)
    grid = arrange_shared(n, fig.study.width / fig.study.height, spec.get('columns'))
    cols = grid['cols']
    frames = []
    for i, (box, m) in enumerate(zip(grid['panels'], maps)):
        frame = fig.layout.createMapFrame(L._rect(arcpy, *box), m, '图框_' + LETTERS[i])
        frame.camera.setExtent(L._extent_to(arcpy, fig.study, box[2] / box[3], 1.04))
        frames.append(frame)
    for f in frames[1:]:
        f.camera.setExtent(frames[0].camera.getExtent())
    interval = fig.interval(frames[0], 4.0)
    headings = spec.get('legend_titles') or [''] * n
    legends = []
    for i, (frame, box, text, layer_name, heading) in enumerate(zip(frames, grid['panels'], panel_titles(spec['titles']), spec['layer_names'], headings)):
        # Latitudes left of the first column, longitudes under the last panel of each column.
        lat, lon = i % cols == 0, i + cols >= n
        if lat or lon:
            fig.grid(frame, interval, latitudes=lat, longitudes=lon)
        fit_title(fig, fig.title(text, box[0], box[1] + box[3] + 2.5), box[2] + 4.0)
        legend = fig.legend(frame, [layer_name], heading or ' ', 1, False, box[0], box[1] + box[3])
        colour_bar(legend, box, bool(heading), 0.4)
        legends.append(legend)
    # Colour bars in every panel, the north arrow and scale bar in panel (a): each takes its own corner;
    # all panels share one extent and footprint, so the shared extent pans (or grows a little) until
    # none of them covers the data.
    arrow = fig.arrow(frames[0], max_height=min(16.0, grid['panels'][0][3] * 0.24))
    # A short bar fits a map corner; two divisions at 22 pt print as "0 2550km", so one division
    # ("0 ▬ 50 km"). (labelFrequency 'Ends' drew no numbers at all.)
    bar = fig.scalebar(frames[0], divisions=1, fraction=0.2)
    fit_bar(bar, grid['panels'][0][2] * 0.35)
    groups = [[legend] for legend in legends]
    groups[0] += [e for e in (arrow, bar) if e is not None]
    surrounds = fig.place(frames, groups)
    titles = panel_titles(spec['titles'])
    # Neighbouring titles in a row must not run into each other ("Potential Evapotranspiration 2020").
    pairs = [(titles[i], titles[i + 1]) for i in range(n - 1) if (i + 1) % cols]
    result = fig.finish(frames, pairs, {'arrangement': '%d x %d' % (grid['rows'], cols), 'legend_mode': 'inside',
                                     'interval_deg': interval, 'surrounds': surrounds,
                                     'panel_mm': [round(v, 1) for v in grid['panels'][0][2:]]})
    result['note'] = '%d equal panels share one extent and scale; each panel has its own colour bar.' % n
    return result


def fit_bar(bar, max_width):
    """A national extent makes nice divisions (500/1000 km) wider than the legend column: step the
    division down until the bar fits the space to its right."""
    steps = [5, 10, 20, 25, 50, 100, 150, 200, 250, 500, 1000]
    for _ in range(len(steps)):
        if L._box(bar)[2] <= max_width:
            return
        cim = bar.getDefinition('V3')
        smaller = [s for s in steps if s < cim.division]
        if not smaller:
            return
        cim.division = smaller[-1]
        bar.setDefinition(cim)


def build(spec, library_root):
    import arcpy
    fig = L.Figure.__new__(L.Figure)
    fig.arcpy = arcpy
    fig.options = L.check_options({k: spec[k] for k in ('north_arrow', 'north_arrow_size') if spec.get(k)})
    fig.recipe, fig.folder, fig.template = {'region': spec['name']}, Path(spec['folder']), 'panels'
    fig.profile = L._profile()
    fig.fonts = fig.profile['fonts']
    fig.latin = fig.fonts.get('latin', 'Times New Roman')
    fig.project = arcpy.mp.ArcGISProject('CURRENT')
    fig.p = {'provinces': str(Path(library_root) / '行政区划' / '2.省' / '省.shp')}
    fig.sr = arcpy.SpatialReference(L.WKID)
    fig.warnings, fig.legends = [], []
    taken = {l.name for l in fig.project.listLayouts()}
    name, k = spec['name'], 1
    while name in taken:
        k += 1
        name = '%s_%d' % (spec['name'], k)
    fig.name = name
    fig.layout = fig.project.createLayout(L.PAGE[0], L.PAGE[1], 'MILLIMETER', name)
    maps = [L._map(fig.project, uri) for uri in spec['maps']]
    fig.maps = {i: m for i, m in enumerate(maps)}
    fig.area = footprint(spec)
    e = fig.area.extent
    fig.study = arcpy.Extent(e.XMin, e.YMin, e.XMax, e.YMax, spatial_reference=fig.sr)
    if spec.get('national'):
        china = fig.china(south=15)
        fig.study = arcpy.Extent(min(e.XMin, china.XMin), min(e.YMin, china.YMin), max(e.XMax, china.XMax), max(e.YMax, china.YMax), spatial_reference=fig.sr)
    per_panel = bool(spec.get('per_panel_legends'))
    stretched = per_panel and 'raster' in spec['kinds']
    if stretched:
        return build_shared(fig, spec, maps)
    # Stretched rasters: a narrow colour bar beside each panel; the shared arrow and bar need only a band.
    size, strip = ((60.0, 20.0), 30.0) if stretched else (((50.0, 45.0), 58.0) if per_panel else ((70.0, 60.0), 0.0))
    grid = arrange(len(maps), fig.study.width / fig.study.height, size, strip, spec.get('columns'))
    frames = []
    for i, (box, m) in enumerate(zip(grid['panels'], maps)):
        frame = fig.layout.createMapFrame(L._rect(arcpy, *box), m, '图框_' + LETTERS[i])
        frame.camera.setExtent(L._extent_to(arcpy, fig.study, box[2] / box[3], 1.04))
        frames.append(frame)
    for f in frames[1:]:
        f.camera.setExtent(frames[0].camera.getExtent())
    # National maps: 10° rather than 20°, so both axes carry several labels.
    interval = fig.interval(frames[0], 6.0 if spec.get('national') else 4.0)
    for f in frames:
        fig.grid(f, interval)
    for box, text in zip(grid['panels'], panel_titles(spec['titles'])):
        # Clear of the top latitude label, which can rise a few mm above the frame's top-left corner.
        fig.title(text, box[0] + 2.0, box[1] + box[3] + 5.0)
    lx, ly, lw, lh = grid['legend']
    if per_panel:
        # Different variables: each panel gets its own legend in the strip on its right.
        headings = spec.get('legend_titles') or spec['titles']
        # Class labels are numbers (or English): Latin font. SimSun spaces out "3,659" as "3, 659".
        chinese = spec.get('legend_chinese') or [False] * len(frames)
        for frame, box, layer_name, heading, zh in zip(frames, grid['strips'], spec['layer_names'], headings, chinese):
            element = fig.legend(frame, [layer_name], heading or ' ', 1, zh, box[0], box[1] + box[3])
            if stretched:
                colour_bar(element, box, bool(heading))
        legend = None
    else:
        # One shared legend (classes identical across panels), in the spare cell or the band below.
        zh = bool((spec.get('legend_chinese') or [False])[0])
        legend = fig.legend(frames[0], [spec['layer_names'][0]], spec['legend_title'], 3 if grid['legend_mode'] == 'below' else 1, zh, lx, ly + lh)
    if legend is not None and grid['legend_mode'] == 'below':
        lb = L._box(legend)
        L._anchor(legend, 'BOTTOM_LEFT_CORNER')
        legend.elementPositionX = lx + (lw - lb[2]) / 2
    # Equal panels share one scale, so one north arrow and one scale bar sit beside the legend, off the
    # maps: nothing has to be squeezed into the data's corners and every panel stays zoomed to the data.
    lb = L._box(legend) if legend is not None else [lx, ly, 0.0, 0.0]
    # A band holding only the arrow and the bar (per-panel legends) gives the arrow its full height.
    arrow = fig.arrow(frames[0], max_height=min(22.0, lh * (0.9 if legend is None and grid['legend_mode'] == 'below' else 0.45)))
    bar = fig.scalebar(frames[0], fraction=0.45)
    if grid['legend_mode'] == 'cell':
        if arrow is not None:
            L._anchor(arrow, 'TOP_RIGHT_CORNER')
            arrow.elementPositionX, arrow.elementPositionY = lx + lw - 4.0, ly + lh
        L._anchor(bar, 'BOTTOM_LEFT_CORNER')
        bar.elementPositionX, bar.elementPositionY = lx, ly + 2.0
    elif grid['legend_mode'] == 'right':
        # Column: north arrow on top, legend below it, scale bar at the bottom.
        top = ly + lh
        if arrow is not None:
            L._anchor(arrow, 'TOP_LEFT_CORNER')
            arrow.elementPositionX, arrow.elementPositionY = lx, top
            top -= arrow.elementHeight + 8.0
        if legend is not None:
            L._anchor(legend, 'TOP_LEFT_CORNER')
            legend.elementPositionX, legend.elementPositionY = lx, top
        L._anchor(bar, 'BOTTOM_LEFT_CORNER')
        bar.elementPositionX, bar.elementPositionY = lx, ly
    else:
        L._anchor(bar, 'BOTTOM_LEFT_CORNER')
        bar.elementPositionX, bar.elementPositionY = lb[0] + lb[2] + 12.0, ly + 2.0
        if arrow is not None:
            L._anchor(arrow, 'BOTTOM_LEFT_CORNER')
            arrow.elementPositionX, arrow.elementPositionY = L._box(bar)[0] + L._box(bar)[2] + 10.0, ly + 2.0
        if legend is None:
            # Only the scale bar and arrow in the band: centre the pair under the panels.
            left = L._box(bar)[0]
            right = L._box(arrow)[0] + L._box(arrow)[2] if arrow is not None else L._box(bar)[0] + L._box(bar)[2]
            shift = lx + (lw - (right - left)) / 2 - left
            for element in (bar, arrow):
                if element is not None:
                    element.elementPositionX += shift
    fit_bar(bar, L.PAGE[0] - L.MARGIN - L._box(bar)[0])
    placement = {'north_arrow_and_scale_bar': 'shared, beside the legend'}
    if spec.get('national'):
        placement = fig.place(frames, [[fig.sea_inset(f)] for f in frames])
    fig.centre()
    result = fig.finish(frames, [], {'arrangement': '%d x %d' % (grid['rows'], grid['cols']), 'legend_mode': grid['legend_mode'],
                                     'interval_deg': interval, 'surrounds': placement})
    result['note'] = ('%d equal panels share one extent and scale; each panel has its own classification and legend.' if per_panel else '%d equal panels share one extent, scale and classification; one legend for all.') % len(frames)
    return result


def stage(spec, library_root, action):
    # Each stage loads a fresh module; explicitly propagate the requested CRS.
    L.WKID = int(spec.get('projection_wkid', 102012))
    if L.WKID <= 0:
        raise ValueError('projection_wkid must be a positive WKID')
    if action == 'clip':
        return clip(spec)
    if action == 'inspect':
        return inspect(spec['datasets'], library_root)
    if action == 'maps':
        return make_maps(spec['name'], len(spec['datasets']))
    if action == 'prepare':
        return prepare(spec)
    if action == 'style':
        return style(spec)
    if action == 'layout':
        return build(spec, library_root)
    raise ValueError('Unknown figure stage ' + action)
