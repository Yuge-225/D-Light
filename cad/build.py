"""Build printable parts with Blender (no other install needed).

    B=/Applications/Blender.app/Contents/MacOS/Blender
    $B -b --factory-startup --python cad/build.py -- tests        # one group
    $B -b --factory-startup --python cad/build.py -- all

Writes cad/stl/<part>.stl and cad/preview/<group>.png
"""

import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "parts"))

import lib  # noqa: E402

GROUPS = {
    "tests": ("tests", ["coupon_plate", "coupon_peg", "servo_pocket_test"]),
    "mockup": ("mockup", ["pot", "stem", "neck", "head", "dowel"]),
}


def build(group):
    module, names = GROUPS[group]
    mod = importlib.import_module(module)
    lib.clear()
    x = 0.0
    built = []
    for n in names:
        o = getattr(mod, n)()
        lib.export_stl([o], HERE / "stl" / f"{n}.stl")
        # lay parts side by side for the preview picture
        xs = [v.co.x for v in o.data.vertices]
        lib.move(o, dx=x - min(xs))
        x += max(xs) - min(xs) + 10
        dims = [round(max(c) - min(c), 1) for c in zip(*[v.co[:] for v in o.data.vertices])]
        import bmesh
        bm = bmesh.new(); bm.from_mesh(o.data)
        bad = sum(1 for e in bm.edges if not e.is_manifold); bm.free()
        print(f"[build] {n}: {dims[0]} x {dims[1]} x {dims[2]} mm, "
              f"{'watertight' if bad == 0 else f'{bad} NON-MANIFOLD EDGES'}")
        built.append(o)
    plate = getattr(mod, "PLATE", None)
    if plate:                                  # every part in one file, laid out on the bed
        for n, o in zip(names, built):
            xs = [v.co.x for v in o.data.vertices]; ys = [v.co.y for v in o.data.vertices]
            lib.move(o, dx=plate[n][0] - (min(xs) + max(xs)) / 2,
                     dy=plate[n][1] - (min(ys) + max(ys)) / 2)
        xs = [v.co.x for o in built for v in o.data.vertices]
        ys = [v.co.y for o in built for v in o.data.vertices]
        print(f"[build] plate footprint: x {min(xs):.0f}..{max(xs):.0f}, y {min(ys):.0f}..{max(ys):.0f} (bed 0..256)")
        lib.export_stl(built, HERE / "stl" / f"{group}_all.stl")
    lib.render_preview(HERE / "preview" / f"{group}.png")
    if hasattr(mod, "place"):                  # also picture the assembled thing
        lib.clear()
        for n in names:
            mod.place(n, getattr(mod, n)())
        lib.render_preview(HERE / "preview" / f"{group}_assembled.png")


args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["all"]
for g in (GROUPS if args == ["all"] else args):
    build(g)
