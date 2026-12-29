"""The world outside the library: land, sea, sky, plants and the lands of the Muses.

build.py runs this file inside itself, so everything defined there can be used here.
"""
import array

SEA = -9500.0
TREES = ('Cypress', 'Pine', 'Oak', 'Olive', 'Fir')
GRASS = ('Grass0', 'Grass1', 'Poppies')


# ---------------------------------------------------------------- models

def shape_for_view(m, kind):
    """Nanite draws every model at the detail its size on screen deserves. These settings say what must survive the distance."""
    before = m.get_editor_property('nanite_settings')
    ns = before.copy()
    ns.set_editor_property('enabled', kind != 'sea')
    if kind == 'tree':
        # Far crowns become little cubes of leaf, so woods stay thick to the horizon
        ns.set_editor_property('shape_preservation', unreal.NaniteShapePreservation.VOXELIZE)
        ns.set_editor_property('fallback_target', unreal.NaniteFallbackTarget.PERCENT_TRIANGLES)
        ns.set_editor_property('fallback_percent_triangles', 0.03)
    elif kind == 'grass':
        ns.set_editor_property('shape_preservation', unreal.NaniteShapePreservation.PRESERVE_AREA)
    elif kind == 'near':
        # People walk on this copy, so it keeps close to the true ground
        ns.set_editor_property('fallback_target', unreal.NaniteFallbackTarget.PERCENT_TRIANGLES)
        ns.set_editor_property('fallback_percent_triangles', 0.22)
    elif kind == 'solid':
        ns.set_editor_property('fallback_target', unreal.NaniteFallbackTarget.PERCENT_TRIANGLES)
        ns.set_editor_property('fallback_percent_triangles', 1.0 if m.get_num_triangles(0) < 200000 else 0.4)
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


SLOTS = {'gull': 'M_Bird', 'flame': 'M_Flame', 'fire': 'M_Fire', 'water': 'M_Water', 'pool': 'M_Water', 'land': 'M_Land', 'sea': 'M_Sea'}


def dressing():
    """Gives the imported models their materials, detail settings and collision. A step of its own, since it needs much memory."""
    for source, folder in (('land', 'Land'), ('plants', 'Plants'), ('lands/mesh', 'Lands')):
        files = [f for f in sorted((ART / source).glob('*.glb')) if wanted(f)]
        for n, f in enumerate(files):
            if n % 4 == 0:
                unreal.SystemLibrary.collect_garbage()
            m = mesh(f.stem, folder)
            for i, s in enumerate(m.get_editor_property('static_materials')):
                slot = str(s.get_editor_property('material_slot_name'))
                path = '/Game/Materials/' + SLOTS.get(slot, f'MI_{slot}')
                if not lib.does_asset_exist(path):
                    raise RuntimeError(f'{f.stem} wants {path}')
                m.set_material(i, lib.load_asset(path))
            kind = ('sea' if f.stem in ('Sea', 'DancePool', 'Beacon') else 'near' if '_near_' in f.stem else 'far' if source == 'land' else
                    'sea' if f.stem == 'Gulls' else 'grass' if f.stem in (*GRASS, 'Broom', 'Lavender', 'Rose', 'Bush') else 'tree' if f.stem.startswith(TREES) else 'solid')
            shape_for_view(m, kind)
            body = m.get_editor_property('body_setup')
            if kind == 'tree':
                # Only the trunk stops you
                meshes_tool = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
                meshes_tool.remove_collisions(m)
                meshes_tool.add_simple_collisions(m, unreal.ScriptCollisionShapeType.CAPSULE)
                body = m.get_editor_property('body_setup')
                agg = body.get_editor_property('agg_geom')
                caps = agg.get_editor_property('sphyl_elems')
                c = caps[0]
                thick = dict(Cypress=24, Pine=38, Oak=36, Olive=34, Fir=30)[f.stem.rstrip('01')]
                for k, v in dict(center=unreal.Vector(0, 0, 110), radius=thick, length=260, rotation=unreal.Rotator()).items():
                    c.set_editor_property(k, v)
                caps[0] = c
                agg.set_editor_property('sphyl_elems', caps)
                body.set_editor_property('agg_geom', agg)
                body.set_editor_property('collision_trace_flag', unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AS_COMPLEX)
            elif body:
                body.set_editor_property('collision_trace_flag', unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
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
    g = Graph('M_Land')
    P = g.code('return LWCToFloat(W) * 0.01;', 3, W=g.node('WorldPosition'))
    N = g.node('VertexNormalWS')
    far = g.node('Distance', {'A': g.node('WorldPosition'), 'B': g.node('CameraPositionWS')})
    m0 = g.tex('Near', 'land_near_M', g.code('return P.xy / 6144.0 + 0.5;', 2, P=P), 'M')
    m1 = g.tex('Mid', 'land_mid_M', g.code('return P.xy / 24576.0 + 0.5;', 2, P=P), 'M')
    m2 = g.tex('Far', 'land_far_M', g.code('return P.xy / 98304.0 + 0.5;', 2, P=P), 'M')
    # x stream, y path, z woods, w meadow
    marks = g.code('float r = max(abs(P.x), abs(P.y)); float4 a = lerp(A, B, smoothstep(2850, 3040, r)); return lerp(a, C, smoothstep(11300, 12200, r));', 4, P=P, A=(m0, 'RGBA'), B=(m1, 'RGBA'), C=(m2, 'RGBA'))
    # How much of each ground: x rock, y path or shore, z shore, w snow
    kinds = g.code(noise + '''float up = P.z + dot(P.xy, P.xy) / 12742000.0 + 95.0;
float a = n.f(P.xy / 37.0), b = n.f(P.xy / 4.3), c = n.f(P.xy / 410.0);
float rock = smoothstep(0.83, 0.68, V.z + (a - 0.5) * 0.16 + (b - 0.5) * 0.12);
rock = max(rock, smoothstep(1300, 2100, up + (c - 0.5) * 700) * 0.75);
float shore = smoothstep(4.2, 1.6, up + (a - 0.5) * 3.0) * (1 - rock * 0.7);
float path = saturate(M.y * 1.25 - (b - 0.35) * 0.5) * smoothstep(0.12, 0.35, M.y);
float snow = smoothstep(1500, 2050, up + (c - 0.5) * 900 + (a - 0.5) * 160) * smoothstep(0.34, 0.60, V.z + (a - 0.5) * 0.25);
return float4(rock, saturate(path + smoothstep(0.55, 0.95, M.x) * 0.25), shore, snow);''', 4, P=P, V=N, M=marks)
    flat = lambda metres: g.code(f'return P.xy / {metres};', 2, P=P)
    grab = lambda name, uv: [g.tex(f'{name}{k}{uv.get_name()[-4:]}', f'{name}_{k}', uv, k) for k in 'CNR']
    turf, earth, pebble = grab('turf', flat(2.3)), grab('earth', flat(1.9)), grab('pebble', flat(1.7))
    wide = g.tex('TurfWide', 'turf_C', flat(21.0))
    side = g.code('float3 a = abs(V); return a.x > a.y ? float2(P.y, -P.z) / 8.0 : float2(P.x, -P.z) / 8.0;', 2, P=P, V=N)
    cliff = grab('cliff', side)
    big = g.tex('CliffWide', 'cliff_C', g.code('return U * 0.17 + 0.3;', 2, U=side))
    bigR = g.tex('CliffWideR', 'cliff_R', g.code('return U * 0.17 + 0.3;', 2, U=side), 'R')
    colour = g.code(noise + '''float near = saturate(1.0 - D / 9000.0), mid = saturate(1.0 - D / 90000.0);
float a = n.f(P.xy / 63.0), b = n.f(P.xy / 240.0 + 9.0), c = n.f(P.xy / 11.0);
float3 g0 = lerp(float3(0.092, 0.132, 0.038), float3(0.200, 0.190, 0.075), saturate((a * 0.6 + b * 0.8 - 0.42) * 1.8));
g0 = lerp(g0, float3(0.075, 0.105, 0.030), saturate(M.x * 1.4));
float3 grass = g0 * lerp(1.0, TW / float3(0.115, 0.130, 0.055), 0.45 * mid) * lerp(1.0, T / float3(0.115, 0.130, 0.055), 0.65 * near);
// Under trees, needles and shade; far off, the crowns themselves
float3 floor_ = lerp(float3(0.10, 0.078, 0.045), grass, 0.35) * (0.7 + 0.6 * c);
float3 crowns = lerp(float3(0.030, 0.046, 0.016), float3(0.055, 0.072, 0.026), a);
float r = max(abs(P.x), abs(P.y));
float3 ground = lerp(grass, lerp(floor_, crowns, smoothstep(5200, 8200, length(P.xy))), saturate(M.z * 1.1));
float3 stone = lerp(BW, C * BW * 2.6, 0.35 + 0.4 * near) * lerp(float3(0.95, 0.90, 0.82), float3(0.80, 0.79, 0.78), b) * 0.92;
stone = lerp(stone, grass * 0.8, saturate(V.z * 1.6 - 0.85) * 0.5);
float3 o = lerp(ground, stone, K.x);
o = lerp(o, E * float3(1.02, 0.98, 0.92), K.y);
o = lerp(o, S * float3(1.05, 1.02, 0.96), K.z);
float up = P.z + dot(P.xy, P.xy) / 12742000.0 + 95.0;
o *= lerp(0.45, 1.0, smoothstep(-0.2, 0.9, up));
return lerp(o, float3(0.86, 0.89, 0.93), K.w);''', 3, P=P, V=N, D=far, M=marks, K=kinds, T=(turf[0], 'RGB'), TW=(wide, 'RGB'), E=(earth[0], 'RGB'), S=(pebble[0], 'RGB'), C=(cliff[0], 'RGB'), BW=(big, 'RGB'))
    normal = g.code('''float near = saturate(1.0 - D / 22000.0);
float3 flat_ = lerp(lerp(T, E, K.y), S, K.z) * 1.0; flat_.xy *= 1.15 * near;
float3 a = normalize(V + float3(flat_.xy, 0));
float3 v = abs(V); float2 q = C.xy * 1.5 * saturate(1.0 - D / 90000.0);
float3 b = normalize(V + (v.x > v.y ? float3(0, q.x, -q.y) : float3(q.x, 0, -q.y)));
return normalize(lerp(lerp(a, b, K.x), V, K.w * 0.8));''', 3, V=N, D=far, K=kinds, T=(turf[1], 'RGB'), E=(earth[1], 'RGB'), S=(pebble[1], 'RGB'), C=(cliff[1], 'RGB'))
    rough = g.code('float up = P.z + 95.0; float r = lerp(lerp(lerp(0.93, 0.86, K.x), E.g, K.y), S.g, K.z); r = lerp(r, 0.62, K.w); return clamp(r * lerp(0.35, 1.0, smoothstep(0.0, 1.0, up)), 0.2, 1);', 1, P=P, K=kinds, E=(earth[2], 'RGB'), S=(pebble[2], 'RGB'))
    ao = g.code('return lerp(lerp(T.r, C.r * lerp(0.7, 1.0, B.r), K.x), E.r, K.y);', 1, T=(turf[2], 'RGB'), C=(cliff[2], 'RGB'), B=(bigR, 'RGB'), E=(earth[2], 'RGB'), K=kinds)
    g.out(BASE_COLOR=colour, NORMAL=normal, ROUGHNESS=rough, AMBIENT_OCCLUSION=ao, SPECULAR=g.node('Constant', r=0.32))
    g.done(tangent_space_normal=False, used_with_nanite=True)

    # The sea: long swell and small chop, clear over the shallows, foam where it meets the land
    g = Graph('M_Sea')
    P = g.code('return LWCToFloat(W) * 0.01;', 3, W=g.node('WorldPosition'))
    t, far = g.node('Time'), g.node('Distance', {'A': g.node('WorldPosition'), 'B': g.node('CameraPositionWS')})
    d0, d1 = g.tex('DepthNear', 'depth_near_H', g.code('return P.xy / 6144.0 + 0.5;', 2, P=P), 'H'), g.tex('DepthMid', 'depth_mid_H', g.code('return P.xy / 24576.0 + 0.5;', 2, P=P), 'H')
    deep = g.code('float r = max(abs(P.x), abs(P.y)); float a = lerp(A, B, smoothstep(2850, 3040, r)) * 60.0 - 40.0; return lerp(-a, 40.0, smoothstep(11000, 12000, r));', 1, P=P, A=(d0, 'R'), B=(d1, 'R'))
    normal = g.code(noise + '''float2 p = P.xy, d = 0; float foot = D * 0.01 * 0.0011;
float gust = 0.55 + 0.9 * n.f(p / 310.0 + T * 0.01);
for (int i = 0; i < 26; i++) {
  float len = 46.0 * pow(0.80, i), k = 6.2832 / len, a = 0.6 + sin(i * 12.9898) * 1.25 * (0.35 + i * 0.03);
  float2 w = float2(cos(a), sin(a));
  float2 bend = (float2(n.v(p / (len * 3.1) + i), n.v(p / (len * 3.1) + 40 + i)) - 0.5) * len * 0.9;
  float keep = saturate(len / max(foot * 14.0, 1e-4) - 0.6);
  d += w * cos(dot(p + bend, w) * k + T * sqrt(9.8 * k) + i * 2.1) * 0.030 * keep * (i < 6 ? 1.0 : gust);
}
return normalize(float3(-d, 1.0));''', 3, P=P, T=t, D=far)
    foam = g.code(noise + '''float a = n.f(P.xy / 1.3 + T * 0.10), b = n.f(P.xy / 7.0 - T * 0.05), c = n.f(P.xy / 0.35 - T * 0.12);
float wave = 0.5 + 0.5 * sin(H * 3.1 + T * 0.85 + b * 5.0);
float edge = smoothstep(1.7, 0.0, H) * smoothstep(0.35, 0.85, wave * 0.65 + a * 0.55);
edge = max(edge, smoothstep(0.35, 0.02, H));
return saturate(edge * (0.45 + c * 0.9)) * 0.85;''', 1, P=P, T=t, H=deep)
    # Waves too small to see from afar still scatter the light
    rough = g.code('return lerp(lerp(0.045, 0.24, saturate(pow(D / 900000.0, 0.45))), 0.6, F);', 1, D=far, F=foam)
    g.node('SingleLayerWaterMaterialOutput', {'ScatteringCoefficients': g.vector('Scatter', (0.000018, 0.000095, 0.000150)), 'AbsorptionCoefficients': g.vector('Absorb', (0.0034, 0.00058, 0.00034))})
    g.out(BASE_COLOR=g.node('Constant3Vector', constant=unreal.LinearColor(0.75, 0.80, 0.82, 1)), ROUGHNESS=rough, SPECULAR=g.node('Constant', r=0.255), NORMAL=normal, OPACITY=foam)
    g.done(shading_model=unreal.MaterialShadingModel.MSM_SINGLE_LAYER_WATER, tangent_space_normal=False)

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
        low, tree, key = kind in GRASS, kind.startswith(TREES), tuple(key)
        if key not in holders:
            holders[key] = spawn(unreal.Actor, f'{folder}_{key[0]}_{key[1]}')
            holders[key].set_folder_path(folder)
        root = sub.k2_gather_subobject_data_for_instance(holders[key])[0]
        handle, why = sub.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=root, new_class=unreal.InstancedStaticMeshComponent, blueprint_context=None))
        c = get.get_object(get.get_data(handle))
        c.set_static_mesh(mesh(kind, 'Plants'))
        c.set_mobility(unreal.ComponentMobility.STATIC)
        solid = (tree or kind.startswith('Rock')) and not wide
        c.set_collision_profile_name('BlockAll')
        if not solid:
            ghost(c)
        c.set_editor_property('visible_in_ray_tracing', solid)
        c.set_editor_property('affect_distance_field_lighting', False)
        # Wind stops mattering a little way off; standing still, the shadows there can be kept from frame to frame
        c.set_editor_property('world_position_offset_disable_distance', 3500 if low else 7000)
        if low:
            c.set_cull_distances(9000, 13000)
            c.set_cast_shadow(False)
        elif kind in ('Broom', 'Lavender'):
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
        if '_far_' in name:
            ghost(c)
    # A floor beneath the waves, just deep enough to swim
    b = spawn(unreal.StaticMeshActor, 'SwimFloor', (0, 0, SEA - 135 - 500))
    b.static_mesh_component.set_static_mesh(lib.load_asset('/Engine/BasicShapes/Cube'))
    b.set_actor_scale3d(unreal.Vector(26000, 26000, 10))
    b.static_mesh_component.set_visibility(False)
    b.static_mesh_component.set_editor_property('visible_in_ray_tracing', False)
    b.static_mesh_component.set_cast_shadow(False)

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
        if len(copies) > 6:
            holder = spawn(unreal.Actor, name)
            holder.set_folder_path('Lands')
            root = sub.k2_gather_subobject_data_for_instance(holder)[0]
            handle, why = sub.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=root, new_class=unreal.InstancedStaticMeshComponent, blueprint_context=None))
            c = get.get_object(get.get_data(handle))
            c.set_static_mesh(m)
            c.set_mobility(unreal.ComponentMobility.STATIC)
            if name in garden and not name.startswith(TREES):
                ghost(c)
                c.set_editor_property('visible_in_ray_tracing', False)
                c.set_editor_property('world_position_offset_disable_distance', 7000)
            c.add_instances([unreal.Transform(*frame(i)) for i in copies], False, True)
            continue
        for k, i in enumerate(copies):
            at, rot, size = frame(i)
            a = spawn(unreal.StaticMeshActor, f'{name}_{k}' if len(copies) > 1 else name, at.to_tuple())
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
    for k, v in dict(real_time_capture=True, intensity=1.25, volumetric_scattering_intensity=0.3, cloud_ambient_occlusion=False).items():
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
