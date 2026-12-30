# Origem

Cópia de https://github.com/maku85/packsmith no commit `05792991d9b9f5abac1bf76a757f8f4f5cbb442c` (licença MIT, em `LICENSE`).

O que mudou aqui:

- Ficaram só os scripts de exportação, conferência e captura; documentação, exemplos, Godot, sprites e testes não foram trazidos.
- Nomes de tema e estilo aceitam `_` (`scripts/capture.mjs`, `scripts/check.mjs`, `scripts/export.mjs`, `src/main.js`).
- Temas `nocturnal_alley`, `retro_bedroom` e `dim_corridor`, com as peças comuns em `themes/parts.js`.
- Estilos `ps1`, `ps2`, `stylized_3d`, `low_poly` e `claymation`.

As dependências ficam em `out/deps/` (fora do git). Rode `node scripts/dependencies.mjs` uma vez, com rede; depois a exportação
funciona sem rede. O render de vídeo não usa esta pasta: ele lê os pacotes prontos em `remotion_studio/public/packs`.

Exportar depois de mudar um tema ou estilo: `python -m core.video_factory.packsmith_bridge`.
