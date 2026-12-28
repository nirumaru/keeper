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
STEPS = os.environ.get('KEEPER_STEPS', 'textures,meshes,materials,visitor,level').split(',')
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
            'C': unreal.TextureCompressionSettings.TC_BC7, 'N': unreal.TextureCompressionSettings.TC_NORMALMAP}.get(kind, unreal.TextureCompressionSettings.TC_MASKS))
        t.set_editor_property('lod_group', unreal.TextureGroup.TEXTUREGROUP_WORLD_NORMAL_MAP if kind == 'N' else unreal.TextureGroup.TEXTUREGROUP_WORLD)
        lib.save_loaded_asset(t)
    sharpen()
    say(f'{len(files)} textures')


def sharpen():
    """Keeps every texture at full detail; streaming leaves these models blurry in the packaged game."""
    for path in lib.list_assets('/Game/Textures'):
        t = lib.load_asset(path)
        t.set_editor_property('never_stream', True)
        lib.save_loaded_asset(t)


def meshes():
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
    override = unreal.InterchangePipelineStackOverride()
    override.add_pipeline(pipe)
    files = [f for f in sorted((ART / 'mesh').glob('*.glb')) if wanted(f)]
    tasks(files, '/Game/Meshes', override)
    say(f'{len(files)} models')


# ---------------------------------------------------------------- materials

class Graph:
    """A short way to wire material nodes."""

    def __init__(self, name):
        path = f'/Game/Materials/{name}'
        if lib.does_asset_exist(path):
            self.m = lib.load_asset(path)
            mel.delete_all_material_expressions(self.m)
            if mel.get_num_material_expressions(self.m):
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

    def done(self, **props):
        for k, v in props.items():
            self.m.set_editor_property(k, v)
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
    surface = g.done(used_with_nanite=True, used_with_instanced_static_meshes=True)
    for name, (t, metres, tint, metal, rx, ra, relief) in SURFACES.items():
        instance(f'MI_{name}', surface, dict(Metres=metres, Metal=metal, RoughTimes=rx, RoughPlus=ra, Relief=relief, Plain=dict(plain=0.6, limestone=0.25, bronze=0.55, gold=0.92, gilt=0.92).get(name, 0)), dict(Tint=tint),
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


def mesh(name):
    for path in (f'/Game/Meshes/{name}', f'/Game/Meshes/{name}/{name}', f'/Game/Meshes/{name}/StaticMeshes/{name}'):
        if lib.does_asset_exist(path):
            return lib.load_asset(path)
    raise RuntimeError(f'no mesh {name}')


def dress():
    """Gives every model its materials, by slot name, and exact collision."""
    special = {'leather': 'M_Leather', 'papyrus': 'M_Papyrus', 'flame': 'M_Flame', 'leaf': 'M_Leaf', 'clay': 'M_Vase', 'water': 'M_Water'}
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

def blueprint(name, parent):
    path = f'/Game/Visitor/{name}'
    if lib.does_asset_exist(path):
        return lib.load_asset(path)
    f = unreal.BlueprintFactory()
    f.set_editor_property('parent_class', parent)
    return tools.create_asset(name, '/Game/Visitor', unreal.Blueprint, f)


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
    if last not in BlueprintTools.read_graph_dsl(graph):
        raise RuntimeError(f'{bp.get_name()} is incomplete: no {last}; see the log above')
    say(f'{bp.get_name()}: {len(nodes)} nodes')
    bel.compile_blueprint(bp)
    lib.save_loaded_asset(bp)


def visitor():
    """The person in the room: the mouse looks, W A S D walks, Shift runs, the wheel zooms, Esc shows the pointer."""
    bp = blueprint('BP_Visitor', unreal.DefaultPawn)
    sub, get = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem), unreal.SubobjectDataBlueprintFunctionLibrary
    parts = sub.k2_gather_subobject_data_for_blueprint(bp)
    names = [str(get.get_variable_name(get.get_data(h))) for h in parts]
    if 'Eye' not in names:
        handle, why = sub.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=parts[0], new_class=unreal.CameraComponent, blueprint_context=bp))
        sub.rename_subobject(handle, 'Eye')
        eye = get.get_object(get.get_data(handle))
        eye.set_editor_property('use_pawn_control_rotation', True)
        eye.set_editor_property('field_of_view', 78.0)
        unreal.BlueprintEditorLibrary.compile_blueprint(bp)
    cdo = unreal.get_default_object(bp.generated_class())
    move = cdo.get_editor_property('movement_component')
    for k, v in dict(max_speed=440.0, acceleration=1500.0, deceleration=1300.0, turning_boost=6.0).items():
        move.set_editor_property(k, v)
    move.set_editor_property('constrain_to_plane', True)
    move.set_editor_property('plane_constraint_normal', unreal.Vector(0, 0, 1))
    cdo.get_editor_property('collision_component').set_editor_property('sphere_radius', 34.0)
    cdo.get_editor_property('mesh_component').set_editor_property('visible', False)
    cdo.set_editor_property('base_eye_height', 0.0)
    cdo.set_editor_property('add_default_movement_bindings', False)
    held = lambda *keys: '(or ' * (len(keys) - 1) + ' '.join(f'(Game|Player|IsInputKeyDown :self pc :Key "{k}")' + (')' if i else '') for i, k in enumerate(keys))
    axis = lambda more, less: f'(- (select {held(*more)} 1.0 0.0) (select {held(*less)} 1.0 0.0))'
    hit = lambda k: f'(Game|Player|WasInputKeyJustPressed :self pc :Key "{k}")'
    # The view fades in, which hides the moment when the leaves are still loading
    logic(bp, f'''(event EventBeginPlay
  (CameraFades|SetManualCameraFade :self (Game|GetPlayerCameraManager 0) :InFadeAmount 1.0 :Color (Utilities|Struct|MakeLinearColor 0.0 0.0 0.0 1.0))
  (CameraFades|StartCameraFade :self (Game|GetPlayerCameraManager 0) :FromAlpha 1.0 :ToAlpha 0.0 :Duration 2.5 :Color (Utilities|Struct|MakeLinearColor 0.0 0.0 0.0 1.0)))
(event EventTick (DeltaSeconds)
  (bind pc (Game|GetPlayerController 0))
  (bind shown (Class|PlayerController|GetShowMouseCursor :self pc))
  (Variables|Default|SetFovGoal (Math|Float|Clamp(Float) (+ (Variables|Default|GetFovGoal) (* 6.0 (- (select {hit('MouseScrollDown')} 1.0 0.0) (select {hit('MouseScrollUp')} 1.0 0.0)))) 26.0 84.0))
  (Variables|Default|SetFov (Math|Interpolation|FInterpTo (Variables|Default|GetFov) (Variables|Default|GetFovGoal) DeltaSeconds 8.0))
  (Class|CameraComponent|SetFieldOfView :self (Variables|Default|GetEye) :FieldOfView (Variables|Default|GetFov))
  (bind rot (Pawn|GetControlRotation :self pc))
  (bind (dx dy) (Game|Player|GetInputMouseDelta :self pc))
  (bind look (select shown 0.0 2.5))
  (bind yaw (+ (+ (.yaw rot) (* dx look)) (* (* {axis(['Right'], ['Left'])} 80.0) DeltaSeconds)))
  (bind pitch (Math|Float|Clamp(Float) (+ (Math|Rotator|NormalizeAxis (.pitch rot)) (* dy look)) -80.0 85.0))
  (Pawn|SetControlRotation :self pc :NewRotation (Math|Rotator|MakeRotator :Roll 0.0 :Pitch pitch :Yaw yaw))
  (bind ahead {axis(['W', 'Up'], ['S', 'Down'])})
  (bind aside {axis(['D'], ['A'])})
  (bind pace (* (select {held('LeftShift', 'RightShift')} 1.0 0.48) (select (and (!= ahead 0.0) (!= aside 0.0)) 0.7071 1.0)))
  (bind heading (Math|Rotator|MakeRotator :Roll 0.0 :Pitch 0.0 :Yaw yaw))
  (Pawn|Input|AddMovementInput :WorldDirection (Math|Vector|GetForwardVector heading) :ScaleValue (* ahead pace))
  (Pawn|Input|AddMovementInput :WorldDirection (Math|Vector|GetRightVector heading) :ScaleValue (* aside pace))
  (if shown
    (if (or {hit('Escape')} {hit('LeftMouseButton')})
      (Class|PlayerController|SetShowMouseCursor :self pc :bShowMouseCursor false)
      (Input|SetInputModeGameOnly :PlayerController pc))
    (elif {hit('Escape')}
      (Class|PlayerController|SetShowMouseCursor :self pc :bShowMouseCursor true)
      (Input|SetInputModeGameAndUI :PlayerController pc :bHideCursorDuringCapture false))))
''', 'SetInputModeGameAndUI', Fov=78.0, FovGoal=78.0)

    # One line of help, which fades after a few seconds and changes while the pointer is out
    hud = blueprint('BP_Hint', unreal.HUD)
    logic(hud, '''(event EventReceiveDrawHUD (SizeX SizeY)
  (bind shown (Class|PlayerController|GetShowMouseCursor :self (Game|GetPlayerController 0)))
  (bind text (Utilities|String|SelectString :A "Esc or click to go back in   |   Alt + F4 to leave" :B "Move the mouse to look   |   W A S D to walk   |   Shift to run   |   Wheel to zoom   |   Esc for your pointer" :bPickA shown))
  (bind size (/ SizeY 720.0))
  (bind (w h) (HUD|GetTextSize :Text text :Font "/Engine/EngineFonts/Roboto.Roboto" :Scale size))
  (bind light (select shown 0.9 (Math|Float|Clamp(Float) (/ (- 12.0 (Utilities|Time|GetGameTimeinSeconds)) 2.0) 0.0 0.9)))
  (HUD|DrawText :Text text :TextColor (Math|Color|MakeColor 0.0 0.0 0.0 (* light 0.7)) :ScreenX (+ (/ (- SizeX w) 2.0) 1.5) :ScreenY (+ (* SizeY 0.93) 1.5) :Font "/Engine/EngineFonts/Roboto.Roboto" :Scale size)
  (HUD|DrawText :Text text :TextColor (Math|Color|MakeColor 1.0 0.93 0.80 light) :ScreenX (/ (- SizeX w) 2.0) :ScreenY (* SizeY 0.93) :Font "/Engine/EngineFonts/Roboto.Roboto" :Scale size))
''', 'DrawText')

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

    who = blueprint('BP_Controller', unreal.PlayerController)
    gm = blueprint('BP_GameMode', unreal.GameModeBase)
    g = unreal.get_default_object(gm.generated_class())
    for k, v in dict(default_pawn_class=bp, player_controller_class=who, hud_class=hud).items():
        g.set_editor_property(k, v.generated_class())
    for b in (who, gm):
        unreal.BlueprintEditorLibrary.compile_blueprint(b)
        lib.save_loaded_asset(b)
    say('visitor')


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
        if f.stem.startswith(('Book', 'Scroll')):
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
                c.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)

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
                comp.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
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

    # Midday sun through the oculus, falling on the floor across the pool from the door
    oculus, patch = unreal.Vector(0, 0, 2320), unreal.Vector(*at(250, 560))
    aim = unreal.MathLibrary.find_look_at_rotation(oculus, patch)
    sun = spawn(unreal.DirectionalLight, 'Sun', rot=(aim.pitch, aim.yaw, 0))
    s = sun.light_component
    s.set_mobility(unreal.ComponentMobility.MOVABLE)
    for k, v in dict(intensity=16.0, indirect_lighting_intensity=6.0, volumetric_scattering_intensity=float(os.environ.get('KEEPER_SHAFT', '40')), light_source_angle=0.54, atmosphere_sun_light=True, use_temperature=True, temperature=5400.0).items():
        s.set_editor_property(k, v)
    spawn(unreal.SkyAtmosphere, 'Sky')
    sky = spawn(unreal.SkyLight, 'SkyGlow').light_component
    sky.set_mobility(unreal.ComponentMobility.MOVABLE)
    for k, v in dict(real_time_capture=True, intensity=8.0, volumetric_scattering_intensity=0.3).items():
        sky.set_editor_property(k, v)
    fog = spawn(unreal.ExponentialHeightFog, 'Dust').component
    for k, v in dict(fog_density=0.026, fog_height_falloff=0.02, enable_volumetric_fog=True, volumetric_fog_scattering_distribution=0.55, volumetric_fog_extinction_scale=1.0, volumetric_fog_distance=4500.0, start_distance=0.0).items():
        fog.set_editor_property(k, v)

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

    pp = spawn(unreal.PostProcessVolume, 'Look')
    pp.set_editor_property('unbound', True)
    st = pp.get_editor_property('settings')
    look = dict(auto_exposure_method=unreal.AutoExposureMethod.AEM_HISTOGRAM, auto_exposure_min_brightness=0.5, auto_exposure_max_brightness=0.5, auto_exposure_bias=float(os.environ.get('KEEPER_EV', '0.6')),
                local_exposure_highlight_contrast_scale=0.65, local_exposure_shadow_contrast_scale=0.72, bloom_intensity=0.5, vignette_intensity=0.35, motion_blur_amount=0.0,
                lumen_final_gather_quality=1.0, lumen_scene_lighting_quality=1.0, lumen_scene_detail=2.0, lumen_reflection_quality=1.0, lumen_max_trace_distance=6000.0,
                lumen_ray_lighting_mode=unreal.LumenRayLightingModeOverride.HIT_LIGHTING_FOR_REFLECTIONS, film_grain_intensity=0.0)
    for k, v in look.items():
        st.set_editor_property('override_' + k, True)
        st.set_editor_property(k, v)
    pp.set_editor_property('settings', st)

    # Just inside the door, looking across the pool
    door = turns['Door'][0]
    spawn(unreal.PlayerStart, 'Start', at(door - 6, 880, 165), (0, 180 - door + 3, 0))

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
    guard('SphereGuard', at(turns['Armillary'][0], 890), 62)
    levels.save_current_level()
    # Models from earlier versions that nothing uses any more
    keep = {f.stem for f in (ART / 'mesh').glob('*.glb')}
    for path in lib.list_assets('/Game/Meshes'):
        if path.split('.')[-1] not in keep:
            say(f'removing {path}')
            lib.delete_asset(path)
    say('level')


if __name__ == '__main__':
    for step in STEPS:
        with unreal.ScopedSlowTask(1, step):
            globals()[step]()
    say('finished')
