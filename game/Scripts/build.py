"""Builds the Unreal side from art/out: textures, models, materials and the level.

Run inside the editor. KEEPER_STEPS picks the steps, for example "materials,level".
"""
import json
import math
import os
import time
from pathlib import Path

import unreal

ROOT = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).parent
ART = ROOT / 'art' / 'out'
STEPS = os.environ.get('KEEPER_STEPS', 'textures,meshes,land,materials,scenery,dressing,visitor,mnemon,level').split(',')
START = time.time()

tools = unreal.AssetToolsHelpers.get_asset_tools()
lib = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary


def say(text):
    unreal.log_warning(f'KEEPER {time.time() - START:6.1f}s {text}')


def tasks(files, folder, options=None):
    out = []
    for f in files:
        t = unreal.AssetImportTask()
        t.filename, t.destination_path, t.destination_name = str(f), folder, f.stem
        t.automated = t.replace_existing = t.save = True
        t.async_ = False
        if options:
            t.options = options
        out.append(t)
    tools.import_asset_tasks(out)
    return out


def wanted(f):
    """KEEPER_ONLY imports just the files whose names start with one of its words."""
    return f.stem.startswith(tuple(os.environ.get('KEEPER_ONLY', '').split(',')))


def textures():
    files = [f for f in sorted((ART / 'tex').glob('*.png')) if wanted(f)]
    tasks(files, '/Game/Textures')
    for f in files:
        t = lib.load_asset(f'/Game/Textures/{f.stem}')
        kind = f.stem[-1]
        t.set_editor_property('srgb', kind == 'C')
        t.set_editor_property('compression_settings', {
            'H': unreal.TextureCompressionSettings.TC_HALF_FLOAT, 'C': unreal.TextureCompressionSettings.TC_BC7, 'N': unreal.TextureCompressionSettings.TC_NORMALMAP}.get(kind, unreal.TextureCompressionSettings.TC_MASKS))
        t.set_editor_property('lod_group', unreal.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP if kind == 'N' else unreal.TextureGroup.TEXTUREGROUP_WORLD)
        # Streaming leaves these blurry in the packaged game, so every texture stays at full detail
        t.set_editor_property('never_stream', True)
        lib.save_loaded_asset(t)
    say(f'{len(files)} textures')


def importer(tangents=True):
    """How models come in: one mesh each, with Nanite, and materials left to dress()."""
    pipe = unreal.InterchangeGenericAssetsPipeline()
    pipe.set_editor_property('use_source_name_for_asset', True)
    pipe.material_pipeline.set_editor_property('import_materials', False)
    pipe.material_pipeline.texture_pipeline.set_editor_property('import_textures', False)
    pipe.mesh_pipeline.set_editor_property('build_nanite', True)
    pipe.mesh_pipeline.set_editor_property('combine_static_meshes_behavior', unreal.InterchangeCombineStaticMeshesBehavior.ALL)
    pipe.mesh_pipeline.set_editor_property('collision', False)
    pipe.set_editor_property('asset_type_sub_folders', False)
    shared = pipe.get_editor_property('common_meshes_properties')
    for k in ('use_full_precision_u_vs', 'use_high_precision_tangent_basis', 'keep_sections_separate'):
        shared.set_editor_property(k, k != 'keep_sections_separate')
    shared.set_editor_property('recompute_normals', False)
    shared.set_editor_property('recompute_tangents', tangents)
    override = unreal.InterchangePipelineStackOverride()
    override.add_pipeline(pipe)
    return override


def meshes():
    files = [f for f in sorted((ART / 'mesh').glob('*.glb')) if wanted(f)]
    tasks(files, '/Game/Meshes', importer())
    say(f'{len(files)} models')


# ---------------------------------------------------------------- materials

class Graph:
    """A short way to wire material nodes."""

    def __init__(self, name):
        path = f'/Game/Materials/{name}'
        if lib.does_asset_exist(path):
            self.m = lib.load_asset(path)
            for _ in range(6):
                mel.delete_all_material_expressions(self.m)
            left = mel.get_num_material_expressions(self.m)
            if left:
                say(f'{name}: {left} nodes would not go')
            if left and name in ('M_Water', 'M_Sea', 'M_Brook'):
                # Water's own output node cannot be removed, so start again
                lib.delete_asset(path)
        if not lib.does_asset_exist(path):
            self.m = tools.create_asset(name, '/Game/Materials', unreal.Material, unreal.MaterialFactoryNew())
        self.y = 0

    def node(self, cls, inputs=(), **props):
        self.y += 90
        n = mel.create_material_expression(self.m, getattr(unreal, 'MaterialExpression' + cls), -900 + (self.y % 700), self.y)
        for k, v in props.items():
            n.set_editor_property(k, v)
        for pin, src in dict(inputs).items():
            a, out = src if isinstance(src, tuple) else (src, '')
            if not mel.connect_material_expressions(a, out, n, pin):
                raise RuntimeError(f'cannot connect {out!r} to {pin!r} of {cls}')
        return n

    def scalar(self, name, v, **props):
        return self.node('ScalarParameter', parameter_name=name, default_value=v, **props)

    def vector(self, name, v):
        return self.node('VectorParameter', parameter_name=name, default_value=unreal.LinearColor(*v, 1))

    def tex(self, name, texture, uv, kind='C'):
        types = {'C': unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, 'N': unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL}
        types['H'] = unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR
        n = self.node('TextureSampleParameter2D', {'UVs': uv}, parameter_name=name, texture=lib.load_asset(f'/Game/Textures/{texture}'),
                      sampler_type=types.get(kind, unreal.MaterialSamplerType.SAMPLERTYPE_MASKS))
        n.set_editor_property('sampler_source', unreal.SamplerSourceMode.SSM_WRAP_WORLD_GROUP_SETTINGS)
        return n

    def code(self, text, out, **inputs):
        pins = []
        for k in inputs:
            i = unreal.CustomInput()
            i.set_editor_property('input_name', k)
            pins.append(i)
        kinds = {1: 'CMOT_FLOAT1', 2: 'CMOT_FLOAT2', 3: 'CMOT_FLOAT3', 4: 'CMOT_FLOAT4'}
        self.y += 90
        n = mel.create_material_expression(self.m, unreal.MaterialExpressionCustom, -300, self.y)
        n.set_editor_property('inputs', pins)
        n.set_editor_property('code', text)
        n.set_editor_property('output_type', getattr(unreal.CustomMaterialOutputType, kinds[out]))
        for k, src in inputs.items():
            a, o = src if isinstance(src, tuple) else (src, '')
            if not mel.connect_material_expressions(a, o, n, k):
                raise RuntimeError(f'cannot connect {k}')
        return n

    def out(self, **pins):
        for k, src in pins.items():
            a, o = src if isinstance(src, tuple) else (src, '')
            if not mel.connect_material_property(a, o, getattr(unreal.MaterialProperty, 'MP_' + k)):
                raise RuntimeError(f'cannot connect output {k}')
        return self

    def bundle(self, **pins):
        """Like out, for the pins that only a bundle of attributes offers."""
        self.out(MATERIAL_ATTRIBUTES=self.node('MakeMaterialAttributes', pins))
        self.m.set_editor_property('use_material_attributes', True)

    def done(self, **props):
        self.m.set_editor_properties(props)
        mel.recompile_material(self.m)
        lib.save_loaded_asset(self.m)
        return self.m


def instance(name, parent, scalars=(), vectors=(), textures=()):
    path = f'/Game/Materials/{name}'
    mi = lib.load_asset(path) if lib.does_asset_exist(path) else tools.create_asset(name, '/Game/Materials', unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, parent)
    for k, v in dict(scalars).items():
        mel.set_material_instance_scalar_parameter_value(mi, k, v)
    for k, v in dict(vectors).items():
        mel.set_material_instance_vector_parameter_value(mi, k, unreal.LinearColor(*v, 1))
    for k, v in dict(textures).items():
        mel.set_material_instance_texture_parameter_value(mi, k, lib.load_asset(f'/Game/Textures/{v}'))
    mel.update_material_instance(mi)
    lib.save_loaded_asset(mi)
    return mi


# name: (textures, metres per tile, tint, metal, roughness x, roughness +, relief)
SURFACES = {
    'limestone': ('limestone', 2.6, (1, 1, 1), 0, 1, 0, 1.0),
    'plain': ('limestone', 3.4, (0.96, 0.97, 1.0), 0, 1, 0, 0.7),
    'marble': ('marble', 2.4, (1, 1, 1), 0, 0.85, 0, 1.0),
    'verde': ('verde', 1.15, (0.80, 0.78, 0.82), 0, 0.9, 0, 1.0),
    'porphyry': ('porphyry', 1.6, (1, 1, 1), 0, 0.9, 0, 1.0),
    'giallo': ('giallo', 1.8, (1, 1, 1), 0, 0.9, 0, 1.0),
    'grout': ('limestone', 0.7, (0.16, 0.14, 0.12), 0, 1, 0.1, 1.0),
    'walnut': ('walnut', 0.9, (0.80, 0.86, 0.92), 0, 1, 0, 1.0),
    'bronze': ('bronze', 0.8, (1.0, 0.86, 0.66), 1, 1, 0, 1.0),
    'gold': ('bronze', 0.4, (1.60, 1.36, 0.82), 1, 0.62, 0.02, 0.6),
    'gilt': ('bronze', 0.4, (1.75, 1.42, 0.80), 0.45, 0.8, 0.05, 0.5),
    'lapis': ('limestone', 1.1, (0.03, 0.075, 0.30), 0, 0.8, 0, 1.0),
    'paper': ('paper', 0.12, (0.9, 0.88, 0.84), 0, 1, 0, 1.0),
    'bark': ('bark', 0.55, (0.95, 0.92, 0.86), 0, 1, 0, 1.0),
    'soil': ('limestone', 0.35, (0.115, 0.075, 0.045), 0, 1, 0.25, 2.0),
    'glaze': ('leather', 0.6, (0.035, 0.026, 0.022), 0, 0.5, 0, 0.4),
    'cast': ('bronze', 0.35, (0.92, 0.80, 0.64), 1, 0.95, 0, 0.8),
    'patina': ('bronze', 0.30, (0.40, 0.34, 0.27), 1, 1.1, 0.05, 1.0),
    'plume': ('feather', 1.0, (0.98, 0.90, 0.80), 1, 1, 0, 1.0),
    'pale': ('bronze', 0.30, (1.32, 1.24, 1.08), 1, 0.9, 0, 0.6),
    'horn': ('leather', 0.6, (0.045, 0.034, 0.028), 0, 0.38, 0, 0.15),
    'wax': ('wax', 1.0, (1, 1, 1), 0, 1, 0, 1.0),
    'white': ('marble', 5.0, (1.0, 1.03, 1.08), 0, 1, 0.4, 0.5),
    'roof': ('limestone', 0.9, (0.62, 0.25, 0.13), 0, 1, 0.1, 0.8),
    'flag': ('limestone', 1.7, (0.78, 0.76, 0.74), 0, 1, 0.05, 1.2),
    'wood': ('walnut', 0.9, (1.5, 1.4, 1.3), 0, 1, 0.15, 1.0),
    'blue': ('walnut', 0.9, (0.30, 0.75, 2.4), 0, 1, 0.1, 0.8),
    'ashlar': ('ashlar', 4.0, (1, 1, 1), 0, 1, 0, 1.0),
    'pave': ('paving', 4.4, (1, 1, 1), 0, 1, 0, 1.0),
    'rock': ('cliff', 2.6, (1, 1, 1), 0, 1, 0, 1.0),
    'linen': ('papyrus', 0.10, (1.2, 1.25, 1.35), 0, 1, 0, 1.0),
}


def materials():
    g = Graph('M_Surface')
    # Each copy of a piece is cut from another part of the quarry
    uv = g.code('return U / M + S * float2(0.37, 0.61);', 2, U=g.node('TextureCoordinate'), M=g.scalar('Metres', 2.0), S=g.scalar('Shift', 0, use_custom_primitive_data=True, primitive_data_index=0))
    c = g.tex('Colour', 'marble_C', uv)
    n = g.tex('Normal', 'marble_N', uv, 'N')
    r = g.tex('Mask', 'marble_R', uv, 'R')
    # The same stone seen from far off, so repeats never line up
    far = g.tex('MaskFar', 'marble_R', g.node('Multiply', {'A': uv}, const_b=0.137), 'R')
    base = g.code('return lerp(C, float3(0.62, 0.53, 0.41), P) * T.rgb * lerp(0.86, 1.12, saturate(F.b * 1.4 - 0.2)) * lerp(0.75, 1.0, M.r);', 3, C=(c, 'RGB'), T=g.vector('Tint', (1, 1, 1)), F=(far, 'RGB'), M=(r, 'RGB'), P=g.scalar('Plain', 0))
    rough = g.code('return clamp(M.g * X + A + (F.g - 0.5) * 0.12, 0.05, 1.0);', 1, M=(r, 'RGB'), X=g.scalar('RoughTimes', 1), A=g.scalar('RoughPlus', 0), F=(far, 'RGB'))
    normal = g.code('return normalize(float3(N.xy * S, N.z));', 3, N=(n, 'RGB'), S=g.scalar('Relief', 1))
    g.out(BASE_COLOR=base, ROUGHNESS=rough, NORMAL=normal, METALLIC=g.scalar('Metal', 0), AMBIENT_OCCLUSION=(r, 'R'))
    surface = g.done(used_with_nanite=True, used_with_instanced_static_meshes=True, used_with_voxels=True)
    for name, (t, metres, tint, metal, rx, ra, relief) in SURFACES.items():
        instance(f'MI_{name}', surface, dict(Metres=metres, Metal=metal, RoughTimes=rx, RoughPlus=ra, Relief=relief, Plain=dict(roof=0.3, plain=0.6, limestone=0.25, bronze=0.55, gold=0.92, gilt=0.92, cast=0.5, plume=0.5, pale=0.9).get(name, 0)), dict(Tint=tint),
                 dict(Colour=f'{t}_C', Normal=f'{t}_N', Mask=f'{t}_R', MaskFar=f'{t}_R'))

    # Leather: each book brings its own dye, spine design and random number
    g = Graph('M_Leather')
    uv = g.node('Divide', {'A': g.node('TextureCoordinate'), 'B': g.scalar('Metres', 0.22)})
    c, n, r = g.tex('Colour', 'leather_C', uv), g.tex('Normal', 'leather_N', uv, 'N'), g.tex('Mask', 'leather_R', uv, 'R')
    data = [g.node('PerInstanceCustomData', data_index=i, const_default_value=d) for i, d in enumerate((0.2, 0.05, 0.03, 3, 0.5))]
    spine = g.node('TextureCoordinate', coordinate_index=1)
    cell = g.code('return float2((floor(K + 0.5) + clamp(U.x, 0.004, 0.996)) / 16.0, U.y);', 2, U=spine, K=data[3])
    tool = g.tex('Spines', 'spines_M', cell, 'R')
    dye = g.code('return float3(R, G, B);', 3, R=data[0], G=data[1], B=data[2])
    mask = g.code('float on = step(0.0, U.x); float worn = lerp(1.0, 0.45, frac(Q * 7.3)); return float3(T.r * on * worn * step(Q, 0.86), T.g * on * step(Q, 0.86), T.b);', 3, U=spine, T=(tool, 'RGB'), Q=data[4])
    base = g.code('''float3 label = frac(Q * 13.7) < 0.4 ? float3(0.10, 0.012, 0.010) : frac(Q * 13.7) < 0.7 ? float3(0.012, 0.035, 0.022) : float3(0.018, 0.014, 0.012);
float3 hide = lerp(D, dot(D, 0.33) * float3(1.15, 1.0, 0.8), 0.18) * (0.62 + 0.75 * M.b);
hide = lerp(hide, label * 1.3, M.g) * C * 1.25;
return lerp(hide, float3(0.86, 0.60, 0.25), M.r);''', 3, D=dye, M=mask, C=(c, 'RGB'), Q=data[4])
    rough = g.code('return lerp(saturate(R.g * 0.95 + (Q - 0.5) * 0.16 + (0.5 - M.b) * 0.2), 0.30, M.r);', 1, R=(r, 'RGB'), Q=data[4], M=mask)
    normal = g.code('return normalize(float3(N.xy * lerp(1.0, 0.4, M.r), N.z));', 3, N=(n, 'RGB'), M=mask)
    g.out(BASE_COLOR=base, ROUGHNESS=rough, NORMAL=normal, METALLIC=g.code('return M.r * 0.9;', 1, M=mask), AMBIENT_OCCLUSION=(r, 'R'))
    g.done(used_with_nanite=True, used_with_instanced_static_meshes=True)

    g = Graph('M_Papyrus')
    uv = g.node('Divide', {'A': g.node('TextureCoordinate'), 'B': g.scalar('Metres', 0.4)})
    c, n, r = g.tex('Colour', 'papyrus_C', uv), g.tex('Normal', 'papyrus_N', uv, 'N'), g.tex('Mask', 'papyrus_R', uv, 'R')
    g.out(BASE_COLOR=g.code('return C * float3(0.86, 0.80, 0.70) * V;', 3, C=(c, 'RGB'), V=g.node('PerInstanceCustomData', data_index=0, const_default_value=1.0)), ROUGHNESS=(r, 'G'), NORMAL=(n, 'RGB'))
    g.done(used_with_nanite=True, used_with_instanced_static_meshes=True)

    g = Graph('M_Flame')
    pos = g.node('TextureCoordinate')
    g.out(EMISSIVE_COLOR=g.code('float h = saturate(1.0 - (1.0 - U.y) / 0.11); return lerp(float3(1.0, 0.30, 0.045), float3(1.0, 0.55, 0.18), h) * P;', 3, U=pos, P=g.scalar('Power', 45)))
    g.done(shading_model=unreal.MaterialShadingModel.MSM_UNLIT)
    # The flames lean and stretch as they burn
    sway = g.code('''float h = saturate(1.0 - (1.0 - U.y) / 0.11); float s = dot(O, float3(0.013, 0.021, 0.0));
float a = sin(T * 5.1 + s) + 0.6 * sin(T * 8.7 + s * 2.3), b = sin(T * 4.3 + s * 1.7) + 0.6 * sin(T * 9.9 + s);
return float3(a * 0.35, b * 0.35, (a + b) * 0.35) * h * h;''', 3, U=pos, T=g.node('Time'), O=g.node('WorldPosition'))
    g.out(WORLD_POSITION_OFFSET=sway)
    g.done()

    # Olive leaves are grey-green above and silver beneath, and glow when the sun is behind them
    g = Graph('M_Leaf')
    leaf = g.code('''float3 top = lerp(float3(0.060, 0.090, 0.028), float3(0.135, 0.165, 0.060), U.x) * lerp(0.8, 1.15, frac(U.x * 7.7));
float3 under = float3(0.30, 0.33, 0.24) * lerp(0.8, 1.1, U.x);
return S > 0 ? top : under;''', 3, U=g.node('TextureCoordinate'), S=g.node('TwoSidedSign'))
    g.out(BASE_COLOR=leaf, SUBSURFACE_COLOR=g.code('return C * float3(0.9, 1.0, 0.35) * 0.9;', 3, C=leaf), ROUGHNESS=g.node('Constant', r=0.48))
    g.done(shading_model=unreal.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE, two_sided=True, used_with_nanite=True)

    g = Graph('M_Vase')
    uv = g.node('TextureCoordinate')
    r = g.tex('Mask', 'vase_R', uv, 'R')
    g.out(BASE_COLOR=(g.tex('Colour', 'vase_C', uv), 'RGB'), ROUGHNESS=(r, 'G'))
    g.done(used_with_nanite=True)

    # Mnemon's clothes: a weave with soft fuzz at its edges; the blue channel of the mask marks gold thread
    g = Graph('M_Cloth')
    uv = g.node('Divide', {'A': g.node('TextureCoordinate'), 'B': g.scalar('Metres', 0.1)})
    c, n, r = g.tex('Colour', 'weave_C', uv), g.tex('Normal', 'weave_N', uv, 'N'), g.tex('Mask', 'weave_R', uv, 'R')
    far = g.tex('MaskFar', 'limestone_R', g.node('Multiply', {'A': g.node('TextureCoordinate')}, const_b=0.8), 'R')
    gold = g.code('return M.b * G;', 1, M=(r, 'RGB'), G=g.scalar('Gold', 0))
    base = g.code('return C * T.rgb * lerp(0.80, 1.12, F.b);', 3, C=(c, 'RGB'), T=g.vector('Tint', (1, 1, 1)), F=(far, 'RGB'))
    # Cloth keeps how fuzzy it is where other surfaces keep their clear coat
    g.bundle(BaseColor=base, Normal=g.code('return normalize(float3(N.xy * S, N.z));', 3, N=(n, 'RGB'), S=g.scalar('Relief', 1)), Roughness=(r, 'G'), Metallic=gold,
             SubsurfaceColor=g.vector('Fuzz', (0.5, 0.5, 0.5)), ClearCoat=g.code('return 0.75 * (1.0 - G);', 1, G=gold))
    cloth = g.done(shading_model=unreal.MaterialShadingModel.MSM_CLOTH, two_sided=True, used_with_nanite=True)
    for name, t, metres, tint, fuzz, gilt in (('linencloth', 'weave', 0.10, (0.86, 0.77, 0.62), (0.42, 0.37, 0.28), 0), ('wool', 'weave', 0.12, (0.036, 0.080, 0.235), (0.05, 0.09, 0.22), 0), ('trim', 'key', 1.0, (1, 1, 1), (0.2, 0.16, 0.08), 1), ('sail', 'weave', 0.3, (0.90, 0.84, 0.72), (0.3, 0.28, 0.22), 0)):
        instance(f'MI_{name}', cloth, dict(Metres=metres, Gold=gilt), dict(Tint=tint, Fuzz=fuzz), dict(Colour=f'{t}_C', Normal=f'{t}_N', Mask=f'{t}_R'))

    # His eyes: a dark pupil that can widen in a lit amber iris, under a clear lens
    g = Graph('M_Eye')
    iris = g.code('''float2 p = float2(U.x, 1.0 - U.y); float r = length(p), a = atan2(p.y, p.x);
float ray = 0.5 + 0.5 * sin(a * 47.0 + sin(a * 13.0) * 2.0);
ray = lerp(ray, 0.5 + 0.5 * sin(a * 91.0 + r * 14.0), 0.4);
float open = smoothstep(P, P + 0.05, r) * (1.0 - smoothstep(0.86, 0.97, r));
float3 amber = lerp(float3(1.0, 0.36, 0.025), float3(0.42, 0.085, 0.004), smoothstep(P, 0.95, r)) * (0.35 + 0.8 * ray);
return amber * open;''', 3, U=g.node('TextureCoordinate'), P=g.scalar('Pupil', 0.42, use_custom_primitive_data=True, primitive_data_index=0))
    one = g.node('Constant', r=1.0)
    g.bundle(BaseColor=g.code('return I * 0.5 + 0.003;', 3, I=iris), EmissiveColor=g.code('return I * G;', 3, I=iris, G=g.scalar('Glow', 0.55)), Roughness=g.node('Constant', r=0.35), ClearCoat=one, ClearCoatRoughness=g.node('Constant', r=0.03))
    g.done(shading_model=unreal.MaterialShadingModel.MSM_CLEAR_COAT, used_with_nanite=True)

    # Still water, just stirred
    g = Graph('M_Water')
    ripple = g.code('''float2 p = W.xy * 0.01, d = 0;
for (int i = 0; i < 9; i++) {
  float a = i * 2.39996 + 0.7, k = 3.1 * pow(1.42, i);
  float2 w = float2(cos(a), sin(a));
  d += w * cos(dot(p, w) * k + T * sqrt(9.8 * k) * 0.35 + i * 1.7) * 0.0052;
}
float r = length(p);
d += p / max(r, 0.01) * cos(r * 38.0 - T * 5.0) * 0.004 * exp(-(r - 1.0) * 1.6);
return normalize(float3(-d, 1.0));''', 3, W=g.node('WorldPosition'), T=g.node('Time'))
    g.node('SingleLayerWaterMaterialOutput', {'ScatteringCoefficients': g.vector('Scatter', (0.0002, 0.0005, 0.0005)), 'AbsorptionCoefficients': g.vector('Absorb', (0.012, 0.0042, 0.0036))})
    g.out(BASE_COLOR=g.node('Constant3Vector', constant=unreal.LinearColor(0, 0, 0, 1)), ROUGHNESS=g.node('Constant', r=0.03), SPECULAR=g.node('Constant', r=0.26), NORMAL=ripple)
    g.done(shading_model=unreal.MaterialShadingModel.MSM_SINGLE_LAYER_WATER, tangent_space_normal=False)
    say('materials')


def mesh(name, folder='Meshes'):
    for path in (f'/Game/{folder}/{name}', f'/Game/{folder}/{name}/{name}', f'/Game/{folder}/{name}/StaticMeshes/{name}'):
        if lib.does_asset_exist(path):
            return lib.load_asset(path)
    raise RuntimeError(f'no mesh {name}')


def ghost(component):
    """Lets people pass through. Without the first line, the model's own collision comes back when the game starts."""
    if isinstance(component, unreal.StaticMeshComponent):
        component.set_editor_property('use_default_collision', False)
    component.set_collision_profile_name('NoCollision')


def dress():
    """Gives every model its materials, by slot name, and exact collision."""
    special = {'leather': 'M_Leather', 'papyrus': 'M_Papyrus', 'flame': 'M_Flame', 'leaf': 'M_Leaf', 'clay': 'M_Vase', 'water': 'M_Water', 'lens': 'M_Eye'}
    for f in sorted((ART / 'mesh').glob('*.glb')):
        m = mesh(f.stem)
        slots = []
        for i, s in enumerate(m.get_editor_property('static_materials')):
            slot = str(s.get_editor_property('material_slot_name'))
            m.set_material(i, lib.load_asset('/Game/Materials/' + special.get(slot, f'MI_{slot}')))
            slots.append(slot)
        body = m.get_editor_property('body_setup')
        if body:
            body.set_editor_property('collision_trace_flag', unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
        ns = m.get_editor_property('nanite_settings')
        ns.set_editor_property('enabled', f.stem not in ('Flames', 'Water'))
        m.set_editor_property('nanite_settings', ns)
        lib.save_loaded_asset(m)
        b = m.get_bounds()
        say(f'{f.stem} {slots} at {b.origin.to_tuple()} size {b.box_extent.to_tuple()}')


# ---------------------------------------------------------------- the visitor and the room

def blueprint(name, parent, folder='/Game/Visitor'):
    path = f'{folder}/{name}'
    if lib.does_asset_exist(path):
        return lib.load_asset(path)
    f = unreal.BlueprintFactory()
    f.set_editor_property('parent_class', parent)
    return tools.create_asset(name, folder, unreal.Blueprint, f)


def logic(bp, code, last, **variables):
    """Gives a Blueprint its variables and its event graph, written as text. `last` is a node that proves it all arrived."""
    from editor_toolset.toolsets.blueprint import BlueprintTools
    bel = unreal.BlueprintEditorLibrary
    have = [str(v) for v in bel.list_member_variable_names(bp, False)]
    for k in variables:
        if k not in have:
            BlueprintTools.add_variable(bp, k, 'float')
    bel.compile_blueprint(bp)
    cdo = unreal.get_default_object(bp.generated_class())
    for k, v in variables.items():
        cdo.set_editor_property(k, v)
    graph = bel.find_event_graph(bp)
    for node in BlueprintTools.find_nodes(graph):
        BlueprintTools.delete_node(node)
    # The tool only logs its own failures, so look at what it made
    BlueprintTools.write_graph_dsl(graph, code)
    nodes = BlueprintTools.find_nodes(graph)
    if last.lower() not in BlueprintTools.read_graph_dsl(graph).lower():
        raise RuntimeError(f'{bp.get_name()} is incomplete: no {last}; see the log above')
    say(f'{bp.get_name()}: {len(nodes)} nodes')
    bel.compile_blueprint(bp)
    lib.save_loaded_asset(bp)


# What the visitor can adjust on the Esc screen: the variable, and its label
SETTINGS = {'Mouse': 'Mouse sensitivity', 'Glide': 'Flying forward, back and sideways', 'Lift': 'Flying up and down'}


def visitor():
    """The person in the world: the mouse looks, W A S D walks, Shift runs, Space jumps, F takes wing, the wheel zooms, Esc shows the pointer."""
    kept = blueprint('BP_Settings', unreal.SaveGame)
    bp = blueprint('BP_Walker', unreal.Character)
    from editor_toolset.toolsets.blueprint import BlueprintTools
    for b in (kept, bp):
        # Slider positions from 0 to 1. At 0.6 a setting is at 100%, and each fifth doubles or halves it
        for k in SETTINGS:
            if k not in [str(v) for v in unreal.BlueprintEditorLibrary.list_member_variable_names(b, False)]:
                BlueprintTools.add_variable(b, k, 'float')
        unreal.BlueprintEditorLibrary.compile_blueprint(b)
    lib.save_loaded_asset(kept)
    sub, get = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem), unreal.SubobjectDataBlueprintFunctionLibrary
    parts = sub.k2_gather_subobject_data_for_blueprint(bp)
    names = [str(get.get_variable_name(get.get_data(h))) for h in parts]
    if 'Eye' not in names:
        handle, why = sub.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=parts[0], new_class=unreal.CameraComponent, blueprint_context=bp))
        sub.rename_subobject(handle, 'Eye')
        eye = get.get_object(get.get_data(handle))
        eye.set_editor_property('use_pawn_control_rotation', True)
        eye.set_editor_property('field_of_view', 78.0)
        eye.set_editor_property('relative_location', unreal.Vector(0, 0, 75))
        unreal.BlueprintEditorLibrary.compile_blueprint(bp)
    cdo = unreal.get_default_object(bp.generated_class())
    move = cdo.get_editor_property('character_movement')
    for k, v in dict(max_walk_speed=210.0, max_acceleration=1500.0, braking_deceleration_walking=1300.0, max_step_height=42.0, jump_z_velocity=430.0, air_control=0.35, max_fly_speed=4500.0,
                     braking_deceleration_flying=26000.0, perch_radius_threshold=12.0).items():
        move.set_editor_property(k, v)
    move.set_walkable_floor_angle(52.0)
    capsule = cdo.get_editor_property('capsule_component')
    capsule.set_editor_property('capsule_radius', 34.0)
    capsule.set_editor_property('capsule_half_height', 90.0)
    cdo.set_editor_property('base_eye_height', 75.0)
    cdo.set_editor_property('use_controller_rotation_yaw', False)
    held = lambda *keys: '(or ' * (len(keys) - 1) + ' '.join(f'(Game|Player|IsInputKeyDown :self pc :Key "{k}")' + (')' if i else '') for i, k in enumerate(keys))
    axis = lambda more, less: f'(- (select {held(*more)} 1.0 0.0) (select {held(*less)} 1.0 0.0))'
    hit = lambda k: f'(Game|Player|WasInputKeyJustPressed :self pc :Key "{k}")'
    times = lambda k: f'(Math|Float|Power 2.0 (- (* 5.0 (Variables|Default|Get{k})) 3.0))'
    remember = '\n      '.join(f'(Variables|Default|Set{k} (Class|BPSettings|Get{k} :self kept))' for k in SETTINGS)
    # The view fades in, which hides the moment when the leaves are still loading
    logic(bp, f'''(event EventBeginPlay
  (CameraFades|SetManualCameraFade :self (Game|GetPlayerCameraManager 0) :InFadeAmount 1.0 :Color (Utilities|Struct|MakeLinearColor 0.0 0.0 0.0 1.0))
  (CameraFades|StartCameraFade :self (Game|GetPlayerCameraManager 0) :FromAlpha 1.0 :ToAlpha 0.0 :Duration 2.5 :Color (Utilities|Struct|MakeLinearColor 0.0 0.0 0.0 1.0))
  (bind kept (Utilities|Casting|CastToBP_Settings :Object (SaveGame|LoadGamefromSlot :SlotName "Settings" :UserIndex 0))
    (:then
      {remember})
    (:CastFailed)))
(event EventTick (DeltaSeconds)
  (bind pc (Game|GetPlayerController 0))
  (bind shown (Class|PlayerController|GetShowMouseCursor :self pc))
  (Variables|Default|SetFovGoal (Math|Float|Clamp(Float) (+ (Variables|Default|GetFovGoal) (* 6.0 (- (select {hit('MouseScrollDown')} 1.0 0.0) (select {hit('MouseScrollUp')} 1.0 0.0)))) 26.0 84.0))
  (Variables|Default|SetFov (Math|Interpolation|FInterpTo (Variables|Default|GetFov) (Variables|Default|GetFovGoal) DeltaSeconds 8.0))
  (Class|CameraComponent|SetFieldOfView :self (Variables|Default|GetEye) :FieldOfView (Variables|Default|GetFov))
  (bind rot (Pawn|GetControlRotation :self pc))
  (bind (dx dy) (Game|Player|GetInputMouseDelta :self pc))
  (bind look (select shown 0.0 (* 2.5 {times('Mouse')})))
  (bind yaw (+ (+ (.yaw rot) (* dx look)) (* (* {axis(['Right'], ['Left'])} 80.0) DeltaSeconds)))
  (bind pitch (Math|Float|Clamp(Float) (+ (Math|Rotator|NormalizeAxis (.pitch rot)) (* dy look)) -80.0 85.0))
  (Pawn|SetControlRotation :self pc :NewRotation (Math|Rotator|MakeRotator :Roll 0.0 :Pitch pitch :Yaw yaw))
  (bind ahead {axis(['W', 'Up'], ['S', 'Down'])})
  (bind aside {axis(['D'], ['A'])})
  (bind here (Transformation|GetActorLocation :self self))
  (bind out (> (Math|Vector|VectorLengthXY here) 1500.0))
  (bind low (- -1600.0 (.z here)))
  (bind wet (> low -30.0))
  (bind fast {held('LeftShift', 'RightShift')})
  (bind legs (Variables|Character|GetCharacterMovement))
  (bind now (Utilities|Time|GetGameTimeinSeconds))
  (if (and {hit('F')} (> now (Variables|Default|GetWingsAt)))
    (Variables|Default|SetWingsAt (+ now 0.35))
    (Variables|Default|SetWings (- 1.0 (Variables|Default|GetWings)))
    (if (> (Variables|Default|GetWings) 0.5)
      (Pawn|Components|CharacterMovement|SetMovementMode :self legs :NewMovementMode "MOVE_Flying")
      (else
        (Components|Movement|StopMovementImmediately :self legs)
        (Pawn|Components|CharacterMovement|SetMovementMode :self legs :NewMovementMode "MOVE_Falling"))))
  (bind flying (> (Variables|Default|GetWings) 0.5))
  (if (and (and (not flying) (> low 45.0)) (< (Variables|Default|GetSwim) 0.5))
    (Variables|Default|SetSwim 1.0)
    (Pawn|Components|CharacterMovement|SetMovementMode :self legs :NewMovementMode "MOVE_Flying")
    (elif (and (> (Variables|Default|GetSwim) 0.5) (or flying (< low 28.0)))
      (Variables|Default|SetSwim 0.0)
      (if (not flying)
        (Pawn|Components|CharacterMovement|SetMovementMode :self legs :NewMovementMode "MOVE_Falling"))))
  (bind swimming (> (Variables|Default|GetSwim) 0.5))
  (Class|CharacterMovementComponent|SetMaxWalkSpeed :self legs :MaxWalkSpeed (select wet 170.0 (select fast (select out 760.0 440.0) 210.0)))
  (bind dive (and swimming (or (> low 110.0) (< pitch -22.0))))
  (bind heading (Math|Rotator|MakeRotator :Roll 0.0 :Pitch (select (or flying dive) pitch 0.0) :Yaw yaw))
  (bind way (+ (* (Math|Vector|GetForwardVector heading) ahead) (* (Math|Vector|GetRightVector heading) aside)))
  (bind rise (- (select (Game|Player|IsInputKeyDown :self pc :Key "SpaceBar") 1.0 0.0) (select (Game|Player|IsInputKeyDown :self pc :Key "LeftControl") 1.0 0.0)))
  (bind cruise (select swimming (select fast 430.0 200.0) (select (> low 60.0) (select fast 2600.0 900.0) (select out (select fast 22000.0 4500.0) 400.0))))
  (bind float (select (and swimming (and (< low 110.0) (not (and dive {held('W', 'Up')})))) (Math|Float|Clamp(Float) (/ (- low 43.0) 60.0) -1.0 1.0) 0.0))
  (bind near (Math|Float|Clamp(Float) (/ (- low 45.0) 90.0) 0.0 1.0))
  (bind lift (Math|Float|Max(Float) (select (< rise 0.0) rise (+ (* rise (select swimming near 1.0)) float)) (select (> low 4600.0) 0.0 -1.0)))
  (bind push (+ (* (Math|Vector|Normalize way) (* cruise (select swimming 1.0 {times('Glide')}))) (Math|Vector|MakeVector 0.0 0.0 (* lift (* cruise (select swimming 1.0 {times('Lift')}))))))
  (bind pace (Math|Vector|VectorLength push))
  (Class|CharacterMovementComponent|SetMaxFlySpeed :self legs :MaxFlySpeed (Math|Float|Max(Float) pace 50.0))
  (Class|CharacterMovementComponent|SetMaxAcceleration :self legs :MaxAcceleration (select flying (+ 9000.0 (* 1.5 pace)) (select swimming 700.0 1500.0)))
  (Class|CharacterMovementComponent|SetBrakingDecelerationFlying :self legs :BrakingDecelerationFlying (+ (select swimming 260.0 9000.0) (* 2.0 (Math|Vector|VectorLength (Transformation|GetVelocity :self self)))))
  (Pawn|Input|AddMovementInput :WorldDirection (Math|Vector|Normalize (select (or flying swimming) push way)) :ScaleValue 1.0)
  (if (and {hit('SpaceBar')} (not (or flying swimming)))
    (Character|Jump))
  (if (and {hit('SpaceBar')} (and swimming (< low 62.0)))
    (Pawn|Components|CharacterMovement|SetMovementMode :self legs :NewMovementMode "MOVE_Falling")
    (Character|LaunchCharacter :LaunchVelocity (Math|Vector|MakeVector 0.0 0.0 560.0) :bXYOverride false :bZOverride true))
  (if shown
    (if (or {hit('Escape')} (and {hit('LeftMouseButton')} (< (Variables|Default|GetOnPanel) 0.5)))
      (Class|PlayerController|SetShowMouseCursor :self pc :bShowMouseCursor false)
      (Input|SetInputModeGameOnly :PlayerController pc))
    (elif {hit('Escape')}
      (Class|PlayerController|SetShowMouseCursor :self pc :bShowMouseCursor true)
      (Input|SetInputModeGameAndUI :PlayerController pc :bHideCursorDuringCapture false))))
''', 'SetInputModeGameAndUI', Fov=78.0, FovGoal=78.0, Wings=0.0, Swim=0.0, WingsAt=0.0, OnPanel=0.0, **{k: 0.6 for k in SETTINGS})

    # One line of help, which fades after a few seconds. While the pointer is out, a panel of sliders
    hud = blueprint('BP_Hint', unreal.HUD)
    font = '"/Engine/EngineFonts/Roboto.Roboto"'
    hud_v = lambda k: f'(Variables|Default|Get{k})'

    def words(text, x, y, scale, light, colour='1.0 0.93 0.80'):
        return f"""(HUD|DrawText :Text {text} :TextColor (Math|Color|MakeColor 0.0 0.0 0.0 (* {light} 0.7)) :ScreenX (+ {x} 1.5) :ScreenY (+ {y} 1.5) :Font {font} :Scale {scale})
      (HUD|DrawText :Text {text} :TextColor (Math|Color|MakeColor {colour} {light}) :ScreenX {x} :ScreenY {y} :Font {font} :Scale {scale})
      """
    block = lambda colour, x, y, w, h: f'(HUD|DrawRect :RectColor (Math|Color|MakeColor {colour}) :ScreenX {x} :ScreenY {y} :ScreenW {w} :ScreenH {h})\n      '
    panel = block('0.012 0.010 0.008 0.80', 'px', 'py', '(* u 480.0)', '(* u 292.0)') + block('0.75 0.52 0.20 0.9', 'px', 'py', '(* u 480.0)', '(* u 2.0)')
    panel += words('"Settings"', '(+ px (* u 32.0))', '(+ py (* u 20.0))', '(* u 1.35)', '1.0')
    drag, store = '', ''
    for i, (k, label) in enumerate(SETTINGS.items()):
        top = 66.0 + 60.0 * i
        now = f'(Class|BPWalker|Get{k} :self who)'
        drag += f"""(if (and pressed (and onx (and (>= my (+ py (* u {top - 4}))) (< my (+ py (* u {top + 52}))))))
        (Variables|Default|SetGrab {i + 1}.0))
      (if (and down (== (Math|Float|Round {hud_v('Grab')}) {i + 1}))
        (Class|BPWalker|Set{k} :self who :{k} (/ (Math|Float|Round (* 50.0 (Math|Float|Clamp(Float) (/ (- mx bx) bw) 0.0 1.0))) 50.0)))
      """
        panel += f'(bind t{i} {now})\n      ' + words(f'"{label}"', 'bx', f'(+ py (* u {top}))', 'u', '0.95')
        panel += words(f'(Utilities|String|Append (Utilities|String|ToString(Integer) (Math|Float|Round (* 100.0 (Math|Float|Power 2.0 (- (* 5.0 t{i}) 3.0))))) "%")', '(+ bx (- bw (* u 42.0)))', f'(+ py (* u {top}))', 'u', '0.95')
        bar = f'(+ py (* u {top + 32}))'
        panel += block('0.25 0.21 0.16 1.0', 'bx', bar, 'bw', '(* u 4.0)') + block('0.75 0.52 0.20 1.0', 'bx', bar, f'(* bw t{i})', '(* u 4.0)')
        # A small mark at 100%, and the handle
        panel += block('0.60 0.55 0.46 1.0', '(+ bx (* bw 0.6))', f'(+ py (* u {top + 27}))', '(* u 1.5)', '(* u 14.0)')
        panel += block('1.0 0.90 0.70 1.0', f'(+ bx (- (* bw t{i}) (* u 5.0)))', f'(+ py (* u {top + 24}))', '(* u 10.0)', '(* u 20.0)')
    panel += words('"In air and water:  Space up   |   Left Ctrl down   |   Shift faster   |   F flies or lands"', 'bx', '(+ py (* u 256.0))', '(* u 0.86)', '0.75')
    store = '\n            '.join(f'(Class|BPSettings|Set{k} :self kept :{k} (Class|BPWalker|Get{k} :self who))' for k in SETTINGS)
    logic(hud, f"""(event EventReceiveDrawHUD (SizeX SizeY)
  (bind pc (Game|GetPlayerController 0))
  (bind shown (Class|PlayerController|GetShowMouseCursor :self pc))
  (bind text (Utilities|String|SelectString :A "Esc or click outside to go back in   |   Alt + F4 to leave" :B "Move the mouse to look   |   W A S D to walk   |   Shift to go faster   |   Space to jump   |   F to fly   |   Wheel to zoom   |   Esc for settings" :bPickA shown))
  (bind u (/ SizeY 720.0))
  (bind (w h) (HUD|GetTextSize :Text text :Font {font} :Scale u))
  (bind light (select shown 0.9 (Math|Float|Clamp(Float) (/ (- 12.0 (Utilities|Time|GetGameTimeinSeconds)) 2.0) 0.0 0.9)))
  {words('text', '(/ (- SizeX w) 2.0)', '(* SizeY 0.93)', 'u', 'light')}
  (bind px (/ (- SizeX (* u 480.0)) 2.0))
  (bind py (/ (- SizeY (* u 292.0)) 2.0))
  (bind bx (+ px (* u 32.0)))
  (bind bw (* u 416.0))
  (bind who (Utilities|Casting|CastToBP_Walker :Object (Game|GetPlayerPawn 0))
    (:then
      (if shown
      (bind (mx my) (Game|Player|GetMousePosition :self pc))
      (bind onx (and (>= mx px) (< mx (+ px (* u 480.0)))))
      (bind pressed (Game|Player|WasInputKeyJustPressed :self pc :Key "LeftMouseButton"))
      (bind down (Game|Player|IsInputKeyDown :self pc :Key "LeftMouseButton"))
      (Class|BPWalker|SetOnPanel :self who :OnPanel (select (or (> {hud_v('Grab')} 0.5) (and onx (and (>= my py) (< my (+ py (* u 292.0)))))) 1.0 0.0))
      {drag}{panel}(if (and (not down) (> {hud_v('Grab')} 0.5))
        (Variables|Default|SetGrab 0.0)
        (bind kept (Utilities|Casting|CastToBP_Settings :Object (SaveGame|CreateSaveGameObject :SaveGameClass "/Game/Visitor/BP_Settings.BP_Settings_C"))
          (:then
            {store}
            (SaveGame|SaveGametoSlot :SaveGameObject kept :SlotName "Settings" :UserIndex 0))
          (:CastFailed)))))
    (:CastFailed)))
""", 'SaveGametoSlot', Grab=0.0)

    # An oil lamp's light, which never burns quite evenly
    flame = blueprint('BP_Flame', unreal.PointLight)
    light = unreal.get_default_object(flame.generated_class()).point_light_component
    light.set_mobility(unreal.ComponentMobility.MOVABLE)
    for k, v in dict(intensity_units=unreal.LightUnits.CANDELAS, intensity=12.5, source_radius=9.0, use_temperature=True, temperature=2700.0, attenuation_radius=900.0, indirect_lighting_intensity=1.4).items():
        light.set_editor_property(k, v)
    logic(flame, '''(event EventTick (DeltaSeconds)
  (bind at (Transformation|GetActorLocation))
  (bind t (+ (Utilities|Time|GetGameTimeinSeconds) (+ (* (.x at) 0.37) (* (.y at) 0.61))))
  (bind flicker (+ (* 0.05 (Math|Trig|Sin(Radians) (* t 7.3))) (+ (* 0.04 (Math|Trig|Sin(Radians) (* t 11.9))) (* 0.05 (Math|Trig|Sin(Radians) (* t 2.1))))))
  (Rendering|Components|Light|SetIntensity :self (Variables|Light|GetPointLightComponent) :NewIntensity (* 12.5 (+ 1.0 flicker))))
''', 'SetIntensity')

    # A boat rides the slow swell: it lifts, rolls and nods, each in its own time
    boat = blueprint('BP_Boat', unreal.StaticMeshActor)
    unreal.get_default_object(boat.generated_class()).static_mesh_component.set_mobility(unreal.ComponentMobility.MOVABLE)
    wave = lambda speed, off: f'(Math|Trig|Sin(Radians) (+ (* t {speed}) (* own {off})))'
    logic(boat, f'''(event EventBeginPlay
  (bind at (Transformation|GetActorLocation :self self))
  (bind turned (Transformation|GetActorRotation :self self))
  (Variables|Default|SetRestZ (.z at))
  (Variables|Default|SetRestYaw (.yaw turned)))
(event EventTick (DeltaSeconds)
  (bind at (Transformation|GetActorLocation :self self))
  (bind t (Utilities|Time|GetGameTimeinSeconds))
  (bind own (+ (* (.x at) 0.0017) (* (.y at) 0.0023)))
  (bind lift (+ (Variables|Default|GetRestZ) (+ (* 3.5 {wave(0.85, 1.0)}) (* 1.6 {wave(1.55, 1.7)}))))
  (bind tilt (Math|Rotator|MakeRotator :Roll (+ (* 2.1 {wave(1.05, 2.1)}) (* 0.8 {wave(1.9, 0.6)})) :Pitch (* 1.1 {wave(0.8, 1.3)}) :Yaw (+ (Variables|Default|GetRestYaw) (* 1.6 {wave(0.23, 0.9)}))))
  (Transformation|SetActorLocationAndRotation :self self :NewLocation (Math|Vector|MakeVector (.x at) (.y at) lift) :NewRotation tilt))
''', 'SetActorLocationAndRotation', RestZ=0.0, RestYaw=0.0)

    who = blueprint('BP_Controller', unreal.PlayerController)
    gm = blueprint('BP_GameMode', unreal.GameModeBase)
    g = unreal.get_default_object(gm.generated_class())
    for k, v in dict(default_pawn_class=bp, player_controller_class=who, hud_class=hud).items():
        g.set_editor_property(k, v.generated_class())
    for b in (who, gm):
        unreal.BlueprintEditorLibrary.compile_blueprint(b)
        lib.save_loaded_asset(b)
    # The earlier visitor could only glide over a flat floor
    lib.delete_asset('/Game/Visitor/BP_Visitor')
    say('visitor')


def mnemon():
    """The librarian: his body, and the habits that make him seem alive."""
    parts = json.loads((ART / 'mnemon.json').read_text())
    bp = blueprint('BP_Mnemon', unreal.Actor, '/Game/Mnemon')
    bel, sub, get = unreal.BlueprintEditorLibrary, unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem), unreal.SubobjectDataBlueprintFunctionLibrary
    handles = {str(get.get_variable_name(get.get_data(h))): h for h in sub.k2_gather_subobject_data_for_blueprint(bp)}

    def part(name, kind, on, at=(0, 0, 0), quat=(0, 0, 0, 1)):
        """Adds a component, or finds it, and puts it in its place on the one that carries it."""
        if name not in handles:
            carrier = handles[on] if on else next(iter(sub.k2_gather_subobject_data_for_blueprint(bp)[1:]), None)
            handle, why = sub.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=carrier, new_class=kind, blueprint_context=bp))
            sub.rename_subobject(handle, name)
            handles[name] = handle
        c = get.get_object(get.get_data(handles[name]))
        x, y, z, w = quat
        c.set_editor_property('relative_location', unreal.Vector(at[0] * 100, -at[1] * 100, at[2] * 100))
        c.set_editor_property('relative_rotation', unreal.Quat(-x, y, -z, w).rotator())
        return c
    order = sorted(parts, key=lambda n: (n != 'Figure', n != 'Neck'))
    for name in order:
        q = parts[name]
        on, place = q['on'], (q['at'], q['quat'])
        if name in ('Figure', 'Neck'):
            part(name, unreal.SceneComponent, on, *place)
            continue
        if abs(q['quat'][3]) < 0.99999:
            # A slanted hinge, so that the part can turn about its own axes
            part(name + 'Hinge', unreal.SceneComponent, on, *place)
            on, place = name + 'Hinge', ()
        c = part(name, unreal.StaticMeshComponent, on, *place)
        c.set_editor_property('static_mesh', mesh('Mnemon' + name))
        ghost(c)
    # A little light of his own, so his face is never lost in the shade
    glow = part('Glow', unreal.PointLightComponent, 'Figure', (1.05, -0.45, 2.15))
    for k, v in dict(intensity_units=unreal.LightUnits.CANDELAS, intensity=1.6, source_radius=12.0, use_temperature=True, temperature=5400.0, attenuation_radius=320.0, cast_shadows=False,
                     volumetric_scattering_intensity=0.0, indirect_lighting_intensity=0.0).items():
        glow.set_editor_property(k, v)
    bel.compile_blueprint(bp)

    v = lambda k: f'(Variables|Default|Get{k})'
    put = lambda k, x: f'  (Variables|Default|Set{k} {x})\n'
    rand = lambda a, b: f'(Math|Random|RandomFloatinRange {a} {b})'
    clamp = lambda x, a, b: f'(Math|Float|Clamp(Float) {x} {a} {b})'
    sin = lambda x: f'(Math|Trig|Sin(Radians) {x})'
    ease = lambda k, to, speed: put(k, f'(Math|Interpolation|FInterpTo {v(k)} {to} dt {speed})')
    on = lambda k: f'(> {v(k)} 0.5)'
    turn = lambda what, roll='0.0', pitch='0.0', yaw='0.0': f'  (Transformation|SetRelativeRotation :self {v(what)} :NewRotation (Math|Rotator|MakeRotator :Roll {roll} :Pitch {pitch} :Yaw {yaw}))\n'
    square = lambda k: f'(* {v(k)} {v(k)})'
    code = '''(event EventTick (DeltaSeconds)
  (bind dt (Math|Float|Min(Float) DeltaSeconds 0.033))
  (bind t (Utilities|Time|GetGameTimeinSeconds))
  (bind eye (Transformation|GetWorldLocation :self (Variables|Default|GetNeck)))
  (bind you (Transformation|GetActorLocation :self (Game|GetPlayerPawn 0)))
  (bind way (Math|Rotator|FindLookatRotation eye you))
'''
    code += put('Near', '(Math|Vector|VectorLengthXY (- you eye))')
    code += put('ToYaw', '(Math|Rotator|NormalizeAxis (- (.yaw way) (.yaw (Transformation|GetActorRotation :self self))))') + put('ToPitch', '(.pitch way)')
    # Between glances he goes back to his notes, unless someone is close
    code += put('NoteUntil', f"(select (> t {v('NextNote')}) (+ t {rand(3.0, 5.5)}) {v('NoteUntil')})")
    code += put('NextNote', f"(select (> t {v('NextNote')}) (+ {v('NoteUntil')} {rand(10.0, 20.0)}) {v('NextNote')})")
    code += put('Noting', f"(select (and (< t {v('NoteUntil')}) (> {v('Near')} 330.0)) 1.0 0.0)")
    # An owl holds its head still, then moves it all at once
    code += put('OffYaw', f"(- {v('ToYaw')} {v('GoalYaw')})") + put('OffPitch', f"(- {v('ToPitch')} {v('GoalPitch')})")
    code += put('Now', f"(select (or (or (> t {v('NextLook')}) {on('Noting')}) (> (+ {square('OffYaw')} {square('OffPitch')}) 60.0)) 1.0 0.0)")
    code += put('GoalYaw', f"(select {on('Now')} (select {on('Noting')} 1.0 {clamp(v('ToYaw'), -135.0, 135.0)}) {v('GoalYaw')})")
    code += put('GoalPitch', f"(select {on('Now')} (select {on('Noting')} -34.0 {clamp(v('ToPitch'), -34.0, 28.0)}) {v('GoalPitch')})")
    code += put('NextLook', f"(select {on('Now')} (+ t {rand(0.35, 1.1)}) {v('NextLook')})")
    # Now and then he tilts it, to think
    code += put('Now', f"(select (> t {v('NextTilt')}) 1.0 0.0)")
    code += put('GoalRoll', f"(select {on('Now')} (select (or (> {square('GoalRoll')} 1.0) {on('Noting')}) 0.0 (* (select (< {rand(0.0, 1.0)} 0.5) -1.0 1.0) {rand(9.0, 22.0)})) {v('GoalRoll')})")
    code += put('NextTilt', f"(select {on('Now')} (+ t (select (> {square('GoalRoll')} 1.0) {rand(1.6, 3.2)} {rand(5.0, 11.0)})) {v('NextTilt')})")
    for k, stiff in (('Yaw', 95.0), ('Pitch', 95.0), ('Roll', 60.0)):
        code += put('V' + k, f"(+ {v('V' + k)} (* (- (* (- {v('Goal' + k)} {v('Look' + k)}) {stiff}) (* {v('V' + k)} {1.84 * math.sqrt(stiff):.3f})) dt))")
        code += put('Look' + k, f"(+ {v('Look' + k)} (* {v('V' + k)} dt))")
    # The head can go most of the way round; the body follows when it has gone too far
    code += put('Strained', f"(select (> {square('ToYaw')} 4300.0) (+ {v('Strained')} dt) 0.0)")
    code += put('Turning', f"(select (< {square('ToYaw')} 36.0) 0.0 (select (> {v('Strained')} 0.8) 1.0 {v('Turning')}))")
    code += ease('Turn', f"(* {v('Turning')} {clamp(v('ToYaw'), -55.0, 55.0)})", 3.5)
    code += put('Step', f"(* (* {v('Turn')} 1.6) dt)")
    code += f"  (Transformation|AddActorWorldRotation :self self :DeltaRotation (Math|Rotator|MakeRotator :Roll 0.0 :Pitch 0.0 :Yaw {v('Step')}))\n"
    code += put('LookYaw', f"(- {v('LookYaw')} {v('Step')})") + put('GoalYaw', f"(- {v('GoalYaw')} {v('Step')})")
    code += turn('Neck', v('LookRoll'), v('LookPitch'), v('LookYaw'))
    # Blinks, sometimes twice
    code += put('Now', f"(select (> t {v('NextBlink')}) 1.0 0.0)")
    code += put('BlinkAt', f"(select {on('Now')} t {v('BlinkAt')})")
    code += put('NextBlink', f"(select {on('Now')} (+ t (select (< {rand(0.0, 1.0)} 0.2) 0.45 {rand(2.5, 7.0)})) {v('NextBlink')})")
    code += put('Shut', sin('(* 3.14159 ' + clamp(f"(/ (- t {v('BlinkAt')}) 0.24)", 0.0, 1.0) + ')'))
    code += ease('Rest', f"(select {on('Noting')} 17.0 41.0)", 8.0)
    code += put('Lid', f"(- {v('Rest')} (* (+ 90.0 {v('Rest')}) {v('Shut')}))")
    code += turn('LidLeft', pitch=v('Lid')) + turn('LidRight', pitch=v('Lid'))
    # Pupils widen for someone close, and the brows lift with a tilted head
    code += ease('Pupil', f"(select (< {v('Near')} 260.0) 0.56 0.42)", 3.0)
    code += f"  (Rendering|Material|SetCustomPrimitiveDataFloat :self {v('Eyes')} :DataIndex 0 :Value {v('Pupil')})\n"
    code += put('Brow', f"(* 0.28 (select (> {v('LookRoll')} 0.0) {v('LookRoll')} (- 0.0 {v('LookRoll')})))")
    code += turn('BrowLeft', roll=v('Brow')) + turn('BrowRight', roll=f"(- 0.0 {v('Brow')})")
    code += ease('Write', v('Noting'), 5.0)
    code += turn('Arm', roll=f"(* -1.7 (- 1.0 {v('Write')}))", pitch=f"(- (* -0.7 {sin('(* t 0.7)')}) (* (* 0.7 {v('Write')}) {sin('(* t 13.0)')}))",
                 yaw=f"(- (* 1.7 (- 1.0 {v('Write')})) (* {v('Write')} (+ (* 1.2 {sin('(* t 2.1)')}) (* 0.8 {sin('(* t 9.5)')}))))")
    code += turn('Figure', roll=f"(* 0.26 {sin('(* t 0.55)')})", pitch=f"(* 0.23 {sin('(* t 0.43)')})")
    code += turn('Keys', roll=f"(* 1.7 {sin('(* t 1.3)')})") + ')'
    names = 'Near ToYaw ToPitch NoteUntil Noting OffYaw OffPitch Now GoalYaw GoalPitch GoalRoll NextLook VYaw VPitch VRoll LookYaw LookPitch LookRoll Strained Turning Turn Step BlinkAt Shut Lid Brow Write'
    logic(bp, code, 'SetRelativeRotation', **{k: 0.0 for k in names.split()}, NextNote=9.0, NextTilt=5.0, NextBlink=2.0, Rest=41.0, Pupil=0.42)


def level():
    dress()
    levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    if lib.does_asset_exist('/Game/Library'):
        levels.load_level('/Game/Library')
        for a in actors.get_all_level_actors():
            # Volumes are brushes too, and must go; the editor's own brush must stay
            if not isinstance(a, unreal.WorldSettings) and type(a) is not unreal.Brush:
                actors.destroy_actor(a)
    else:
        levels.new_level('/Game/Library')
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()

    def spawn(cls, label, at=(0, 0, 0), rot=(0, 0, 0)):
        a = actors.spawn_actor_from_class(cls, unreal.Vector(*at), unreal.Rotator(pitch=rot[0], yaw=rot[1], roll=rot[2]))
        a.set_actor_label(label)
        return a

    layout = json.loads((ART / 'layout.json').read_text())
    turns = layout.pop('turns')
    for f in sorted((ART / 'mesh').glob('*.glb')):
        if f.stem.startswith(('Book', 'Scroll', 'Mnemon', 'Leaf')) and f.stem != 'Leaves':
            continue
        for i, turn in enumerate(turns.get(f.stem, [0.0])):
            a = spawn(unreal.StaticMeshActor, f'{f.stem}_{i}' if f.stem in turns else f.stem, rot=(0, -turn, 0))
            a.set_folder_path('Room')
            c = a.static_mesh_component
            c.set_static_mesh(mesh(f.stem))
            c.set_default_custom_primitive_data_float(0, float(i))
            if f.stem == 'Flames':
                c.set_cast_shadow(False)
                c.set_editor_property('affect_dynamic_indirect_lighting', False)
            if f.stem == 'Lamp':
                # Its light hangs just above the bowl, whose shadow would black out the lower shelves
                c.set_cast_shadow(False)
            if f.stem == 'Water':
                ghost(c)

    # Every book and scroll is its own instance, held bay by bay
    sub = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    get = unreal.SubobjectDataBlueprintFunctionLibrary
    bay_of = lambda i: round(1 - math.degrees(math.atan2(i['at'][1], i['at'][0])) / 36) % 10
    for kind, items in layout.items():
        for bay in range(10):
            here = [i for i in items if bay_of(i) == bay]
            holder = spawn(unreal.Actor, f'{kind.capitalize()}_{bay}')
            holder.set_folder_path('Shelves')
            root = sub.k2_gather_subobject_data_for_instance(holder)[0]
            for name in sorted({i['mesh'] for i in here}):
                mine = [i for i in here if i['mesh'] == name]
                handle, why = sub.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=root, new_class=unreal.InstancedStaticMeshComponent, blueprint_context=None))
                comp = get.get_object(get.get_data(handle))
                if not comp:
                    raise RuntimeError(f'no component: {why}')
                comp.set_static_mesh(mesh(name))
                comp.set_mobility(unreal.ComponentMobility.STATIC)
                ghost(comp)
                comp.set_num_custom_data_floats(5)
                places = []
                for i in mine:
                    (x, y, z), (qx, qy, qz, qw) = i['at'], i['quat']
                    places.append(unreal.Transform(unreal.Vector(x * 100, -y * 100, z * 100), unreal.Quat(-qx, qy, -qz, qw).rotator(), unreal.Vector(*i['scale'])))
                comp.add_instances(places, False, True)
                for k, i in enumerate(mine):
                    for d, v in enumerate((*i['tint'], i['cell'], i['rand'])):
                        comp.set_custom_data_value(k, d, v, k == len(mine) - 1 and d == 4)
        say(f'{kind}: {len(items)}')

    def at(turn, radius, height=0.0):
        """A place in the room: degrees round from the first Muse's bay, and centimetres."""
        return math.cos(math.radians(turn)) * radius, -math.sin(math.radians(turn)) * radius, height

    air(spawn)
    # A beam through the oculus, as at midday, falls on the floor across the pool from the door
    oculus, patch = unreal.Vector(0, 0, 2320), unreal.Vector(*at(250, 560))
    aim = unreal.MathLibrary.find_look_at_rotation(oculus, patch)
    back = (oculus - patch).normal()
    beam = spawn(unreal.SpotLight, 'Beam', (oculus + back * 9000).to_tuple(), (aim.pitch, aim.yaw, 0)).spot_light_component
    beam.set_mobility(unreal.ComponentMobility.MOVABLE)
    reach = 92.0 ** 2
    for k, v in dict(intensity_units=unreal.LightUnits.CANDELAS, intensity=16.0 * reach, inner_cone_angle=1.42, outer_cone_angle=1.46, attenuation_radius=14000.0, source_radius=42.0, use_temperature=True, temperature=5400.0,
                     indirect_lighting_intensity=6.0, volumetric_scattering_intensity=float(os.environ.get('KEEPER_SHAFT', '40')), cast_volumetric_shadow=True).items():
        beam.set_editor_property(k, v)
    dust = spawn(unreal.StaticMeshActor, 'Dust', (0, 0, 1200))
    dust.static_mesh_component.set_static_mesh(lib.load_asset('/Engine/BasicShapes/Cube'))
    dust.static_mesh_component.set_material(0, lib.load_asset('/Game/Materials/M_Dust'))
    ghost(dust.static_mesh_component)
    dust.static_mesh_component.set_cast_shadow(False)
    dust.set_actor_scale3d(unreal.Vector(24, 24, 24.6))

    def point(label, at, power, radius, kelvin, reach, indirect=1.0):
        l = spawn(unreal.PointLight, label, at).point_light_component
        l.set_mobility(unreal.ComponentMobility.MOVABLE)
        for k, v in dict(intensity_units=unreal.LightUnits.CANDELAS, intensity=power, source_radius=radius, use_temperature=True, temperature=kelvin, attenuation_radius=reach, indirect_lighting_intensity=indirect).items():
            l.set_editor_property(k, v)
        return l

    def panel(label, at, pitch, power, w, kelvin, reach, shadows=True):
        """A wide soft light that leaves no highlight of its own."""
        l = spawn(unreal.RectLight, label, at, (pitch, 0, 0)).rect_light_component
        l.set_mobility(unreal.ComponentMobility.MOVABLE)
        for k, v in dict(intensity_units=unreal.LightUnits.CANDELAS, intensity=power, source_width=w, source_height=w, barn_door_length=0.0, use_temperature=True, temperature=kelvin,
                         attenuation_radius=reach, specular_scale=0.0, volumetric_scattering_intensity=0.0, indirect_lighting_intensity=1.5, cast_shadows=shadows).items():
            l.set_editor_property(k, v)
    panel('SkyThroughOculus', (0, 0, 2290), -90, 210.0, 400.0, 7600.0, 4000.0)
    panel('GlowOffTheFloor', at(250, 560, 4), 90, 42.0, 330.0, 5000.0, 2200.0, shadows=False)
    # Daylight thrown back from the dome onto the gallery's shelves
    l = point('GalleryGlow', (0, 0, 1020), 150.0, 150.0, 4600, 1700)
    for k, v in dict(cast_shadows=False, specular_scale=0.0, volumetric_scattering_intensity=0.0).items():
        l.set_editor_property(k, v)
    # One light stands for a lamp's three flames; a light for each would halve the frame rate
    for n, turn in enumerate(turns['Lamp']):
        l = spawn(lib.load_blueprint_class('/Game/Visitor/BP_Flame'), f'Flame{n}', at(turn, 1020, 396))
        l.set_folder_path('Lamps')

    # Indoors the picture is set for lamplight; outside, the eye adapts to the day
    look = dict(auto_exposure_method=unreal.AutoExposureMethod.AEM_HISTOGRAM, auto_exposure_min_brightness=0.5, auto_exposure_max_brightness=0.5, auto_exposure_bias=float(os.environ.get('KEEPER_EV', '0.6')),
                local_exposure_highlight_contrast_scale=0.65, local_exposure_shadow_contrast_scale=0.72, bloom_intensity=0.5, vignette_intensity=0.35, motion_blur_amount=0.0,
                lumen_final_gather_quality=1.0, lumen_scene_lighting_quality=1.0, lumen_scene_detail=2.0, lumen_reflection_quality=1.0, lumen_max_trace_distance=6000.0,
                lumen_ray_lighting_mode=unreal.LumenRayLightingModeOverride.HIT_LIGHTING_FOR_REFLECTIONS, film_grain_intensity=0.0)
    day = look | dict(auto_exposure_min_brightness=0.55, auto_exposure_max_brightness=5.0, local_exposure_shadow_contrast_scale=0.55, auto_exposure_bias=float(os.environ.get('KEEPER_DAY', '0.35')), auto_exposure_speed_up=2.2, auto_exposure_speed_down=1.4,
                      lumen_max_trace_distance=20000.0, lumen_scene_detail=1.0, vignette_intensity=0.25, bloom_intensity=0.45, lumen_scene_view_distance=20000.0)
    for name, values, inside in (('Daylight', day, False), ('Look', look, True)):
        pp = spawn(unreal.PostProcessVolume, name, (0, 0, 1180) if inside else (0, 0, 0))
        pp.set_editor_property('unbound', not inside)
        if inside:
            pp.set_actor_scale3d(unreal.Vector(11.7, 11.7, 12.2))
            pp.set_editor_property('priority', 1.0)
            pp.set_editor_property('blend_radius', 420.0)
        st = pp.get_editor_property('settings')
        for k, v in values.items():
            st.set_editor_property('override_' + k, True)
            st.set_editor_property(k, v)
        pp.set_editor_property('settings', st)

    # The visitor wakes beside the pool, facing the doors as they swing open on the world
    door = turns['Door'][0]
    doors(spawn, door)
    spawn(unreal.PlayerStart, 'Start', at(door, 560, 92), (0, -door, 0))

    def guard(label, where, radius):
        """Keeps the visitor from walking through something lower than their eyes."""
        b = spawn(unreal.StaticMeshActor, label, (*where[:2], 100))
        b.set_folder_path('Guards')
        b.static_mesh_component.set_static_mesh(lib.load_asset('/Engine/BasicShapes/Cylinder'))
        b.set_actor_scale3d(unreal.Vector(radius / 50, radius / 50, 2.0))
        b.static_mesh_component.set_visibility(False)
    guard('PoolGuard', (0, 0), 276)
    for turn in turns['Bench']:
        t = turn + math.degrees(0.155)
        x, y, _ = at(t, 755)
        for k in (-50, 0, 50):
            guard('BenchGuard', (x + k * math.sin(math.radians(t)), y + k * math.cos(math.radians(t))), 22)
    for turn in turns['Amphora']:
        guard('VaseGuard', at(turn, 1012), 28)
    # Mnemon waits between the door and the pool, a little to the visitor's right
    his = spawn(lib.load_blueprint_class('/Game/Mnemon/BP_Mnemon'), 'Mnemon', at(54, 440), (0, 8, 0))
    guard('MnemonGuard', his.get_actor_location().to_tuple(), 40)
    guard('SphereGuard', at(turns['Armillary'][0], 890), 62)
    outside_world(spawn)
    levels.save_current_level()
    # Models from earlier versions that nothing uses any more
    keep = {f.stem for f in (ART / 'mesh').glob('*.glb')}
    for path in lib.list_assets('/Game/Meshes'):
        if path.split('.')[-1] not in keep:
            say(f'removing {path}')
            lib.delete_asset(path)
    say('level')


# The world outside lives in its own file, and shares everything here
exec(compile((ROOT / 'game' / 'Scripts' / 'outside.py').read_text(encoding='utf8'), 'outside.py', 'exec'), globals())

if __name__ == '__main__':
    for step in STEPS:
        with unreal.ScopedSlowTask(1, step):
            globals()[step]()
    say('finished')
