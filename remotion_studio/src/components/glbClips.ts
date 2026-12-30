/** Escolhe o clipe por índice ou nome (exato, depois parcial, sem diferenciar maiúsculas); sem correspondência, o primeiro. */
export function pickClip<T extends { name: string }>(clips: readonly T[] | undefined, wanted?: string | number): T | null {
  if (!clips?.length) return null;
  if (typeof wanted === 'number') return clips[Math.trunc(wanted)] ?? clips[0];
  const name = wanted?.trim().toLowerCase();
  if (!name) return clips[0];
  return clips.find((c) => c.name.toLowerCase() === name) ?? clips.find((c) => c.name.toLowerCase().includes(name)) ?? clips[0];
}
