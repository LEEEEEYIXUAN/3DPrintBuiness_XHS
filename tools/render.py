"""用 VTK 离屏渲染 STL，出产品图和检查图。

用法: .venv/bin/python tools/render.py out.png part1.stl[:#rrggbb] part2.stl[:#rrggbb] ... [--view iso|front|back|side|top] [--size 1200x1500] [--bg #f2efe9]
"""
from __future__ import annotations

import sys

import vtk


def hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def main():
    args = sys.argv[1:]
    out = args.pop(0)
    view, size, bg, elev, azim, zoom = "iso", (1200, 1500), "#f2efe9", None, None, 1.0
    parts = []
    while args:
        a = args.pop(0)
        if a == "--view":
            view = args.pop(0)
        elif a == "--size":
            w, h = args.pop(0).split("x")
            size = (int(w), int(h))
        elif a == "--bg":
            bg = args.pop(0)
        elif a == "--elev":
            elev = float(args.pop(0))
        elif a == "--zoom":
            zoom = float(args.pop(0))
        elif a == "--azim":
            azim = float(args.pop(0))
        else:
            spec, _, off = a.partition("@")
            path, _, col = spec.partition(":")
            dx, dy, dz = (float(x) for x in off.split(",")) if off else (0, 0, 0)
            parts.append((path, col or "#d9d4cc", (dx, dy, dz)))

    ren = vtk.vtkRenderer()
    ren.SetBackground(*hex2rgb(bg))
    ren.SetUseFXAA(True)
    for path, col, (dx, dy, dz) in parts:
        r = vtk.vtkSTLReader()
        r.SetFileName(path)
        nm = vtk.vtkPolyDataNormals()
        nm.SetInputConnection(r.GetOutputPort())
        nm.SetFeatureAngle(35)
        mp = vtk.vtkPolyDataMapper()
        mp.SetInputConnection(nm.GetOutputPort())
        ac = vtk.vtkActor()
        ac.SetMapper(mp)
        ac.SetPosition(dx, dy, dz)
        pr = ac.GetProperty()
        pr.SetColor(*hex2rgb(col))
        pr.SetAmbient(0.45)
        pr.SetDiffuse(0.7)
        pr.SetSpecular(0.12)
        pr.SetSpecularPower(20)
        ren.AddActor(ac)

    light = vtk.vtkLight()
    light.SetLightTypeToSceneLight()
    light.SetPosition(-200, -300, 400)
    light.SetFocalPoint(30, 15, 40)
    light.SetIntensity(0.6)
    ren.AddLight(light)
    fill = vtk.vtkLight()
    fill.SetLightTypeToSceneLight()
    fill.SetPosition(300, -200, 150)
    fill.SetFocalPoint(30, 15, 40)
    fill.SetIntensity(0.35)
    ren.AddLight(fill)

    cam = ren.GetActiveCamera()
    ren.ResetCamera()
    fp = cam.GetFocalPoint()
    presets = {"iso": (25, -35), "front": (5, 0), "back": (15, 180), "side": (10, 90), "top": (89, 0)}
    e, az = presets.get(view, (25, -35))
    e = elev if elev is not None else e
    az = azim if azim is not None else az
    cam.SetFocalPoint(*fp)
    cam.SetPosition(fp[0], fp[1] - 500, fp[2])
    cam.SetViewUp(0, 0, 1)
    cam.Azimuth(az)
    cam.Elevation(e)
    cam.OrthogonalizeViewUp()
    ren.ResetCamera()
    cam.Zoom(zoom)

    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.AddRenderer(ren)
    win.SetSize(*size)
    win.SetMultiSamples(8)
    win.Render()
    w2i = vtk.vtkWindowToImageFilter()
    w2i.SetInput(win)
    w2i.Update()
    wr = vtk.vtkPNGWriter()
    wr.SetFileName(out)
    wr.SetInputConnection(w2i.GetOutputPort())
    wr.Write()
    print(out)


if __name__ == "__main__":
    main()
