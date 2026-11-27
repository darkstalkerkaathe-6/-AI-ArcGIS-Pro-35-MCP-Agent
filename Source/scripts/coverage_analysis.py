"""Geodesic impact ranges and counts of point facilities."""

import csv
import json
import math
from collections import Counter
from pathlib import Path
from uuid import uuid4

import arcpy


def _input(path, shapes):
    if not isinstance(path, str) or not Path(path).is_absolute() or not arcpy.Exists(path):
        raise ValueError(f"数据路径必须是存在的本地绝对路径：{path}")
    desc = arcpy.Describe(path)
    if getattr(desc, "shapeType", None) not in shapes:
        raise ValueError(f"几何类型须为 {' / '.join(shapes)}：{path}")
    crs = desc.spatialReference
    if crs.type not in ("Projected", "Geographic"):
        raise ValueError(f"请先为数据定义正确的坐标系：{path}")
    return crs


def _csv(path, headers, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(headers)
        writer.writerows(rows)


def _copy_features(path, output, id_field=None, group_field=None):
    fields = list(dict.fromkeys(["OID@", "SHAPE@"] + [f for f in (id_field, group_field) if f]))
    identities = set()
    with arcpy.da.SearchCursor(path, fields) as source, arcpy.da.InsertCursor(
        str(output), ["SHAPE@", "input_oid", "input_id", "category"]
    ) as target:
        for values in source:
            row = dict(zip(fields, values))
            oid, geometry = values[:2]
            key = row[id_field] if id_field else oid
            if not geometry or geometry.pointCount == 0:
                raise ValueError(f"数据存在空几何：{path}，OID={oid}")
            if key is None or not str(key).strip() or str(key) in identities:
                raise ValueError(f"设施唯一标识有空值或重复：{path}，OID={oid}")
            identities.add(str(key))
            category = row[group_field] if group_field else None
            category = None if category is None else str(category)
            if len(str(key)) > 512 or (category is not None and len(category) > 512):
                raise ValueError(f"标识或类别字段值超过 512 字符：OID={oid}")
            target.insertRow((geometry, str(oid), str(key), category))
    return len(identities)


def _feature_class(gdb, name, shape, crs):
    path = gdb / name
    arcpy.management.CreateFeatureclass(str(gdb), name, shape, spatial_reference=crs)
    for field, length in (("input_oid", 32), ("input_id", 512), ("category", 512)):
        arcpy.management.AddField(str(path), field, "TEXT", field_length=length)
    return path


def run(args, folder, *, folder_reserved=False):
    source, facilities = args["source"], args["facilities"]
    source_crs = _input(source, ("Point", "Polyline", "Polygon"))
    facility_crs = _input(facilities, ("Point",))
    source_gcs = source_crs if source_crs.type == "Geographic" else source_crs.GCS
    facility_gcs = facility_crs if facility_crs.type == "Geographic" else facility_crs.GCS
    same_wkid = source_gcs.factoryCode != 0 and source_gcs.factoryCode == facility_gcs.factoryCode
    same_wkt = source_gcs.exportToString().split(";")[0] == facility_gcs.exportToString().split(";")[0]
    if not (same_wkid or same_wkt):
        raise ValueError("输入图层的地理坐标系不同。请先用正确的地理转换投影到同一坐标基准。")
    distance = args.get("distance_m")
    if distance is None and arcpy.Describe(source).shapeType != "Polygon":
        raise ValueError("点或线影响源须指定 distance_m（米）。")
    if distance is not None:
        if isinstance(distance, bool) or not isinstance(distance, (int, float)) or not math.isfinite(distance) or distance <= 0:
            raise ValueError("distance_m 须为大于零的有限数值。")
    field_types = {field.name: field.type for field in arcpy.ListFields(facilities)}
    for field in (args.get("facility_id_field"), args.get("group_field")):
        if field and field_types.get(field) not in {
            "String", "OID", "SmallInteger", "Integer", "BigInteger", "GUID", "GlobalID"
        }:
            raise ValueError(f"请选择现有的文本、整型或 GUID 字段：{field}")

    folder = Path(folder)
    if not folder_reserved:
        folder.mkdir(parents=False, exist_ok=False)
    gdb = folder / "coverage.gdb"
    arcpy.management.CreateFileGDB(str(folder), gdb.name)
    with arcpy.EnvManager(
        extent=None, mask=None, outputCoordinateSystem=facility_crs,
        overwriteOutput=False, addOutputsToMap=False,
    ):
        source_copy = _feature_class(gdb, "source_copy", arcpy.Describe(source).shapeType, source_crs)
        source_count = _copy_features(source, source_copy)
        if not source_count:
            raise ValueError("影响源没有要素。")
        ranges = gdb / "impact_ranges"
        if distance is None:
            arcpy.management.CopyFeatures(str(source_copy), str(ranges))
        else:
            arcpy.analysis.Buffer(str(source_copy), str(ranges), f"{distance} Meters", method="GEODESIC")
        point_copy = _feature_class(gdb, "facility_copy", "POINT", facility_crs)
        facility_count = _copy_features(facilities, point_copy, args.get("facility_id_field"), args.get("group_field"))
        range_ids = dict(arcpy.da.SearchCursor(str(ranges), ["OID@", "input_oid"]))
        pairs = set()
        if facility_count:
            joined = gdb / "joined"
            mapping = arcpy.FieldMappings()
            mapping.addTable(str(point_copy))
            arcpy.analysis.SpatialJoin(
                str(point_copy), str(ranges), str(joined), "JOIN_ONE_TO_MANY",
                "KEEP_COMMON", mapping, "INTERSECT",
            )
            with arcpy.da.SearchCursor(str(joined), ["JOIN_FID", "input_id"]) as rows:
                pairs = {(range_ids[range_oid], key) for range_oid, key in rows}
            arcpy.management.Delete(str(joined))
        hits = _feature_class(gdb, "matched_facilities", "POINT", facility_crs)
        keys = {key for _, key in pairs}
        categories = {}
        fields = ["SHAPE@", "input_oid", "input_id", "category"]
        with arcpy.da.SearchCursor(str(point_copy), fields) as rows, arcpy.da.InsertCursor(str(hits), fields) as output:
            for row in rows:
                if row[2] in keys:
                    output.insertRow(row)
                    categories[row[2]] = row[3]
        arcpy.management.Delete(str(point_copy))
        arcpy.management.Delete(str(source_copy))

    by_category = Counter(categories.values())
    by_range = Counter(range_id for range_id, _ in pairs)
    unique_csv, pairs_csv = folder / "设施清单.csv", folder / "逐范围命中.csv"
    summary_csv, range_csv = folder / "分类汇总.csv", folder / "逐范围汇总.csv"
    _csv(unique_csv, ["facility_id", "category"], sorted(categories.items()))
    _csv(pairs_csv, ["source_oid", "facility_id", "category"],
         ((range_id, key, categories[key]) for range_id, key in sorted(pairs)))
    _csv(summary_csv, ["category", "unique_facilities"], sorted(by_category.items(), key=lambda item: str(item[0])))
    _csv(range_csv, ["source_oid", "facility_count"],
         ((range_id, by_range[range_id]) for range_id in sorted(range_ids.values(), key=int)))
    result = {
        "folder": str(folder), "ranges": str(ranges), "facilities": str(hits),
        "facility_list": str(unique_csv), "range_matches": str(pairs_csv),
        "category_summary": str(summary_csv), "range_summary": str(range_csv),
        "source_count": source_count, "input_facilities": facility_count,
        "unique_facilities": len(keys), "range_facility_pairs": len(pairs),
        "method": "geodesic_buffer" if distance is not None else "provided_polygons",
        "parameters": args,
    }
    record = folder / "analysis.json"
    temporary = record.with_name(f"{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(record)
    return result


def preview(map_uri, output):
    project = arcpy.mp.ArcGISProject("CURRENT")
    view = project.activeView
    if not isinstance(view, arcpy.mp.MapView) or view.map.URI != map_uri:
        raise RuntimeError("目标地图未处于活动视图，无法导出预览。")
    view.exportToPNG(output, 1600, 1000, 144)
    if not Path(output).is_file():
        raise RuntimeError("地图视图未生成 PNG。")
    return output

