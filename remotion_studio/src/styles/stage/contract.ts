// Mesmos ids de `core/video_factory/stage_contract.py`; um teste compara as duas listas.
export const STAGE_WORLDS = ['street', 'room', 'xray_dark', 'split_diagram', 'dark_reveal', 'studio_paper'] as const;
/** Cenários montados com pacotes do Packsmith (`stage3d/packs`); no 2D têm versão desenhada. */
export const PACK_WORLDS = ['nocturnal_alley', 'retro_bedroom', 'dim_corridor'] as const;
export const STAGE_ACTIONS = [
  'idle', 'walk_to', 'run_to', 'step_back', 'hug_cling', 'panic', 'wave', 'point',
  'look_down', 'shock', 'toss_prop', 'shower', 'explain', 'celebrate', 'fall',
  'answer_phone', 'listen_closely', 'inspect_prop', 'open_door', 'kneel', 'injured_crouch', 'collapse',
] as const;
/** Ações que primeiro levam o ator até o `target_prop`. */
export const PROP_ACTIONS = ['answer_phone', 'inspect_prop', 'open_door'];
/** Partículas e luz volumétrica do palco 3D (`stage3d/Vfx3DLayer.tsx`). */
export const STAGE_VFX = ['rain', 'fog_wisps', 'sparks', 'smoke', 'fire_glow', 'dust_motes', 'snow'] as const;
/** Estados animados de um objeto (`core/video_factory/visual_asset_router.py`). */
export const STAGE_PROP_ANIMS = ['idle', 'ringing', 'flickering', 'opening', 'spinning', 'pulsing', 'swaying'] as const;
export const STAGE_SHOTS = [
  'wide', 'follow', 'zoom_punch', 'closeup', 'pan', 'split',
  'over_the_shoulder', 'shot_reverse_shot', 'low_angle', 'high_angle', 'dutch_angle', 'fixed_cam',
] as const;
export const STAGE_FX = [
  'radiation_aura', 'particles_bounce', 'beam_pierce', 'stopwatch', 'geiger_dial', 'bar_graph',
  'glowing_handprints', 'alert_banner', 'dust', 'water_drops', 'heat_target',
] as const;

export type StageWorld = (typeof STAGE_WORLDS)[number] | (typeof PACK_WORLDS)[number];
export type StageAction = (typeof STAGE_ACTIONS)[number];
export type StageShot = (typeof STAGE_SHOTS)[number];
export type StageFx = (typeof STAGE_FX)[number];
export type StageVfx = (typeof STAGE_VFX)[number];
export type PropAnim = (typeof STAGE_PROP_ANIMS)[number];

/** Caminho aceito em `stage.backdrop.image`; a mesma expressão do contrato em Python. */
export const BACKDROP_IMAGE_PATTERN = /^assets\/worlds_cache\/(?:[A-Za-z0-9_-]+\/)*[A-Za-z0-9_-]+\.(?:jpg|png|webp)$/;

/** Altura em unidades de mundo de um ator de escala 1; um bloco do estilo voxel mede 1. */
export const ACTOR_HEIGHT = 1.8;

/** Fração da largura do palco de cada posição nomeada; `off_left` e `off_right` ficam fora da tela. */
export const POSITIONS: Record<string, number> = {
  left: 0.14, center_left: 0.32, center: 0.5, center_right: 0.68, right: 0.86,
};

/** Roupa contaminada e resíduo vão para o recipiente de risco; qualquer outro objeto arremessado só cai. */
export const isWaste = (prop?: string) => !prop || prop === 'shirt' || prop === 'hazard_bag';

/** Painéis fixos na tela; os demais efeitos vivem no palco e acompanham a câmera. */
export const HUD_FX: StageFx[] = ['stopwatch', 'geiger_dial', 'bar_graph'];
