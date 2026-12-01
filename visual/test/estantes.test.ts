import { readFileSync } from "node:fs";
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { retanguloDe } from "../src/cena.ts";
import type { Vitrine } from "../src/dados.ts";
import { alturaDeColeta, configDaEstante, criarEstantes, estiloDaClasse } from "../src/estantes.ts";
import type { Grafo, TipoContainer } from "../src/grafo.ts";

const tipoPadrao: TipoContainer = {
  id: "rack",
  lengthMm: 2700,
  depthMm: 1000,
  capacity: {
    PRATELEIRA: { bins: 4, binSize: 10 },
    PALLET: { bins: 3, binSize: 3 },
    ESCANINHO: { bins: 4, binSize: 20 },
  },
};

describe("estantes por tipo de produto", () => {
  it("mapeia cada classe de produto para o estilo correto", () => {
    expect(estiloDaClasse("PRATELEIRA")).toBe("prateleira");
    expect(estiloDaClasse("PALLET")).toBe("pallet");
    expect(estiloDaClasse("ESCANINHO")).toBe("escaninho");
    expect(estiloDaClasse(null)).toBe("vazia");
    expect(estiloDaClasse(undefined)).toBe("vazia");
  });

  it("define geometrias distintas para prateleira, porta-pallets e escaninho", () => {
    const prat = configDaEstante({ classe: "PRATELEIRA", penetracao: 10, posicoes: 40, usadas: 40, skus: [] }, tipoPadrao);
    const pal = configDaEstante({ classe: "PALLET", penetracao: 10, posicoes: 9, usadas: 9, skus: [] }, tipoPadrao);
    const esc = configDaEstante({ classe: "ESCANINHO", penetracao: 10, posicoes: 80, usadas: 80, skus: [] }, tipoPadrao);

    expect(pal.altura).toBeGreaterThan(prat.altura);
    expect(pal.base).toBe(0);
    expect(pal.bins).toBe(3);
    expect(prat.bins).toBe(4);
    expect(esc.bins).toBe(4);
    expect(alturaDeColeta(pal, 1)).toBeGreaterThan(alturaDeColeta(prat, 1));
  });

  it("constrói estantes do layout real com coleta, ocultação e mapa de calor", () => {
    const layout = JSON.parse(readFileSync(new URL("../../galpoes/padrao/layouts/corredores/layout.json", import.meta.url), "utf8")) as Grafo;
    const vitrine = JSON.parse(readFileSync(new URL("../../galpoes/padrao/layouts/corredores/vitrine.json", import.meta.url), "utf8")) as Vitrine;

    const tipos = new Map(layout.containerTypes.map((t) => [t.id, t]));
    const retangulos = new Map(layout.containers.map((c) => [c.id, retanguloDe(c, tipos.get(c.type)!)]));
    const scene = new THREE.Scene();

    const estantes = criarEstantes(scene, layout, vitrine, retangulos, tipos);

    const instanced = scene.children.filter((o): o is THREE.InstancedMesh => o instanceof THREE.InstancedMesh);
    // montantes, longarinas, pisos/divisórias, protetores de pallet, pallets de madeira e caixas
    expect(instanced.length).toBe(6);

    // Verifica que existe caixa coletável em cada tipo de estante ocupada
    const umDeCada = (classe: string) => layout.containers.find((c) => vitrine.containers[c.id]?.classe === classe)!;
    for (const classe of ["PRATELEIRA", "PALLET", "ESCANINHO"]) {
      const c = umDeCada(classe);
      const idx = estantes.pegarCaixa(c.id, 0);
      expect(idx).toBeGreaterThanOrEqual(0);
      estantes.esconderCaixa(idx);
      expect(estantes.pegarCaixa(c.id, 0)).not.toBe(idx);
      estantes.mostrarCaixa(idx);
      expect(estantes.pegarCaixa(c.id, 0)).toBe(idx);
    }

    // Mapa de calor liga e desliga sem erro
    estantes.mapaDeCalor(true);
    estantes.mapaDeCalor(false);
  });
});
