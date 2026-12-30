# Catálogo Polyfork

`catalog.json` é o índice público de https://github.com/lucas-martinic/polyfork-catalog, reduzido a id, título, tipo e
número de triângulos. O índice pode ser copiado livremente.

Os modelos em `remotion_studio/public/assets/props_cache/` são de https://polyfork.dev (malhas sob CC BY 4.0; uso
pessoal e comercial liberado em https://polyfork.dev/licensing). Os que vêm no repositório: payphone-stand, suitcase,
dining-chair, dining-table, field-radio-set, dressing-mirror, bed, wooden-crate e floor-lamp.

- Atualizar o índice: `python -m core.video_factory.asset_resolver sync`
- Baixar objetos antes de um render sem rede: `python -m core.video_factory.asset_resolver fetch orelhao mala`
- Desligar downloads: `VF_ASSETS_OFFLINE=1` (a cena usa o desenho por código do estúdio)
