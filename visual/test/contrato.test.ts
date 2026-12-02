// Contrato do grafo no lado TypeScript: fixtures compartilhadas quando dentro do monorepo, e portátil sozinho.
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { carregarVitrine } from "../src/dados.ts";
import { candidatas, canonico, ler, validar, type ErroGrafo, type Grafo } from "../src/grafo.ts";

const RAIZ_VISUAL = fileURLToPath(new URL("../", import.meta.url));
const RAIZ = fileURLToPath(new URL("../../", import.meta.url));
const FIXTURES = `${RAIZ}motor/schema/fixtures/`;
const TEM_MONOREPO = existsSync(`${FIXTURES}expected.json`);

const errosDe = (bruto: Uint8Array | string): ErroGrafo[] => {
  const { documento, erros } = ler(bruto);
  return erros.length ? erros : validar(documento);
};
const pares = (erros: ErroGrafo[]) => [...new Set(erros.map((e) => JSON.stringify([e.codigo, e.caminho])))].sort();

const GRAFO_PORTATIL = JSON.stringify({
  format: "picking-graph",
  version: "2.0",
  meta: { name: "Portátil", geometry: "synthetic" },
  nodes: [
    { id: "H0", x: 0, y: 0 },
    { id: "H1", x: 3000, y: 0 },
    { id: "F1", x: 3000, y: 5000 },
  ],
  edges: [
    { id: "X1", kind: "cross", from: "H0", to: "H1", direction: "both", lengthMm: 3000 },
    { id: "A1", kind: "aisle", from: "H1", to: "F1", direction: "both", lengthMm: 5000 },
  ],
  containerTypes: [{ id: "rack", lengthMm: 2000, depthMm: 1000, capacity: { PALLET: { bins: 1, binSize: 3 } } }],
  containers: [{
    id: "A1-01", type: "rack", area: "estantes", x: 2000, y: 0, rotation: 90,
    access: [{ edge: "A1" }], side: "single", number: 1,
  }],
  areas: [{ id: "estantes", fill: "rack-first-fit" }],
  route: { policy: "serpentine", entry: "H0", exit: "H1", aisles: ["A1"], crossings: ["X1"], lastAisleEven: false },
});

describe("contrato portátil (funciona fora do monorepo)", () => {
  it("valida e canoniza grafo mínimo embutido", () => {
    const { documento, erros } = ler(GRAFO_PORTATIL);
    expect(erros).toEqual([]);
    expect(validar(documento)).toEqual([]);
    const texto = canonico(documento);
    expect(canonico(ler(texto).documento)).toBe(texto);
  });

  it.each([
    ["bytes que não são UTF-8", new Uint8Array([0xff, 0xfe, 0x00])],
    ["surrogate solto", '{"a": "\\ud800"}'],
    ["aninhado demais", "[".repeat(100000)],
    ["infinito", '{"a": -Infinity}'],
  ])("entrada hostil (%s) vira json.invalid", (_, bruto) => {
    expect(pares(errosDe(bruto))).toEqual([JSON.stringify(["json.invalid", ""])]);
  });

  it.each([null, 3, "texto", [], {}, { format: "picking-graph", version: 2 }])("%j só gera erros de schema", (documento) => {
    const erros = validar(documento);
    expect(erros.length).toBeGreaterThan(0);
    expect(erros.every((e) => e.codigo.startsWith("schema."))).toBe(true);
  });

  it.each(["1.0", "1.5", "3.0"])("recusa versão maior %s com mensagem clara apontando 2.x", (versao) => {
    const erros = validar({ format: "picking-graph", version: versao });
    expect(pares(erros)).toEqual([JSON.stringify(["version.unsupported", "/version"])]);
    expect(erros[0]!.mensagem).toContain(versao);
    expect(erros[0]!.mensagem).toContain("2.x");
  });

  it("candidatas na ordem da combinação com repetição", () => {
    const posicoes = [2, 3, 4, 5].map((a) => ({ id: `A${a}` }));
    const documento = { placement: { ports: ["P1", "P2"], maxPerPosition: 2, positions: posicoes } };
    const todas = candidatas(documento);
    expect(todas.length).toBe(10);
    expect(todas[0]).toEqual(["A2", "A2"]);
    expect(todas[1]).toEqual(["A2", "A3"]);
    expect(todas[9]).toEqual(["A5", "A5"]);
    documento.placement.maxPerPosition = 1;
    expect(candidatas(documento).length).toBe(6);
    expect(candidatas({})).toEqual([[]]);
  });
});

if (TEM_MONOREPO) {
  const nomes = (pasta: string) => readdirSync(FIXTURES + pasta).filter((n) => n.endsWith(".json")).sort();
  const bytes = (caminho: string) => readFileSync(caminho);
  const esperado: Record<string, [string, string][]> = JSON.parse(readFileSync(`${FIXTURES}expected.json`, "utf-8"));

  describe("fixtures válidas", () => {
    it.each(nomes("valid"))("%s passa e é regravada com os mesmos bytes", (nome) => {
      const bruto = bytes(`${FIXTURES}valid/${nome}`);
      expect(errosDe(bruto)).toEqual([]);
      expect(canonico(ler(bruto).documento)).toBe(bruto.toString("utf-8"));
    });
  });

  describe("layouts do galpão padrão", () => {
    it.each(["corredores", "corredores_transversal", "pequeno"])(
      "%s é válido e é regravado com os mesmos bytes",
      (nome) => {
        const bruto = bytes(`${RAIZ}galpoes/padrao/layouts/${nome}/layout.json`);
        expect(errosDe(bruto)).toEqual([]);
        expect(canonico(ler(bruto).documento)).toBe(bruto.toString("utf-8"));
      },
    );

    it.each(["corredores", "corredores_transversal"])(
      "vitrine.json de %s confere com o layout e traz containers_ingenuo e meta",
      (nome) => {
        const layout = JSON.parse(readFileSync(`${RAIZ}galpoes/padrao/layouts/${nome}/layout.json`, "utf-8")) as Grafo;
        const vitBruta = JSON.parse(readFileSync(`${RAIZ}galpoes/padrao/layouts/${nome}/vitrine.json`, "utf-8"));
        const v = carregarVitrine(layout, vitBruta);
        expect(v.pedidos.length).toBe(30);
        expect(v.containers_ingenuo).toBeDefined();
        expect(Object.keys(v.containers_ingenuo!)).toEqual(Object.keys(v.containers));
        expect(v.meta?.total_pedidos).toBe(20000);
      },
    );
  });

  describe("fixtures inválidas", () => {
    it("cada uma tem o seu esperado", () => {
      expect(nomes("invalid").map((n) => n.replace(".json", ""))).toEqual(Object.keys(esperado).sort());
    });

    it.each(nomes("invalid"))("%s dá exatamente os erros esperados", (nome) => {
      const erros = errosDe(bytes(`${FIXTURES}invalid/${nome}`));
      expect(pares(erros)).toEqual(esperado[nome.replace(".json", "")]!.map((p) => JSON.stringify(p)).sort());
      expect(erros.every((e) => e.mensagem.length > 0)).toBe(true);
    });
  });

  describe("leitura e forma canônica (fixtures)", () => {
    const minimo = readFileSync(`${FIXTURES}valid/minimo.json`, "utf-8");

    it("a ordem das chaves não muda a forma canônica", () => {
      const inverter = (v: unknown): unknown =>
        Array.isArray(v) ? v.map(inverter)
          : v !== null && typeof v === "object"
            ? Object.fromEntries(Object.entries(v).reverse().map(([k, x]) => [k, inverter(x)]))
            : v;
      for (const nome of nomes("valid")) {
        const texto = readFileSync(`${FIXTURES}valid/${nome}`, "utf-8");
        expect(canonico(inverter(JSON.parse(texto)))).toBe(texto);
      }
    });

    it("aceita inteiro escrito com ponto e BOM", () => {
      const comPonto = minimo.replace('"x": 3000,', '"x": 3000.0,');
      expect(comPonto).not.toBe(minimo);
      expect(errosDe(comPonto)).toEqual([]);
      expect(canonico(ler(comPonto).documento)).toBe(minimo);
      expect(canonico(ler(Buffer.from(`\ufeff${minimo}`, "utf-8")).documento)).toBe(minimo);
    });

    it("preserva chaves especiais em extensões", () => {
      const texto = minimo.replace(/\n}\n$/, ',\n  "x-chaves": {\n    "10": 1,\n    "9": 2,\n    "__proto__": 3\n  }\n}\n');
      expect(errosDe(texto)).toEqual([]);
      expect(canonico(ler(texto).documento)).toBe(texto);
    });
  });

  describe("versão e sincronia do schema", () => {
    it("o schema não muda sem uma nova versão publicada", () => {
      const bruto = bytes(`${RAIZ_VISUAL}schema/graph.schema.json`);
      const versao = /^urn:picking:graph-schema:(\d+\.\d+\.\d+)$/.exec(JSON.parse(bruto.toString("utf-8")).$id)![1]!;
      const publicadas: Record<string, string> = JSON.parse(readFileSync(`${RAIZ}motor/schema/VERSIONS.json`, "utf-8"));
      expect(publicadas[versao]).toBe(createHash("sha256").update(bruto).digest("hex"));
      expect(Object.keys(publicadas).at(-1)).toBe(versao);
    });

    it("visual/schema/graph.schema.json está sincronizado com motor/schema/graph.schema.json", () => {
      const canonicoMotor = `${RAIZ}motor/schema/graph.schema.json`;
      if (existsSync(canonicoMotor)) {
        expect(readFileSync(`${RAIZ_VISUAL}schema/graph.schema.json`)).toEqual(readFileSync(canonicoMotor));
      }
    });
  });
}
