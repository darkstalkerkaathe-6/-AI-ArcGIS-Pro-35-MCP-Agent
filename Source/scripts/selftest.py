"""One-command acceptance test of the local workflows on synthetic data (no Pro window, no user data).

    python agent_call.py selftest [--output D:/tmp/selftest-01]

Builds a small CGCS2000 GK (WKID 4548) scene with known answers, runs batch_ingest (incl. dry_run),
zonal_measure, coverage_analysis and population_estimate (polygon and raster), and compares the results.
"""
import csv
import json
import os
import tempfile
import uuid
from pathlib import Path

import arcpy

import vector_workflows

WKID = 4548
X0, Y0, KM = 500000.0, 3500000.0, 1000.0


def square(x1, y1, x2, y2):
    return arcpy.Polygon(arcpy.Array([arcpy.Point(x1, y1), arcpy.Point(x1, y2), arcpy.Point(x2, y2),
                                      arcpy.Point(x2, y1), arcpy.Point(x1, y1)]), arcpy.SpatialReference(WKID))


def line(*points):
    return arcpy.Polyline(arcpy.Array([arcpy.Point(*p) for p in points]), arcpy.SpatialReference(WKID))


def km(x, y):
    return X0 + x * KM, Y0 + y * KM


def create(workspace, name, shape, fields, rows, wkid=WKID):
    sr = arcpy.SpatialReference(wkid) if wkid else None
    arcpy.management.CreateFeatureclass(str(workspace), name, shape, spatial_reference=sr)
    path = str(Path(workspace) / name)
    for field, kind in fields:
        arcpy.management.AddField(path, field, kind)
    names = [f for f, _ in fields]
    with arcpy.da.InsertCursor(path, ["SHAPE@"] + names) as cursor:
        for row in rows:
            cursor.insertRow(row)
    return path


def make_bowtie(path):
    """Turn the single square written by ArcPy into a self-intersecting bow tie by swapping two vertices in the .shp
    bytes; ArcPy geometry constructors would repair a bow tie before writing it."""
    import struct
    data = bytearray(Path(path).read_bytes())
    points = 100 + 8 + 44 + 4  # file header, record header, type/box/counts, one part index
    vertex = [struct.unpack_from("<2d", data, points + 16 * i) for i in range(5)]
    vertex[1], vertex[2] = vertex[2], vertex[1]
    for i, xy in enumerate(vertex):
        struct.pack_into("<2d", data, points + 16 * i, *xy)
    Path(path).write_bytes(bytes(data))


def build(data):
    gdb = data / "scene.gdb"
    arcpy.management.CreateFileGDB(str(data), gdb.name)
    # Z1, Z2 adjacent 10x10 km; Z3 straddles both (overlap 100 km2); Z4 far away (zero hits).
    zones = create(gdb, "zones", "POLYGON", [("name", "TEXT")], [
        (square(*km(0, 0), *km(10, 10)), "Z1"), (square(*km(10, 0), *km(20, 10)), "Z2"),
        (square(*km(5, 0), *km(15, 10)), "Z3"), (square(*km(100, 0), *km(110, 10)), "Z4")])
    roads = create(gdb, "roads", "POLYLINE", [("road_type", "TEXT")], [
        (line(km(-5, 5), km(25, 5)), "主干道"), (line(km(2, 0), km(2, 10)), "支路")])
    units = create(gdb, "units", "POLYGON", [("pop", "DOUBLE")], [
        (square(*km(0, 0), *km(10, 10)), 1000.0), (square(*km(10, 0), *km(20, 10)), 2000.0)])
    points = create(gdb, "facilities", "POINT", [("fid_code", "TEXT"), ("kind", "TEXT")], [
        (arcpy.PointGeometry(arcpy.Point(*km(2, 5)), arcpy.SpatialReference(WKID)), "S1", "学校"),
        (arcpy.PointGeometry(arcpy.Point(*km(12, 5)), arcpy.SpatialReference(WKID)), "H1", "医院"),
        (arcpy.PointGeometry(arcpy.Point(*km(30, 5)), arcpy.SpatialReference(WKID)), "S2", "学校")])
    # 1 km count raster, 20 x 10 cells: 10 persons/cell west of x=10 km, 20 east.
    import numpy
    grid = numpy.full((10, 20), 10.0)
    grid[:, 10:] = 20.0
    raster = arcpy.NumPyArrayToRaster(grid, arcpy.Point(X0, Y0), KM, KM)
    tif = str(data / "pop_count.tif")
    raster.save(tif)
    arcpy.management.DefineProjection(tif, arcpy.SpatialReference(WKID))
    # Delivery folder: one good layer, one with duplicate ids, one without a coordinate system.
    delivery = data / "delivery"
    (delivery / "sub").mkdir(parents=True)
    arcpy.conversion.ExportFeatures(roads, str(delivery / "roads.shp"))
    arcpy.management.AddField(str(delivery / "roads.shp"), "road_id", "TEXT")
    with arcpy.da.UpdateCursor(str(delivery / "roads.shp"), ["OID@", "road_id"]) as rows:
        for oid, _ in rows:
            rows.updateRow([oid, f"R{oid}"])
    create(delivery / "sub", "pois.shp", "POINT", [("poi_id", "TEXT")], [
        (arcpy.PointGeometry(arcpy.Point(*km(1, 1))), "P1"), (arcpy.PointGeometry(arcpy.Point(*km(2, 2))), "P1")])
    create(delivery / "sub", "nocrs.shp", "POINT", [], [(arcpy.PointGeometry(arcpy.Point(*km(1, 1))),)], wkid=None)
    create(delivery / "sub", "parcels.shp", "POLYGON", [("parcel", "TEXT")], [(square(*km(0, 0), *km(1, 1)), "A")])
    make_bowtie(delivery / "sub" / "parcels.shp")
    return dict(zones=zones, roads=roads, units=units, points=points, raster=tif, delivery=str(delivery))


def near(actual, expected, tolerance=0.005):
    return abs(actual - expected) <= max(abs(expected) * tolerance, 1e-6)


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def main(output=None):
    root = Path(output) if output else Path(tempfile.gettempdir()) / ("AutomaticArcGISPro-selftest-" + uuid.uuid4().hex[:8])
    root.mkdir(parents=True, exist_ok=False)
    data = root / "data"
    data.mkdir()
    scene = build(data)
    checks = []

    def check(name, ok, detail):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    def call(op, args):
        try:
            return vector_workflows.run(op, args)
        except Exception as exc:
            check(op, False, "异常：" + str(exc))
            return None

    rules = {"roads.shp": {"id_field": "road_id", "rename": {"road_id": "business_id"}},
             "sub/pois.shp": {"id_field": "poi_id"}}
    dry = call("batch_ingest", {"input_root": scene["delivery"], "output_folder": str(root / "ingest-dry"),
                                "rules": rules, "dry_run": True})
    if dry:
        check("batch_ingest dry_run", dry["summary"] == {"passed": 1, "rejected": 3} and not (root / "ingest-dry/delivery.gdb").exists(),
              dry["summary"])
    ing = call("batch_ingest", {"input_root": scene["delivery"], "output_folder": str(root / "ingest"), "rules": rules,
                                "defaults": {"expected_wkid": WKID, "check_geometry": True}})
    if ing:
        by = {d["source"]: d for d in ing["datasets"]}
        check("batch_ingest", ing["status"] == "partial" and by["roads.shp"]["status"] == "imported"
              and by["sub/pois.shp"]["issues"] == {"duplicate_id": 1} and by["sub/nocrs.shp"]["status"] == "rejected"
              and by["sub/parcels.shp"]["status"] == "rejected"
              and any(k.startswith("geometry:") for k in by["sub/parcels.shp"]["issues"])
              and Path(ing["qc_report"]).is_file(), {k: (v["status"], v["issues"], v.get("error")) for k, v in by.items()})

    zon = call("zonal_measure", {"zones": scene["zones"], "features": scene["roads"], "group_field": "road_type",
                                 "zone_id_field": "name", "output_folder": str(root / "zonal")})
    if zon:
        totals = {r["zone_id"]: float(r["kilometers"]) for r in read_csv(zon["totals"])}
        expected = {"Z1": 20, "Z2": 10, "Z3": 10, "Z4": 0}
        check("zonal_measure 线长", all(near(totals[k], v) for k, v in expected.items()), totals)
        check("zonal_measure 重叠识别", zon["zones_overlap"] and near(zon["overlap_hectares"], 10000), zon["overlap_hectares"])
        check("zonal_measure 零命中", zon["zero_hit_zones"] == 1, zon["zero_hit_zones"])

    cov = call("coverage_analysis", {"source": scene["roads"], "facilities": scene["points"], "distance_m": 1000,
                                     "facility_id_field": "fid_code", "group_field": "kind",
                                     "output_folder": str(root / "coverage")})
    if cov:
        check("coverage_analysis 去重", cov["unique_facilities"] == 2 and cov["range_facility_pairs"] == 3,
              {"unique": cov["unique_facilities"], "pairs": cov["range_facility_pairs"]})

    expected = {1: 1000, 2: 2000, 3: 1500, 4: 0}
    for kind, extra in (("面", {"population": scene["units"], "population_field": "pop"}),
                        ("栅格", {"population": scene["raster"]})):
        pop = call("population_estimate", {"ranges": scene["zones"], "output_folder": str(root / ("population-" + ("poly" if kind == "面" else "raster"))), **extra})
        if pop:
            per = {int(r["range_oid"]): float(r["population"]) for r in read_csv(pop["range_population"])}
            check(f"population_estimate（{kind}）逐范围", all(near(per[k], v) for k, v in expected.items()), per)
            check(f"population_estimate（{kind}）去重", near(pop["covered_population"], 3000) and near(pop["overlap_double_count"], 1500),
                  {"covered": pop["covered_population"], "double": pop["overlap_double_count"]})
    buf = call("population_estimate", {"source": scene["points"], "distance_m": 500, "population": scene["units"],
                                       "population_field": "pop", "range_id_field": "fid_code",
                                       "output_folder": str(root / "population-buffer")})
    if buf:
        # 500 m geodesic circle (~78.5 ha) inside unit 1 (1000 persons / 10000 ha) and unit 2 (2000 / 10000 ha).
        per = {r["range_id"]: float(r["population"]) for r in read_csv(buf["range_population"])}
        check("population_estimate 缓冲区", near(per["S1"], 7.854, 0.01) and near(per["H1"], 15.708, 0.01) and per["S2"] == 0, per)

    passed = all(c["ok"] for c in checks)
    report = {"ok": passed, "passed": sum(c["ok"] for c in checks), "total": len(checks), "folder": str(root), "checks": checks}
    (root / "selftest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return report

