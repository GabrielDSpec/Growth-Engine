import raw from '../../../core/video_factory/style_registry.json';
import type { FamilyId, StyleDefinition } from './types';

// O mesmo arquivo é lido pelo backend (`core/video_factory/style_registry.py`): uma única fonte de estilos.
const registry = raw as unknown as {
  version: string;
  default_style: string;
  families: { id: FamilyId; nome: string; descricao: string }[];
  styles: Record<string, Omit<StyleDefinition, 'id'>>;
};

export const DEFAULT_STYLE_ID = registry.default_style;
export const STYLE_FAMILIES = registry.families;

export function resolveStyle(styleId?: string): StyleDefinition {
  const id = styleId && registry.styles[styleId] ? styleId : DEFAULT_STYLE_ID;
  return { id, ...registry.styles[id] };
}
