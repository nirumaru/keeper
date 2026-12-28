"""Quick look at the library in Blender. Surfaces seen from behind show up red.

    blender -b out/library.blend --python preview.py -- view [view ...]
"""
import json, math, sys
from pathlib import Path
import bpy
from mathutils import Matrix, Quaternion, Vector

OUT = Path(__file__).parent / 'out'
VIEWS = {'bay': ((-1.5, .6, 1.65), (10, 0, 3.4), 70), 'case': ((8.6, .5, 1.6), (11.3, -.5, 1.5), 60), 'capital': ((7.6, 1.2, 5.6), (10.3, 3.1, 5.9), 40),
         'up': ((3, 0, 1.6), (9, 0, 13), 80), 'books': ((10.35, -.2, 1.35), (11.3, -.35, 1.3), 45), 'lamp': ((8.9, .3, 3.6), (10.2, 0, 4), 40),
         'gallery': ((7, -1, 7.6), (10, .3, 8.2), 60), 'bench': ((6.2, .6, 1.3), (7.5, 1.15, .4), 50), 'scrolls': ((10.6, 1.1, 1.6), (11.3, 1.3, 1.6), 50),
         'door': ((3.6, 2.6, 1.65), (9.14, 6.64, 2.7), 65), 'pull': ((8.0, 5.9, 1.7), (9.14, 6.64, 1.75), 60), 'pool': ((-6.2, -1.5, 1.65), (0, 0, 1.7), 70), 'trunk': ((-2.4, -.8, 1.3), (0, 0, .8), 55),
         'vase': ((6.6, 3.2, 1.3), (8.9, 4.0, .75), 45), 'stars': ((-1.0, -6.2, 1.6), (-2.75, -8.46, 1.35), 60), 'room': ((7.2, 5.3, 1.65), (-6, -4, 3.6), 90)}
sc = bpy.context.scene
for m in bpy.data.materials:
    t = m.node_tree
    b = next(n for n in t.nodes if n.type == 'BSDF_PRINCIPLED')
    o = next(n for n in t.nodes if n.type == 'OUTPUT_MATERIAL')
    g, e, x = t.nodes.new('ShaderNodeNewGeometry'), t.nodes.new('ShaderNodeEmission'), t.nodes.new('ShaderNodeMixShader')
    e.inputs[0].default_value = (1, 0, 0, 1)
    if m.name in ('leather', 'papyrus'):
        i = t.nodes.new('ShaderNodeObjectInfo')
        t.links.new(i.outputs['Color'], b.inputs['Base Color'])
    t.links.new(g.outputs['Backfacing'], x.inputs[0]); t.links.new(b.outputs[0], x.inputs[1]); t.links.new(e.outputs[0], x.inputs[2]); t.links.new(x.outputs[0], o.inputs[0])
layout = json.loads((OUT / 'layout.json').read_text())
for name, turns in layout['turns'].items():
    for t in turns:
        o = bpy.data.objects.new('copy', bpy.data.objects[name].data)
        o.rotation_euler = (0, 0, math.radians(t))
        sc.collection.objects.link(o)
    bpy.data.objects[name].hide_render = True
for k in ('books', 'scrolls'):
    for i in layout[k]:
        o = bpy.data.objects.new('i', bpy.data.objects[i['mesh']].data)
        x, y, z, w = i['quat']
        o.matrix_world = Matrix.LocRotScale(Vector(i['at']), Quaternion((w, x, y, z)), Vector(i['scale']))
        o.color = (*i['tint'], 1)
        sc.collection.objects.link(o)
for n in list(bpy.data.objects):
    if n.name.startswith(('Book', 'Scroll')) or n.name in ('Shell', 'Water'):
        n.hide_render = True
def light(kind, at, energy, size=1.0, colour=(1, 1, 1)):
    d = bpy.data.lights.new('l', kind); d.energy = energy; d.color = colour
    if kind == 'POINT': d.shadow_soft_size = size
    o = bpy.data.objects.new('l', d); o.location = at; sc.collection.objects.link(o)
light('POINT', (0, 0, 9), 2500, 1.5); light('POINT', (9.6, 0, 3.9), 60, .1, (1, .7, .4)); light('POINT', (5, 0, 2), 250, 1)
for t in layout['turns']['Lamp']:
    light('POINT', (8.6 * math.cos(math.radians(t)), 8.6 * math.sin(math.radians(t)), 3.6), 120, .3)
sc.render.engine = 'CYCLES'; sc.cycles.samples = 16; sc.cycles.use_denoising = True; sc.cycles.max_bounces = 4
p = bpy.context.preferences.addons['cycles'].preferences
p.compute_device_type = 'OPTIX'; p.get_devices()
for d in p.devices: d.use = d.type == 'OPTIX'
sc.cycles.device = 'GPU'; sc.render.use_persistent_data = True
sc.render.resolution_x, sc.render.resolution_y = 1100, 740
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); sc.collection.objects.link(cam); sc.camera = cam
for v in sys.argv[sys.argv.index('--') + 1:]:
    at, to, fov = VIEWS[v]
    cam.location = at; cam.rotation_euler = (Vector(to) - Vector(at)).to_track_quat('-Z', 'Y').to_euler(); cam.data.angle = math.radians(fov); cam.data.clip_start = .02
    sc.render.filepath = str(OUT / f'preview_{v}.png'); bpy.ops.render.render(write_still=True)
