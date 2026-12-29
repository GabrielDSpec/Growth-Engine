"""Exportador headless `.GLB` multi-animação do Criador de Personagens PZ (Blender 5.3.1).

Uso:
  blender --background --factory-startup --python blender_studio/export_character_glb.py -- <spec.json>

Gera um único arquivo `.glb` contendo:
- Rig nativo `Bip01` do Project Zomboid + malha base + acessórios (`hair`, `beard`, `hat`,
  `backpack`, `hand_item`).
- Materiais nomeados de forma determinística para atualização ao vivo no Three.js:
  * `pz_body_mat` (troca de roupa/pele/sangue/sujeira em ~0,1s sem re-exportar `.glb`);
  * `pz_hair_mat` (textura branca pura para tintura em 0 ms no Three.js);
  * `pz_beard_mat` (textura branca pura para tintura em 0 ms no Three.js).
- Múltiplas animações reais de `media/anims_X/` travadas `In Place` e empurradas para
  NLA Tracks nomeadas em PT-BR (compatível com Slotted Actions do Blender 5.3).
"""

import json
import os
import sys

import bpy  # type: ignore

_STUDIO_DIR = os.path.dirname(os.path.abspath(__file__))
if _STUDIO_DIR not in sys.path:
    sys.path.insert(0, _STUDIO_DIR)
import mixamo_utils  # noqa: E402
import pz_native_rig  # noqa: E402


def _parse_spec_path() -> str:
    if "--" not in sys.argv:
        raise RuntimeError("Passe o caminho do JSON de spec após '--'.")
    idx = sys.argv.index("--")
    if idx + 1 >= len(sys.argv):
        raise RuntimeError("Caminho do spec.json ausente após '--'.")
    return sys.argv[idx + 1]


def _make_clean_gltf_material(
    name: str,
    texture_png_path: str = "",
    base_color=(0.82, 0.82, 0.82, 1.0),
    roughness: float = 0.82,
    specular: float = 0.15,
    use_alpha: bool = False,
):
    """Cria Principled BSDF enxuto compatível com glTF 2.0 + Three.js NearestFilter."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        bpy.data.materials.remove(existing, do_unlink=True)
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF") or nt.nodes.new("ShaderNodeBsdfPrincipled")
    if "Roughness" in bsdf.inputs:
        bsdf.inputs["Roughness"].default_value = float(roughness)
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = float(specular)
    if "Metallic" in bsdf.inputs:
        bsdf.inputs["Metallic"].default_value = 0.0

    has_tex = bool(texture_png_path and os.path.isfile(texture_png_path))
    if has_tex:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(texture_png_path, check_existing=True)
        tex.interpolation = "Closest"
        tex.extension = "CLIP"
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if use_alpha and "Alpha" in bsdf.inputs and "Alpha" in tex.outputs:
            nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
            if hasattr(mat, "surface_render_method"):
                try:
                    mat.surface_render_method = "DITHERED"
                except Exception:
                    pass
    else:
        bsdf.inputs["Base Color"].default_value = tuple(base_color)
    return mat


def _assign_single_material(obj, mat) -> None:
    if obj is None or obj.type != "MESH" or mat is None:
        return
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def _attach_gear_for_gltf(arm_obj, gear: dict) -> list:
    """Acopla `hair`, `beard`, `hat`, `backpack` e `hand_item` com materiais previsíveis glTF."""
    attached = []
    if not isinstance(gear, dict):
        return attached

    for slot in ("hair", "beard", "hat", "backpack", "hand_item"):
        entry = gear.get(slot)
        if not isinstance(entry, dict):
            continue
        m_path = str(entry.get("model_path") or "").strip()
        if not m_path or not os.path.isfile(m_path):
            continue
        tex_path = str(entry.get("texture_path") or "").strip()
        is_skinned = bool(entry.get("is_skinned", False))
        bone_slot = str(
            entry.get("bone_slot")
            or ("right_hand" if slot == "hand_item" else "backpack" if slot == "backpack" else "head")
        )

        obj = None
        if is_skinned:
            obj = pz_native_rig.attach_pz_skinned_clothing(
                arm_obj,
                m_path,
                texture_png_path=None,
                rim_strength=0.0,
            )
        if obj is None:
            obj = pz_native_rig.attach_pz_static_x_to_bone(
                arm_obj,
                m_path,
                bone_slot=bone_slot,
                texture_png_path=None,
                rim_strength=0.0,
            )
        if obj is None:
            continue

        if slot == "hair":
            # Textura branca pura (sem tintura assada) para tintura instantânea no Three.js
            mat = _make_clean_gltf_material(
                "pz_hair_mat",
                texture_png_path=tex_path,
                base_color=(1.0, 1.0, 1.0, 1.0),
                roughness=0.86,
                specular=0.12,
                use_alpha=True,
            )
        elif slot == "beard":
            mat = _make_clean_gltf_material(
                "pz_beard_mat",
                texture_png_path=tex_path,
                base_color=(1.0, 1.0, 1.0, 1.0),
                roughness=0.88,
                specular=0.10,
                use_alpha=True,
            )
        else:
            mat = _make_clean_gltf_material(
                f"pz_{slot}_mat",
                texture_png_path=tex_path,
                base_color=(0.72, 0.72, 0.72, 1.0),
                roughness=0.80,
                specular=0.18,
                use_alpha=False,
            )
        _assign_single_material(obj, mat)
        attached.append(obj)
    return attached


def _bake_animations_to_nla(arm_obj, animations_spec: list) -> list:
    """Empurra cada Action real do PZ (`In Place`) para uma NLA Track separada no Armature."""
    exported_labels = []
    if not animations_spec:
        return exported_labels

    built_actions = []
    for item in animations_spec:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()
        anim_path = str(item.get("path") or "").strip()
        if not label or not anim_path or not os.path.isfile(anim_path):
            continue
        try:
            res = pz_native_rig.apply_pz_x_animation(
                arm_obj,
                anim_path,
                strip_root_motion=True,
                target_fps=24,
                duration_frames=48,
                use_nla=False,
            )
            action = res.get("action")
            if action is None:
                continue
            action.name = label
            action.use_fake_user = True
            ad = arm_obj.animation_data
            slot_ref = getattr(ad, "action_slot", None) if (ad and hasattr(ad, "action_slot")) else None
            built_actions.append((label, action, slot_ref))
        except Exception as exc:
            print(f"[export_character_glb] Aviso ao carregar animação '{label}' ({anim_path}): {exc}")

    if not built_actions:
        return exported_labels

    ad = arm_obj.animation_data_create()
    while ad.nla_tracks:
        ad.nla_tracks.remove(ad.nla_tracks[0])
    ad.action = None
    for label, action, slot_ref in built_actions:
        track = ad.nla_tracks.new()
        track.name = label
        strip = track.strips.new(label, 1, action)
        strip.name = label
        if slot_ref is not None and hasattr(strip, "action_slot"):
            try:
                strip.action_slot = slot_ref
            except Exception:
                pass
        exported_labels.append(label)

    ad.use_nla = True
    # Restaura pose no frame 1
    bpy.context.scene.frame_set(1)
    bpy.context.view_layer.update()
    return exported_labels


def build_and_export(spec: dict) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    gender = "female" if str(spec.get("gender") or "male").strip().lower().startswith("f") else "male"
    game_dir = str(spec.get("game_dir") or "") or None
    cache_dir = str(spec.get("cache_dir") or "") or None
    skin_png_path = str(spec.get("skin_png_path") or "")
    gear = spec.get("gear") if isinstance(spec.get("gear"), dict) else {}
    animations_spec = spec.get("animations") if isinstance(spec.get("animations"), list) else []
    output_glb = str(spec.get("output_glb") or "")
    if not output_glb:
        raise RuntimeError("Campo 'output_glb' obrigatório.")

    loaded = pz_native_rig.load_pz_native_rig(gender=gender, game_dir=game_dir, cache_dir=cache_dir)
    if not loaded:
        raise RuntimeError(f"Rig nativo Bip01 ({gender}) indisponível para exportação GLB.")
    arm_obj, body_mesh = loaded
    arm_obj.name = f"PZ_Bip01_{gender}"
    body_mesh.name = "PZ_Body"

    body_mat = _make_clean_gltf_material(
        "pz_body_mat",
        texture_png_path=skin_png_path,
        base_color=(0.76, 0.64, 0.56, 1.0),
        roughness=0.82,
        specular=0.15,
        use_alpha=False,
    )
    _assign_single_material(body_mesh, body_mat)

    _attach_gear_for_gltf(arm_obj, gear)

    # Limpa ações temporárias órfãs antes de montar as tracks NLA finais
    for act in list(bpy.data.actions):
        if not act.users:
            bpy.data.actions.remove(act, do_unlink=True)

    exported_labels = _bake_animations_to_nla(arm_obj, animations_spec)

    # Exporta em GLB (Y-up para Three.js)
    os.makedirs(os.path.dirname(output_glb), exist_ok=True)
    tmp_glb = f"{output_glb}.tmp.glb"
    export_kwargs = {
        "filepath": tmp_glb,
        "export_format": "GLB",
        "export_yup": True,
        "export_animations": bool(exported_labels),
        "export_nla_strips": bool(exported_labels),
        "export_skins": True,
        "export_materials": "EXPORT",
        "export_apply": False,
        "export_def_bones": False,
    }
    try:
        bpy.ops.export_scene.gltf(**export_kwargs)
    except TypeError:
        export_kwargs.pop("export_def_bones", None)
        bpy.ops.export_scene.gltf(**export_kwargs)

    if not os.path.isfile(tmp_glb) or os.path.getsize(tmp_glb) <= 0:
        raise RuntimeError("Blender não gerou o arquivo GLB esperado.")
    os.replace(tmp_glb, output_glb)

    meta_path = f"{output_glb}.meta.json"
    tmp_meta = f"{meta_path}.tmp"
    with open(tmp_meta, "w", encoding="utf-8") as fh:
        json.dump(
            {
                "gender": gender,
                "animations": exported_labels,
            },
            fh,
            ensure_ascii=False,
            indent=2,
        )
    os.replace(tmp_meta, meta_path)
    print(f"[export_character_glb] Exportado '{output_glb}' ({os.path.getsize(output_glb)} bytes) | anims={exported_labels}")


if __name__ == "__main__":
    build_and_export(json.loads(open(_parse_spec_path(), "r", encoding="utf-8").read()))
