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


def textures():
    only = os.environ.get('KEEPER_ONLY', '').split(',') if os.environ.get('KEEPER_ONLY') else None
    files = [f for f in sorted((ART / 'tex').glob('*.png')) if not only or f.stem.split('_')[0] in only]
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
    files = sorted((ART / 'mesh').glob('*.glb'))
    tasks(files, '/Game/Meshes', override)
    found = [a for a in lib.list_assets('/Game/Meshes', recursive=True)]
    say(f'{len(files)} files, assets: {found}')


# ---------------------------------------------------------------- materials

class Graph:
    """A short way to wire material nodes."""

    def __init__(self, name):
        path = f'/Game/Materials/{name}'
        if lib.does_asset_exist(path):
            self.m = lib.load_asset(path)
            mel.delete_all_material_expressions(self.m)
        else:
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

    def scalar(self, name, v):
        return self.node('ScalarParameter', parameter_name=name, default_value=v)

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
    'lapis': ('limestone', 1.1, (0.03, 0.075, 0.30), 0, 0.8, 0, 1.0),
    'paper': ('paper', 0.12, (0.9, 0.88, 0.84), 0, 1, 0, 1.0),
    'linen': ('papyrus', 0.10, (1.2, 1.25, 1.35), 0, 1, 0, 1.0),
}


def materials():
    g = Graph('M_Surface')
    uv = g.node('Divide', {'A': g.node('TextureCoordinate'), 'B': g.scalar('Metres', 2.0)})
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
        instance(f'MI_{name}', surface, dict(Metres=metres, Metal=metal, RoughTimes=rx, RoughPlus=ra, Relief=relief, Plain=dict(plain=0.6, limestone=0.25, bronze=0.55, gold=0.92).get(name, 0)), dict(Tint=tint),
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
    say('materials')


def mesh(name):
    for path in (f'/Game/Meshes/{name}', f'/Game/Meshes/{name}/{name}', f'/Game/Meshes/{name}/StaticMeshes/{name}'):
        if lib.does_asset_exist(path):
            return lib.load_asset(path)
    raise RuntimeError(f'no mesh {name}')


def dress():
    """Gives every model its materials, by slot name, and exact collision."""
    special = {'leather': 'M_Leather', 'papyrus': 'M_Papyrus', 'flame': 'M_Flame'}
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
        ns.set_editor_property('enabled', f.stem != 'Flames')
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


def visitor():
    """Walks at eye height with W A S D and looks with the mouse; built from engine parts only."""
    bp = blueprint('BP_Visitor', unreal.DefaultPawn)
    cdo = unreal.get_default_object(bp.generated_class())
    move = cdo.get_editor_property('movement_component')
    for k, v in dict(max_speed=210.0, acceleration=900.0, deceleration=1100.0, turning_boost=6.0).items():
        move.set_editor_property(k, v)
    move.set_editor_property('constrain_to_plane', True)
    move.set_editor_property('plane_constraint_normal', unreal.Vector(0, 0, 1))
    cdo.get_editor_property('collision_component').set_editor_property('sphere_radius', 34.0)
    cdo.get_editor_property('mesh_component').set_editor_property('visible', False)
    cdo.set_editor_property('base_eye_height', 0.0)
    unreal.BlueprintEditorLibrary.compile_blueprint(bp)
    lib.save_loaded_asset(bp)
    gm = blueprint('BP_GameMode', unreal.GameModeBase)
    g = unreal.get_default_object(gm.generated_class())
    g.set_editor_property('default_pawn_class', bp.generated_class())
    eye = blueprint('BP_Eye', unreal.PlayerCameraManager)
    unreal.get_default_object(eye.generated_class()).set_editor_property('default_fov', 78.0)
    who = blueprint('BP_Controller', unreal.PlayerController)
    unreal.get_default_object(who.generated_class()).set_editor_property('player_camera_manager_class', eye.generated_class())
    for b in (eye, who):
        unreal.BlueprintEditorLibrary.compile_blueprint(b)
        lib.save_loaded_asset(b)
    g.set_editor_property('player_controller_class', who.generated_class())
    unreal.BlueprintEditorLibrary.compile_blueprint(gm)
    lib.save_loaded_asset(gm)
    say('visitor')


def level():
    dress()
    levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    if lib.does_asset_exist('/Game/Library'):
        levels.load_level('/Game/Library')
        for a in actors.get_all_level_actors():
            if not isinstance(a, (unreal.WorldSettings, unreal.Brush)):
                actors.destroy_actor(a)
    else:
        levels.new_level('/Game/Library')
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()

    def spawn(cls, label, at=(0, 0, 0), rot=(0, 0, 0)):
        a = actors.spawn_actor_from_class(cls, unreal.Vector(*at), unreal.Rotator(pitch=rot[0], yaw=rot[1], roll=rot[2]))
        a.set_actor_label(label)
        return a

    loose = ('Book', 'Scroll')
    for f in sorted((ART / 'mesh').glob('*.glb')):
        if not f.stem.startswith(loose):
            a = spawn(unreal.StaticMeshActor, f.stem)
            a.static_mesh_component.set_static_mesh(mesh(f.stem))
            if f.stem == 'Flames':
                a.static_mesh_component.set_cast_shadow(False)
                a.static_mesh_component.set_editor_property('affect_dynamic_indirect_lighting', False)

    # Every book and scroll is its own instance
    layout = json.loads((ART / 'layout.json').read_text())
    sub = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    for kind, items in layout.items():
        holder = spawn(unreal.Actor, kind.capitalize())
        root = sub.k2_gather_subobject_data_for_instance(holder)[0]
        for name in sorted({i['mesh'] for i in items}):
            mine = [i for i in items if i['mesh'] == name]
            p = unreal.AddNewSubobjectParams(parent_handle=root, new_class=unreal.InstancedStaticMeshComponent, blueprint_context=None)
            handle, why = sub.add_new_subobject(p)
            comp = unreal.SubobjectDataBlueprintFunctionLibrary.get_object(unreal.SubobjectDataBlueprintFunctionLibrary.get_data(handle))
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

    # Midday sun through the oculus, falling on the floor in front of the shelves
    oculus, patch = unreal.Vector(0, 0, 2320), unreal.Vector(610, -60, 0)
    aim = unreal.MathLibrary.find_look_at_rotation(oculus, patch)
    sun = spawn(unreal.DirectionalLight, 'Sun', rot=(aim.pitch, aim.yaw, 0))
    s = sun.light_component
    s.set_mobility(unreal.ComponentMobility.MOVABLE)
    for k, v in dict(intensity=11.0, indirect_lighting_intensity=8.0, volumetric_scattering_intensity=12.0, light_source_angle=0.54, atmosphere_sun_light=True, use_temperature=True, temperature=5400.0).items():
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

    def panel(label, at, pitch, power, w, kelvin, reach):
        """A wide soft light that leaves no highlight of its own."""
        l = spawn(unreal.RectLight, label, at, (pitch, 0, 0)).rect_light_component
        l.set_mobility(unreal.ComponentMobility.MOVABLE)
        for k, v in dict(intensity_units=unreal.LightUnits.CANDELAS, intensity=power, source_width=w, source_height=w, barn_door_length=0.0, use_temperature=True, temperature=kelvin,
                         attenuation_radius=reach, specular_scale=0.0, volumetric_scattering_intensity=0.0, indirect_lighting_intensity=1.5).items():
            l.set_editor_property(k, v)
    panel('SkyThroughOculus', (0, 0, 2290), -90, 210.0, 400.0, 7600.0, 4000.0)
    panel('GlowOffTheFloor', (610, -60, 4), 90, 42.0, 330.0, 5000.0, 3500.0)
    # The lamp's three flames
    for i in range(3):
        a = 2 * math.pi * i / 3 + math.pi / 6
        x, y = math.cos(a) * 28.4, math.sin(a) * 28.4
        point(f'Flame{i}', (1020 - y, -x, 392), 4.2, 1.6, 2700, 1100, 1.4)

    pp = spawn(unreal.PostProcessVolume, 'Look')
    pp.set_editor_property('unbound', True)
    st = pp.get_editor_property('settings')
    look = dict(auto_exposure_method=unreal.AutoExposureMethod.AEM_HISTOGRAM, auto_exposure_min_brightness=0.0, auto_exposure_max_brightness=0.0, auto_exposure_bias=0.0,
                local_exposure_highlight_contrast_scale=0.65, local_exposure_shadow_contrast_scale=0.72, bloom_intensity=0.5, vignette_intensity=0.35, motion_blur_amount=0.0,
                lumen_final_gather_quality=2.0, lumen_scene_lighting_quality=2.0, lumen_scene_detail=2.0, lumen_reflection_quality=2.0, lumen_max_trace_distance=6000.0,
                lumen_ray_lighting_mode=unreal.LumenRayLightingModeOverride.HIT_LIGHTING_FOR_REFLECTIONS, film_grain_intensity=0.0)
    look['auto_exposure_min_brightness'] = look['auto_exposure_max_brightness'] = float(os.environ.get('KEEPER_EV', '0.10'))
    for k, v in look.items():
        st.set_editor_property('override_' + k, True)
        st.set_editor_property(k, v)
    pp.set_editor_property('settings', st)

    spawn(unreal.PlayerStart, 'Start', (-80, 0, 165))
    # Keeps the visitor from walking through the bench
    for x in (-50, 0, 50):
        b = spawn(unreal.StaticMeshActor, 'BenchGuard', (755 * math.cos(0.155) + x * math.sin(0.155), -(755 * math.sin(0.155) - x * math.cos(0.155)), 100))
        b.static_mesh_component.set_static_mesh(lib.load_asset('/Engine/BasicShapes/Cylinder'))
        b.set_actor_scale3d(unreal.Vector(0.45, 0.45, 2.0))
        b.static_mesh_component.set_visibility(False)
    levels.save_current_level()
    say('level')


if __name__ == '__main__':
    for step in STEPS:
        with unreal.ScopedSlowTask(1, step):
            globals()[step]()
    say('finished')
