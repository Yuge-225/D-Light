"""Exploded assembly picture of the v2 flower (Blender, run from the repo root):

    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python cad/render_v2_exploded.py -- out.png

Writes out.png plus out.json (2D pixel anchors of each part, for labels).
"""
import sys, json, bpy, mathutils
from bpy_extras.object_utils import world_to_camera_view
out = sys.argv[sys.argv.index("--") + 1]
for o in list(bpy.data.objects): bpy.data.objects.remove(o)
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"; sc.display.shading.light = "STUDIO"
sc.display.shading.color_type = "OBJECT"; sc.display.shading.show_cavity = True
sc.display.shading.show_object_outline = True
sc.render.resolution_x, sc.render.resolution_y = 1000, 1700
sc.render.film_transparent = False
sc.display.shading.background_type = "VIEWPORT"
sc.display.shading.background_color = (1, 1, 1)
bpy.context.scene.world = bpy.data.worlds.new("w") if not bpy.context.scene.world else bpy.context.scene.world
bpy.context.scene.world.color = (1, 1, 1)
T = mathutils.Matrix.Translation
anchors = {}
def imp(path, col, M=mathutils.Matrix.Identity(4)):
    bpy.ops.wm.stl_import(filepath=path); o = bpy.context.selected_objects[0]
    o.data.transform(M); o.color = (*col, 1); return o
def boxobj(c, s, col):
    bpy.ops.mesh.primitive_cube_add(location=c); o = bpy.context.active_object
    o.scale = (s[0] / 2, s[1] / 2, s[2] / 2); o.color = (*col, 1); return o
def halve(o):   # cut away the +X... front-left quarter so the inside shows
    bpy.ops.mesh.primitive_cube_add(location=(100, -100, 100)); c = bpy.context.active_object; c.scale = (100, 100, 200)
    m = o.modifiers.new("b", "BOOLEAN"); m.operation = "DIFFERENCE"; m.object = c; m.solver = "EXACT"
    bpy.context.view_layer.objects.active = o; bpy.ops.object.modifier_apply(modifier="b"); bpy.data.objects.remove(c)
GREY = (0.45, 0.45, 0.5)
gap = 45
z = 0
o = imp("3D_printings/plant_pot_ring.stl", (0.2, 0.35, 0.8)); halve(o); anchors["ring"] = (70, 0, 18)
z += 37 + 40
o = imp("3D_printings/plant_pot_body.stl", (0.3, 0.8, 0.85), T((0, 0, z))); halve(o); anchors["body"] = (78, 0, z + 45)
z += 71.4 + 30
imp("cad/stl/base_v2.stl", (0.98, 0.85, 0.15), T((0, 0, z))); anchors["base"] = (29, 0, z + 25)
z_base = z
z += 48 + 25
boxobj((0, -5.5, z + 11.4), (12.2, 22.8, 22.8), GREY); boxobj((0, -5.5, z + 18.5 + 1.25), (12.2, 32.5, 2.5), GREY)
boxobj((0, 0, z + 25), (6, 6, 4), GREY); anchors["servo1"] = (6, -10, z + 12)
z += 30 + 12
boxobj((0, 0, z), (33, 8, 2), (0.95, 0.95, 0.95)); anchors["horn"] = (16, 0, z)
z += 2 + 20
imp("cad/stl/stem_v2.stl", (0.12, 0.12, 0.12), T((0, 0, z))); anchors["stem"] = (8, 0, z + 70); anchors["foot"] = (26, 0, z + 4)
shaft = z + 121.9
boxobj((0, -25.5 - 11.4 - 25, shaft - 5.5), (12.2, 22.8, 22.8), GREY); anchors["servo2"] = (6, -62, shaft + 8)
M = mathutils.Matrix(((1, 0, 0, 0), (0, 0, 1, -59 - 10 - 60), (0, 1, 0, shaft), (0, 0, 0, 1)))
imp("cad/stl/head_v1.stl", (0.98, 0.72, 0.1), M); anchors["head"] = (75, -129, shaft + 20)
cd = bpy.data.cameras.new("c"); cd.type = "ORTHO"; cd.clip_end = 6000
cam = bpy.data.objects.new("c", cd); sc.collection.objects.link(cam); sc.camera = cam
target = mathutils.Vector((0, -40, (shaft + 80) / 2))
d = mathutils.Vector((1.0, -1.1, 0.45)).normalized()
cam.location = target + d * 2000
cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
cd.ortho_scale = shaft + 150
sc.render.filepath = out; bpy.ops.render.render(write_still=True)
bpy.context.view_layer.update()
px = {}
for k, p in anchors.items():
    v = world_to_camera_view(sc, cam, mathutils.Vector(p))
    px[k] = (v.x * sc.render.resolution_x, (1 - v.y) * sc.render.resolution_y)
json.dump(px, open(out + ".json", "w"))
