"""Cenários do Packsmith: cache da ponte, paridade com o estúdio e corredor livre para os atores."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import packsmith_bridge as pb
from core.video_factory import stage_contract as sc

ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "remotion_studio"
STAGE3D = STUDIO / "src" / "styles" / "stage3d"
READY = shutil.which("node") and (STUDIO / "node_modules" / "esbuild").is_dir()


def _scene(world):
    return {"visual_elements": {"stage": {"world": world}}}


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        tool = self.tmp / "tool"
        for name, text in {"themes/retro_bedroom.js": "import { slab } from './parts.js';\n", "themes/parts.js": "// a\n", "styles/ps1.json": "{}\n"}.items():
            (tool / name).parent.mkdir(parents=True, exist_ok=True)
            (tool / name).write_bytes(text.encode())
        self.tool = tool
        env = mock.patch.dict(os.environ, {"VF_PACKSMITH_DIR": str(tool), "VF_PACKS_DIR": str(self.tmp / "packs")})
        env.start()
        self.addCleanup(env.stop)

    def _export(self, script, args):
        out = self.tool / "out" / "pack" / f"{args[1]}-{args[0]}"
        out.mkdir(parents=True, exist_ok=True)
        (out / "wall.glb").write_bytes(b"glTF")
        asset = {"name": "wall", "kind": "structure", "footprint": [1, 0.1], "variants": 1, "light": False, "tris": 12}
        (out / "pack.json").write_text(json.dumps({"assets": [asset], "showcase": []}), encoding="utf-8")
        return subprocess.CompletedProcess([], 0, "", "")

    def test_exports_once_and_again_only_when_a_source_changes(self):
        with mock.patch.object(pb, "_run", side_effect=self._export) as run:
            self.assertTrue(pb.ensure_pack("retro_bedroom", "ps1")["exported"])
            self.assertFalse(pb.ensure_pack("retro_bedroom", "ps1")["exported"])
            (self.tool / "themes" / "parts.js").write_bytes(b"// b\n")
            self.assertTrue(pb.ensure_pack("retro_bedroom", "ps1")["exported"])
            self.assertEqual(run.call_count, 2)
        meta = json.loads((self.tmp / "packs" / "retro_bedroom-ps1" / "pack.json").read_text(encoding="utf-8"))
        self.assertEqual(set(meta), {"assets"})
        self.assertNotIn("tris", meta["assets"][0])

    def test_line_endings_do_not_invalidate_the_cache(self):
        before = pb.pack_hash("retro_bedroom", "ps1")
        path = self.tool / "themes" / "parts.js"
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(pb.pack_hash("retro_bedroom", "ps1"), before)

    def test_stored_pack_survives_a_failed_export_with_a_warning(self):
        with mock.patch.object(pb, "_run", side_effect=self._export):
            pb.ensure_pack("retro_bedroom", "ps1")
        (self.tool / "styles" / "ps1.json").write_bytes(b'{"a":1}')
        with mock.patch.object(pb, "_run", side_effect=pb.PacksmithError("sem navegador")):
            self.assertIn("sem navegador", pb.prepare_packs([_scene("retro_bedroom")], "ps1")[0])
            shutil.rmtree(self.tmp / "packs")
            with self.assertRaises(pb.PacksmithError):
                pb.prepare_packs([_scene("retro_bedroom")], "ps1")

    def test_render_image_without_the_tool_uses_the_stored_pack(self):
        with mock.patch.object(pb, "_run", side_effect=self._export):
            pb.ensure_pack("retro_bedroom", "ps1")
        shutil.rmtree(self.tool)
        self.assertFalse(pb.ensure_pack("retro_bedroom", "ps1")["exported"])

    def test_scripts_without_pack_worlds_do_nothing(self):
        with mock.patch.object(pb, "ensure_pack") as ensure:
            self.assertEqual(pb.prepare_packs([_scene("street"), {}, _scene(None)], "ps2"), [])
            ensure.assert_not_called()

    def test_unknown_names_never_reach_the_file_system(self):
        with self.assertRaises(pb.PacksmithError):
            pb.ensure_pack("../fora", "ps1")


class NativePackTests(unittest.TestCase):
    def test_every_native_pack_is_current(self):
        for theme in sc.PACK_WORLDS:
            for style in pb.PACK_STYLES:
                with self.subTest(pack=f"{theme}-{style}"):
                    stamp = (STUDIO / "public" / "packs" / f"{theme}-{style}" / pb.STAMP).read_text(encoding="ascii").strip()
                    self.assertEqual(stamp, pb.pack_hash(theme, style))

    def test_worlds_match_the_studio_and_reach_the_prompt(self):
        text = (STUDIO / "src" / "styles" / "stage" / "contract.ts").read_text(encoding="utf-8")
        listed = re.search(r"PACK_WORLDS = \[(.*?)\]", text, re.S).group(1)
        self.assertEqual(tuple(re.findall(r"'(\w+)'", listed)), tuple(sc.PACK_WORLDS))
        worlds2d = (STUDIO / "src" / "styles" / "stage2d" / "PackWorlds2D.tsx").read_text(encoding="utf-8")
        for world in sc.PACK_WORLDS:
            self.assertEqual(sc.normalize_stage({"world": world, "actors": [{"id": "a"}]}, "fala curta")["world"], world)
            self.assertIn(world, sc.STAGE_RULES + sc.STAGE_EXAMPLE)
            self.assertRegex(worlds2d, rf"PACK_WORLDS_2D[^\n]*\b{world}: \w+")

    def test_loader_holds_the_frame_until_the_canvas_exists(self):
        text = (STUDIO / "src" / "components" / "packLoader.ts").read_text(encoding="utf-8")
        for call in ("delayRender(", "continueRender(", "cancelRender"):
            self.assertIn(call, text)


SCRIPT = """
import fs from 'node:fs';
import { ACTING, layoutPack, lane, packFiles, packStyleFor, RECIPES } from './src/styles/stage3d/packs/recipes';
const out: any = { styles: {}, packs: {} };
for (const id of JSON.parse(process.argv[2])) out.styles[id] = packStyleFor(id);
for (const world of Object.keys(RECIPES)) for (const style of ['ps1', 'ps2', 'stylized_3d', 'low_poly', 'claymation']) {
  const dir = `public/packs/${world}-${style}`;
  const meta = JSON.parse(fs.readFileSync(`${dir}/pack.json`, 'utf8'));
  const missing = packFiles(world, meta).filter((f) => !fs.existsSync(`${dir}/${f}.glb`));
  const blocked: string[] = [];
  for (const [half, vertical] of [[1.75, true], [3.3, false]] as [number, boolean][]) {
    for (const p of layoutPack(world, meta, half, vertical).placed) {
      const asset = meta.assets.find((a: any) => a.name === p.file) || meta.assets.find((a: any) => p.file.startsWith(`${a.name}-`));
      if (asset.kind === 'tile' || p.file === 'rug' || p.y > 2) continue;
      const [w, d] = asset.footprint;
      const [c, s] = [Math.abs(Math.cos(p.rot)), Math.abs(Math.sin(p.rot))];
      const inside = Math.abs(p.x) - (w * c + d * s) / 2 < lane(vertical) - 1e-6 && p.z + (w * s + d * c) / 2 > ACTING.back + 1e-6;
      if (inside) blocked.push(`${p.file} ${vertical ? '9:16' : '16:9'}`);
    }
  }
  out.packs[`${world}-${style}`] = { missing, blocked };
}
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(READY, "precisa de Node e das dependências do estúdio")
class LayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        registry = json.loads((ROOT / "core" / "video_factory" / "style_registry.json").read_text(encoding="utf-8"))
        cls.styles = [k for k, v in registry["styles"].items() if v["engine"] == "stage3d"]
        build = (
            "require('esbuild').buildSync({stdin:{contents:require('fs').readFileSync(0,'utf8'),resolveDir:process.cwd(),loader:'ts'},"
            "bundle:true,platform:'node',write:false,logLevel:'error'}).outputFiles.forEach(f=>process.stdout.write(f.text))"
        )
        code = subprocess.run(["node", "-e", build], input=SCRIPT, cwd=STUDIO, capture_output=True, text=True, encoding="utf-8", check=True).stdout
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "layout.cjs"
            file.write_text(code, encoding="utf-8")
            done = subprocess.run(["node", str(file), json.dumps(cls.styles)], cwd=STUDIO, capture_output=True, text=True, encoding="utf-8")
        assert done.returncode == 0, done.stderr
        cls.result = json.loads(done.stdout)

    def test_acting_lane_stays_clear_in_both_formats(self):
        for name, pack in self.result["packs"].items():
            with self.subTest(pack=name):
                self.assertEqual(pack, {"missing": [], "blocked": []})

    def test_style_table_is_the_same_in_both_languages(self):
        self.assertEqual(self.result["styles"], {style: pb.pack_style_for(style) for style in self.styles})


if __name__ == "__main__":
    unittest.main()
