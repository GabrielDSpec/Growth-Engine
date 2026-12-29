"""Testes para o catálogo oficial de Outfits, Zonas de Zumbis, Cabelos/Barbas e Presets do PZ."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import (
    blender_renderer,
    pz_character_studio,
    pz_outfit_catalog,
    pz_pack_reader,
)


def _write_bom(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))


class TestPzOutfitCatalog(unittest.TestCase):
    def test_synthetic_xml_and_lua_parsers_and_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Arquivos reais dummy para validar resolução de caminhos
            models_clothes = root / "media" / "models_X" / "skinned" / "clothes"
            models_static = root / "media" / "models_X" / "static" / "clothes"
            models_hair = root / "media" / "models_X" / "skinned" / "hair"
            models_beard = root / "media" / "models_X" / "skinned" / "beards"
            tex_dir = root / "media" / "textures" / "clothes"
            for d in (models_clothes, models_static, models_hair, models_beard, tex_dir):
                d.mkdir(parents=True, exist_ok=True)

            (models_clothes / "bob_jacket.x").write_bytes(b"xof")
            (models_static / "m_hat_cap.x").write_bytes(b"xof")
            (models_hair / "m_hair_short.x").write_bytes(b"xof")
            (models_hair / "m_hair_long.x").write_bytes(b"xof")
            (models_hair / "m_hair_messy.x").write_bytes(b"xof")
            (models_beard / "bob_beard_full.x").write_bytes(b"xof")
            (tex_dir / "doctor.png").write_bytes(b"\x89PNG")
            (tex_dir / "farmer.png").write_bytes(b"\x89PNG")
            (tex_dir / "hair_white.png").write_bytes(b"\x89PNG")

            ci_dir = root / "media" / "clothing" / "clothingItems"
            _write_bom(
                ci_dir / "Jacket_Doctor.xml",
                """<?xml version="1.0" encoding="utf-8"?>
<clothingItem>
  <m_GUID>guid-doc-001</m_GUID>
  <m_MaleModel>skinned\\clothes\\bob_jacket</m_MaleModel>
  <m_Static>false</m_Static>
  <textureChoices>clothes\\doctor</textureChoices>
</clothingItem>""",
            )
            _write_bom(
                ci_dir / "Hat_Farmer.xml",
                """<?xml version="1.0" encoding="utf-8"?>
<clothingItem>
  <m_GUID>guid-farm-001</m_GUID>
  <m_MaleModel>static\\clothes\\m_hat_cap</m_MaleModel>
  <m_Static>true</m_Static>
  <textureChoices>clothes\\farmer</textureChoices>
</clothingItem>""",
            )
            _write_bom(
                ci_dir / "Shirt_Nurse.xml",
                """<?xml version="1.0" encoding="utf-8"?>
<clothingItem>
  <m_GUID>guid-nurse-001</m_GUID>
  <m_MaleModel>skinned\\clothes\\bob_jacket</m_MaleModel>
  <m_Static>false</m_Static>
  <textureChoices>clothes\\doctor</textureChoices>
</clothingItem>""",
            )
            _write_bom(
                ci_dir / "Jacket_Redneck.xml",
                """<?xml version="1.0" encoding="utf-8"?>
<clothingItem>
  <m_GUID>guid-red-001</m_GUID>
  <m_MaleModel>skinned\\clothes\\bob_jacket</m_MaleModel>
  <m_Static>false</m_Static>
  <textureChoices>clothes\\farmer</textureChoices>
</clothingItem>""",
            )

            _write_bom(
                root / "media" / "clothing" / "clothing.xml",
                """<?xml version="1.0" encoding="utf-8"?>
<outfitManager>
  <m_MaleOutfits>
    <m_Name>Doctor</m_Name>
    <m_Guid>out-doc</m_Guid>
    <m_items><itemGUID>guid-doc-001</itemGUID></m_items>
  </m_MaleOutfits>
  <m_MaleOutfits>
    <m_Name>Nurse</m_Name>
    <m_Guid>out-nurse</m_Guid>
    <m_items><itemGUID>guid-nurse-001</itemGUID></m_items>
  </m_MaleOutfits>
  <m_MaleOutfits>
    <m_Name>Farmer</m_Name>
    <m_Guid>out-farm</m_Guid>
    <m_items><itemGUID>guid-farm-001</itemGUID></m_items>
  </m_MaleOutfits>
  <m_MaleOutfits>
    <m_Name>Redneck</m_Name>
    <m_Guid>out-red</m_Guid>
    <m_items><itemGUID>guid-red-001</itemGUID></m_items>
  </m_MaleOutfits>
</outfitManager>""",
            )

            _write_bom(
                root / "media" / "hairStyles" / "hairStyles.xml",
                """<?xml version="1.0" encoding="utf-8"?>
<hairStyles>
  <male><name>Short</name><model>skinned/hair/m_hair_short</model><texture>hair_white</texture></male>
  <male><name>Long</name><model>skinned/hair/m_hair_long</model><texture>hair_white</texture></male>
  <male><name>Messy</name><model>skinned/hair/m_hair_messy</model><texture>hair_white</texture></male>
</hairStyles>""",
            )
            _write_bom(
                root / "media" / "hairStyles" / "beardStyles.xml",
                """<?xml version="1.0" encoding="utf-8"?>
<beardStyles>
  <style><name>Full</name><model>skinned/beards/bob_beard_full</model><texture>hair_white</texture></style>
</beardStyles>""",
            )

            lua_npcs = root / "media" / "lua" / "shared" / "NPCs"
            lua_npcs.mkdir(parents=True, exist_ok=True)
            (lua_npcs / "ZombiesZoneDefinition.lua").write_text(
                """-- comentario
ZombiesZoneDefinition.Hospital = {
    Doctor = { name="Doctor", chance=40, gender="male" },
    Nurse = { name="Nurse", chance=30 },
};""",
                encoding="utf-8",
            )
            lua_defs = root / "media" / "lua" / "shared" / "Definitions"
            lua_defs.mkdir(parents=True, exist_ok=True)
            (lua_defs / "ClothingSelectionDefinitions.lua").write_text(
                """ClothingSelectionDefinitions.doctor = {
    Male = { Shirt = { items = { "Base.Shirt_Doctor" } } }
};""",
                encoding="utf-8",
            )

            cache_out = root / "cache" / "pz_outfits_cache.json"
            cat = pz_outfit_catalog.build_pz_outfit_catalog(game_dir=str(root), cache_path=str(cache_out))
            self.assertTrue(cache_out.is_file())
            self.assertEqual(cat["counts"]["clothing_items"], 4)
            self.assertEqual(cat["counts"]["male_outfits"], 4)
            self.assertEqual(cat["counts"]["hair_styles"], 3)
            self.assertEqual(cat["counts"]["beard_styles"], 1)
            self.assertEqual(cat["counts"]["zones_parsed"], 1)
            self.assertEqual(cat["counts"]["professions_parsed"], 1)

            pz_outfit_catalog._OUTFITS_MEM_CACHE.clear()
            with mock.patch("core.video_factory.pz_outfit_catalog.build_pz_character_skin", return_value="C:/fake/skin.png"):
                zh0 = pz_outfit_catalog.pick_zombie_outfit_for_environment("hospital_clinic", seed_idx=0, cache_dir=str(root / "cache"))
                zh1 = pz_outfit_catalog.pick_zombie_outfit_for_environment("hospital_clinic", seed_idx=1, cache_dir=str(root / "cache"))
                zf0 = pz_outfit_catalog.pick_zombie_outfit_for_environment("farm_barn", seed_idx=0, cache_dir=str(root / "cache"))
                zf1 = pz_outfit_catalog.pick_zombie_outfit_for_environment("farm_barn", seed_idx=1, cache_dir=str(root / "cache"))

            self.assertEqual(zh0["outfit_name"], "Doctor")
            self.assertEqual(zh1["outfit_name"], "Nurse")
            self.assertEqual(zf0["outfit_name"], "Farmer")
            self.assertEqual(zf1["outfit_name"], "Redneck")
            self.assertNotEqual(zh0["gear"]["hair"]["id"], zh1["gear"]["hair"]["id"])

    def test_missing_cache_returns_none_and_renderer_falls_back(self):
        with tempfile.TemporaryDirectory() as empty_dir:
            pz_outfit_catalog._OUTFITS_MEM_CACHE.clear()
            self.assertIsNone(
                pz_outfit_catalog.pick_zombie_outfit_for_environment("hospital_clinic", 0, cache_dir=empty_dir)
            )
            with mock.patch("core.video_factory.blender_renderer.build_pz_character_skin", return_value="C:/fake/z.png"), \
                 mock.patch("core.video_factory.pz_outfit_catalog.pick_zombie_outfit_for_environment", return_value=None):
                app = blender_renderer._build_varied_zombie_appearance(0, 0, environment="hospital_clinic")
            self.assertEqual(app["skin_png_path"], "C:/fake/z.png")

    def test_character_options_and_pz_status_expose_presets_and_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "pz_outfits_cache.json").write_text(
                json.dumps({"counts": {"male_outfits": 10, "female_outfits": 5}}),
                encoding="utf-8",
            )
            pz_outfit_catalog._OUTFITS_MEM_CACHE.clear()
            st = pz_pack_reader.get_pz_status(game_dir="", cache_dir=tmp)
            self.assertEqual(st["pz_outfits_count"], 15)

        presets = pz_outfit_catalog.list_official_character_presets(
            options={
                "shirts": [{"id": "police_shirt", "label": "Shirt Police"}],
                "pants": [{"id": "police_pants", "label": "Trousers Police"}],
                "shoes": [{"id": "boot_black", "label": "Boot Black"}],
                "hats": [{"id": "hat_police", "label": "Hat Police"}],
                "hairs": [{"id": "crewcut", "label": "Crew Cut"}],
                "beards": [{"id": "stubble", "label": "Stubble"}],
                "backpacks": [{"id": "duffel", "label": "Duffel Bag"}],
            }
        )
        self.assertGreaterEqual(len(presets), 8)
        pol = next(p for p in presets if p["id"] == "policeofficer")
        self.assertEqual(pol["shirt_id"], "police_shirt")
        self.assertEqual(pol["hat_id"], "hat_police")


if __name__ == "__main__":
    unittest.main()
