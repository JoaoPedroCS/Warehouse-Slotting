// O contrato do grafo: leitura, validação e forma canônica (especificação em motor/schema/grafo.md).
// Espelha motor/picking/grafo.py; os dois rodam as fixtures de motor/schema/fixtures/. Não depende de DOM nem de Node.
import type { ValidateFunction } from "ajv";
import { Ajv2020 } from "ajv/dist/2020.js";
import esquema from "../schema/graph.schema.json" with { type: "json" };

export interface ErroGrafo {
  codigo: string;
  caminho: string; // ponteiro JSON
  mensagem: string;
}

export type Direcao = "both" | "forward";
export interface No { id: string; x: number; y: number }
export interface Aresta {
  id: string; kind: "aisle" | "cross" | "link" | "excursion"; from: string; to: string;
  direction: Direcao; lengthMm?: number; host?: string;
}
export type Capacidade = Record<string, { bins: number; binSize: number }>;
export interface TipoContainer { id: string; lengthMm: number; depthMm: number; capacity: Capacidade }
export interface Container {
  id: string; type: string; area: string; x: number; y: number; rotation: 0 | 90 | 180 | 270;
  access: { edge: string }[]; side?: "odd" | "even" | "single"; number?: number; region?: string;
}
export interface Area {
  id: string; fill: "rack-first-fit" | "bin-first-fit" | "position-next-fit";
  dispatch?: "round-robin"; regions?: string[];
}
export interface Posicao { id: string; edge: string; lengths?: { edge: string; lengthMm: number }[]; removes?: string[] }
export interface Placement {
  id: string; ports: string[]; maxPerPosition: number; positions: Posicao[]; preview: string[];
  comparisons?: { name: string; positions: string[] }[];
}
export interface Rota {
  policy: "serpentine" | "shortest"; entry: string; exit: string;
  aisles?: string[]; crossings?: string[]; lastAisleEven?: boolean;
}
export interface Grafo {
  format: "picking-graph"; version: string;
  meta: { name: string; geometry: "measured" | "synthetic"; source?: string; exportedWithErrors?: boolean };
  nodes: No[]; edges: Aresta[]; containerTypes: TipoContainer[]; containers: Container[]; areas: Area[];
  placement?: Placement; route: Rota; fixedCosts?: { id: string; skuFlag: string; costMm: number }[];
}

const VERSAO_MAIOR = 2;
const PROFUNDIDADE_MAXIMA = 100;

type Parte = string | number;
type Acusar = (codigo: string, mensagem: string, ...caminho: Parte[]) => void;
type Objeto = Record<string, unknown>;

const escapar = (p: Parte) => String(p).replaceAll("~", "~0").replaceAll("/", "~1");
const ponteiro = (...partes: Parte[]) => partes.map((p) => `/${escapar(p)}`).join("");
const ehObjeto = (v: unknown): v is Objeto => v !== null && typeof v === "object" && !Array.isArray(v);

/** Ordem por ponto de código Unicode, a mesma do `sorted` do Python. */
function compararCodigo(a: string, b: string): number {
  const x = [...a], y = [...b];
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = x[i]!.codePointAt(0)! - y[i]!.codePointAt(0)!;
    if (d !== 0) return d;
  }
  return x.length - y.length;
}

// ------------------------------------------------------------------ leitura
function problemaDeLeitura(documento: unknown): string | null {
  const pilha: [unknown, number][] = [[documento, 1]];
  while (pilha.length) {
    const [valor, nivel] = pilha.pop()!;
    if (typeof valor === "string") {
      if (!valor.isWellFormed()) return "surrogate solto em um texto";
    } else if (valor !== null && typeof valor === "object") {
      if (nivel > PROFUNDIDADE_MAXIMA) return `mais de ${PROFUNDIDADE_MAXIMA} níveis de aninhamento`;
      for (const [chave, filho] of Object.entries(valor)) {
        if (!chave.isWellFormed()) return "surrogate solto em uma chave";
        pilha.push([filho, nivel + 1]);
      }
    }
  }
  return null;
}

/** Lê texto ou bytes; não valida o conteúdo. */
export function ler(bruto: string | Uint8Array): { documento: unknown; erros: ErroGrafo[] } {
  const falha = (mensagem: string) => ({
    documento: null,
    erros: [{ codigo: "json.invalid", caminho: "", mensagem: `não é um JSON válido: ${mensagem.slice(0, 200)}` }],
  });
  try {
    const texto = typeof bruto === "string" ? bruto : new TextDecoder("utf-8", { fatal: true }).decode(bruto);
    const documento: unknown = JSON.parse(texto.replace(/^﻿/, ""));
    const problema = problemaDeLeitura(documento);
    return problema ? falha(problema) : { documento, erros: [] };
  } catch (erro) {
    return falha(erro instanceof Error ? erro.message : String(erro));
  }
}

// ------------------------------------------------------------------ versão e forma
function etapaVersao(documento: unknown): ErroGrafo[] {
  if (!ehObjeto(documento) || documento["format"] !== "picking-graph") return [];
  const versao = documento["version"];
  const achado = typeof versao === "string" ? /^([0-9]+)\.[0-9]+$/.exec(versao) : null;
  if (!achado || Number(achado[1]) === VERSAO_MAIOR) return [];
  return [{
    codigo: "version.unsupported", caminho: "/version",
    mensagem: `o arquivo é da versão ${versao}; este programa lê apenas a versão ${VERSAO_MAIOR}.x`,
  }];
}

// Compilação sob demanda: a vitrine só importa `canonico` e os tipos, e não deve pagar (nem embarcar) o ajv.
let formaCompilada: ValidateFunction | undefined;
const validarForma = (): ValidateFunction => (formaCompilada ??= new Ajv2020({ allErrors: true, strict: true }).compile(esquema));

function etapaForma(documento: unknown): ErroGrafo[] {
  const forma = validarForma();
  if (forma(documento)) return [];
  const erros = (forma.errors ?? []).map((falha) => {
    const parametros = falha.params as { missingProperty?: string; additionalProperty?: string };
    const campo = parametros.missingProperty ?? parametros.additionalProperty;
    const caminho = falha.instancePath + (campo === undefined ? "" : ponteiro(campo));
    return { codigo: `schema.${falha.keyword}`, caminho, mensagem: falha.message ?? falha.keyword };
  });
  // um campo de tipo errado acusa só o tipo
  const deTipo = new Set(erros.filter((e) => e.codigo === "schema.type").map((e) => e.caminho));
  return erros.filter((e) => e.codigo === "schema.type" || !deTipo.has(e.caminho));
}

// ------------------------------------------------------------------ identidade e referências
function etapaIdentidade(doc: Grafo): ErroGrafo[] {
  const erros: ErroGrafo[] = [];
  const ids = (caminho: Parte[], itens: { id: string }[]): [string, string][] =>
    itens.map((item, i) => [ponteiro(...caminho, i, "id"), item.id]);
  const portas = (doc.placement?.ports ?? []).map((p, i): [string, string] => [ponteiro("placement", "ports", i), p]);
  const colecoes = [
    ids(["nodes"], doc.nodes), [...ids(["edges"], doc.edges), ...portas],
    ids(["containerTypes"], doc.containerTypes), ids(["containers"], doc.containers), ids(["areas"], doc.areas),
    ids(["placement", "positions"], doc.placement?.positions ?? []), ids(["fixedCosts"], doc.fixedCosts ?? []),
  ];
  for (const colecao of colecoes) {
    const vistos = new Set<string>();
    for (const [caminho, id] of colecao) {
      if (vistos.has(id)) erros.push({ codigo: "id.duplicate", caminho, mensagem: `id repetido: ${id}` });
      vistos.add(id);
    }
  }
  const pilha: [Parte[], unknown][] = [[[], doc]];
  while (pilha.length) {
    const [caminho, valor] = pilha.pop()!;
    if (typeof valor === "number") {
      if (Number.isFinite(valor) && Number.isInteger(valor)) {
        if (Math.abs(valor) > Number.MAX_SAFE_INTEGER)
          erros.push({ codigo: "number.out_of_range", caminho: ponteiro(...caminho), mensagem: "número fora do intervalo seguro" });
      } else {
        erros.push({ codigo: "number.not_integer", caminho: ponteiro(...caminho), mensagem: `número não inteiro: ${valor}` });
      }
    } else if (valor !== null && typeof valor === "object") {
      for (const [chave, filho] of Object.entries(valor)) pilha.push([[...caminho, chave], filho]);
    }
  }
  return erros;
}

function etapaReferencias(doc: Grafo): ErroGrafo[] {
  const erros: ErroGrafo[] = [];
  const exigir = (id: string, conhecidos: Set<string>, ...caminho: Parte[]) => {
    if (!conhecidos.has(id))
      erros.push({ codigo: "ref.missing", caminho: ponteiro(...caminho), mensagem: `referência inexistente: ${id}` });
  };
  const nos = new Set(doc.nodes.map((n) => n.id));
  const arestas = new Set(doc.edges.map((e) => e.id));
  const alvos = new Set([...arestas, ...(doc.placement?.ports ?? [])]);
  const tipos = new Set(doc.containerTypes.map((t) => t.id));
  const areas = new Set(doc.areas.map((a) => a.id));
  const containers = new Set(doc.containers.map((c) => c.id));
  const posicoes = new Set((doc.placement?.positions ?? []).map((p) => p.id));
  doc.edges.forEach((e, i) => {
    exigir(e.from, nos, "edges", i, "from");
    exigir(e.to, nos, "edges", i, "to");
    if (e.host !== undefined) exigir(e.host, alvos, "edges", i, "host");
  });
  doc.containers.forEach((c, i) => {
    exigir(c.type, tipos, "containers", i, "type");
    exigir(c.area, areas, "containers", i, "area");
    c.access.forEach((a, j) => exigir(a.edge, alvos, "containers", i, "access", j, "edge"));
  });
  doc.placement?.positions.forEach((p, i) => {
    exigir(p.edge, arestas, "placement", "positions", i, "edge");
    p.lengths?.forEach((t, j) => exigir(t.edge, arestas, "placement", "positions", i, "lengths", j, "edge"));
    p.removes?.forEach((r, j) => exigir(r, containers, "placement", "positions", i, "removes", j));
  });
  doc.placement?.preview.forEach((id, j) => exigir(id, posicoes, "placement", "preview", j));
  doc.placement?.comparisons?.forEach((c, i) =>
    c.positions.forEach((id, j) => exigir(id, posicoes, "placement", "comparisons", i, "positions", j)));
  exigir(doc.route.entry, nos, "route", "entry");
  exigir(doc.route.exit, nos, "route", "exit");
  for (const chave of ["aisles", "crossings"] as const)
    doc.route[chave]?.forEach((id, j) => exigir(id, arestas, "route", chave, j));
  return erros;
}

// ------------------------------------------------------------------ estrutura
function etapaEstrutura(doc: Grafo): ErroGrafo[] {
  const erros: ErroGrafo[] = [];
  const acusar: Acusar = (codigo, mensagem, ...caminho) => {
    erros.push({ codigo, caminho: ponteiro(...caminho), mensagem });
  };
  regrasDeArestas(doc, acusar);
  regrasDeAreas(doc, acusar);
  regrasDePlacement(doc, acusar);
  regrasDeRota(doc, acusar);
  regrasDeGeometria(doc, acusar);
  return erros;
}

const excursoesDe = (doc: Grafo) => new Set(doc.edges.filter((e) => e.kind === "excursion").map((e) => e.id));

type Retangulo = [number, number, number, number];
type Fracao = [bigint, bigint]; // numerador / denominador (> 0)

const menorFracao = (a: Fracao, b: Fracao) => (a[0] * b[1] < b[0] * a[1] ? a : b);
const maiorFracao = (a: Fracao, b: Fracao) => (a[0] * b[1] > b[0] * a[1] ? a : b);

/** Rotação 90/270 troca comprimento e profundidade. */
function retanguloDe(c: Container, tipo: TipoContainer): Retangulo {
  const [largura, altura] = c.rotation % 180 ? [tipo.depthMm, tipo.lengthMm] : [tipo.lengthMm, tipo.depthMm];
  return [c.x, c.y, c.x + largura, c.y + altura];
}

/** O segmento p-q passa pelo interior aberto do retângulo? Liang-Barsky exato (BigInt), como o Fraction do Python. */
function atravessa(p: [number, number], q: [number, number], r: Retangulo): boolean {
  let inferior: Fracao = [0n, 1n];
  let superior: Fracao = [1n, 1n];
  for (const eixo of [0, 1]) {
    const a = p[eixo]!, d = q[eixo]! - a;
    const minimo = r[eixo]!, maximo = r[eixo + 2]!;
    if (d === 0) {
      if (!(minimo < a && a < maximo)) return false;
      continue;
    }
    const sinal = d < 0 ? -1n : 1n;
    const fr = (v: number): Fracao => [BigInt(v - a) * sinal, BigInt(d) * sinal];
    const [t1, t2] = [fr(minimo), fr(maximo)];
    inferior = maiorFracao(inferior, menorFracao(t1, t2));
    superior = menorFracao(superior, maiorFracao(t1, t2));
  }
  return inferior[0] * superior[1] < superior[0] * inferior[1];
}

function regrasDeGeometria(doc: Grafo, acusar: Acusar) {
  const tipos = new Map(doc.containerTypes.map((t) => [t.id, t]));
  const retangulos = doc.containers.map((c) => retanguloDe(c, tipos.get(c.type)!));
  retangulos.forEach(([x0, y0, x1, y1], i) => {
    const bate = retangulos
      .slice(0, i)
      .some(([ax0, ay0, ax1, ay1]) => Math.min(x1, ax1) > Math.max(x0, ax0) && Math.min(y1, ay1) > Math.max(y0, ay0));
    if (bate) acusar("container.overlap", "container sobreposto a outro", "containers", i);
  });
  const nos = new Map(doc.nodes.map((n) => [n.id, [n.x, n.y] as [number, number]]));
  doc.edges.forEach((e, j) => {
    if (e.kind !== "excursion" && retangulos.some((r) => atravessa(nos.get(e.from)!, nos.get(e.to)!, r)))
      acusar("edge.crosses_container", "a aresta desenhada atravessa um container", "edges", j);
  });
}

function regrasDeArestas(doc: Grafo, acusar: Acusar) {
  const excursoes = excursoesDe(doc);
  doc.edges.forEach((e, i) => {
    if (e.kind !== "excursion") {
      if (e.host !== undefined) acusar("edge.host_forbidden", "só excursão tem host", "edges", i, "host");
      return;
    }
    if (e.host === undefined) acusar("edge.host_missing", "excursão sem host", "edges", i);
    else if (excursoes.has(e.host))
      acusar("edge.host_invalid", "o host de uma excursão não pode ser outra excursão", "edges", i, "host");
    if (e.lengthMm === undefined) acusar("edge.length_missing", "excursão sem lengthMm (o custo da visita)", "edges", i);
  });
  doc.placement?.positions.forEach((p, i) => {
    if (excursoes.has(p.edge))
      acusar("edge.host_invalid", "uma posição não pode ficar sobre uma excursão", "placement", "positions", i, "edge");
  });
}

type Membro = { j: number; c: Container; capacidade: Capacidade };

function regrasDeAreas(doc: Grafo, acusar: Acusar) {
  const tipos = new Map(doc.containerTypes.map((t) => [t.id, t]));
  const vistas = new Set<string>();
  let longarinas = 0;
  doc.areas.forEach((area, i) => {
    const membros: Membro[] = doc.containers
      .map((c, j) => ({ j, c, capacidade: tipos.get(c.type)!.capacity }))
      .filter((m) => m.c.area === area.id);
    if (area.dispatch !== undefined && area.fill !== "bin-first-fit")
      acusar("area.dispatch_forbidden", "dispatch só vale em bin-first-fit", "areas", i, "dispatch");
    if (area.regions !== undefined && area.fill !== "position-next-fit")
      acusar("area.regions_forbidden", "regions só vale em position-next-fit", "areas", i, "regions");
    if (area.fill === "rack-first-fit" && ++longarinas > 1)
      acusar("area.multiple_rack", "há mais de uma área de longarinas", "areas", i);
    if (!membros.length) {
      acusar("area.empty", `área sem containers: ${area.id}`, "areas", i);
      return;
    }
    const classes = new Set(membros.flatMap((m) => Object.keys(m.capacidade)));
    if ([...classes].some((classe) => vistas.has(classe)))
      acusar("area.class_conflict", "classe atendida por mais de uma área", "areas", i);
    classes.forEach((classe) => vistas.add(classe));
    if (area.fill === "rack-first-fit") regrasDeLongarinas(membros, acusar);
    else if (classes.size > 1) acusar("area.multiclass", "esta regra de preenchimento aceita uma classe só", "areas", i);
    else if (area.fill === "bin-first-fit") {
      if (new Set(membros.flatMap((m) => Object.values(m.capacidade).map((v) => v.binSize))).size > 1)
        acusar("area.mixed_bin_size", "andares de tamanhos diferentes na mesma fila", "areas", i);
    }
    if (area.fill === "position-next-fit") regrasDeRegioes(i, area, membros, acusar);
    else
      for (const { j, c } of membros)
        if (c.region !== undefined) acusar("container.region_invalid", "região em área sem regiões", "containers", j, "region");
  });
}

function regrasDeLongarinas(membros: Membro[], acusar: Acusar) {
  const soAndares = (cap: Capacidade) =>
    JSON.stringify(Object.keys(cap).sort(compararCodigo).map((k) => [k, cap[k]!.bins, cap[k]!.binSize]));
  const padrao = soAndares(membros[0]!.capacidade);
  const rotulos = new Set<string>();
  for (const { j, c, capacidade } of membros) {
    if (soAndares(capacidade) !== padrao)
      acusar("capacity.missing", "longarinas da mesma área precisam das mesmas capacidades", "containers", j, "type");
    if (c.side === undefined || c.number === undefined) {
      acusar("container.label_missing", "longarina sem side ou number", "containers", j);
      continue;
    }
    const rotulo = JSON.stringify([c.access[0]!.edge, c.number]);
    if (rotulos.has(rotulo)) acusar("container.label_duplicate", "number repetido na mesma rua", "containers", j, "number");
    rotulos.add(rotulo);
  }
}

function regrasDeRegioes(i: number, area: Area, membros: Membro[], acusar: Acusar) {
  const regioes = area.regions;
  if (regioes === undefined) {
    acusar("area.regions_missing", "position-next-fit exige regions", "areas", i);
    return;
  }
  const acessos = new Map<string, string>();
  for (const { j, c } of membros) {
    if (c.region === undefined || !regioes.includes(c.region)) {
      acusar("container.region_invalid", "região ausente ou fora das regiões da área", "containers", j);
      continue;
    }
    const acesso = JSON.stringify(c.access.map((a) => a.edge));
    if (!acessos.has(c.region)) acessos.set(c.region, acesso);
    else if (acessos.get(c.region) !== acesso)
      acusar("region.mixed_access", "containers da mesma região com acessos diferentes", "containers", j, "access");
  }
  regioes.forEach((regiao, k) => {
    if (!membros.some((m) => m.c.region === regiao))
      acusar("area.region_empty", `região sem containers: ${regiao}`, "areas", i, "regions", k);
  });
}

const maiorRepeticao = (itens: string[]) =>
  Math.max(...itens.map((x) => itens.filter((y) => y === x).length));

function regrasDePlacement(doc: Grafo, acusar: Acusar) {
  const placement = doc.placement;
  if (!placement) return;
  const portas = placement.ports.length;
  const { maxPerPosition: maximo, positions: posicoes } = placement;
  if (maximo * posicoes.length < portas) {
    acusar("placement.too_small", "não há lugar para todas as estruturas", "placement");
    return;
  }
  const conferirEscolha = (escolha: string[], ...caminho: Parte[]) => {
    if (escolha.length !== portas) acusar("placement.arity", `são esperadas ${portas} posições`, ...caminho);
    else if (maiorRepeticao(escolha) > maximo) acusar("placement.over_max", "posição usada acima de maxPerPosition", ...caminho);
  };
  conferirEscolha(placement.preview, "placement", "preview");
  placement.comparisons?.forEach((c, i) => conferirEscolha(c.positions, "placement", "comparisons", i, "positions"));

  const preenchimento = new Map(doc.areas.map((a) => [a.id, a.fill]));
  const longarinas = new Set(doc.containers.filter((c) => preenchimento.get(c.area) === "rack-first-fit").map((c) => c.id));
  const excursoes = excursoesDe(doc);
  const retirados = new Set<string>();
  let retiradasOk = true;
  posicoes.forEach((p, i) => {
    p.lengths?.forEach((t, j) => {
      if (excursoes.has(t.edge))
        acusar("placement.length_invalid", "excursão não muda de comprimento por posição",
          "placement", "positions", i, "lengths", j, "edge");
    });
    if (p.removes === undefined) return;
    if (p.removes.length < Math.min(maximo, portas)) {
      retiradasOk = false;
      acusar("placement.removes_short", "faltam containers a retirar", "placement", "positions", i, "removes");
    }
    p.removes.forEach((id, j) => {
      if (!longarinas.has(id) || retirados.has(id)) {
        retiradasOk = false;
        acusar("placement.removes_invalid", "só longarinas, cada uma retirada por uma posição",
          "placement", "positions", i, "removes", j);
      }
      retirados.add(id);
    });
  });
  if (retiradasOk) {
    const com = posicoes.filter((p) => p.removes !== undefined).length;
    // nº mínimo e máximo de estruturas que podem cair em posições que retiram uma longarina
    if (Math.max(0, portas - maximo * (posicoes.length - com)) !== Math.min(portas, maximo * com))
      acusar("placement.slots_vary", "o total de longarinas muda entre candidatas", "placement");
  }
}

export function comprimentoDesenhado(aresta: Aresta, nos: Map<string, No>): number {
  if (aresta.lengthMm !== undefined) return aresta.lengthMm;
  const a = nos.get(aresta.from)!, b = nos.get(aresta.to)!;
  return Math.abs(a.x - b.x) + Math.abs(a.y - b.y);
}

function regrasDeRota(doc: Grafo, acusar: Acusar) {
  const rota = doc.route;
  if (rota.policy !== "serpentine") return;
  const faltando = (["aisles", "crossings", "lastAisleEven"] as const).filter((k) => rota[k] === undefined);
  for (const k of faltando) acusar("route.field_missing", `a serpentina exige ${k}`, "route", k);
  const longarinas = new Set(doc.areas.filter((a) => a.fill === "rack-first-fit").map((a) => a.id));
  const ruasDoGrafo = new Set(doc.edges.filter((e) => e.kind === "aisle").map((e) => e.id));
  doc.containers.forEach((c, j) => {
    if (c.access.length !== 1)
      acusar("route.multiple_access", "a serpentina exige um acesso por container", "containers", j, "access");
    if (longarinas.has(c.area) && c.access.some((a) => !ruasDoGrafo.has(a.edge)))
      acusar("route.rack_access", "na serpentina, longarina só fica em rua", "containers", j, "access");
  });
  if (faltando.length) return;
  const ruasDaRota = rota.aisles!, travessias = rota.crossings!;
  const arestas = new Map(doc.edges.map((e) => [e.id, e]));
  const nos = new Map(doc.nodes.map((n) => [n.id, n]));
  const conferir = (chave: "aisles" | "crossings", tipo: Aresta["kind"], codigo: string) => {
    const vistos = new Set<string>();
    rota[chave]!.forEach((id, j) => {
      if (arestas.get(id)!.kind !== tipo || vistos.has(id))
        acusar(codigo, `esperada uma aresta ${tipo} sem repetição`, "route", chave, j);
      vistos.add(id);
    });
  };
  conferir("aisles", "aisle", "route.aisle_invalid");
  conferir("crossings", "cross", "route.crossing_invalid");
  if (travessias.length !== ruasDaRota.length)
    acusar("route.aisle_count", "é preciso uma travessia por rua", "route", "crossings");
  const ruas = ruasDaRota.map((id, j) => ({ j, e: arestas.get(id)! })).filter((r) => r.e.kind === "aisle");
  if (ruas.length) {
    const padrao = comprimentoDesenhado(ruas[0]!.e, nos);
    for (const { j, e } of ruas.slice(1))
      if (comprimentoDesenhado(e, nos) !== padrao)
        acusar("route.aisle_lengths", "a serpentina exige ruas do mesmo comprimento", "route", "aisles", j);
  }
  doc.placement?.positions.forEach((p, i) => {
    p.lengths?.forEach((t, k) => {
      if (ruasDaRota.includes(t.edge))
        acusar("route.aisle_lengths", "posição não pode mudar o comprimento de uma rua",
          "placement", "positions", i, "lengths", k, "edge");
    });
  });
}

// ------------------------------------------------------------------ alcance
function alcancaveis(inicio: string, vizinhos: Map<string, string[]>): Set<string> {
  const vistos = new Set([inicio]);
  const fila = [inicio];
  for (let i = 0; i < fila.length; i++)
    for (const proximo of vizinhos.get(fila[i]!) ?? [])
      if (!vistos.has(proximo)) {
        vistos.add(proximo);
        fila.push(proximo);
      }
  return vistos;
}

/** Arestas caminháveis a que um acesso leva: segue o host da excursão e abre a porta nas posições. */
export function resolverAcesso(id: string, arestas: Map<string, Aresta>, porPorta: Map<string, string[]>): string[] {
  const daPorta = porPorta.get(id);
  if (daPorta) return daPorta;
  const aresta = arestas.get(id)!;
  return aresta.kind === "excursion" ? resolverAcesso(aresta.host!, arestas, porPorta) : [id];
}

function etapaAlcance(doc: Grafo): ErroGrafo[] {
  const arestas = new Map(doc.edges.map((e) => [e.id, e]));
  const ida = new Map<string, string[]>(), volta = new Map<string, string[]>();
  const ligar = (mapa: Map<string, string[]>, a: string, b: string) => {
    const lista = mapa.get(a);
    if (lista) lista.push(b);
    else mapa.set(a, [b]);
  };
  for (const e of doc.edges) {
    if (e.kind === "excursion") continue;
    const pares: [string, string][] = [[e.from, e.to]];
    if (e.direction === "both") pares.push([e.to, e.from]);
    for (const [a, b] of pares) {
      ligar(ida, a, b);
      ligar(volta, b, a);
    }
  }
  const rota = doc.route;
  const daEntrada = alcancaveis(rota.entry, ida);
  if (!daEntrada.has(rota.exit))
    return [{ codigo: "route.exit_unreachable", caminho: "/route/exit", mensagem: "a saída não é alcançável a partir da entrada" }];
  const ateASaida = alcancaveis(rota.exit, volta);
  const utilizavel = (id: string) => {
    const e = arestas.get(id)!;
    if (e.direction === "forward") return daEntrada.has(e.from) && ateASaida.has(e.to);
    return [e.from, e.to].some((p) => daEntrada.has(p)) && [e.from, e.to].some((p) => ateASaida.has(p));
  };
  const porPorta = new Map((doc.placement?.ports ?? []).map((porta) =>
    [porta, doc.placement!.positions.map((p) => p.edge)]));
  const percorridas = rota.policy === "serpentine" ? new Set([...rota.aisles!, ...rota.crossings!]) : null;
  const erros: ErroGrafo[] = [];
  if (rota.policy === "serpentine" && rota.aisles!.length >= 2) {
    // Layout serpentine exige ligação de fundo caminhável (sem usar arestas `aisle`) entre ruas vizinhas
    const fundoAdj = new Map<string, string[]>();
    for (const e of doc.edges) {
      if (e.kind === "excursion" || e.kind === "aisle") continue;
      ligar(fundoAdj, e.from, e.to);
      if (e.direction === "both") ligar(fundoAdj, e.to, e.from);
    }
    const fundos: string[] = [];
    for (let k = 0; k < rota.aisles!.length; k++) {
      const rua = arestas.get(rota.aisles![k]!)!;
      const trav = arestas.get(rota.crossings![k]!)!;
      const pontasTrav = new Set([trav.from, trav.to]);
      if (pontasTrav.has(rua.from)) fundos.push(rua.to);
      else if (pontasTrav.has(rua.to)) fundos.push(rua.from);
      else fundos.push(rua.to);
    }
    for (let k = 1; k < fundos.length; k++) {
      if (!alcancaveis(fundos[k - 1]!, fundoAdj).has(fundos[k]!)) {
        erros.push({
          codigo: "route.back_corridor_missing",
          caminho: ponteiro("route", "aisles", k),
          mensagem: `sem ligação de fundo entre as ruas ${rota.aisles![k - 1]} e ${rota.aisles![k]}`,
        });
      }
    }
  }
  doc.containers.forEach((c, i) => {
    const destinos = c.access.map((a) => resolverAcesso(a.edge, arestas, porPorta));
    const serve = destinos.some((d) => d.every(utilizavel));
    const naRota = percorridas === null || destinos.every((d) => d.every((x) => percorridas.has(x)));
    if (!(serve && naRota))
      erros.push({ codigo: "container.unreachable", caminho: ponteiro("containers", i), mensagem: `não há como a rota chegar a ${c.id}` });
  });
  return erros;
}

/** Lista de erros; a validação para na primeira etapa que encontrar algum. */
export function validar(documento: unknown): ErroGrafo[] {
  const etapas: (() => ErroGrafo[])[] = [
    () => etapaVersao(documento),
    () => etapaForma(documento),
    // depois da forma, o documento tem o formato de um Grafo
    () => etapaIdentidade(documento as Grafo),
    () => etapaReferencias(documento as Grafo),
    () => etapaEstrutura(documento as Grafo),
    () => etapaAlcance(documento as Grafo),
  ];
  for (const etapa of etapas) {
    const erros = etapa();
    if (erros.length) {
      const unicos = new Map(erros.map((e) => [JSON.stringify([e.codigo, e.caminho, e.mensagem]), e]));
      return [...unicos.values()].sort((a, b) => compararCodigo(a.caminho, b.caminho) || compararCodigo(a.codigo, b.codigo));
    }
  }
  return [];
}

/** Escolhas de posições (uma por porta), na ordem que desempata o ranking. */
export function candidatas(documento: { placement?: { ports: string[]; maxPerPosition: number; positions: { id: string }[] } }): string[][] {
  const placement = documento.placement;
  if (!placement) return [[]];
  const ids = placement.positions.map((p) => p.id);
  const saida: string[][] = [];
  const montar = (inicio: number, escolha: string[]) => {
    if (escolha.length === placement.ports.length) {
      saida.push(escolha);
      return;
    }
    for (let i = inicio; i < ids.length; i++)
      if (escolha.filter((x) => x === ids[i]).length < placement.maxPerPosition) montar(i, [...escolha, ids[i]!]);
  };
  montar(0, []);
  return saida;
}

// ------------------------------------------------------------------ forma canônica
type Regra = {
  $ref?: string;
  properties?: Record<string, Regra>;
  additionalProperties?: Regra | boolean;
  items?: Regra;
};
const DEFINICOES = esquema.$defs as unknown as Record<string, Regra>;

/** Escreve como o `json.dumps(indent=2)` do Python; um objeto JS comum reordenaria chaves numéricas. */
function escrever(valor: unknown, regra: Regra, recuo: string): string {
  if (regra.$ref) regra = DEFINICOES[regra.$ref.split("/").pop()!]!;
  const dentro = `${recuo}  `;
  if (Array.isArray(valor)) {
    if (!valor.length) return "[]";
    const itens = valor.map((v) => dentro + escrever(v, regra.items ?? {}, dentro));
    return `[\n${itens.join(",\n")}\n${recuo}]`;
  }
  if (ehObjeto(valor)) {
    const conhecidas = regra.properties ?? {};
    const outras = typeof regra.additionalProperties === "object" ? regra.additionalProperties : {};
    const chaves = [
      ...Object.keys(conhecidas).filter((k) => Object.hasOwn(valor, k)),
      ...Object.keys(valor).filter((k) => !Object.hasOwn(conhecidas, k)).sort(compararCodigo),
    ];
    if (!chaves.length) return "{}";
    const itens = chaves.map((k) => {
      const filha = Object.hasOwn(conhecidas, k) ? conhecidas[k]! : k.startsWith("x-") ? {} : outras;
      return `${dentro}${JSON.stringify(k)}: ${escrever(valor[k], filha, dentro)}`;
    });
    return `{\n${itens.join(",\n")}\n${recuo}}`;
  }
  return JSON.stringify(valor);
}

/** Texto canônico de um documento válido: os mesmos bytes do Python. */
export function canonico(documento: unknown): string {
  return `${escrever(documento, esquema as unknown as Regra, "")}\n`;
}
