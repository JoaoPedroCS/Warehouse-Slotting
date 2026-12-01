// Verificações permanentes de privacidade sobre o código e o build da visual:
// guarda de identificadores externos (e-mail, .com.br, CNPJ, CPF), caminhos relativos no build
// e suporte opcional à blocklist privada fora do Git (`PICKING_BLOCKLIST_PATH` / `.privacy-blocklist.local`).
import { createHash } from "node:crypto";
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const RAIZ_VISUAL = fileURLToPath(new URL("../", import.meta.url));
const RAIZ_PROJETO = fileURLToPath(new URL("../../", import.meta.url));
const BLOCKLIST_LOCAL = join(RAIZ_PROJETO, ".privacy-blocklist.local");

const RE_EMAIL = /\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b/g;
const RE_DOMINIO_BR = /\b[a-zA-Z0-9-]+\.com\.br\b/gi;
const RE_CNPJ = /\b\d{2}\.\d{3}\.\d{3}\/\d{4}-\d{2}\b/g;
const RE_CPF = /\b\d{3}\.\d{3}\.\d{3}-\d{2}\b/g;
const EMAILS_PERMITIDOS = new Set(["example.com", "example.org", "example.net"]);

function normalizar(texto: string): string {
  return texto.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

function sha256(token: string): string {
  return createHash("sha256").update(token, "utf-8").digest("hex");
}

export function carregarBlocklist(caminhos?: string[]): { termos: Set<string>; hashes: Set<string> } {
  const lista = caminhos ?? [
    ...(process.env.PICKING_BLOCKLIST_PATH?.trim() ? [process.env.PICKING_BLOCKLIST_PATH.trim()] : []),
    ...(existsSync(BLOCKLIST_LOCAL) ? [BLOCKLIST_LOCAL] : []),
  ];
  const termos = new Set<string>();
  const hashes = new Set<string>();
  for (const caminho of lista) {
    if (!existsSync(caminho)) continue;
    for (const linha of readFileSync(caminho, "utf-8").split(/\r?\n/)) {
      const item = linha.trim();
      if (!item || item.startsWith("#")) continue;
      if (item.toLowerCase().startsWith("sha256:")) {
        const digest = item.slice(7).trim().toLowerCase();
        if (/^[0-9a-f]{64}$/.test(digest)) hashes.add(digest);
      } else {
        const norm = normalizar(item);
        if (norm) {
          termos.add(norm);
          hashes.add(sha256(norm));
        }
      }
    }
  }
  return { termos, hashes };
}

export function procurarVazamento(texto: string, blocklist: { termos: ReadonlySet<string>; hashes: ReadonlySet<string> }): string[] {
  if (!blocklist.termos.size && !blocklist.hashes.size) return [];
  const norm = normalizar(texto);
  const violados = new Set<string>();
  for (const termo of blocklist.termos) {
    if (norm.includes(termo)) violados.add(sha256(termo).slice(0, 12));
  }
  if (blocklist.hashes.size) {
    const simples = norm.match(/[a-z0-9]+/g) ?? [];
    const compostos = norm.match(/[a-z0-9]+(?:[_&.-][a-z0-9]+)+/g) ?? [];
    const candidatos = new Set<string>([...simples, ...compostos]);
    for (let i = 0; i < simples.length - 1; i++) {
      candidatos.add(`${simples[i]} ${simples[i + 1]}`);
    }
    for (let i = 0; i < simples.length - 2; i++) {
      candidatos.add(`${simples[i]} ${simples[i + 1]} ${simples[i + 2]}`);
    }
    for (const cand of candidatos) {
      const digest = sha256(cand);
      if (blocklist.hashes.has(digest)) violados.add(digest.slice(0, 12));
    }
  }
  return [...violados].sort();
}

export function procurarIdentificadoresExternos(texto: string): string[] {
  const achados = new Set<string>();
  for (const email of texto.match(RE_EMAIL) ?? []) {
    const dominio = email.split("@")[1]?.toLowerCase() ?? "";
    if (!EMAILS_PERMITIDOS.has(dominio)) achados.add(`email:${email}`);
  }
  for (const dom of texto.match(RE_DOMINIO_BR) ?? []) achados.add(`dominio:${dom.toLowerCase()}`);
  for (const cnpj of texto.match(RE_CNPJ) ?? []) achados.add(`cnpj:${cnpj}`);
  for (const cpf of texto.match(RE_CPF) ?? []) achados.add(`cpf:${cpf}`);
  return [...achados].sort();
}

function listarArquivos(pasta: string): string[] {
  if (!existsSync(pasta)) return [];
  const saida: string[] = [];
  for (const entrada of readdirSync(pasta)) {
    const caminho = join(pasta, entrada);
    const st = statSync(caminho);
    if (st.isDirectory()) {
      saida.push(...listarArquivos(caminho));
    } else if (/\.(ts|tsx|js|mjs|cjs|jsx|css|html|json|md|svg|map)$/i.test(entrada)) {
      saida.push(caminho);
    }
  }
  return saida;
}

describe("privacidade e integridade do código e build da visual", () => {
  it("detecta identificadores externos e termos em blocklist privada fictícia", () => {
    expect(procurarIdentificadoresExternos("const len = 10000; usuario@example.com")).toEqual([]);
    expect(procurarIdentificadoresExternos("contato pessoa@empresa.com")).toEqual(["email:pessoa@empresa.com"]);
    expect(procurarIdentificadoresExternos("site exemplo-ficticio.com.br")).toEqual(["dominio:exemplo-ficticio.com.br"]);
    expect(procurarIdentificadoresExternos("12.345.678/0001-90")).toEqual(["cnpj:12.345.678/0001-90"]);
    expect(procurarIdentificadoresExternos("123.456.789-01")).toEqual(["cpf:123.456.789-01"]);

    const dir = mkdtempSync(join(tmpdir(), "picking-bl-"));
    try {
      const arq = join(dir, "privada.blocklist");
      writeFileSync(arq, `# teste\nmarca-ficticia-teste\nsha256:${sha256("duas palavras")}\n`, "utf-8");
      const bl = carregarBlocklist([arq]);
      expect(procurarVazamento("const len = 10000;", bl)).toEqual([]);
      expect(procurarVazamento("uso de MARCA-FICTÍCIA-TESTE", bl)).toEqual([sha256("marca-ficticia-teste").slice(0, 12)]);
      expect(procurarVazamento("texto com DUAS PALÁVRAS aqui", bl)).toEqual([sha256("duas palavras").slice(0, 12)]);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it("nenhum arquivo de código da visual contém identificadores externos ou termos da blocklist privada", () => {
    const bl = carregarBlocklist();
    const arquivos = [
      ...listarArquivos(join(RAIZ_VISUAL, "src")),
      join(RAIZ_VISUAL, "index.html"),
      join(RAIZ_VISUAL, "package.json"),
    ].filter(existsSync);
    const achados: string[] = [];
    for (const arquivo of arquivos) {
      const conteudo = readFileSync(arquivo, "utf-8");
      const ids = procurarIdentificadoresExternos(conteudo);
      const hits = procurarVazamento(conteudo, bl);
      if (ids.length || hits.length) achados.push(`${arquivo}: [${[...ids, ...hits].join(", ")}]`);
    }
    expect(achados).toEqual([]);
  });

  it("build dist/ (quando existir) não contém identificadores externos, blocklist privada nem caminhos absolutos", () => {
    const distDir = join(RAIZ_VISUAL, "dist");
    if (!existsSync(distDir)) return;
    const bl = carregarBlocklist();
    const arquivos = listarArquivos(distDir);
    expect(arquivos.length).toBeGreaterThan(0);
    const achados: string[] = [];
    for (const arquivo of arquivos) {
      const conteudo = readFileSync(arquivo, "utf-8");
      const ids = procurarIdentificadoresExternos(conteudo);
      const hits = procurarVazamento(conteudo, bl);
      if (ids.length || hits.length) achados.push(`${arquivo}: [${[...ids, ...hits].join(", ")}]`);
    }
    expect(achados).toEqual([]);
    const html = readFileSync(join(distDir, "index.html"), "utf-8");
    expect(html).not.toMatch(/(?:src|href)="\/assets\//);
  });
});
