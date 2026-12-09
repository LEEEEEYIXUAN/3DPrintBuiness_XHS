"""生成相纸盒 STL 并做几何检查，结果写到 out/<name>/check.json。

用法: .venv/bin/python tools/build_box.py [name] [key=value ...]
例:   .venv/bin/python tools/build_box.py mini20 capacity=20
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import trimesh
import cadquery as cq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from models.film_box import BoxParams, make_body, make_lid, lid_rotated, lid_print_pose, summary  # noqa: E402

BEDS = {"P2S": (256, 256, 256), "A1 mini": (180, 180, 180)}


def to_mesh(wp: cq.Workplane, tol=0.02, atol=0.15) -> trimesh.Trimesh:
    shape = wp.val() if len(wp.vals()) == 1 else cq.Compound.makeCompound(wp.vals())
    v, f = shape.tessellate(tol, atol)
    m = trimesh.Trimesh(np.array([(p.x, p.y, p.z) for p in v]), np.array(f), process=True)
    # OCCT 在圆角交汇处会留零面积三角形，去掉后再合并顶点
    m.update_faces(m.nondegenerate_faces())
    m.merge_vertices(digits_vertex=5)
    m.remove_unreferenced_vertices()
    if not m.is_watertight:
        trimesh.repair.fill_holes(m)
    trimesh.repair.fix_normals(m)
    return m


def overhang_area(m: trimesh.Trimesh, angle_deg=50.0, bed_eps=0.3) -> float:
    """朝下且与竖直夹角超过 angle_deg 的面积（不含贴床面），粗略判断要不要支撑。"""
    n = m.face_normals
    c = m.triangles_center
    zmin = m.bounds[0][2]
    down = n[:, 2] < -np.sin(np.radians(angle_deg))
    mask = down & (c[:, 2] > zmin + bed_eps)
    return float(m.area_faces[mask].sum())


def intersect_vol(a: cq.Workplane, b: cq.Workplane) -> float:
    try:
        r = a.intersect(b)
        return float(sum(s.Volume() for s in r.vals()))
    except Exception as e:  # noqa: BLE001
        return -1.0


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "mini20"
    kw = {}
    for a in sys.argv[2:]:
        k, v = a.split("=", 1)
        cur = getattr(BoxParams, k, None)
        if isinstance(cur, bool):
            kw[k] = v.lower() in ("1", "true", "yes")
        elif cur is not None and not isinstance(cur, str):
            kw[k] = type(cur)(v)
        else:
            kw[k] = v
    p = BoxParams(**kw)
    out = ROOT / "out" / name
    out.mkdir(parents=True, exist_ok=True)

    body = make_body(p)
    lid = make_lid(p)
    report = {"params": summary(p), "checks": {}}
    ck = report["checks"]

    ck["body_valid"] = body.val().isValid()
    ck["lid_valid"] = lid.val().isValid()
    ck["body_solids"] = len(body.solids().vals())
    ck["lid_solids"] = len(lid.solids().vals())

    # 闭合状态：只允许卡扣处的小干涉
    ck["closed_overlap_mm3"] = round(intersect_vol(body, lid), 3)
    snap = (p.ridge_h - p.tab_gap)
    ck["snap_interference_mm"] = round(snap, 2)

    # 翻盖扫掠：10°~120° 每 10° 检查一次
    sweep = {}
    for deg in range(10, 125, 10):
        sweep[deg] = round(intersect_vol(body, lid_rotated(p, lid, deg)), 3)
    ck["open_sweep_overlap_mm3"] = sweep
    ck["max_free_open_deg"] = max([d for d in sweep if all(sweep[x] <= 0.01 for x in sweep if x <= d)] or [0])

    # 相纸叠放占位体：放进盒身，盖子闭合时不能碰到
    fw, fh = p.film_wh
    stack = cq.Workplane("XY", origin=(p.wall + p.side_clear, p.wall + p.depth_clear / 2, p.floor)).box(
        fw, p.capacity * p.sheet_t, fh, centered=False)
    ck["film_vs_body_mm3"] = round(intersect_vol(stack, body), 3)
    ck["film_vs_lid_mm3"] = round(intersect_vol(stack, lid), 3)
    ck["film_headroom_mm"] = round(p.body_h + p.lid_h - p.lid_top - (p.floor + fh), 2)

    # 导出：盒身直立，盖子倒扣
    mb = to_mesh(body)
    ml = to_mesh(lid_print_pose(p, lid))
    for m in (mb, ml):
        m.apply_translation([-m.bounds[0][0], -m.bounds[0][1], -m.bounds[0][2]])
    mb.export(out / "body.stl")
    ml.export(out / "lid.stl")
    # 装配预览用
    to_mesh(body.union(lid)).export(out / "assembled_closed.stl")
    to_mesh(body).export(out / "body_asm.stl")
    to_mesh(lid).export(out / "lid_asm.stl")
    to_mesh(lid_rotated(p, lid, 100)).export(out / "lid_open100.stl")

    for tag, m in (("body", mb), ("lid", ml)):
        ck[f"{tag}_watertight"] = bool(m.is_watertight)
        ck[f"{tag}_volume_cm3"] = round(m.volume / 1000, 2)
        ck[f"{tag}_bbox_mm"] = [round(x, 2) for x in m.extents]
        ck[f"{tag}_overhang_mm2_gt50deg"] = round(overhang_area(m), 1)
        ck[f"{tag}_bed_contact_mm2"] = round(float(m.area_faces[(m.triangles_center[:, 2] < 0.05) & (m.face_normals[:, 2] < -0.99)].sum()), 1)
        for bed, (bx, by, bz) in BEDS.items():
            e = m.extents
            ck[f"{tag}_fits_{bed}"] = bool(e[0] <= bx - 10 and e[1] <= by - 10 and e[2] <= bz)

    (out / "check.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(ck, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
