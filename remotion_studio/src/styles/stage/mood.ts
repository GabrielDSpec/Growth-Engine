const REACTIONS: Record<string, string> = { panic: 'scared', shock: 'surprised', fall: 'surprised', collapse: 'sad', injured_crouch: 'sad' };
const MOODS: Record<string, string> = { hug_cling: 'happy', celebrate: 'happy', wave: 'happy', look_down: 'surprised', step_back: 'scared', run_to: 'surprised', think: 'thinking', listen_closely: 'thinking', inspect_prop: 'thinking' };

/** Expressão do instante: a reação de uma ação forte, senão a do roteiro, senão a que combina com a ação. */
export const moodOf = (acting: string, expression?: string): string => REACTIONS[acting] || expression || MOODS[acting] || 'neutral';
