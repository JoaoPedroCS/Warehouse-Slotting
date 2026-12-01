# Picking em Grafo

## Diretrizes de trabalho (valem em todas as sessões)

Trabalhe de forma **autônoma**: quando houver dúvida operacional, escolha a opção recomendada e registre a decisão em `.planning/DECISIONS.md` (o que decidiu, por quê, alternativas descartadas).

0. **Minimalista, mas correto.** O motor (`motor/picking/`) é simples: recebe a lista de SKUs (`sku,classe,footprint,marcas`), um histórico de pedidos (`pedido,sku`, qualquer período, desde que tenha mais de 1.000 pedidos) e o layout (um grafo `picking-graph` 2.0.0), e gera uma saída com **endereçamento e métricas**. A vitrine (`visual/`, pacote `picking-visual`) é uma página 3D estática que anima o percurso calculado pelo motor. Na dúvida entre duas soluções corretas, a menor. Na raiz visível, só 4 pastas: `sintetico/` (gerador estatístico e pedidos gerados, incluindo `sintetico/pedidos/padrao.csv`), `galpoes/` (um `skus.csv` e vários `layouts/<nome>/layout.json` por galpão, com os resultados dentro de cada layout; galpão padrão sintético em `galpoes/padrao/`), `motor/` e `visual/`. A rota e as suas regras vêm do `layout.json`.

1. **A precisão é o critério de aceite.**
   - Precisão: a distância de cada pedido é a de um percurso real no grafo, da entrada à saída, com as medidas do desenho; a alocação respeita capacidade e classe; e cada número é conferido por teste independente (cálculo à mão, força bruta ou propriedade).
   - `motor/tests/referencia/` é um retrato de regressão sobre o galpão padrão e os dados sintéticos padrão. Teste de regressão que falha sem mudança intencional é bug: investigue, e NUNCA afrouxe tolerância nem altere o teste ou o retrato para passar.
   - Os números só mudam de propósito, com três coisas: teste de precisão que prova o valor novo, registro do antes e do depois, e recongelamento do retrato em commit próprio.
   - Sem solução depois de várias tentativas: registre em `.planning/BLOCKERS.md`, siga com o que for independente e avise o usuário no fim.

2. **Um único schema** (`motor/schema/graph.schema.json`, sincronizado em `visual/schema/graph.schema.json`) e fixtures compartilhadas (`motor/schema/fixtures/`), válidas e inválidas, rodando nos validadores de Python e TypeScript. O schema `2.0.0` (`picking-graph`) está congelado em `motor/schema/VERSIONS.json`; qualquer mudança exige nova versão e testes nas duas linguagens.

3. **TDD e revisão em cada tarefa.** Nada é concluído sem teste passando. Commits pequenos sem co-autoria, na branch `main`, que é a única.

4. **Dados sintéticos e privacidade:** o projeto usa exclusivamente o galpão padrão sintético (`galpoes/padrao/`) e dados determinísticos gerados por `sintetico/` (`sintetico/pedidos/padrao.csv`). Os testes permanentes (`motor/tests/test_agnosticismo.py` e `visual/test/privacidade.test.ts`) garantem reprodutibilidade byte a byte dos CSVs sintéticos (`seed=1`), ausência de identificadores externos (e-mails, domínios `.com.br`, CNPJ/CPF) e suporte opcional a blocklist privada fora do Git (`PICKING_BLOCKLIST_PATH` ou `.privacy-blocklist.local`). Nunca versione dados operacionais privados no repositório.

5. **Início e fim:** todo layout tem `route.entry` e `route.exit`, obrigatórios em qualquer política de rota. Em layouts `serpentine`, é obrigatória a ligação de fundo entre ruas vizinhas, e nenhum nó sem caminho até a saída recebe distância padrão silenciosa.

## Onde está cada coisa

`.planning/` existe só localmente (está no `.gitignore`); nunca o versione.

- `.planning/HISTORICO.md`: contexto, arquitetura e comandos de verificação locais
- `.planning/DECISIONS.md`: registro local de decisões
- `.planning/BLOCKERS.md`: pendências locais não resolvidas (quando houver)

## Vitrine (`visual/`): desempenho, interação e publicação

- **Site publicado:** https://slotting.joaopedrocs.tech/ (estático; o repositório tem `.github/workflows/pages.yml`, que publica `visual/dist/` no GitHub Pages). Código: https://github.com/JoaoPedroCS/Warehouse-Slotting. O resultado de referência é 129,3 m → 73,8 m por pedido (−42,9%) no galpão padrão com dados sintéticos, e nunca deve ser apresentado como medição em operação real.
- **Perfis de qualidade** (`visual/src/qualidade.ts`, lógica pura e testada): `alto` (aparência completa, não pode regredir), `medio` e `baixo`. Escolha: `?q=` na URL > `localStorage` (`picking-qualidade`) > automática (hardware + FPS medido; só desce de perfil, mediana de 2 s após 4 s de aquecimento). O antialias só vale na criação do contexto. `?perf=1` mostra FPS, mediana, p95 e draw calls.
- **Desempenho:** malhas estáticas fundidas por material (`mesclar.ts`, `userData.naoMesclar` exclui peças animadas); docas e pátio em chunk separado (`cena.carregarExterno`), montado após a primeira pintura; o validador `ajv` é compilado sob demanda e não entra no bundle da vitrine (não importe `ler`/`validar` de `grafo.ts` em `main.ts`); sombra atualizada a cada N quadros; blur do HUD por perfil (`--blur-px`). Mudança visual ou de desempenho nova: mantenha o `alto` idêntico e meça antes e depois.
- **Toque:** 1 dedo arrasta a câmera sobre o piso (`screenSpacePanning = false`, para não mudar o ângulo); pinça dá zoom; dois dedos girando em sentidos opostos orbitam a câmera (`giroDosDedos`, em `camera.ts`).
- **Verificação:** `cd visual && npm run typecheck && npm test && npm run build`. A conferência visual no navegador depende da extensão do Chrome estar conectada; sem ela, avise o usuário em vez de afirmar que a aparência foi conferida.
