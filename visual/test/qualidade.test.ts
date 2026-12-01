import { describe, expect, it } from "vitest";
import { PERFIS, decidirAdaptacao, escolherPerfil, perfilDaUrl, proximoPerfil } from "../src/qualidade.ts";

const base = { dpr: 1, toque: false };

describe("escolherPerfil", () => {
  it("PC bom → alto", () => {
    expect(escolherPerfil({ ...base, nucleos: 8, memoriaGb: 8 })).toBe("alto");
    expect(escolherPerfil(base)).toBe("alto"); // sem sinais (Safari/Firefox): confia no FPS medido depois
  });
  it("hardware fraco → baixo", () => {
    expect(escolherPerfil({ ...base, nucleos: 2 })).toBe("baixo");
    expect(escolherPerfil({ ...base, memoriaGb: 2 })).toBe("baixo");
  });
  it("PC intermediário → médio", () => {
    expect(escolherPerfil({ ...base, nucleos: 4, memoriaGb: 8 })).toBe("medio");
  });
  it("celular: médio se for bom, baixo se for de entrada", () => {
    expect(escolherPerfil({ dpr: 3, toque: true, nucleos: 8, memoriaGb: 8 })).toBe("medio");
    expect(escolherPerfil({ dpr: 3, toque: true, nucleos: 4, memoriaGb: 4 })).toBe("baixo");
    expect(escolherPerfil({ dpr: 2, toque: true })).toBe("medio");
  });
  it("tela de densidade muito alta sem outros sinais → médio", () => {
    expect(escolherPerfil({ dpr: 3, toque: false })).toBe("medio");
  });
});

describe("perfilDaUrl", () => {
  it("lê ?q=", () => {
    expect(perfilDaUrl("?q=baixo")).toBe("baixo");
    expect(perfilDaUrl("?x=1&q=alto")).toBe("alto");
    expect(perfilDaUrl("?q=medio")).toBe("medio");
  });
  it("ignora o que não conhece", () => {
    expect(perfilDaUrl("?q=ultra")).toBeNull();
    expect(perfilDaUrl("")).toBeNull();
    expect(perfilDaUrl("?q=auto")).toBeNull();
  });
});

describe("perfis", () => {
  it("cada perfil é mais barato que o anterior", () => {
    expect(PERFIS.alto.pixelRatioMax).toBeGreaterThan(PERFIS.medio.pixelRatioMax);
    expect(PERFIS.medio.pixelRatioMax).toBeGreaterThanOrEqual(PERFIS.baixo.pixelRatioMax);
    expect(PERFIS.alto.sombraMapa).toBeGreaterThan(PERFIS.medio.sombraMapa);
    expect(PERFIS.baixo.sombra).toBe(false);
    expect(PERFIS.baixo.antialias).toBe(false);
    expect(PERFIS.alto.fpsAlvo).toBeGreaterThan(PERFIS.baixo.fpsAlvo);
  });
  it("o perfil alto é a aparência original", () => {
    expect(PERFIS.alto).toMatchObject({ pixelRatioMax: 2, antialias: true, sombra: true, sombraMapa: 2048, blurPx: 16, reflexos: true, sombraACada: 1 });
  });
});

describe("proximoPerfil", () => {
  it("desce um degrau por vez e para no baixo", () => {
    expect(proximoPerfil("alto")).toBe("medio");
    expect(proximoPerfil("medio")).toBe("baixo");
    expect(proximoPerfil("baixo")).toBe("baixo");
  });
});

describe("decidirAdaptacao", () => {
  const serie = (ms: number, n = 120) => Array.from({ length: n }, () => ms);
  it("mantém com FPS bom", () => {
    expect(decidirAdaptacao(serie(1000 / 60), 60)).toBe("manter");
  });
  it("desce quando a média passa muito do orçamento", () => {
    expect(decidirAdaptacao(serie(1000 / 25), 60)).toBe("descer");
  });
  it("não decide com poucas amostras", () => {
    expect(decidirAdaptacao(serie(100, 10), 60)).toBe("manter");
  });
  it("um engasgo isolado não faz descer (mediana)", () => {
    const s = serie(1000 / 60);
    s[10] = 400;
    s[50] = 400;
    expect(decidirAdaptacao(s, 60)).toBe("manter");
  });
  it("o alvo de 30 fps tolera quadros de 33 ms", () => {
    expect(decidirAdaptacao(serie(1000 / 30), 30)).toBe("manter");
    expect(decidirAdaptacao(serie(1000 / 15), 30)).toBe("descer");
  });
});
