"""Population covered by impact ranges (人口覆盖估算).

Ranges: an existing polygon dataset, or a point/line/polygon `source` with `distance_m` (geodesic buffer).
Population: either
  * polygon units with `population_field` — apportioned by geodesic area share (assumes even spread inside a unit), or
  * a count raster (people per cell, e.g. WorldPop/LandScan counts) — cells whose centre falls inside a range are summed
    (Spatial Analyst).
Three figures are reported, as in coverage_analysis: per-range population (overlapping ranges each count the shared
people), the deduplicated population of the union of all ranges, and the double count between them.
"""
import math
from pathlib import Path

import arcpy

from vector_workflows import write_csv

NUMERIC = {"SmallInteger", "Integer", "BigInteger", "Single", "Double"}


def _input(path, label):
    if not isinstance(path, str) or not Path(path).is_absolute() or not arcpy.Exists(path):
        raise ValueError(f"{label}须为存在的本地绝对路径：{path}")
    desc = arcpy.Describe(path)
    crs = desc.spatialReference
    if crs.type not in ("Projected", "Geographic"):
        raise ValueError(f"请先为数据定义正确的坐标系：{path}")
    return desc, crs


def _gcs(crs):
    return crs if crs.type == "Geographic" else crs.GCS


def _same_datum(a, b):
    a, b = _gcs(a), _gcs(b)
    return (a.factoryCode and a.factoryCode == b.factoryCode) or a.exportToString().split(";")[0] == b.exportToString().split(";")[0]


def _ranges(args, gdb, target_crs):
    """Copy (or buffer) the ranges into gdb/ranges in the population CRS. Returns [(oid, label, geometry)]."""
    if args.get("ranges") and args.get("source"):
        raise ValueError("ranges 和 source 请只提供一项。")
    source = args.get("ranges") or args.get("source")
    if not source:
        raise ValueError("请提供 ranges（面）或 source + distance_m。")
    desc, crs = _input(source, "影响范围")
    if desc.shapeType not in ("Point", "Polyline", "Polygon"):
        raise ValueError("影响范围须为点、线或面。")
    if not _same_datum(crs, target_crs):
        raise ValueError("影响范围与人口数据的地理坐标系不同，请先用正确的地理转换投影到同一基准。")
    distance = args.get("distance_m")
    if distance is None and desc.shapeType != "Polygon":
        raise ValueError("点或线影响源须指定 distance_m（米）。")
    if distance is not None and (isinstance(distance, bool) or not isinstance(distance, (int, float))
                                 or not math.isfinite(distance) or distance <= 0):
        raise ValueError("distance_m 须为大于零的有限数值。")
    id_field = args.get("range_id_field") or None
    if id_field and id_field not in {f.name for f in arcpy.ListFields(source)}:
        raise ValueError("范围标识字段不存在：" + id_field)
    staged = gdb / "source_copy"
    arcpy.management.CreateFeatureclass(str(gdb), staged.name, desc.shapeType.upper(), spatial_reference=target_crs)
    arcpy.management.AddField(str(staged), "range_oid", "LONG")
    arcpy.management.AddField(str(staged), "range_id", "TEXT", field_length=255)
    with arcpy.da.SearchCursor(source, ["OID@", "SHAPE@"] + ([id_field] if id_field else [])) as rows, \
            arcpy.da.InsertCursor(str(staged), ["SHAPE@", "range_oid", "range_id"]) as out:
        for row in rows:
            if not row[1] or not row[1].pointCount:
                raise ValueError(f"影响范围存在空几何：OID={row[0]}")
            geometry = row[1] if same_crs(crs, target_crs) else row[1].projectAs(target_crs)
            out.insertRow((geometry, row[0], str(row[2] if id_field else row[0])[:255]))
    ranges = gdb / "ranges"
    if distance is None:
        arcpy.management.CopyFeatures(str(staged), str(ranges))
    else:
        arcpy.analysis.Buffer(str(staged), str(ranges), f"{distance} Meters", method="GEODESIC")
    arcpy.management.Delete(str(staged))
    items = [tuple(r) for r in arcpy.da.SearchCursor(str(ranges), ["range_oid", "range_id", "SHAPE@"])]
    if not items:
        raise ValueError("影响范围没有要素。")
    return ranges, items, "geodesic_buffer" if distance is not None else "provided_polygons"


def same_crs(a, b):
    return a.exportToString().split(";")[0] == b.exportToString().split(";")[0]


def _apportion(units, field, geometry):
    """Population inside `geometry` from polygon units, by geodesic area share."""
    total = 0.0
    with arcpy.da.SearchCursor(units, ["SHAPE@", field], spatial_filter=geometry,
                               spatial_relationship="INTERSECTS") as rows:
        for shape, value in rows:
            if not shape or value is None:
                continue
            full = shape.getArea("GEODESIC", "SQUAREMETERS")
            if full <= 0:
                continue
            part = shape.intersect(geometry, 4)
            if part and part.pointCount:
                total += float(value) * part.getArea("GEODESIC", "SQUAREMETERS") / full
    return total


def _raster_sums(raster, zones_fc, zone_field, scratch):
    """{zone value: SUM} with cell-centre rule; overlapping polygons are evaluated individually by the tool."""
    table = str(scratch / ("zs_" + zone_field))
    try:
        with arcpy.EnvManager(snapRaster=raster, cellSize=raster, extent=None, mask=None):
            arcpy.sa.ZonalStatisticsAsTable(str(zones_fc), zone_field, raster, table, "DATA", "SUM")
        with arcpy.da.SearchCursor(table, [zone_field, "SUM"]) as rows:
            return dict(rows)
    finally:
        if arcpy.Exists(table):
            arcpy.management.Delete(table)

def run(args, folder):
    folder = Path(folder)
    population = args.get("population")
    pdesc, pcrs = _input(population, "人口数据")
    field = args.get("population_field") or None
    if pdesc.dataType in ("RasterDataset", "RasterLayer", "RasterBand"):
        method = "raster_cell_centre_sum"
        if field:
            raise ValueError("栅格人口数据不需要 population_field；栅格值须为每个像元的人口数。")
    elif getattr(pdesc, "shapeType", None) == "Polygon":
        method = "polygon_area_weighted"
        types = {f.name: f.type for f in arcpy.ListFields(population)}
        if types.get(field) not in NUMERIC:
            raise ValueError("请用 population_field 指定人口单元的数值型人口字段。")
    else:
        raise ValueError("人口数据须为人口计数栅格，或带人口字段的面。")

    gdb = folder / "population.gdb"
    arcpy.management.CreateFileGDB(str(folder), gdb.name)
    with arcpy.EnvManager(outputCoordinateSystem=pcrs, overwriteOutput=False, addOutputsToMap=False):
        ranges_fc, items, range_method = _ranges(args, gdb, pcrs)
        union_fc = gdb / "ranges_union"
        arcpy.management.Dissolve(str(ranges_fc), str(union_fc))
        arcpy.management.AddField(str(union_fc), "zone", "LONG")
        arcpy.management.CalculateField(str(union_fc), "zone", "1")
        union_geom = next(arcpy.da.SearchCursor(str(union_fc), ["SHAPE@"]))[0]

        warnings = []
        if method == "polygon_area_weighted":
            values = {oid: _apportion(population, field, geom) for oid, _, geom in items}
            covered = _apportion(population, field, union_geom)
            nulls, input_total = 0, 0.0
            with arcpy.da.SearchCursor(population, ["OID@", field]) as rows:
                for oid, count in rows:
                    if count is None:
                        nulls += 1
                    elif not math.isfinite(count) or count < 0:
                        raise ValueError(f"人口字段必须是非负有限数值：OID={oid}")
                    else:
                        input_total += count
            if nulls:
                warnings.append(f"{nulls} 个人口单元的人口值为空，按 0 处理。")
        else:
            # The standalone ArcPy worker releases this license when it exits.
            if arcpy.CheckExtension("Spatial") != "Available":
                raise RuntimeError("栅格人口统计需要 Spatial Analyst 扩展许可。")
            arcpy.CheckOutExtension("Spatial")
            sums = _raster_sums(population, ranges_fc, "range_oid", gdb)
            values = {oid: float(sums.get(oid) or 0) for oid, _, _ in items}
            covered = float(_raster_sums(population, union_fc, "zone", gdb).get(1) or 0)
            nulls, input_total = None, None
            small = [oid for oid, _, _ in items if oid not in sums]
            if small:
                warnings.append(f"{len(small)} 个范围没有参与统计的有效人口像元（可能在栅格外、范围过小或像元为 NoData），人口记为 0：{small[:20]}")

        arcpy.management.AddField(str(ranges_fc), "population", "DOUBLE")
        with arcpy.da.UpdateCursor(str(ranges_fc), ["range_oid", "population"]) as rows:
            for row in rows:
                rows.updateRow([row[0], values[row[0]]])

    table = folder / "range_population.csv"
    rows = []
    for oid, label, geom in sorted(items, key=lambda item: item[0]):
        hectares = geom.getArea("GEODESIC", "HECTARES")
        density = values[oid] / (hectares / 100) if hectares else 0
        rows.append([oid, label, round(hectares, 4), round(values[oid], 3), round(density, 3)])
    write_csv(table, ["range_oid", "range_id", "range_hectares", "population", "persons_per_km2"], rows)
    total = sum(values.values())
    result = {
        "status": "completed", "method": method, "range_method": range_method,
        "ranges": str(ranges_fc), "union": str(union_fc), "range_population": str(table),
        "range_count": len(items),
        "covered_population": round(covered, 3),
        "sum_of_ranges": round(total, 3),
        "overlap_double_count": round(max(total - covered, 0), 3),
        "union_hectares": round(union_geom.getArea("GEODESIC", "HECTARES"), 4),
    }
    if input_total is not None:
        result["input_population"] = round(input_total, 3)
        result["coverage_ratio"] = round(covered / input_total, 6) if input_total > 0 else None
    if nulls:
        result["null_population_units"] = nulls
    if warnings:
        result["warnings"] = warnings
    return result



