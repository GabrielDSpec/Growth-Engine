"""Uma renderização Eevee -> beauty.png, depth.png, normal.png e silhouette_mask.png.

    blender --background --python render_passes.py -- --job job.json
    job: {"character", "persona", "pose", "morphs", "camera", "frames", "output_dir", "result",
          "save_blend", "samples", "background": [r, g, b]}
"""

import shutil
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pixar_lookdev  # noqa: E402
import rig_controller  # noqa: E402
from common import read_job, write_json  # noqa: E402


def write_png(path, array):
    """PNG 8 bits gravado direto: nenhum gerenciamento de cor altera depth/normal/máscara."""
    data = (np.clip(array, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    if data.ndim == 2:
        data = np.repeat(data[:, :, None], 3, axis=2)
    height, width, _ = data.shape
    raw = b"".join(b"\x00" + data[row].tobytes() for row in range(height))

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def read_exr(path):
    image = bpy.data.images.load(str(path), check_existing=False)
    image.colorspace_settings.name = "Non-Color"
    width, height = image.size
    pixels = np.empty(width * height * 4, np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels.reshape(height, width, 4)[::-1]  # Blender guarda de baixo para cima


def setup_compositor(directory, samples):
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.film_transparent = True
    scene.render.use_compositing = True
    scene.render.use_sequencer = False
    scene.eevee.taa_render_samples = samples
    layer = bpy.context.view_layer
    layer.use_pass_z = True
    layer.use_pass_normal = True
    tree = bpy.data.node_groups.new("pixar_passes", "CompositorNodeTree")
    scene.compositing_node_group = tree
    layers = tree.nodes.new("CompositorNodeRLayers")
    layers.scene, layers.layer = scene, layer.name
    output = tree.nodes.new("CompositorNodeOutputFile")
    output.directory, output.file_name = str(directory) + "/", ""
    output.format.media_type = "IMAGE"
    output.format.file_format = "OPEN_EXR"
    output.format.color_depth = "32"
    for name, kind, socket in (("image", "RGBA", "Image"), ("depth", "FLOAT", "Depth"), ("normal", "VECTOR", "Normal")):
        output.file_output_items.new(kind, name)
        tree.links.new(layers.outputs[socket], output.inputs[name])


def export_passes(raw_dir, target, background):
    image, depth, normal = (read_exr(raw_dir / f"{n}.exr") for n in ("image", "depth", "normal"))
    alpha = np.clip(image[:, :, 3], 0.0, 1.0)
    solid = alpha > 0.5
    if not solid.any():
        raise ValueError("O personagem não aparece no quadro; ajuste a câmera.")

    # beauty: composto sobre o fundo e convertido para sRGB (equivalente à view "Standard")
    linear = np.clip(image[:, :, :3] + np.array(background, np.float32) * (1.0 - alpha[:, :, None]), 0.0, 1.0)
    srgb = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.power(linear, 1 / 2.4) - 0.055)
    write_png(target / "beauty.png", srgb)

    # depth: perto = branco, longe = preto, fundo = preto (convenção do ControlNet Depth)
    z = depth[:, :, 0]
    # nas bordas o alpha passa de 0,5 mas o Z ainda é o do fundo (1e10)
    surface = solid & (z < bpy.context.scene.camera.data.clip_end)
    near, far = float(z[surface].min()), float(z[surface].max())
    normalized = np.clip((far - z) / max(far - near, 1e-6), 0.0, 1.0)
    # reserva 5% para o ponto mais distante do personagem não se confundir com o fundo
    write_png(target / "depth.png", np.where(surface, 0.05 + 0.95 * normalized, 0.0))

    # normal: mundo -> câmera (R direita, G cima, B na direção da câmera)
    basis = np.array(bpy.context.scene.camera.matrix_world.to_3x3().normalized(), np.float32)
    view = normal[:, :, :3] @ basis
    view /= np.maximum(np.linalg.norm(view, axis=2, keepdims=True), 1e-6)
    view[~surface] = (0.0, 0.0, 1.0)
    write_png(target / "normal.png", view * 0.5 + 0.5)

    write_png(target / "silhouette_mask.png", alpha)
    return {"depth_near": near, "depth_far": far, "coverage": round(float(solid.mean()), 4)}


def render(job):
    started = time.time()
    rig_controller.open_character(job["character"])
    catalog = rig_controller.discover()
    applied = rig_controller.apply_all(job.get("persona") or {}, job.get("pose"), job.get("morphs"))
    if job.get("save_blend"):
        Path(job["save_blend"]).parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=job["save_blend"], copy=True)

    output = Path(job["output_dir"])
    output.mkdir(parents=True, exist_ok=True)
    pixar_lookdev.clear_cameras_and_lights()
    low, high = pixar_lookdev.bounds()
    pixar_lookdev.stylize_materials(high.z - low.z)
    camera_spec = dict(job.get("camera") or {})
    turntable = camera_spec.get("preset") == "orbit_turntable"
    count = max(1, min(36, int(job.get("frames") or 1))) if turntable else 1
    start_yaw = float(camera_spec.get("yaw") or 0)
    frames = []
    for index in range(count):
        if turntable:
            camera_spec["yaw"] = start_yaw + index * 360.0 / count
        pixar_lookdev.clear_cameras_and_lights()
        camera = pixar_lookdev.setup_camera(camera_spec, low, high)
        pixar_lookdev.setup_lights(low, high, camera["yaw"])
        target = output / f"frame_{index:03d}" if count > 1 else output
        target.mkdir(parents=True, exist_ok=True)
        raw = Path(tempfile.mkdtemp(prefix="pixar_exr_"))
        try:
            setup_compositor(raw, int(job.get("samples") or 32))
            clock = time.time()
            bpy.ops.render.render(write_still=False)
            seconds = time.time() - clock
            stats = export_passes(raw, target, job.get("background") or (0.16, 0.18, 0.24))
        finally:
            shutil.rmtree(raw, ignore_errors=True)
        frames.append({**stats, "camera": camera, "render_seconds": round(seconds, 2),
                       "passes": {n: str(target / f"{n}.png") for n in ("beauty", "depth", "normal", "silhouette_mask")}})
    return {"frames": frames, "applied": applied, "catalog": catalog, "engine": "BLENDER_EEVEE",
            "blender_version": bpy.app.version_string, "script_seconds": round(time.time() - started, 2)}


def main():
    job = read_job()
    write_json(job["result"], render(job))


if __name__ == "__main__":
    main()
