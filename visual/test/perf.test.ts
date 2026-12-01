import { describe, expect, it } from "vitest";
import { resumir } from "../src/perf.ts";

describe("resumir", () => {
  it("calcula fps, mediana e p95", () => {
    const r = resumir(Array.from({ length: 100 }, (_, i) => (i < 95 ? 10 : 50)));
    expect(r.medianaMs).toBe(10);
    expect(r.p95Ms).toBe(50);
    expect(r.fps).toBeCloseTo(1000 / 12, 5);
  });
  it("janela vazia não quebra", () => {
    expect(resumir([])).toEqual({ fps: 0, medianaMs: 0, p95Ms: 0 });
  });
  it("não altera o vetor recebido", () => {
    const a = [30, 10, 20];
    resumir(a);
    expect(a).toEqual([30, 10, 20]);
  });
});
