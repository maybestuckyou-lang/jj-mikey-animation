# Builds and animates "Diamond Thief" (10 s, 24 fps, 1080x1920). Run: blender -b -P scene.py -- [--still F] [--frames S E] [--out DIR] [--res P] [--samples N]
import bpy, bmesh, math, os, sys, random
from mathutils import Vector, Euler

D = os.path.dirname(os.path.abspath(__file__))
A = os.path.join(D, "assets"); T = os.path.join(D, "tex")
argv = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
def arg(k, n=1, default=None):
    if k in argv:
        i = argv.index(k); v = argv[i+1:i+1+n]
        return v if n > 1 else v[0]
    return default
OUT = arg("--out", default=os.path.join(D, "frames"))
RES = int(arg("--res", default="100"))
SAMPLES = int(arg("--samples", default="48"))
FPS = 24; END = 240
P = 1/16  # one skin pixel in metres

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps = FPS; sc.frame_start = 1; sc.frame_end = END

# ---------------- materials ----------------
def img(path):
    im = bpy.data.images.load(path, check_existing=True)
    return im

def tex_mat(name, path, tint=None, alpha=False, emit=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; n = nt.nodes; l = nt.links
    b = n["Principled BSDF"]; b.inputs["Roughness"].default_value = 0.9
    b.inputs["Specular IOR Level"].default_value = 0.2
    t = n.new("ShaderNodeTexImage"); t.image = img(path); t.interpolation = "Closest"
    col = t.outputs["Color"]
    if tint:
        mix = n.new("ShaderNodeMix"); mix.data_type = "RGBA"; mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        l.new(col, mix.inputs[6]); mix.inputs[7].default_value = (*tint, 1)
        col = mix.outputs[2]
    l.new(col, b.inputs["Base Color"])
    if alpha:
        l.new(t.outputs["Alpha"], b.inputs["Alpha"])
    if emit:
        l.new(col, b.inputs["Emission Color"]); b.inputs["Emission Strength"].default_value = emit
    return m, t

def face_mat(name, path, ntiles):
    m, t = tex_mat(name, path)
    nt = m.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord"); mp = nt.nodes.new("ShaderNodeMapping")
    nt.links.new(tc.outputs["UV"], mp.inputs["Vector"]); nt.links.new(mp.outputs["Vector"], t.inputs["Vector"])
    return m, mp

# ---------------- skin boxes ----------------
def box_regions(u, v, w, h, d):
    return {"top": (u+d, v, w, d), "bottom": (u+d+w, v, w, d), "right": (u, v+d, d, h),
            "front": (u+d, v+d, w, h), "left": (u+d+w, v+d, d, h), "back": (u+2*d+w, v+d, w, h)}

def skin_box(name, mn, mx, uvbox, mat, pivot, front_mat=None, ntiles=1, inflate=0.0):
    """mn/mx in skin pixels (character space, facing -Y). pivot in pixels."""
    me = bpy.data.meshes.new(name); bm = bmesh.new()
    x0, y0, z0 = [(a - inflate - p) * P for a, p in zip(mn, pivot)]
    x1, y1, z1 = [(a + inflate - p) * P for a, p in zip(mx, pivot)]
    R = box_regions(*uvbox)
    def uv(px_, py_): return (px_/64.0, 1 - py_/64.0)
    def rect_uv(r, flipx=False):
        x, y, w, h = r
        # order: bottom-left, bottom-right, top-right, top-left (image space)
        bl, br, tr, tl = uv(x, y+h), uv(x+w, y+h), uv(x+w, y), uv(x, y)
        if flipx: bl, br, tr, tl = br, bl, tl, tr
        return [bl, br, tr, tl]
    V = lambda x, y, z: bm.verts.new((x, y, z))
    faces = {
        "front": ([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], R["front"]),
        "back": ([(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)], R["back"]),
        "right": ([(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)], R["right"]),
        "left": ([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], R["left"]),
        "top": ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], R["top"]),
        "bottom": ([(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)], R["bottom"]),
    }
    uvl = bm.loops.layers.uv.new()
    for k, (pts, r) in faces.items():
        f = bm.faces.new([V(*p) for p in pts])
        if k == "front" and front_mat is not None:
            f.material_index = 1
            uvs = [(0, 0), (1.0/ntiles, 0), (1.0/ntiles, 1), (0, 1)]
        else:
            uvs = rect_uv(r)
        for loop, c in zip(f.loops, uvs):
            loop[uvl].uv = c
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); sc.collection.objects.link(ob)
    me.materials.append(mat)
    if front_mat is not None: me.materials.append(front_mat)
    return ob

TILES = ["neutral", "blink", "happy", "shock", "smug", "cry", "angry"]

class Char:
    def __init__(self, name, skin, faces):
        self.name = name
        m, _ = tex_mat(name+"_skin", skin, alpha=True)
        fm, self.map = face_mat(name+"_face", faces, len(TILES))
        self.root = bpy.data.objects.new(name, None); sc.collection.objects.link(self.root)
        self.hips = bpy.data.objects.new(name+"_hips", None); sc.collection.objects.link(self.hips)
        self.hips.parent = self.root; self.hips.location = (0, 0, 12*P)
        def part(n, mn, mx, uvb, piv, parent, fmat=None, ov=None):
            o = skin_box(f"{name}_{n}", mn, mx, uvb, m, piv, fmat, len(TILES))
            o.parent = parent; o.location = Vector(piv)*P - (Vector((0, 0, 12)) * P if parent == self.hips else Vector((0, 0, 0)))
            if ov:
                o2 = skin_box(f"{name}_{n}_ov", mn, mx, ov, m, piv, inflate=0.25)
                o2.parent = o
            return o
        self.body = part("body", (-4, -2, 12), (4, 2, 24), (16, 16, 8, 12, 4), (0, 0, 12), self.hips, ov=(16, 32, 8, 12, 4))
        self.body.location = (0, 0, 0)
        self.head = part("head", (-4, -4, 24), (4, 4, 32), (0, 0, 8, 8, 8), (0, 0, 24), self.body, fm, ov=(32, 0, 8, 8, 8))
        self.head.location = (0, 0, 12*P)
        self.rarm = part("rarm", (-8, -2, 12), (-4, 2, 24), (40, 16, 4, 12, 4), (-6, 0, 22), self.body, ov=(40, 32, 4, 12, 4))
        self.rarm.location = (-6*P, 0, 10*P)
        self.larm = part("larm", (4, -2, 12), (8, 2, 24), (32, 48, 4, 12, 4), (6, 0, 22), self.body, ov=(48, 48, 4, 12, 4))
        self.larm.location = (6*P, 0, 10*P)
        self.rleg = part("rleg", (-4, -2, 0), (0, 2, 12), (0, 16, 4, 12, 4), (-2, 0, 12), self.hips, ov=(0, 32, 4, 12, 4))
        self.rleg.location = (-2*P, 0, 0)
        self.lleg = part("lleg", (0, -2, 0), (4, 2, 12), (16, 48, 4, 12, 4), (2, 0, 12), self.hips, ov=(0, 48, 4, 12, 4))
        self.lleg.location = (2*P, 0, 0)

    def face(self, kind, f):
        s = self.map.inputs["Location"]
        s.default_value[0] = TILES.index(kind) / len(TILES)
        s.keyframe_insert("default_value", index=0, frame=f)

# ---------------- world blocks ----------------
mats = {}
def blockmat(key, path, tint=None, alpha=False):
    if key not in mats: mats[key] = tex_mat(key, path, tint, alpha)[0]
    return mats[key]
GRASS = (0.49, 0.74, 0.33); LEAF = (0.36, 0.62, 0.20)

def block(x, y, z, top, side, bottom=None, name="blk", tint_top=None, alpha=False):
    me = bpy.data.meshes.new(name); bm = bmesh.new(); uvl = bm.loops.layers.uv.new()
    c = [(x, y, z), (x+1, y, z), (x+1, y+1, z), (x, y+1, z), (x, y, z+1), (x+1, y, z+1), (x+1, y+1, z+1), (x, y+1, z+1)]
    v = [bm.verts.new(p) for p in c]
    fs = [((4, 5, 6, 7), 0), ((3, 2, 1, 0), 2), ((0, 1, 5, 4), 1), ((1, 2, 6, 5), 1), ((2, 3, 7, 6), 1), ((3, 0, 4, 7), 1)]
    for idx, mi in fs:
        f = bm.faces.new([v[i] for i in idx]); f.material_index = mi
        for loop, u in zip(f.loops, [(0, 0), (1, 0), (1, 1), (0, 1)]): loop[uvl].uv = u
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); sc.collection.objects.link(ob)
    me.materials.append(blockmat(top+str(tint_top), os.path.join(T, top), tint_top, alpha))
    me.materials.append(blockmat(side+str(tint_top if alpha else None), os.path.join(T, side), tint_top if alpha else None, alpha))
    me.materials.append(blockmat((bottom or top)+"b", os.path.join(T, bottom or top), tint_top if alpha else None, alpha))
    return ob

random.seed(3)
for x in range(-7, 10):
    for y in range(-6, 12):
        block(x, y, -1, "grass_block_top_t.png", "grass_block_side.png", "dirt.png")
ORE = block(0, 0, 0, "diamond_ore.png", "diamond_ore.png", name="ore")
# tree at x=5
for z in range(0, 5):
    block(5, 0, z, "oak_log_top.png", "oak_log.png", name="log")
for (dx, dy, dz) in [(a, b, c) for a in range(-2, 3) for b in range(-2, 3) for c in (3, 4) if abs(a)+abs(b) < 4] + [(a, b, 5) for a in (-1, 0, 1) for b in (-1, 0, 1)]:
    if (dx, dy) == (0, 0) and dz < 5: continue
    block(5+dx, dy, dz, "oak_leaves_t.png", "oak_leaves_t.png", name="leaf", alpha=True)
# far hills / trees for depth
for (tx, ty) in [(-5, 8), (8, 9), (1, 10), (-3, 11)]:
    for z in range(0, 4): block(tx, ty, z, "oak_log_top.png", "oak_log.png", name="log")
    for a in range(-1, 2):
        for b in range(-1, 2):
            for c in (3, 4):
                if (a, b) == (0, 0) and c == 3: continue
                block(tx+a, ty+b, c, "oak_leaves_t.png", "oak_leaves_t.png", name="leaf", alpha=True)
# flowers
def cross_plant(x, y, tex, tint=None):
    m = blockmat(tex+"x"+str(tint), os.path.join(T, tex), tint, True)
    for ang in (45, 135):
        bpy.ops.mesh.primitive_plane_add(size=1, location=(x+0.5, y+0.5, 0.5), rotation=(math.radians(90), 0, math.radians(ang)))
        o = bpy.context.object; o.data.materials.append(m)
for (x, y, t_) in [(-3, -2, "poppy.png"), (2, -3, "dandelion.png"), (-5, 2, "poppy.png"), (3, 3, "dandelion.png"), (-2, 4, "short_grass_t.png"), (1, -4, "short_grass_t.png"), (4, -2, "short_grass_t.png"), (-4, -4, "short_grass_t.png"), (7, 2, "poppy.png")]:
    cross_plant(x, y, t_, None)

# ---------------- items ----------------
def item(name, tex, size=0.5):
    m = blockmat(tex+"item", os.path.join(T, tex), None, True)
    bpy.ops.mesh.primitive_plane_add(size=size, rotation=(math.radians(90), 0, 0))
    o = bpy.context.object; o.name = name; o.data.materials.append(m)
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
    sol = o.modifiers.new("s", "SOLIDIFY"); sol.thickness = size/16
    return o
DIA = item("diamond", "diamond.png", 0.5)
PICK = item("pickaxe", "iron_pickaxe.png", 0.6)

# ---------------- characters ----------------
JJ = Char("JJ", os.path.join(A, "jj_skin.png"), os.path.join(A, "jj_faces.png"))
MK = Char("Mikey", os.path.join(A, "mikey_skin.png"), os.path.join(A, "mikey_faces.png"))
PICK.parent = JJ.rarm; PICK.location = (0, -0.22, -0.68); PICK.rotation_euler = (0, 0, 0)

# ---------------- animation helpers ----------------
def key(ob, f, loc=None, rot=None, hide=None):
    if loc is not None: ob.location = loc; ob.keyframe_insert("location", frame=f)
    if rot is not None: ob.rotation_euler = rot; ob.keyframe_insert("rotation_euler", frame=f)
    if hide is not None:
        ob.hide_render = hide; ob.keyframe_insert("hide_render", frame=f)
        ob.hide_viewport = hide; ob.keyframe_insert("hide_viewport", frame=f)

R = math.radians
def ease(t): t = max(0, min(1, t)); return t*t*(3-2*t)
def lerp(a, b, t): return a + (b-a)*t
def lerpv(a, b, t): return tuple(lerp(x, y, t) for x, y in zip(a, b))

def pose(c, f, loc, yaw, legs=0.0, arms=0.0, rarm=None, larm=None, head=(0, 0, 0), body=(0, 0, 0), hip_z=0.0, root_rot=None):
    key(c.root, f, loc=loc, rot=root_rot if root_rot else (0, 0, R(yaw)))
    key(c.hips, f, loc=(0, 0, 12*P + hip_z), rot=tuple(R(b) for b in body))
    key(c.rleg, f, rot=(R(legs), 0, 0)); key(c.lleg, f, rot=(R(-legs), 0, 0))
    key(c.rarm, f, rot=tuple(R(a) for a in (rarm if rarm else (-arms, 0, 0))))
    key(c.larm, f, rot=tuple(R(a) for a in (larm if larm else (arms, 0, 0))))
    key(c.head, f, rot=tuple(R(h) for h in head))

def run_cycle(f, period=10, amp=55):
    s = math.sin(2*math.pi*f/period)
    return amp*s, abs(math.cos(2*math.pi*f/period))*1.2*P

def blink_track(c, start, end, base, every=60, offset=0):
    for f in range(start+offset, end-4, every):
        c.face("blink", f); c.face(base, f+3)

JJP = (-0.75, 0.5, 0)   # JJ stands left of ore, facing +X (yaw 90)
def mk_x(f):
    if f < 67: return 9.0
    if f <= 83: t = (f-67)/16; return lerp(5.5, 1.2, ease(t)*0.9 + t*0.1)
    if f <= 92: return 1.2
    if f <= 110: return lerp(1.2, 2.6, ease((f-92)/18))
    if f <= 164: return lerp(2.6, 4.45, (f-110)/54)
    return lerp(4.45, 3.6, ease((f-165)/10))
# ===== Shot A 1-66: JJ mines ore =====
for f in range(1, 67):
    sw = -10
    for hit in (8, 22, 36):
        if hit-6 <= f < hit-2: sw = lerp(-60, -160, ease((f-(hit-6))/4))
        if hit-2 <= f <= hit: sw = lerp(-160, -60, ease((f-(hit-2))/2))
        if hit < f <= hit+4: sw = lerp(-60, -75, ease((f-hit)/4))
    if 40 < f: sw = lerp(-75, -10, ease((f-40)/8))
    hop = math.sin(math.pi*(f-50)/10)*0.35 if 50 <= f <= 60 else 0.0
    up = 50 <= f <= 62
    pose(JJ, f, (JJP[0], JJP[1], hop), 90, legs=(10 if hop > 0 else 0),
         rarm=(-160, 0, -20) if up else (sw, 0, 0), larm=(-160, 0, 20) if up else (8, 0, 0), head=(-10 if f < 42 else 4, 0, 0))
JJ.face("neutral", 1); blink_track(JJ, 1, 42, "neutral", 30, 12); JJ.face("happy", 44)
key(ORE, 1, hide=False); key(ORE, 40, hide=False); key(ORE, 41, hide=True)
key(DIA, 1, hide=True); key(DIA, 40, hide=True); key(DIA, 41, hide=False)
for f in range(41, 84):
    key(DIA, f, loc=(0.5, 0.5, 0.25 + 0.6*ease((f-41)/8) + 0.06*math.sin(f/4)), rot=(0, 0, f*0.12))
# ===== Shot B 67-110: Mikey runs in, steals =====
for f in range(1, 111):
    x = mk_x(f)
    if f < 67:
        pose(MK, f, (x, 0.5, 0), -90)
    elif f <= 83:
        lg, b = run_cycle(f); pose(MK, f, (x, 0.5, b), -90, legs=lg, arms=lg, body=(-12, 0, 0))
    elif f <= 92:
        pose(MK, f, (x, 0.5, 0), -90, rarm=(-90, 0, 0), larm=(-90, 0, 0), head=(5, 0, -10))
    else:
        lg, b = run_cycle(f, 8)
        pose(MK, f, (x, 0.5, b), lerp(-90, 90, ease(min(1, (f-92)/4))), legs=lg, arms=lg, body=(-14, 0, 0))
MK.face("happy", 1); MK.face("smug", 86); MK.face("happy", 95)
for f in range(84, 166):
    if f <= 92: p = (0.62, 0.5, 1.0)
    else: p = (mk_x(f)+0.35, 0.5, 1.05 + 0.04*math.sin(f/3))
    key(DIA, f, loc=p, rot=(0, 0, f*0.2))
for f in range(61, 111):
    pose(JJ, f, (JJP[0], JJP[1], 0), lerp(90, 30, ease((f-86)/6)) if f > 86 else 90, rarm=(-10, 0, 0), larm=(8, 0, 0), head=(4, 0, 0))
JJ.face("happy", 61); JJ.face("shock", 88)
# ===== Shot C 111-140: CU JJ shock =====
for f in range(111, 141):
    shake = 3*math.sin(f*2.3) if f < 119 else 0
    pose(JJ, f, (JJP[0], JJP[1], 0), 30, rarm=(-30, 0, 30), larm=(-30, 0, -30), head=(8, 0, shake), body=(-6, 0, 0))
JJ.face("shock", 111); JJ.face("angry", 128)
# ===== Shot D 111-190: Mikey runs, bonks tree, falls =====
for f in range(111, 241):
    x = mk_x(f)
    if f <= 164:
        lg, b = run_cycle(f, 8)
        pose(MK, f, (x, 0.5, b), 90, legs=lg, arms=lg, body=(-14, 0, 0), head=(0, 0, -35 if 132 < f < 150 else 0))
    else:
        t = ease((f-165)/10)
        pose(MK, f, (x, 0.5, lerp(0, 0.13, t)), 90, legs=lerp(0, 25, t), rarm=(-170, 0, 0), larm=(-170, 0, 0),
             root_rot=(lerp(0, R(-90), t), 0, R(90)))
MK.face("happy", 111); MK.face("smug", 140); MK.face("shock", 165); MK.face("cry", 178)
for f in range(166, 201):
    t = (f-166)/34.0
    key(DIA, f, loc=(lerp(4.6, JJP[0]+0.1, t), lerp(0.5, 0.1, t), 1.05 + 3.0*math.sin(math.pi*t) + t*1.0), rot=(f*0.5, 0, f*0.3))
# ===== Shot E 191-240: JJ catches it =====
for f in range(141, 241):
    if f < 199:
        yaw = lerp(30, 70, ease((f-145)/8)) if f < 185 else lerp(70, 15, ease((f-185)/6))
        pose(JJ, f, (JJP[0], JJP[1], 0), yaw, rarm=(-20, 0, 0), larm=(-20, 0, 0), head=(-25 if 185 < f else 4, 0, 0))
    else:
        hop = math.sin(math.pi*(f-204)/10)*0.3 if 204 <= f <= 214 else 0
        pose(JJ, f, (JJP[0], JJP[1], hop), 15, rarm=(-170, 0, -10), larm=(8, 0, 0), head=(-5, 0, 0))
JJ.face("angry", 141); JJ.face("shock", 186); JJ.face("happy", 200); JJ.face("smug", 224)
for f in range(201, 241):
    hop = math.sin(math.pi*(f-204)/10)*0.3 if 204 <= f <= 214 else 0
    key(DIA, f, loc=(JJP[0]-0.33, JJP[1]-0.05, 2.45 + hop + 0.03*math.sin(f/3)), rot=(0, 0, f*0.15))

# constant interpolation for faces/visibility
for ob in list(bpy.data.objects) + [m.node_tree for m in bpy.data.materials if m.node_tree]:
    ad = getattr(ob, "animation_data", None)
    if ad and ad.action:
        for fc in ad.action.fcurves:
            if fc.data_path.startswith("hide") or "nodes" in fc.data_path:
                for k in fc.keyframe_points: k.interpolation = "CONSTANT"

# ---------------- cameras ----------------
def cam(name, loc, target, lens):
    c = bpy.data.cameras.new(name); c.lens = lens; c.sensor_fit = "VERTICAL"; c.sensor_height = 24
    o = bpy.data.objects.new(name, c); sc.collection.objects.link(o); o.location = loc
    tr = o.constraints.new("TRACK_TO"); e = bpy.data.objects.new(name+"_t", None); sc.collection.objects.link(e); e.location = target
    tr.target = e; tr.track_axis = "TRACK_NEGATIVE_Z"; tr.up_axis = "UP_Y"
    return o, e, c
camA, tA, cA = cam("camA", (2.9, -2.7, 2.1), (-0.3, 0.5, 1.1), 30)
camB, tB, cB = cam("camB", (0.6, -5.0, 1.6), (0.3, 0.5, 1.0), 24)
camC, tC, cC = cam("camC", (-0.15, -1.75, 1.75), (JJP[0], JJP[1], 1.72), 35)
camD, tD, cD = cam("camD", (3.0, -6.8, 1.7), (3.6, 0.5, 1.2), 24)
camE, tE, cE = cam("camE", (0.6, -3.6, 1.6), (JJP[0]+0.4, JJP[1], 1.3), 32)
# zoom punch on shot C
cC.lens = 28; cC.keyframe_insert("lens", frame=111); cC.lens = 42; cC.keyframe_insert("lens", frame=114); cC.lens = 40; cC.keyframe_insert("lens", frame=140)
# slow push on A
camA.location = (2.9, -2.7, 2.1); camA.keyframe_insert("location", frame=1); camA.location = (2.4, -2.2, 2.0); camA.keyframe_insert("location", frame=66)
# D follows Mikey slightly
tD.location = (3.0, 0.5, 1.1); tD.keyframe_insert("location", frame=141); tD.location = (3.9, 0.5, 1.0); tD.keyframe_insert("location", frame=168)
tD.location = (2.2, 0.5, 2.0); tD.keyframe_insert("location", frame=190)
# shake on bonk
for f in range(165, 172):
    camD.location = (3.0 + 0.06*math.sin(f*3), -6.8, 1.7 + 0.06*math.cos(f*4)); camD.keyframe_insert("location", frame=f)
camD.location = (3.0, -6.8, 1.7); camD.keyframe_insert("location", frame=173)
for (f, c) in [(1, camA), (67, camB), (111, camC), (141, camD), (191, camE)]:
    mk = sc.timeline_markers.new(c.name, frame=f); mk.camera = c
sc.camera = camA

# ---------------- light / world / render ----------------
bpy.ops.object.light_add(type="SUN", rotation=(R(50), R(10), R(-35)))
sun = bpy.context.object.data; sun.energy = 2.0; sun.angle = R(3); sun.color = (1.0, 0.95, 0.85)
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
bg = w.node_tree.nodes["Background"]
sky = w.node_tree.nodes.new("ShaderNodeTexSky"); sky.sky_type = "NISHITA"; sky.sun_elevation = R(40); sky.sun_rotation = R(200)
w.node_tree.links.new(sky.outputs[0], bg.inputs[0]); bg.inputs[1].default_value = 0.22

r = sc.render
r.engine = "CYCLES"; sc.cycles.samples = SAMPLES; sc.cycles.use_denoising = False
try:
    import _cycles
    sc.cycles.use_denoising = True; sc.cycles.denoiser = "OPENIMAGEDENOISE"
except Exception:
    pass
sc.cycles.max_bounces = 4; sc.cycles.transparent_max_bounces = 8
r.resolution_x = 1080; r.resolution_y = 1920; r.resolution_percentage = RES
r.image_settings.file_format = "PNG"
sc.view_settings.view_transform = "Standard"; sc.view_settings.look = "Medium High Contrast"; sc.view_settings.exposure = -0.7
r.filepath = os.path.join(OUT, "f_")

still = arg("--still")
frames = arg("--frames", 2)
den = arg("--denoise", default="1")
sc.cycles.use_denoising = den == "1"
if still:
    sc.frame_set(int(still)); r.filepath = os.path.join(OUT, f"still_{int(still):04d}.png")
    bpy.ops.render.render(write_still=True)
elif frames:
    sc.frame_start, sc.frame_end = int(frames[0]), int(frames[1])
    bpy.ops.render.render(animation=True)
if arg("--save"):
    bpy.ops.wm.save_as_mainfile(filepath=arg("--save"))
print("SCENE_DONE")
