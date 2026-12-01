// Perfis de qualidade da vitrine: o `alto` é a aparência completa; `medio` e `baixo` cortam o que menos se nota.
// Lógica pura (sem DOM), testada em test/qualidade.test.ts.
export type NomePerfil = "alto" | "medio" | "baixo";

export interface Perfil {
  nome: NomePerfil;
  pixelRatioMax: number;
  antialias: boolean;
  /** Sombra projetada do sol. No baixo é desligada e entra uma sombra falsa (disco) sob os robôs. */
  sombra: boolean;
  sombraMapa: number;
  /** Só as estantes e os robôs projetam sombra (o resto, como caminhões e docas, não). */
  sombraSoEssencial: boolean;
  /** Raio do blur dos painéis do HUD (0 = fundo translúcido sem blur). */
  blurPx: number;
  /** Anisotropia máxima das texturas procedurais. */
  anisotropia: number;
  /** Reflexos de ambiente (PMREM) nos materiais; sem eles sobe a luz hemisférica para compensar. */
  reflexos: boolean;
  /** De quantos em quantos quadros o mapa de sombra é redesenhado (1 = todo quadro). */
  sombraACada: number;
  fpsAlvo: number;
  /** Intervalo entre atualizações do HUD (ms). */
  hudMs: number;
  /** Teto de subpassos da simulação por quadro. */
  subpassosMax: number;
}

export const PERFIS: Record<NomePerfil, Perfil> = {
  alto: {
    nome: "alto", pixelRatioMax: 2, antialias: true, sombra: true, sombraMapa: 2048, sombraSoEssencial: false,
    blurPx: 16, anisotropia: 4, reflexos: true, sombraACada: 1, fpsAlvo: 60, hudMs: 150, subpassosMax: 32,
  },
  medio: {
    nome: "medio", pixelRatioMax: 1.5, antialias: true, sombra: true, sombraMapa: 1024, sombraSoEssencial: true,
    blurPx: 6, anisotropia: 2, reflexos: true, sombraACada: 2, fpsAlvo: 60, hudMs: 200, subpassosMax: 12,
  },
  baixo: {
    nome: "baixo", pixelRatioMax: 1, antialias: false, sombra: false, sombraMapa: 0, sombraSoEssencial: true,
    blurPx: 0, anisotropia: 1, reflexos: false, sombraACada: 1, fpsAlvo: 30, hudMs: 250, subpassosMax: 6,
  },
};

export interface Sinais {
  dpr: number;
  toque: boolean;
  nucleos?: number;
  memoriaGb?: number;
}

/** Palpite inicial pelo hardware; o FPS medido corrige depois (ver `decidirAdaptacao`). */
export function escolherPerfil(s: Sinais): NomePerfil {
  const fraco = (s.memoriaGb !== undefined && s.memoriaGb <= 2) || (s.nucleos !== undefined && s.nucleos <= 2);
  if (fraco) return "baixo";
  const modesto = (s.memoriaGb !== undefined && s.memoriaGb <= 4) || (s.nucleos !== undefined && s.nucleos <= 4);
  if (s.toque) return modesto ? "baixo" : "medio";
  if (modesto || s.dpr >= 2.5) return "medio";
  return "alto";
}

/** `?q=alto|medio|baixo` fixa o perfil; qualquer outro valor (inclusive `auto`) devolve null. */
export function perfilDaUrl(busca: string): NomePerfil | null {
  const q = new URLSearchParams(busca).get("q");
  return q === "alto" || q === "medio" || q === "baixo" ? q : null;
}

export function proximoPerfil(atual: NomePerfil): NomePerfil {
  return atual === "alto" ? "medio" : "baixo";
}

const AMOSTRAS_MINIMAS = 90;
const TOLERANCIA = 1.45; // desce quando a mediana passa de 45% acima do orçamento (60 fps → abaixo de ~41 fps)

/** Desce de perfil se a mediana de ms/quadro estoura o orçamento do FPS alvo. Só desce: sem vaivém. */
export function decidirAdaptacao(amostrasMs: readonly number[], fpsAlvo: number): "descer" | "manter" {
  if (amostrasMs.length < AMOSTRAS_MINIMAS) return "manter";
  const ordenadas = [...amostrasMs].sort((a, b) => a - b);
  const mediana = ordenadas[Math.floor(ordenadas.length / 2)]!;
  return mediana > (1000 / fpsAlvo) * TOLERANCIA ? "descer" : "manter";
}
