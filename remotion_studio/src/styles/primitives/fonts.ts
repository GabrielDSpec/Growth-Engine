import { useEffect, useState } from 'react';
import { cancelRender, continueRender, delayRender, staticFile } from 'remotion';

// Fontes SIL OFL versionadas em `public/fonts`: o render não depende de rede nem de fontes do sistema.
const FILES: Record<string, string> = {
  'Archivo Black': 'archivo-black-400.woff2',
  Inter: 'inter-600.woff2',
  'Inter Tight': 'inter-tight-800.woff2',
  'JetBrains Mono': 'jetbrains-mono-500.woff2',
  Montserrat: 'montserrat-800.woff2',
  Newsreader: 'newsreader-500.woff2',
  'Patrick Hand': 'patrick-hand-400.woff2',
  'Pixelify Sans': 'pixelify-sans-700.woff2',
  Poppins: 'poppins-500.woff2',
};

const loading = new Map<string, Promise<void>>();

function loadFont(family: string): Promise<void> {
  const file = FILES[family];
  if (!file) return Promise.resolve();
  let task = loading.get(family);
  if (!task) {
    const face = new FontFace(`VF ${family}`, `url(${staticFile(`fonts/${file}`)}) format('woff2')`);
    task = face.load().then((loaded) => {
      document.fonts.add(loaded);
    });
    loading.set(family, task);
  }
  return task;
}

export const fontStack = (family: string) => `'VF ${family}', '${family}', 'Segoe UI', 'DejaVu Sans', sans-serif`;

/** O "5" da Pixelify Sans se confunde com "8": números desses estilos usam a fonte mono. */
export const numberFont = (family: string) => (family === 'Pixelify Sans' ? 'JetBrains Mono' : family);

/** Segura o quadro até as fontes do estilo carregarem (a medição de texto depende delas). */
export function useStyleFonts(families: string[]): boolean {
  const key = families.join('|');
  const [ready, setReady] = useState(false);
  const [handle] = useState(() => delayRender(`Fontes: ${key}`));
  useEffect(() => {
    Promise.all(key.split('|').map(loadFont))
      .then(() => {
        setReady(true);
        continueRender(handle);
      })
      .catch((err) => cancelRender(err));
  }, [key, handle]);
  return ready;
}
