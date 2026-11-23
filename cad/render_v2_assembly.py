import sys, bpy, mathutils, math
out = sys.argv[sys.argv.index("--") + 1]
R = "/Users/xuyuge/Desktop/IDD_Final_Project/"
for o in list(bpy.data.objects): bpy.data.objects.remove(o)
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"; sc.display.shading.light = "STUDIO"
sc.display.shading.color_type = "OBJECT"; sc.display.shading.show_cavity = True
sc.render.resolution_x, sc.render.resolution_y = 900, 1100
def imp(path, col, M=mathutils.Matrix.Identity(4), alpha=1.0):
    bpy.ops.wm.stl_import(filepath=R + path); o = bpy.context.selected_objects[0]
    o.data.transform(M); o.color = (*col, alpha); return o
def boxobj(c, s, col):
    bpy.ops.mesh.primitive_cube_add(location=c); o = bpy.context.active_object
    o.scale = (s[0]/2, s[1]/2, s[2]/2); o.color = (*col, 1); return o
T = mathutils.Matrix.Translation
RING_H = 37; FLOOR = RING_H + 2.9
cut = "--cut" in sys.argv
imp("3D_printings/plant_pot_ring.stl", (0.2, 0.35, 0.8))
imp("3D_printings/plant_pot_body.stl", (0.3, 0.8, 0.85), T((0, 0, RING_H)))
imp("cad/stl/base_v2.stl", (0.95, 0.85, 0.2), T((0, 0, FLOOR)))
foot = FLOOR + 4 + 35.0
imp("cad/stl/stem_v2.stl", (0.15, 0.15, 0.15), T((0, 0, foot)))
# bottom servo (gray) in the pocket: body along Y, shaft on axis
boxobj((0, -5.5, FLOOR + 4 + 2.5 + 11.4), (12.2, 22.8, 22.8), (0.55, 0.55, 0.6))
boxobj((0, -5.5, FLOOR + 4 + 18.5 + 1.25), (12.2, 32.5, 2.5), (0.55, 0.55, 0.6))
# top servo in the cup, shaft pointing -Y
shaft_z = foot + 121.9
boxobj((0, -25.5 - 11.4, shaft_z - 5.5 + 0), (12.2, 22.8, 22.8), (0.55, 0.55, 0.6))
# head: print +Z (back) -> +Y, print +Y -> +Z ; back face at y = -59
M = mathutils.Matrix(((1,0,0,0),(0,0,1,-59-10),(0,1,0,shaft_z),(0,0,0,1)))
imp("cad/stl/head_v1.stl", (0.98, 0.75, 0.1), M)
if cut:   # cut everything at x = 0 plane: boolean with a big box
    for o in [o for o in bpy.data.objects if o.type == 'MESH']:
        bpy.ops.mesh.primitive_cube_add(location=(150, 0, 150)); c = bpy.context.active_object; c.scale = (150, 300, 300)
        m = o.modifiers.new("b", "BOOLEAN"); m.operation = "DIFFERENCE"; m.object = c; m.solver = "EXACT"
        bpy.context.view_layer.objects.active = o; bpy.ops.object.modifier_apply(modifier="b")
        bpy.data.objects.remove(c)
cd = bpy.data.cameras.new("c"); cd.type = "ORTHO"; cd.ortho_scale = 330; cd.clip_end = 5000
cam = bpy.data.objects.new("c", cd); sc.collection.objects.link(cam); sc.camera = cam
target = mathutils.Vector((0, -20, 140))
d = mathutils.Vector((1, 0, 0.0) if cut else (1, -1.2, 0.5)).normalized()
cam.location = target + d * 1500
cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
sc.render.filepath = out; bpy.ops.render.render(write_still=True)
