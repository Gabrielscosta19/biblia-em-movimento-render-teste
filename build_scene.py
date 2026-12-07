# Combined waterfall test — build scene in Blender 4.0.2 (official binary, OIDN).
# Combines: real Iceland DEM (Copernicus GLO-30, Skogafoss area) + scanned CC0
# rocks (Poly Haven) + Godot v3.3 waterfall design + Mist-pass fog + AgX grade.
# Run: blender -b --python build_scene.py -- /abs/path/to/cachoeira-teste
# Output: cena_cachoeira.blend (self-contained: images packed).
import bpy, sys, os, math
from mathutils import Vector
import numpy as np

OUT = sys.argv[sys.argv.index("--") + 1]
ASSETS = os.path.join(OUT, "assets")
MODELS = os.path.join(OUT, "models")

bpy.ops.wm.read_factory_settings(use_empty=True)
_world = bpy.data.worlds.new("World")
bpy.context.scene.world = _world

# ---------------------------------------------------------------- helpers
def add_driver(socket, index, expr):
    if index is None:
        d = socket.driver_add("default_value")
    else:
        d = socket.driver_add("default_value", index)
    d.driver.expression = expr
    return d

def link(nt, out_node, out_sock, in_node, in_sock):
    nt.links.new(out_node.outputs[out_sock], in_node.inputs[in_sock])

def map_range(nt, name, from_min, from_max, clamp=True):
    n = nt.nodes.new("ShaderNodeMapRange")
    n.name = name
    n.inputs["From Min"].default_value = from_min
    n.inputs["From Max"].default_value = from_max
    n.clamp = clamp
    return n

def color_ramp(nt, name, stops):
    # stops: list of (pos, (r,g,b,a)) — interpolation Ease.
    # NOTE: a new ValToRGB starts with 2 elements (0=black, 1=white). Reuse the
    # default second element for the LAST stop; never leave it at 1.0/white,
    # or every ramp silently gains a phantom white stop at the far end.
    n = nt.nodes.new("ShaderNodeValToRGB")
    n.name = name
    n.color_ramp.interpolation = "EASE"
    els = n.color_ramp.elements
    els[0].position, els[0].color = stops[0]
    els[1].position, els[1].color = stops[-1]
    for pos, col in stops[1:-1]:
        e = els.new(pos)
        e.color = col
    return n

def pbr_tri(nt, proj, weights, fac1, bbox, tile_m, diff_path, rough_path, nor_path):
    """Triplanar PBR set. proj = (xy, xz, yz) CombineXYZ nodes giving vectors
    (X,Y,0), (X,Z,0), (Y,Z,0) in Generated space; weights = (w_xy, w_xz, w_yz)
    normalized Math outputs (|N|^3); fac1 = w_xz/(1-w_yz) Math output;
    bbox = object size in meters; tile_m = texture tile size in meters.
    Returns dict with 'color'/'rough'/'normal' outputs.
    (The old flat XY projection stretched the texture into vertical streaks
    on the steep DEM walls — the wallpaper look.)"""
    w_xy, w_xz, w_yz = weights
    scales = [(bbox[0] / tile_m, bbox[1] / tile_m, 1.0),
              (bbox[0] / tile_m, bbox[2] / tile_m, 1.0),
              (bbox[1] / tile_m, bbox[2] / tile_m, 1.0)]
    out = {}
    for key, path, cs, is_nor in (("color", diff_path, "sRGB", False),
                                  ("rough", rough_path, "Non-Color", False),
                                  ("normal", nor_path, "Non-Color", True)):
        if not path:
            continue
        branches = []
        for i, vec in enumerate(proj):
            m = nt.nodes.new("ShaderNodeMapping")
            m.inputs["Scale"].default_value = scales[i]
            link(nt, vec, "Vector", m, "Vector")
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = bpy.data.images.load(path)
            t.image.colorspace_settings.name = cs
            link(nt, m, "Vector", t, "Vector")
            if is_nor:
                nm = nt.nodes.new("ShaderNodeNormalMap")
                nm.inputs["Strength"].default_value = 0.6
                link(nt, t, "Color", nm, "Color")
                branches.append(nm.outputs["Normal"])
            else:
                branches.append(t.outputs["Color"])
        m1 = nt.nodes.new("ShaderNodeMixRGB")
        link(nt, fac1, "Value", m1, "Fac")
        nt.links.new(branches[0], m1.inputs["Color1"])
        nt.links.new(branches[1], m1.inputs["Color2"])
        m2 = nt.nodes.new("ShaderNodeMixRGB")
        link(nt, w_yz, "Value", m2, "Fac")
        nt.links.new(m1.outputs["Color"], m2.inputs["Color1"])
        nt.links.new(branches[2], m2.inputs["Color2"])
        out[key] = m2.outputs["Color"]
    return out

def import_model(slug, filename, location, scale, rot_z, name, sink=0.0):
    path = os.path.join(MODELS, slug, filename)
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    bpy.ops.object.empty_add(location=location)
    root = bpy.context.active_object
    root.name = name
    root.scale = (scale, scale, scale)
    root.rotation_euler = (0, 0, rot_z)
    for o in new:
        o.parent = root
    root.location = (location[0], location[1], location[2] - sink)
    return root

# ---------------------------------------------------------------- terrain
# heightmap_cachoeira.png: 360x240 uint16, 0..250 m. X: col 180 = 0 m, 6.9 m/px.
# Y: row 140 = 0 m (fall), 7.725 m/px, north +. Fall floor ~0.3 m, walls 58/83 m.
HM_PATH = os.path.join(ASSETS, "heightmap_cachoeira.png")
hm_img = bpy.data.images.load(HM_PATH)
hm_img.colorspace_settings.name = "Non-Color"  # height data, not color: no sRGB curve
HM_W, HM_H = 360, 240
px = np.array(hm_img.pixels[:])  # flat RGBA floats 0..1
elev = px.reshape((HM_H, HM_W, 4))[:, :, 0] * 250.0
elev = elev[::-1, :].copy()  # Blender .pixels are bottom-up; PNG rows are top-down
print("HEIGHTMAP range: %.1f .. %.1f m" % (elev.min(), elev.max()))
print("HEIGHTMAP check: fall(0,0)=%.1f cam(0,-130)=%.1f north(0,500)=%.1f south(0,-500)=%.1f"
      % (elev[140, 180], elev[157, 180], elev[75, 180], elev[205, 180]))

# --- carve a wide U-valley south of the fall (the DEM is a narrow slot canyon:
# floor ~60 m wide, walls 40-90 m; Skogafoss drops into a wide plain).
# Centerline floor (smoothed along y); half-width grows southward;
# blend elev -> floor with a smoothstep on |x|; river banks rise just
# outside the water. North of the fall lip (y>10) the DEM is untouched.
_cx = np.arange(HM_W)
_cy = np.arange(HM_H)
_xs = (_cx - 180) * 6.9
_ys = (140 - _cy) * 7.725
_center = elev[:, 180].copy()
_k = 5
_kernel = np.ones(2 * _k + 1) / (2 * _k + 1)
_center_s = np.convolve(np.pad(_center, _k, mode="edge"), _kernel, mode="valid")
_X, _Y = np.meshgrid(_xs, _ys)
_s = np.maximum(0.0, 10.0 - _Y)                     # distance south of the lip
_W = 30.0 + 0.5 * _s                                 # valley half-width (m)
_floor = _center_s[:, None] + 0.015 * np.maximum(0.0, np.abs(_X) - 0.6 * _W)
_floor = _floor + 0.9 * np.clip((np.abs(_X) - 14.0) / 12.0, 0.0, 1.0)  # banks
_t = np.clip((np.abs(_X) - _W) / 70.0, 0.0, 1.0)
_t = _t * _t * (3.0 - 2.0 * _t)                      # smoothstep
_south = (_Y < 10.0).astype(float)
_wgt = _south * (1.0 - _t)
elev = elev * (1.0 - _wgt) + _floor * _wgt
print("VALLEY CARVED: half-width %.0f m at y=-100, %.0f m at y=-200"
      % (30.0 + 0.5 * 110.0, 30.0 + 0.5 * 210.0))

def h_at(x, y):
    col = 180.0 + x / 6.9
    row = 140.0 - y / 7.725
    c0 = int(np.clip(np.floor(col), 0, HM_W - 2)); r0 = int(np.clip(np.floor(row), 0, HM_H - 2))
    fx = np.clip(col - c0, 0, 1); fy = np.clip(row - r0, 0, 1)
    return float((elev[r0, c0] * (1 - fx) * (1 - fy) + elev[r0, c0 + 1] * fx * (1 - fy)
                  + elev[r0 + 1, c0] * (1 - fx) * fy + elev[r0 + 1, c0 + 1] * fx * fy))

verts, faces = [], []
for r in range(HM_H):
    for c in range(HM_W):
        verts.append(((c - 180) * 6.9, (140 - r) * 7.725, float(elev[r, c])))
for r in range(HM_H - 1):
    for c in range(HM_W - 1):
        a, b = r * HM_W + c, r * HM_W + c + 1
        d, e = (r + 1) * HM_W + c, (r + 1) * HM_W + c + 1
        faces.append((a, d, e, b))
tmesh = bpy.data.meshes.new("TerrainMesh")
tmesh.from_pydata(verts, [], faces)
tmesh.update()
terrain = bpy.data.objects.new("Terrain", tmesh)
bpy.context.collection.objects.link(terrain)
bpy.context.view_layer.objects.active = terrain
terrain.select_set(True)
bpy.ops.object.shade_smooth()
terrain.select_set(False)
print("TERRAIN: %d verts, %d faces" % (len(verts), len(faces)))

# terrain material: moss on flat/low, rock on steep/high, wet dark near water
# TRIPLANAR projection (see pbr_tri): cliff faces get a proper projection
# instead of the flat XY stretch that made the striated wallpaper.
mat = bpy.data.materials.new("TerrainMossRock")
mat.use_nodes = True
nt = mat.node_tree
bsdf = nt.nodes["Principled BSDF"]
bsdf.inputs["Roughness"].default_value = 0.95
coord = nt.nodes.new("ShaderNodeTexCoord")
csep = nt.nodes.new("ShaderNodeSeparateXYZ")
link(nt, coord, "Generated", csep, "Vector")
def _comb(a, b):
    c = nt.nodes.new("ShaderNodeCombineXYZ")
    link(nt, csep, a, c, 0)
    link(nt, csep, b, c, 1)
    return c
proj_xy = _comb("X", "Y")
proj_xz = _comb("X", "Z")
proj_yz = _comb("Y", "Z")
geom = nt.nodes.new("ShaderNodeNewGeometry")
sep = nt.nodes.new("ShaderNodeSeparateXYZ")
link(nt, geom, "Normal", sep, "Vector")
def _wabs(comp):
    a = nt.nodes.new("ShaderNodeMath"); a.operation = "ABSOLUTE"
    link(nt, sep, comp, a, 0)
    p = nt.nodes.new("ShaderNodeMath"); p.operation = "POWER"; p.inputs[1].default_value = 3.0
    link(nt, a, "Value", p, 0)
    return p
_wx3 = _wabs("X"); _wy3 = _wabs("Y"); _wz3 = _wabs("Z")
_wsum1 = nt.nodes.new("ShaderNodeMath"); _wsum1.operation = "ADD"
link(nt, _wx3, "Value", _wsum1, 0)
link(nt, _wy3, "Value", _wsum1, 1)
_wsum = nt.nodes.new("ShaderNodeMath"); _wsum.operation = "ADD"
link(nt, _wsum1, "Value", _wsum, 0)
link(nt, _wz3, "Value", _wsum, 1)
def _wnorm(w):
    d = nt.nodes.new("ShaderNodeMath"); d.operation = "DIVIDE"
    link(nt, w, "Value", d, 0)
    link(nt, _wsum, "Value", d, 1)
    return d
w_xy = _wnorm(_wz3)   # XY projection weight = |Nz|^3 (flat ground)
w_xz = _wnorm(_wy3)   # XZ projection weight = |Ny|^3 (north/south faces)
w_yz = _wnorm(_wx3)   # YZ projection weight = |Nx|^3 (east/west faces)
_sub1 = nt.nodes.new("ShaderNodeMath"); _sub1.operation = "SUBTRACT"; _sub1.inputs[0].default_value = 1.0
link(nt, w_yz, "Value", _sub1, 1)
fac1 = nt.nodes.new("ShaderNodeMath"); fac1.operation = "DIVIDE"
link(nt, w_xz, "Value", fac1, 0)
link(nt, _sub1, "Value", fac1, 1)
_bbox = tuple(terrain.dimensions)
moss = pbr_tri(nt, (proj_xy, proj_xz, proj_yz), (w_xy, w_xz, w_yz), fac1, _bbox, 20.0,
               os.path.join(ASSETS, "mossy_rock_diff_1k.jpg"),
               os.path.join(ASSETS, "mossy_rock_rough_1k.jpg"),
               os.path.join(ASSETS, "mossy_rock_nor_gl_1k.jpg"))
rock = pbr_tri(nt, (proj_xy, proj_xz, proj_yz), (w_xy, w_xz, w_yz), fac1, _bbox, 25.0,
               os.path.join(ASSETS, "rocky_terrain_diff_2k.jpg"),
               os.path.join(ASSETS, "rocky_terrain_rough_2k.jpg"),
               os.path.join(ASSETS, "rocky_terrain_nor_gl_2k.jpg"))
slope_ramp = color_ramp(nt, "SlopeRamp", [(0.45, (0, 0, 0, 1)), (0.85, (1, 1, 1, 1))])
link(nt, sep, "Z", slope_ramp, "Fac")
pos_sep = nt.nodes.new("ShaderNodeSeparateXYZ")
link(nt, geom, "Position", pos_sep, "Vector")
h_ramp = color_ramp(nt, "HeightRamp", [(0.0, (1, 1, 1, 1)), (45.0, (0, 0, 0, 1))])
link(nt, pos_sep, "Z", h_ramp, "Fac")
mixf = nt.nodes.new("ShaderNodeMath"); mixf.operation = "MULTIPLY"
link(nt, slope_ramp, "Color", mixf, 0)
link(nt, h_ramp, "Color", mixf, 1)
# patchiness
patch = nt.nodes.new("ShaderNodeTexNoise")
patch.inputs["Scale"].default_value = 0.06
patch.inputs["Detail"].default_value = 3.0
patch.inputs["Roughness"].default_value = 0.8
pramp = color_ramp(nt, "PatchRamp", [(0.35, (0, 0, 0, 1)), (0.65, (1, 1, 1, 1))])
link(nt, patch, "Fac", pramp, "Fac")
mixf2 = nt.nodes.new("ShaderNodeMath"); mixf2.operation = "MULTIPLY"
link(nt, mixf, "Value", mixf2, 0)
link(nt, pramp, "Color", mixf2, 1)
mix_col = nt.nodes.new("ShaderNodeMixRGB")
mix_col.blend_type = "MIX"
link(nt, mixf2, "Value", mix_col, "Fac")
nt.links.new(rock["color"], mix_col.inputs["Color1"])
nt.links.new(moss["color"], mix_col.inputs["Color2"])
mix_rough = nt.nodes.new("ShaderNodeMixRGB")
link(nt, mixf2, "Value", mix_rough, "Fac")
nt.links.new(rock["rough"], mix_rough.inputs["Color1"])
nt.links.new(moss["rough"], mix_rough.inputs["Color2"])
mix_nor = nt.nodes.new("ShaderNodeMixRGB")
link(nt, mixf2, "Value", mix_nor, "Fac")
nt.links.new(rock["normal"], mix_nor.inputs["Color1"])
nt.links.new(moss["normal"], mix_nor.inputs["Color2"])
# wet darkening near water level (Z < 3 m)
wet_ramp = color_ramp(nt, "WetRamp", [(0.5, (1, 1, 1, 1)), (3.0, (0, 0, 0, 1))])
link(nt, pos_sep, "Z", wet_ramp, "Fac")
wet_mix = nt.nodes.new("ShaderNodeMixRGB")
link(nt, wet_ramp, "Color", wet_mix, "Fac")
link(nt, mix_col, "Color", wet_mix, "Color1")
wet_col = nt.nodes.new("ShaderNodeRGB")
wet_col.outputs["Color"].default_value = (0.03, 0.04, 0.04, 1.0)
link(nt, wet_col, "Color", wet_mix, "Color2")
# cool + desaturate the rust-red rock toward dark volcanic grey, break up tiling
hsv = nt.nodes.new("ShaderNodeHueSaturation")
hsv.inputs["Saturation"].default_value = 0.4
hsv.inputs["Value"].default_value = 0.85
link(nt, wet_mix, "Color", hsv, "Color")
tint = nt.nodes.new("ShaderNodeMixRGB"); tint.blend_type = "MULTIPLY"
tint.inputs[2].default_value = (0.62, 0.65, 0.70, 1.0)
link(nt, hsv, "Color", tint, "Color1")
# large + medium scale breakup in WORLD space (object coords, meters) —
# a noise can never repeat like a tiled texture, whatever the projection.
ocoord = nt.nodes.new("ShaderNodeTexCoord")
n1 = nt.nodes.new("ShaderNodeTexNoise")
n1.inputs["Scale"].default_value = 0.02   # ~50 m features
n1.inputs["Detail"].default_value = 3.0
link(nt, ocoord, "Object", n1, "Vector")
r1 = color_ramp(nt, "BreakRamp1", [(0.0, (0.65, 0.65, 0.65, 1)), (1.0, (1.35, 1.35, 1.35, 1))])
link(nt, n1, "Fac", r1, "Fac")
n2 = nt.nodes.new("ShaderNodeTexNoise")
n2.inputs["Scale"].default_value = 0.12   # ~8 m features
n2.inputs["Detail"].default_value = 3.0
link(nt, ocoord, "Object", n2, "Vector")
r2 = color_ramp(nt, "BreakRamp2", [(0.0, (0.88, 0.88, 0.88, 1)), (1.0, (1.12, 1.12, 1.12, 1))])
link(nt, n2, "Fac", r2, "Fac")
bmul = nt.nodes.new("ShaderNodeMixRGB"); bmul.blend_type = "MULTIPLY"
link(nt, tint, "Color", bmul, "Color1")
link(nt, r1, "Color", bmul, "Color2")
bmul2 = nt.nodes.new("ShaderNodeMixRGB"); bmul2.blend_type = "MULTIPLY"
link(nt, bmul, "Color", bmul2, "Color1")
link(nt, r2, "Color", bmul2, "Color2")
link(nt, bmul2, "Color", bsdf, "Base Color")
link(nt, mix_rough, "Color", bsdf, "Roughness")
link(nt, mix_nor, "Color", bsdf, "Normal")
terrain.data.materials.append(mat)
print("TERRAIN MATERIAL OK")

# ---------------------------------------------------------------- world HDRI
world = bpy.data.worlds["World"]
world.use_nodes = True
wnt = world.node_tree
wbg = wnt.nodes["Background"]
wenv = wnt.nodes.new("ShaderNodeTexEnvironment")
wenv.image = bpy.data.images.load(os.path.join(ASSETS, "overcast_soil_2k.hdr"))
wbg.inputs["Strength"].default_value = 2.5
link(wnt, wenv, "Color", wbg, "Color")
# sun: soft overcast fill from the open south valley
sun_data = bpy.data.lights.new("SunFill", "SUN")
sun_data.energy = 1.5
sun_data.color = (1.0, 0.95, 0.85)
sun = bpy.data.objects.new("SunFill", sun_data)
bpy.context.collection.objects.link(sun)
sun.rotation_euler = (math.radians(55), 0, math.radians(15))
world.mist_settings.start = 40.0
world.mist_settings.depth = 220.0
world.mist_settings.falloff = "QUADRATIC"

# ---------------------------------------------------------------- scanned rocks
# Cliff walls flanking the fall (heights sampled from the DEM heightmap).
import_model("mountainside", "mountainside_dec.glb", (-30, 20, h_at(-30, 20)), 4.0, 0.4, "CliffWest", sink=3.0)
import_model("namaqualand_cliff_01", "namaqualand_cliff_01_dec.glb", (28, 16, h_at(28, 16)), 3.0, -0.7, "CliffEast", sink=3.0)
import_model("rock_face_01", "rock_face_01_2k.gltf", (-15, 11, h_at(-15, 11)), 2.5, 0.9, "StrataWest", sink=1.5)
import_model("rock_face_01", "rock_face_01_2k.gltf", (15, 11, h_at(15, 11)), 2.5, 2.4, "StrataEast", sink=1.5)
import_model("rock_face_01", "rock_face_01_2k.gltf", (-34, 2, h_at(-34, 2)), 2.0, 1.8, "StrataWestLow", sink=1.0)
# Foreground / riverbank boulders
import_model("boulder_01", "boulder_01_dec.glb", (-18, -25, h_at(-18, -25)), 2.0, 0.5, "BoulderL", sink=0.4)
import_model("rock_07", "rock_07_2k.gltf", (20, -30, h_at(20, -30)), 12.0, -0.9, "BoulderR", sink=0.3)
import_model("rock_moss_set_01", "rock_moss_set_01_2k.gltf", (-9, -45, h_at(-9, -45)), 2.5, 0.3, "MossRocks", sink=0.3)
import_model("rock_09", "rock_09_2k.gltf", (13, -55, h_at(13, -55)), 20.0, 1.2, "BoulderMid", sink=0.3)
import_model("rock_09", "rock_09_2k.gltf", (-26, -60, h_at(-26, -60)), 16.0, 2.0, "BoulderL2", sink=0.3)
import_model("rock_07", "rock_07_2k.gltf", (30, -70, h_at(30, -70)), 10.0, 0.2, "BoulderR2", sink=0.3)
print("ROCKS IMPORTED:", [o.name for o in bpy.data.objects if o.type == "EMPTY" and "Cliff" in o.name or "Boulder" in o.name or "Strata" in o.name or "MossRocks" in o.name])

# ---------------------------------------------------------------- waterfall
# Curved plane, 22 m wide (X), 45 m tall (Z 1..46), base Y=4, top leans back to Y=8,
# forward bow -1.5 m at mid-height. UV: u across 0..1, v 0 top (lip) .. 1 base.
NX, NY = 25, 41
FALL_W, FALL_Z0, FALL_Z1, FALL_Y0, FALL_Y1 = 30.0, 1.0, 46.0, 4.0, 8.0
fverts, ffaces, fuvs = [], [], []
for iy in range(NY):
    v = iy / (NY - 1)
    z = FALL_Z1 - v * (FALL_Z1 - FALL_Z0)
    y = FALL_Y0 + v * (FALL_Y1 - FALL_Y0) - 1.5 * math.sin(math.pi * v)
    for ix in range(NX):
        u = ix / (NX - 1)
        x = -FALL_W / 2 + u * FALL_W
        fverts.append((x, y, z))
        fuvs.append((u, v))
for iy in range(NY - 1):
    for ix in range(NX - 1):
        a, b = iy * NX + ix, iy * NX + ix + 1
        d, e = (iy + 1) * NX + ix, (iy + 1) * NX + ix + 1
        ffaces.append((a, d, e, b))
fmesh = bpy.data.meshes.new("FallMesh")
fmesh.from_pydata(fverts, [], ffaces)
fmesh.update()
uvl = fmesh.uv_layers.new(name="UVMap")
for li, loop in enumerate(fmesh.loops):
    uvl.data[li].uv = fuvs[loop.vertex_index]
fall = bpy.data.objects.new("Waterfall", fmesh)
bpy.context.collection.objects.link(fall)

# --- waterfall shader (Cycles port of Godot v3.3 waterfall.gdshader) ---
fmat = bpy.data.materials.new("WaterfallMat")
fmat.use_nodes = True
fmat.blend_method = "BLEND"
fnt = fmat.node_tree
fbsdf = fnt.nodes["Principled BSDF"]
fbsdf.inputs["Roughness"].default_value = 0.25
fbsdf.inputs["Specular IOR Level"].default_value = 0.5
ftrans = fnt.nodes.new("ShaderNodeBsdfTransparent")
fmix = fnt.nodes.new("ShaderNodeMixShader")
fout = fnt.nodes["Material Output"]
link(fnt, ftrans, "BSDF", fmix, 1)
link(fnt, fbsdf, "BSDF", fmix, 2)
link(fnt, fmix, "Shader", fout, "Surface")
uv = fnt.nodes.new("ShaderNodeTexCoord")
sep = fnt.nodes.new("ShaderNodeSeparateXYZ")
link(fnt, uv, "UV", sep, "Vector")

def fall_noise(name, scale_xyz, driver_y=None):
    m = fnt.nodes.new("ShaderNodeMapping")
    m.inputs["Scale"].default_value = scale_xyz
    link(fnt, uv, "UV", m, "Vector")
    if driver_y is not None:
        add_driver(m.inputs["Location"], 1, driver_y)
    n = fnt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 1.0
    n.inputs["Detail"].default_value = 3.0
    n.inputs["Roughness"].default_value = 0.7
    link(fnt, m, "Vector", n, "Vector")
    return n

def math2(nt, op, a_out, b_val, name=""):
    m = nt.nodes.new("ShaderNodeMath")
    m.operation = op
    m.name = name
    link(nt, a_out[0], a_out[1], m, 0)
    m.inputs[1].default_value = b_val
    return m

def math_nodes(nt, op, a_out, b_out, name=""):
    m = nt.nodes.new("ShaderNodeMath")
    m.operation = op
    m.name = name
    link(nt, a_out[0], a_out[1], m, 0)
    link(nt, b_out[0], b_out[1], m, 1)
    return m

chan = fall_noise("chan", (8.0, 3.0, 1.0))
chan2 = fall_noise("chan2", (16.0, 3.0, 1.0))
s1 = fall_noise("s1", (24.0, 2.0, 1.0), driver_y="frame*0.0367")
s2 = fall_noise("s2", (47.0, 4.5, 1.0), driver_y="frame*0.026")
# flow = chan*0.5 + chan2*0.2 + s1*0.3 + s2*0.18
t1 = math2(fnt, "MULTIPLY", (chan, "Fac"), 0.5, "c1")
t2 = math2(fnt, "MULTIPLY", (chan2, "Fac"), 0.2, "c2")
t3 = math2(fnt, "MULTIPLY", (s1, "Fac"), 0.3, "c3")
t4 = math2(fnt, "MULTIPLY", (s2, "Fac"), 0.18, "c4")
flow = math_nodes(fnt, "ADD", (t1, "Value"), (t2, "Value"), "f12")
flow = math_nodes(fnt, "ADD", (flow, "Value"), (t3, "Value"), "f123")
flow = math_nodes(fnt, "ADD", (flow, "Value"), (t4, "Value"), "flow")
stream = color_ramp(fnt, "StreamRamp", [(0.38, (0, 0, 0, 1)), (0.62, (1, 1, 1, 1))])
link(fnt, flow, "Value", stream, "Fac")

def gauss_band(v_out, center, width, name):
    sub = fnt.nodes.new("ShaderNodeMath"); sub.operation = "SUBTRACT"
    sub.inputs[1].default_value = center
    link(fnt, v_out[0], v_out[1], sub, 0)
    mul = fnt.nodes.new("ShaderNodeMath"); mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = width
    link(fnt, sub, "Value", mul, 0)
    pw = fnt.nodes.new("ShaderNodeMath"); pw.operation = "POWER"
    pw.inputs[1].default_value = 2.0
    link(fnt, mul, "Value", pw, 0)
    neg = fnt.nodes.new("ShaderNodeMath"); neg.operation = "MULTIPLY"
    neg.inputs[1].default_value = -1.0
    link(fnt, pw, "Value", neg, 0)
    ex = fnt.nodes.new("ShaderNodeMath"); ex.operation = "EXPONENT"
    link(fnt, neg, "Value", ex, 0)
    return ex

b1 = gauss_band((sep, "Y"), 0.36, 15.0, "b1")
b2 = gauss_band((sep, "Y"), 0.66, 15.0, "b2")
brk = math_nodes(fnt, "ADD", (b1, "Value"), (b2, "Value"), "brk")
foam_amt = math_nodes(fnt, "ADD",
                      (math2(fnt, "MULTIPLY", (stream, "Color"), 0.8, "s08"), "Value"),
                      (math2(fnt, "MULTIPLY", (brk, "Value"), 0.75, "b075"), "Value"), "foam_amt")
foam_clamp = fnt.nodes.new("ShaderNodeClamp")
link(fnt, foam_amt, "Value", foam_clamp, "Value")
# large-scale foam modulation (broad bright/dark bands across the fall)
big = fall_noise("big", (2.5, 1.0, 1.0))
c07 = fnt.nodes.new("ShaderNodeValue"); c07.outputs["Value"].default_value = 0.7
bigmod = math_nodes(fnt, "ADD",
                    (math2(fnt, "MULTIPLY", (big, "Fac"), 0.6, "bg06"), "Value"),
                    (c07, "Value"), "bgmod")
foam_mod = math_nodes(fnt, "MULTIPLY", (foam_clamp, "Result"), (bigmod, "Value"), "foammod")
# lip foam: (1 - smoothstep(0, 0.09, v)) * (0.55 + 0.45*lip_n)
lip_ramp = color_ramp(fnt, "LipRamp", [(0.0, (1, 1, 1, 1)), (0.09, (0, 0, 0, 1))])
link(fnt, sep, "Y", lip_ramp, "Fac")
lip_n = fall_noise("lip_n", (30.0, 9.0, 1.0), driver_y="frame*0.0196")
c055 = fnt.nodes.new("ShaderNodeValue"); c055.name = "Const055"; c055.outputs["Value"].default_value = 0.55
lip_inner = math_nodes(fnt, "ADD",
                       (math2(fnt, "MULTIPLY", (lip_n, "Fac"), 0.45, "ln45"), "Value"),
                       (c055, "Value"), "lnbase")
lip_amt = math_nodes(fnt, "MULTIPLY", (lip_ramp, "Color"), (lip_inner, "Value"), "lip")
# base turbulence: smoothstep(0.84, 0.97, v) * (0.45 + 0.35*base_n)
base_ramp = color_ramp(fnt, "BaseRamp", [(0.84, (0, 0, 0, 1)), (0.97, (1, 1, 1, 1))])
link(fnt, sep, "Y", base_ramp, "Fac")
base_n = fall_noise("base_n", (34.0, 7.0, 1.0), driver_y="frame*0.0325")
c045 = fnt.nodes.new("ShaderNodeValue"); c045.name = "Const045"; c045.outputs["Value"].default_value = 0.45
base_inner = math_nodes(fnt, "ADD",
                        (math2(fnt, "MULTIPLY", (base_n, "Fac"), 0.35, "bn35"), "Value"),
                        (c045, "Value"), "bnbase")
base_amt = math_nodes(fnt, "MULTIPLY", (base_ramp, "Color"), (base_inner, "Value"), "base")
# colors: dark -> mid by flow*0.95, then foam by foam_amt, lip, base
flow95 = math2(fnt, "MULTIPLY", (flow, "Value"), 0.95, "f95")
flow_clamp = fnt.nodes.new("ShaderNodeClamp")
link(fnt, flow95, "Value", flow_clamp, "Value")
c_dark = fnt.nodes.new("ShaderNodeRGB"); c_dark.outputs["Color"].default_value = (0.10, 0.13, 0.17, 1.0)
c_mid = fnt.nodes.new("ShaderNodeRGB"); c_mid.outputs["Color"].default_value = (0.52, 0.56, 0.60, 1.0)
c_foam = fnt.nodes.new("ShaderNodeRGB"); c_foam.outputs["Color"].default_value = (0.97, 0.98, 1.0, 1.0)
mix1 = fnt.nodes.new("ShaderNodeMixRGB")
link(fnt, flow_clamp, "Result", mix1, "Fac")
link(fnt, c_dark, "Color", mix1, "Color1")
link(fnt, c_mid, "Color", mix1, "Color2")
mix2 = fnt.nodes.new("ShaderNodeMixRGB")
link(fnt, foam_mod, "Value", mix2, "Fac")
link(fnt, mix1, "Color", mix2, "Color1")
link(fnt, c_foam, "Color", mix2, "Color2")
lip85 = math2(fnt, "MULTIPLY", (lip_amt, "Value"), 0.85, "lip85")
mix3 = fnt.nodes.new("ShaderNodeMixRGB")
link(fnt, lip85, "Value", mix3, "Fac")
link(fnt, mix2, "Color", mix3, "Color1")
link(fnt, c_foam, "Color", mix3, "Color2")
base90 = math2(fnt, "MULTIPLY", (base_amt, "Value"), 0.9, "base90")
mix4 = fnt.nodes.new("ShaderNodeMixRGB")
link(fnt, base90, "Value", mix4, "Fac")
link(fnt, mix3, "Color", mix4, "Color1")
link(fnt, c_foam, "Color", mix4, "Color2")
link(fnt, mix4, "Color", fbsdf, "Base Color")
# slight emission on the foam so the fall reads bright under overcast light
em_amt = math_nodes(fnt, "ADD",
                    (math2(fnt, "MULTIPLY", (foam_clamp, "Result"), 0.15, "e1"), "Value"),
                    (math2(fnt, "MULTIPLY", (lip_amt, "Value"), 0.15, "e2"), "Value"), "em_amt")
em_col = fnt.nodes.new("ShaderNodeMixRGB")
link(fnt, em_amt, "Value", em_col, "Fac")
em_black = fnt.nodes.new("ShaderNodeRGB"); em_black.outputs["Color"].default_value = (0, 0, 0, 1.0)
link(fnt, em_black, "Color", em_col, "Color1")
link(fnt, c_foam, "Color", em_col, "Color2")
link(fnt, em_col, "Color", fbsdf, "Emission Color")
fbsdf.inputs["Emission Strength"].default_value = 1.0
# alpha: irregular edges + thin spots
edge_n = fall_noise("edge_n", (8.0, 1.0, 1.0))
half_w = fnt.nodes.new("ShaderNodeMapRange")
half_w.inputs["From Min"].default_value = 0.0
half_w.inputs["From Max"].default_value = 1.0
half_w.inputs["To Min"].default_value = 0.40
half_w.inputs["To Max"].default_value = 0.50
link(fnt, sep, "Y", half_w, "Value")
abs_u = fnt.nodes.new("ShaderNodeMath"); abs_u.operation = "ABSOLUTE"
sub_u = fnt.nodes.new("ShaderNodeMath"); sub_u.operation = "SUBTRACT"
sub_u.inputs[0].default_value = 0.5
link(fnt, sep, "X", sub_u, 1)
link(fnt, sub_u, "Value", abs_u, 0)
# edge = 1 - smoothstep(half_w-0.04, half_w+0.02+edge_n*0.07, |u-0.5|)
# approximate with a ColorRamp driven by (|u-0.5| - half_w): rebuild below with math
edge_diff = math_nodes(fnt, "SUBTRACT", (abs_u, "Value"), (half_w, "Result"), "edge_diff")
edge_in = math_nodes(fnt, "ADD", (edge_diff, "Value"),
                     (math2(fnt, "MULTIPLY", (edge_n, "Fac"), 0.07, "en07"), "Value"), "edge_in")
edge_ramp2 = color_ramp(fnt, "EdgeRamp2", [(-0.04, (1, 1, 1, 1)), (0.02, (0, 0, 0, 1))])
link(fnt, edge_in, "Value", edge_ramp2, "Fac")
edge_y1 = color_ramp(fnt, "EdgeY1", [(0.0, (0, 0, 0, 1)), (0.05, (1, 1, 1, 1))])
link(fnt, sep, "Y", edge_y1, "Fac")
edge_y2 = color_ramp(fnt, "EdgeY2", [(0.93, (1, 1, 1, 1)), (1.0, (0.55, 0.55, 0.55, 1))])
link(fnt, sep, "Y", edge_y2, "Fac")
edge_y = math_nodes(fnt, "MULTIPLY", (edge_y1, "Color"), (edge_y2, "Color"), "edge_y")
c035 = fnt.nodes.new("ShaderNodeValue"); c035.name = "Const035"; c035.outputs["Value"].default_value = 0.35
thin = math_nodes(fnt, "ADD",
                   (math2(fnt, "MULTIPLY", (flow_clamp, "Result"), 0.65, "th65"), "Value"),
                   (c035, "Value"), "thin")
alpha = math_nodes(fnt, "MULTIPLY", (edge_ramp2, "Color"), (edge_y, "Value"), "a1")
alpha = math_nodes(fnt, "MULTIPLY", (alpha, "Value"), (thin, "Value"), "a2")
alpha = math2(fnt, "MULTIPLY", (alpha, "Value"), 0.95, "a3")
link(fnt, alpha, "Value", fmix, "Fac")
fall.data.materials.append(fmat)
print("WATERFALL OK")

# base boulder: grounded in the foam at the foot of the fall.
# (The old mid-fall ledge rocks read as dark blobs floating ON the white sheet.)
import_model("boulder_01", "boulder_01_dec.glb", (8.0, 7.0, 1.2), 2.2, 1.0, "BaseBoulder", sink=0.9)

# ---------------------------------------------------------------- lake + foam ring
# (no lake plane: the river below starts at the fall base, so the water is
# one continuous body with no rectangular edge at the foot of the fall)

# foam ring: 34 m disc at the impact point (Godot foam_ring.gdshader port)
bpy.ops.mesh.primitive_plane_add(size=36, location=(0, 3, 1.08))
ring = bpy.context.active_object
ring.name = "FoamRing"
rmat = bpy.data.materials.new("FoamRingMat")
rmat.use_nodes = True
rmat.blend_method = "BLEND"
rnt = rmat.node_tree
rbsdf = rnt.nodes["Principled BSDF"]
rbsdf.inputs["Base Color"].default_value = (0.85, 0.87, 0.90, 1.0)
rbsdf.inputs["Roughness"].default_value = 0.5
rtrans = rnt.nodes.new("ShaderNodeBsdfTransparent")
rmix = rnt.nodes.new("ShaderNodeMixShader")
rout = rnt.nodes["Material Output"]
link(rnt, rtrans, "BSDF", rmix, 1)
link(rnt, rbsdf, "BSDF", rmix, 2)
link(rnt, rmix, "Shader", rout, "Surface")
ruv = rnt.nodes.new("ShaderNodeTexCoord")
rsep = rnt.nodes.new("ShaderNodeSeparateXYZ")
link(rnt, ruv, "UV", rsep, "Vector")
# p = UV*2-1, r = length(p)
rp = rnt.nodes.new("ShaderNodeVectorMath"); rp.operation = "SCALE"
rp.inputs["Scale"].default_value = 2.0
link(rnt, ruv, "UV", rp, 0)
rp2 = rnt.nodes.new("ShaderNodeVectorMath"); rp2.operation = "SUBTRACT"
rp2.inputs[1].default_value = (1.0, 1.0, 1.0)
link(rnt, rp, "Vector", rp2, 0)
rl = rnt.nodes.new("ShaderNodeVectorMath"); rl.operation = "LENGTH"
link(rnt, rp2, "Vector", rl, 0)
# time value (seconds) driven by frame
tsec = rnt.nodes.new("ShaderNodeValue"); tsec.name = "Tsec"
add_driver(tsec.outputs["Value"], None, "frame/30.0")
# turbulent center noise: n = noise(p*5 + drift)*0.6 + noise(p*11 + drift)*0.4
def ring_noise(name, scale, dx_expr, dy_expr):
    m = rnt.nodes.new("ShaderNodeMapping")
    m.inputs["Scale"].default_value = scale
    link(rnt, rp2, "Vector", m, "Vector")
    if dx_expr:
        add_driver(m.inputs["Location"], 0, dx_expr)
    if dy_expr:
        add_driver(m.inputs["Location"], 1, dy_expr)
    n = rnt.nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 1.0
    n.inputs["Detail"].default_value = 3.0
    link(rnt, m, "Vector", n, "Vector")
    return n
rn1 = ring_noise("rn1", (5.0, 5.0, 1.0), "frame*0.004", "-frame*0.003")
rn2 = ring_noise("rn2", (11.0, 11.0, 1.0), "-frame*0.0067", "frame*0.0047")
foam = math_nodes(rnt, "ADD",
                  (math2(rnt, "MULTIPLY", (rn1, "Fac"), 0.6, "rn1w"), "Value"),
                  (math2(rnt, "MULTIPLY", (rn2, "Fac"), 0.4, "rn2w"), "Value"), "foam_n")
foam_c = color_ramp(rnt, "FoamCenter", [(0.08, (1, 1, 1, 1)), (0.45, (0, 0, 0, 1))])
link(rnt, rl, "Value", foam_c, "Fac")
c070 = rnt.nodes.new("ShaderNodeValue"); c070.name = "Const070"; c070.outputs["Value"].default_value = 0.25
fw_inner = math_nodes(rnt, "ADD",
                      (math2(rnt, "MULTIPLY", (foam, "Value"), 0.50, "fw30"), "Value"),
                      (c070, "Value"), "fwbase")
foam_v = math_nodes(rnt, "MULTIPLY", (foam_c, "Color"), (fw_inner, "Value"), "foam_v")
# rings: 0.5+0.5*sin(r*20.9 - t*2.0)
ring_ph = math_nodes(rnt, "SUBTRACT",
                     (math2(rnt, "MULTIPLY", (rl, "Value"), 20.9, "r209"), "Value"),
                     (math2(rnt, "MULTIPLY", (tsec, "Value"), 2.0, "t20"), "Value"), "ring_ph")
ring_sin = rnt.nodes.new("ShaderNodeMath"); ring_sin.operation = "SINE"
link(rnt, ring_ph, "Value", ring_sin, 0)
c05 = rnt.nodes.new("ShaderNodeValue"); c05.name = "Const05"; c05.outputs["Value"].default_value = 0.5
rings = math_nodes(rnt, "ADD",
                   (math2(rnt, "MULTIPLY", (ring_sin, "Value"), 0.5, "rs05"), "Value"),
                   (c05, "Value"), "rings")
rip_in = color_ramp(rnt, "RipIn", [(0.10, (0, 0, 0, 1)), (0.30, (1, 1, 1, 1))])
link(rnt, rl, "Value", rip_in, "Fac")
rip_out = color_ramp(rnt, "RipOut", [(0.55, (1, 1, 1, 1)), (0.95, (0, 0, 0, 1))])
link(rnt, rl, "Value", rip_out, "Fac")
rip = math_nodes(rnt, "MULTIPLY", (rings, "Value"), (rip_in, "Color"), "rip1")
rip = math_nodes(rnt, "MULTIPLY", (rip, "Value"), (rip_out, "Color"), "rip")
alpha_r = math_nodes(rnt, "ADD",
                     (math2(rnt, "MULTIPLY", (foam_v, "Value"), 0.7, "fv95"), "Value"),
                     (math2(rnt, "MULTIPLY", (rip, "Value"), 0.45, "rp45"), "Value"), "alpha_r")
alpha_r2 = math2(rnt, "MULTIPLY", (alpha_r, "Value"), 0.6, "a06")
alpha_rc = rnt.nodes.new("ShaderNodeClamp")
link(rnt, alpha_r2, "Value", alpha_rc, "Value")
link(rnt, alpha_rc, "Result", rmix, "Fac")
ring.data.materials.append(rmat)
ring.hide_render = True  # the disc reads as a solid slab (white or dark) at this range;
# the base mist + fall base turbulence + river base foam carry the impact instead
print("FOAM RING OK")

# ---------------------------------------------------------------- river
# grid plane following the terrain +0.35 m, 24 m wide, Y +8 (fall base) .. -260.
# One continuous water body from the fall to past the camera: no rectangular
# lake plane, no hard edges at the base; the river flows toward the camera.
RNX, RNY = 9, 35
rverts, rfaces, ruvs = [], [], []
for iy in range(RNY):
    y = 8.0 - iy / (RNY - 1) * 268.0
    for ix in range(RNX):
        x = -12.0 + ix / (RNX - 1) * 24.0
        z = max(h_at(x, y), 0.2) + 0.35
        rverts.append((x, y, z))
        ruvs.append((ix / (RNX - 1), iy / (RNY - 1)))
for iy in range(RNY - 1):
    for ix in range(RNX - 1):
        a, b = iy * RNX + ix, iy * RNX + ix + 1
        d, e = (iy + 1) * RNX + ix, (iy + 1) * RNX + ix + 1
        rfaces.append((a, d, e, b))
rmesh = bpy.data.meshes.new("RiverMesh")
rmesh.from_pydata(rverts, [], rfaces)
rmesh.update()
ruvl = rmesh.uv_layers.new(name="UVMap")
for li, loop in enumerate(rmesh.loops):
    ruvl.data[li].uv = ruvs[loop.vertex_index]
river = bpy.data.objects.new("River", rmesh)
bpy.context.collection.objects.link(river)
rmat2 = bpy.data.materials.new("RiverMat")
rmat2.use_nodes = True
rnt2 = rmat2.node_tree
rbsdf2 = rnt2.nodes["Principled BSDF"]
rbsdf2.inputs["Base Color"].default_value = (0.03, 0.05, 0.045, 1.0)
rbsdf2.inputs["Roughness"].default_value = 0.30
rbsdf2.inputs["Specular IOR Level"].default_value = 0.4
ruv2 = rnt2.nodes.new("ShaderNodeTexCoord")
# animated bump: noise stretched along the river, scrolling downstream
rbump_map = rnt2.nodes.new("ShaderNodeMapping")
rbump_map.inputs["Scale"].default_value = (3.0, 20.0, 1.0)
link(rnt2, ruv2, "UV", rbump_map, "Vector")
add_driver(rbump_map.inputs["Location"], 1, "frame*0.01")
rbump_n = rnt2.nodes.new("ShaderNodeTexNoise")
rbump_n.inputs["Scale"].default_value = 1.0
rbump_n.inputs["Detail"].default_value = 3.0
link(rnt2, rbump_map, "Vector", rbump_n, "Vector")
rbump = rnt2.nodes.new("ShaderNodeBump")
rbump.inputs["Strength"].default_value = 0.35
rbump.inputs["Distance"].default_value = 0.4
link(rnt2, rbump_n, "Fac", rbump, "Height")
link(rnt2, rbump, "Normal", rbsdf2, "Normal")
# moving foam streaks: stretched noise, thresholded
rstreak_map = rnt2.nodes.new("ShaderNodeMapping")
rstreak_map.inputs["Scale"].default_value = (8.0, 1.5, 1.0)
link(rnt2, ruv2, "UV", rstreak_map, "Vector")
add_driver(rstreak_map.inputs["Location"], 1, "frame*0.015")
rstreak_n = rnt2.nodes.new("ShaderNodeTexNoise")
rstreak_n.inputs["Scale"].default_value = 1.0
rstreak_n.inputs["Detail"].default_value = 2.0
link(rnt2, rstreak_map, "Vector", rstreak_n, "Vector")
rstreak_r = color_ramp(rnt2, "StreakRamp", [(0.70, (0, 0, 0, 1)), (0.85, (1, 1, 1, 1))])
link(rnt2, rstreak_n, "Fac", rstreak_r, "Fac")
rstreak_m = math2(rnt2, "MULTIPLY", (rstreak_r, "Color"), 0.18, "st18")
rmix2 = rnt2.nodes.new("ShaderNodeMixRGB")
link(rnt2, rstreak_m, "Value", rmix2, "Fac")
c_river = rnt2.nodes.new("ShaderNodeRGB"); c_river.outputs["Color"].default_value = (0.03, 0.05, 0.045, 1.0)
c_rfoam = rnt2.nodes.new("ShaderNodeRGB"); c_rfoam.outputs["Color"].default_value = (0.5, 0.55, 0.6, 1.0)
link(rnt2, c_river, "Color", rmix2, "Color1")
link(rnt2, c_rfoam, "Color", rmix2, "Color2")
# foam band at the fall base (v=0 at the fall, fading downstream to v=0.30)
rsep2 = rnt2.nodes.new("ShaderNodeSeparateXYZ")
link(rnt2, ruv2, "UV", rsep2, "Vector")
fband = color_ramp(rnt2, "BaseFoamBand", [(0.0, (1, 1, 1, 1)), (0.06, (1, 1, 1, 1)), (0.20, (0, 0, 0, 1))])
link(rnt2, rsep2, "Y", fband, "Fac")
bfm = math2(rnt2, "MULTIPLY", (fband, "Color"), 0.35, "bf35")
rmix3 = rnt2.nodes.new("ShaderNodeMixRGB")
link(rnt2, bfm, "Value", rmix3, "Fac")
link(rnt2, rmix2, "Color", rmix3, "Color1")
link(rnt2, c_rfoam, "Color", rmix3, "Color2")
link(rnt2, rmix3, "Color", rbsdf2, "Base Color")
river.data.materials.append(rmat2)
print("RIVER OK")

# ---------------------------------------------------------------- mist puffs
# The old 12 big + 4 huge rectangular cards are DELETED: on a wide flat plane
# the radial falloff's vertical transition is only ~2 m, so the top/bottom
# edges read as hard rectangles ("nevoa quadrada"). Replaced by small SQUARE
# puffs (radial falloff is circular in world space), random in-plane rotation,
# low alpha, overlapping clusters — no straight edge can form.
import random as _random
_rng = _random.Random(7)

def mist_puff(name, loc, size, alpha):
    bpy.ops.mesh.primitive_plane_add(size=1, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = (size, size, 1.0)
    o.rotation_euler = (math.radians(90), 0, _rng.uniform(0, 2 * math.pi))
    m = bpy.data.materials.new(name + "Mat")
    m.use_nodes = True
    m.blend_method = "BLEND"
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.92, 0.94, 0.96, 1.0)
    bsdf.inputs["Roughness"].default_value = 1.0
    bsdf.inputs["Emission Color"].default_value = (0.85, 0.88, 0.92, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 0.9
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    out = nt.nodes["Material Output"]
    link(nt, trans, "BSDF", mix, 1)
    link(nt, bsdf, "BSDF", mix, 2)
    link(nt, mix, "Shader", out, "Surface")
    uv = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (2.0, 2.0, 1.0)
    link(nt, uv, "UV", mp, "Vector")
    add_driver(mp.inputs["Location"], 0, "frame*0.002")
    add_driver(mp.inputs["Location"], 1, "frame*0.0015")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 1.0
    nz.inputs["Detail"].default_value = 3.0
    link(nt, mp, "Vector", nz, "Vector")
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "RADIAL"
    goff = nt.nodes.new("ShaderNodeVectorMath"); goff.operation = "SUBTRACT"
    goff.inputs[1].default_value = (0.5, 0.5, 0.0)
    link(nt, uv, "UV", goff, 0)
    link(nt, goff, "Vector", grad, "Vector")
    ramp = color_ramp(nt, "MistRamp", [(0.0, (1, 1, 1, 1)), (0.20, (1, 1, 1, 1)), (0.45, (0, 0, 0, 1))])
    link(nt, grad, "Color", ramp, "Fac")
    a = nt.nodes.new("ShaderNodeMath"); a.operation = "MULTIPLY"
    link(nt, nz, "Fac", a, 0)
    link(nt, ramp, "Color", a, 1)
    a2 = nt.nodes.new("ShaderNodeMath"); a2.operation = "MULTIPLY"
    a2.inputs[1].default_value = alpha
    link(nt, a, "Value", a2, 0)
    link(nt, a2, "Value", mix, "Fac")
    o.data.materials.append(m)
    d = o.driver_add("location", 0)
    d.driver.expression = "%s + %.3f*sin(frame*%.4f)" % (loc[0], 1.2, 0.02)
    return o

# base cluster: overlapping puffs at the foot of the fall
for i in range(22):
    mist_puff("MistBase%d" % i,
              (_rng.uniform(-20, 20), _rng.uniform(-4, 10), _rng.uniform(2, 16)),
              _rng.uniform(6, 14), _rng.uniform(0.12, 0.28))
# mid-fall wisps
for i in range(8):
    mist_puff("MistMid%d" % i,
              (_rng.uniform(-12, 12), _rng.uniform(2, 7), _rng.uniform(18, 32)),
              _rng.uniform(5, 10), _rng.uniform(0.10, 0.22))
# valley drift, faint and large
for i in range(8):
    mist_puff("FogPuff%d" % i,
              (_rng.uniform(-40, 40), _rng.uniform(-80, -20), _rng.uniform(3, 12)),
              _rng.uniform(10, 22), _rng.uniform(0.05, 0.10))
print("MIST PUFFS OK")

# ---------------------------------------------------------------- camera + lights
bpy.ops.object.empty_add(location=(0, 6, 24))
target = bpy.context.active_object
target.name = "CamTarget"
bpy.ops.object.camera_add(location=(0, -118, 18))
cam = bpy.context.active_object
cam.name = "CamFall"
cam.data.lens = 35
ct = cam.constraints.new("TRACK_TO")
ct.target = target
ct.track_axis = "TRACK_NEGATIVE_Z"
ct.up_axis = "UP_Y"
bpy.context.scene.camera = cam
cam.location = (0, -118, 18)
cam.keyframe_insert(data_path="location", frame=1)
cam.location = (0, -92, 14)
cam.keyframe_insert(data_path="location", frame=150)
print("CAMERA OK (push-in 118m -> 92m, 35mm)")

# ---------------------------------------------------------------- render settings
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 8
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    print("DENOISER: OPENIMAGEDENOISE")
except TypeError:
    scene.cycles.use_denoising = False
    print("DENOISER: NONE — render without denoising")
scene.cycles.use_adaptive_sampling = False
scene.cycles.max_bounces = 6
scene.cycles.diffuse_bounces = 3
scene.cycles.glossy_bounces = 2
scene.cycles.transparent_bounces = 8
scene.cycles.transmission_bounces = 0
scene.cycles.volume_bounces = 0
scene.cycles.use_persistent_data = False
scene.render.resolution_x = 854
scene.render.resolution_y = 480
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.film_transparent = False
scene.frame_start = 1
scene.frame_end = 150
scene.render.fps = 30
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Punchy"
scene.view_settings.exposure = 0.0
scene.view_layers["ViewLayer"].use_pass_mist = True

# ---------------------------------------------------------------- compositor
scene.use_nodes = True
cn = scene.node_tree
for n in list(cn.nodes):
    cn.nodes.remove(n)
rl = cn.nodes.new("CompositorNodeRLayers")
# mist haze: mix pale grey over the image by depth
mramp = cn.nodes.new("CompositorNodeValToRGB")
mramp.color_ramp.interpolation = "EASE"
mramp.color_ramp.elements[0].position, mramp.color_ramp.elements[0].color = 0.0, (0, 0, 0, 1)
e = mramp.color_ramp.elements.new(0.35); e.color = (0, 0, 0, 1)
e2 = mramp.color_ramp.elements.new(1.0); e2.color = (0.55, 0.55, 0.55, 1)
cn.links.new(rl.outputs["Mist"], mramp.inputs["Fac"])
fogcol = cn.nodes.new("CompositorNodeRGB")
fogcol.outputs["RGBA"].default_value = (0.72, 0.75, 0.78, 1.0)
fogmix = cn.nodes.new("CompositorNodeMixRGB")
fogmix.blend_type = "MIX"
cn.links.new(mramp.outputs["Image"], fogmix.inputs["Fac"])
cn.links.new(rl.outputs["Image"], fogmix.inputs[1])
cn.links.new(fogcol.outputs["RGBA"], fogmix.inputs[2])
# color balance: lift cool/desaturated, gain warm
cb = cn.nodes.new("CompositorNodeColorBalance")
cb.lift = (0.92, 0.93, 1.0)
cb.gamma = (1.0, 1.0, 1.0)
cb.gain = (1.12, 1.07, 0.95)
cn.links.new(fogmix.outputs["Image"], cb.inputs["Image"])
# glare (fog glow), threshold high so the grey sky does not bloom
gl = cn.nodes.new("CompositorNodeGlare")
gl.glare_type = "FOG_GLOW"
gl.threshold = 0.8
gl.size = 6
cn.links.new(cb.outputs["Image"], gl.inputs["Image"])
# vignette: ellipse mask -> blur -> darken edges
em = cn.nodes.new("CompositorNodeEllipseMask")
em.width = 0.85
em.height = 0.85
inv = cn.nodes.new("CompositorNodeInvert")
cn.links.new(em.outputs["Mask"], inv.inputs["Color"])
blur = cn.nodes.new("CompositorNodeBlur")
blur.size_x = 30
blur.size_y = 30
cn.links.new(inv.outputs["Color"], blur.inputs["Image"])
vig_f = cn.nodes.new("CompositorNodeMath")
vig_f.operation = "MULTIPLY"
vig_f.inputs[1].default_value = 0.4
cn.links.new(blur.outputs["Image"], vig_f.inputs[0])
vig = cn.nodes.new("CompositorNodeMixRGB")
vig.blend_type = "MIX"
black = cn.nodes.new("CompositorNodeRGB")
black.outputs["RGBA"].default_value = (0, 0, 0, 1.0)
cn.links.new(vig_f.outputs["Value"], vig.inputs["Fac"])
cn.links.new(gl.outputs["Image"], vig.inputs[1])
cn.links.new(black.outputs["RGBA"], vig.inputs[2])
comp = cn.nodes.new("CompositorNodeComposite")
cn.links.new(vig.outputs["Image"], comp.inputs["Image"])
print("COMPOSITOR OK")

# ---------------------------------------------------------------- save (self-contained)
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "cena_cachoeira.blend"))
print("SCENE BUILT OK:", os.path.join(OUT, "cena_cachoeira.blend"))
print("OBJECTS:", len(bpy.data.objects))
