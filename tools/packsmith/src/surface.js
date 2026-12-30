// What a role's name says it is made of (gold, goldDark, …): how rough and how metallic, unless the
// style's materials say otherwise; any other role is matte. The kit (src/kit.js) builds materials
// with it and the studio (src/studio.js) starts its sliders from it.
const SURFACES = [
  [/^(gold|brass|bronze|copper)(?![a-z])/, { roughness: 0.35, metalness: 0.5 }],
  [/^(metal|iron|steel)(?![a-z])/, { roughness: 0.35, metalness: 0.4 }],
  [/^(glass|gem|crystal|potion|ice)(?![a-z])/, { roughness: 0.1, metalness: 0 }],
  [/^water(?![a-z])/, { roughness: 0.35, metalness: 0 }],
];
export const surface = (role) => SURFACES.find(([name]) => name.test(role))?.[1] ?? { roughness: 0.85, metalness: 0 };
