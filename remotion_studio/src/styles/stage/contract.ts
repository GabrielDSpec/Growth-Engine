// Mesmos ids de `core/video_factory/stage_contract.py`; um teste compara as duas listas.
export const STAGE_WORLDS = ['street', 'room', 'xray_dark', 'split_diagram', 'dark_reveal', 'studio_paper'] as const;
/** Cenários montados com pacotes do Packsmith (`stage3d/packs`); no 2D têm versão desenhada. */
export const PACK_WORLDS = ['nocturnal_alley', 'retro_bedroom', 'dim_corridor'] as const;
export const STAGE_ACTIONS = [
  'idle', 'walk_to', 'run_to', 'step_back', 'hug_cling', 'panic', 'wave', 'point',
  'look_down', 'shock', 'toss_prop', 'shower', 'explain', 'celebrate', 'fall',
] as const;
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
