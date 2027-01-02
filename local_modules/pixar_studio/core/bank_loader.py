"""Carregador universal de bancos, wildcards e CSVs de tags, filtrado por `preset_tier`."""

import bisect
import csv
import heapq
import json
import random
import re
from pathlib import Path

import yaml

from local_modules.pixar_studio.core import paths

TIERS = ("tier_0", "tier_1", "tier_2", "tier_3")
_META_KEYS = {"label", "name", "tags", "prompt", "text", "value", "prose", "labels", "items", "meta"}


def tier_rank(tier):
    if tier not in TIERS:
        raise ValueError(f"preset_tier inválido: {tier}")
    return TIERS.index(tier)


def ensure_tier(settings, tier):
    """Teto de tier imposto no servidor. Sem `max_tier` nas settings, só `tier_0`."""
    limit = settings.get("max_tier") or "tier_0"
    if tier_rank(tier) > tier_rank(limit):
        raise ValueError(f"{tier} bloqueado: o limite (max_tier) é {limit}.")


class BankLibrary:
    def __init__(self, config_dir=None, tier_map=None, settings=None):
        self.config_dir = Path(config_dir or paths.CONFIG_DIR)
        self.tier_map = tier_map or paths.read_json(self.config_dir / "tier_map.json")
        self.settings = settings or {}
        self.reload()

    # ---------------------------------------------------------------- carga
    def reload(self):
        self.items, self.errors, self.unmapped, tag_rows = [], [], [], []
        for root_name, external in (("banks", False), ("external_banks", True)):
            root = self.config_dir / root_name
            for file in sorted(root.rglob("*")) if root.is_dir() else []:
                suffix = file.suffix.lower()
                if suffix not in (".yaml", ".yml", ".txt", ".json", ".csv") or file.name.lower() == "readme.txt":
                    continue
                rel = file.relative_to(root)
                try:
                    if suffix == ".csv":
                        tag_rows.extend(self._read_csv(file, rel))
                    else:
                        self._read_bank(file, rel, external)
                except (OSError, ValueError, yaml.YAMLError, csv.Error) as exc:
                    self.errors.append(f"{rel.as_posix()}: {exc}")
        self._build_tag_index(tag_rows)

    def _folder_tier(self, rel):
        found = [
            tier for tier in TIERS
            if set(self.tier_map["tiers"].get(tier, {}).get("folders", [])) & set(rel.parts[:-1])
        ]
        return max(found, key=tier_rank) if found else None

    def _meta_tier(self, data):
        """Tier declarado por chave booleana ou por valor. Valor desconhecido fecha em tier_3."""
        if not isinstance(data, dict):
            return None
        found = []
        for tier in TIERS:
            spec = self.tier_map["tiers"].get(tier, {})
            if any(data.get(flag) in (True, "true", "yes", 1) for flag in spec.get("flags", [])):
                found.append(tier)
        for key in self.tier_map.get("value_keys", []):
            if key not in data:
                continue
            value = str(data[key])
            match = [t for t in TIERS if value == t or value in self.tier_map["tiers"].get(t, {}).get("values", [])]
            found.extend(match or ["tier_3"])
        return max(found, key=tier_rank) if found else None

    def _read_bank(self, file, rel, external):
        text = file.read_text(encoding="utf-8-sig", errors="replace")
        suffix = file.suffix.lower()
        wildcard = rel.with_suffix("").as_posix()
        folder = self._folder_tier(rel)
        if suffix == ".txt":
            lines = [line.strip() for line in text.splitlines()]
            self._add_group(file.stem, [l for l in lines if l and not l.startswith("#")], wildcard, external, folder, None)
            return
        data = json.loads(text) if suffix == ".json" else yaml.safe_load(text)
        file_meta = None
        if isinstance(data, dict):
            file_meta = self._meta_tier({**data, **(data.get("meta") if isinstance(data.get("meta"), dict) else {})})
        if suffix == ".json" and self._read_pack(data, wildcard, external, folder, file_meta):
            return
        if isinstance(data, list):
            self._add_group(file.stem, data, wildcard, external, folder, file_meta)
        elif isinstance(data, dict) and isinstance(data.get("items"), list):
            self._add_group(data.get("category") or file.stem, data["items"], wildcard, external, folder, file_meta)
        elif isinstance(data, dict):
            for category, entries in data.items():
                if isinstance(entries, list):
                    self._add_group(category, entries, wildcard, external, folder, file_meta)
        elif data is not None:
            raise ValueError("formato não reconhecido")

    def _read_pack(self, data, wildcard, external, folder, file_meta):
        """Packs JSON no estilo Prompt Builder: lista de categorias com itens e extensão opcional."""
        for adapter in self.tier_map.get("json_adapters", []):
            categories = data.get(adapter["categories_key"]) if isinstance(data, dict) else None
            if not isinstance(categories, list):
                continue
            self._pack_categories(categories, adapter, wildcard, external, folder, file_meta)
            extension = data.get(adapter.get("extension_key", ""))
            if isinstance(extension, dict) and self.settings.get(adapter.get("enable_config_key"), False):
                ext_tier = self.tier_map.get("extension_tier", "tier_3")
                floor = max([t for t in (file_meta, ext_tier) if t], key=tier_rank)
                self._pack_categories(extension.get(adapter["categories_key"], []), adapter, wildcard,
                                      external, folder, floor)
            return True
        return False

    def _pack_categories(self, categories, adapter, wildcard, external, folder, file_meta):
        for category in categories:
            entries = []
            for entry in category.get(adapter["items_key"], []):
                if isinstance(entry, dict):
                    text = next((entry[k] for k in adapter["text_keys"] if entry.get(k)), None)
                    entry = {**entry, "tags": text or entry.get(adapter["name_key"]),
                             "label": entry.get(adapter["name_key"]) or text}
                entries.append(entry)
            tiers = [t for t in (file_meta, self._meta_tier(category)) if t]
            self._add_group(category.get(adapter["name_key"]) or wildcard, entries, wildcard, external, folder,
                            max(tiers, key=tier_rank) if tiers else None)

    def _add_group(self, category, entries, wildcard, external, folder, file_meta):
        for entry in entries:
            data = entry if isinstance(entry, dict) else {"tags": entry}
            value = next((data[k] for k in ("tags", "prompt", "text", "value") if data.get(k)), None)
            if value is None:
                continue
            value = ", ".join(map(str, value)) if isinstance(value, list) else str(value)
            declared = [t for t in (folder, file_meta, self._meta_tier(data)) if t]
            if declared:
                tier = max(declared, key=tier_rank)
            elif external:
                tier = self.tier_map.get("unmapped_external_tier", "tier_3")
                if wildcard not in self.unmapped:
                    self.unmapped.append(wildcard)
            else:
                tier = self.tier_map.get("builtin_default_tier", "tier_0")
            labels = {str(x).lower() for x in data.get("labels", [])} | {str(category).lower()}
            self.items.append({
                "category": str(category), "wildcard": wildcard, "label": str(data.get("label") or value),
                "tags": value, "prose": str(data.get("prose") or ""), "tier": tier, "labels": labels,
            })

    # ---------------------------------------------------------------- consulta
    def _allowed(self, item_tier, tier):
        if self.tier_map.get("mode") == "exact":
            return item_tier == tier
        return tier_rank(item_tier) <= tier_rank(tier)

    def query(self, tier, category=None):
        tier_rank(tier)
        return [i for i in self.items
                if self._allowed(i["tier"], tier) and (category is None or i["category"] == category)]

    def categories(self, tier):
        grouped = {}
        for item in self.query(tier):
            grouped.setdefault(item["category"], []).append(
                {k: item[k] for k in ("label", "tags", "prose", "tier")})
        return grouped

    def expand(self, text, tier, seed, warnings=None):
        """Expande `{a|b}`, `__arquivo__` e `<[TagA][TagB]>` de forma determinística por seed."""
        rng = random.Random(int(seed))
        pool = self.query(tier)
        warnings = warnings if warnings is not None else []

        def wildcard(match):
            name = match.group(1).lower()
            options = [i["tags"] for i in pool
                       if i["wildcard"].lower() == name or i["wildcard"].lower().split("/")[-1] == name
                       or i["category"].lower() == name]
            if not options:
                warnings.append(f"wildcard sem itens neste tier: __{match.group(1)}__")
                return ""
            return rng.choice(options)

        def combined(match):
            wanted = {t.strip().lower() for t in re.findall(r"\[([^\]]+)\]", match.group(0))}
            options = [i["tags"] for i in pool if wanted <= i["labels"]]
            if not options:
                warnings.append(f"consulta sem itens neste tier: {match.group(0)}")
                return ""
            return rng.choice(options)

        for _ in range(10):  # wildcards aninhados, com teto contra recursão
            before = text
            text = re.sub(r"<(?:\[[^\]<>]+\])+>", combined, text)
            text = re.sub(r"__([\w\-/ ]+?)__", wildcard, text)
            text = re.sub(r"\{([^{}]*\|[^{}]*)\}", lambda m: rng.choice(m.group(1).split("|")).strip(), text)
            if text == before:
                break
        return text

    # ---------------------------------------------------------------- tags CSV
    def _read_csv(self, file, rel):
        tier = self._folder_tier(rel) or self.tier_map.get("tag_csv_default_tier", "tier_0")
        with open(file, encoding="utf-8-sig", errors="replace", newline="") as handle:
            for row in csv.reader(handle):
                if not row or not row[0] or row[0] == "tag":
                    continue
                count = int(row[2]) if len(row) > 2 and row[2].strip().isdigit() else 0
                aliases = [a.strip() for a in row[3].split(",") if a.strip()] if len(row) > 3 else []
                yield {"tag": row[0], "category": row[1] if len(row) > 1 else "", "count": count,
                       "aliases": aliases, "tier": tier}

    def _build_tag_index(self, rows):
        self.tags = rows
        self._keys = sorted((name.lower(), i) for i, row in enumerate(rows) for name in [row["tag"], *row["aliases"]])

    def search_tags(self, query, tier="tier_0", limit=20):
        prefix = str(query or "").strip().lower().replace(" ", "_")
        tier_rank(tier)
        if not prefix:
            return []
        start = bisect.bisect_left(self._keys, (prefix,))
        end = bisect.bisect_left(self._keys, (prefix + "\uffff",))
        found = {i for _, i in self._keys[start:end] if self._allowed(self.tags[i]["tier"], tier)}
        best = heapq.nlargest(limit, found, key=lambda i: self.tags[i]["count"])
        return [{k: self.tags[i][k] for k in ("tag", "category", "count")} for i in best]
