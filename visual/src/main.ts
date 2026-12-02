// Ponto de entrada: carrega layout e vitrine (embarcados no build), monta a cena e anima a frota.
import layoutBruto from "../../galpoes/padrao/layouts/corredores/layout.json";
import vitrineBruta from "../../galpoes/padrao/layouts/corredores/vitrine.json";
import { seguirRobo, type V3 } from "./camera.ts";
import type { Grafo } from "./canonico.ts";
import { criarCena } from "./cena.ts";
import { carregarCenario, carregarVitrine, type CenarioId, type Vitrine } from "./dados.ts";
import { criarHud, type EscolhaQualidade, type ModoVitrine } from "./hud.ts";
import { Disputa } from "./modos.ts";
import { criarPainelPerf, resumir } from "./perf.ts";
import { comprimento, frota } from "./percurso.ts";
import { PERFIS, decidirAdaptacao, escolherPerfil, perfilDaUrl, proximoPerfil, type NomePerfil } from "./qualidade.ts";
import { Robo, VELOCIDADE_MM_S } from "./robo.ts";
import { definirIdioma, idiomaAtual, idiomaInicial, t } from "./textos.ts";

const N_ROBOS = 5;
const CORES = [0xff2a2a, 0x00a8ff, 0xb026ff, 0xffb000, 0x00d160]; // vivas e saturadas
const COR_INGENUO = 0xff3030;
const COR_OTIMIZADO = 0x20c060;
const PAUSA_COLETA_S = 3.3;
const PAUSA_DISPUTA_S = 4; // em tempo real: no 16× o resultado continua legível
const ALTURA_ALVO = 1.8; // a câmera mira um pouco acima do robô (e nunca perto do piso)

function avisar(texto: string) {
  const el = document.getElementById("aviso")!;
  el.textContent = texto;
  el.hidden = false;
}

function temWebGL(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

const CHAVE_QUALIDADE = "picking-qualidade";
const JANELA_AMOSTRAS = 150;
const AQUECIMENTO_MS = 4000; // compilação de shaders e voo de introdução não contam para a adaptação
const PERIODO_ADAPTACAO_MS = 2000;

function lerEscolhaSalva(): EscolhaQualidade {
  try {
    const v = localStorage.getItem(CHAVE_QUALIDADE);
    return v === "alto" || v === "medio" || v === "baixo" ? v : "auto";
  } catch {
    return "auto";
  }
}

let limparSessaoAtual: (() => void) | null = null;
let sessaoSeq = 0;
const atualizarPerf = typeof window !== "undefined" && new URLSearchParams(location.search).get("perf") === "1"
  ? criarPainelPerf(document.body)
  : null;

function montarSessao(layout: Grafo, vitrine: Vitrine, cenarioId: CenarioId | "local") {
  const minhaSessao = ++sessaoSeq;
  limparSessaoAtual?.();
  limparSessaoAtual = null;

  // qualidade: ?q= (não salva) > escolha salva > automática (palpite pelo hardware + correção pelo FPS medido)
  const sinais = {
    dpr: window.devicePixelRatio || 1,
    toque: matchMedia("(pointer: coarse)").matches,
    nucleos: navigator.hardwareConcurrency,
    memoriaGb: (navigator as Navigator & { deviceMemory?: number }).deviceMemory,
  };
  const daUrl = perfilDaUrl(location.search);
  let escolhaQ: EscolhaQualidade = daUrl ?? lerEscolhaSalva();
  let nomePerfil: NomePerfil = escolhaQ === "auto" ? escolherPerfil(sinais) : escolhaQ;
  const cena = criarCena(document.getElementById("cena")!, layout, vitrine, PERFIS[nomePerfil]);

  // frota: 5 robôs em loop pela amostra; antes × depois: 2 robôs que fazem o mesmo pedido, um de cada arranjo
  const filas = frota(vitrine.pedidos, N_ROBOS);
  const cicloMedioS =
    vitrine.pedidos.reduce((s, p) => s + comprimento(p.final.pontos) / VELOCIDADE_MM_S + p.final.paradas.length * PAUSA_COLETA_S, 0) /
    Math.max(1, vitrine.pedidos.length);
  const robos = filas.map((f) => new Robo(f.robo, CORES[f.robo % CORES.length]!, f, cena, cicloMedioS));
  const vazia = { robo: 0, pedidos: [vitrine.pedidos[0]!], fase: 0 }; // o pedido real chega em `ativar`
  let disputa = new Disputa(vitrine.pedidos);
  const duo = {
    ingenuo: new Robo(N_ROBOS, COR_INGENUO, vazia, cena, cicloMedioS, { percurso: "ingenuo", autoavancar: false, aoConcluir: () => disputa.terminou("ingenuo") }),
    final: new Robo(N_ROBOS + 1, COR_OTIMIZADO, vazia, cena, cicloMedioS, { percurso: "final", autoavancar: false, aoConcluir: () => disputa.terminou("final") }),
  };
  let pausaDisputa = 0;

  let modo: ModoVitrine = "frota";
  let velocidade = 1;
  let pausado = false;
  let seguindo: number | null = null;
  const ativos = (): Robo[] => (modo === "frota" ? robos : [duo.ingenuo, duo.final]);

  function comecarDisputa() {
    duo.ingenuo.ativar(0.4, disputa.atual);
    duo.final.ativar(0.4, disputa.atual);
    pausaDisputa = 0;
  }
  function trocarModo(novo: ModoVitrine) {
    modo = novo;
    seguindo = null;
    [...robos, duo.ingenuo, duo.final].forEach((r) => r.desativar());
    if (novo === "frota") robos.forEach((r, i) => r.ativar(filas[i]!.fase * cicloMedioS));
    else {
      disputa = new Disputa(vitrine.pedidos);
      comecarDisputa();
    }
    hud.montar(modo, ativos().length);
  }

  let voo: ((dt: number) => boolean) | null = null;

  const hud = criarHud(document.getElementById("hud")!, vitrine, {
    aoVelocidade: (x) => (velocidade = x),
    aoModo: trocarModo,
    aoCalor: (ligado, fonte) => cena.mapaDeCalor(ligado, fonte),
    aoIdioma: () => {
      definirIdioma(idiomaAtual() === "pt" ? "en" : "pt");
      hud.montar(modo, ativos().length);
    },
    aoSeguir: (i) => {
      seguindo = seguindo === i ? null : i;
      if (seguindo !== null) {
        voo = null; // seguir interrompe o voo de introdução
      }
    },
    aoResetarCamera: () => {
      voo = null;
      seguindo = null;
      cena.resetarCamera();
    },
    aoQualidade: (escolha) => {
      escolhaQ = escolha;
      nomePerfil = escolha === "auto" ? escolherPerfil(sinais) : escolha;
      cena.aplicarPerfil(PERFIS[nomePerfil]);
      amostras.length = 0;
      ignorarAte = performance.now() + 1500;
      hud.definirQualidade(escolhaQ, nomePerfil);
      try {
        localStorage.setItem(CHAVE_QUALIDADE, escolha);
      } catch {
        /* armazenamento indisponível: vale só nesta visita */
      }
    },
    aoPausar: (novoPausado) => {
      pausado = novoPausado;
    },
    aoDisputaAcao: (acao) => {
      if (modo !== "disputa") return;
      if (acao === "anterior") disputa.anterior();
      else if (acao === "maior_ganho") disputa.maiorGanho();
      else disputa.avancar();
      comecarDisputa();
    },
    aoSelecionarCenario: async (id) => {
      try {
        const carregado = await carregarCenario(id);
        if (minhaSessao !== sessaoSeq) return;
        montarSessao(carregado.layout, carregado.vitrine, id);
      } catch (e) {
        if (minhaSessao === sessaoSeq) hud.definirErroUpload?.(t("erroUpload", (e as Error).message));
      }
    },
    aoCarregarLocal: async (arquivos) => {
      hud.definirErroUpload?.(null);
      try {
        const { ler, validar } = await import("./grafo.ts");
        let novoLayout: Grafo | null = null;
        let brutoVitrine: unknown = null;
        for (const arq of Array.from(arquivos)) {
          const texto = await arq.text();
          const { documento, erros } = ler(texto);
          if (erros.length) throw new Error(erros[0]!.mensagem);
          const obj = documento as Record<string, unknown>;
          if (obj?.format === "picking-graph") {
            const vErros = validar(documento);
            if (vErros.length) throw new Error(`${vErros[0]!.codigo}: ${vErros[0]!.mensagem}`);
            novoLayout = documento as Grafo;
          } else if (obj?.versao === 1) {
            brutoVitrine = obj;
          }
        }
        const layoutAlvo = novoLayout ?? layout;
        if (!brutoVitrine) throw new Error("selecione também um arquivo vitrine.json válido");
        const novaVitrine = carregarVitrine(layoutAlvo, brutoVitrine);
        montarSessao(layoutAlvo, novaVitrine, "local");
      } catch (e) {
        hud.definirErroUpload?.(t("erroUpload", (e as Error).message));
      }
    },
  });

  hud.definirQualidade(escolhaQ, nomePerfil);
  hud.definirCenario?.(cenarioId);
  hud.montar("frota", N_ROBOS);
  cena.aoSelecionarEstante((info) => hud.definirInspecao?.(info));
  robos.forEach((r, i) => r.ativar(filas[i]!.fase * cicloMedioS));
  duo.ingenuo.desativar();
  duo.final.desativar();

  // voo de introdução (pulado com prefers-reduced-motion); qualquer gesto do usuário o interrompe
  voo = matchMedia("(prefers-reduced-motion: reduce)").matches ? null : cena.iniciarVoo(3.4);
  const canvas = cena.camera ? document.querySelector("#cena canvas")! : document.body;
  const onWheel = () => (voo = null);
  canvas.addEventListener("wheel", onWheel, { passive: true });

  // seguir um robô: a câmera acompanha o movimento dele; arrastar a cena solta
  let arrasto: { x: number; y: number } | null = null;
  const onCanvasDown = (e: Event) => {
    voo = null;
    arrasto = { x: (e as PointerEvent).clientX, y: (e as PointerEvent).clientY };
  };
  const onCanvasMove = (e: Event) => {
    const p = e as PointerEvent;
    if (arrasto && seguindo !== null && Math.hypot(p.clientX - arrasto.x, p.clientY - arrasto.y) > 6) seguindo = null;
  };
  const onWindowUp = () => (arrasto = null);
  canvas.addEventListener("pointerdown", onCanvasDown);
  canvas.addEventListener("pointermove", onCanvasMove);
  window.addEventListener("pointerup", onWindowUp);

  const onKeyDown = (e: KeyboardEvent) => {
    const tag = (e.target as HTMLElement | null)?.tagName;
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA" || tag === "BUTTON") {
      if (e.code === "Escape") hud.definirInspecao?.(null);
      return;
    }
    if (e.code === "Space" && !e.repeat) {
      e.preventDefault();
      pausado = !pausado;
      hud.definirPausa?.(pausado);
    } else if (e.code === "Escape") {
      hud.definirInspecao?.(null);
    }
  };
  window.addEventListener("keydown", onKeyDown);

  const camPos: V3 = [0, 0, 0];
  const camAlvo: V3 = [0, 0, 0];
  const roboAlvo: V3 = [0, ALTURA_ALVO, 0];

  // desempenho: janela de tempos de quadro (adaptação automática e painel ?perf=1)
  const amostras: number[] = [];
  const inicio = performance.now();
  let ignorarAte = inicio + AQUECIMENTO_MS;
  let proximaAvaliacao = ignorarAte + PERIODO_ADAPTACAO_MS;
  let descartarProximo = false;
  const onVis = () => (descartarProximo = true);
  document.addEventListener("visibilitychange", onVis);
  let ultimoPerf = 0;

  let anterior = performance.now();
  let ultimoHud = 0;
  let primeiroQuadro = true;
  let rafId = 0;
  let encerrado = false;

  const quadro = (agora: number) => {
    if (encerrado) return;
    // perfis de 30 fps pulam quadros (tela de 60 Hz: um sim, outro não); nos demais não há teto
    const alvo = cena.perfil.fpsAlvo;
    if (alvo < 60 && agora - anterior < (1000 / alvo) * 0.9) {
      rafId = requestAnimationFrame(quadro);
      return;
    }
    const ms = agora - anterior;
    const real = Math.min(0.1, ms / 1000);
    const dt = real * velocidade;
    anterior = agora;
    if (descartarProximo) descartarProximo = false;
    else if (agora > ignorarAte) {
      amostras.push(ms);
      if (amostras.length > JANELA_AMOSTRAS) amostras.shift();
    }

    if (escolhaQ === "auto" && agora > proximaAvaliacao) {
      proximaAvaliacao = agora + PERIODO_ADAPTACAO_MS;
      if (nomePerfil !== "baixo" && decidirAdaptacao(amostras, cena.perfil.fpsAlvo) === "descer") {
        nomePerfil = proximoPerfil(nomePerfil);
        cena.aplicarPerfil(PERFIS[nomePerfil]);
        hud.definirQualidade(escolhaQ, nomePerfil);
        amostras.length = 0;
        ignorarAte = agora + 1500; // recompilação dos shaders
      }
    }

    const lista = ativos();
    if (!pausado) {
      const passos = Math.min(cena.perfil.subpassosMax, Math.max(1, Math.ceil(dt / 0.05)));
      for (let i = 0; i < passos; i++) for (const r of lista) r.atualizar(dt / passos, modo === "frota" ? lista : []);

      if (modo === "disputa" && disputa.completa) {
        pausaDisputa += real;
        if (pausaDisputa > PAUSA_DISPUTA_S) {
          disputa.avancar();
          comecarDisputa();
        }
      }
    }

    if (voo && voo(real)) voo = null;
    if (seguindo !== null && lista[seguindo]) {
      const robo = lista[seguindo]!.posicaoMundo;
      camPos[0] = cena.camera.position.x;
      camPos[1] = cena.camera.position.y;
      camPos[2] = cena.camera.position.z;
      camAlvo[0] = cena.controles.target.x;
      camAlvo[1] = cena.controles.target.y;
      camAlvo[2] = cena.controles.target.z;
      roboAlvo[0] = robo.x;
      roboAlvo[2] = robo.z;
      const r = seguirRobo(camPos, camAlvo, roboAlvo, Math.min(1, real * 6));
      cena.camera.position.set(...r.posicao);
      cena.controles.target.set(...r.alvo);
    }

    if (agora - ultimoHud > cena.perfil.hudMs) {
      ultimoHud = agora;
      const r = disputa.resumo();
      hud.atualizar({
        infos: lista.map((x) => x.info),
        rotulos: modo === "disputa" ? [t("ingenuoRotulo"), t("finalRotulo")] : undefined,
        concluidos: robos.reduce((s, x) => s + x.concluidos, 0),
        disputa: modo === "disputa" && disputa.completa ? { ganhoPct: r.ganhoPct, ingenuoMm: r.ingenuoMm, finalMm: r.finalMm } : null,
        disputaPosicao: disputa.posicao,
        seguindo,
      });
    }
    cena.atualizarControles();
    cena.limitarCamera();
    cena.renderizar();
    if (primeiroQuadro) {
      primeiroQuadro = false;
      document.getElementById("carregando")?.remove();
      // docas, pátio e árvores entram logo depois da primeira pintura; o custo não conta para a adaptação
      void cena.carregarExterno().then(() => (ignorarAte = Math.max(ignorarAte, performance.now() + 2000)));
    }
    if (atualizarPerf && agora - ultimoPerf > 500) {
      ultimoPerf = agora;
      const i = cena.info();
      atualizarPerf(resumir(amostras), { chamadas: i.chamadas, triangulos: i.triangulos, perfil: cena.perfil.nome, pixelRatio: Math.min(window.devicePixelRatio, cena.perfil.pixelRatioMax) });
    }
    rafId = requestAnimationFrame(quadro);
  };

  limparSessaoAtual = () => {
    encerrado = true;
    cancelAnimationFrame(rafId);
    canvas.removeEventListener("wheel", onWheel);
    canvas.removeEventListener("pointerdown", onCanvasDown);
    canvas.removeEventListener("pointermove", onCanvasMove);
    window.removeEventListener("pointerup", onWindowUp);
    window.removeEventListener("keydown", onKeyDown);
    document.removeEventListener("visibilitychange", onVis);
    cena.dispor();
  };

  rafId = requestAnimationFrame(quadro);
}

function iniciar() {
  definirIdioma(idiomaInicial(navigator.languages?.length ? navigator.languages : [navigator.language]));
  if (!temWebGL()) return avisar(t("semWebgl"));
  const layout = layoutBruto as unknown as Grafo;
  let vitrine: Vitrine;
  try {
    vitrine = carregarVitrine(layout, vitrineBruta);
  } catch (e) {
    return avisar(t("dadosNaoConferem", (e as Error).message));
  }
  montarSessao(layout, vitrine, "corredores");
}

iniciar();
