"""Shaded pictures of STL files (Blender):

    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python cad/render.py -- out.png a.stl [b.stl ...]

Each part gets a front view (looking at its bed side, i.e. the flower's face) and
a back view, side by side.
"""
import sys
import bpy
import mathutils

args = sys.argv[sys.argv.index("--") + 1:]
out, files = args[0], args[1:]
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.display.shading.light = "STUDIO"
sc.display.shading.color_type = "SINGLE"
sc.display.shading.single_color = (0.95, 0.7, 0.2)
sc.display.shading.show_cavity = True
sc.render.resolution_x = sc.render.resolution_y = 700
cd = bpy.data.cameras.new("c"); cd.type = "ORTHO"
cam = bpy.data.objects.new("c", cd); sc.collection.objects.link(cam); sc.camera = cam
shots = []
for f in files:
    bpy.ops.wm.stl_import(filepath=f)
    o = bpy.context.selected_objects[0]
    vs = [v.co for v in o.data.vertices]
    c = mathutils.Vector([(min(v[i] for v in vs) + max(v[i] for v in vs)) / 2 for i in range(3)])
    span = max(max(v[i] for v in vs) - min(v[i] for v in vs) for i in range(3))
    cd.ortho_scale = span * 1.15
    for tag, d in (("bed", (0.35, -0.45, -1)), ("top", (0.35, -0.45, 1))):
        dv = mathutils.Vector(d).normalized()
        cam.location = c + dv * span * 3
        cam.rotation_euler = (-dv).to_track_quat("-Z", "Y").to_euler()
        cd.clip_end = span * 10
        p = f"{out}.{len(shots)}.png"; sc.render.filepath = p
        bpy.ops.render.render(write_still=True); shots.append(p)
    bpy.data.objects.remove(o)
import numpy as np
imgs = [bpy.data.images.load(p) for p in shots]
w, h = imgs[0].size
canvas = np.zeros((h, w * len(imgs), 4), dtype=np.float32)
for i, im in enumerate(imgs):
    canvas[:, i * w:(i + 1) * w] = np.array(im.pixels[:], dtype=np.float32).reshape(h, w, 4)
res = bpy.data.images.new("out", w * len(imgs), h, alpha=True)
res.pixels[:] = canvas.ravel(); res.filepath_raw = out; res.file_format = "PNG"; res.save()
import os
for p in shots:
    os.remove(p)
