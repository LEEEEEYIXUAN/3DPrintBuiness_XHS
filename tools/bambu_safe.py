"""用 Bambu Studio 命令行切片（P2S / A1 mini）。

Bambu Studio 自带的系统预设是层层继承的（inherits），命令行不会自动展开，
直接传会缺很多参数（比如耗材密度，结果算出来 0 克）。所以这里先把预设“拍平”，
再写成临时 json 交给命令行。
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import tempfile
import zipfile
from pathlib import Path

# 打印机 → 用哪套系统预设。改喷嘴/耗材在这里改。
PRINTER_PRESETS = {
    "a1mini": {
        "label": "A1 mini",
        "machine": "Bambu Lab A1 mini 0.4 nozzle",
        "process": "0.20mm Standard @BBL A1M",
        "filament": "Bambu PLA Basic @BBL A1M",
        "bed_type": "Textured PEI Plate",  # A1 mini 标配纹理 PEI 板，且不支持 Cool Plate
    },
    "p2s": {
        "label": "P2S",
        "machine": "Bambu Lab P2S 0.4 nozzle",
        "process": "0.20mm Standard @BBL P2S",
        "filament": "Bambu PLA Basic @BBL P2S",
        "bed_type": "Textured PEI Plate",  # 换成光面板时改这里
    },
}

# 打印板类型 → 耗材预设里对应的热床温度字段
BED_TEMP_KEY = {
    "Textured PEI Plate": "textured_plate_temp",
    "Cool Plate": "cool_plate_temp",
    "Engineering Plate": "eng_plate_temp",
    "High Temp Plate": "hot_plate_temp",
    "Smooth PEI Plate": "hot_plate_temp",
}

# 在系统预设之上改的工艺参数（值按 Bambu 的写法都是字符串）
DEFAULT_PROCESS_OVERRIDES = {
    "wall_loops": "3",
    "sparse_infill_density": "15%",
}


def find_bambu() -> tuple[Path, Path]:
    """返回 (可执行文件, BBL 预设目录)。可以用环境变量 BAMBU_STUDIO_BIN / BAMBU_PROFILES_DIR 覆盖。"""
    env_bin = os.environ.get("BAMBU_STUDIO_BIN")
    env_prof = os.environ.get("BAMBU_PROFILES_DIR")
    if platform.system() == "Darwin":
        app = Path("/Applications/BambuStudio.app")
        exe = Path(env_bin) if env_bin else app / "Contents/MacOS/BambuStudio"
        prof = Path(env_prof) if env_prof else app / "Contents/Resources/profiles/BBL"
    else:
        root = Path("/opt/bambustudio")
        exe = Path(env_bin) if env_bin else root / "bin/bambu-studio"
        prof = Path(env_prof) if env_prof else root / "resources/profiles/BBL"
    if not exe.exists():
        raise FileNotFoundError(f"找不到 Bambu Studio：{exe}（可设置 BAMBU_STUDIO_BIN）")
    if not prof.exists():
        raise FileNotFoundError(f"找不到预设目录：{prof}（可设置 BAMBU_PROFILES_DIR）")
    return exe, prof


def bambu_version(exe: Path) -> str:
    try:
        with tempfile.TemporaryDirectory() as tmp:  # 它会在当前目录写 result.json，放到临时目录
            out = subprocess.run([str(exe), "--help"], capture_output=True, text=True, timeout=60, env=_env(exe), cwd=tmp)
        first = (out.stdout or out.stderr).strip().splitlines()[0]
        return first.rstrip(":")
    except Exception as e:  # noqa: BLE001
        return f"unknown ({e})"


def _env(exe: Path) -> dict:
    env = dict(os.environ)
    if platform.system() == "Linux":
        env["LD_LIBRARY_PATH"] = str(exe.parent)
        env["LC_ALL"] = "C"
        env.pop("WAYLAND_DISPLAY", None)
    return env


def _index(profiles: Path) -> dict:
    """按 (类别目录, name) 建索引。G-code 模板文件没有 type 字段，也要收进来。"""
    idx = {}
    for kind in ("machine", "process", "filament"):
        for f in (profiles / kind).glob("*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            name = d.get("name") or f.stem
            idx[(kind, name)] = d
    return idx


_META_KEYS = {"name", "type", "from", "inherits", "include", "instantiation", "setting_id", "description"}


def flatten(profiles: Path, kind: str, name: str, _idx: dict | None = None) -> dict:
    """按 Bambu Studio 自己的规则展开预设（见 PresetBundle.cpp 的 load_vendor_configs_from_json）：
    结果 = 父预设展开后的值 → 叠加 include 引用的模板（开机/结束/换料 G-code 等）→ 叠加自己的值。

    注意：include 不能漏。漏了的话会用通用父预设里的开机/结束 G-code，
    那套是给 256mm 大机器写的，在 A1 mini 上可能撞到边框。
    """
    idx = _idx or _index(profiles)
    if (kind, name) not in idx:
        raise KeyError(f"预设不存在：{kind} / {name}")

    def resolve(n: str, depth: int = 0) -> dict:
        if depth > 20:
            raise RuntimeError(f"继承链太深：{name}")
        d = idx[(kind, n)]
        merged = resolve(d["inherits"], depth + 1) if d.get("inherits") else {}
        includes = d.get("include") or []
        if isinstance(includes, str):
            includes = [includes]
        for inc in includes:
            if (kind, inc) not in idx:
                raise KeyError(f"{n} 引用的模板不存在：{inc}")
            merged.update({k: v for k, v in idx[(kind, inc)].items() if k not in _META_KEYS})
        merged.update({k: v for k, v in d.items() if k not in ("inherits", "include")})
        return merged

    out = resolve(name)
    out["inherits"] = ""
    out["name"] = name
    out["from"] = "system"
    out["instantiation"] = "true"
    return out


def write_presets(printer: str, out_dir: Path, process_overrides: dict | None = None) -> dict:
    exe, profiles = find_bambu()
    idx = _index(profiles)
    cfg = PRINTER_PRESETS[printer]
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: dict = {}
    flat: dict = {}
    for kind in ("machine", "process", "filament"):
        d = flatten(profiles, kind, cfg[kind], idx)
        if kind == "process":
            d.update(DEFAULT_PROCESS_OVERRIDES)
            d["curr_bed_type"] = cfg["bed_type"]
            d.update(process_overrides or {})
        p = out_dir / f"{kind}.json"
        p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        paths[kind] = p
        flat[kind] = d
    # 切片后用来核对的“应该是什么”
    model = idx.get(("machine", flat["machine"].get("printer_model", "")), {})
    start = [ln for ln in flat["machine"].get("machine_start_gcode", "").splitlines() if ln.strip()]
    bed_key = BED_TEMP_KEY.get(cfg["bed_type"])
    paths["expect"] = {
        "printer_model": flat["machine"].get("printer_model"),
        "model_id": model.get("model_id", ""),
        "start_gcode_first_line": start[0] if start else "",
        "bed_type": cfg["bed_type"],
        "bed_temp": int(float(flat["filament"][bed_key][0])) if bed_key and bed_key in flat["filament"] else None,
        "printable_area": flat["machine"].get("printable_area"),
    }
    return paths


def slice_models(
    printer: str,
    models: list[Path],
    out_3mf: Path,
    process_overrides: dict | None = None,
    timeout: int = 900,
) -> dict:
    """把一组 STL 放到同一块板上切片，输出 .gcode.3mf，返回耗时/用料摘要。"""
    exe, _ = find_bambu()
    out_3mf = Path(out_3mf).resolve()
    out_3mf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bambu_") as tmp:
        tmp = Path(tmp)
        presets = write_presets(printer, tmp / "presets", process_overrides)
        cmd = [
            str(exe),
            "--orient", "0",
            "--arrange", "1",
            "--load-settings", f"{presets['machine']};{presets['process']}",
            "--load-filaments", str(presets["filament"]),
            "--slice", "0",
            "--debug", "2",
            "--export-3mf", str(out_3mf),
            *[str(Path(m).resolve()) for m in models],
        ]
        # 说明：Linux 版命令行生成缩略图要 Wayland + OpenGL，服务器上没有，所以云端切出来的文件没有预览小图；
        # Mac 上切的会有。不影响打印。
        proc = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=timeout, env=_env(exe))
        log = (proc.stdout or "") + (proc.stderr or "")
        result_file = tmp / "result.json"
        result = json.loads(result_file.read_text()) if result_file.exists() else {}
    expect = presets["expect"]
    if out_3mf.exists() and expect.get("model_id"):
        _patch_model_id(out_3mf, expect["model_id"])
    summary = summarize(result, out_3mf)
    summary["safety"] = verify_gcode(out_3mf, expect) if out_3mf.exists() else {"ok": False}
    summary.update(
        {
            "printer": PRINTER_PRESETS[printer]["label"],
            "presets": {k: PRINTER_PRESETS[printer][k] for k in ("machine", "process", "filament")},
            "process_overrides": {**DEFAULT_PROCESS_OVERRIDES, **(process_overrides or {})},
            "models": [Path(m).name for m in models],
            "return_code": proc.returncode,
            "output": str(out_3mf),
        }
    )
    errors = [ln for ln in log.splitlines() if "[error]" in ln and "glfw" not in ln.lower()]
    summary["log_errors"] = errors[-10:]
    summary["ok"] = (
        proc.returncode == 0
        and out_3mf.exists()
        and summary.get("has_gcode", False)
        and summary["safety"].get("ok", False)
    )
    return summary


def _patch_model_id(out_3mf: Path, model_id: str) -> None:
    """命令行版不会写 printer_model_id（界面版会），补上，避免发送打印时提示机型不符。"""
    tmp = out_3mf.with_suffix(".tmp")
    with zipfile.ZipFile(out_3mf) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "Metadata/slice_info.config":
                data = data.replace(
                    b'<metadata key="printer_model_id" value=""/>',
                    f'<metadata key="printer_model_id" value="{model_id}"/>'.encode(),
                )
            zout.writestr(item, data)
    tmp.replace(out_3mf)


def verify_gcode(out_3mf: Path, expect: dict) -> dict:
    """切片后的安全核对：机型、开机 G-code、热床温度。任何一项不对都不要拿去打。"""
    import re

    res: dict = {"expect": expect}
    with zipfile.ZipFile(out_3mf) as z:
        cfg = json.loads(z.read("Metadata/project_settings.config"))
        gname = next(n for n in z.namelist() if n.endswith(".gcode"))
        gcode = z.read(gname).decode("utf-8", "ignore")
        info = z.read("Metadata/slice_info.config").decode("utf-8", "ignore")
    body = "\n".join(ln for ln in gcode.splitlines() if not ln.startswith(";"))
    checks = {
        "printer_model": cfg.get("printer_model") == expect["printer_model"],
        "model_id": f'printer_model_id" value="{expect["model_id"]}"' in info,
        "start_gcode": bool(expect["start_gcode_first_line"]) and expect["start_gcode_first_line"] in gcode,
        "bed_type": cfg.get("curr_bed_type") == expect["bed_type"],
    }
    bed = re.findall(r"^\s*M1[49]0 S(\d+)", body, flags=re.M)
    bed_temps = sorted({int(b) for b in bed if int(b) > 0})
    res["bed_temps_in_gcode"] = bed_temps
    if expect.get("bed_temp") is not None:
        checks["bed_temp"] = expect["bed_temp"] in bed_temps
    # 模型部分（开机/结束 G-code 之间）的出料点必须都在打印区域里
    s, e = gcode.find("MACHINE_START_GCODE_END"), gcode.find("MACHINE_END_GCODE_START")
    area = expect.get("printable_area") or []
    if s > 0 and e > s and area:
        pts = [tuple(float(v) for v in a.split("x")) for a in area]
        ax0, ax1 = min(p[0] for p in pts), max(p[0] for p in pts)
        ay0, ay1 = min(p[1] for p in pts), max(p[1] for p in pts)
        x = y = None
        xs, ys = [], []
        for ln in gcode[s:e].splitlines():
            if ln[:3] in ("G0 ", "G1 ", "G2 ", "G3 "):
                mx, my, me = re.search(r" X(-?[\d.]+)", ln), re.search(r" Y(-?[\d.]+)", ln), re.search(r" E(-?[\d.]+)", ln)
                x = float(mx.group(1)) if mx else x
                y = float(my.group(1)) if my else y
                if me and float(me.group(1)) > 0 and x is not None and y is not None:
                    xs.append(x)
                    ys.append(y)
        if xs:
            res["extrusion_bbox"] = [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)]
            checks["inside_bed"] = min(xs) >= ax0 and max(xs) <= ax1 and min(ys) >= ay0 and max(ys) <= ay1
    else:
        checks["inside_bed"] = False
    res["checks"] = checks
    res["ok"] = all(checks.values())
    return res


def summarize(result: dict, out_3mf: Path) -> dict:
    s: dict = {}
    plates = result.get("sliced_plates") or []
    if plates:
        p = plates[0]
        s["print_time_min"] = round(p.get("total_predication", 0) / 60.0, 1)
        s["filament_g"] = round(sum(f.get("total_used_g", 0) for f in p.get("filaments", [])), 1)
        s["warning"] = p.get("warning_message", "")
    s["slicer_message"] = result.get("error_string")
    if out_3mf.exists():
        with zipfile.ZipFile(out_3mf) as z:
            names = z.namelist()
            s["has_gcode"] = any(n.endswith(".gcode") for n in names)
            s["has_thumbnail"] = any(n.startswith("Metadata/plate_") and n.endswith(".png") for n in names)
            if "Metadata/slice_info.config" in names:
                s["slice_info"] = _slice_info(z.read("Metadata/slice_info.config").decode("utf-8", "ignore"))
            for n in names:
                if n.endswith(".gcode"):
                    head = z.read(n)[:6000].decode("utf-8", "ignore")
                    for line in head.splitlines():
                        if "printer_model" in line or "filament_type" in line or "layer_height" in line:
                            s.setdefault("gcode_header", []).append(line.strip("; ").strip())
                    break
        s["size_kb"] = round(out_3mf.stat().st_size / 1024, 1)
    # 有的版本（Mac 上的 02.09.01）命令行不写 result.json：改用 3mf 里 slice_info 的预计时间和重量，数值是一样的
    si = s.get("slice_info") or {}
    if "print_time_min" not in s and si.get("prediction"):
        s["print_time_min"] = round(float(si["prediction"]) / 60.0, 1)
    if "filament_g" not in s and si.get("weight"):
        s["filament_g"] = round(float(si["weight"]), 1)
    return s


def _slice_info(xml: str) -> dict:
    import xml.etree.ElementTree as ET

    out = {}
    try:
        root = ET.fromstring(xml)
        plate = root.find("plate")
        if plate is not None:
            for md in plate.findall("metadata"):
                k, v = md.get("key"), md.get("value")
                if k in ("prediction", "weight", "printer_model_id", "nozzle_diameters", "support_used"):
                    out[k] = v
            fil = plate.find("filament")
            if fil is not None:
                out["filament"] = {k: fil.get(k) for k in ("type", "color", "used_m", "used_g")}
    except ET.ParseError:
        pass
    return out


if __name__ == "__main__":
    import sys

    exe, prof = find_bambu()
    print(bambu_version(exe), prof)
    if len(sys.argv) > 2:
        print(json.dumps(slice_models(sys.argv[1], [Path(a) for a in sys.argv[3:]], Path(sys.argv[2])), ensure_ascii=False, indent=1))
