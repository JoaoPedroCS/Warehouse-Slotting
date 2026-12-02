// HUD em DOM (glassmorphism claro): barra de marca no topo, controles, KPIs, cartões dos robôs e legenda.
// Sem recriação de DOM no loop: os nós são montados uma vez em `montar` e atualizados via textContent/style.
import iconePortfolio from "./assets/favicon-jp.png";
import { CENARIOS, type CenarioId, type Vitrine } from "./dados.ts";
import type { FonteCalor, InfoEstante } from "./estantes.ts";
import { corDeCalor } from "./modos.ts";
import type { NomePerfil } from "./qualidade.ts";
import type { Info } from "./robo.ts";
import { numero, t } from "./textos.ts";

const mm = (x: number) => numero(x / 1000);
const css = (cor: number) => `#${cor.toString(16).padStart(6, "0")}`;

export type ModoVitrine = "frota" | "disputa";
export type EscolhaQualidade = "auto" | NomePerfil;

export interface Chamadas {
  aoVelocidade(x: number): void;
  aoModo(modo: ModoVitrine): void;
  aoCalor(ligado: boolean, fonte?: FonteCalor): void;
  aoIdioma(): void;
  aoSeguir(indice: number): void;
  aoResetarCamera?(): void;
  aoQualidade?(escolha: EscolhaQualidade): void;
  aoPausar?(pausado: boolean): void;
  aoDisputaAcao?(acao: "anterior" | "proximo" | "maior_ganho"): void;
  aoSelecionarCenario?(id: CenarioId): void;
  aoCarregarLocal?(arquivos: FileList): void;
  aoFecharInspecao?(): void;
}

export interface Quadro {
  infos: Info[]; // um por cartão
  rotulos?: string[]; // nome do cartão (modo antes × depois); senão "Robô n"
  concluidos: number;
  disputa: { ganhoPct: number; ingenuoMm: number; finalMm: number } | null; // preenchido ao terminar o pedido
  disputaPosicao?: { atual: number; total: number };
  seguindo: number | null;
}

export interface Hud {
  montar(modo: ModoVitrine, nCartoes: number): void;
  atualizar(q: Quadro): void;
  /** Informa a escolha de qualidade do usuário e o perfil efetivo (a adaptação por FPS pode mudá-lo). */
  definirQualidade(escolha: EscolhaQualidade, efetivo: NomePerfil): void;
  definirPausa?(pausado: boolean): void;
  definirInspecao?(info: InfoEstante | null): void;
  definirCenario?(id: CenarioId | "local"): void;
  definirErroUpload?(mensagem: string | null): void;
}

interface CartaoRefs {
  el: HTMLButtonElement;
  titulo: HTMLElement;
  badge: HTMLElement;
  progresso: HTMLElement;
  coletas: HTMLElement;
  distancia: HTMLElement;
  extra: HTMLElement;
}

export function criarHud(raiz: HTMLElement, vitrine: Vitrine, chamadas: Chamadas): Hud {
  let modo: ModoVitrine = "frota";
  let velocidade = 1;
  let calor = false;
  let fonteCalor: FonteCalor = "final";
  let pausado = false;
  let cenarioAtual: CenarioId | "local" = "corredores";
  let erroUpload: string | null = null;
  let inspecaoAtual: InfoEstante | null = null;
  let painelOculto = false;
  let qEscolha: EscolhaQualidade = "auto";
  let qEfetivo: NomePerfil = "alto";
  const nomeDe = (p: NomePerfil) => t(p === "alto" ? "qAlta" : p === "medio" ? "qMedia" : "qBaixa");

  let cartoes: CartaoRefs[] = [];
  let dicaEl: HTMLElement;
  let concluidosEl: HTMLElement | null = null;
  let disputaTextoEl: HTMLElement | null = null;
  let disputaTituloEl: HTMLElement | null = null;
  let disputaPosicaoEl: HTMLElement | null = null;
  let btnPausarEl: HTMLButtonElement | null = null;
  let inspetorEl: HTMLElement | null = null;
  let selectCenarioEl: HTMLSelectElement | null = null;
  let erroUploadEl: HTMLElement | null = null;
  const ganho = (1 - vitrine.distancias_m.final / vitrine.distancias_m.ingenuo) * 100;

  const botao = (texto: string, aoClicar: () => void, pressionado?: boolean) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = texto;
    if (pressionado !== undefined) b.setAttribute("aria-pressed", String(pressionado));
    b.addEventListener("click", aoClicar);
    return b;
  };
  const grupo = (...filhos: HTMLElement[]) => {
    const g = document.createElement("div");
    g.className = "grupo";
    g.append(...filhos);
    return g;
  };

  function montarTopo() {
    const topo = document.getElementById("topo");
    if (!topo) return;
    topo.replaceChildren();

    const marca = document.createElement("div");
    marca.className = "marca";
    marca.innerHTML = `
      <div class="marca-icone" aria-hidden="true">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M3 7.5L12 3l9 4.5v9L12 21l-9-4.5v-9z"/>
          <path d="M12 12l9-4.5M12 12v9M12 12L3 7.5"/>
        </svg>
      </div>
      <div class="marca-textos">
        <h1>${t("marca")}</h1>
        <p>${t("subtitulo")}</p>
      </div>`;

    const acoes = document.createElement("div");
    acoes.className = "acoes-topo";

    if (chamadas.aoResetarCamera) {
      const btnReset = document.createElement("button");
      btnReset.type = "button";
      btnReset.className = "pilula";
      btnReset.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/></svg><span>${t("resetarCamera")}</span>`;
      btnReset.addEventListener("click", () => chamadas.aoResetarCamera?.());
      acoes.append(btnReset);
    }

    const btnPainel = document.createElement("button");
    btnPainel.type = "button";
    btnPainel.className = "pilula";
    const atualizarTextoPainel = () => {
      btnPainel.textContent = painelOculto ? t("mostrarPainel") : t("ocultarPainel");
      raiz.classList.toggle("oculto", painelOculto);
    };
    btnPainel.addEventListener("click", () => {
      painelOculto = !painelOculto;
      atualizarTextoPainel();
    });
    atualizarTextoPainel();
    acoes.append(btnPainel);

    topo.append(marca, acoes);

    let linkSite = document.getElementById("link-portfolio") as HTMLAnchorElement | null;
    if (!linkSite) {
      linkSite = document.createElement("a");
      linkSite.id = "link-portfolio";
      linkSite.className = "link-portfolio";
      linkSite.href = "https://joaopedrocs.tech";
      linkSite.target = "_blank";
      linkSite.rel = "noopener noreferrer";
      linkSite.innerHTML = `
        <img class="link-portfolio-icone" src="${iconePortfolio}" alt="" width="24" height="24" aria-hidden="true" />
        <span class="link-portfolio-texto">joaopedrocs.tech</span>
        <svg class="link-portfolio-seta" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17L17 7"/><path d="M8 7h9v9"/></svg>`;
      document.body.append(linkSite);
    }
    linkSite.setAttribute("aria-label", t("portfolio"));
    linkSite.title = t("portfolio");
  }

  function pintarQualidade(g: ParentNode = raiz) {
    g.querySelectorAll<HTMLButtonElement>("[data-q]").forEach((b) => {
      const o = b.dataset.q as EscolhaQualidade;
      b.textContent = o === "auto" ? (qEscolha === "auto" ? t("qAutoEfetivo", nomeDe(qEfetivo)) : t("qAuto")) : nomeDe(o);
      b.setAttribute("aria-pressed", String(qEscolha === o));
    });
  }

  function definirQualidade(escolha: EscolhaQualidade, efetivo: NomePerfil) {
    qEscolha = escolha;
    qEfetivo = efetivo;
    pintarQualidade();
  }

  function pintarPausa() {
    if (!btnPausarEl) return;
    btnPausarEl.textContent = pausado ? t("retomar") : t("pausar");
    btnPausarEl.setAttribute("aria-pressed", String(pausado));
  }

  function definirPausa(novo: boolean) {
    pausado = novo;
    pintarPausa();
  }

  function renderizarInspecao() {
    if (!inspetorEl) return;
    if (!inspecaoAtual) {
      inspetorEl.hidden = true;
      inspetorEl.replaceChildren();
      return;
    }
    const info = inspecaoAtual;
    inspetorEl.hidden = false;
    inspetorEl.innerHTML = `
      <div class="inspetor-topo">
        <b>${t("estante", info.id)}</b>
        <button type="button" class="inspetor-fechar" aria-label="${t("fechar")}" title="${t("fechar")}">×</button>
      </div>
      <div class="inspetor-linhas">
        <div><span>${t("classe")}</span><b>${info.classe ?? t("estanteVazia")}</b></div>
        ${vitrine.containers_ingenuo ? `<div><span>${t("penetracaoAntes")}</span><b>${info.penetracaoIngenuo}</b></div>` : ""}
        <div><span>${t("penetracaoDepois")}</span><b>${info.penetracao}</b></div>
        <div><span>${t("skusNaEstante")}</span><b>${info.skus}</b></div>
        <div><span>${t("ocupacao")}</span><b>${info.usadas} / ${info.posicoes}</b></div>
      </div>`;
    inspetorEl.querySelector(".inspetor-fechar")?.addEventListener("click", () => {
      inspecaoAtual = null;
      renderizarInspecao();
      chamadas.aoFecharInspecao?.();
    });
  }

  function definirInspecao(info: InfoEstante | null) {
    inspecaoAtual = info;
    renderizarInspecao();
  }

  function definirCenario(id: CenarioId | "local") {
    cenarioAtual = id;
    if (selectCenarioEl && id !== "local") selectCenarioEl.value = id;
  }

  function definirErroUpload(msg: string | null) {
    erroUpload = msg;
    if (!erroUploadEl) return;
    erroUploadEl.hidden = !msg;
    erroUploadEl.textContent = msg ?? "";
  }

  function montar(novoModo: ModoVitrine, n: number) {
    modo = novoModo;
    montarTopo();
    raiz.replaceChildren();

    // Cartão de controles
    const barra = document.createElement("div");
    barra.className = "cartao barra";

    const barraTopo = document.createElement("div");
    barraTopo.className = "barra-topo";
    const rotulo = document.createElement("span");
    rotulo.className = "rotulo-secao";
    rotulo.textContent = t("velocidade");
    const idioma = botao(t("idioma"), chamadas.aoIdioma);
    idioma.className = "idioma";
    barraTopo.append(rotulo, idioma);

    const modos = grupo(
      botao(t("modoFrota"), () => modo !== "frota" && chamadas.aoModo("frota"), modo === "frota"),
      botao(t("modoAntesDepois"), () => modo !== "disputa" && chamadas.aoModo("disputa"), modo === "disputa"),
    );

    const linhaVel = document.createElement("div");
    linhaVel.className = "linha-vel";
    const velocidades = grupo(
      ...[1, 4, 16].map((x) => {
        const b = botao(`${x}×`, () => {
          velocidade = x;
          velocidades.querySelectorAll("button").forEach((o) => o.setAttribute("aria-pressed", String(o === b)));
          chamadas.aoVelocidade(x);
        }, x === velocidade);
        return b;
      }),
    );
    btnPausarEl = null;
    if (chamadas.aoPausar) {
      btnPausarEl = botao("", () => {
        pausado = !pausado;
        pintarPausa();
        chamadas.aoPausar?.(pausado);
      }, pausado);
      btnPausarEl.className = "btn-pausa";
      pintarPausa();
      linhaVel.append(velocidades, btnPausarEl);
    } else {
      linhaVel.append(velocidades);
    }

    const legenda = document.createElement("div");
    legenda.className = "cartao legenda";
    legenda.hidden = !calor;
    const faixa = [0, 0.25, 0.5, 0.75, 1].map((x) => corDeCalor(x).map((c) => Math.round(c * 255)).join(",")).map((c) => `rgb(${c})`);
    legenda.innerHTML = `<div class="legenda-topo"><b>${t("calorTitulo")}</b></div><div class="escala" style="background:linear-gradient(90deg,${faixa.join(",")})"></div>
      <div class="extremos"><span>${t("calorPouco")}</span><span>${t("calorMuito")}</span></div>`;
    if (vitrine.containers_ingenuo) {
      const toggleFonte = grupo(
        botao(t("calorAntes"), () => {
          fonteCalor = "ingenuo";
          toggleFonte.querySelectorAll("button").forEach((o, idx) => o.setAttribute("aria-pressed", String(idx === 0)));
          if (calor) chamadas.aoCalor(true, fonteCalor);
        }, fonteCalor === "ingenuo"),
        botao(t("calorDepois"), () => {
          fonteCalor = "final";
          toggleFonte.querySelectorAll("button").forEach((o, idx) => o.setAttribute("aria-pressed", String(idx === 1)));
          if (calor) chamadas.aoCalor(true, fonteCalor);
        }, fonteCalor === "final"),
      );
      toggleFonte.classList.add("calor-fonte");
      legenda.append(toggleFonte);
    }

    const mapa = botao(t("calor"), () => {
      calor = !calor;
      chamadas.aoCalor(calor, fonteCalor);
      mapa.setAttribute("aria-pressed", String(calor));
      legenda.hidden = !calor;
    }, calor);
    mapa.className = "btn-calor";

    barra.append(barraTopo, linhaVel, modos, mapa);
    if (chamadas.aoQualidade) {
      const rotuloQ = document.createElement("span");
      rotuloQ.className = "rotulo-secao";
      rotuloQ.textContent = t("qualidade");
      const opcoes: EscolhaQualidade[] = ["auto", "alto", "medio", "baixo"];
      const grupoQ = grupo(
        ...opcoes.map((o) => {
          const b = botao("", () => chamadas.aoQualidade?.(o), qEscolha === o);
          b.dataset.q = o;
          return b;
        }),
      );
      grupoQ.classList.add("grupo-qualidade");
      barra.append(rotuloQ, grupoQ);
      pintarQualidade(grupoQ);
    }

    selectCenarioEl = null;
    erroUploadEl = null;
    if (chamadas.aoSelecionarCenario || chamadas.aoCarregarLocal) {
      const rotuloC = document.createElement("span");
      rotuloC.className = "rotulo-secao";
      rotuloC.textContent = t("cenario");
      const linhaC = document.createElement("div");
      linhaC.className = "linha-cenario";
      if (chamadas.aoSelecionarCenario) {
        const sel = document.createElement("select");
        sel.className = "seletor-cenario";
        sel.setAttribute("aria-label", t("cenario"));
        for (const c of CENARIOS) {
          const opt = document.createElement("option");
          opt.value = c.id;
          opt.textContent = t(c.rotuloChave);
          sel.append(opt);
        }
        if (cenarioAtual !== "local") sel.value = cenarioAtual;
        sel.addEventListener("change", () => chamadas.aoSelecionarCenario?.(sel.value as CenarioId));
        selectCenarioEl = sel;
        linhaC.append(sel);
      }
      if (chamadas.aoCarregarLocal) {
        const input = document.createElement("input");
        input.type = "file";
        input.multiple = true;
        input.accept = ".json,application/json";
        input.hidden = true;
        input.addEventListener("change", () => {
          if (input.files?.length) chamadas.aoCarregarLocal?.(input.files);
          input.value = "";
        });
        const btnLocal = botao(t("carregarLocal"), () => input.click());
        btnLocal.className = "btn-upload";
        linhaC.append(btnLocal, input);
      }
      erroUploadEl = document.createElement("p");
      erroUploadEl.className = "erro-upload";
      erroUploadEl.hidden = !erroUpload;
      erroUploadEl.textContent = erroUpload ?? "";
      barra.append(rotuloC, linhaC, erroUploadEl);
    }

    // Cartão de resumo (KPI)
    const resumo = document.createElement("div");
    resumo.className = "cartao resumo";
    concluidosEl = null;
    disputaTextoEl = null;
    disputaTituloEl = null;
    disputaPosicaoEl = null;

    if (modo === "frota") {
      const amostraQtd = vitrine.meta?.amostra_pedidos ?? vitrine.pedidos.length;
      const totalQtd = vitrine.meta?.total_pedidos ?? amostraQtd;
      resumo.innerHTML = `
        <div class="resumo-cabecalho">
          <h2>${t("resumoTitulo")}</h2>
          <div class="ganho">−${numero(ganho)}%</div>
        </div>
        <div class="comparacao">
          <div class="metrica"><span>${t("semOtimizar")}</span><b>${numero(vitrine.distancias_m.ingenuo)} m</b></div>
          <div class="metrica"><span>${t("otimizado")}</span><b>${numero(vitrine.distancias_m.final)} m</b></div>
        </div>
        <div class="rodape-resumo">
          <span>${t("pedidosConcluidos")}</span>
          <b class="js-concluidos">0</b>
        </div>
        <p class="nota-amostra">${t("notaAmostra", amostraQtd, totalQtd.toLocaleString())}</p>`;
      concluidosEl = resumo.querySelector(".js-concluidos");
    } else {
      resumo.innerHTML = `<h2 class="js-disputa-titulo">${t("resumoTitulo")}</h2><p class="js-disputa-texto">${t("disputaEspera")}</p>`;
      disputaTituloEl = resumo.querySelector(".js-disputa-titulo");
      disputaTextoEl = resumo.querySelector(".js-disputa-texto");
      if (chamadas.aoDisputaAcao) {
        const nav = document.createElement("div");
        nav.className = "disputa-nav";
        const bAnt = botao(`← ${t("pedidoAnterior")}`, () => chamadas.aoDisputaAcao?.("anterior"));
        const pos = document.createElement("span");
        pos.className = "disputa-pos";
        pos.textContent = `1 / ${vitrine.pedidos.length}`;
        disputaPosicaoEl = pos;
        const bProx = botao(`${t("proximoPedido")} →`, () => chamadas.aoDisputaAcao?.("proximo"));
        const bMax = botao(t("maiorGanho"), () => chamadas.aoDisputaAcao?.("maior_ganho"));
        bMax.className = "btn-maior-ganho";
        nav.append(bAnt, pos, bProx, bMax);
        resumo.append(nav);
      }
    }

    inspetorEl = document.createElement("div");
    inspetorEl.className = "cartao inspetor";
    renderizarInspecao();

    dicaEl = document.createElement("p");
    dicaEl.className = "cartao dica";
    dicaEl.textContent = t("seguir");

    raiz.append(barra, resumo, legenda, inspetorEl, dicaEl);

    cartoes = Array.from({ length: n }, (_, i) => {
      const c = document.createElement("button");
      c.type = "button";
      c.className = "cartao robo";
      c.setAttribute("aria-pressed", "false");
      c.innerHTML = `
        <div class="robo-topo">
          <div class="robo-titulo"><span class="robo-ponto"></span><h2 class="js-titulo"></h2></div>
          <span class="robo-badge js-badge"></span>
        </div>
        <div class="progresso-trilha"><div class="progresso-barra js-progresso"></div></div>
        <div class="robo-detalhe"><span class="js-coletas"></span><b class="js-distancia"></b></div>
        <div class="robo-extra js-extra" hidden></div>`;
      c.addEventListener("click", () => chamadas.aoSeguir(i));
      raiz.append(c);
      return {
        el: c,
        titulo: c.querySelector(".js-titulo")!,
        badge: c.querySelector(".js-badge")!,
        progresso: c.querySelector(".js-progresso")!,
        coletas: c.querySelector(".js-coletas")!,
        distancia: c.querySelector(".js-distancia")!,
        extra: c.querySelector(".js-extra")!,
      };
    });
  }

  // só escreve no DOM quando o valor muda (evita layout e repintura à toa)
  const escrever = (el: HTMLElement, texto: string) => {
    if (el.textContent !== texto) el.textContent = texto;
  };

  function atualizar(q: Quadro) {
    if (modo === "frota") {
      if (concluidosEl) escrever(concluidosEl, String(q.concluidos));
    } else if (disputaTituloEl && disputaTextoEl) {
      if (disputaPosicaoEl && q.disputaPosicao) {
        escrever(disputaPosicaoEl, `${q.disputaPosicao.atual} / ${q.disputaPosicao.total}`);
      }
      const d = q.disputa;
      if (d) {
        disputaTituloEl.textContent = t("disputaResumo", numero(d.ganhoPct), numero(d.ingenuoMm / 1000), numero(d.finalMm / 1000));
        disputaTextoEl.hidden = true;
      } else {
        disputaTituloEl.textContent = t("resumoTitulo");
        disputaTextoEl.textContent = t("disputaEspera");
        disputaTextoEl.hidden = false;
      }
    }

    escrever(dicaEl, q.seguindo !== null ? t("seguindo") : t("seguir"));

    q.infos.forEach((i, k) => {
      const ref = cartoes[k];
      if (!ref) return;
      const cor = css(i.cor);
      if (ref.el.style.getPropertyValue("--cor") !== cor) ref.el.style.setProperty("--cor", cor);
      const ativo = q.seguindo === k;
      ref.el.classList.toggle("seguindo", ativo);
      ref.el.setAttribute("aria-pressed", String(ativo));
      escrever(ref.titulo, q.rotulos?.[k] ?? t("robo", k + 1));
      escrever(ref.badge, `${t("pedido")} #${i.pedido}`);
      const pct = `${i.total > 0 ? Math.min(100, (i.coletas / i.total) * 100) : 100}%`;
      if (ref.progresso.style.width !== pct) ref.progresso.style.width = pct;
      escrever(ref.coletas, `${i.coletas}/${i.total} ${t("coletas")}`);

      const metros = i.fechado ? i.distanciaMm : i.metrosMm;
      escrever(ref.distancia, i.fechado ? `${mm(metros)} m` : `${mm(metros)} / ${mm(i.distanciaMm - i.custoFixoMm)} m`);

      if (i.custoFixoMm) {
        ref.extra.hidden = false;
        escrever(ref.extra, `${t("zonaEspecial")}: +${mm(i.custoFixoMm)} m`);
      } else {
        ref.extra.hidden = true;
      }
    });
  }

  return {
    montar,
    atualizar,
    definirQualidade,
    definirPausa,
    definirInspecao,
    definirCenario,
    definirErroUpload,
  };
}
