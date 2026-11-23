"""Tiny solid-modelling helpers on top of Blender's Python API (bpy).

Only used inside Blender: build.py runs this with
    /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python cad/build.py -- <part>
Shapes are placed by their minimum corner (box) or bottom-centre (cylinder),
in millimetres, Z up = print direction.
"""

import math

import bmesh
import bpy


def clear():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for m in list(bpy.data.meshes):
        bpy.data.meshes.remove(m)


def _obj(name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o


def box(x, y, z, dx, dy, dz, name="box"):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x = x + (v.co.x + 0.5) * dx
        v.co.y = y + (v.co.y + 0.5) * dy
        v.co.z = z + (v.co.z + 0.5) * dz
    return _obj(name, bm)


def cyl(cx, cy, z, r, h, seg=64, r2=None, name="cyl"):
    """Cylinder (or cone if r2 given) standing on z, centred at (cx, cy)."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r,
                          radius2=r if r2 is None else r2, depth=h)
    for v in bm.verts:
        v.co.x += cx
        v.co.y += cy
        v.co.z += z + h / 2
    return _obj(name, bm)


def text(s, x, y, z, size=4.0, depth=0.6, name="text"):
    """Raised text, left-bottom at (x, y), sitting on z."""
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = s
    cu.size = size
    cu.extrude = depth / 2
    o = bpy.data.objects.new(name, cu)
    bpy.context.collection.objects.link(o)
    o.location = (x, y, z + depth / 2)
    bpy.context.view_layer.objects.active = o
    o.select_set(True)
    bpy.ops.object.convert(target="MESH")
    o.select_set(False)
    # font outlines can have overlapping points; merge them so booleans stay watertight
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.01)
    bm.to_mesh(o.data)
    bm.free()
    return o


def _boolean(target, tools, op):
    for t in tools:
        m = target.modifiers.new("b", "BOOLEAN")
        m.operation = op
        m.solver = "EXACT"
        m.object = t
        bpy.context.view_layer.objects.active = target
        bpy.ops.object.modifier_apply(modifier=m.name)
        bpy.data.objects.remove(t, do_unlink=True)
    return target


def union(target, *tools):
    return _boolean(target, tools, "UNION")


def diff(target, *tools):
    return _boolean(target, tools, "DIFFERENCE")


def move(o, dx=0, dy=0, dz=0):
    for v in o.data.vertices:
        v.co.x += dx
        v.co.y += dy
        v.co.z += dz
    return o


def rotate_z(o, deg, cx=0.0, cy=0.0):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    for v in o.data.vertices:
        x, y = v.co.x - cx, v.co.y - cy
        v.co.x, v.co.y = cx + c * x - s * y, cy + s * x + c * y
    return o


def export_stl(objs, path):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.ops.wm.stl_export(filepath=str(path), export_selected_objects=True, ascii_format=False)
    bpy.ops.object.select_all(action="DESELECT")


def render_preview(path, size=900):
    """Quick shaded picture of everything in the scene (Workbench engine)."""
    sc = bpy.context.scene
    objs = [o for o in sc.objects if o.type == "MESH"]
    xs = [(o.matrix_world @ v.co).x for o in objs for v in o.data.vertices]
    ys = [(o.matrix_world @ v.co).y for o in objs for v in o.data.vertices]
    zs = [(o.matrix_world @ v.co).z for o in objs for v in o.data.vertices]
    cx, cy, cz = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2
    span = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
    cam_data = bpy.data.cameras.new("cam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = span * 1.35
    cam = bpy.data.objects.new("cam", cam_data)
    sc.collection.objects.link(cam)
    d = span * 2
    cam.location = (cx + d * 0.55, cy - d * 0.75, cz + d * 0.65)
    direction = (cx - cam.location.x, cy - cam.location.y, cz - cam.location.z)
    import mathutils
    cam.rotation_euler = mathutils.Vector(direction).to_track_quat("-Z", "Y").to_euler()
    cam_data.clip_end = d * 10
    sc.camera = cam
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "SINGLE"
    sc.display.shading.single_color = (0.95, 0.7, 0.2)
    sc.display.shading.show_cavity = True
    sc.render.resolution_x = size
    sc.render.resolution_y = int(size * 0.75)
    sc.render.film_transparent = False
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam, do_unlink=True)
