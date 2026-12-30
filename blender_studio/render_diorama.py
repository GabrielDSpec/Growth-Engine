"""Renderizador headless Blender (BLENDER_EEVEE) para Diorama 2.5D autêntico do Project Zomboid.

Uso:
  blender --background --factory-startup --python blender_studio/render_diorama.py -- --spec <diorama_spec.json>
  blender --background --factory-startup --python blender_studio/render_diorama.py -- --batch-manifest <manifest.json>

Características:
- Câmera ortográfica no ângulo isométrico clássico do Project Zomboid (60°, 0°, 45°).
- Tiles 128×256 reais extraídos em cache pelo `pz_pack_reader.py` com interpolação `Closest`
  (pixel art nítido) e ordenação rigorosa de profundidade (Painter's Algorithm em 3D) para
  evitar qualquer z-fighting entre piso, parede e objetos.
- Iluminação atmosférica EEVEE (AgX, luz fria externa / HDRI opcional, luz quente interna da
  safehouse e gotas leves de chuva animadas).
"""

import functools
import json
import math
import os
import random
import sys
import time
import traceback

import bpy  # type: ignore
import mathutils  # type: ignore

_STUDIO_DIR = os.path.dirname(os.path.abspath(__file__))
if _STUDIO_DIR not in sys.path:
    sys.path.insert(0, _STUDIO_DIR)
import iso_math  # noqa: E402
import mixamo_utils  # noqa: E402
import pz_native_rig  # noqa: E402
import scene_fx  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # type: ignore  # noqa: E402

SCRIPT_VERSION = "5.4"
PZ_CHARACTER_TARGET_HEIGHT = 1.30
CLIP_TAA_SAMPLES = 4
STILL_TAA_SAMPLES = 16
CLIP_720P_SHORT_SIDE = 720

# Materiais base compilados, reaproveitados por todas as cenas de um mesmo lote.
_SHARED_MATERIALS: dict = {}


def _shared_material(builder):
    """Memoriza o material pelos parâmetros; o `fake_user` o protege da limpeza entre cenas."""

    @functools.wraps(builder)
    def wrapper(*args, **kwargs):
        key = (builder.__name__, repr(args), repr(sorted(kwargs.items())))
        if key in _SHARED_MATERIALS:
            return _SHARED_MATERIALS[key]
        mat = builder(*args, **kwargs)
        mat.use_fake_user = True
        _SHARED_MATERIALS[key] = mat
        return mat

    return wrapper


def _compute_tile_light_rgb(
    light_zone: str,
    time_of_day: str = "night",
    power_out: bool = False,
    gx: float = 0.0,
    gy: float = 0.0,
    fire_xy=None,
    fire_zone: str = "",
    fire_intensity: float = 1.0,
):
    """Calcula a cor linear RGB (unlit) de um tile card segundo zona, horário e fogo local."""
    lz = str(light_zone or "exterior").strip().lower()
    tod = str(time_of_day or "night").strip().lower()

    if lz == "interior_active":
        if power_out:
            r, g, b = 0.30, 0.34, 0.44
        else:
            # Lâmpada residencial/interna uniforme e limpa (independente do horário externo!)
            r, g, b = 0.94, 0.91, 0.85
    elif lz == "interior_other":
        # Fog-of-war suave nos demais cômodos internos para destacar o cômodo ativo
        r, g, b = (0.20, 0.22, 0.28) if power_out else (0.42, 0.42, 0.46)
    else:
        # Exterior e rua seguem estritamente o horário do dia (nunca breu ilegível)
        if tod == "day":
            r, g, b = 0.98, 0.97, 0.94
        elif tod == "dusk":
            r, g, b = 0.74, 0.65, 0.56
        else:
            r, g, b = 0.42, 0.48, 0.60

    # Brilho localizado de fogo apenas na MESMA zona (nunca vaza através de paredes)
    if fire_xy is not None and len(fire_xy) == 2 and fire_zone and lz == str(fire_zone).strip().lower():
        dist = math.hypot(float(gx) - float(fire_xy[0]), float(gy) - float(fire_xy[1]))
        if dist <= 2.5:
            falloff = (1.0 - dist / 2.5) ** 1.6
            gain = falloff * min(1.0, max(0.3, float(fire_intensity or 1.0)) * 0.75)
            r += 0.26 * gain
            g += 0.12 * gain
            b += 0.02 * gain

    return (
        max(0.05, min(1.05, r)),
        max(0.05, min(1.05, g)),
        max(0.05, min(1.05, b)),
    )


def _parse_cli() -> dict:
    """Lê os argumentos após `--`: `--spec <json>`, `--batch-manifest <json>` ou o caminho direto."""
    if "--" not in sys.argv:
        raise RuntimeError("Passe '--spec <spec.json>' ou '--batch-manifest <manifest.json>' após '--'.")
    args = sys.argv[sys.argv.index("--") + 1 :]
    if not args:
        raise RuntimeError("Caminho do arquivo de spec ausente após '--'.")
    if args[0] in ("--spec", "--batch-manifest"):
        if len(args) < 2:
            raise RuntimeError(f"Caminho ausente após '{args[0]}'.")
        return {"mode": "batch" if args[0] == "--batch-manifest" else "spec", "path": args[1]}
    return {"mode": "spec", "path": args[0]}


def _clip_resolution(width: int, height: int, render_mode: str, scale_720p: bool) -> tuple:
    """Resolução do vídeo: 720p no lado menor para clipes; imagens fixas ficam em resolução cheia."""
    short = min(int(width), int(height))
    if render_mode == "still" or not scale_720p or short <= CLIP_720P_SHORT_SIDE:
        return int(width), int(height)
    k = CLIP_720P_SHORT_SIDE / float(short)
    return 2 * int(round(width * k / 2.0)), 2 * int(round(height * k / 2.0))


def _hex_to_rgba(hex_str: str, default=(0.06, 0.08, 0.11, 1.0)):
    s = str(hex_str or "").strip().lstrip("#")
    if len(s) != 6:
        return default
    try:
        r = int(s[0:2], 16) / 255.0
        g = int(s[2:4], 16) / 255.0
        b = int(s[4:6], 16) / 255.0
        return (r ** 2.2, g ** 2.2, b ** 2.2, 1.0)
    except ValueError:
        return default


def _configure_compositor(scene) -> None:
    """Configura Compositor nativo do Blender 5.3 (Fog Glow no fogo/faíscas + lifted blacks)."""
    try:
        if hasattr(scene, "compositing_node_group"):
            ready = bpy.data.node_groups.get("VFDioramaComp")
            if ready is not None:
                scene.compositing_node_group = ready
                return
            ng = bpy.data.node_groups.new("VFDioramaComp", "CompositorNodeTree")
            ng.use_fake_user = True
            scene.compositing_node_group = ng
            ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
            rl = ng.nodes.new("CompositorNodeRLayers")
            gl = ng.nodes.new("CompositorNodeGlare")
            cb = ng.nodes.new("CompositorNodeColorBalance")
            out = ng.nodes.new("NodeGroupOutput")

            if "Type" in gl.inputs:
                gl.inputs["Type"].default_value = "Fog Glow"
            if "Threshold" in gl.inputs:
                gl.inputs["Threshold"].default_value = 1.25
            if "Strength" in gl.inputs:
                gl.inputs["Strength"].default_value = 0.22
            if "Size" in gl.inputs:
                gl.inputs["Size"].default_value = 0.50

            if len(cb.inputs) > 4:
                cb.inputs[2].default_value = "Lift/Gamma/Gain"
                cb.inputs[4].default_value = (1.002, 1.0025, 1.004, 1.0)

            ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
            ng.links.new(gl.outputs["Image"], cb.inputs["Image"])
            ng.links.new(cb.outputs["Image"], out.inputs["Image"])
    except Exception as exc:
        print(f"[render_diorama] Aviso Compositor: {exc}")


def _configure_render_engine(
    scene,
    width: int,
    height: int,
    fps: int,
    duration_frames: int,
    output_path: str,
    render_mode: str = "loop",
    render_scale_720p: bool = False,
):
    available = {item.identifier for item in scene.render.bl_rna.properties["engine"].enum_items}
    if "BLENDER_EEVEE_NEXT" in available:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    elif "BLENDER_EEVEE" in available:
        scene.render.engine = "BLENDER_EEVEE"
    else:
        scene.render.engine = "CYCLES"

    if hasattr(scene, "eevee"):
        ev = scene.eevee
        is_clip = str(render_mode or "").strip().lower() in ("process", "loop")
        eevee_opts = [
            ("taa_render_samples", CLIP_TAA_SAMPLES if is_clip else STILL_TAA_SAMPLES),
            ("use_shadows", True),
            ("use_raytracing", False),
        ]
        for attr, val in eevee_opts:
            try:
                if hasattr(ev, attr):
                    setattr(ev, attr, val)
            except Exception:
                pass

    scene.render.resolution_x, scene.render.resolution_y = _clip_resolution(width, height, render_mode, render_scale_720p)
    scene.render.resolution_percentage = 100
    scene.render.fps = min(24, max(12, int(fps)))
    scene.frame_start = 1
    scene.frame_end = max(2, int(duration_frames))
    scene.render.filepath = output_path
    if render_mode == "still":
        if hasattr(scene.render.image_settings, "media_type"):
            scene.render.image_settings.media_type = "IMAGE"
        scene.render.image_settings.file_format = "JPEG"
        scene.render.image_settings.quality = 92
    else:
        if hasattr(scene.render.image_settings, "media_type"):
            scene.render.image_settings.media_type = "VIDEO"
        scene.render.image_settings.file_format = "FFMPEG"
        scene.render.ffmpeg.format = "MPEG4"
        scene.render.ffmpeg.codec = "H264"
        scene.render.ffmpeg.constant_rate_factor = "HIGH"
        scene.render.ffmpeg.ffmpeg_preset = "GOOD"
    transforms = {i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items}
    scene.view_settings.view_transform = "AgX" if "AgX" in transforms else "Standard"
    looks = {i.identifier for i in scene.view_settings.bl_rna.properties["look"].enum_items}
    for cand_look in ("AgX - Medium High Contrast", "Medium High Contrast"):
        if cand_look in looks:
            scene.view_settings.look = cand_look
            break
    _configure_compositor(scene)


_TILE_PBR_PROFILES = {
    "street_wet": (0.38, 0.45, 0.06),
    "street": (0.72, 0.22, 0.08),
    "appliance": (0.36, 0.42, 0.04),
    "countertop": (0.36, 0.42, 0.04),
    "counter": (0.58, 0.26, 0.05),
    "floor": (0.52, 0.28, 0.06),
    "wall": (0.88, 0.14, 0.10),
    "wall_window": (0.80, 0.20, 0.09),
    "wall_door": (0.72, 0.22, 0.08),
    "vegetation": (0.95, 0.06, 0.08),
}


def _make_tile_material(img_path: str, mat_cache: dict, kind: str = "floor", is_wet: bool = False):
    """Shader Unlit fiel ao engine do Project Zomboid: Tex * vertex_color('pz_light') -> Emission."""
    cache_key = ("unlit", img_path)
    if cache_key in mat_cache:
        return mat_cache[cache_key]
    if not img_path or not os.path.isfile(img_path):
        return None
    name = f"PZTileUnlit_{os.path.splitext(os.path.basename(img_path))[0]}"
    mat = bpy.data.materials.new(name=name)
    mat.use_fake_user = True
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "DITHERED"
        except Exception:
            pass
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emiss = nt.nodes.new("ShaderNodeEmission")
    emiss.inputs["Strength"].default_value = 1.0

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(img_path, check_existing=True)
    tex.interpolation = "Closest"
    tex.extension = "CLIP"

    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = "pz_light"

    mult = nt.nodes.new("ShaderNodeMix")
    mult.data_type = "RGBA"
    mult.blend_type = "MULTIPLY"
    mult.inputs[0].default_value = 1.0  # Factor = 1.0

    alpha_cut = nt.nodes.new("ShaderNodeMath")
    alpha_cut.operation = "GREATER_THAN"
    alpha_cut.inputs[1].default_value = 0.5

    nt.links.new(tex.outputs["Color"], mult.inputs[6])
    nt.links.new(attr.outputs["Color"], mult.inputs[7])
    nt.links.new(mult.outputs[2], emiss.inputs["Color"])
    nt.links.new(tex.outputs["Alpha"], alpha_cut.inputs[0])
    nt.links.new(alpha_cut.outputs["Value"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(emiss.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    mat_cache[cache_key] = mat
    return mat


def _place_tile_card(
    name: str,
    img_path: str,
    gx: float,
    gy: float,
    layer: float,
    sub_order: float,
    cam_rot_euler,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
    mat_cache: dict,
    depth_bias: float = 0.0,
    kind: str = "floor",
    is_wet: bool = False,
    light_rgb=(0.94, 0.91, 0.85),
):
    mat = _make_tile_material(img_path, mat_cache, kind=kind, is_wet=is_wet)
    if mat is None:
        return None

    # Grade isométrica 2:1 sem costura para sprites 128×256 (plano 1.0 × 2.0) sem `bpy.ops`
    sx, sy = iso_math.tile_screen_xy(gx, gy)
    depth = iso_math.tile_depth(gx, gy, layer=layer, sub_order=sub_order, depth_bias=depth_bias)
    pos = cam_r * sx + cam_u * sy - cam_f * depth

    p0 = pos - cam_r * 0.5 - cam_u * 1.0
    p1 = pos + cam_r * 0.5 - cam_u * 1.0
    p2 = pos + cam_r * 0.5 + cam_u * 1.0
    p3 = pos - cam_r * 0.5 + cam_u * 1.0
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    mesh.from_pydata([p0, p1, p2, p3], [], [(0, 1, 2, 3)])
    uv_layer = mesh.uv_layers.new(name="UVMap")
    uvs = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    for k, uv in enumerate(uvs):
        uv_layer.data[k].uv = uv
    col_attr = mesh.color_attributes.new(name="pz_light", type="FLOAT_COLOR", domain="CORNER")
    rgba = (float(light_rgb[0]), float(light_rgb[1]), float(light_rgb[2]), 1.0)
    for k in range(4):
        col_attr.data[k].color = rgba
    mesh.update()
    mesh.materials.append(mat)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False
    return obj


def _place_tile_cards_batched(
    placements: list,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
    mat_cache: dict,
    is_wet: bool = False,
    time_of_day: str = "night",
    power_out: bool = False,
    fire_xy=None,
    fire_zone: str = "",
    fire_intensity: float = 1.0,
):
    """Cria todos os cards 2.5D agrupados por textura (Unlit + atributo `pz_light` por quad)."""
    groups: dict = {}
    for pl in placements or ():
        img_path = str(pl.get("path") or "")
        if not img_path or pl.get("hidden"):
            continue
        groups.setdefault(img_path, []).append(pl)

    col = bpy.context.collection
    full_card = [[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]]

    for g_idx, (img_path, items) in enumerate(groups.items()):
        mat = _make_tile_material(img_path, mat_cache, is_wet=is_wet)
        if mat is None:
            continue
        verts = []
        faces = []
        uvs = []
        colors = []
        for pl in items:
            gx = float(pl.get("gx", 0))
            gy = float(pl.get("gy", 0))
            layer = float(pl.get("layer", 0.0))
            sub_order = float(pl.get("sub_order", 0.0))
            depth_bias = float(pl.get("depth_bias", 0.0))
            lz = str(pl.get("light_zone") or "exterior")
            rgb = _compute_tile_light_rgb(
                lz,
                time_of_day=time_of_day,
                power_out=power_out,
                gx=gx,
                gy=gy,
                fire_xy=fire_xy,
                fire_zone=fire_zone,
                fire_intensity=fire_intensity,
            )
            sx, sy = iso_math.tile_screen_xy(gx, gy)
            depth = iso_math.tile_depth(gx, gy, layer=layer, sub_order=sub_order, depth_bias=depth_bias)
            pos = cam_r * sx + cam_u * sy - cam_f * depth
            # Parede cortada: o próprio card fica mais baixo (geometria + UV), sem recortar PNG em disco
            for quad in (iso_math.wall_cut_faces(str(pl["wall_cut"])) if pl.get("wall_cut") else full_card):
                base = len(verts)
                for u, v in quad:
                    verts.append(tuple(pos + cam_r * (u - 0.5) + cam_u * (2.0 * v - 1.0)))
                    uvs.append((u, v))
                    colors.append((rgb[0], rgb[1], rgb[2], 1.0))
                faces.append((base, base + 1, base + 2, base + 3))

        stem = os.path.splitext(os.path.basename(img_path))[0]
        mesh = bpy.data.meshes.new(f"PZBatch_{g_idx}_{stem}_Mesh")
        mesh.from_pydata(verts, [], faces)
        uv_layer = mesh.uv_layers.new(name="UVMap")
        uv_data = uv_layer.data
        col_attr = mesh.color_attributes.new(name="pz_light", type="FLOAT_COLOR", domain="CORNER")
        col_data = col_attr.data
        for k, (uv, c_rgba) in enumerate(zip(uvs, colors)):
            uv_data[k].uv = uv
            col_data[k].color = c_rgba
        mesh.update()
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(f"PZBatch_{g_idx}_{stem}", mesh)
        col.objects.link(obj)
        if hasattr(obj, "visible_shadow"):
            obj.visible_shadow = False


@_shared_material
def _make_rain_material():
    """Traço de chuva translúcido e azulado."""
    mat = bpy.data.materials.new(name="PZRainSoft")
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emiss = nt.nodes.new("ShaderNodeEmission")
    emiss.inputs["Color"].default_value = (0.62, 0.78, 1.0, 1.0)
    emiss.inputs["Strength"].default_value = 1.4
    mix_sh.inputs["Fac"].default_value = 0.18
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(emiss.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    return mat


def _build_rain_streaks(
    duration_frames: int,
    cam_rot_euler,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
):
    """Chuva 100% descendente (linear + wrap invisível com scale=0 e interpolação CONSTANT)."""
    rng = random.Random(42)
    rain_mat = _make_rain_material()
    dur = max(2, int(duration_frames))
    fall_dist = 1.25
    drift_x = -0.22
    denom = float(max(1, dur - 1))

    for idx in range(28):
        x0 = rng.uniform(-3.4, 3.4)
        y0 = rng.uniform(-1.0, 2.8)
        base_len = rng.uniform(0.26, 0.46)
        phase0 = rng.uniform(0.0, 1.0)
        base_depth = 3.2 + rng.uniform(0.0, 0.6)
        anchor = cam_r * x0 + cam_u * y0 - cam_f * base_depth

        bpy.ops.mesh.primitive_plane_add(size=1.0, location=anchor)
        drop = bpy.context.active_object
        drop.name = f"Rain_{idx:02d}"
        drop.rotation_euler = cam_rot_euler
        drop.data.materials.append(rain_mat)
        if hasattr(drop, "visible_shadow"):
            drop.visible_shadow = False

        t_values = []
        wrap_frames = set()
        for f in range(1, dur + 1):
            ph = 0.0 if f in (1, dur) else (f - 1) / denom
            t = (ph + phase0) % 1.0
            t_values.append(t)
            if f > 1 and t < t_values[-2]:
                # Frame anterior salta da base para o topo: travar CONSTANT e scale=0 nos dois frames
                wrap_frames.add(f - 1)

        for f in range(1, dur + 1):
            t = t_values[f - 1]
            prev_wrapped = (f - 1) in wrap_frames
            will_wrap = f in wrap_frames
            drop.location = anchor + cam_u * (0.62 - fall_dist * t) + cam_r * (0.11 + drift_x * t)
            if t < 0.08 or t > 0.92 or prev_wrapped or will_wrap:
                drop.scale = (0.0, 0.0, 1.0)
            else:
                fade = math.sin(math.pi * ((t - 0.08) / 0.84))
                drop.scale = (0.007, base_len * max(0.08, fade), 1.0)
            drop.keyframe_insert(data_path="location", frame=f)
            drop.keyframe_insert(data_path="scale", frame=f)

        ad = getattr(drop, "animation_data", None)
        action = getattr(ad, "action", None) if ad is not None else None
        if action is not None:
            for fc in mixamo_utils.iter_action_fcurves(action):
                dp = str(getattr(fc, "data_path", "") or "")
                for kp in getattr(fc, "keyframe_points", ()):
                    kf_frame = int(round(float(kp.co.x)))
                    if dp == "location" and kf_frame in wrap_frames:
                        kp.interpolation = "CONSTANT"
                    else:
                        kp.interpolation = "LINEAR"


def _make_procedural_fire_material(name: str, duration_frames: int, seed_offset: float = 0.0):
    """Shader de chama procedural 100% compatível com Blender 5.3.1 EEVEE (Transparent + Emission)."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emiss = nt.nodes.new("ShaderNodeEmission")
    emiss.inputs["Strength"].default_value = 5.5

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")

    # Máscara radial suave em forma de chama (Generated 0..1 -> centro em 0.5, 0.34)
    grad_map = nt.nodes.new("ShaderNodeMapping")
    grad_map.inputs["Location"].default_value = (-1.15, -0.62, 0.0)
    grad_map.inputs["Scale"].default_value = (2.3, 1.85, 1.0)
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "SPHERICAL"
    nt.links.new(tex_coord.outputs["Generated"], grad_map.inputs["Vector"])
    nt.links.new(grad_map.outputs["Vector"], grad.inputs["Vector"])

    # Ruído turbulento animado subindo (ciclo fechado suave)
    noise_map = nt.nodes.new("ShaderNodeMapping")
    noise_map.inputs["Location"].default_value = (seed_offset, 0.0, 0.0)
    noise_map.inputs["Scale"].default_value = (2.6, 2.2, 1.0)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 4.6
    noise.inputs["Detail"].default_value = 5.0
    noise.inputs["Roughness"].default_value = 0.62
    nt.links.new(tex_coord.outputs["Generated"], noise_map.inputs["Vector"])
    nt.links.new(noise_map.outputs["Vector"], noise.inputs["Vector"])

    # Multiplica gradiente radial pela turbulência para recortar línguas de fogo
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    nt.links.new(grad.outputs["Fac"], mul.inputs[0])
    nt.links.new(noise.outputs["Fac"], mul.inputs[1])

    alpha_ramp = nt.nodes.new("ShaderNodeValToRGB")
    ae = alpha_ramp.color_ramp.elements
    ae[0].position = 0.14
    ae[0].color = (0.0, 0.0, 0.0, 1.0)
    ae[1].position = 0.44
    ae[1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(mul.outputs["Value"], alpha_ramp.inputs["Fac"])

    color_ramp = nt.nodes.new("ShaderNodeValToRGB")
    ce = color_ramp.color_ramp.elements
    ce[0].position = 0.12
    ce[0].color = (0.68, 0.05, 0.01, 1.0)  # vermelho escuro nas bordas
    ce[1].position = 0.56
    ce[1].color = (1.0, 0.94, 0.42, 1.0)   # núcleo amarelo quente
    mid = color_ramp.color_ramp.elements.new(0.32)
    mid.color = (1.0, 0.34, 0.02, 1.0)     # laranja vivo
    nt.links.new(mul.outputs["Value"], color_ramp.inputs["Fac"])

    nt.links.new(color_ramp.outputs["Color"], emiss.inputs["Color"])
    nt.links.new(alpha_ramp.outputs["Color"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(emiss.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    # Oscilação cíclica de altura (frame 1 == frame_end para loop sem salto)
    dur = max(2, int(duration_frames))
    for f in range(1, dur + 1, max(1, dur // 6)):
        phase = (f - 1) / float(dur)
        noise_map.inputs["Location"].default_value = (
            seed_offset + 0.12 * math.sin(2.0 * math.pi * phase),
            -0.85 * math.sin(2.0 * math.pi * phase) - 0.55 * math.cos(2.0 * math.pi * phase),
            0.0,
        )
        noise_map.inputs["Location"].keyframe_insert(data_path="default_value", frame=f)
    noise_map.inputs["Location"].default_value = (seed_offset, -0.55, 0.0)
    noise_map.inputs["Location"].keyframe_insert(data_path="default_value", frame=dur)
    return mat


@_shared_material
def _make_procedural_smoke_material(name: str, opacity_max: float = 0.40):
    """Shader de fumaça translúcida suave compatível com Blender 5.3.1 EEVEE."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (0.06, 0.06, 0.075, 1.0)

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    grad_map = nt.nodes.new("ShaderNodeMapping")
    grad_map.inputs["Location"].default_value = (-1.0, -1.0, 0.0)
    grad_map.inputs["Scale"].default_value = (2.0, 2.0, 1.0)
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "SPHERICAL"
    nt.links.new(tex_coord.outputs["Generated"], grad_map.inputs["Vector"])
    nt.links.new(grad_map.outputs["Vector"], grad.inputs["Vector"])

    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.8
    noise.inputs["Detail"].default_value = 4.0
    nt.links.new(tex_coord.outputs["Generated"], noise.inputs["Vector"])

    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    nt.links.new(grad.outputs["Fac"], mul.inputs[0])
    nt.links.new(noise.outputs["Fac"], mul.inputs[1])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    re = ramp.color_ramp.elements
    re[0].position = 0.14
    re[0].color = (0.0, 0.0, 0.0, 1.0)
    re[1].position = 0.62
    re[1].color = (opacity_max, opacity_max, opacity_max, 1.0)
    nt.links.new(mul.outputs["Value"], ramp.inputs["Fac"])

    nt.links.new(ramp.outputs["Color"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(diff.outputs["BSDF"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    return mat


@_shared_material
def _make_fire_sprite_material(name: str, img_path: str, strength: float = 2.6):
    """Material BLENDED para sprites reais de fogo do Project Zomboid (`Fire_01_*` / `FireFlame.png`)."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emiss = nt.nodes.new("ShaderNodeEmission")
    emiss.inputs["Strength"].default_value = strength

    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(img_path, check_existing=True)
    tex.interpolation = "Closest"
    tex.extension = "CLIP"

    nt.links.new(tex.outputs["Color"], emiss.inputs["Color"])
    nt.links.new(tex.outputs["Alpha"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(emiss.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    return mat


@_shared_material
def _make_soft_ember_material(name: str):
    """Shader circular suave para faíscas (zero quadrados amarelos duros)."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emiss = nt.nodes.new("ShaderNodeEmission")
    emiss.inputs["Color"].default_value = (1.0, 0.44, 0.06, 1.0)
    emiss.inputs["Strength"].default_value = 3.8

    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Location"].default_value = (-1.0, -1.0, 0.0)
    mp.inputs["Scale"].default_value = (2.0, 2.0, 1.0)
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "SPHERICAL"
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    elems = ramp.color_ramp.elements
    elems[0].position = 0.08
    elems[0].color = (0.0, 0.0, 0.0, 1.0)
    elems[1].position = 0.72
    elems[1].color = (1.0, 1.0, 1.0, 1.0)

    nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], grad.inputs["Vector"])
    nt.links.new(grad.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(emiss.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    return mat


def _hazard_at_frame(hazard_timeline: list, frame: int, default_hazard: str = "fire_small") -> str:
    if not hazard_timeline:
        return default_hazard
    active = str(hazard_timeline[0].get("hazard") or "none")
    for entry in hazard_timeline:
        if frame >= int(entry.get("start_frame") or 1):
            active = str(entry.get("hazard") or "none")
    return active


def _set_obj_hide_render_keyframes(obj, total_frames: int, visible_fn, constant: bool = True) -> None:
    for f in range(1, total_frames + 1):
        obj.hide_render = not bool(visible_fn(f))
        obj.keyframe_insert(data_path="hide_render", frame=f)
    if constant and obj.animation_data and obj.animation_data.action:
        for fc in mixamo_utils.iter_action_fcurves(obj.animation_data.action):
            if str(getattr(fc, "data_path", "")) == "hide_render":
                for kp in getattr(fc, "keyframe_points", ()):
                    kp.interpolation = "CONSTANT"


@_shared_material
def _make_spark_streak_material(name: str, color=(1.0, 0.96, 0.64, 1.0), strength: float = 5.5):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emiss = nt.nodes.new("ShaderNodeEmission")
    emiss.inputs["Color"].default_value = color
    emiss.inputs["Strength"].default_value = float(strength)
    nt.links.new(emiss.outputs["Emission"], out.inputs["Surface"])
    return mat


def _build_electric_sparks(
    focal_gx: float,
    focal_gy: float,
    duration_frames: int,
    cam_rot_euler,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
    render_mode: str = "process",
):
    """20 traços emissivos nítidos (amarelo/azul-elétrico) em 4 rajadas parabólicas + 5 plumas de fumaça."""
    dur = max(2, int(duration_frames))
    sx = (focal_gx - focal_gy) * 0.5
    sy = -(focal_gx + focal_gy) * 0.25 + 0.18
    base_depth = iso_math.tile_depth(focal_gx, focal_gy, layer=3.8, sub_order=2.8) + 0.34
    origin = cam_r * sx + cam_u * sy - cam_f * base_depth

    mat_y = _make_spark_streak_material("PZSparkYellow", color=(1.0, 0.68, 0.04, 1.0), strength=2.4)
    mat_b = _make_spark_streak_material("PZSparkBlue", color=(0.10, 0.62, 1.0, 1.0), strength=2.3)
    cam_mat = cam_rot_euler.to_matrix()
    rng = random.Random(707)

    # 4 rajadas intermitentes distribuídas ao longo da cena (ou 1 rajada visível no frame 1 em still)
    burst_starts = (
        [max(1, int(dur * frac)) for frac in (0.08, 0.32, 0.58, 0.80)]
        if render_mode != "still"
        else [1]
    )
    burst_len = 16 if render_mode != "still" else 2
    n_sparks = 20
    gravity = 1.95
    for i in range(n_sparks):
        b_idx = i % len(burst_starts)
        b_start = burst_starts[b_idx]
        vx = rng.uniform(-1.05, 1.05)
        vy = rng.uniform(0.25, 1.15)
        if abs(vx) < 0.24:
            vx = 0.45 if (i % 2 == 0) else -0.45
        s_len = rng.uniform(0.11, 0.20)
        s_w = rng.uniform(0.015, 0.025)
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=origin)
        sp = bpy.context.active_object
        sp.name = f"ElecSpark_{i:02d}"
        sp.scale = (s_len, s_w, 1.0)
        sp.data.materials.append(mat_b if (i % 3 == 0) else mat_y)
        if hasattr(sp, "visible_shadow"):
            sp.visible_shadow = False

        if render_mode == "still":
            t_s = 0.14 + (i % 5) * 0.07
            dx_s = vx * t_s
            dy_s = vy * t_s - 0.5 * gravity * (t_s ** 2)
            sp.location = origin + cam_r * dx_s + cam_u * dy_s - cam_f * 0.05
            ang = math.atan2(vy - gravity * t_s, vx)
            sp.rotation_euler = (cam_mat @ mathutils.Matrix.Rotation(ang, 3, "Z")).to_euler("XYZ")
        else:
            b_end = min(dur, b_start + burst_len)
            for f in range(b_start, b_end + 1, 2):
                t_s = (f - b_start) / 24.0
                dx_s = vx * t_s
                dy_s = vy * t_s - 0.5 * gravity * (t_s ** 2)
                sp.location = origin + cam_r * dx_s + cam_u * dy_s - cam_f * 0.05
                ang = math.atan2(vy - gravity * t_s, vx)
                sp.rotation_euler = (cam_mat @ mathutils.Matrix.Rotation(ang, 3, "Z")).to_euler("XYZ")
                sp.keyframe_insert(data_path="location", frame=f)
                sp.keyframe_insert(data_path="rotation_euler", frame=f)
            _set_obj_hide_render_keyframes(sp, dur, lambda f, bs=b_start, be=b_end: bs <= f <= be, constant=True)

    # 5 baforadas sutis de fumaça cinza subindo do aparelho
    smoke_mat = _make_procedural_smoke_material("PZSparkSmokeMat", opacity_max=0.34)
    for k in range(5):
        p0 = origin + cam_r * rng.uniform(-0.14, 0.14) + cam_u * (0.10 + k * 0.16) - cam_f * 0.03
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=p0)
        sm = bpy.context.active_object
        sm.name = f"SparkSmoke_{k:02d}"
        sm.rotation_euler = cam_rot_euler
        sc0 = 0.34 + k * 0.09
        sm.scale = (sc0, sc0 * 0.85, 1.0)
        sm.data.materials.append(smoke_mat)
        if hasattr(sm, "visible_shadow"):
            sm.visible_shadow = False
        if render_mode != "still":
            for f in sorted(set(list(range(1, dur + 1, max(1, dur // 6))) + [dur])):
                ph = (f - 1) / float(max(1, dur - 1))
                sm.location = p0 + cam_u * (0.16 * ph) + cam_r * (0.05 * math.sin(2.0 * math.pi * ph + k))
                sm.keyframe_insert(data_path="location", frame=f)
    return None


# Fração do card 128×256 ocupada pela chama desenhada em `Fire_01_*` (encostada na borda inferior)
_FIRE_ART_HEIGHT = 0.24
_FIRE_ART_WIDTH = 0.40


def _build_fire_and_smoke(
    focal_gx: float,
    focal_gy: float,
    duration_frames: int,
    cam_rot_euler,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
    fire_intensity: float = 1.0,
    fire_sprite_paths: list = None,
    fire_anchor_type: str = "countertop",
    render_mode: str = "loop",
    hazard_timeline: list = None,
    fire_window_edge: str = "N",
    fire_wall_depth: float = None,
    fire_prop_depth: float = None,
    fire_cover_height: float = 0.0,
):
    """Cria fogo real do PZ (flipbook `Fire_01_*` / `FireFlame.png`), sem luz POINT vazando por paredes."""
    intensity = max(0.8, min(1.7, float(fire_intensity or 1.0)))
    sx = (focal_gx - focal_gy) * 0.5
    if fire_prop_depth is not None:
        # Como no `IsoFire`: nasce no piso do tile e é desenhado depois de todos os props dele
        flame_h = max(0.55, float(fire_cover_height or 0.0) + 0.14) * (1.0 + 0.20 * (intensity - 1.0))
        base_card_h = flame_h / _FIRE_ART_HEIGHT / intensity
        # Largura limitada ao losango do tile: além dele a chama seria cortada pela parede vizinha
        base_card_w = min(base_card_h * 0.5, 0.80 / _FIRE_ART_WIDTH / intensity)
        sy = iso_math.cell_floor_center_screen(focal_gx, focal_gy)[1] + 0.5 * base_card_h * intensity
        base_depth = float(fire_prop_depth) + 0.05
    elif fire_anchor_type == "window_interior":
        # Estritamente ATRÁS da parede externa (visto apenas através do vão alpha==0 da janela aberta!)
        sy = -(focal_gx + focal_gy) * 0.25 + 0.68
        base_card_w, base_card_h = 0.96, 1.72
        if fire_wall_depth is not None:
            base_depth = float(fire_wall_depth) - 0.14
        else:
            base_depth = iso_math.tile_depth(focal_gx, focal_gy, layer=1.2)
    elif fire_anchor_type == "countertop":
        sy = -(focal_gx + focal_gy) * 0.25 + 0.62
        base_card_w, base_card_h = 0.72, 1.44
        base_depth = ((focal_gx + focal_gy) * 10.0 + 3.8 * 1.5 + 2.4 * 0.15) * 0.08 + 0.30
    elif fire_anchor_type == "window":
        sx += -0.22 if str(fire_window_edge or "N").strip().upper() == "W" else 0.22
        sy = -(focal_gx + focal_gy) * 0.25 + 0.72
        base_card_w, base_card_h = 0.76, 1.52
        base_depth = ((focal_gx + focal_gy) * 10.0 + 3.0 * 1.5) * 0.08 + 0.24
    elif fire_anchor_type == "wall":
        sy = -(focal_gx + focal_gy) * 0.25 + 0.48
        base_card_w, base_card_h = 0.80, 1.60
        base_depth = ((focal_gx + focal_gy) * 10.0 + 2.8 * 1.5) * 0.08 + 0.22
    else:
        base_card_w, base_card_h = 0.82, 1.64
        # O desenho da chama encosta na borda inferior do card: a borda fica no centro do piso da célula
        sy = iso_math.cell_floor_center_screen(focal_gx, focal_gy)[1] + 0.5 * base_card_h * intensity - 0.05
        base_depth = ((focal_gx + focal_gy) * 10.0 + 3.4 * 1.5) * 0.08 + 0.26
    anchor = cam_r * sx + cam_u * sy - cam_f * base_depth

    dur = max(2, int(duration_frames))
    frame_samples = sorted(set(list(range(1, dur + 1, max(1, dur // 6))) + [dur]))
    valid_sprites = [p for p in (fire_sprite_paths or []) if p and os.path.isfile(p)]

    def _spawn_flame_cluster(cluster_name: str, cluster_anchor, scale_mult: float, phase_offset: int = 0):
        card_w = base_card_w * scale_mult
        card_h = base_card_h * scale_mult  # mantém proporção 1:2 dos tiles 128×256 do PZ
        if valid_sprites:
            n_sp = len(valid_sprites)
            cards = []
            for s_idx, sp_path in enumerate(valid_sprites):
                bpy.ops.mesh.primitive_plane_add(size=1.0, location=cluster_anchor)
                fl = bpy.context.active_object
                fl.name = f"{cluster_name}_F{s_idx:02d}"
                fl.rotation_euler = cam_rot_euler
                fl.scale = (card_w, card_h, 1.0)
                fl.data.materials.append(
                    _make_fire_sprite_material(f"{cluster_name}_Mat_{s_idx:02d}", sp_path, strength=2.6)
                )
                if hasattr(fl, "visible_shadow"):
                    fl.visible_shadow = False
                cards.append(fl)

            if render_mode == "still" or n_sp == 1:
                show_idx = phase_offset % n_sp
                for s_idx, fl in enumerate(cards):
                    fl.hide_render = (s_idx != show_idx)
                    fl.hide_viewport = (s_idx != show_idx)
            else:
                for f in range(1, dur + 1):
                    haz_f = _hazard_at_frame(hazard_timeline, f, "fire_small")
                    flames_on = haz_f in ("fire_small", "fire_spreading")
                    ph = 0.0 if f in (1, dur) else (f - 1) / float(dur - 1)
                    active_idx = (int(round(ph * n_sp * (2.0 if render_mode == "process" else 1.0))) + phase_offset) % n_sp
                    for s_idx, fl in enumerate(cards):
                        fl.hide_render = (not flames_on) or (s_idx != active_idx)
                        fl.keyframe_insert(data_path="hide_render", frame=f)
        else:
            # Fallback procedural se nenhum sprite PZ estiver disponível (centrado, por isso desce até o piso)
            if fire_anchor_type == "floor":
                cluster_anchor = cluster_anchor - cam_u * (0.36 * scale_mult)
            flame_specs = (
                (0.0, 0.02, 0.00, 0.62 * scale_mult, 0.92 * scale_mult, 0.0),
                (-0.14 * scale_mult, -0.02, 0.04, 0.46 * scale_mult, 0.68 * scale_mult, 1.7),
            )
            for idx, (dx, dy, dz, w, h, seed_off) in enumerate(flame_specs):
                pos = cluster_anchor + cam_r * dx + cam_u * dy - cam_f * dz
                bpy.ops.mesh.primitive_plane_add(size=1.0, location=pos)
                fl = bpy.context.active_object
                fl.name = f"{cluster_name}_Proc_{idx:02d}"
                fl.rotation_euler = cam_rot_euler
                fl.scale = (w, h, 1.0)
                fl.data.materials.append(_make_procedural_fire_material(f"{cluster_name}_ProcMat_{idx}", dur, seed_off))
                if hasattr(fl, "visible_shadow"):
                    fl.visible_shadow = False

    _spawn_flame_cluster("FireMain", anchor, intensity, phase_offset=0)
    if intensity > 1.15:
        if fire_prop_depth is not None:
            # Segunda chama encostada no piso do mesmo tile, sem invadir a parede ao lado
            spread_k = 0.55
            spread_anchor = anchor - cam_r * 0.22 - cam_u * (0.5 * base_card_h * intensity * (1.0 - spread_k)) - cam_f * 0.02
        else:
            spread_k = 0.72
            spread_anchor = anchor + cam_r * 0.34 - cam_u * 0.14 - cam_f * 0.03
        _spawn_flame_cluster("FireSpread", spread_anchor, spread_k * intensity, phase_offset=3)

    # No chão, a chama ocupa só a base do card: fagulhas e fumaça partem dela, não do meio do card
    if fire_prop_depth is not None:
        plume_anchor = anchor + cam_u * (flame_h * 0.9 - 0.5 * base_card_h * intensity)
    elif fire_anchor_type == "floor":
        plume_anchor = anchor - cam_u * (0.45 * intensity)
    else:
        plume_anchor = anchor

    # 3 plumas suaves de fumaça emergindo diretamente do topo da chama Fire_01_*
    smoke_mat = _make_procedural_smoke_material("PZSmokeSoftMat", opacity_max=min(0.46, 0.30 * intensity))
    for i in range(3):
        dx = (-0.14 + i * 0.14)
        base_p = plume_anchor + cam_r * dx + cam_u * (0.04 + i * 0.16) - cam_f * (0.04 + i * 0.02)
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=base_p)
        sm = bpy.context.active_object
        sm.name = f"SmokeCard_{i:02d}"
        sm.rotation_euler = cam_rot_euler
        sc0 = (0.56 + i * 0.14) * (0.9 + 0.12 * intensity)
        sm.scale = (sc0, sc0 * 0.84, 1.0)
        sm.data.materials.append(smoke_mat)
        if hasattr(sm, "visible_shadow"):
            sm.visible_shadow = False
        if render_mode != "still":
            for f in frame_samples:
                ph = 0.0 if f in (1, dur) else (f - 1) / float(dur)
                sm.location = base_p + cam_u * (0.08 * math.sin(2.0 * math.pi * ph + i)) + cam_r * (0.05 * math.cos(2.0 * math.pi * ph + i))
                sm.keyframe_insert(data_path="location", frame=f)
            if hazard_timeline:
                _set_obj_hide_render_keyframes(
                    sm,
                    dur,
                    lambda f: _hazard_at_frame(hazard_timeline, f, "none") in ("smoke_only", "fire_small", "fire_spreading"),
                )

    # 5 faíscas circulares suaves logo acima da chama (sem quadrados duros)
    ember_mat = _make_soft_ember_material("PZEmberSoft")
    rng = random.Random(101)
    for i in range(5):
        dx = rng.uniform(-0.18, 0.18) * intensity
        dy = rng.uniform(-0.18, 0.22) * intensity
        ep0 = plume_anchor + cam_r * dx + cam_u * dy - cam_f * 0.10
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=ep0)
        em = bpy.context.active_object
        em.name = f"Ember_{i:02d}"
        em.rotation_euler = cam_rot_euler
        em.scale = (0.048, 0.048, 1.0)
        em.data.materials.append(ember_mat)
        if hasattr(em, "visible_shadow"):
            em.visible_shadow = False
        if render_mode != "still":
            for f in frame_samples:
                ph = 0.0 if f in (1, dur) else (f - 1) / float(dur)
                em.location = ep0 + cam_u * (0.14 * math.sin(2.0 * math.pi * ph + i)) + cam_r * (0.05 * math.cos(2.0 * math.pi * ph + i * 1.3))
                em.keyframe_insert(data_path="location", frame=f)
            if hazard_timeline:
                _set_obj_hide_render_keyframes(
                    em,
                    dur,
                    lambda f: _hazard_at_frame(hazard_timeline, f, "none") in ("sparks", "fire_small", "fire_spreading"),
                )

    # Tile cards agora são Unlit (cor calculada em `pz_light`), então retornamos apenas a direção do foco
    # para a sombra direcional HD-2D dos atores 3D — zero `Point` criando arco escuro na grama/cerca!
    return (anchor - cam_f * 0.85 + cam_u * 0.12).copy()


@_shared_material
def _make_shadow_ellipse_material(name: str, opacity: float = 0.42):
    """Sombra radial unlit suave fiel ao Project Zomboid (sem aresta dura e sem tint de luzes)."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    black_em = nt.nodes.new("ShaderNodeEmission")
    black_em.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    black_em.inputs["Strength"].default_value = 0.0
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Location"].default_value = (-1.0, -1.0, 0.0)
    mp.inputs["Scale"].default_value = (2.0, 2.0, 0.0)
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "QUADRATIC_SPHERE"
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    elems = ramp.color_ramp.elements
    elems[0].position = 0.0
    elems[0].color = (0.0, 0.0, 0.0, 1.0)
    elems[1].position = 1.0
    elems[1].color = (opacity, opacity, opacity, 1.0)
    nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], grad.inputs["Vector"])
    nt.links.new(grad.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(black_em.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    return mat


def _measure_foot_sole_world(meshes, fallback_pos: mathutils.Vector, frame: int = 1) -> mathutils.Vector:
    """Mede o centro real da sola dos pés na malha avaliada no frame indicado."""
    if frame is not None:
        bpy.context.scene.frame_set(int(frame))
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    pts = []
    min_z = float("inf")
    max_z = float("-inf")
    for obj in meshes or ():
        if obj is None or obj.type != "MESH":
            continue
        eval_obj = obj.evaluated_get(deps)
        mesh = eval_obj.to_mesh()
        try:
            mw = eval_obj.matrix_world
            for v in mesh.vertices:
                wv = mw @ v.co
                pts.append(wv)
                if wv.z < min_z:
                    min_z = wv.z
                if wv.z > max_z:
                    max_z = wv.z
        finally:
            eval_obj.to_mesh_clear()
    if not pts or not math.isfinite(min_z):
        return fallback_pos.copy()
    span = max(0.05, max_z - min_z)
    foot_pts = [p for p in pts if p.z <= min_z + 0.10 * span]
    if not foot_pts:
        return mathutils.Vector((fallback_pos.x, fallback_pos.y, min_z))
    avg_x = sum(p.x for p in foot_pts) / len(foot_pts)
    avg_y = sum(p.y for p in foot_pts) / len(foot_pts)
    return mathutils.Vector((avg_x, avg_y, min_z))


_GAIT_ACTIONS = {"walk", "run", "sprint", "flee_door", "zombie_walk", "zombie_run"}


def _pelvis_ground_point(holder, floor_rel_z: float, frame: int = 1):
    """Projeção da bacia no chão: centro do corpo durante a passada, quando só um pé toca o piso."""
    bpy.context.scene.frame_set(int(frame))
    bpy.context.view_layer.update()
    arm = next((c for c in holder.children if c.type == "ARMATURE"), None)
    bone = arm.pose.bones.get("Bip01_Pelvis") if arm is not None else None
    if bone is None:
        return None
    head = arm.matrix_world @ bone.head
    return mathutils.Vector((head.x, head.y, holder.location.z + floor_rel_z))


def _create_grounded_character_shadow(
    name: str,
    holder,
    meshes,
    cam_rot_euler,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
    dominant_light_pos: mathutils.Vector = None,
    follow_holder: bool = False,
    duration_frames: int = 1,
    anchor_mode: str = "feet",
):
    """Sombra radial única e suave fiel ao Project Zomboid sob os pés (sem CastShadow artificial)."""
    _ = dominant_light_pos
    bpy.context.scene.frame_set(1)
    bpy.context.view_layer.update()
    base_holder_loc = holder.location.copy()
    foot_pos = _measure_foot_sole_world(meshes, base_holder_loc)
    if anchor_mode == "pelvis":
        foot_pos = _pelvis_ground_point(holder, foot_pos.z - holder.location.z) or foot_pos

    contact_mat = _make_shadow_ellipse_material("PZContactShadowRadial", opacity=0.42)
    contact_loc = foot_pos + cam_f * 0.06
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=contact_loc)
    contact = bpy.context.active_object
    contact.name = f"{name}_ContactShadow"
    contact.rotation_euler = cam_rot_euler
    contact.scale = (0.54, 0.27, 1.0)
    contact.data.materials.append(contact_mat)
    if hasattr(contact, "visible_shadow"):
        contact.visible_shadow = False

    if follow_holder and duration_frames > 2:
        step = 1 if duration_frames <= 120 else 2
        frames_sample = sorted(set(list(range(1, duration_frames + 1, step)) + [duration_frames]))
        for f in frames_sample:
            bpy.context.scene.frame_set(f)
            delta = holder.location - base_holder_loc
            contact.location = contact_loc + delta
            contact.keyframe_insert(data_path="location", frame=f)
        bpy.context.scene.frame_set(1)
    return contact, None


@_shared_material
def _make_water_drop_material(name: str = "PZWaterPourMat"):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    mix_sh.inputs["Fac"].default_value = 0.78
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emiss = nt.nodes.new("ShaderNodeEmission")
    emiss.inputs["Color"].default_value = (0.16, 0.68, 1.0, 1.0)
    emiss.inputs["Strength"].default_value = 1.45
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(emiss.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    return mat


@_shared_material
def _make_steam_material(name: str = "PZSteamMat", opacity_max: float = 0.68):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "BLENDED"
        except Exception:
            pass
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emiss = nt.nodes.new("ShaderNodeEmission")
    emiss.inputs["Color"].default_value = (0.82, 0.88, 0.96, 1.0)
    emiss.inputs["Strength"].default_value = 0.92
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Location"].default_value = (-1.0, -1.0, 0.0)
    mp.inputs["Scale"].default_value = (2.0, 2.0, 0.0)
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "QUADRATIC_SPHERE"
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    ramp.color_ramp.elements[0].position = 0.05
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.92
    ramp.color_ramp.elements[1].color = (opacity_max, opacity_max, opacity_max, 1.0)
    nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], grad.inputs["Vector"])
    nt.links.new(grad.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(emiss.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    return mat


def _build_water_pour_fx(
    actor_cell,
    target_cell,
    start_frame: int,
    end_frame: int,
    duration_frames: int,
    cam_rot_euler,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
    render_mode: str = "process",
):
    """Jato/gotas parabólicas azul-claras da mão ao alvo + vapor branco subindo no contato."""
    dur = max(2, int(duration_frames))
    sf = max(1, min(dur, int(start_frame or 1)))
    ef = max(sf, min(dur, int(end_frame or dur)))
    agx, agy = float(actor_cell[0]), float(actor_cell[1])
    tgx, tgy = float(target_cell[0]), float(target_cell[1])
    asx, asy = iso_math.cell_floor_center_screen(agx, agy)
    tsx, tsy = iso_math.cell_floor_center_screen(tgx, tgy)

    ox = asx + (tsx - asx) * 0.42
    oy = asy + 0.78
    tx = tsx + 0.04
    ty = tsy + 0.62
    depth = max(iso_math.actor_depth(agx, agy), iso_math.tile_depth(tgx, tgy, layer=3.8)) + 0.34

    origin = cam_r * ox + cam_u * oy - cam_f * depth
    dx_tot = tx - ox
    dy_tot = ty - oy
    cam_mat = cam_rot_euler.to_matrix()
    drop_mat = _make_water_drop_material()
    steam_mat = _make_steam_material()
    rng = random.Random(909)

    n_drops = 18
    cycle_f = 16
    for i in range(n_drops):
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=origin)
        dr = bpy.context.active_object
        dr.name = f"WaterDrop_{i:02d}"
        dr.scale = (rng.uniform(0.055, 0.082), rng.uniform(0.026, 0.036), 1.0)
        dr.data.materials.append(drop_mat)
        if hasattr(dr, "visible_shadow"):
            dr.visible_shadow = False

        jit_x = rng.uniform(-0.05, 0.05)
        jit_y = rng.uniform(-0.04, 0.04)
        arc_h = rng.uniform(0.14, 0.24)
        phase = i / float(n_drops)

        if render_mode == "still":
            t_u = phase
            px = dx_tot * t_u + jit_x * t_u
            py = dy_tot * t_u + arc_h * (4.0 * t_u * (1.0 - t_u)) + jit_y * t_u
            d_px = dx_tot + jit_x
            d_py = dy_tot + arc_h * 4.0 * (1.0 - 2.0 * t_u) + jit_y
            dr.location = origin + cam_r * px + cam_u * py
            ang = math.atan2(d_py, d_px)
            dr.rotation_euler = (cam_mat @ mathutils.Matrix.Rotation(ang, 3, "Z")).to_euler("XYZ")
        else:
            offset_f = int(round(phase * cycle_f))
            for f in range(sf, ef + 1, 2):
                t_u = ((f - sf + offset_f) % cycle_f) / float(max(1, cycle_f - 1))
                px = dx_tot * t_u + jit_x * t_u
                py = dy_tot * t_u + arc_h * (4.0 * t_u * (1.0 - t_u)) + jit_y * t_u
                d_px = dx_tot + jit_x
                d_py = dy_tot + arc_h * 4.0 * (1.0 - 2.0 * t_u) + jit_y
                dr.location = origin + cam_r * px + cam_u * py
                ang = math.atan2(d_py, d_px)
                dr.rotation_euler = (cam_mat @ mathutils.Matrix.Rotation(ang, 3, "Z")).to_euler("XYZ")
                dr.keyframe_insert(data_path="location", frame=f)
                dr.keyframe_insert(data_path="rotation_euler", frame=f)
            _set_obj_hide_render_keyframes(dr, dur, lambda f, a=sf, b=ef: a <= f <= b, constant=True)

    # 8 plumas de vapor branco subindo do alvo ao contato da água
    steam_sf = min(dur, sf + 6)
    steam_ef = min(dur, ef + 12)
    steam_base = cam_r * tx + cam_u * (ty + 0.14) - cam_f * (depth + 0.04)
    n_steam = 8
    steam_cycle = 28
    for k in range(n_steam):
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=steam_base)
        st = bpy.context.active_object
        st.name = f"WaterSteam_{k:02d}"
        st.rotation_euler = cam_rot_euler
        st.data.materials.append(steam_mat)
        if hasattr(st, "visible_shadow"):
            st.visible_shadow = False

        drift_x = rng.uniform(-0.18, 0.18)
        phase = k / float(n_steam)
        if render_mode == "still":
            t_u = 0.15 + phase * 0.80
            sc = 0.28 + t_u * 0.48
            st.location = steam_base + cam_r * (drift_x * t_u) + cam_u * (t_u * 0.72)
            st.scale = (sc, sc * 0.90, 1.0)
        else:
            offset_k = int(round(phase * steam_cycle))
            for f in range(steam_sf, steam_ef + 1, 2):
                t_u = ((f - steam_sf + offset_k) % steam_cycle) / float(max(1, steam_cycle - 1))
                sc = 0.24 + t_u * 0.54
                st.location = steam_base + cam_r * (drift_x * t_u) + cam_u * (t_u * 0.78)
                st.scale = (sc, sc * 0.90, 1.0)
                st.keyframe_insert(data_path="location", frame=f)
                st.keyframe_insert(data_path="scale", frame=f)
            _set_obj_hide_render_keyframes(st, dur, lambda f, a=steam_sf, b=steam_ef: a <= f <= b, constant=True)


@_shared_material
def _make_soft_disc_material(name: str, color=(1.0, 1.0, 1.0), opacity: float = 0.6, strength: float = 1.0, core: float = 0.0):
    """Disco unlit de borda suave; `core` maior deixa o centro mais cheio (gota, clarão, mancha)."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emiss = nt.nodes.new("ShaderNodeEmission")
    emiss.inputs["Color"].default_value = (color[0], color[1], color[2], 1.0)
    emiss.inputs["Strength"].default_value = float(strength)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Location"].default_value = (-1.0, -1.0, 0.0)
    mp.inputs["Scale"].default_value = (2.0, 2.0, 0.0)
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "SPHERICAL"
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    ramp.color_ramp.elements[0].position = 0.02
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = max(0.08, 0.95 - float(core))
    ramp.color_ramp.elements[1].color = (opacity, opacity, opacity, 1.0)
    nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], grad.inputs["Vector"])
    nt.links.new(grad.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(emiss.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])
    return mat


class _FxStage:
    """Base de câmera e quadros compartilhada pelos construtores de efeitos de uma cena."""

    def __init__(self, cam_rot, cam_r, cam_u, cam_f, duration_frames, render_mode):
        self.cam_rot, self.cam_r, self.cam_u, self.cam_f = cam_rot, cam_r, cam_u, cam_f
        self.cam_mat = cam_rot.to_matrix()
        self.dur = max(2, int(duration_frames))
        self.render_mode = render_mode
        self.still = render_mode == "still"

    def point(self, cell, up: float = 0.0, right: float = 0.0, front: float = 0.0):
        """Ponto da célula no plano da câmera; `front` aproxima da câmera sem mudar a posição na tela."""
        sx, sy = iso_math.cell_floor_center_screen(float(cell[0]), float(cell[1]))
        depth = iso_math.actor_depth(float(cell[0]), float(cell[1])) + front
        return self.cam_r * (sx + right) + self.cam_u * (sy + up) - self.cam_f * depth

    def screen_dir(self, fx):
        """Direção na tela do alvo (ou para onde o ator olha, quando não há alvo)."""
        cx, cy = fx["cell"]
        tx, ty = fx["target_cell"]
        if abs(tx - cx) + abs(ty - cy) < 1e-3:
            dx, dy = iso_math.facing_vec_grid(fx["facing_deg"])
            tx, ty = cx + dx, cy + dy
        ax, ay = iso_math.cell_floor_center_screen(cx, cy)
        bx, by = iso_math.cell_floor_center_screen(tx, ty)
        norm = math.hypot(bx - ax, by - ay) or 1.0
        return (bx - ax) / norm, (by - ay) / norm

    def card(self, name, loc, scale, mat, angle: float = 0.0):
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=loc)
        obj = bpy.context.active_object
        obj.name = name
        obj.scale = (scale[0], scale[1], 1.0)
        rot = mathutils.Matrix.Rotation(angle, 3, "Z") if angle else mathutils.Matrix.Identity(3)
        obj.rotation_euler = (self.cam_mat @ rot).to_euler("XYZ")
        obj.data.materials.append(mat)
        if hasattr(obj, "visible_shadow"):
            obj.visible_shadow = False
        return obj

    def visible_between(self, obj, windows) -> None:
        """Mostra o objeto só nas janelas `[(início, fim)]`, com chaves apenas nas transições."""
        if self.still:
            return
        marks = {1: False}
        for start, end in windows:
            if start > self.dur:
                continue
            marks[max(1, start)] = True
            if end + 1 <= self.dur:
                marks.setdefault(end + 1, False)
        for frame in sorted(marks):
            obj.hide_render = not marks[frame]
            obj.keyframe_insert(data_path="hide_render", frame=frame)
        for fc in mixamo_utils.iter_action_fcurves(obj.animation_data.action):
            if str(getattr(fc, "data_path", "")) == "hide_render":
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT"


def _fx_fire(stage: _FxStage, fx: dict):
    prm = fx.get("params") or {}
    return _build_fire_and_smoke(
        fx["cell"][0],
        fx["cell"][1],
        stage.dur,
        stage.cam_rot,
        stage.cam_r,
        stage.cam_u,
        stage.cam_f,
        fire_intensity=fx["intensity"],
        fire_sprite_paths=prm.get("sprite_paths") or [],
        fire_anchor_type=str(prm.get("anchor_type") or "floor"),
        render_mode=stage.render_mode,
        hazard_timeline=prm.get("hazard_timeline"),
        fire_window_edge=str(prm.get("window_edge") or "N"),
        fire_wall_depth=prm.get("wall_depth"),
        fire_prop_depth=prm.get("prop_depth"),
        fire_cover_height=float(prm.get("cover_height") or 0.0),
    )


def _fx_sparks(stage: _FxStage, fx: dict):
    return _build_electric_sparks(
        fx["cell"][0], fx["cell"][1], stage.dur, stage.cam_rot, stage.cam_r, stage.cam_u, stage.cam_f,
        render_mode=stage.render_mode,
    )


def _fx_water_stream(stage: _FxStage, fx: dict):
    return _build_water_pour_fx(
        actor_cell=fx["cell"],
        target_cell=fx["target_cell"],
        start_frame=fx["start_frame"],
        end_frame=fx["end_frame"],
        duration_frames=stage.dur,
        cam_rot_euler=stage.cam_rot,
        cam_r=stage.cam_r,
        cam_u=stage.cam_u,
        cam_f=stage.cam_f,
        render_mode=stage.render_mode,
    )


def _fx_rain(stage: _FxStage, fx: dict):
    return _build_rain_streaks(stage.dur, stage.cam_rot, stage.cam_r, stage.cam_u, stage.cam_f)


def _fx_smoke(stage: _FxStage, fx: dict):
    """Coluna contínua de fumaça que sobe, alarga e some no topo (fecha o ciclo em clipes `loop`)."""
    k = fx["intensity"]
    mat = _make_soft_disc_material("PZFxSmoke", color=(0.30, 0.30, 0.33), opacity=round(min(0.55, 0.36 * k), 3), strength=0.9)
    rng = random.Random(fx["seed"])
    count, rise = 7, 1.35
    cycle = max(12, stage.dur - 1)
    turns = max(1, round(cycle / 44.0))
    for i in range(count):
        drift = rng.uniform(-0.12, 0.20)
        obj = stage.card(f"FxSmoke_{i:02d}", stage.point(fx["cell"], front=0.36), (0.3, 0.3), mat)
        frames = [1] if stage.still else sorted(set(range(1, stage.dur + 1, 2)) | {stage.dur})
        for f in frames:
            u = (i / count + turns * (f - 1) / float(cycle)) % 1.0
            grow = (0.34 + 0.72 * u) * k
            # Nasce e some com escala zero: nenhum salto visível quando a baforada recomeça
            fade = min(1.0, u / 0.12, (1.0 - u) / 0.22)
            obj.location = stage.point(fx["cell"], up=0.42 + rise * u, right=drift * u, front=0.36 + 0.01 * i)
            obj.scale = (grow * fade, grow * 0.9 * fade, 1.0)
            if not stage.still:
                obj.keyframe_insert(data_path="location", frame=f)
                obj.keyframe_insert(data_path="scale", frame=f)
        stage.visible_between(obj, [(fx["start_frame"], fx["end_frame"])])


def _fx_muzzle_flash(stage: _FxStage, fx: dict):
    """Clarões curtos (2 quadros) na ponta da arma, na direção do alvo, repetidos enquanto durar a ação."""
    k = fx["intensity"]
    dx, dy = stage.screen_dir(fx)
    ang = math.atan2(dy, dx)
    core = _make_soft_disc_material("PZFxFlashCore", color=(1.0, 0.90, 0.58), opacity=1.0, strength=3.2, core=0.5)
    glow = _make_soft_disc_material("PZFxFlashGlow", color=(1.0, 0.46, 0.08), opacity=0.72, strength=1.8, core=0.1)
    interval = int((fx.get("params") or {}).get("interval_frames") or 16)
    shots = list(range(fx["start_frame"], fx["end_frame"] + 1, max(4, interval)))
    windows = [(s, s + 1) for s in shots]
    tip = dict(up=0.86 + 0.42 * dy, right=0.42 * dx, front=0.40)
    pieces = (
        ("Glow", glow, (0.58 * k, 0.44 * k), 0.12, 0.0),
        ("Jet", core, (0.52 * k, 0.12 * k), 0.16, 0.0),
        ("CrossA", core, (0.30 * k, 0.07 * k), 0.02, math.radians(62)),
        ("CrossB", core, (0.30 * k, 0.07 * k), 0.02, math.radians(-62)),
    )
    for name, mat, size, ahead, twist in pieces:
        loc = stage.point(
            fx["cell"], up=tip["up"] + ahead * dy, right=tip["right"] + ahead * dx, front=tip["front"] + (0.02 if mat is core else 0.0)
        )
        obj = stage.card(f"FxFlash{name}", loc, size, mat, angle=ang + twist)
        stage.visible_between(obj, windows)


def _fx_blood_splat(stage: _FxStage, fx: dict):
    """Gotas balísticas saindo do corpo e mancha no chão que cresce e permanece até o fim."""
    k = fx["intensity"]
    dx, _dy = stage.screen_dir(fx)
    drop = _make_soft_disc_material("PZFxBloodDrop", color=(0.30, 0.008, 0.006), opacity=0.95, strength=0.85, core=0.6)
    stain = _make_soft_disc_material("PZFxBloodStain", color=(0.15, 0.004, 0.004), opacity=0.80, strength=0.8, core=0.55)
    rng = random.Random(fx["seed"])
    sf = fx["start_frame"]
    fall = 14
    for i in range(int(12 + 6 * k)):
        vx = dx * rng.uniform(0.2, 1.0) + rng.uniform(-0.45, 0.45)
        vy = rng.uniform(0.15, 0.95)
        size = rng.uniform(0.026, 0.055) * k
        obj = stage.card(f"FxBloodDrop_{i:02d}", stage.point(fx["cell"], up=0.8, front=0.38), (size * 1.5, size), drop)
        frames = [sf] if stage.still else range(sf, min(stage.dur, sf + fall) + 1)
        for f in frames:
            sec = 0.12 if stage.still else (f - sf) / 24.0
            up = max(0.02, 0.80 + vy * sec - 0.5 * 5.2 * sec * sec)
            obj.location = stage.point(fx["cell"], up=up, right=vx * sec, front=0.38)
            if not stage.still:
                obj.keyframe_insert(data_path="location", frame=f)
        stage.visible_between(obj, [(sf, min(stage.dur, sf + fall))])
    for i in range(3):
        ox, oy = rng.uniform(-0.20, 0.20), rng.uniform(-0.07, 0.07)
        w = rng.uniform(0.26, 0.44) * k
        # `front` abaixo da sombra dos pés: a mancha fica no piso, atrás do ator
        obj = stage.card(f"FxBloodStain_{i:02d}", stage.point(fx["cell"], up=oy, right=ox, front=-0.08), (w, w * 0.5), stain)
        if not stage.still:
            born = min(stage.dur, sf + 8 + i * 2)
            full = min(stage.dur, born + 10)
            obj.scale = (0.02, 0.01, 1.0)
            obj.keyframe_insert(data_path="scale", frame=born)
            obj.scale = (w, w * 0.5, 1.0)
            obj.keyframe_insert(data_path="scale", frame=full)
            stage.visible_between(obj, [(born, stage.dur)])


def _fx_dust_puff(stage: _FxStage, fx: dict):
    """Baforadas de poeira junto ao chão, a cada golpe da ação."""
    k = fx["intensity"]
    dx, dy = stage.screen_dir(fx)
    mat = _make_soft_disc_material("PZFxDust", color=(0.42, 0.34, 0.24), opacity=0.42, strength=0.85, core=0.15)
    rng = random.Random(fx["seed"])
    interval = max(12, int((fx.get("params") or {}).get("interval_frames") or 24))
    hits = list(range(fx["start_frame"], fx["end_frame"] + 1, interval))
    life = 16
    for i in range(6):
        side = rng.uniform(-0.34, 0.34)
        lift = rng.uniform(0.10, 0.30)
        size = rng.uniform(0.26, 0.42) * k
        base = dict(up=0.08 + 0.34 * dy, right=0.34 * dx, front=0.30 + 0.01 * i)
        obj = stage.card(f"FxDust_{i:02d}", stage.point(fx["cell"], **base), (size, size * 0.7), mat)
        if stage.still:
            obj.location = stage.point(fx["cell"], up=base["up"] + lift * 0.5, right=base["right"] + side * 0.6, front=base["front"])
            continue
        for hit in hits:
            for step in range(0, life + 1, 4):
                f = hit + step
                if f > stage.dur:
                    break
                u = step / float(life)
                sc = size * math.sin(math.pi * min(1.0, 0.18 + 0.82 * u)) * (0.6 + 0.8 * u)
                obj.location = stage.point(fx["cell"], up=base["up"] + lift * u, right=base["right"] + side * u, front=base["front"])
                obj.scale = (max(0.001, sc), max(0.001, sc * 0.7), 1.0)
                obj.keyframe_insert(data_path="location", frame=f)
                obj.keyframe_insert(data_path="scale", frame=f)
        stage.visible_between(obj, [(h, h + life - 1) for h in hits])


_SCENE_FX_BUILDERS = {
    "fire": _fx_fire,
    "sparks": _fx_sparks,
    "smoke": _fx_smoke,
    "water_stream": _fx_water_stream,
    "muzzle_flash": _fx_muzzle_flash,
    "blood_splat": _fx_blood_splat,
    "dust_puff": _fx_dust_puff,
    "rain": _fx_rain,
}


def _build_scene_fx(fx_list: list, stage: _FxStage):
    """Monta todos os efeitos da cena; devolve a posição da luz do fogo, se houver."""
    fire_light = None
    for fx in fx_list:
        result = _SCENE_FX_BUILDERS[fx["type"]](stage, fx)
        if fx["type"] == "fire" and result is not None:
            fire_light = result
    return fire_light


def _place_pz_native_character(
    gender: str,
    native_anim_path: str,
    cell: tuple,
    duration_frames: int,
    fps: int,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
    name_prefix: str = "DioramaPZNative",
    role: str = "survivor",
    facing_deg: float = 35.0,
    skin_png_path: str = "",
    skinned_clothes: list = None,
    gear: dict = None,
    rim_color=(0.45, 0.70, 1.0, 1.0),
    frame_offset: int = 0,
    beats: list = None,
    target_height: float = PZ_CHARACTER_TARGET_HEIGHT,
    path_waypoints: list = None,
):
    """Carrega rig nativo `Bip01` do PZ + animação `.X` (simples ou multi-beat NLA) + roupas/props."""
    loaded = pz_native_rig.load_pz_native_rig(gender=gender)
    if not loaded:
        return None
    arm_obj, body_mesh = loaded
    arm_obj.name = f"{name_prefix}_Arm"
    body_mesh.name = f"{name_prefix}_Body"
    standing_span = pz_native_rig.standing_body_span(arm_obj, body_mesh, native_anim_path, gender)

    valid_beats = [b for b in (beats or ()) if isinstance(b, dict)]
    is_multibeat = len(valid_beats) >= 2
    if is_multibeat:
        beat_anims = []
        for bi, b in enumerate(valid_beats):
            s_f = max(1, int(b.get("start_frame") or (1 + int(round(float(b.get("at", 0.0)) * (duration_frames - 1))))))
            if bi < len(valid_beats) - 1:
                next_b = valid_beats[bi + 1]
                e_f = max(s_f + 2, int(next_b.get("start_frame") or (1 + int(round(float(next_b.get("at", 0.5)) * (duration_frames - 1))))))
            else:
                e_f = max(s_f + 2, int(duration_frames))
            ap = str(b.get("native_anim_path") or native_anim_path)
            beat_anims.append(
                {
                    "start_frame": s_f,
                    "end_frame": e_f,
                    "anim_path": ap,
                    "one_shot": bool(b.get("one_shot", False)),
                    "lock_standing_height": bool(b.get("lock_standing_height", False)),
                }
            )
        anim_res = pz_native_rig.apply_pz_x_multibeat_animations(
            arm_obj,
            beat_anims,
            target_fps=fps,
            total_frames=max(2, duration_frames),
            blend_frames=7,
        )
    else:
        anim_res = pz_native_rig.apply_pz_x_animation(
            arm_obj,
            native_anim_path,
            strip_root_motion=True,
            target_fps=fps,
            duration_frames=max(2, duration_frames),
            use_nla=True,
            frame_offset=int(frame_offset or 0),
        )

    mixamo_utils.apply_pz_cutscene_style(
        [body_mesh],
        role=role,
        skin_png_path=skin_png_path or None,
        is_pz_native_mesh=bool(skin_png_path and os.path.isfile(skin_png_path)),
        rim_color=rim_color,
    )

    all_meshes = [body_mesh]
    for cl in (skinned_clothes or []):
        if not isinstance(cl, dict):
            continue
        c_obj = pz_native_rig.attach_pz_skinned_clothing(
            arm_obj,
            str(cl.get("model_path") or ""),
            texture_png_path=str(cl.get("texture_path") or "") or None,
            rim_color=rim_color,
        )
        if c_obj is not None:
            all_meshes.append(c_obj)

    static_gear = dict(gear or {}) if isinstance(gear, dict) else {}
    if is_multibeat:
        static_gear.pop("hand_item", None)
    if static_gear:
        gear_objs = pz_native_rig.attach_pz_character_gear(
            arm_obj,
            static_gear,
            rim_color=rim_color,
        )
        all_meshes.extend(gear_objs)

    # Itens de mão temporizados por beat (CONSTANT hide_render)
    if is_multibeat:
        beat_prop_objs = {}
        for bi, b in enumerate(valid_beats):
            g_entry = b.get("hand_item_gear")
            if isinstance(g_entry, dict):
                prop_key = str(g_entry.get("custom_glb_path") or g_entry.get("procedural") or g_entry.get("model_path") or "")
                if prop_key and prop_key not in beat_prop_objs:
                    p_objs = pz_native_rig.attach_pz_character_gear(arm_obj, {"hand_item": g_entry}, rim_color=rim_color)
                    if p_objs:
                        beat_prop_objs[prop_key] = p_objs[0]
                        all_meshes.extend(p_objs)
        for prop_key, p_obj in beat_prop_objs.items():
            def _is_prop_vis(f, pkey=prop_key):
                active_key = ""
                for b in valid_beats:
                    sf = max(1, int(b.get("start_frame") or 1))
                    if f >= sf:
                        ge = b.get("hand_item_gear")
                        active_key = str(ge.get("custom_glb_path") or ge.get("procedural") or ge.get("model_path") or "") if isinstance(ge, dict) else ""
                return active_key == pkey
            _set_obj_hide_render_keyframes(p_obj, max(2, duration_frames), _is_prop_vis, constant=True)

    gx, gy = float(cell[0]), float(cell[1])
    sx, sy = iso_math.cell_floor_center_screen(gx, gy)
    depth = iso_math.actor_depth(gx, gy)
    pos = cam_r * sx + cam_u * sy - cam_f * depth

    holder = bpy.data.objects.new(name_prefix, None)
    bpy.context.collection.objects.link(holder)
    holder.location = pos
    valid_wps = [
        wp for wp in (path_waypoints or ())
        if isinstance(wp, dict) and wp.get("gx") is not None and wp.get("gy") is not None
    ]
    if len(valid_wps) >= 2 and valid_wps[0].get("facing_deg") is not None:
        init_facing = float(valid_wps[0]["facing_deg"])
    elif is_multibeat:
        init_facing = float(valid_beats[0].get("facing_deg", facing_deg))
    else:
        init_facing = float(facing_deg)
    holder.rotation_euler = (0.0, 0.0, math.radians(init_facing))
    arm_obj.parent = holder

    for m_obj in all_meshes:
        if hasattr(m_obj, "visible_shadow"):
            m_obj.visible_shadow = False

    # Escala única por corpo, medida em pé: agachar, correr ou curvar muda a pose, nunca o tamanho
    scale = iso_math.clamp_character_height(target_height) / standing_span
    holder.scale = (scale, scale, scale)

    bpy.context.view_layer.update()
    cycle_len = int(anim_res.get("action_cycle_frames") or duration_frames)
    ground_stats = mixamo_utils.ground_character_to_floor(
        holder=holder,
        meshes=all_meshes,
        floor_z=float(pos.z),
        duration_frames=max(2, min(48, cycle_len)),
        render_mode="loop" if (duration_frames > 2 and not is_multibeat) else "still",
    )
    # Encaixe exato da sola real dos pés no centro do losango do piso (plano da câmera, depth intacto)
    first_action = str(valid_beats[0].get("action") or "") if valid_beats else ""
    foot_now = None
    if len(valid_wps) >= 2 and first_action in _GAIT_ACTIONS:
        anim_res["anchor_floor_rel_z"] = float(pos.z - holder.location.z)
        foot_now = _pelvis_ground_point(holder, anim_res["anchor_floor_rel_z"])
    anim_res["anchor_mode"] = "pelvis" if foot_now is not None else "feet"
    if foot_now is None:
        foot_now = _measure_foot_sole_world(all_meshes, holder.location)
    err_r = (pos - foot_now).dot(cam_r)
    err_u = (pos - foot_now).dot(cam_u)
    holder.location = holder.location + cam_r * err_r + cam_u * err_u
    bpy.context.view_layer.update()
    # Keyframes lineares reais por `path_waypoints` (sem "correr parado") ou entre `beats`
    if len(valid_wps) >= 2:
        base_loc = holder.location.copy()
        prev_deg = float(valid_wps[0].get("facing_deg", init_facing))
        for wp_i, wp in enumerate(valid_wps):
            wf = max(1, min(max(2, duration_frames), int(wp.get("frame") or 1)))
            wgx, wgy = float(wp["gx"]), float(wp["gy"])
            wsx, wsy = iso_math.cell_floor_center_screen(wgx, wgy)
            wdepth = float(wp["depth_override"]) if wp.get("depth_override") is not None else iso_math.actor_depth(wgx, wgy)
            w_pos = cam_r * wsx + cam_u * wsy - cam_f * wdepth
            holder.location = base_loc + (w_pos - pos)
            raw_deg = float(wp.get("facing_deg", prev_deg))
            cur_deg = iso_math.shortest_angle_deg(prev_deg, raw_deg) if wp_i > 0 else raw_deg
            holder.rotation_euler = (0.0, 0.0, math.radians(cur_deg))
            holder.keyframe_insert(data_path="location", frame=wf)
            holder.keyframe_insert(data_path="rotation_euler", frame=wf)
            prev_deg = cur_deg
        if holder.animation_data and holder.animation_data.action:
            for fc in mixamo_utils.iter_action_fcurves(holder.animation_data.action):
                if getattr(fc, "data_path", "") in ("location", "rotation_euler"):
                    for kp in getattr(fc, "keyframe_points", ()):
                        kp.interpolation = "LINEAR"
        bpy.context.scene.frame_set(1)
    elif is_multibeat:
        base_loc = holder.location.copy()
        holder.keyframe_insert(data_path="location", frame=1)
        holder.keyframe_insert(data_path="rotation_euler", frame=1)
        for bi, b in enumerate(valid_beats):
            sf = max(1, int(b.get("start_frame") or 1))
            off = b.get("cell_offset") or [0, 0]
            dgx, dgy = float(off[0]), float(off[1])
            new_gx, new_gy = gx + dgx, gy + dgy
            nsx, nsy = iso_math.cell_floor_center_screen(new_gx, new_gy)
            ndepth = iso_math.actor_depth(new_gx, new_gy)
            target_loc = cam_r * nsx + cam_u * nsy - cam_f * ndepth
            # Preserva offset de aterramento/ancoragem dos pés em relação ao pos inicial
            target_loc = base_loc + (target_loc - pos)
            target_rot_z = math.radians(float(b.get("facing_deg", init_facing)))
            if bi > 0:
                trans_end = min(duration_frames, sf + 10)
                holder.keyframe_insert(data_path="location", frame=max(1, sf - 1))
                holder.keyframe_insert(data_path="rotation_euler", frame=max(1, sf - 1))
                holder.location = target_loc
                holder.rotation_euler = (0.0, 0.0, target_rot_z)
                holder.keyframe_insert(data_path="location", frame=trans_end)
                holder.keyframe_insert(data_path="rotation_euler", frame=trans_end)
            else:
                holder.location = target_loc
                holder.rotation_euler = (0.0, 0.0, target_rot_z)
                holder.keyframe_insert(data_path="location", frame=1)
                holder.keyframe_insert(data_path="rotation_euler", frame=1)
        bpy.context.scene.frame_set(1)
    anim_res["character_scale"] = round(scale, 5)
    print(f"[render_diorama] Rig Bip01 '{name_prefix}' ({anim_res['action'].name}, multibeat={is_multibeat}): {ground_stats}")
    return holder, cycle_len, all_meshes, anim_res


def _sort_actor_by_wall_plane(holder, plane: dict, cam_f: mathutils.Vector) -> None:
    """Faz cada ponto do corpo passar para a frente da parede só quando ele próprio cruza o vão.

    Os cards têm profundidade única, mas o corpo é 3D e vazaria pelos tijolos antes da hora. Aqui a
    profundidade de cada vértice passa a medir a distância ao plano da parede. O deslocamento é apenas ao
    longo do eixo da câmera ortográfica: a imagem do ator não muda, só a ordem em relação aos cards.
    """
    # Vetor de mundo que aumenta 1 a cada tile em direção à câmera (grade +x = mundo +X; grade +y = mundo -Y)
    toward = mathutils.Vector((1.0, 0.0, 0.0) if plane["axis"] == "x" else (0.0, -1.0, 0.0)) * math.sqrt(2.0)
    row = toward * iso_math.TILE_DEPTH_STEP + cam_f
    shear = mathutils.Matrix([[(1.0 if i == j else 0.0) - cam_f[i] * row[j] for j in range(3)] for i in range(3)])
    rot = holder.rotation_euler.to_matrix()
    for child in holder.children:
        if child.type == "ARMATURE":
            child.matrix_parent_inverse = (rot.inverted() @ shear @ rot).to_4x4()
    bpy.context.view_layer.update()


def _place_mixamo_character(
    char_path: str,
    anim_path: str,
    cell: tuple,
    duration_frames: int,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
    name_prefix: str = "DioramaMixamoActor",
    role: str = "survivor",
    facing_deg: float = -20.0,
    cutscene_style: bool = False,
    skin_png_path: str = "",
    is_pz_native_mesh: bool = False,
    target_height: float = PZ_CHARACTER_TARGET_HEIGHT,
):
    """Importa personagem Mixamo/PZ em célula livre do diorama (escala proporcional e In Place)."""
    if not char_path or not os.path.isfile(char_path):
        return None
    res = mixamo_utils.import_animated_character(
        char_path=char_path,
        anim_path=anim_path or None,
        strip_root_motion=True,
        duration_frames=max(2, duration_frames),
        use_nla=True,
    )
    if not res or not res.get("objects"):
        return None
    imported = res["objects"]
    if cutscene_style:
        style_info = mixamo_utils.apply_pz_cutscene_style(
            imported,
            role=role,
            skin_png_path=skin_png_path or None,
            is_pz_native_mesh=bool(is_pz_native_mesh),
        )
        print(f"[render_diorama] Estilo PZ Cutscene aplicado em '{name_prefix}': {style_info}")

    gx, gy = float(cell[0]), float(cell[1])
    sx, sy = iso_math.cell_floor_center_screen(gx, gy)
    # Alinhamento estrito ao longo de -cam_f com folga segura acima do piso da mesma célula
    depth = iso_math.actor_depth(gx, gy)
    pos = cam_r * sx + cam_u * sy - cam_f * depth

    holder = bpy.data.objects.new(name_prefix, None)
    bpy.context.collection.objects.link(holder)
    holder.location = pos
    holder.rotation_euler = (0.0, 0.0, math.radians(float(facing_deg)))

    bpy.context.view_layer.update()
    imported_set = set(imported)
    min_x, max_x = float("inf"), float("-inf")
    min_y, max_y = float("inf"), float("-inf")
    min_z, max_z = float("inf"), float("-inf")
    for obj in imported:
        if obj.type == "MESH":
            for v in obj.bound_box:
                wv = obj.matrix_world @ mathutils.Vector(v)
                min_x, max_x = min(min_x, wv.x), max(max_x, wv.x)
                min_y, max_y = min(min_y, wv.y), max(max_y, wv.y)
                min_z, max_z = min(min_z, wv.z), max(max_z, wv.z)

    has_bounds = max_z > min_z and math.isfinite(min_z)
    span = max(0.01, (max_z - min_z) if has_bounds else 1.8)
    cx = (min_x + max_x) * 0.5 if has_bounds else 0.0
    cy = (min_y + max_y) * 0.5 if has_bounds else 0.0
    foot_z = min_z if has_bounds else 0.0

    # Normaliza raiz para que a sola dos pés fique exatamente em z=0 do holder
    root_objs = [obj for obj in imported if obj.parent is None or obj.parent not in imported_set]
    pivot_fix = bpy.data.objects.new(f"{name_prefix}_Pivot", None)
    bpy.context.collection.objects.link(pivot_fix)
    pivot_fix.parent = holder
    pivot_fix.location = (-cx, -cy, -foot_z)
    for obj in root_objs:
        obj.parent = pivot_fix

    scale = iso_math.clamp_character_height(target_height) / span
    holder.scale = (scale, scale, scale)

    # Aterramento real frame-a-frame usando malha deformada pelo Armature
    bpy.context.view_layer.update()
    meshes_only = [o for o in imported if o.type == "MESH"]
    for m_obj in meshes_only:
        if hasattr(m_obj, "visible_shadow"):
            m_obj.visible_shadow = False
    cycle_len = int(res.get("action_cycle_frames") or duration_frames)
    ground_stats = mixamo_utils.ground_character_to_floor(
        holder=holder,
        meshes=meshes_only,
        floor_z=float(pos.z),
        duration_frames=max(2, min(48, cycle_len)),
        render_mode="loop" if duration_frames > 2 else "still",
    )
    foot_now = _measure_foot_sole_world(meshes_only, holder.location)
    err_r = (pos - foot_now).dot(cam_r)
    err_u = (pos - foot_now).dot(cam_u)
    holder.location = holder.location + cam_r * err_r + cam_u * err_u
    bpy.context.view_layer.update()
    print(f"[render_diorama] Aterramento '{name_prefix}': {ground_stats}")
    return holder, res.get("action_cycle_frames"), meshes_only


def _apply_world(scene, bg_rgba, hdri_path: str):
    world = bpy.data.worlds.new("PZDioramaWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    if hdri_path and os.path.isfile(hdri_path) and bg:
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(hdri_path, check_existing=True)
        nt.links.new(env.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 0.35
    elif bg:
        bg.inputs[0].default_value = (bg_rgba[0] * 0.8, bg_rgba[1] * 0.95, bg_rgba[2] * 1.25, 1.0)
        bg.inputs[1].default_value = 0.55


def build_and_render(spec: dict, keep_shared: bool = False) -> None:
    """Monta e renderiza uma cena. `keep_shared` preserva imagens e materiais já compilados no lote."""
    _render_t0 = time.monotonic()
    if keep_shared:
        _reset_stage_for_next_spec()
    else:
        _SHARED_MATERIALS.clear()
        bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    width = int(spec.get("width") or 1080)
    height = int(spec.get("height") or 1920)
    # As medições de tela usam a proporção real do vídeo desde o início
    scene.render.resolution_x, scene.render.resolution_y = width, height
    render_mode = str(spec.get("render_mode") or "loop").strip().lower()
    if render_mode not in ("still", "loop", "process"):
        render_mode = "loop"
    fps = min(24, max(12, int(spec.get("fps") or 24)))
    raw_dur = int(spec.get("loop_frames") or spec.get("duration_frames") or 36)
    if render_mode == "still":
        duration_frames = 2
    elif render_mode == "process":
        duration_frames = max(12, min(240, raw_dur))
    else:
        duration_frames = max(12, min(48, raw_dur))
    no_loop_flag = bool(spec.get("no_loop") or render_mode == "process")
    output_mp4 = str(spec.get("output_mp4") or "")
    output_image = str(spec.get("output_image") or output_mp4)
    clean_cover_jpg = str(spec.get("clean_cover_jpg") or "")
    scene_info = spec.get("scene") or {}
    preset = spec.get("preset") or {}
    tiles = spec.get("diorama_tiles") or {}
    effects = spec.get("effects") or {}
    char_cell = tuple(spec.get("character_cell") or (2, 2))
    char_model_path = str(spec.get("character_model_path") or "")
    char_anim_path = str(spec.get("character_anim_path") or "")
    characters_list = spec.get("characters") or []
    cutscene_style = bool(
        spec.get("cutscene_style") or str(spec.get("scene_mode") or "").strip().lower() == "pz_cutscene"
    )
    hdri_path = str(spec.get("hdri_path") or "")

    palette = preset.get("palette") or {}
    bg_rgba = _hex_to_rgba(palette.get("bg") or "#091019", (0.012, 0.02, 0.032, 1.0))
    moodles = [str(m).lower() for m in (scene_info.get("moodles") or [])]
    scene_mood = str(spec.get("scene_mood") or scene_info.get("scene_mood") or "").strip().lower()
    environment = str(spec.get("environment") or scene_info.get("environment") or "auto").strip().lower()
    lighting_preset = str(spec.get("lighting") or "").strip().lower()
    time_of_day = str(spec.get("time_of_day") or "").strip().lower()
    is_danger = (
        scene_mood in ("urgent", "tense")
        or any(k in " ".join(moodles) for k in ("panic", "exhaust", "bleed"))
        or scene_info.get("visual_type") == "alert"
    )
    print(f"[render_diorama] Atmosfera: mood='{scene_mood or 'auto'}' env='{environment}' lighting='{lighting_preset or 'auto'}' tod='{time_of_day or 'auto'}' cutscene={cutscene_style}")

    _apply_world(scene, bg_rgba, hdri_path)

    # Câmera ortográfica no ângulo isométrico clássico do Project Zomboid (60°, 0°, 45°)
    cam_rot = mathutils.Euler((math.radians(60.0), 0.0, math.radians(45.0)), "XYZ")
    cam_mat = cam_rot.to_matrix()
    cam_r = cam_mat @ mathutils.Vector((1.0, 0.0, 0.0))
    cam_u = cam_mat @ mathutils.Vector((0.0, 1.0, 0.0))
    cam_f = cam_mat @ mathutils.Vector((0.0, 0.0, -1.0))

    char_target_height = iso_math.clamp_character_height(
        float(spec.get("character_target_height") or PZ_CHARACTER_TARGET_HEIGHT)
    )
    is_region_mode = bool(spec.get("render_window"))

    focus_cell = spec.get("camera_focus_cell")
    cam_zoom_mult = float(spec.get("camera_zoom_mult") or 1.0)
    if isinstance(focus_cell, (list, tuple)) and len(focus_cell) == 2:
        fgx, fgy = float(focus_cell[0]), float(focus_cell[1])
        if is_region_mode:
            # Em modo região de chunks, foca exatamente o centro do losango do piso (sem amortecimento)
            fsu, fsv = iso_math.cell_floor_center_screen(fgx, fgy)
            focus_point = cam_r * fsu + cam_u * fsv
        else:
            fsx, fsy = iso_math.tile_screen_xy(fgx, fgy)
            # Suaviza o desvio para manter o contexto do cômodo visível
            focus_point = cam_r * (fsx * 0.45) + cam_u * (fsy * 0.45 - 0.60)
    else:
        focus_point = cam_r * 0.0 + cam_u * (-1.02 if cutscene_style else -1.1)

    diorama_placements = spec.get("diorama_placements") or []
    max_depth = 20.0
    if is_region_mode:
        depths = [
            iso_math.tile_depth(
                float(p.get("gx", 0)),
                float(p.get("gy", 0)),
                layer=float(p.get("layer", 0.0)),
                sub_order=float(p.get("sub_order", 0.0)),
                depth_bias=float(p.get("depth_bias", 0.0)),
            )
            for p in diorama_placements
        ]
        for ch in characters_list:
            if isinstance(ch, dict):
                cc = ch.get("cell") or (2, 2)
                depths.append(iso_math.actor_depth(float(cc[0]), float(cc[1])))
        max_depth = max(depths) if depths else 20.0
        cam_dist = max_depth + 30.0
        clip_end_val = max_depth + 200.0
    else:
        cam_dist = 20.0
        clip_end_val = 120.0

    bpy.ops.object.camera_add(location=focus_point - cam_f * cam_dist)
    cam = bpy.context.active_object
    cam.name = "PZIsoCam"
    cam.rotation_euler = cam_rot
    cam.data.type = "ORTHO"
    cam.data.clip_start = 0.1
    cam.data.clip_end = clip_end_val
    scene.camera = cam

    base_ortho = iso_math.ortho_scale_for(width, height, zoom_mult=cam_zoom_mult, cutscene=cutscene_style)
    cam.data.ortho_scale = base_ortho

    mat_cache = _SHARED_MATERIALS
    win_swap = spec.get("window_state_swap") if isinstance(spec.get("window_state_swap"), dict) else None
    power_out_flag = bool(spec.get("power_out") or lighting_preset == "flashlight_dark")
    fire_active_flag = bool(
        effects.get("fire")
        and str(effects.get("hazard_state") or "none").strip().lower() in ("fire_small", "fire_spreading")
    )
    fire_xy_spec = (float(effects.get("focal_gx", 0)), float(effects.get("focal_gy", 0))) if fire_active_flag else None
    fire_zone_spec = str(effects.get("fire_light_zone") or ("interior_active" if spec.get("is_interior", True) or effects.get("fire_anchor_type") == "window_interior" else "exterior"))
    fire_int_spec = float(effects.get("fire_intensity") or 1.0)
    eff_tod = time_of_day or ("night" if lighting_preset in ("night_street", "flashlight_dark") else "night")

    if diorama_placements:
        # Se houver troca dinâmica de janela fechada -> aberta, isola o card alvo fora do batch
        is_wet_scene = bool(effects.get("rain", False))
        swap_pl = None
        if win_swap and win_swap.get("open_path") and os.path.isfile(str(win_swap["open_path"])):
            sw_gx, sw_gy = int(win_swap.get("gx", 0)), int(win_swap.get("gy", 0))
            sw_closed = str(win_swap.get("closed_sprite") or "")
            filtered_pls = []
            for pl in diorama_placements:
                if (
                    swap_pl is None
                    and int(pl.get("gx", -999)) == sw_gx
                    and int(pl.get("gy", -999)) == sw_gy
                    and str(pl.get("sprite") or "") == sw_closed
                ):
                    swap_pl = pl
                    continue
                filtered_pls.append(pl)
        else:
            filtered_pls = diorama_placements

        # Layout espacial validado pelo motor offline (`diorama_layout.py`) em batch Unlit PZ
        _place_tile_cards_batched(
            filtered_pls,
            cam_r=cam_r,
            cam_u=cam_u,
            cam_f=cam_f,
            mat_cache=mat_cache,
            is_wet=is_wet_scene,
            time_of_day=eff_tod,
            power_out=power_out_flag,
            fire_xy=fire_xy_spec,
            fire_zone=fire_zone_spec,
            fire_intensity=fire_int_spec,
        )
        if swap_pl is not None and win_swap is not None:
            sw_open_f = max(1, min(duration_frames, int(win_swap.get("open_frame") or 10)))
            sw_rgb = _compute_tile_light_rgb(
                str(swap_pl.get("light_zone") or "interior_active"),
                time_of_day=eff_tod,
                power_out=power_out_flag,
                gx=float(swap_pl.get("gx", 0)),
                gy=float(swap_pl.get("gy", 0)),
                fire_xy=fire_xy_spec,
                fire_zone=fire_zone_spec,
                fire_intensity=fire_int_spec,
            )
            closed_obj = _place_tile_card(
                "WindowSwap_Closed",
                str(swap_pl.get("path") or ""),
                float(swap_pl.get("gx", 0)),
                float(swap_pl.get("gy", 0)),
                layer=float(swap_pl.get("layer", 2.3)),
                sub_order=float(swap_pl.get("sub_order", 0.0)),
                cam_rot_euler=cam_rot,
                cam_r=cam_r,
                cam_u=cam_u,
                cam_f=cam_f,
                mat_cache=mat_cache,
                depth_bias=float(swap_pl.get("depth_bias", 0.0)),
                kind=str(swap_pl.get("kind") or "window_overlay"),
                is_wet=is_wet_scene,
                light_rgb=sw_rgb,
            )
            open_obj = _place_tile_card(
                "WindowSwap_Open",
                str(win_swap["open_path"]),
                float(swap_pl.get("gx", 0)),
                float(swap_pl.get("gy", 0)),
                layer=float(swap_pl.get("layer", 2.3)),
                sub_order=float(swap_pl.get("sub_order", 0.0)),
                cam_rot_euler=cam_rot,
                cam_r=cam_r,
                cam_u=cam_u,
                cam_f=cam_f,
                mat_cache=mat_cache,
                depth_bias=float(swap_pl.get("depth_bias", 0.0)),
                kind=str(swap_pl.get("kind") or "window_overlay"),
                is_wet=is_wet_scene,
                light_rgb=sw_rgb,
            )
            if render_mode == "still":
                if closed_obj is not None:
                    closed_obj.hide_render = True
            else:
                if closed_obj is not None:
                    _set_obj_hide_render_keyframes(closed_obj, max(2, duration_frames), lambda f, of=sw_open_f: f < of, constant=True)
                if open_obj is not None:
                    _set_obj_hide_render_keyframes(open_obj, max(2, duration_frames), lambda f, of=sw_open_f: f >= of, constant=True)
    else:
        floor_interior = str(tiles.get("floor_interior") or "")
        floor_street = str(tiles.get("floor_street") or floor_interior)
        wall_w = str(tiles.get("wall_w") or "")
        wall_n = str(tiles.get("wall_n") or "")
        wall_corner = str(tiles.get("wall_corner") or wall_n or wall_w)
        furniture_list = [str(p) for p in (tiles.get("furniture") or []) if p]
        appliances_list = [str(p) for p in (tiles.get("appliances") or []) if p]
        vegetation_list = [str(p) for p in (tiles.get("vegetation") or []) if p]
        street_list = [str(p) for p in (tiles.get("street") or []) if p]

        for gx in range(6):
            for gy in range(6):
                is_inside = gx <= 3 and gy <= 3
                tex_path = floor_interior if is_inside else floor_street
                _place_tile_card(f"Floor_{gx}_{gy}", tex_path, gx, gy, layer=0, sub_order=0, cam_rot_euler=cam_rot, cam_r=cam_r, cam_u=cam_u, cam_f=cam_f, mat_cache=mat_cache)

        _place_tile_card("Wall_Corner_0_0", wall_corner, 0, 0, layer=2, sub_order=0, cam_rot_euler=cam_rot, cam_r=cam_r, cam_u=cam_u, cam_f=cam_f, mat_cache=mat_cache)
        for gx in range(1, 4):
            _place_tile_card(f"Wall_N_{gx}_0", wall_n, gx, 0, layer=2, sub_order=1, cam_rot_euler=cam_rot, cam_r=cam_r, cam_u=cam_u, cam_f=cam_f, mat_cache=mat_cache)
        for gy in range(1, 4):
            _place_tile_card(f"Wall_W_0_{gy}", wall_w, 0, gy, layer=2, sub_order=2, cam_rot_euler=cam_rot, cam_r=cam_r, cam_u=cam_u, cam_f=cam_f, mat_cache=mat_cache)

        prop_placements = []
        if appliances_list:
            prop_placements.append(("Appliance_0", appliances_list[0], 1, 0, 1))
        if furniture_list:
            prop_placements.append(("Furniture_0", furniture_list[0], 2, 0, 2))
        if vegetation_list:
            prop_placements.append(("Veg_0", vegetation_list[0], 4, 1, 1))
        if len(vegetation_list) > 1:
            prop_placements.append(("Veg_1", vegetation_list[1], 1, 4, 2))
        if street_list:
            prop_placements.append(("Street_0", street_list[0], 5, 3, 1))

        for pname, ppath, gx, gy, sub in prop_placements:
            _place_tile_card(pname, ppath, gx, gy, layer=3, sub_order=sub, cam_rot_euler=cam_rot, cam_r=cam_r, cam_u=cam_u, cam_f=cam_f, mat_cache=mat_cache)

    # Iluminação SOMENTE para os atores 3D Bip01 (tile cards são Unlit — zero arcos/faixas de sombra!)
    actor_is_indoor = bool(spec.get("is_interior", True))
    bpy.ops.object.light_add(type="SUN", location=(6, -6, 10))
    sun = bpy.context.active_object
    if hasattr(sun.data, "use_shadow"):
        sun.data.use_shadow = False
    if actor_is_indoor and not power_out_flag:
        sun.data.energy = 1.65
        sun.data.color = (1.0, 0.96, 0.90)
    elif eff_tod == "day":
        sun.data.energy = 1.85
        sun.data.color = (1.0, 0.96, 0.88)
    elif eff_tod == "dusk":
        sun.data.energy = 1.15
        sun.data.color = (0.94, 0.80, 0.66)
    else:
        sun.data.energy = 0.85
        sun.data.color = (0.68, 0.78, 0.98)
    sun.rotation_euler = (math.radians(52), math.radians(8), math.radians(38))

    rim_pos = focus_point + cam_r * 1.4 + cam_u * 0.9 - cam_f * 4.8
    bpy.ops.object.light_add(type="AREA", location=rim_pos)
    rim = bpy.context.active_object
    if hasattr(rim.data, "use_shadow"):
        rim.data.use_shadow = False
    rim.data.energy = 42.0 if fire_active_flag else 32.0
    rim.data.size = 4.5
    rim.data.color = (1.0, 0.60, 0.32) if fire_active_flag else (0.72, 0.84, 1.0)

    # Personagens primeiro para alinhar frame_end ao ciclo real da Action do Mixamo
    primary_cycle = None
    placed_actors = []
    if characters_list:
        for c_idx, ch in enumerate(characters_list):
            if not isinstance(ch, dict):
                continue
            c_role = "zombie" if str(ch.get("role") or "").strip().lower() == "zombie" else "survivor"
            c_cell = tuple(ch.get("cell") or (2, 2))
            c_facing = float(ch.get("facing_deg") if ch.get("facing_deg") is not None else -125.0)
            c_skin = str(ch.get("skin_png_path") or "")
            placed = None
            actor_name = f"Diorama_{c_role}_{c_idx}"

            # Prioridade inteligente: rig nativo Bip01 com animação oficial do PZ (fallback automático p/ Mixamo)
            rig_backend = str(ch.get("rig_backend") or "").strip().lower()
            native_anim_path = str(ch.get("native_anim_path") or "")
            if rig_backend == "pz_bip01" and native_anim_path and os.path.isfile(native_anim_path):
                try:
                    rim_col = (1.0, 0.52, 0.34, 1.0) if (is_danger and c_role == "survivor") else (0.45, 0.70, 1.0, 1.0)
                    placed = _place_pz_native_character(
                        gender=str(ch.get("gender") or "male"),
                        native_anim_path=native_anim_path,
                        cell=c_cell,
                        duration_frames=duration_frames,
                        fps=fps,
                        cam_r=cam_r,
                        cam_u=cam_u,
                        cam_f=cam_f,
                        name_prefix=actor_name,
                        role=c_role,
                        facing_deg=c_facing,
                        skin_png_path=c_skin,
                        skinned_clothes=ch.get("skinned_clothes") or [],
                        gear=ch.get("gear") if isinstance(ch.get("gear"), dict) else None,
                        rim_color=rim_col,
                        frame_offset=int(ch.get("frame_offset") or 0),
                        beats=ch.get("beats") if isinstance(ch.get("beats"), list) else None,
                        target_height=char_target_height,
                        path_waypoints=ch.get("path_waypoints") if isinstance(ch.get("path_waypoints"), list) else None,
                    )
                except Exception as bip_exc:
                    print(f"[render_diorama] Fallback Mixamo (rig Bip01 falhou em '{c_role}_{c_idx}'): {bip_exc}")
                    placed = None

            if placed is None:
                m_path = str(ch.get("model_path") or "")
                if not m_path or not os.path.isfile(m_path):
                    continue
                c_anim = str(ch.get("anim_path") or "")
                c_native = bool(ch.get("is_pz_native_mesh", False))
                placed = _place_mixamo_character(
                    m_path,
                    c_anim,
                    c_cell,
                    duration_frames,
                    cam_r,
                    cam_u,
                    cam_f,
                    name_prefix=actor_name,
                    role=c_role,
                    facing_deg=c_facing,
                    cutscene_style=cutscene_style,
                    skin_png_path=c_skin,
                    is_pz_native_mesh=c_native,
                    target_height=char_target_height,
                )
            if placed:
                anim_meta_p = placed[3] if len(placed) >= 4 and isinstance(placed[3], dict) else {}
                placed_actors.append((actor_name, placed[0], placed[2], c_cell, ch, anim_meta_p))
                if primary_cycle is None and placed[1]:
                    primary_cycle = int(placed[1])
    elif char_model_path and os.path.isfile(char_model_path):
        placed = _place_mixamo_character(
            char_model_path,
            char_anim_path,
            char_cell,
            duration_frames,
            cam_r,
            cam_u,
            cam_f,
            cutscene_style=cutscene_style,
            facing_deg=-125.0,
            target_height=char_target_height,
        )
        if placed:
            placed_actors.append(("DioramaMixamoActor", placed[0], placed[2], char_cell, {"role": "survivor", "facing_deg": -125.0}, {}))
            if placed[1]:
                primary_cycle = int(placed[1])

    if render_mode == "loop" and primary_cycle is not None:
        duration_frames = max(24, min(48, primary_cycle))

    # Câmera Follow com inércia: lê o trajeto do protagonista e nunca altera a posição de nenhum ator
    cam.data.ortho_scale = base_ortho
    safe_v_shift = cam_u * (-0.18 if height > width else 0.0)
    cam_base_loc = focus_point + safe_v_shift - cam_f * cam_dist
    cam.location = cam_base_loc
    lead_wps = (
        characters_list[0].get("path_waypoints")
        if (is_region_mode and render_mode == "process" and characters_list and isinstance(characters_list[0], dict))
        else None
    )
    cam_follow_active = bool(spec.get("camera_follow_enabled", isinstance(lead_wps, list) and len(lead_wps) >= 2))
    cam_track = []
    if cam_follow_active and isinstance(lead_wps, list) and len(lead_wps) >= 2:
        cam_track = iso_math.camera_follow_track(lead_wps, duration_frames, fps, base_ortho, width, height)
        for tr in cam_track:
            cam.location = cam_r * tr["u"] + cam_u * tr["v"] + safe_v_shift - cam_f * cam_dist
            cam.keyframe_insert(data_path="location", frame=tr["frame"])
        if cam.animation_data and cam.animation_data.action:
            for fc in mixamo_utils.iter_action_fcurves(cam.animation_data.action):
                if getattr(fc, "data_path", "") == "location":
                    for kp in getattr(fc, "keyframe_points", ()):
                        kp.interpolation = "LINEAR"
        scene.frame_set(1)

    # Props 3D externos (.glb TRELLIS.2) posicionados no piso do cenário
    for cp in (spec.get("custom_scene_props") or []):
        if not isinstance(cp, dict):
            continue
        glb_p = str(cp.get("glb_path") or "")
        if not glb_p or not os.path.isfile(glb_p):
            continue
        cp_obj = pz_native_rig.import_and_pzify_custom_glb(
            glb_p,
            target_size=float(cp.get("target_size") or 0.65),
            max_tris=8000,
            center_bottom=True,
            name_prefix=str(cp.get("name") or "CustomFloorGLB"),
        )
        if cp_obj is not None:
            cgx, cgy = float(cp.get("gx", 1)), float(cp.get("gy", 1))
            csx, csy = iso_math.cell_floor_center_screen(cgx, cgy)
            cdepth = iso_math.actor_depth(cgx, cgy)
            cp_obj.location = cam_r * csx + cam_u * csy - cam_f * cdepth
            cp_obj.rotation_euler = (0.0, 0.0, math.radians(float(cp.get("facing_deg", -125.0))))

    dominant_light_pos = sun.location.copy()
    fx_stage = _FxStage(cam_rot, cam_r, cam_u, cam_f, duration_frames, render_mode)
    fx_list = scene_fx.collect_scene_fx(spec, duration_frames)
    fire_light_pos = _build_scene_fx(fx_list, fx_stage)
    if fire_light_pos is not None:
        dominant_light_pos = fire_light_pos

    # Sombra radial suave fiel ao Project Zomboid sob os pés
    anchor_report = []
    bpy.context.view_layer.update()
    for actor_entry in placed_actors:
        actor_name, actor_holder, actor_meshes, actor_cell, actor_ch_spec, actor_anim_meta = actor_entry
        _create_grounded_character_shadow(
            actor_name,
            actor_holder,
            actor_meshes,
            cam_rot,
            cam_r,
            cam_u,
            cam_f,
            dominant_light_pos=dominant_light_pos,
            follow_holder=(render_mode == "process" or bool(lead_wps) or bool(actor_ch_spec.get("path_waypoints"))),
            duration_frames=duration_frames,
            anchor_mode=str(actor_anim_meta.get("anchor_mode") or "feet"),
        )
        # Autoverificação projetada dos pés contra o centro do losango do piso
        agx, agy = float(actor_cell[0]), float(actor_cell[1])
        asx, asy = iso_math.cell_floor_center_screen(agx, agy)
        adepth = iso_math.actor_depth(agx, agy)
        target_world = cam_r * asx + cam_u * asy - cam_f * adepth
        a_beats = actor_ch_spec.get("beats") or []
        foot_world = None
        if actor_anim_meta.get("anchor_mode") == "pelvis":
            foot_world = _pelvis_ground_point(actor_holder, float(actor_anim_meta.get("anchor_floor_rel_z") or 0.0))
        if foot_world is None:
            foot_world = _measure_foot_sole_world(actor_meshes, actor_holder.location, frame=1)
        proj_foot = world_to_camera_view(scene, cam, foot_world)
        proj_target = world_to_camera_view(scene, cam, target_world)
        dx_px = (proj_foot.x - proj_target.x) * float(width)
        dy_px = (proj_foot.y - proj_target.y) * float(height)
        erro_px = round(math.hypot(dx_px, dy_px), 2)
        print(f"[render_diorama] Ancoragem pés '{actor_name}' célula=({agx:.0f},{agy:.0f}) erro={erro_px:.1f}px")

        # Amostragem temporal (start, mid, end) usando altura RELATIVA ao piso (`fw.z - holder.location.z`)
        strip_reps = list(actor_anim_meta.get("strip_repeats") or [])
        one_shot_repeated = False
        for bi, b in enumerate(a_beats):
            if isinstance(b, dict) and b.get("one_shot") and bi < len(strip_reps) and float(strip_reps[bi]) > 1.05:
                one_shot_repeated = True
                break
        sample_frames = sorted({1, max(1, duration_frames // 2), max(1, duration_frames)})
        actor_timeline = []
        min_rel_fz = float("inf")
        max_rel_fz = float("-inf")
        max_off_x = 0.0
        ground_err_px = 0.0
        a_wps = actor_ch_spec.get("path_waypoints") or []
        px_per_unit = max(width, height) / float(base_ortho)
        holder_ref = None
        for sf in sample_frames:
            fw = _measure_foot_sole_world(actor_meshes, actor_holder.location, frame=int(sf))
            rel_fz = float(fw.z - actor_holder.location.z)
            fsu_s = fw.dot(cam_r)
            fsv_s = fw.dot(cam_u)
            cgx_s, cgy_s = iso_math.floor_screen_to_grid(fsu_s, fsv_s)
            min_rel_fz = min(min_rel_fz, rel_fz)
            max_rel_fz = max(max_rel_fz, rel_fz)
            if len(a_wps) >= 2:
                # Deslocamento medido no mundo vs. deslocamento esperado na grade do chão (sem câmera)
                wgx, wgy = iso_math.interp_waypoint_cell(a_wps, float(sf))
                esx, esy = iso_math.cell_floor_center_screen(wgx, wgy)
                resid = (actor_holder.location.dot(cam_r) - esx, actor_holder.location.dot(cam_u) - esy)
                if holder_ref is None:
                    holder_ref = resid
                ground_err_px = max(
                    ground_err_px,
                    math.hypot(resid[0] - holder_ref[0], resid[1] - holder_ref[1]) * px_per_unit,
                )
            proj_s = world_to_camera_view(scene, cam, actor_holder.location)
            if str(actor_ch_spec.get("role") or "survivor") != "zombie":
                max_off_x = max(max_off_x, abs(float(proj_s.x) - 0.5))
            actor_timeline.append(
                {
                    "frame": int(sf),
                    "cell_est": [round(cgx_s, 3), round(cgy_s, 3)],
                    "foot_z": round(rel_fz, 4),
                    "screen_x": round(float(proj_s.x), 3),
                }
            )
        scene.frame_set(1)
        bpy.context.view_layer.update()
        if cam_track and actor_entry is placed_actors[0]:
            max_off_x = max(max_off_x, max(abs(tr["offset_x"]) for tr in cam_track))

        anchor_report.append(
            {
                "nome": actor_name,
                "role": str(actor_ch_spec.get("role") or "survivor"),
                "celula": [agx, agy],
                "erro_px": erro_px,
                "facing_deg_at_start": round(float(actor_ch_spec.get("facing_deg") or 0.0), 2),
                "strip_repeats": strip_reps,
                "one_shot_repeated": one_shot_repeated,
                "min_foot_z": round(min_rel_fz, 4) if math.isfinite(min_rel_fz) else None,
                "max_foot_z": round(max_rel_fz, 4) if math.isfinite(max_rel_fz) else None,
                "max_screen_offset_x": round(max_off_x, 3),
                "world_ground_err_px": round(ground_err_px, 3),
                "character_scale": actor_anim_meta.get("character_scale"),
                "active_actions": [str(b.get("action") or "") for b in a_beats if isinstance(b, dict)],
                "timeline": actor_timeline,
            }
        )

    # Distância mínima protagonista <-> zumbi ao longo da timeline (passo 4 frames)
    min_actor_zombie_dist = None
    surv_entries = [a for a in placed_actors if str(a[4].get("role") or "survivor") != "zombie"]
    zom_entries = [a for a in placed_actors if str(a[4].get("role") or "survivor") == "zombie"]
    if surv_entries and zom_entries:
        sholder = surv_entries[0][1]
        best_d = float("inf")
        check_fs = sorted(set(list(range(1, max(2, duration_frames) + 1, 4)) + [max(1, duration_frames)]))
        for cf in check_fs:
            scene.frame_set(cf)
            bpy.context.view_layer.update()
            sgx, sgy = iso_math.floor_screen_to_grid(sholder.location.dot(cam_r), sholder.location.dot(cam_u))
            for z_ent in zom_entries:
                zholder = z_ent[1]
                zgx, zgy = iso_math.floor_screen_to_grid(zholder.location.dot(cam_r), zholder.location.dot(cam_u))
                d_val = math.hypot(sgx - zgx, sgy - zgy)
                if d_val < best_d:
                    best_d = d_val
        scene.frame_set(1)
        bpy.context.view_layer.update()
        if math.isfinite(best_d):
            min_actor_zombie_dist = round(best_d, 3)

    for _n, a_holder, _m, _c, a_spec, _a in placed_actors:
        if isinstance(a_spec.get("wall_plane"), dict):
            _sort_actor_by_wall_plane(a_holder, a_spec["wall_plane"], cam_f)

    if cutscene_style:
        cut_rim_pos = focus_point + cam_r * -1.6 + cam_u * 1.45 - cam_f * 4.0
        bpy.ops.object.light_add(type="AREA", location=cut_rim_pos)
        cut_rim = bpy.context.active_object
        cut_rim.name = "CutsceneRimLight"
        if hasattr(cut_rim.data, "use_shadow"):
            cut_rim.data.use_shadow = False
        cut_rim.data.energy = 38.0 if fire_active_flag else 28.0
        cut_rim.data.size = 3.5
        cut_rim.data.color = (1.0, 0.58, 0.34) if fire_active_flag else (0.72, 0.86, 1.0)

    target_out = output_image if render_mode == "still" else output_mp4
    _configure_render_engine(
        scene, width, height, fps, duration_frames, target_out,
        render_mode=render_mode, render_scale_720p=bool(spec.get("render_scale_720p")),
    )
    os.makedirs(os.path.dirname(target_out), exist_ok=True)
    if render_mode == "still":
        scene.frame_set(1)
        bpy.ops.render.render(write_still=True)
    else:
        bpy.ops.render.render(animation=True)
        loop_meta_path = f"{target_out}.loop_meta.json"
        try:
            with open(loop_meta_path, "w", encoding="utf-8") as lfh:
                json.dump(
                    {
                        "rendered_frames": int(duration_frames),
                        "fps": int(fps),
                        "no_loop": bool(no_loop_flag),
                        "loop_frames_30fps": max(24, int(round(duration_frames * 30.0 / max(1, fps)))) if no_loop_flag else max(24, min(90, int(round(duration_frames * 30.0 / max(1, fps))))),
                    },
                    lfh,
                )
        except OSError:
            pass

    door_h_px = float(spec.get("door_height_px") or iso_math.DEFAULT_DOOR_HEIGHT_PX)
    door_h_ratio = round(
        float(iso_math.door_ratio(char_target_height, iso_math.door_screen_height_from_meta(door_h_px))),
        4,
    )
    anchor_meta_path = f"{target_out}.anchor_meta.json"
    try:
        with open(anchor_meta_path, "w", encoding="utf-8") as afh:
            json.dump(
                {
                    "atores": anchor_report,
                    "character_target_height": round(float(char_target_height), 4),
                    "door_height_px": round(door_h_px, 2),
                    "door_height_ratio": door_h_ratio,
                    "render_time_sec": round(time.monotonic() - _render_t0, 2),
                    "is_region_mode": bool(is_region_mode),
                    "clip_duration_sec": round(duration_frames / float(max(1, fps)), 3),
                    "no_loop": bool(no_loop_flag),
                    "min_actor_zombie_dist_tiles": min_actor_zombie_dist,
                    "hazard_world_cell": spec.get("hazard_world_cell"),
                    "camera_follow_enabled": bool(cam_follow_active),
                    "zombie_behavior": str(spec.get("zombie_behavior") or "ambient"),
                    "render_resolution": [int(scene.render.resolution_x), int(scene.render.resolution_y)],
                    "scene_fx": [fx["type"] for fx in fx_list],
                },
                afh,
                ensure_ascii=False,
                indent=2,
            )
    except OSError:
        pass

    if clean_cover_jpg:
        os.makedirs(os.path.dirname(clean_cover_jpg), exist_ok=True)
        mid_frame = 1 if render_mode == "still" else max(1, duration_frames // 2)
        scene.frame_set(mid_frame)
        if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
            try:
                scene.eevee.taa_render_samples = STILL_TAA_SAMPLES
            except Exception:
                pass
        if hasattr(scene.render.image_settings, "media_type"):
            scene.render.image_settings.media_type = "IMAGE"
        scene.render.image_settings.file_format = "JPEG"
        scene.render.image_settings.quality = 92
        # Capa sempre em resolução cheia, mesmo quando o clipe foi renderizado em 720p
        scene.render.resolution_x, scene.render.resolution_y = width, height
        scene.render.filepath = clean_cover_jpg
        bpy.ops.render.render(write_still=True)


def _reset_stage_for_next_spec() -> None:
    """Remove só o que pertence à cena anterior; imagens e materiais compartilhados continuam na memória."""
    scene = bpy.context.scene
    scene.frame_set(1)
    scene.camera = None
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    if scene.world is not None:
        scene.world = None
    shared = {m.name for m in _SHARED_MATERIALS.values()}
    for mat in list(bpy.data.materials):
        if mat.name not in shared:
            bpy.data.materials.remove(mat)
    for coll in (
        bpy.data.actions,
        bpy.data.meshes,
        bpy.data.armatures,
        bpy.data.lights,
        bpy.data.cameras,
        bpy.data.curves,
        bpy.data.worlds,
        bpy.data.libraries,
    ):
        for block in list(coll):
            coll.remove(block)
    # Imagens repetidas (rigs reanexados) sairiam do controle; as lidas de arquivo ficam uma vez só
    seen = set()
    for img in list(bpy.data.images):
        path = bpy.path.abspath(img.filepath) if img.filepath else ""
        if img.users == 0 and (not path or path in seen):
            bpy.data.images.remove(img)
        elif path:
            seen.add(path)


def _load_json(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_json(path: str, data: dict) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def run_batch(manifest_path: str) -> int:
    """Renderiza todas as cenas do manifesto nesta instância; a falha de uma não interrompe as outras."""
    manifest = _load_json(manifest_path)
    entries = [str(e.get("spec_path") if isinstance(e, dict) else e) for e in (manifest.get("specs") or [])]
    report_path = str(manifest.get("report_path") or f"{manifest_path}.report.json")
    batch_t0 = time.monotonic()
    report = {"total": len(entries), "scenes": [], "script_version": SCRIPT_VERSION}
    for i, spec_path in enumerate(entries):
        t0 = time.monotonic()
        row = {"spec_path": spec_path, "ok": False, "error": ""}
        try:
            build_and_render(_load_json(spec_path), keep_shared=(i > 0))
            row["ok"] = True
        except Exception as exc:  # isola a cena: o chamador decide se tenta de novo sozinha
            row["error"] = f"{type(exc).__name__}: {exc}"
            traceback.print_exc()
        row["render_time_sec"] = round(time.monotonic() - t0, 2)
        row["shared_materials"] = len(_SHARED_MATERIALS)
        report["scenes"].append(row)
        report["total_time_sec"] = round(time.monotonic() - batch_t0, 2)
        _write_json(report_path, report)
        print(f"[render_diorama] LOTE {i + 1}/{len(entries)} {'OK' if row['ok'] else 'FALHA'} {row['render_time_sec']}s", flush=True)
    return 0 if all(s["ok"] for s in report["scenes"]) else 3


if __name__ == "__main__":
    cli = _parse_cli()
    if cli["mode"] == "batch":
        batch_code = run_batch(cli["path"])
        if batch_code:
            sys.exit(batch_code)
    else:
        build_and_render(_load_json(cli["path"]))
