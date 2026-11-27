"""File-based GIS workflows shared by the agent CLI and MCP server.

Operations (all write into a NEW absolute output_folder with report.json):
    batch_ingest        批量质检入库
    zonal_measure       分区线长/面积统计
    coverage_analysis   影响范围与点设施统计（无需打开 Pro）
    population_estimate 影响范围人口覆盖估算
"""
import csv
import json
from collections import Counter
from pathlib import Path

OPERATIONS = ("batch_ingest", "zonal_measure", "coverage_analysis", "population_estimate")
RULE_KEYS = {"id_field", "field_types", "rename", "expected_wkid", "required_fields", "not_null", "check_geometry"}


def known_crs(desc):
    crs = desc.spatialReference
    if crs.type not in ("Projected", "Geographic"):
        raise ValueError("坐标系未知：" + desc.catalogPath)
    return crs


def write_record(folder, record):
    temp = folder / "report.tmp"
    temp.write_text(json.dumps(record, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    temp.replace(folder / "report.json")


def write_csv(path, headers, rows):
    with Path(path).open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(headers)
        writer.writerows(rows)


def merged_rule(defaults, rule):
    unknown = (set(defaults) | set(rule)) - RULE_KEYS
    if unknown:
        raise ValueError("未知规则项：" + str(sorted(unknown)))
    value = dict(defaults)
    for key, item in rule.items():
        if isinstance(item, dict) and isinstance(value.get(key), dict):
            value[key] = {**value[key], **item}
        else:
            value[key] = item
    return value


def geometry_problems(arcpy, path):
    """CheckGeometry results: (feature problems by type, dataset-level notes such as a missing spatial index)."""
    table = "memory\\check_" + arcpy.ValidateTableName(Path(path).stem, "memory")
    try:
        arcpy.management.CheckGeometry(str(path), table, "ESRI")
        rows = list(arcpy.da.SearchCursor(table, ["FEATURE_ID", "PROBLEM"]))
        problems = Counter(problem for fid, problem in rows if fid is not None and fid >= 0)
        notes = sorted({problem for fid, problem in rows if fid is None or fid < 0})
        return dict(problems), notes
    finally:
        if arcpy.Exists(table):
            arcpy.management.Delete(table)


def inspect_dataset(arcpy, path, rule):
    """Quality checks of one dataset; returns (rows, issues). Raises ValueError on structural problems."""
    desc = arcpy.Describe(str(path))
    crs = known_crs(desc)
    wkid = rule.get("expected_wkid")
    if wkid is not None and crs.factoryCode != int(wkid):
        raise ValueError(f"坐标系 WKID 预期 {wkid}，实际 {crs.factoryCode or crs.name}")
    fields = {f.name: f.type for f in arcpy.ListFields(str(path))}
    missing = [name for name in rule.get("required_fields", []) if name not in fields]
    if missing:
        raise ValueError("缺少必填字段：" + "、".join(missing))
    for name, expected in rule.get("field_types", {}).items():
        if fields.get(name) != expected:
            raise ValueError(f"{name}: 预期 {expected}，实际 {fields.get(name)}")
    id_field = rule.get("id_field")
    not_null = [name for name in rule.get("not_null", []) if name != id_field]
    for name in [id_field, *not_null]:
        if name and name not in fields:
            raise ValueError("规则引用了不存在的字段：" + name)
    names = ["OID@"] + ([id_field] if id_field else []) + not_null
    seen = set()
    issues = Counter()
    rows = 0
    with arcpy.da.SearchCursor(str(path), names) as cursor:
        for row in cursor:
            rows += 1

            offset = 1
            if id_field:
                value = row[1]
                offset = 2
                if value is None or not str(value).strip():
                    issues["empty_id"] += 1
                elif value in seen:
                    issues["duplicate_id"] += 1
                seen.add(value)
            for name, value in zip(not_null, row[offset:]):
                if value is None or (isinstance(value, str) and not value.strip()):
                    issues["null:" + name] += 1
    notes = []
    problems, notes = geometry_problems(arcpy, path)
    for problem, count in problems.items():
        issues["geometry:" + problem] += count
    return rows, fields, issues, notes


def ingest(args, folder):
    import arcpy
    root = Path(args["input_root"])
    if not root.is_absolute() or not root.is_dir() or folder.resolve().is_relative_to(root.resolve()):
        raise ValueError("请给出绝对输入目录，并将输出放在输入目录之外。")
    sources = sorted(Path(base) / name for base, _, names in arcpy.da.Walk(str(root), datatype="FeatureClass") for name in names)
    if not sources:
        raise ValueError("输入目录中没有可读取的矢量要素类。")
    rules = args.get("rules") or {}
    defaults = args.get("defaults") or {}
    dry_run = bool(args.get("dry_run"))
    keys = [p.relative_to(root).as_posix() for p in sources]
    if set(rules) - set(keys):
        raise ValueError("以下规则未匹配数据：" + str(sorted(set(rules) - set(keys))))
    gdb = folder / "delivery.gdb"
    if not dry_run:
        arcpy.management.CreateFileGDB(str(folder), gdb.name)
    items = []
    for index, (path, key) in enumerate(zip(sources, keys), 1):
        item = {"source": key, "issues": {}}
        target = str(gdb / arcpy.ValidateTableName(f"fc_{index}_{path.stem}", str(gdb)))
        try:
            rule = merged_rule(defaults, rules.get(key, {}))
            rows, fields, issues, notes = inspect_dataset(arcpy, path, rule)
            item.update(rows=rows, issues=dict(issues))
            if notes:
                item["notes"] = notes
            if issues:
                raise ValueError("数据未通过质检。")
            if dry_run:
                item.update(status="passed")
                items.append(item)
                continue
            mappings = arcpy.FieldMappings()
            mappings.addTable(str(path))
            for old, new in rule.get("rename", {}).items():
                idx = mappings.findFieldMapIndex(old)
                if idx < 0 or new in fields or not new or arcpy.ValidateFieldName(new, str(gdb)) != new:
                    raise ValueError(f"无效字段映射 {old} -> {new}")
                fmap = mappings.getFieldMap(idx)
                field = fmap.outputField
                field.name = field.aliasName = new
                fmap.outputField = field
                mappings.replaceFieldMap(idx, fmap)
            arcpy.conversion.ExportFeatures(str(path), target, field_mapping=mappings)
            if int(arcpy.management.GetCount(target)[0]) != rows:
                raise ValueError("导入后记录数不一致。")
            if not set(rule.get("rename", {}).values()).issubset({f.name for f in arcpy.ListFields(target)}):
                raise ValueError("导入后字段映射不一致。")
            item.update(status="imported", output=target)
        except Exception as error:
            if not dry_run and arcpy.Exists(target):
                arcpy.management.Delete(target)
            item.update(status="rejected", error=str(error))
        items.append(item)
    qc = folder / "qc_report.csv"
    write_csv(qc, ["source", "status", "rows", "issues", "error", "notes", "output"],
              ([i["source"], i["status"], i.get("rows", ""),
                "; ".join(f"{k}={v}" for k, v in i["issues"].items()), i.get("error", ""),
                "; ".join(i.get("notes", [])), i.get("output", "")]
               for i in items))
    status = Counter(i["status"] for i in items)
    return {"status": "partial" if status["rejected"] else "completed", "dry_run": dry_run,
            "summary": dict(status), "qc_report": str(qc), "datasets": items}


def same_crs(a, b):
    return a.exportToString().split(";")[0] == b.exportToString().split(";")[0]


def union_geometry(geometries):
    union = None
    for geometry in geometries:
        union = geometry if union is None else union.union(geometry)
    return union


def zonal(args, folder):
    import arcpy
    zones, features = args["zones"], args["features"]
    if not all(Path(p).is_absolute() for p in (zones, features)):
        raise ValueError("输入要素类路径须为绝对路径。")
    zone_desc, desc = arcpy.Describe(zones), arcpy.Describe(features)
    if zone_desc.shapeType != "Polygon" or desc.shapeType not in ("Polyline", "Polygon"):
        raise ValueError("分区须为面，统计对象须为线或面。")
    if not same_crs(known_crs(zone_desc), known_crs(desc)):
        raise ValueError("两个图层须使用同一坐标系，请先投影。")
    group = args.get("group_field") or None
    zone_field = args.get("zone_id_field") or None
    available = {f.name for f in arcpy.ListFields(zones)}
    if zone_field and zone_field not in available:
        raise ValueError("分区字段不存在：" + zone_field)
    if group and group not in {f.name for f in arcpy.ListFields(features)}:
        raise ValueError("分类字段不存在：" + group)
    area = desc.shapeType == "Polygon"
    unit = "hectares" if area else "kilometers"
    ratio = "coverage_percent" if area else "density_km_per_km2"
    table = folder / "zone_totals.csv"
    detail = folder / "zone_groups.csv"
    zone_shapes, totals_rows, group_rows = [], [], []
    grand_total = 0.0
    with arcpy.da.SearchCursor(zones, ["OID@", "SHAPE@"] + ([zone_field] if zone_field else [])) as zone_rows:
        for record in zone_rows:
            oid, zone = record[:2]
            label = record[2] if zone_field else oid
            if not zone or not zone.pointCount:
                raise ValueError(f"空分区几何 OID={oid}")
            zone_shapes.append(zone)
            zone_ha = zone.getArea("GEODESIC", "HECTARES")
            lengths, counts = Counter(), Counter()
            with arcpy.da.SearchCursor(features, ["SHAPE@"] + ([group] if group else []),
                                       spatial_filter=zone, spatial_relationship="INTERSECTS") as rows:
                for row in rows:
                    if not row[0]:
                        continue
                    part = row[0].intersect(zone, 4 if area else 2)
                    if not part or not part.pointCount:
                        continue
                    amount = part.getArea("GEODESIC", "HECTARES") if area else part.getLength("GEODESIC", "KILOMETERS")
                    if amount > 0:
                        category = row[1] if group else None
                        counts[category] += 1
                        lengths[category] += amount
            total = sum(lengths.values())
            grand_total += total
            share = (100 * total / zone_ha if area else total / (zone_ha / 100)) if zone_ha else 0
            totals_rows.append([oid, label, sum(counts.values()), round(total, 6), round(zone_ha, 4), round(share, 6)])
            for category in sorted(counts, key=str):
                group_rows.append([oid, label, category, counts[category], round(lengths[category], 6)])
    write_csv(table, ["zone_oid", "zone_id", "feature_count", unit, "zone_hectares", ratio], totals_rows)
    write_csv(detail, ["zone_oid", "zone_id", "category", "feature_count", unit], group_rows)
    zone_sum = sum(z.getArea("GEODESIC", "HECTARES") for z in zone_shapes)
    union = union_geometry(zone_shapes)
    union_ha = union.getArea("GEODESIC", "HECTARES") if union else 0
    overlap = max(zone_sum - union_ha, 0)
    overlaps = overlap > max(1e-6 * zone_sum, 0.01)
    result = {"status": "completed", "totals": str(table), "groups": str(detail), "unit": unit,
              "zone_count": len(totals_rows), "zero_hit_zones": sum(1 for r in totals_rows if not r[2]),
              "sum_of_zones": round(grand_total, 6),
              "zones_overlap": overlaps, "overlap_hectares": round(overlap, 4) if overlaps else 0}
    if overlaps:
        result["warning"] = "分区之间存在重叠，各分区结果相加会重复计入重叠部分。"
    return result


def coverage(args, folder):
    import coverage_analysis
    result = coverage_analysis.run({k: v for k, v in args.items() if k not in ("output_folder", "r_report")}, folder, folder_reserved=True)
    result["status"] = "completed"
    if args.get("r_report"):
        from coverage_report import render
        from subprocess import TimeoutExpired
        try:
            result["r_report"] = {"status": "completed", **render(result)}
        except (OSError, ValueError, RuntimeError, TimeoutExpired) as exc:
            result["r_report"] = {"status": "unavailable" if isinstance(exc, FileNotFoundError) else "failed",
                                  "message": str(exc)}
    return result


def population(args, folder):
    import population_workflow
    return population_workflow.run(args, folder)


def run(operation, args):
    import arcpy
    if operation not in OPERATIONS:
        raise ValueError("未知操作：" + str(operation) + "；可用：" + "、".join(OPERATIONS))
    if not isinstance(args, dict) or not args.get("output_folder"):
        raise ValueError("参数须为 JSON 对象，并包含 output_folder。")
    folder = Path(args["output_folder"])
    if not folder.is_absolute():
        raise ValueError("输出必须是新的绝对目录。")
    folder.mkdir(parents=True, exist_ok=False)
    report = {"operation": operation, "parameters": args, "folder": str(folder), "status": "running"}
    write_record(folder, report)
    handler = {"batch_ingest": ingest, "zonal_measure": zonal, "coverage_analysis": coverage,
               "population_estimate": population}[operation]
    try:
        with arcpy.EnvManager(extent=None, overwriteOutput=False, addOutputsToMap=False):
            report.update(handler(args, folder))
    except Exception as error:
        report.update(status="failed", error=str(error))
        raise
    finally:
        if folder.is_dir():
            write_record(folder, report)
    return report



