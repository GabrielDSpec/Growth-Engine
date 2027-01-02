import time

import pytest

from local_modules.pixar_studio.core.bank_loader import BankLibrary


@pytest.fixture
def library(config, write):
    ext = config / "external_banks"
    write(ext / "tier_0" / "props.txt", "lantern\nmap\ncompass\n")
    write(ext / "tier_3" / "restricted.txt", "marker_tier3\n")
    write(ext / "solto.yaml", "props: [marker_unmapped]\n")
    write(ext / "meta.yaml", "misc:\n  - {tags: marker_meta2, preset_tier: tier_2}\n  - {tags: marker_bad, tier: xyz}\n")
    write(ext / "tier_0" / "combo.yaml", "gear:\n  - {tags: red_rope, labels: [Red, Rope]}\n  - {tags: blue_rope, labels: [Blue, Rope]}\n")
    write(ext / "pack.json", {"preset_tier": "tier_0", "categories": [{"name": "hats", "items": [{"name": "Cap", "prompt": "cap"}]}],
                              "extension": {"categories": [{"name": "hats", "items": [{"name": "X", "prompt": "marker_ext"}]}]}})
    return BankLibrary(config)


def tags(library, tier):
    return {i["tags"] for i in library.query(tier)}


def test_isolamento_de_tier(library):
    zero = tags(library, "tier_0")
    assert {"lantern", "cap"} <= zero
    assert not zero & {"marker_tier3", "marker_unmapped", "marker_meta2", "marker_bad", "marker_ext"}
    assert "marker_meta2" in tags(library, "tier_2") and "marker_bad" not in tags(library, "tier_2")
    assert {"marker_tier3", "marker_unmapped", "marker_bad"} <= tags(library, "tier_3")
    assert "solto" in library.unmapped


def test_wildcard_nao_atravessa_tier(library):
    for seed in range(20):
        assert library.expand("__restricted__", "tier_0", seed) == ""
    assert library.expand("__restricted__", "tier_3", 1) == "marker_tier3"


def test_wildcards_deterministicos(library):
    text = "{a|b|c|d}, __props__, <[Red][Rope]>"
    first = library.expand(text, "tier_0", 42)
    assert first == library.expand(text, "tier_0", 42) and first.endswith("red_rope")
    assert len({library.expand(text, "tier_0", s) for s in range(30)}) > 1
    assert "__" not in first


def test_extensao_do_pack_so_com_chave(config, library):
    assert "marker_ext" not in tags(library, "tier_3")
    enabled = BankLibrary(config, settings={"enable_pack_extensions": True})
    assert "marker_ext" in tags(enabled, "tier_3") and "marker_ext" not in tags(enabled, "tier_2")


def test_busca_csv(config, write):
    rows = "".join(f"tag_{i:06d},0,{i},\n" for i in range(100_000))
    write(config / "external_banks" / "tags" / "t.csv", "tag,category,count,aliases\nblue_sky,0,500,\"sky,azure\"\n" + rows)
    write(config / "external_banks" / "tier_3" / "r.csv", "sky_restrito,0,999,\n")
    library = BankLibrary(config)
    assert [t["tag"] for t in library.search_tags("azu")] == ["blue_sky"]
    assert [t["tag"] for t in library.search_tags("sky")] == ["blue_sky"]
    start = time.perf_counter()
    assert library.search_tags("tag_0999")[0]["tag"] == "tag_099999"
    assert time.perf_counter() - start < 0.05
