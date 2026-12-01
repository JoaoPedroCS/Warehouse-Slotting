// Painel de desempenho (`?perf=1`): FPS, tempo de quadro, draw calls e perfil em vigor.
export interface ResumoQuadros {
  fps: number;
  medianaMs: number;
  p95Ms: number;
}

/** Resume uma janela de tempos de quadro (ms). Janela vazia dá zeros. */
export function resumir(amostrasMs: readonly number[]): ResumoQuadros {
  if (!amostrasMs.length) return { fps: 0, medianaMs: 0, p95Ms: 0 };
  const o = [...amostrasMs].sort((a, b) => a - b);
  const mediana = o[Math.floor(o.length / 2)]!;
  const p95 = o[Math.min(o.length - 1, Math.floor(o.length * 0.95))]!;
  const media = o.reduce((s, x) => s + x, 0) / o.length;
  return { fps: 1000 / media, medianaMs: mediana, p95Ms: p95 };
}

export function criarPainelPerf(pai: HTMLElement) {
  const el = document.createElement("pre");
  el.id = "perf";
  pai.append(el);
  return (r: ResumoQuadros, extra: { chamadas: number; triangulos: number; perfil: string; pixelRatio: number }) => {
    el.textContent =
      `${r.fps.toFixed(0)} fps · mediana ${r.medianaMs.toFixed(1)} ms · p95 ${r.p95Ms.toFixed(1)} ms\n` +
      `${extra.chamadas} draw calls · ${(extra.triangulos / 1000).toFixed(0)}k triângulos\n` +
      `perfil ${extra.perfil} · pixel ratio ${extra.pixelRatio}`;
  };
}
