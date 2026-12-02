// Textos da página em português e inglês. `{0}`, `{1}` são trocados pelos argumentos de `t`.
export type Idioma = "pt" | "en";

export const TEXTOS = {
  pt: {
    titulo: "Galpões em Grafos — vitrine",
    marca: "Galpões em Grafos",
    subtitulo: "Simulação 3D de otimização de armazenagem",
    resetarCamera: "Resetar câmera",
    ocultarPainel: "Ocultar painel",
    mostrarPainel: "Painel",
    portfolio: "Ir para joaopedrocs.tech",
    resumoTitulo: "Caminhada média por pedido",
    semOtimizar: "Sem otimizar",
    otimizado: "Otimizado pelo motor",
    pedidosConcluidos: "Pedidos concluídos pela frota",
    robo: "Robô {0}",
    pedido: "Pedido",
    coletas: "coletas",
    andou: "Andou",
    de: "de",
    totalMotor: "Total do motor",
    zonaEspecial: "Zona especial",
    modoFrota: "Frota",
    modoAntesDepois: "Antes × depois",
    calor: "Mapa de calor",
    calorTitulo: "Pedidos por estante",
    calorAntes: "Antes",
    calorDepois: "Depois",
    calorPouco: "poucos",
    calorMuito: "muitos",
    velocidade: "Velocidade",
    pausar: "Pausar",
    retomar: "Retomar",
    pedidoAnterior: "Anterior",
    proximoPedido: "Próximo",
    maiorGanho: "Maior ganho",
    notaAmostra: "Animação com amostra de {0} pedidos; métricas calculadas sobre {1} pedidos.",
    estante: "Estante {0}",
    classe: "Classe",
    estanteVazia: "Vazia",
    penetracaoAntes: "Pedidos (antes)",
    penetracaoDepois: "Pedidos (depois)",
    skusNaEstante: "SKUs alocados",
    ocupacao: "Ocupação",
    fechar: "Fechar",
    cenario: "Cenário",
    cenarioCorredores: "Corredores (shortest)",
    cenarioTransversal: "Corredores + Transversal (baia)",
    carregarLocal: "Carregar JSON…",
    erroUpload: "Falha ao carregar arquivos locais: {0}",
    seguir: "Clique no cartão para seguir o robô",
    seguindo: "Seguindo — clique de novo ou arraste a cena para soltar",
    ingenuoRotulo: "Antes (sem otimizar)",
    finalRotulo: "Depois (otimizado)",
    disputaResumo: "−{0}% de caminhada neste pedido: {1} m → {2} m",
    disputaEspera: "Terminando os dois robôs…",
    semWebgl: "Seu navegador não tem WebGL, que esta vitrine 3D precisa.",
    dadosNaoConferem: "Os dados da vitrine não conferem: {0}",
    idioma: "English",
    qualidade: "Qualidade",
    qAuto: "Auto",
    qAutoEfetivo: "Auto · {0}",
    qAlta: "Alta",
    qMedia: "Média",
    qBaixa: "Baixa",
  },
  en: {
    titulo: "Graphing Warehouses — showcase",
    marca: "Graphing Warehouses",
    subtitulo: "3D Warehouse Slotting Simulation",
    resetarCamera: "Reset view",
    ocultarPainel: "Hide panel",
    mostrarPainel: "Panel",
    portfolio: "Visit joaopedrocs.tech",
    resumoTitulo: "Average walk per order",
    semOtimizar: "Not optimized",
    otimizado: "Optimized by the engine",
    pedidosConcluidos: "Orders completed by the fleet",
    robo: "Robot {0}",
    pedido: "Order",
    coletas: "picks",
    andou: "Walked",
    de: "of",
    totalMotor: "Engine total",
    zonaEspecial: "Special zone",
    modoFrota: "Fleet",
    modoAntesDepois: "Before × after",
    calor: "Heat map",
    calorTitulo: "Orders per rack",
    calorAntes: "Before",
    calorDepois: "After",
    calorPouco: "few",
    calorMuito: "many",
    velocidade: "Speed",
    pausar: "Pause",
    retomar: "Resume",
    pedidoAnterior: "Prev",
    proximoPedido: "Next",
    maiorGanho: "Max gain",
    notaAmostra: "Animation shows {0} sample orders; metrics reflect all {1} orders.",
    estante: "Rack {0}",
    classe: "Class",
    estanteVazia: "Empty",
    penetracaoAntes: "Orders (before)",
    penetracaoDepois: "Orders (after)",
    skusNaEstante: "Assigned SKUs",
    ocupacao: "Occupancy",
    fechar: "Close",
    cenario: "Scenario",
    cenarioCorredores: "Aisles (shortest)",
    cenarioTransversal: "Aisles + Cross-aisle (bay)",
    carregarLocal: "Load JSON…",
    erroUpload: "Failed to load local files: {0}",
    seguir: "Click a card to follow the robot",
    seguindo: "Following — click again or drag the scene to release",
    ingenuoRotulo: "Before (not optimized)",
    finalRotulo: "After (optimized)",
    disputaResumo: "−{0}% walking on this order: {1} m → {2} m",
    disputaEspera: "Waiting for both robots to finish…",
    semWebgl: "Your browser has no WebGL, which this 3D showcase needs.",
    dadosNaoConferem: "The showcase data does not match: {0}",
    idioma: "Português",
    qualidade: "Quality",
    qAuto: "Auto",
    qAutoEfetivo: "Auto · {0}",
    qAlta: "High",
    qMedia: "Medium",
    qBaixa: "Low",
  },
} as const;

export type Chave = keyof (typeof TEXTOS)["pt"];

let atual: Idioma = "en";

/** `pt` se o navegador prefere português antes do inglês; senão `en` (padrão). */
export function idiomaInicial(preferidos: readonly string[]): Idioma {
  for (const lang of preferidos) {
    const base = lang.toLowerCase().slice(0, 2);
    if (base === "pt" || base === "en") return base;
  }
  return "en";
}

export const idiomaAtual = () => atual;

export function definirIdioma(idioma: Idioma) {
  atual = idioma;
  if (typeof document !== "undefined") {
    document.documentElement.lang = idioma === "pt" ? "pt-BR" : "en";
    document.title = TEXTOS[idioma].titulo;
  }
}

export function t(chave: Chave, ...args: (string | number)[]): string {
  return args.reduce<string>((s, a, i) => s.replaceAll(`{${i}}`, String(a)), TEXTOS[atual][chave]);
}

export const numero = (x: number, casas = 1) =>
  x.toLocaleString(atual === "pt" ? "pt-BR" : "en-US", { minimumFractionDigits: casas, maximumFractionDigits: casas });
