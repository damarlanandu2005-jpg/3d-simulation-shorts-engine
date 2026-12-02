"""Why Does Ice Float? - Blender 4.5 split-frame renderer.

GitHub Actions sets FRAME_START and FRAME_END for each parallel worker.
Each worker builds the same deterministic scene and renders only its assigned frames.
"""
import bpy, math, os
from mathutils import Vector

FPS = 30
DURATION = 50
TOTAL = FPS * DURATION
FRAME_START = int(os.environ.get("FRAME_START", "1"))
FRAME_END = int(os.environ.get("FRAME_END", str(TOTAL)))
W, H = 720, 1280
WORKDIR = os.environ.get("WORKDIR", os.getcwd())
FRAME_DIR = os.environ.get("FRAME_DIR", os.path.join(WORKDIR, "frames"))
SAMPLES = int(os.environ.get("SAMPLES", "8"))

if not (1 <= FRAME_START <= FRAME_END <= TOTAL):
    raise ValueError(f"Invalid frame range {FRAME_START}-{FRAME_END}; expected 1-{TOTAL}")

# Scene and CPU rendering settings: GitHub-hosted runners do not provide a GPU.
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
sc = bpy.context.scene
sc.frame_start = FRAME_START
sc.frame_end = FRAME_END
sc.render.fps = FPS
sc.render.resolution_x = W
sc.render.resolution_y = H
sc.render.resolution_percentage = 100
sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = SAMPLES
sc.cycles.use_denoising = True
sc.render.threads_mode = "FIXED"
sc.render.threads = int(os.environ.get("BLENDER_THREADS", "2"))
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGBA"
sc.render.image_settings.color_depth = "8"
sc.render.film_transparent = False
sc.view_settings.view_transform = "AgX"
sc.world.use_nodes = True
sc.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.004, 0.018, 0.045, 1)
sc.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.35

# Portrait camera.
bpy.ops.object.camera_add(location=(0, -25, 0))
cam = bpy.context.object
cam.name = "Portrait Camera"
cam.data.type = "ORTHO"
cam.data.ortho_scale = 15.2
cam.rotation_euler = (math.radians(90), 0, 0)
sc.camera = cam

# Soft cinematic lighting.
for name, loc, energy, size, color in [
    ("Key softbox", (-7, -10, 9), 1700, 8, (0.66, 0.84, 1.0)),
    ("Warm fill", (7, -7, 3), 1000, 7, (1.0, 0.78, 0.53)),
    ("Rim", (0, 5, 8), 2100, 6, (0.25, 0.65, 1.0)),
]:
    bpy.ops.object.light_add(type="AREA", location=loc)
    light = bpy.context.object
    light.name = name
    light.data.energy = energy
    light.data.shape = "DISK"
    light.data.size = size
    light.data.color = color
    light.rotation_euler = (Vector((0, 0, 0)) - light.location).to_track_quat("-Z", "Y").to_euler()

def mat(name, color, metallic=0.0, rough=0.35, transmission=0.0, emission=None):
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*color, 1)
    material.use_nodes = True
    bsdf = material.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = rough
    if "Transmission" in bsdf.inputs:
        bsdf.inputs["Transmission"].default_value = transmission
    if emission:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1)
        bsdf.inputs["Emission Strength"].default_value = 0.35
    return material

BLUE = mat("Water blue", (0.025, 0.28, 0.55), metallic=0.12, rough=0.22)
ICE = mat("Glowing clear ice", (0.30, 0.78, 0.95), metallic=0.08, rough=0.16, transmission=0.12)
WHITE = mat("Soft white", (0.82, 0.94, 1.0), rough=0.28)
CYAN = mat("Cyan glow", (0.08, 0.75, 1.0), emission=(0.05, 0.45, 1.0))
RED = mat("Oxygen red", (0.95, 0.16, 0.12), rough=0.28)
HYDRO = mat("Hydrogen pearl", (0.88, 0.96, 1.0), rough=0.22)
GOLD = mat("Warm accent", (1.0, 0.57, 0.12), metallic=0.25)
DARK = mat("Dark blue", (0.008, 0.025, 0.06), rough=0.8)

def uv(name, loc, scale, material, parent=None, seg=24, rings=16):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=rings, radius=1, location=loc)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    obj.data.materials.append(material)
    if parent:
        obj.parent = parent
    bpy.ops.object.shade_smooth()
    return obj

def cube(name, loc, scale, material, bevel=0.12, parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(material)
    if bevel:
        mod = obj.modifiers.new("Soft rounded edges", "BEVEL")
        mod.width = bevel
        mod.segments = 3
        obj.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")
    if parent:
        obj.parent = parent
    return obj

def text_obj(body, loc, size, material=WHITE, parent=None):
    curve = bpy.data.curves.new("Text_" + body[:12], "FONT")
    curve.body = body
    curve.size = size
    curve.align_x = "CENTER"
    curve.extrude = 0.003
    obj = bpy.data.objects.new("Caption_" + body[:12], curve)
    bpy.context.collection.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = (math.radians(90), 0, 0)
    curve.materials.append(material)
    if parent:
        obj.parent = parent
    return obj

def root(name, start, end, fade=12):
    empty = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(empty)
    empty.empty_display_type = "PLAIN_AXES"
    empty.empty_display_size = 0.4
    empty.scale = (0, 0, 0)
    empty.keyframe_insert(data_path="scale", frame=max(1, start - fade))
    empty.scale = (1, 1, 1)
    empty.keyframe_insert(data_path="scale", frame=start)
    empty.scale = (1, 1, 1)
    empty.keyframe_insert(data_path="scale", frame=end - fade)
    empty.scale = (0, 0, 0)
    empty.keyframe_insert(data_path="scale", frame=end)
    return empty

def cylinder_between(name, a, b, radius, material, parent=None):
    mid = (Vector(a) + Vector(b)) / 2
    direction = Vector(b) - Vector(a)
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=radius, depth=direction.length, location=mid)
    obj = bpy.context.object
    obj.name = name
    obj.rotation_euler = direction.to_track_quat("Z", "Y").to_euler()
    obj.data.materials.append(material)
    if parent:
        obj.parent = parent
    return obj

# SCENE 1 — THE MYSTERY (0–8 seconds)
r1 = root("01_MYSTERY", 1, 250, 14)
cube("Water surface", (0, 0, -1.55), (7.4, 2.4, 0.32), BLUE, 0.16, r1)
for x in (-2.15, 2.15):
    cube("Glass side", (x, 0, -0.15), (0.16, 1.5, 3.1), ICE, 0.08, r1)
cube("Glass bottom", (0, 0, -1.68), (4.4, 1.5, 0.16), ICE, 0.06, r1)
ice = cube("Floating ice cube", (0, -0.05, -0.55), (1.65, 1.35, 1.55), ICE, 0.22, r1)
ice.rotation_euler[1] = math.radians(-8)
ice.keyframe_insert(data_path="location", frame=1)
ice.location.z = -0.36
ice.keyframe_insert(data_path="location", frame=90)
text_obj("WHY DOES ICE FLOAT?", (0, -1.3, 5.45), 0.58, WHITE, r1)
text_obj("It is made from water...", (0, -1.3, 4.65), 0.31, CYAN, r1)
for i in range(10):
    x = -3.2 + (i % 5) * 1.55
    z = 1.4 + (i // 5) * 0.65
    uv("Ice sparkle", (x, -0.95, z), (0.045, 0.045, 0.045), WHITE, r1, 12, 8)

# SCENE 2 — MOLECULES AND OPEN ICE LATTICE (8–24 seconds)
r2 = root("02_MOLECULES", 238, 730, 18)
text_obj("WATER MOLECULES", (0, -1.4, 5.55), 0.55, WHITE, r2)
text_obj("They move freely, then lock into an open structure", (0, -1.4, 4.8), 0.25, CYAN, r2)
coords = [
    (-2.0, 0, 1.2), (-0.8, 0, 1.65), (0.6, 0, 1.0), (1.9, 0, 1.55),
    (-1.5, 0, -0.2), (-0.25, 0, -0.25), (1.1, 0, -0.45),
    (-2.1, 0, -1.5), (-0.75, 0, -1.7), (0.65, 0, -1.65), (2.0, 0, -1.35)
]
for i, (x, y, z) in enumerate(coords):
    # Each H2O molecule is parented as one unit so its atoms move together.
    molecule = bpy.data.objects.new(f"H2O molecule {i+1}", None)
    bpy.context.collection.objects.link(molecule)
    molecule.parent = r2
    molecule.location = (0, 0, 0)
    oxygen = uv("Liquid oxygen", (x, y, z), (0.28, 0.28, 0.28), RED, molecule)
    uv("Hydrogen atom", (x-0.34, y-0.05, z+0.27), (0.15, 0.15, 0.15), HYDRO, molecule)
    uv("Hydrogen atom", (x+0.34, y-0.05, z+0.27), (0.15, 0.15, 0.15), HYDRO, molecule)
    molecule.location.x = -0.25
    molecule.keyframe_insert(data_path="location", frame=250 + i*2)
    molecule.location.x = 0.25
    molecule.keyframe_insert(data_path="location", frame=390 + i*2)
    molecule.location.x = 0
    molecule.keyframe_insert(data_path="location", frame=470 + i*2)

for row in range(3):
    for col in range(4):
        cx = (col - 1.5) * 1.25 + (row % 2) * 0.62
        cz = (row - 1) * 1.55 - 0.35
        pts = []
        for k in range(6):
            ang = math.radians(60 * k)
            pts.append((cx + 0.52 * math.cos(ang), -0.1, cz + 0.52 * math.sin(ang)))
        for k, point in enumerate(pts):
            uv("Ice lattice oxygen", point, (0.105, 0.105, 0.105), CYAN, r2, 16, 10)
            cylinder_between("Crystal lattice bond", point, pts[(k+1) % 6], 0.035, ICE, r2)

# SCENE 3 — DENSITY AND FLOATING (24–34 seconds)
r3 = root("03_DENSITY", 718, 1030, 16)
text_obj("SAME MASS. MORE SPACE.", (0, -1.3, 5.45), 0.52, WHITE, r3)
text_obj("Lower density makes ice float", (0, -1.3, 4.68), 0.29, CYAN, r3)
cube("Liquid water volume", (-1.8, 0, 0.35), (1.8, 1.25, 2.35), BLUE, 0.16, r3)
cube("Ice larger volume", (1.8, 0, 0.15), (2.25, 1.25, 2.9), ICE, 0.18, r3)
text_obj("LIQUID WATER", (-1.8, -0.8, -1.25), 0.24, WHITE, r3)
text_obj("ICE", (1.8, -0.8, -1.55), 0.28, WHITE, r3)
cube("Tank water", (0, 0, -3.55), (6.2, 1.2, 0.55), BLUE, 0.15, r3)
floating = cube("Ice floats above water", (0, -0.05, -2.75), (1.25, 1.0, 1.05), ICE, 0.16, r3)
floating.keyframe_insert(data_path="location", frame=720)
floating.location.z = -2.45
floating.keyframe_insert(data_path="location", frame=900)
cylinder_between("Floating direction arrow", (0, -0.8, -2.1), (0, -0.8, -1.55), 0.055, GOLD, r3)
uv("Arrow tip", (0, -0.8, -1.48), (0.14, 0.14, 0.18), GOLD, r3)

# SCENE 4 — FROZEN LAKE AND LIFE BELOW (34–50 seconds)
r4 = root("04_LAKE", 1018, 1501, 18)
text_obj("A FLOATING BLANKET", (0, -1.5, 5.5), 0.55, WHITE, r4)
text_obj("Ice slows heat loss from the lake", (0, -1.5, 4.72), 0.28, CYAN, r4)
cube("Lake water body", (0, 0.25, -1.0), (8.0, 2.0, 6.4), BLUE, 0.18, r4)
cube("Frozen lake surface", (0, -0.05, 2.35), (8.2, 2.25, 0.48), ICE, 0.16, r4)
for x in (-3.7, 3.7):
    cube("Snow bank", (x, -0.12, 2.65), (1.2, 2.5, 0.45), WHITE, 0.2, r4)
for i, (x, z, scale) in enumerate([(-2.5, -0.2, 1.0), (1.9, -1.35, 0.82), (-0.2, -2.4, 0.7)]):
    fish = uv("Fish body", (x, -1.0, z), (scale*0.68, 0.23, scale*0.32), GOLD, r4)
    tail = uv("Fish tail", (x+scale*0.72, -1.0, z), (scale*0.28, 0.12, scale*0.30), GOLD, r4)
    tail.rotation_euler[1] = math.radians(35)
    uv("Fish eye", (x-scale*0.38, -1.23, z+0.08), (0.055, 0.04, 0.055), DARK, r4, 12, 8)
    fish.location.x = x - 0.28
    fish.keyframe_insert(data_path="location", frame=1040 + i*4)
    fish.location.x = x + 0.28
    fish.keyframe_insert(data_path="location", frame=1450 + i*4)
    tail.location.x = x + scale*0.72 - 0.28
    tail.keyframe_insert(data_path="location", frame=1040 + i*4)
    tail.location.x = x + scale*0.72 + 0.28
    tail.keyframe_insert(data_path="location", frame=1450 + i*4)
for i in range(13):
    x = -3.1 + (i % 5) * 1.5
    z = -2.7 + (i // 5) * 0.9
    bubble = uv("Underwater bubble", (x, -1.05, z), (0.055, 0.055, 0.055), CYAN, r4, 12, 8)
    bubble.location.z = z - 0.2
    bubble.keyframe_insert(data_path="location", frame=1030 + i*2)
    bubble.location.z = z + 0.35
    bubble.keyframe_insert(data_path="location", frame=1450 + i*2)
text_obj("LIFE CONTINUES BELOW", (0, -1.45, -4.65), 0.42, WHITE, r4)
text_obj("One unusual property. A huge difference.", (0, -1.45, -5.35), 0.24, CYAN, r4)

# Smooth motion, deterministic frame output, and split range.
for obj in bpy.data.objects:
    if obj.animation_data and obj.animation_data.action:
        for fcurve in obj.animation_data.action.fcurves:
            for key in fcurve.keyframe_points:
                key.interpolation = "BEZIER"

os.makedirs(FRAME_DIR, exist_ok=True)
sc.render.filepath = os.path.join(FRAME_DIR, "frame_")
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGBA"
sc.render.image_settings.color_depth = "8"
sc.render.use_file_extension = True
print(f"Rendering frames {FRAME_START}-{FRAME_END} of {TOTAL} to {FRAME_DIR}", flush=True)
bpy.ops.render.render(animation=True)
print(f"FRAMES_READY={FRAME_DIR} RANGE={FRAME_START}-{FRAME_END}", flush=True)
