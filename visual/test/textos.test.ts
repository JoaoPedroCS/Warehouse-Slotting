import { afterEach, describe, expect, it } from "vitest";
import { TEXTOS, definirIdioma, idiomaInicial, numero, t } from "../src/textos.ts";

afterEach(() => definirIdioma("pt"));

describe("textos", () => {
  it("português e inglês têm exatamente as mesmas chaves, todas preenchidas", () => {
    expect(Object.keys(TEXTOS.en).sort()).toEqual(Object.keys(TEXTOS.pt).sort());
    for (const idioma of [TEXTOS.pt, TEXTOS.en]) for (const v of Object.values(idioma)) expect(v.trim()).not.toBe("");
  });
  it("os marcadores {n} existem nos dois idiomas", () => {
    for (const k of Object.keys(TEXTOS.pt) as (keyof typeof TEXTOS.pt)[])
      expect(TEXTOS.en[k].match(/\{\d\}/g)?.sort()).toEqual(TEXTOS.pt[k].match(/\{\d\}/g)?.sort());
  });
  it("o idioma inicial segue a preferência do navegador, com português de padrão", () => {
    expect(idiomaInicial(["en-US", "pt-BR"])).toBe("en");
    expect(idiomaInicial(["pt-BR", "en"])).toBe("pt");
    expect(idiomaInicial(["fr-FR", "en-GB"])).toBe("en");
    expect(idiomaInicial(["fr-FR"])).toBe("en");
    expect(idiomaInicial([])).toBe("en");
  });
  it("troca o idioma, os argumentos e o formato dos números", () => {
    expect(t("robo", 3)).toBe("Robô 3");
    expect(numero(1234.56)).toBe("1.234,6");
    definirIdioma("en");
    expect(t("robo", 3)).toBe("Robot 3");
    expect(t("disputaResumo", 12.3, 100, 87.7)).toBe("−12.3% walking on this order: 100 m → 87.7 m");
    expect(numero(1234.56)).toBe("1,234.6");
  });
});
