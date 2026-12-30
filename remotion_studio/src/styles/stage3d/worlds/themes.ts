import type { Mood3D } from './shared';

/** Vocabulário visual do cenário: mesma encenação, outra arquitetura, vegetação e canto das peças. */
export interface Theme {
  id: string;
  /** Raio dos cantos; 0 = quina viva. */
  r: number;
  building: 'bricks' | 'house' | 'prism' | 'puffy' | 'tower';
  tree: 'block' | 'round' | 'cone' | 'ball';
  /** Cenário aberto das cenas sem lugar definido. */
  open: 'platforms' | 'garden' | 'island' | 'meadow' | 'podium';
  /** Pinos de brinquedo em pisos e topos. */
  studs?: boolean;
  grass: string;
  road: string;
  walk: string;
  line: string;
  walls: string[];
  roofs: string[];
  window: string;
  trunk: string;
  leaves: string[];
  cloud: string;
  wallIn: string;
  floorIn: string;
  wood: string;
  sofa: string;
  accents: string[];
  /** Linhas e fundo do laboratório (raio-X e palco dividido). */
  lab: [line: string, back: string];
  moods: Record<string, Mood3D>;
}

interface Light {
  sky: string[];
  fog: string;
  fill?: string;
  bounce?: string;
  sun?: string;
  sunK?: number;
  fillK?: number;
  room: string;
  night?: string[];
}

function moodsFor({ sky, fog, fill = '#FFFFFF', bounce = '#A8A08C', sun = '#FFF2D8', sunK = 2.1, fillK = 2.3, room, night = ['#050818', '#101A3E'] }: Light): Record<string, Mood3D> {
  const day: Mood3D = { sky, fog: [fog, 15, 52], ambient: [fill, bounce, fillK], sun: [sun, sunK, 5, 8, 7] };
  return {
    street: day,
    studio_paper: { ...day, sun: [sun, sunK, -5, 8, 7] },
    room: { sky: [room, room], fog: [room, 16, 44], ambient: ['#FFF6EA', '#A08C7C', fillK], sun: [sun, sunK * 0.9, -4, 7, 7] },
    xray_dark: { sky: ['#020814', '#061D33'], fog: ['#04121F', 8, 22], ambient: ['#9BE4FF', '#0B2740', 1.5], sun: ['#7FDBFF', 0.8, 2, 5, 4] },
    split_diagram: { sky: ['#0E1830', '#1A2B4C'], fog: ['#0E1830', 10, 26], ambient: ['#F4F0FF', '#4A4668', 1.9], sun: ['#FFFFFF', 1.7, 3, 6, 6] },
    dark_reveal: { sky: night, fog: [night[0], 8, 30], ambient: ['#7C8CD8', '#10142A', 0.8], sun: ['#93A8F0', 0.6, -4, 6, 4] },
  };
}

export const THEMES: Record<string, Theme> = {
  toy: {
    id: 'toy', r: 0.07, building: 'bricks', tree: 'block', open: 'platforms', studs: true,
    grass: '#4CC94A', road: '#5B616E', walk: '#C9CED6', line: '#FFFFFF', walls: ['#FF4B3E', '#2E8BFF', '#FFC83D', '#A65BFF'], roofs: ['#FFFFFF', '#FFC83D', '#FF4B3E', '#2BD0C0'], window: '#9BE3FF',
    trunk: '#9A5B2E', leaves: ['#2FB344', '#37C24F'], cloud: '#FFFFFF', wallIn: '#8FD0FF', floorIn: '#E9A64F', wood: '#B8692F', sofa: '#FF4B3E', accents: ['#FF4B3E', '#FFC83D', '#2E8BFF', '#2BD0C0'],
    lab: ['#2E9FD0', '#0A1A30'], moods: moodsFor({ sky: ['#2F9BFF', '#7CC8FF', '#CDEBFF'], fog: '#A9DAFF', room: '#8FD0FF' }),
  },
  brick: {
    id: 'brick', r: 0.04, building: 'bricks', tree: 'round', open: 'platforms', studs: true,
    grass: '#2E9B4B', road: '#8C9299', walk: '#D8D3C4', line: '#FFFFFF', walls: ['#D62828', '#1D70B8', '#F2F2EE', '#D62828'], roofs: ['#1D2A3A', '#D62828', '#1D70B8', '#6B7075'], window: '#BFE8FF',
    trunk: '#6E3F20', leaves: ['#1F8A3D', '#58B84A'], cloud: '#FFFFFF', wallIn: '#F2E6C4', floorIn: '#C9A26A', wood: '#8A5428', sofa: '#1D70B8', accents: ['#D62828', '#1D70B8', '#FFD23F', '#F28C28'],
    lab: ['#2E9FD0', '#0A1A30'], moods: moodsFor({ sky: ['#F4B73E', '#F4D35E', '#FFF0B8'], fog: '#F9DE8A', room: '#F2E6C4', bounce: '#B9A070' }),
  },
  home: {
    id: 'home', r: 0.05, building: 'house', tree: 'round', open: 'garden',
    grass: '#8CC868', road: '#7D8790', walk: '#E8DFCF', line: '#F6F1E4', walls: ['#F3E3C8', '#BFD9E6', '#F0C7B4', '#D5E3C4'], roofs: ['#8C5A4A', '#4F6A86', '#A3543F', '#5D7355'], window: '#FFE7A8',
    trunk: '#8A6446', leaves: ['#5FA84E', '#7CC05F'], cloud: '#FFFFFF', wallIn: '#F2E2C9', floorIn: '#C98F5A', wood: '#A9713F', sofa: '#3F8F86', accents: ['#38C95C', '#2F7CF6', '#F2A33C', '#E46A6A'],
    lab: ['#3FBFA0', '#0A2428'], moods: moodsFor({ sky: ['#6EC6E8', '#BFE3D0', '#FFF3D6'], fog: '#D3EBDD', room: '#F2E2C9', sun: '#FFE3B4', bounce: '#B79E7C' }),
  },
  facet: {
    id: 'facet', r: 0, building: 'prism', tree: 'cone', open: 'island',
    grass: '#58C27D', road: '#E8C98C', walk: '#F3DDAE', line: '#FFF6DC', walls: ['#FF8A3D', '#FFD166', '#EF5D60', '#4FC3C7'], roofs: ['#7B3FA0', '#EF5D60', '#2C6E9B', '#FF8A3D'], window: '#FFF1B8',
    trunk: '#9B5B3C', leaves: ['#2F9E6E', '#46B97F', '#8FD14F'], cloud: '#FFFFFF', wallIn: '#F7C98B', floorIn: '#C97B4A', wood: '#9B5B3C', sofa: '#EF5D60', accents: ['#FF8A3D', '#EF5D60', '#FFD166', '#7B3FA0'],
    lab: ['#4FC3C7', '#0B1F38'], moods: moodsFor({ sky: ['#4DB6E8', '#8FD8F5', '#FFE9C2'], fog: '#BDE8F2', room: '#F7C98B', bounce: '#6FA98A', night: ['#120B33', '#2B1B63'] }),
  },
  clay: {
    id: 'clay', r: 0.22, building: 'puffy', tree: 'ball', open: 'meadow',
    grass: '#8DBB6A', road: '#D9A679', walk: '#F0CFAE', line: '#FFF1E4', walls: ['#E4572E', '#F2B263', '#5C9E6B', '#6C9BC4'], roofs: ['#8A4B34', '#C4452A', '#F3E3CF', '#8A4B34'], window: '#FFF1C9',
    trunk: '#8A5B40', leaves: ['#5C9E6B', '#79B36F'], cloud: '#FFF7EF', wallIn: '#F1C6A4', floorIn: '#B77B52', wood: '#8F5836', sofa: '#5C9E6B', accents: ['#E4572E', '#F2B263', '#5C9E6B', '#6C9BC4'],
    lab: ['#4C8FA6', '#12202C'], moods: moodsFor({ sky: ['#E9A77E', '#F3C9A8', '#FFE9D2'], fog: '#F5D3B6', room: '#F1C6A4', sun: '#FFE0BC', bounce: '#B98B70' }),
  },
  stylized: {
    id: 'stylized', r: 0.26, building: 'puffy', tree: 'ball', open: 'meadow',
    grass: '#6BCB4F', road: '#7D93DC', walk: '#F6D9A8', line: '#FFF3D0', walls: ['#FF7A59', '#FFC24B', '#38B6C9', '#F46EA0'], roofs: ['#4B55C8', '#E94F64', '#FFB03A', '#5A3FB0'], window: '#BDF0FF',
    trunk: '#A0643E', leaves: ['#45C873', '#6FDC7E', '#35BFA0'], cloud: '#FFFFFF', wallIn: '#7FC9D8', floorIn: '#E0A063', wood: '#B5713F', sofa: '#F2647C', accents: ['#FF7A59', '#FFC24B', '#38B6C9', '#8B6CF0'],
    lab: ['#4C8FF0', '#0D1838'], moods: moodsFor({ sky: ['#2C8DF0', '#79C8FA', '#FFE6C4'], fog: '#A9D9F5', fill: '#BFDCFF', bounce: '#E6C2A6', sun: '#FFDCA6', sunK: 3, fillK: 2.2, room: '#7FC9D8', night: ['#0B0A2E', '#28206B'] }),
  },
  glass: {
    id: 'glass', r: 0.12, building: 'tower', tree: 'ball', open: 'podium',
    grass: '#A9C6D2', road: '#8FAEBE', walk: '#C6D9E2', line: '#FFFFFF', walls: ['#7FD3DE', '#B9DCEB', '#FFD0B0', '#A5C4E8'], roofs: ['#12A6B8', '#FF9F68', '#7FA8C4', '#12A6B8'], window: '#FFFFFF',
    trunk: '#A9C0CC', leaves: ['#5CC7C0', '#8FDCD0'], cloud: '#FFFFFF', wallIn: '#E3EEF4', floorIn: '#D3E1E8', wood: '#B8CBD5', sofa: '#7FD3DE', accents: ['#12A6B8', '#FF9F68', '#7FD3DE', '#C9A6F0'],
    lab: ['#3FB6D8', '#081E30'], moods: moodsFor({ sky: ['#8FB9CE', '#BCD6E2', '#E4EFF4'], fog: '#C4DAE5', bounce: '#A9C0CC', sun: '#FFFFFF', sunK: 1.7, fillK: 1.7, room: '#CFE0E9', night: ['#061420', '#12364A'] }),
  },
  studio: {
    id: 'studio', r: 0.12, building: 'puffy', tree: 'ball', open: 'podium',
    grass: '#E3EAF1', road: '#DCE5EE', walk: '#F4F7FA', line: '#FFFFFF', walls: ['#F7FAFC', '#E6EDF4'], roofs: ['#D5E0EA', '#C6D5E3'], window: '#CFE6F6',
    trunk: '#D9E2EA', leaves: ['#EDF3F8', '#E2EBF3'], cloud: '#FFFFFF', wallIn: '#EDF2F6', floorIn: '#E3EAF1', wood: '#E6EDF3', sofa: '#FFFFFF', accents: ['#FF6A5E', '#7FC4FF', '#FFFFFF', '#FFC46B'],
    lab: ['#27466B', '#0D1829'], moods: moodsFor({ sky: ['#C9D9E8', '#E4ECF4'], fog: '#E4ECF4', room: '#E9F2F4' }),
  },
  holo: {
    id: 'holo', r: 0, building: 'tower', tree: 'cone', open: 'podium',
    grass: '#0B3348', road: '#0A2A3E', walk: '#1B6A8A', line: '#8FF0FF', walls: ['#2FB8DC', '#3FA0F0', '#2FB8DC', '#54D6C8'], roofs: ['#3FA0F0', '#2FB8DC', '#54D6C8', '#3FA0F0'], window: '#BFF6FF',
    trunk: '#2FB8DC', leaves: ['#35D0C0', '#2FB8DC'], cloud: '#1F6C8C', wallIn: '#15506E', floorIn: '#0E3A52', wood: '#2F8FB8', sofa: '#2FB8DC', accents: ['#2FE0FF', '#FFB454', '#54D6C8', '#7FA8FF'],
    lab: ['#1FA0C8', '#03121E'],
    moods: Object.fromEntries(['street', 'room', 'xray_dark', 'split_diagram', 'dark_reveal', 'studio_paper'].map((world) => [world, { sky: ['#020A14', '#062638', '#04141F'], fog: ['#041624', 9, 34], ambient: ['#FFFFFF', '#3A5A70', 1.7], sun: ['#FFFFFF', 1.6, 4, 7, 6] } as Mood3D])),
  },
  scan: {
    id: 'scan', r: 0, building: 'prism', tree: 'cone', open: 'island',
    grass: '#3E8C78', road: '#4A6A8C', walk: '#6C8FB0', line: '#CFE8FF', walls: ['#4DB8FF', '#7FD0FF', '#FFC457', '#5F8FD0'], roofs: ['#FFC457', '#4DB8FF', '#FFC457', '#7FD0FF'], window: '#FFE7B0',
    trunk: '#8C7A54', leaves: ['#4FD0A0', '#7FE0B0'], cloud: '#4A6E94', wallIn: '#4A78A8', floorIn: '#4A6A8C', wood: '#A08850', sofa: '#4DB8FF', accents: ['#4DB8FF', '#FFC457', '#7FD0FF', '#FFC457'],
    lab: ['#4DB8FF', '#02060F'],
    moods: Object.fromEntries(['street', 'room', 'xray_dark', 'split_diagram', 'dark_reveal', 'studio_paper'].map((world) => [world, { sky: ['#02060F', '#04101F'], fog: ['#02060F', 12, 40], ambient: ['#FFFFFF', '#3A4A66', 1.9], sun: ['#FFFFFF', 1.8, 4, 7, 6] } as Mood3D])),
  },
};
