# Picking em Grafo

**Onde cada produto deve ficar num galpão para que separar um pedido dê menos passos?**

Este projeto responde a essa pergunta modelando o galpão como um grafo e otimizando o endereçamento sobre o histórico de pedidos — e inclui uma visualização simples em 3D para acompanhar os percursos calculados.

![Frota de robôs coletando pedidos no galpão 3D](visual/captura.gif)

> **Resultado no galpão de exemplo:** a caminhada média por pedido cai de **129,3 m** para **73,8 m**. São **42,9% menos passos** só por reorganizar onde cada item fica, sem nenhuma obra, máquina ou contratação.

---

## Por que isso importa

Em muitos centros de distribuição, **separar pedidos (o _picking_) é a operação mais cara do armazém**, e a maior parte desse tempo é gasta **andando** entre as prateleiras. Cada metro a menos por pedido, multiplicado por milhares de pedidos por dia, vira horas de trabalho poupadas, entregas mais rápidas e menos desgaste para quem está no chão do galpão.

O problema é decidir o _slotting_: com milhares de produtos e milhares de pedidos, o número de arranjos possíveis passa de 10⁶⁰. Ninguém resolve isso no olho. É aí que entra o **Picking em Grafo**.

## O que ele faz

1. **Desenha o galpão como um grafo:** ruas, corredores, estantes, entrada e saída, com as medidas reais do desenho.
2. **Lê o catálogo e o histórico de pedidos:** quais produtos existem, de que tipo são e quais costumam sair juntos.
3. **Otimiza o endereçamento:** coloca os itens mais procurados nos lugares mais fáceis de alcançar, respeitando a capacidade e o tipo de cada estante.
4. **Mede cada pedido de verdade:** calcula o menor percurso real da entrada à saída, passando por todos os itens, para cada pedido do histórico.
5. **Visualiza o resultado em 3D:** uma página estática simples anima os percursos calculados para facilitar a visualização do antes e depois no galpão.

## Do galpão real para o motor, com ajuda de IA

Na prática, o maior atrito para aplicar otimização de _slotting_ em um armazém real raramente é o algoritmo em si — é traduzir plantas baixas, croquis e planilhas bagunçadas de ERP/WMS para um formato estruturado, sem precisar desenvolver integradores sob medida para cada sistema.

Este projeto foi desenhado para usar **assistentes de IA como ponte entre o galpão físico e o motor**. Como todas as entradas são arquivos de texto simples com contrato aberto e documentado (`layout.json` no formato `picking-graph` 2.0, `skus.csv` e `pedidos/*.csv`), você pode entregar à IA o material que a operação já tem e pedir a conversão:

- **Planta, croqui, foto, PDF ou exportação CAD** → um `layout.json` com ruas, travessias, estantes, capacidades, entrada e saída nas medidas reais em milímetros (seguindo a especificação em `motor/schema/grafo.md` e `motor/schema/graph.schema.json`);
- **Planilha de produtos do ERP/WMS** → um `skus.csv` com classe, footprint e marcas de cada item (ou um script local de conversão);
- **Histórico de pedidos exportado** → arquivos CSV no formato `pedido,sku`.

### Por que isso funciona na prática: IA + validador determinístico

A IA não precisa acertar o layout de primeira. O motor inclui um validador rigoroso que fecha o ciclo de feedback automaticamente:

1. **A IA gera os arquivos iniciais** lendo a documentação do schema (`motor/schema/grafo.md` e `motor/schema/graph.schema.json`).
2. **O validador checa schema, referências, geometria e alcançabilidade** — recusando layouts impossíveis como estantes sobrepostas (`container.overlap`), corredor atravessando estante (`edge.crosses_container`), estante sem acesso até a entrada/saída (`container.unreachable`) ou ligação de fundo ausente (`route.back_corridor_missing`).
3. **Cada erro vem com código e ponteiro JSON exato** do campo problemático, permitindo que a IA corrija o ponto específico e revalide até zerar os erros.
4. **Com o layout validado**, o motor calcula o endereçamento e as métricas reais do galpão, e a visualização 3D serve como conferência rápida a olho para confirmar se o desenho gerado corresponde ao espaço físico.

Além da modelagem inicial, a IA pode gerar **scripts locais de conversão reutilizáveis**, facilitando reotimizações periódicas (por exemplo, em viradas sazonais) direto a partir de novas exportações do ERP/WMS.

> **Privacidade:** tudo roda localmente a partir de arquivos simples. Os exemplos públicos deste repositório usam exclusivamente o galpão padrão sintético e pedidos gerados deterministicamente — dados operacionais privados devem permanecer apenas na sua máquina.

## Por que dá para confiar nos números

Uma visualização só vale alguma coisa se os números por trás estiverem certos. Por isso, **precisão é o critério de aceite** do projeto:

- toda distância é um percurso real no grafo, da entrada à saída, com as medidas do desenho;
- os percursos usados na visualização são conferidos em **milímetros** contra o cálculo do motor, em todo o histórico de pedidos;
- contas feitas à mão, força bruta e testes de propriedade checam o motor de forma independente;
- o validador recusa layouts impossíveis, como estantes sobrepostas ou um corredor atravessando uma estante;
- são **mais de 390 testes automatizados** em Python e TypeScript.

E os dados são **100% sintéticos**: catálogo e pedidos gerados deterministicamente com padrões estatísticos da literatura (curva ABC, pedidos de tamanhos variados, produtos que costumam sair juntos), conferidos byte a byte por teste automatizado.

## Onde isso pode ser aplicado

A ideia vale para qualquer lugar onde pessoas ou robôs buscam itens em prateleiras:

- **centros de distribuição de e-commerce**, com milhares de pedidos pequenos por dia;
- **distribuidoras de farmácia, autopeças e reposição**, com catálogos enormes;
- **estoques de lojas e supermercados** que fazem separação para entrega;
- **reorganização sazonal**: refazer o endereçamento quando a demanda muda (Black Friday, volta às aulas, verão);
- **projeto de galpões novos**: comparar layouts antes de construir, com números em vez de intuição;
- **planejamento de frotas de robôs (AMRs)**: entender quanto cada robô anda e onde fica o tráfego;
- **ensino de logística e pesquisa operacional**, com um exemplo visual e verificável.

## A visualização 3D

O projeto traz uma página estática simples, que roda direto no navegador sem servidor, para ilustrar o galpão e os percursos calculados pelo motor:

- **Percursos animados:** robôs percorrem as ruas conforme as rotas calculadas, da doca de entrada até a descarga.
- **Antes × depois:** permite comparar lado a lado o mesmo pedido sem otimização e com o endereçamento otimizado.
- **Mapa de calor:** colore as estantes pela procura para mostrar onde ficam os itens mais acessados.
- **Controles básicos:** câmera livre, acompanhamento de robô, ajuste de velocidade (1×, 4× e 16×), interface em português e inglês e ajuste automático de qualidade gráfica (com opção de escolha no painel ou por `?q=baixo`, e diagnóstico em `?perf=1`).

Para abrir na sua máquina (Node 24):

```bash
cd visual
npm ci
npm run dev        # abre em http://localhost:5173
```

## O que ainda dá para melhorar

Este é um projeto vivo, e há bastante espaço para evoluir:

- **Dados reais:** os parâmetros do gerador sintético vêm da literatura, não de uma operação real. Calibrar com dados de um armazém de verdade seria o próximo grande passo.
- **Otimizador mais esperto:** hoje é uma busca local simples. Dá para ir além com _simulated annealing_, algoritmos genéticos ou um modelo que aproveite os produtos que costumam sair juntos.
- **Percursos mais finos:** o robô atravessa a rua inteira quando entra nela. Permitir meia-volta no meio da rua deixaria o caminho ainda mais realista.
- **Operação mais completa:** altura das prateleiras e ergonomia, reposição de estoque, ondas e lotes de pedidos, janelas de entrega.
- **Tráfego de verdade:** os robôs evitam se atravessar, mas não há um modelo de congestionamento nem de tempo de espera.
- **Mais galpões e um editor:** a visualização mostra um galpão de exemplo; adicionar múltiplos layouts e um editor visual interativo é um próximo passo natural.
- **Experiência em celular:** a visualização funciona melhor em telas grandes.

Sugestões, ideias e contribuições são muito bem-vindas!

---

## Para quem quer mexer no código

### Como o projeto está organizado

```text
sintetico/   gerador determinístico de catálogo e pedidos sintéticos, com testes estatísticos
galpoes/     galpões: skus.csv + layouts/<nome>/layout.json (o exemplo é galpoes/padrao/, layout corredores)
motor/       motor em Python: leitura, validação do grafo, alocação, rotas, otimização e testes
visual/      visualização 3D estática em TypeScript + Vite + Three.js
```

O motor recebe três entradas e devolve o endereçamento de cada SKU e as métricas:

- **`skus.csv`:** `sku,classe,footprint,marcas` (classe da estante, quantas posições o item ocupa, marcas opcionais separadas por `|`);
- **pedidos (`*.csv`):** `pedido,sku`, o histórico de pedidos de qualquer período;
- **`layout.json`:** o galpão como grafo, no formato `picking-graph` 2.0 (especificação em `motor/schema/grafo.md`).

### Rodando o motor

```bash
(cd motor && uv sync --frozen)               # Python 3.14, dependências fixadas
motor/.venv/bin/python sintetico/gerar.py    # regenera os dados sintéticos (seed 1)
motor/.venv/bin/python motor/run.py --galpao padrao --layout corredores --dados padrao
```

Os resultados (`enderecamento.csv` e `metricas.json`) ficam em `galpoes/padrao/layouts/corredores/resultados/`. Use `--modelo guloso` para uma versão rápida e `--listar` para ver o que está disponível.

Para regenerar os percursos que a visualização anima:

```bash
motor/.venv/bin/python motor/run.py --galpao padrao --layout corredores --dados padrao \
  --iteracoes 500 --seed 1 --saida /tmp/corredores --vitrine
cp /tmp/corredores/vitrine.json galpoes/padrao/layouts/corredores/vitrine.json
```

### Testes

```bash
PYTHONPATH=motor motor/.venv/bin/python -m pytest -q sintetico/tests motor/tests
(cd visual && npm run typecheck && npm test && npm run build)
```

### Build estático

`npm run build` gera `visual/dist/`, um site estático que roda em qualquer hospedagem, sem servidor.

Detalhes de precisão em `motor/PRECISAO.md`.
