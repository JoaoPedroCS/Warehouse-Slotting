import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { carregarVitrine } from "../src/dados.ts";
import type { Grafo } from "../src/grafo.ts";
import { canonico } from "../src/grafo.ts";
import { comprimento } from "../src/percurso.ts";
import { sha256 } from "../src/sha256.ts";

const PASTA = fileURLToPath(new URL("../../warehouses/default/layouts/aisles/", import.meta.url));
const layout = JSON.parse(readFileSync(`${PASTA}layout.json`, "utf-8")) as Grafo;
const bruto = JSON.parse(readFileSync(`${PASTA}vitrine.json`, "utf-8"));

describe("sha256", () => {
  it("bate com o do Node", () => {
    for (const t of ["", "abc", "Galpão — ação", "x".repeat(55), "y".repeat(56), "z".repeat(64), "w".repeat(1000)])
      expect(sha256(t)).toBe(createHash("sha256").update(t, "utf-8").digest("hex"));
  });
});

describe("carregarVitrine", () => {
  it("aceita os arquivos reais do galpão padrão", () => {
    const v = carregarVitrine(layout, bruto);
    expect(v.pedidos).toHaveLength(30);
    expect(v.layout.sha256).toBe(sha256(canonico(layout)));
    for (const p of v.pedidos)
      for (const modo of [p.final, p.ingenuo]) expect(Math.round(comprimento(modo.pontos)) + modo.custo_fixo_mm).toBe(modo.distancia_mm);
  });

  it("recusa layout de outro nome ou alterado", () => {
    expect(() => carregarVitrine({ ...layout, meta: { ...layout.meta, name: "Outro" } }, bruto)).toThrow(/não de "Outro"/);
    const alterado = structuredClone(layout);
    alterado.containers[0]!.x += 1;
    expect(() => carregarVitrine(alterado, bruto)).toThrow(/sha256/);
  });

  it("recusa container que não existe no layout", () => {
    const ruim = structuredClone(bruto);
    ruim.pedidos[0].final.paradas[0].container = "NAO-EXISTE";
    expect(() => carregarVitrine(layout, ruim)).toThrow(/NAO-EXISTE/);
  });

  it("recusa percurso que não soma a distância do motor", () => {
    const ruim = structuredClone(bruto);
    ruim.pedidos[2].ingenuo.distancia_mm += 1;
    expect(() => carregarVitrine(layout, ruim)).toThrow(/não somam/);
  });
});
