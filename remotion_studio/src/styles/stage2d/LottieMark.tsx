import { Lottie, type LottieAnimationData } from '@remotion/lottie';
import React, { useMemo } from 'react';
import { Freeze } from 'remotion';
import manifest from '../../../public/assets/lottie/manifest.json';
import alertPulse from '../../../public/assets/lottie/alert_pulse.json';
import attentionArrow from '../../../public/assets/lottie/attention_arrow.json';
import chatBubble from '../../../public/assets/lottie/chat_bubble.json';
import fireSpark from '../../../public/assets/lottie/fire_spark.json';
import resultCheck from '../../../public/assets/lottie/result_check.json';
import ringingPhone from '../../../public/assets/lottie/ringing_phone.json';
import soundWaves from '../../../public/assets/lottie/sound_waves.json';
import tickingClock from '../../../public/assets/lottie/ticking_clock.json';

/** Animações embutidas no pacote: nenhum download durante o render. */
const DATA: Record<string, { fr: number; op: number }> = {
  alert_pulse: alertPulse,
  attention_arrow: attentionArrow,
  chat_bubble: chatBubble,
  fire_spark: fireSpark,
  result_check: resultCheck,
  ringing_phone: ringingPhone,
  sound_waves: soundWaves,
  ticking_clock: tickingClock,
};

const ENTRIES = Object.entries(manifest.animations as Record<string, { kinds: string[]; keywords: string[] }>);

export const lottieForKind = (kind: string) => ENTRIES.find(([, entry]) => entry.kinds.includes(kind))?.[0];

/** A tarja de resultado ganha o visto; qualquer outro alerta, o pulso. */
export function lottieForAlert(text: string): string {
  const words = text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().split(/[^a-z]+/);
  const done = ENTRIES.find(([id]) => id === 'result_check')?.[1].keywords || [];
  return words.some((w) => done.includes(w)) ? 'result_check' : 'alert_pulse';
}

/** Animação Lottie dentro do SVG do palco, presa a `sec`: o mesmo quadro sai igual em qualquer render. */
export const LottieMark: React.FC<{ id: string; x: number; y: number; size: number; sec: number; opacity?: number }> = ({ id, x, y, size, sec, opacity = 1 }) => {
  // O lottie-web escreve no objeto que recebe: cada uso tem a sua cópia.
  const data = useMemo(() => structuredClone(DATA[id]), [id]);
  if (!data) return null;
  return (
    <foreignObject x={x - size / 2} y={y - size / 2} width={size} height={size} opacity={opacity} style={{ overflow: 'visible' }}>
      <Freeze frame={Math.max(0, Math.floor(sec * data.fr)) % data.op}>
        <Lottie animationData={data as unknown as LottieAnimationData} style={{ width: size, height: size }} />
      </Freeze>
    </foreignObject>
  );
};
