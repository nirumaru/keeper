"""The world outside the library: land, sea, sky, plants and the lands of the Muses.

build.py runs this file inside itself, so everything defined there can be used here.
"""
import array

SEA = json.loads((ART / 'world' / 'places.json').read_text())['sea'] * 100
# Trees, and how thick their trunks are in centimetres
TREES = dict(FirChild=0, PineChild=0, Fir=16, Pine=17, Spruce=9, Larch=10, Broad=60, Ash=10, Holm=36, Olive=30, Cypress=24, Stone=38, Balsam=30)
GRASS = ('Turf', 'Tall', 'Flowers', 'Floor', 'Litter', 'Poppies')
BUSHES = ('Laurel', 'Myrtle', 'Briar', 'Fern', 'Broom', 'Lavender', 'Rose')
ROCKS = ('Boulder', 'Mossy', 'Crag', 'Log', 'Stump', 'Roots')


def sort(name):
    """What kind of thing a plant's name stands for: the family, from the tables above."""
    for table, kind in ((TREES, 'tree'), (GRASS, 'grass'), (BUSHES, 'bush'), (ROCKS, 'rock')):
        for k in table:
            if name.startswith(k):
                return kind
    return None


# ---------------------------------------------------------------- models

def shape_for_view(m, kind):
    """Nanite draws every model at the detail its size on screen deserves. These settings say what must survive the distance."""
    before = m.get_editor_property('nanite_settings')
    ns = before.copy()
    ns.set_editor_property('enabled', kind != 'sea')
    many = m.get_num_triangles(0)
    some = lambda share: (ns.set_editor_property('fallback_target', unreal.NaniteFallbackTarget.PERCENT_TRIANGLES), ns.set_editor_property('fallback_percent_triangles', share))
    if kind in ('tree', 'bush'):
        # Far crowns become little cubes of leaf, so woods stay thick to the horizon
        ns.set_editor_property('shape_preservation', unreal.NaniteShapePreservation.VOXELIZE)
        some(0.02)
    elif kind == 'grass':
        ns.set_editor_property('shape_preservation', unreal.NaniteShapePreservation.PRESERVE_AREA)
        some(0.05)
    elif kind == 'home':
        # People walk on this copy, so it keeps close to the true ground
        some(0.35)
    elif kind == 'near':
        some(0.12)
    elif kind == 'wall':
        some(0.05)
    elif kind == 'far':
        some(0.02)
    elif kind == 'solid':
        some(1.0 if many < 200000 else 0.4)
    # Every change builds the model again, so change only what differs
    if ns.export_text() != before.export_text():
        m.set_editor_property('nanite_settings', ns)


def land():
    """Imports the land's tiles, the plants and the buildings."""
    for source, folder in (('land', 'Land'), ('plants', 'Plants'), ('lands/mesh', 'Lands')):
        files = [f for f in sorted((ART / source).glob('*.glb')) if wanted(f)]
        for i in range(0, len(files), 4):
            tasks(files[i:i + 4], f'/Game/{folder}', importer(tangents=folder != 'Land'))
            unreal.SystemLibrary.collect_garbage()
        say(f'{folder}: {len(files)} models')


SLOTS = {'fall': 'M_Fall', 'brook': 'M_Brook', 'plume': 'M_Plume', 'mist': 'M_Mist', 'gull': 'M_Bird', 'flame': 'M_Flame', 'fire': 'M_Fire', 'water': 'M_Water', 'pool': 'M_Water', 'land': 'M_Land', 'sea': 'M_Sea'}


def dressing():
    """Gives the imported models their materials, detail settings and collision. A step of its own, since it needs much memory."""
    for source, folder in (('land', 'Land'), ('plants', 'Plants'), ('lands/mesh', 'Lands')):
        files = [f for f in sorted((ART / source).glob('*.glb')) if wanted(f)]
        for n, f in enumerate(files):
            if n % 4 == 0 or f.stat().st_size > 2e7:
                unreal.SystemLibrary.collect_garbage()
            m = mesh(f.stem, folder)
            kind = ('sea' if f.stem in ('Sea', 'DancePool', 'Beacon', 'Gulls') or f.stem.startswith(('Fall_', 'Brook_')) else
                    'home' if '_home_' in f.stem else 'wall' if f.stem.startswith('Cliff_') else 'near' if '_near_' in f.stem else 'far') if source == 'land' or f.stem in ('DancePool', 'Beacon', 'Gulls') else {'rock': 'solid', None: 'solid'}.get(sort(f.stem), sort(f.stem)) if source == 'plants' else 'solid'
            shape_for_view(m, kind)
            body = m.get_editor_property('body_setup')
            if kind in ('tree', 'bush', 'grass'):
                # Only the trunk stops you
                meshes_tool = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
                meshes_tool.remove_collisions(m)
                meshes_tool.add_simple_collisions(m, unreal.ScriptCollisionShapeType.CAPSULE)
                body = m.get_editor_property('body_setup')
                agg = body.get_editor_property('agg_geom')
                caps = agg.get_editor_property('sphyl_elems')
                c = caps[0]
                thick = max(next((v for k, v in TREES.items() if f.stem.startswith(k)), 0), 2)
                for k, v in dict(center=unreal.Vector(0, 0, 110), radius=thick, length=260, rotation=unreal.Rotator()).items():
                    c.set_editor_property(k, v)
                caps[0] = c
                agg.set_editor_property('sphyl_elems', caps)
                body.set_editor_property('agg_geom', agg)
                body.set_editor_property('collision_trace_flag', unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AS_COMPLEX)
            elif body:
                body.set_editor_property('collision_trace_flag', unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
            # Last, because working on the collision can lose them
            for i, s in enumerate(m.get_editor_property('static_materials')):
                slot = str(s.get_editor_property('material_slot_name'))
                path = '/Game/Materials/' + SLOTS.get(slot, f'MI_{slot}')
                if not lib.does_asset_exist(path):
                    raise RuntimeError(f'{f.stem} wants {path}')
                have = s.get_editor_property('material_interface')
                # Each change builds the model again
                if not have or not have.get_path_name().startswith(path + '.'):
                    m.set_material(i, lib.load_asset(path))
            if any(not s.get_editor_property('material_interface').get_path_name().startswith('/Game/') for s in m.get_editor_property('static_materials')):
                raise RuntimeError(f'{f.stem} lost its materials')
            lib.save_loaded_asset(m)
        say(f'{folder} dressed')


# ---------------------------------------------------------------- materials

def scenery():
    """Materials for the land, the sea, the plants and the air."""
    noise = '''
struct N { float h(float2 p) { p = frac(p * float2(0.1031, 0.1030)); p += dot(p, p.yx + 33.33); return frac((p.x + p.y) * p.x); }
  float v(float2 p) { float2 i = floor(p), f = frac(p); f = f * f * (3 - 2 * f); return lerp(lerp(h(i), h(i + float2(1, 0)), f.x), lerp(h(i + float2(0, 1)), h(i + 1), f.x), f.y); }
  float f(float2 p) { float s = 0, a = 0.5; for (int i = 0; i < 4; i++) { s += a * v(p); p = mul(p, float2x2(1.6, 1.2, -1.2, 1.6)); a *= 0.5; } return s / 0.9375; } } n;
'''
    # What the lake's surface, its bed and the view from below must agree on. Metres and seconds
    lake = noise.replace('} n;', '''  // The slow lift and fall of the whole surface, which makes the edge creep up the stones and back
  float tide(float2 p, float t) { return (0.040 * sin(t * 0.85 + v(p / 43.0) * 10.0) + 0.022 * sin(t * 1.55 + v(p / 21.0 + 5.0) * 12.0)) * smoothstep(1500.0, 700.0, length(p)); }
  // Bright nets of light, where ripples focus the sun
  float net(float2 p, float t) { float2 i = p; float c = 0; for (int k = 0; k < 4; k++) { float q = t * (1.0 - 2.7 / (k + 2.0)); i = p + float2(cos(q - i.x) + sin(q + i.y), sin(q - i.y) + cos(q + i.x)); c += 1.0 / length(float2(p.x / (sin(i.x + q) * 200.0), p.y / (cos(i.y + q) * 200.0))); } c = 1.17 - pow(abs(c / 4.0), 1.4); return saturate(pow(abs(c), 8.0)); }
  // Distance to the nearest joint between bubbles
  float lace(float2 p) { p += (float2(f(p * 1.7), f(p * 1.7 + 19.0)) - 0.5) * 1.5; float2 i = floor(p), f = frac(p); float a = 9, b = 9; for (int y = -1; y < 2; y++) for (int x = -1; x < 2; x++) { float2 o = float2(x, y), q = o + float2(h(i + o), h(i + o + 37.7)) - f; float d = dot(q, q); if (d < a) { b = a; a = d; } else if (d < b) b = d; } return sqrt(b) - sqrt(a); } } n;''')
    g = Graph('M_Land')
    P = g.code('return LWCToFloat(W) * 0.01;', 3, W=g.node('WorldPosition'))
    N = g.node('VertexNormalWS')
    far = g.node('Distance', {'A': g.node('WorldPosition'), 'B': g.node('CameraPositionWS')})
    square = lambda wide: g.code(f'return P.xy / {wide} + 0.5;', 2, P=P)
    across = dict(home=1536.0, near=6144.0, mid=24576.0, far=98304.0)
    # x wet, y path, z woods, w meadow
    M4 = [(g.tex(f'M{k}', f'land_{k}_M', square(w), 'M'), 'RGBA') for k, w in across.items()]
    pick = 'float r = max(abs(P.x), abs(P.y)); '
    marks = g.code(pick + 'float4 a = lerp(H, A, smoothstep(700, 760, r)); a = lerp(a, B, smoothstep(2850, 3040, r)); return lerp(a, C, smoothstep(11300, 12200, r));', 4, P=P, H=M4[0], A=M4[1], B=M4[2], C=M4[3])
    C3 = [(g.tex(f'C{k}', f'land_{k}_C', square(across[k])), 'RGB') for k in ('near', 'mid', 'far')]
    # The aerial photograph
    photo = g.code(pick + 'float3 a = lerp(A, B, smoothstep(2850, 3040, r)); return lerp(a, C, smoothstep(11300, 12200, r));', 3, P=P, A=C3[0], B=C3[1], C=C3[2])
    # How much of each ground: x rock, y path, z shore, w snow
    sea = SEA / 100
    height = f'float up = P.z + dot(P.xy, P.xy) / 12742000.0 + {-sea};'
    kinds = g.code(noise + height + """
float a = n.f(P.xy / 37.0), b = n.f(P.xy / 4.3), c = n.f(P.xy / 410.0);
float rock = smoothstep(0.80, 0.62, V.z + (a - 0.5) * 0.18 + (b - 0.5) * 0.12);
float pale = dot(F, float3(0.3, 0.5, 0.2)), leafy = F.g * 2.0 - F.r - F.b;
rock = max(rock, smoothstep(0.16, 0.30, pale) * smoothstep(0.05, 0.0, leafy) * smoothstep(60, 200, up) * 0.95);
float shore = smoothstep(1.5, 0.5, up + (a - 0.5) * 1.6 + (b - 0.5) * 0.5) * (1 - rock * 0.7);
float path = saturate(M.y * 1.25 - (b - 0.35) * 0.6) * smoothstep(0.12, 0.35, M.y);
float snow = smoothstep(1750, 2300, up + (c - 0.5) * 900 + (a - 0.5) * 160) * smoothstep(0.45, 0.70, V.z + (a - 0.5) * 0.25);
return float4(rock, path, max(shore, smoothstep(0.35, 0.8, M.x + (b - 0.5) * 0.5) * (1 - rock)), snow);""", 4, P=P, V=N, M=marks, F=photo)
    flat = lambda metres, turn=0.0: g.code(f'float2 p = P.xy / {metres}; return float2(p.x * {math.cos(turn)} - p.y * {math.sin(turn)}, p.x * {math.sin(turn)} + p.y * {math.cos(turn)});', 2, P=P)
    pins = dict(C='C', N='N', R='R')
    grab = lambda label, name, uv: [(g.tex(f'{label}{k}', f'g_{name}_{k}', uv, k), 'RGB') for k in 'CNR']
    turf, litter, moss = grab('Turf', 'grass_path_2', flat(2.6)), grab('Litter', 'forrest_ground_01', flat(3.0)), grab('Leaves', 'leaves_forest_ground', flat(2.4, 0.9))
    path, pebble = grab('Path', 'rocky_trail', flat(2.8)), grab('Pebble', 'ganges_river_pebbles', flat(2.4))
    wild = grab('Wild', 'rocky_terrain_02', flat(9.0, 0.5))
    side = lambda metres: g.code(f'float3 a = abs(V); return a.z > 0.75 ? P.xy / {metres} : a.x > a.y ? float2(P.y, -P.z) / {metres} : float2(P.x, -P.z) / {metres};', 2, P=P, V=N)
    crag = grab('Crag', 'rock_face_03', side(7.0))
    # The same granite, large and stood on end so its cracks run upright, taken from two places and mixed in patches so nothing repeats
    upright = lambda metres, ox, oy: g.code(noise + f'float3 a = abs(V); float2 w = float2(n.v(P.yz / 160.0 + P.x / 210.0), n.v(P.xz / 180.0 + 7.0)) * 0.45; return (a.z > 0.75 ? P.yx / {metres} : a.x > a.y ? float2(P.z, P.y) / {metres} : float2(P.z, P.x) / {metres}) + w + float2({ox}, {oy});', 2, P=P, V=N)
    face, other = grab('Face', 'rock_face_03', upright(37.0, 0, 0)), grab('Other', 'rock_face_03', upright(61.0, 0.37, 0.61))
    patch = g.code(noise + 'return smoothstep(0.40, 0.60, n.f(P.xy / 47.0 + P.z / 31.0));', 1, P=P)
    face = [g.code('return lerp(A, B, S);', 3, A=a, B=b, S=patch) for a, b in zip(face, other)]
    second = grab('Turfy', 'grass_path_2', flat(4.3, 1.1))
    turf = [g.code('return lerp(A, B, S);', 3, A=a, B=b, S=g.code(noise + 'return smoothstep(0.35, 0.65, n.f(P.xy / 5.3 + 3.0));', 1, P=P)) for a, b in zip(turf, second)]
    snow = grab('Snow', 'snow_02', flat(5.0))
    colour = g.code(lake + height + """
float near = saturate(1.0 - D / 14000.0), close = smoothstep(90000.0, 25000.0, D);
float a = n.f(P.xy / 63.0), b = n.f(P.xy / 240.0 + 9.0), c = n.f(P.xy / 7.0);
// Grass: the photograph's own hue, made a little greener, with blades and earth showing up close
float3 field = lerp(float3(0.070, 0.105, 0.030), float3(0.150, 0.150, 0.062), saturate((a * 0.6 + b * 0.8 - 0.45) * 1.8));
float3 g0 = lerp(T / float3(0.292, 0.239, 0.139), 1.0, 0.25) * field;
g0 = lerp(g0, E * float3(0.60, 0.62, 0.55), smoothstep(0.62, 0.78, c) * 0.35 * near);
// Woods: needles and leaves
float3 w0 = lerp(L * float3(0.34, 0.31, 0.30), Q * float3(0.62, 0.72, 0.8), smoothstep(0.35, 0.65, n.f(P.xy / 3.1 + 5.0)));
w0 = lerp(w0, float3(0.045, 0.062, 0.018) * (0.6 + 0.9 * T.g / 0.239), smoothstep(0.45, 0.75, n.f(P.xy / 9.0 + 3.0)) * 0.7);
float3 ground = lerp(g0, w0, smoothstep(0.25, 0.6, M.z + (c - 0.5) * 0.3));
ground = lerp(F * float3(0.80, 0.86, 0.72), ground, close * step(length(P.xy), 2600.0));
// Granite: pale and warm, streaked dark where water runs down it
float3 h = normalize(float3(V.x, V.y, 0.0001)); float turn = smoothstep(0.25, 0.75, h.x * h.x);
float wall = smoothstep(0.62, 0.30, V.z);
#define SIDE(U, W, O) lerp(n.f(float2(P.x / U + O, P.z / W)), n.f(float2(P.y / U + O + 17.0, P.z / W)), turn)
float streak = SIDE(9.0, 210.0, 0.0), wide = SIDE(55.0, 260.0, 3.0), patchy = SIDE(38.0, 44.0, 11.0);
float fc = dot(CF, float3(0.33, 0.33, 0.33)) / 0.156, cc = dot(CR, float3(0.33, 0.33, 0.33)) / 0.156;
float3 stone = lerp(float3(0.37, 0.355, 0.33), float3(0.46, 0.415, 0.345), patchy);
stone = lerp(stone, float3(0.40, 0.305, 0.215), smoothstep(0.60, 0.80, wide) * 0.55 * wall);
stone *= lerp(1.0, 0.42, smoothstep(0.52, 0.74, streak) * smoothstep(0.35, 0.6, wide) * wall);
stone *= lerp(1.0, clamp(fc, 0.35, 1.7), 0.55) * lerp(1.0, clamp(cc, 0.3, 1.8), 0.25 + 0.5 * near);
stone = lerp(lerp(stone, F * 1.05, 0.55 * (1.0 - close)), stone, wall);
// Moss and small green things hold on where it is not too steep
stone = lerp(stone, g0 * 0.8, smoothstep(0.55, 0.85, V.z + (patchy - 0.5) * 0.4) * 0.55 * smoothstep(900.0, 300.0, up));
float3 o = lerp(ground, stone, K.x);
o = lerp(o, E * float3(0.82, 0.86, 0.86), K.y);
o = lerp(o, S * lerp(float3(0.75, 0.75, 0.72), float3(1.15, 1.12, 1.05), a), K.z);
float t = n.tide(P.xy, T2), low = t - up;
// Wet stone is darker, and stays so for a while after each wave
o *= lerp(0.40, 1.0, smoothstep(0.02, 0.22, up - 0.05 + (n.f(P.xy / 0.9) - 0.5) * 0.10));
// Farther down, silt covers the stones
o = lerp(o, float3(0.105, 0.100, 0.080) * (0.8 + 0.4 * a), smoothstep(1.2, 4.5, low + (b - 0.5) * 1.5));
// Sunlight dances on the lake bed, and fades with depth
if (low > 0.0 && low < 14.0) { float2 q = P.xy + float2(0.3, 0.2) * low; float c = n.net(q * 1.55, T2 * 0.75) + 0.6 * n.net(q * 0.72 + 3.0, T2 * 0.55);
  o *= 1.0 + (c * 3.2 - 0.25) * smoothstep(0.03, 0.5, low) * exp(-low * 0.34) * saturate(1.3 - D / 7000.0); }
return lerp(o, SN * 2.0, K.w);""", 3, T2=g.node('Time'), P=P, V=N, D=far, M=marks, K=kinds, F=photo, T=turf[0], L=litter[0], Q=moss[0], E=path[0], S=pebble[0], CR=crag[0], CF=face[0], SN=snow[0])
    normal = g.code(height + """ float near = saturate(1.0 - D / 16000.0) * smoothstep(-4.0, -1.0, up);
float3 t = lerp(T, normalize(L + Q), smoothstep(0.25, 0.6, M.z)); t = lerp(lerp(t, E, K.y), S, K.z);
float3 a = normalize(V + float3(t.xy * 1.1 * near, 0));
float3 v = abs(V); float2 q = CR.xy * 1.2 * saturate(1.0 - D / 40000.0) + CF.yx * float2(1.1, -1.1) * saturate(1.0 - D / 200000.0);
float3 b = v.z > 0.75 ? normalize(V + float3(q, 0)) : normalize(V + (v.x > v.y ? float3(0, q.x, -q.y) : float3(q.x, 0, -q.y)));
return normalize(lerp(lerp(a, b, K.x), V, K.w * 0.8));""", 3, P=P, V=N, D=far, K=kinds, M=marks, T=turf[1], L=litter[1], Q=moss[1], E=path[1], S=pebble[1], CR=crag[1], CF=face[1])
    rough = g.code(height + ' float r = lerp(lerp(lerp(0.94, 0.80, K.x), E.g, K.y), S.g, K.z); r = lerp(r, 0.62, K.w); return clamp(r * lerp(0.28, 1.15, max(smoothstep(0.02, 0.24, up), smoothstep(-0.05, -0.35, up))), 0.16, 1);', 1, P=P, K=kinds, E=path[2], S=pebble[2])
    ao = g.code('float g = lerp(T.r, L.r, M.z); return lerp(lerp(g, C.r * lerp(0.6, 1.0, B.r), K.x), E.r, K.y);', 1, T=turf[2], L=litter[2], C=crag[2], B=face[2], E=path[2], K=kinds, M=marks)
    g.out(BASE_COLOR=colour, NORMAL=normal, ROUGHNESS=rough, AMBIENT_OCCLUSION=ao, SPECULAR=g.node('Constant', r=0.32))
    g.done(tangent_space_normal=False, used_with_nanite=True)

    # The sea: long swell and small chop, clear over the shallows, foam where it meets the land
    g = Graph('M_Sea')
    P = g.code('return LWCToFloat(W) * 0.01;', 3, W=g.node('WorldPosition'))
    t, far = g.node('Time'), g.node('Distance', {'A': g.node('WorldPosition'), 'B': g.node('CameraPositionWS')})
    d0, d1, d2 = (g.tex(f'Depth{k}', f'depth_{k}_H', g.code(f'return P.xy / {w} + 0.5;', 2, P=P), 'H') for k, w in (('near', 6144.0), ('mid', 24576.0), ('home', 1536.0)))
    deep = g.code('float r = max(abs(P.x), abs(P.y)); float a = lerp(lerp(H, A, smoothstep(700, 760, r)), B, smoothstep(2850, 3040, r)) * 60.0 - 40.0; return lerp(-a, 40.0, smoothstep(11000, 12000, r));', 1, P=P, A=(d0, 'R'), B=(d1, 'R'), H=(d2, 'R'))
    normal = g.code(noise + '''float2 p = P.xy, d = 0; float foot = D * 0.01 * 0.0011;
float gust = 0.55 + 0.9 * n.f(p / 310.0 + T * 0.01);
for (int i = 0; i < 26; i++) {
  float len = 15.0 * pow(0.80, i), k = 6.2832 / len, a = 0.6 + sin(i * 12.9898) * 1.25 * (0.35 + i * 0.03);
  float2 w = float2(cos(a), sin(a));
  float2 bend = (float2(n.v(p / (len * 3.1) + i), n.v(p / (len * 3.1) + 40 + i)) - 0.5) * len * 0.9;
  float keep = saturate(len / max(foot * 14.0, 1e-4) - 0.6);
  d += w * cos(dot(p + bend, w) * k + T * sqrt(9.8 * k) + i * 2.1) * 0.0135 * keep * (i < 4 ? 0.8 : gust);
}
return normalize(float3(-d, 1.0));''', 3, P=P, T=t, D=far)
    foam = g.code(lake + '''if (H > 1.6 || D > 60000.0) return 0;
float t = n.tide(P.xy, T), low = H + t;                      // water standing here now
float2 drift = float2(n.v(P.xy / 3.1 + T * 0.07), n.v(P.xy / 3.1 + 40.0 - T * 0.06)) * 0.9;
float big = n.lace(P.xy / 0.34 + drift), small = n.lace(P.xy / 0.13 + drift * 2.3), patchy = n.f(P.xy / 2.7 + T * 0.03);
float torn = n.f(P.xy * 2.3 + 11.0), web = max(smoothstep(0.02 + 0.13 * torn, 0.0, big), 0.75 * smoothstep(0.17 * torn, 0.0, small) * smoothstep(0.35, 0.65, patchy)) * smoothstep(0.25, 0.55, torn + 0.15);
// A bright thread where the water ends, and older foam it has left behind
float edge = smoothstep(0.034, 0.004, low) * smoothstep(0.30, 0.62, patchy * 0.6 + torn * 0.45) * 0.8;
float roll = 0.5 + 0.5 * sin(H * 16.0 + T * 0.85 + n.v(P.xy / 43.0) * 10.0);
float left = web * smoothstep(0.42, 0.04, low) * smoothstep(0.42, 0.72, patchy * 0.7 + roll * 0.4);
return saturate(edge + left * 0.75) * smoothstep(60000.0, 15000.0, D);''', 1, P=P, T=t, H=deep, D=far)
    # Waves too small to see from afar still scatter the light
    rough = g.code('return lerp(lerp(0.025, 0.17, saturate(pow(D / 900000.0, 0.5))), 0.6, F);', 1, D=far, F=foam)
    g.node('SingleLayerWaterMaterialOutput', {'ScatteringCoefficients': g.vector('Scatter', (0.000009, 0.000044, 0.000056)), 'AbsorptionCoefficients': g.vector('Absorb', (0.0036, 0.00086, 0.00064))})
    g.out(BASE_COLOR=g.node('Constant3Vector', constant=unreal.LinearColor(0.75, 0.80, 0.82, 1)), ROUGHNESS=rough, SPECULAR=g.node('Constant', r=0.255), NORMAL=normal, OPACITY=foam,
          WORLD_POSITION_OFFSET=g.code(lake + 'return float3(0, 0, n.tide(LWCToFloat(W).xy * 0.01, T) * 100.0);', 3, W=g.node('WorldPosition', world_position_shader_offset=unreal.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS), T=t))
    g.done(shading_model=unreal.MaterialShadingModel.MSM_SINGLE_LAYER_WATER, tangent_space_normal=False)

    # What the eye sees with the head under water: it dims and turns green with distance, shafts of sun lean down through it,
    # and the surface is a bright round window with a mirror all about it
    g = Graph('M_Under')
    seen = lambda k: g.node('SceneTexture', scene_texture_id=getattr(unreal.SceneTextureId, k))
    under = g.code(lake + '''float3 cam = LWCToFloat(C), v = normalize(LWCToFloat(W) - cam); cam *= 0.01;
float still = ''' + str(sea) + ''' - dot(cam.xy, cam.xy) / 12742000.0, t = n.tide(cam.xy, T);
float4 dry = SceneTextureLookup(ViewportUVToSceneTextureUV(U, 14), 14, false);
// The waterline crosses the picture where the glass itself dips under
if (cam.z + v.z * 0.10 > still + t) return dry.rgb;
float low = max(still + t - cam.z, 0.02), z = SceneTextureLookup(ViewportUVToSceneTextureUV(U, 1), 1, false).r * 0.01;
float d = min(z / max(dot(v, LWCToFloat(F)), 0.05), 5000.0), top = v.z > 0.002 ? low / v.z : 1e6;
float2 bend = float2(n.v(U * 7.0 + T * 0.35), n.v(U * 7.0 + 30.0 - T * 0.31)) - 0.5;
float3 deep = float3(0.020, 0.105, 0.118) * exp(-low * 0.055) * 1.45;
float3 c; float far = min(d, top);
if (d > top) {
  float2 s = cam.xy + v.xy * top; float2 e = float2(0.12, 0); float soft = 1.0 / (1.0 + top * 0.05);
  #define LIFT(q) (n.f((q) / 1.9 + T * 0.23) * 0.20 + n.f((q) / 0.55 - T * 0.31) * 0.055)
  float2 tilt = float2(LIFT(s + e.xy) - LIFT(s - e.xy), LIFT(s + e.yx) - LIFT(s - e.yx)) / 0.24 * soft;
  float3 up = normalize(float3(-tilt, 1)); float cosi = saturate(dot(v, up)), k = 1.0 - 1.7769 * (1.0 - cosi * cosi);
  float shine = saturate(0.02 + 0.98 * pow(1.0 - sqrt(saturate(k)), 3.0));
  float3 sky = SceneTextureLookup(ViewportUVToSceneTextureUV(clamp(U + tilt * float2(0.10, -0.10), 0.002, 0.998), 14), 14, false).rgb;
  float3 back = deep * (1.15 + 1.3 * saturate(tilt.x * 1.5 + 0.2)) + float3(0.02, 0.05, 0.045) * pow(n.net(s * 0.9, T), 2);
  c = lerp(sky, back, shine);
} else c = SceneTextureLookup(ViewportUVToSceneTextureUV(clamp(U + bend * 0.006 * saturate(d * 0.3), 0.002, 0.998), 14), 14, false).rgb;
c = c * exp(-float3(0.30, 0.075, 0.062) * far) + deep * (1.0 - exp(-far * 0.085));
// Shafts of light: how brightly the surface shone above each point along the way
float2 lean = float2(-0.08, 0.63); float3 ray = 0; float step_ = min(far, 26.0) / 14.0, j = frac(52.98 * frac(dot(floor(U * 1400.0), float2(0.0671, 0.00584))) + T * 7.3);
for (int i = 0; i < 14; i++) { float a = (i + j) * step_; float3 q = cam + v * a; float h_ = max(still - q.z, 0); float b = n.net((q.xy + lean * h_) * 0.55, T * 0.6); ray += b * exp(-a * 0.10 - h_ * 0.05); }
return c + ray * step_ * float3(0.030, 0.085, 0.080) * 0.55;''', 3, C=g.node('CameraPositionWS'), W=g.node('WorldPosition'), F=g.code('return View.ViewForward;', 3), U=(g.node('ScreenPosition'), 'ViewportUV'), T=g.node('Time'), A=(seen('PPI_POST_PROCESS_INPUT0'), 'Color'), B=(seen('PPI_SCENE_DEPTH'), 'Color'))
    g.out(EMISSIVE_COLOR=under)
    g.done(material_domain=unreal.MaterialDomain.MD_POST_PROCESS, blendable_location=unreal.BlendableLocation.BL_SCENE_COLOR_BEFORE_DOF)

    # Leaves, blades and petals. The first coordinates hold a random number and the sway, the second the depth in the crown
    g = Graph('M_Foliage')
    a, b = g.node('TextureCoordinate'), g.node('TextureCoordinate', coordinate_index=1)
    own = g.node('PerInstanceRandom')
    colour = g.code('''float3 c = lerp(A, B, saturate(U.x * 0.75 + (R - 0.5) * 0.7 * V + 0.12));
c *= lerp(0.35, 1.0, D.y) * lerp(0.82, 1.18, frac(R * 7.31)) * lerp(0.85, 1.1, D.x);
return S > 0 ? c : lerp(c, dot(c, 0.4) * float3(1.25, 1.35, 1.1), K);''', 3, U=a, D=b, R=own, A=g.vector('ColourA', (0.05, 0.09, 0.02)), B=g.vector('ColourB', (0.10, 0.14, 0.04)), S=g.node('TwoSidedSign'), K=g.scalar('Silver', 0.3), V=g.scalar('Vary', 1.0))
    through = g.code('return C * T * lerp(0.3, 1.0, D.y);', 3, C=colour, T=g.vector('Through', (1.1, 1.25, 0.4)), D=b)
    wind = g.code('''float2 at = O.xy * 0.01; float ph = dot(at, float2(0.071, 0.043));
float gust = 0.55 + 0.45 * sin(T * 0.55 - ph * 1.7) + 0.25 * sin(T * 0.23 - ph * 0.6);
float sway = sin(T * 1.35 + ph * 6.0 + R * 6.28) * 0.6 + sin(T * 2.3 + R * 11.0) * 0.3 + 0.7;
float s = U.y * U.y;
float3 o = float3(0.82, -0.57, 0) * sway * gust * s * B;
float f = T * 6.0 + U.x * 40.0 + dot(P.xyz, 0.013);
o += float3(sin(f), cos(f * 1.13), sin(f * 0.83)) * F * gust * U.y;
o.z -= s * gust * B * 0.22;
return o;''', 3, U=a, T=g.node('Time'), R=own, O=g.node('ObjectPositionWS'), P=g.node('WorldPosition'), B=g.scalar('Bend', 9.0), F=g.scalar('Flutter', 0.6))
    g.out(BASE_COLOR=colour, SUBSURFACE_COLOR=through, ROUGHNESS=g.scalar('Rough', 0.62), SPECULAR=g.node('Constant', r=0.3), WORLD_POSITION_OFFSET=wind)
    leaf = g.done(shading_model=unreal.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE, two_sided=True, used_with_nanite=True, used_with_instanced_static_meshes=True, used_with_voxels=True)
    for name, ca, cb, silver, bend, flutter, through in (
            ('cypress', (0.026, 0.050, 0.014), (0.052, 0.080, 0.022), 0.0, 10, 0.25, (0.7, 0.9, 0.3)), ('pine', (0.040, 0.080, 0.018), (0.090, 0.130, 0.032), 0.0, 12, 0.5, (0.9, 1.1, 0.35)),
            ('oak', (0.050, 0.085, 0.016), (0.115, 0.145, 0.032), 0.25, 9, 0.9, (1.2, 1.35, 0.35)), ('olive', (0.085, 0.110, 0.050), (0.170, 0.185, 0.100), 0.9, 6, 0.8, (0.9, 1.0, 0.5)),
            ('fir', (0.024, 0.052, 0.020), (0.050, 0.085, 0.034), 0.1, 14, 0.2, (0.6, 0.8, 0.3)), ('bush', (0.055, 0.082, 0.022), (0.125, 0.140, 0.045), 0.3, 4, 0.5, (1.0, 1.2, 0.35)),
            ('sage', (0.150, 0.175, 0.105), (0.230, 0.245, 0.155), 0.2, 6, 0.2, (0.8, 0.9, 0.5)), ('grass', (0.075, 0.130, 0.024), (0.185, 0.215, 0.058), 0.0, 9, 0.2, (1.2, 1.3, 0.4)),
            ('hay', (0.250, 0.205, 0.085), (0.420, 0.335, 0.150), 0.0, 13, 0.2, (1.1, 1.0, 0.5)), ('gold_flower', (0.72, 0.42, 0.015), (0.90, 0.62, 0.030), 0.0, 9, 0.3, (1.0, 0.9, 0.3)),
            ('violet_flower', (0.170, 0.085, 0.420), (0.300, 0.170, 0.600), 0.0, 9, 0.3, (0.9, 0.7, 1.2)), ('white_flower', (0.75, 0.74, 0.68), (0.88, 0.87, 0.84), 0.0, 9, 0.2, (0.8, 0.85, 0.7)),
            ('red_flower', (0.58, 0.014, 0.006), (0.80, 0.045, 0.012), 0.0, 9, 0.4, (1.3, 0.5, 0.3)), ('rose_flower', (0.46, 0.020, 0.045), (0.86, 0.40, 0.42), 0.0, 4, 0.2, (1.0, 0.6, 0.6)), ('soil_flower', (0.02, 0.016, 0.014), (0.03, 0.02, 0.02), 0.0, 9, 0.2, (0.2, 0.2, 0.2))):
        instance(f'MI_{name}', leaf, dict(Silver=silver, Bend=bend, Flutter=flutter, Rough=0.7 if name in ('pine', 'fir', 'cypress') else 0.58), dict(ColourA=ca, ColourB=cb, Through=through))

    # Scanned plants. The first coordinates place their pictures; the second hold the sway and a random number
    wind = """float2 at = O.xy * 0.01; float ph = dot(at, float2(0.071, 0.043));
float gust = 0.55 + 0.45 * sin(T * 0.55 - ph * 1.7) + 0.25 * sin(T * 0.23 - ph * 0.6);
float sway = sin(T * 1.35 + ph * 6.0 + R * 6.28) * 0.6 + sin(T * 2.3 + R * 11.0) * 0.3 + 0.7;
float s = U.x * U.x;
float3 o = float3(0.82, -0.57, 0) * sway * gust * s * B;
float f = T * 5.0 + U.y * 40.0 + dot(P.xyz, 0.011);
o += float3(sin(f), cos(f * 1.13), sin(f * 0.83)) * F * gust * U.x;
o.z -= s * gust * B * 0.22;
return o;"""
    for name, soft in (('M_ScanLeaf', True), ('M_ScanWood', False)):
        g = Graph(name)
        uv, u1, own = g.node('TextureCoordinate'), g.node('TextureCoordinate', coordinate_index=1), g.node('PerInstanceRandom')
        c, n_, r_ = g.tex('Colour', 's_fern_02_C', uv), g.tex('Normal', 's_fern_02_N', uv, 'N'), g.tex('Mask', 's_fern_02_R', uv, 'R')
        colour = g.code("""float k = frac(R * 7.31), q = frac(U.y * 5.7 + R * 3.1);
float3 t = lerp(A, B, saturate(k * 0.75 + (q - 0.5) * 0.5 + 0.1));
float l = dot(C, float3(0.3, 0.6, 0.1));
return lerp(C, l * float3(1.3, 1.1, 0.5), S) * t * lerp(0.80, 1.18, q);""", 3, C=(c, 'RGB'), U=u1, R=own, A=g.vector('TintA', (1, 1, 1)), B=g.vector('TintB', (1, 1, 1)), S=g.scalar('Bleach', 0))
        move = g.code(wind, 3, U=u1, T=g.node('Time'), R=own, O=g.node('ObjectPositionWS'), P=g.node('WorldPosition'), B=g.scalar('Bend', 10.0), F=g.scalar('Flutter', 0.6 if soft else 0.0))
        rough = g.code('return clamp(M.g * K, 0.25, 1);', 1, M=(r_, 'RGB'), K=g.scalar('RoughTimes', 1.0))
        g.out(BASE_COLOR=colour, ROUGHNESS=rough, NORMAL=(n_, 'RGB'), AMBIENT_OCCLUSION=(r_, 'R'), SPECULAR=g.node('Constant', r=0.3), WORLD_POSITION_OFFSET=move)
        if soft:
            g.out(SUBSURFACE_COLOR=g.code('return C * T;', 3, C=colour, T=g.vector('Through', (0.9, 1.1, 0.35))), OPACITY_MASK=(c, 'A'))
            g.done(shading_model=unreal.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE, blend_mode=unreal.BlendMode.BLEND_MASKED, opacity_mask_clip_value=0.36, two_sided=True, used_with_nanite=True, used_with_instanced_static_meshes=True, used_with_voxels=True)
        else:
            g.done(two_sided=True, used_with_nanite=True, used_with_instanced_static_meshes=True, used_with_voxels=True)
    leaf, wood = (lib.load_asset(f'/Game/Materials/{k}') for k in ('M_ScanLeaf', 'M_ScanWood'))
    one = (1, 1, 1)
    # Greens differ from tree to tree; each kind has two ends to its range
    tints = {'twig': ((0.85, 1.0, 0.75), (1.25, 1.35, 0.95)), 'leaves': ((0.80, 0.95, 0.70), (1.25, 1.25, 0.85)), 'grass': ((0.80, 1.0, 0.62), (1.30, 1.25, 0.80)), 'jacaranda': ((0.75, 0.95, 0.60), (1.30, 1.45, 0.75)), 'island': ((0.80, 0.90, 0.75), (1.10, 1.10, 0.95)), 'searsia': ((0.95, 1.15, 0.85), (1.6, 1.7, 1.1))}
    for f in sorted((ART / 'tex').glob('s_*_C.png')):
        k = f.stem[2:-2]
        soft = any(q in k for q in ('twig', 'leaves', 'fern', 'shrub', 'grass', 'celandine', 'dandelion', 'nettle', 'periwinkle', 'moss_01', 'weed', 'searsia'))
        a, b = next((v for q, v in reversed(tints.items()) if q in k), (one, one)) if soft else ((0.88, 0.88, 0.88), (1.10, 1.08, 1.05))
        low = any(q in k for q in ('fern', 'grass', 'celandine', 'dandelion', 'nettle', 'periwinkle', 'moss', 'weed', 'shrub'))
        rock = any(q in k for q in ('rock', 'boulder', 'mountain', 'cliff', 'stump', 'trunk_0', 'dead', 'dry_', 'bark_debris', 'root'))
        fade = 0
        if (stone := next((v for q, v in dict(boulder_01=2.0, boulder_02=2.6, boulder_05=0.95, mountainside=2.0, cliff_02=2.2, rock_07=1.8, rock_09=3.0, rock_face=1.7, rock_moss=2.8, root_cluster=1.5).items() if q in k), 0)):
            # Scans from red deserts and brown hills, brought to the pale grey of the valley's granite
            fade, a, b = 0.6 if 'moss' in k or 'root' in k else 0.85, tuple(stone * c for c in (0.70, 0.84, 1.62)), tuple(stone * c for c in (0.85, 0.99, 1.85))
        instance(f'MI_s_{k}', leaf if soft else wood, dict(Bleach=fade, Bend=0.0 if rock else 9.0 if low else 13.0, Flutter=(0.35 if low else 0.7) if soft else 0.0), dict(TintA=a, TintB=b), dict(Colour=f's_{k}_C', Normal=f's_{k}_N', Mask=f's_{k}_R'))
    for k, a, b in (('jacaranda_tree_leaves', (2.1, 1.15, 0.28), (3.0, 1.75, 0.40)), ('tree_small_02_leaves', (2.6, 1.50, 0.35), (3.4, 2.2, 0.55))):
        # The same trees in autumn
        instance(f'MI_s_{k}_gold', leaf, dict(Bend=13.0, Flutter=0.7, Bleach=0.75), dict(TintA=a, TintB=b, Through=(1.2, 0.8, 0.2)), dict(Colour=f's_{k}_C', Normal=f's_{k}_N', Mask=f's_{k}_R'))

    # Falling water: ropes of white that thin and part as they drop. The first coordinates: across, and metres fallen
    g = Graph('M_Fall')
    a, b, t = g.node('TextureCoordinate'), g.node('TextureCoordinate', coordinate_index=1), g.node('Time')
    veil = g.code(noise + """float d = U.y, tf = d < 50 ? sqrt(d / 4.9) : 3.19 + (d - 50) / 31.0;
float q = V.y * 40.0, u = U.x + (n.v(float2(d / 23.0, q)) - 0.5) * 0.10 * V.x;
float s = n.f(float2(u * 9.0 + q, (tf - T) * 1.1)) * 0.55 + n.f(float2(u * 26.0 - q, (tf - T) * 2.3)) * 0.35 + n.f(float2(u * 70.0 + q, (tf - T) * 5.0)) * 0.22;
float side = smoothstep(0.0, 0.22, U.x) * smoothstep(1.0, 0.78, U.x);
return step(""" + str(SEA) + """, LWCToFloat(Z).z) * saturate((s - lerp(0.36, 0.70, saturate(V.x * 1.9)) ) * 3.2) * side * smoothstep(1.0, 0.70, V.x) * lerp(1.0, 0.62, frac(V.y * 3.0 + 0.8));""", 1, Z=g.node('CameraPositionWS'), U=a, V=b, T=t)
    g.out(BASE_COLOR=g.code('return lerp(float3(0.62, 0.70, 0.74), float3(0.93, 0.95, 0.96), A);', 3, A=veil), OPACITY=g.code('return A * 0.42;', 1, A=veil), ROUGHNESS=g.node('Constant', r=0.75), SPECULAR=g.node('Constant', r=0.1), NORMAL=g.node('Constant3Vector', constant=unreal.LinearColor(0, 0, 1, 1)))
    g.done(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, two_sided=True, translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)

    # Comets of white water. Every card holds one parcel of water for a beat and hands it down to the next card
    uv = lambda k: g.node('TextureCoordinate', coordinate_index=k)
    g = Graph('M_Plume')
    a, b, c, e, t = uv(0), uv(1), uv(2), uv(3), g.node('Time')
    beat = 'float at = T / 0.42 + B.x * 17.0, part = frac(at), who = floor(at) - B.y; '
    veil = g.code(noise + beat + """float r1 = frac(sin(who * 12.99 + B.x * 78.2) * 4375.5), r2 = frac(sin(who * 39.35 + B.x * 11.1) * 2437.1);
float2 p = float2(A.x - 0.5, A.y); float deep = E.y, dry = step(""" + str(SEA) + """, LWCToFloat(Z).z);
// A ragged head with a long tail that streams up behind it
float tear = n.f(float2(p.x * 5.0 + r1 * 40.0, p.y * 1.7 + r2 * 40.0)) * 0.62 + n.f(float2(p.x * 17.0 + r2 * 40.0, p.y * 3.6 + r1 * 40.0)) * 0.42;
float side = smoothstep(0.5, 0.12, abs(p.x) * lerp(1.0, 1.35, p.y));
float along = smoothstep(0.0, 0.16, p.y) * smoothstep(1.0, 0.35, p.y);
// Water goes over the lip in pulses, and each keeps its shape all the way down
float pulse = n.f(float2(B.x * 5.0, (at - B.y) * 0.17)) * 0.65 + n.f(float2(B.x * 13.0, (at - B.y) * 0.41 + 20.0)) * 0.45;
float full = smoothstep(lerp(0.30, 0.42, deep), lerp(0.62, 0.74, deep), pulse);
float s = saturate((tear * (0.55 + 0.75 * side * along) - lerp(0.32, 0.39, deep) - r1 * 0.14) * 3.6);
return dry * s * side * along * lerp(0.03, 0.46, full) * lerp(0.35, 1.0, r2) * (1.0 - 0.65 * pow(abs(B.x * 2.0 - 1.0), 2.0)) * smoothstep(0.0, 0.02, deep);""", 1, Z=g.node('CameraPositionWS'), A=a, B=b, E=e, T=t)
    g.out(EMISSIVE_COLOR=g.code('return S * 0.22;', 3, S=g.node('SkyLightEnvMapSample', {'Direction': g.node('Constant3Vector', constant=unreal.LinearColor(0.2, 0.3, 0.93, 1)), 'Roughness': g.node('Constant', r=1.0)})), BASE_COLOR=g.node('Constant3Vector', constant=unreal.LinearColor(0.92, 0.94, 0.95, 1)), OPACITY=g.code('return A * F;', 1, A=veil, F=g.node('DepthFade', fade_distance_default=120.0)), ROUGHNESS=g.node('Constant', r=0.8), SPECULAR=g.node('Constant', r=0.1),
          WORLD_POSITION_OFFSET=g.code(beat + 'return float3(C.x, -C.y, E.x) * part * 100.0;', 3, B=b, C=c, E=e, T=t))
    g.done(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, two_sided=True, translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_SURFACE_PER_PIXEL_LIGHTING)

    # Mist: each puff is born at the foot of the fall, swells, drifts and thins away, and always faces you
    g = Graph('M_Mist')
    a, b, c, e, t = uv(0), uv(1), uv(2), uv(3), g.node('Time')
    age = 'float life = frac(T / B.y + B.x), who = floor(T / B.y + B.x) + B.x * 57.0; '
    puff = g.code(noise + age + """float2 p = A - 0.5; float turn = who * 2.4 + life * (frac(who * 0.37) - 0.5) * 1.6; p = float2(p.x * cos(turn) - p.y * sin(turn), p.x * sin(turn) + p.y * cos(turn));
float body = n.f(p * 3.2 + frac(who * 0.731) * 60.0 + life * 0.5) * 0.7 + n.f(p * 8.0 + frac(who * 0.317) * 60.0 - life * 0.8) * 0.3;
float round_ = smoothstep(0.5, 0.05, length(p));
return step(""" + str(SEA) + """, LWCToFloat(Z).z) * saturate((body - 0.30) * 1.9) * round_ * smoothstep(0.0, 0.12, life) * pow(1.0 - life, 1.4) * smoothstep(250.0, 1400.0, D) * 0.50;""", 1, A=a, B=b, T=t, D=g.node('PixelDepth'), Z=g.node('CameraPositionWS'))
    g.out(EMISSIVE_COLOR=g.code('return S * 0.22;', 3, S=g.node('SkyLightEnvMapSample', {'Direction': g.node('Constant3Vector', constant=unreal.LinearColor(0.2, 0.3, 0.93, 1)), 'Roughness': g.node('Constant', r=1.0)})), BASE_COLOR=g.node('Constant3Vector', constant=unreal.LinearColor(0.80, 0.95, 0.97, 1)), OPACITY=g.code('return A * F;', 1, A=puff, F=g.node('DepthFade', fade_distance_default=500.0)), ROUGHNESS=g.node('Constant', r=1.0), SPECULAR=g.node('Constant', r=0.0),
          WORLD_POSITION_OFFSET=g.code(age + """float2 k = A - 0.5; float size = E.y * (0.35 + 0.95 * sqrt(life));
float3 right = ResolvedView.ViewRight, up = ResolvedView.ViewUp;
float3 go = float3(C.x, -C.y, E.x) * life * B.y * float3(1, 1, 0.8);
return (go + (right * k.x + up * k.y) * size - float3(k.x, 0, k.y)) * 100.0;""", 3, A=a, B=b, C=c, E=e, T=t))
    g.done(blend_mode=unreal.BlendMode.BLEND_TRANSLUCENT, two_sided=True, translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_VOLUMETRIC_NON_DIRECTIONAL)

    # Mountain streams: clear over their stones where they rest, white where they tumble.
    # The first coordinates: across, and seconds under way; the second: how steep, and how churned; the third: half the width, and the speed
    g = Graph('M_Brook')
    a, b, c, t = uv(0), uv(1), uv(2), g.node('Time')
    flow = 'float2 p = float2((U.x - 0.5) * W.x * 2.0, U.y - T); float x = abs(U.x - 0.5) * 2.0; '
    foam = g.code(lake + flow + """float wild = saturate(V.x * 1.5 + V.y);
float big = n.f(float2(p.x * 1.1 + n.v(p * float2(0.4, 0.6)) * 1.6, p.y * 1.3)), fine = n.f(float2(p.x * 4.5, p.y * 3.6)), dash = n.f(float2(p.x * 9.0, p.y * 1.5 + 7.0));
float s = big * 0.55 + fine * 0.35 + dash * 0.20;
float grain = n.f(float2(p.x * 13.0, p.y * 9.0)), grit = n.v(float2(p.x * 41.0, p.y * 27.0));
float web = smoothstep(0.16 * fine, 0.0, n.lace(float2(p.x * 1.9, p.y * 1.5))) * smoothstep(0.05, 0.4, wild) * smoothstep(0.4, 0.7, big) * 0.6;
float a = saturate((s - lerp(0.88, 0.36, wild)) * 2.6);
// Foam is made of drops: it breaks up at its edges instead of fading
a = saturate(a * 1.7 - (1.0 - grain) * 0.75 - (1.0 - grit) * 0.25 + a * a * 0.55);
return saturate(max(a, web * grain * 1.6)) * 0.92;""", 1, U=a, V=b, W=c, T=t)
    g.node('SingleLayerWaterMaterialOutput', {'ScatteringCoefficients': g.vector('Scatter', (0.00006, 0.00016, 0.00015)), 'AbsorptionCoefficients': g.vector('Absorb', (0.0050, 0.0016, 0.0013))})
    g.out(BASE_COLOR=g.node('Constant3Vector', constant=unreal.LinearColor(0.86, 0.90, 0.91, 1)), OPACITY=foam, ROUGHNESS=g.code('return lerp(0.05, 0.65, F);', 1, F=foam), SPECULAR=g.node('Constant', r=0.255),
          NORMAL=g.code(noise + flow + """float wild = saturate(V.x * 1.5 + V.y), e = 0.06;
#define LIFT(q) (n.f((q) * float2(1.3, 1.1)) + 0.45 * n.f((q) * float2(4.1, 2.9) + 9.0))
float h0 = LIFT(p); float2 k = float2(h0 - LIFT(p + float2(e, 0)), h0 - LIFT(p + float2(0, e))) / e;
return normalize(float3(k * lerp(0.07, 0.42, wild), 1.0));""", 3, U=a, V=b, W=c, T=t))
    g.out(OPACITY_MASK=g.code(noise + flow + 'float2 q = float2(U.x * W.x * 2.0, U.y * W.y); return 1.0 - smoothstep(0.55, 1.0, x + (n.f(q * 0.9) - 0.5) * 0.5 + (n.f(q * 4.0) - 0.5) * 0.16);', 1, U=a, W=c, T=t))
    g.done(blend_mode=unreal.BlendMode.BLEND_MASKED, opacity_mask_clip_value=0.4, shading_model=unreal.MaterialShadingModel.MSM_SINGLE_LAYER_WATER, two_sided=False)

    g = Graph('M_Bird')
    a = g.node('TextureCoordinate')
    beat = g.code('float t = T * 5.2 + U.x * 40.0; float glide = smoothstep(-0.2, 0.5, sin(T * 0.7 + U.x * 25.0)); return float3(0, 0, sin(t) * glide * U.y * 32.0 + U.y * (1 - glide) * 7.0);', 3, U=a, T=g.node('Time'))
    g.out(BASE_COLOR=g.code('return lerp(float3(0.82, 0.82, 0.80), float3(0.16, 0.17, 0.19), smoothstep(0.75, 1.0, U.y));', 3, U=a), ROUGHNESS=g.node('Constant', r=0.7), WORLD_POSITION_OFFSET=beat)
    g.done(two_sided=True)

    g = Graph('M_Fire')
    g.out(EMISSIVE_COLOR=g.code('float a = sin(T * 9.0 + P.z * 0.03) * sin(T * 6.1 + P.x * 0.02 + P.y * 0.03); return float3(1.0, 0.42, 0.09) * (90.0 + 25.0 * a);', 3, T=g.node('Time'), P=g.node('WorldPosition')))
    g.done(shading_model=unreal.MaterialShadingModel.MSM_UNLIT, two_sided=True)

    # Dust in the library's air, which the sunbeam shows. Outdoors the air is clear
    g = Graph('M_Dust')
    here = g.code('float3 p = LWCToFloat(W); float r = length(p.xy); return smoothstep(1175, 1100, r) * smoothstep(2420, 2300, p.z) * smoothstep(-20, 20, p.z) * K;', 1, W=g.node('WorldPosition'), K=g.scalar('Thick', 0.000026))
    g.out(BASE_COLOR=g.node('Constant3Vector', constant=unreal.LinearColor(0.9, 0.88, 0.84, 1)), SUBSURFACE_COLOR=g.code('return A.xxx;', 3, A=here))
    g.done(blend_mode=unreal.BlendMode.BLEND_ADDITIVE, material_domain=unreal.MaterialDomain.MD_VOLUME)
    say('scenery')


# ---------------------------------------------------------------- placing it all

def scatter(spawn, file, folder, wide=False):
    """Plants everything in the file, square by square, so what is out of sight costs nothing."""
    sub, get = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem), unreal.SubobjectDataBlueprintFunctionLibrary
    rows = array.array('f')
    rows.frombytes((ART / 'world' / f'{file}.bin').read_bytes())
    holders, total = {}, 0
    for kind, *key, start, count in json.loads((ART / 'world' / 'plants.json').read_text())[file]:
        kind, _, dressed = kind.partition('~')
        what, key = sort(kind), tuple(key)
        if key not in holders:
            holders[key] = spawn(unreal.Actor, f'{folder}_{key[0]}_{key[1]}')
            holders[key].set_folder_path(folder)
        root = sub.k2_gather_subobject_data_for_instance(holders[key])[0]
        handle, why = sub.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=root, new_class=unreal.InstancedStaticMeshComponent, blueprint_context=None))
        c = get.get_object(get.get_data(handle))
        m = mesh(kind, 'Plants')
        c.set_static_mesh(m)
        c.set_mobility(unreal.ComponentMobility.STATIC)
        if dressed:
            for i, s in enumerate(m.get_editor_property('static_materials')):
                other = f"/Game/Materials/MI_{s.get_editor_property('material_slot_name')}_{dressed}"
                if lib.does_asset_exist(other):
                    c.set_material(i, lib.load_asset(other))
        near = not wide and max(abs(k + 0.5) for k in key) * 256 < 1500
        solid = what in ('tree', 'rock') and near and 'Child' not in kind
        c.set_collision_profile_name('BlockAll')
        if not solid:
            ghost(c)
        c.set_editor_property('visible_in_ray_tracing', solid)
        c.set_editor_property('affect_distance_field_lighting', False)
        # Wind stops mattering a little way off; standing still, the shadows there can be kept from frame to frame
        c.set_editor_property('world_position_offset_disable_distance', 3000 if what == 'grass' else 6000)
        if what == 'grass':
            c.set_cull_distances(9000, 13000)
            c.set_cast_shadow(False)
        elif kind.startswith('Fern'):
            c.set_cull_distances(14000, 19000)
        elif what == 'bush' or 'Child' in kind:
            c.set_cull_distances(30000, 42000)
        made = []
        for i in range(start * 7, (start + count) * 7, 7):
            x, y, z, pitch, yaw, roll, size = rows[i:i + 7]
            made.append(unreal.Transform((x, y, z), unreal.Rotator(roll, pitch, yaw), (size, size, size)))
        c.add_instances(made, False, True)
        total += count
    say(f'{folder}: {total} plants in {len(holders)} squares')


def outside_world(spawn):
    """Land, sea, the nine lands and the plants."""
    places = json.loads((ART / 'world' / 'tiles.json').read_text())
    for name, (x, y, z) in places.items():
        a = spawn(unreal.StaticMeshActor, name, (x * 100, -y * 100, z * 100))
        a.set_folder_path('Land')
        c = a.static_mesh_component
        c.set_static_mesh(mesh(name, 'Land'))
        if name == 'Sea':
            ghost(c)
            c.set_cast_shadow(False)
        if name.startswith(('Fall_', 'Brook_')) or '_far_' in name or name.startswith('Cliff_mid'):
            ghost(c)
        if name.startswith(('Fall_', 'Brook_')):
            c.set_cast_shadow(False)
            # The mist drifts well beyond the points it is born at
            c.set_editor_property('bounds_scale', 2.0)
            c.set_editor_property('visible_in_ray_tracing', False)
    # Below the surface the view is water
    pp = spawn(unreal.PostProcessVolume, 'Under', (0, 0, SEA - 34950))
    pp.set_actor_scale3d(unreal.Vector(15000, 15000, 350))
    pp.set_editor_property('priority', 3.0)
    pp.set_editor_property('blend_radius', 0.0)
    pp.add_or_update_blendable(lib.load_asset('/Game/Materials/M_Under'), 1.0)

    sub, get = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem), unreal.SubobjectDataBlueprintFunctionLibrary
    kit = {}
    for i in json.loads((ART / 'lands.json').read_text()):
        kit.setdefault(i['mesh'], []).append(i)
    garden = {f.stem for f in (ART / 'plants').glob('*.glb')}

    def frame(i):
        # Yaw, then pitch about the piece's own Y, then roll about its X, mirrored into Unreal
        return unreal.Vector(i['at'][0] * 100, -i['at'][1] * 100, i['at'][2] * 100), unreal.Rotator(pitch=i['pitch'], yaw=-i['yaw'], roll=-i['roll']), unreal.Vector(*i['scale'])
    for name, copies in kit.items():
        m = mesh(name, 'Plants' if name in garden else 'Lands')
        if len(copies) > 6 and name != 'Boat':
            holder = spawn(unreal.Actor, name)
            holder.set_folder_path('Lands')
            root = sub.k2_gather_subobject_data_for_instance(holder)[0]
            handle, why = sub.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=root, new_class=unreal.InstancedStaticMeshComponent, blueprint_context=None))
            c = get.get_object(get.get_data(handle))
            c.set_static_mesh(m)
            c.set_mobility(unreal.ComponentMobility.STATIC)
            if name in garden and sort(name) != 'tree':
                ghost(c)
                c.set_editor_property('visible_in_ray_tracing', False)
                c.set_editor_property('world_position_offset_disable_distance', 7000)
            c.add_instances([unreal.Transform(*frame(i)) for i in copies], False, True)
            continue
        for k, i in enumerate(copies):
            at, rot, size = frame(i)
            a = spawn(lib.load_asset('/Game/Visitor/BP_Boat').generated_class() if name == 'Boat' else unreal.StaticMeshActor, f'{name}_{k}' if len(copies) > 1 else name, at.to_tuple())
            a.set_folder_path('Lands')
            a.set_actor_rotation(rot, False)
            a.set_actor_scale3d(size)
            c = a.static_mesh_component
            c.set_static_mesh(m)
            if name == 'Gulls':
                ghost(c)
            if name == 'Beacon':
                c.set_cast_shadow(False)
            if 'spin' in i:
                a.set_mobility(unreal.ComponentMobility.MOVABLE)
                handle, why = sub.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=sub.k2_gather_subobject_data_for_instance(a)[0], new_class=unreal.RotatingMovementComponent, blueprint_context=None))
                roll, pitch, yaw = i['spin']
                get.get_object(get.get_data(handle)).set_editor_property('rotation_rate', unreal.Rotator(roll=roll, pitch=pitch, yaw=yaw))
    say(f'{sum(map(len, kit.values()))} built things')
    scatter(spawn, 'scatter', 'Plants')
    scatter(spawn, 'scatter_wide', 'Woods', wide=True)


def air(spawn):
    """Sun, sky, clouds and haze."""
    sun = spawn(unreal.DirectionalLight, 'Sun', rot=(-33, -(-97 + 180), 0)).light_component
    sun.set_mobility(unreal.ComponentMobility.MOVABLE)
    for k, v in dict(intensity=16.0, indirect_lighting_intensity=1.0, volumetric_scattering_intensity=0.4, light_source_angle=0.54, atmosphere_sun_light=True, use_temperature=True, temperature=5500.0,
                     cast_cloud_shadows=True, cloud_shadow_strength=0.75, cloud_shadow_extent=40.0, cloud_scattered_luminance_scale=unreal.LinearColor(1, 1, 1, 1)).items():
        sun.set_editor_property(k, v)
    sky = spawn(unreal.SkyAtmosphere, 'Sky', (0, 0, SEA)).get_component_by_class(unreal.SkyAtmosphereComponent)
    for k, v in dict(transform_mode=unreal.SkyAtmosphereTransformMode.PLANET_TOP_AT_COMPONENT_TRANSFORM, bottom_radius=6371.0, mie_scattering_scale=0.0045, ground_albedo=unreal.Color(r=70, g=90, b=110, a=255)).items():
        sky.set_editor_property(k, v)
    glow = spawn(unreal.SkyLight, 'SkyGlow').light_component
    glow.set_mobility(unreal.ComponentMobility.MOVABLE)
    for k, v in dict(real_time_capture=True, intensity=1.7, volumetric_scattering_intensity=0.3, cloud_ambient_occlusion=False).items():
        glow.set_editor_property(k, v)
    clouds = spawn(unreal.VolumetricCloud, 'Clouds', (0, 0, SEA)).get_component_by_class(unreal.VolumetricCloudComponent)
    for k, v in dict(layer_bottom_altitude=5.2, layer_height=6.0, tracing_max_distance=70.0, material=lib.load_asset('/Engine/EngineSky/VolumetricClouds/m_SimpleVolumetricCloud_Inst'), view_sample_count_scale=0.6, shadow_view_sample_count_scale=0.6).items():
        clouds.set_editor_property(k, v)
    fog = spawn(unreal.ExponentialHeightFog, 'Haze', (0, 0, SEA)).component
    for k, v in dict(fog_density=0.0011, fog_height_falloff=0.012, enable_volumetric_fog=True, volumetric_fog_scattering_distribution=0.55, volumetric_fog_extinction_scale=1.0, volumetric_fog_distance=4500.0, start_distance=0.0,
                     fog_inscattering_luminance=unreal.LinearColor(0, 0, 0, 1), sky_atmosphere_ambient_contribution_color_scale=unreal.LinearColor(1, 1, 1, 1)).items():
        fog.set_editor_property(k, v)


def doors(spawn, turn):
    """Bronze leaves that swing out when someone comes near, and close behind them."""
    bp = blueprint('BP_Door', unreal.Actor)
    sub, get = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem), unreal.SubobjectDataBlueprintFunctionLibrary
    have = {str(get.get_variable_name(get.get_data(h))): h for h in sub.k2_gather_subobject_data_for_blueprint(bp)}
    for name, x in (('LeafLeft', -92.0), ('LeafRight', 92.0)):
        if name not in have:
            handle, why = sub.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=sub.k2_gather_subobject_data_for_blueprint(bp)[1], new_class=unreal.StaticMeshComponent, blueprint_context=bp))
            sub.rename_subobject(handle, name)
            have[name] = handle
        c = get.get_object(get.get_data(have[name]))
        c.set_editor_property('static_mesh', mesh(name))
        c.set_editor_property('relative_location', unreal.Vector(x, -12.5, 0))
        c.set_mobility(unreal.ComponentMobility.MOVABLE)
    unreal.BlueprintEditorLibrary.compile_blueprint(bp)
    v = lambda k: f'(Variables|Default|Get{k})'
    swing = lambda leaf, sign: f'  (Transformation|SetRelativeRotation :self {v(leaf)} :NewRotation (Math|Rotator|MakeRotator :Roll 0.0 :Pitch 0.0 :Yaw (* {sign} (* 88.0 (- (* 3.0 (* {v("Open")} {v("Open")})) (* 2.0 (* {v("Open")} (* {v("Open")} {v("Open")}))))))))\n'
    logic(bp, f'''(event EventTick (DeltaSeconds)
  (bind away (- (Transformation|GetActorLocation :self (Game|GetPlayerPawn 0)) (Transformation|GetActorLocation :self self)))
  (bind near (Math|Vector|VectorLengthXY away))
  (Variables|Default|SetWant (select (< near 620.0) 1.0 (select (> near 900.0) 0.0 {v("Want")})))
  (Variables|Default|SetOpen (Math|Float|Clamp(Float) (+ {v("Open")} (* (/ DeltaSeconds 2.6) (- (* {v("Want")} 2.0) 1.0))) 0.0 1.0))
''' + swing('LeafLeft', '-1.0') + swing('LeafRight', '1.0') + ')', 'SetRelativeRotation', Want=0.0, Open=0.0)
    r = math.radians(turn)
    a = spawn(lib.load_blueprint_class('/Game/Visitor/BP_Door'), 'Doors', (math.cos(r) * 1130, -math.sin(r) * 1130, 0), (0, 90 - turn, 0))
    return a
