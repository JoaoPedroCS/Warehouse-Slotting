# Guia Prático: Do Galpão Real para o Motor com Ajuda de IA

Este guia explica como usar um assistente de IA para converter plantas, planilhas de ERP/WMS e históricos de pedidos reais em arquivos aceitos pelo motor — **mantendo todos os dados reais apenas na sua máquina**.

---

## 1. O que o motor espera (3 arquivos)

1. **`layout.json`** (formato `picking-graph` 2.0, todas as medidas inteiras em **milímetros**):
   - Especificação completa: [`motor/schema/grafo.md`](../motor/schema/grafo.md) e [`motor/schema/graph.schema.json`](../motor/schema/graph.schema.json)
   - Exemplo mínimo de referência rápida (~2 KB): [`galpoes/padrao/layouts/pequeno/layout.json`](../galpoes/padrao/layouts/pequeno/layout.json)
2. **`skus.csv`** (UTF-8):
   - Colunas obrigatórias: `sku,classe,footprint,marcas` (e `descricao` opcional)
   - `classe`: deve coincidir com as chaves de `capacity` no `layout.json` (ex.: `PALLET`, `PRATELEIRA`, `ESCANINHO`)
   - `footprint`: inteiro `>= 1` indicando quantas posições o item ocupa no andar
   - `marcas`: vazio ou marcas separadas por `|` (ex.: `especial` para itens em zona de `fixedCosts`)
3. **`pedidos/*.csv`** (UTF-8):
   - Colunas obrigatórias: `pedido,sku`

---

## 2. Prompt-modelo para copiar e colar na IA

Anexe sua planta (imagem, PDF ou medidas) + uma amostra das planilhas de produtos/pedidos e envie:

```text
Converta o meu galpão e minhas planilhas para o formato do Picking em Grafo:

1. Leia o contrato em motor/schema/grafo.md, o schema em motor/schema/graph.schema.json
   e o exemplo mínimo em galpoes/padrao/layouts/pequeno/layout.json.
2. Gere um arquivo layout.json válido em milímetros inteiros (format: "picking-graph",
   version: "2.0") com nodes, edges, containerTypes, containers, areas e route
   (entry e exit obrigatórios).
3. Gere um script Python local de conversão que leia meus arquivos brutos de ERP/WMS
   e produza skus.csv (sku,classe,footprint,marcas) e pedidos.csv (pedido,sku).
4. Rode o validador em loop até zerar todos os erros:
   motor/.venv/bin/python motor/run.py --validar meu_layout.json --json
   Corrija cada erro usando o codigo e o ponteiro JSON retornados.
```

---

## 3. Loop de validação e execução rápida

### Passo 1 — Validar apenas o layout (sem precisar de CSVs)

```bash
PYTHONPATH=motor motor/.venv/bin/python motor/run.py --validar meu_layout.json --json
```

Saída quando há erro (`exit code 1`):

```json
{
  "valido": false,
  "arquivo": "meu_layout.json",
  "erros": [
    {
      "codigo": "container.overlap",
      "ponteiro": "/containers/4",
      "mensagem": "container sobreposto a outro"
    }
  ]
}
```

Saída quando está válido (`exit code 0`):

```json
{
  "valido": true,
  "arquivo": "meu_layout.json",
  "erros": []
}
```

### Passo 2 — Smoke test com amostra pequena (`--minimo-pedidos`)

Para testar rapidamente o pipeline com poucos pedidos antes de rodar o histórico completo:

```bash
PYTHONPATH=motor motor/.venv/bin/python motor/run.py \
  --grafo meu_layout.json \
  --skus meus_skus.csv \
  --pedidos minha_amostra_pedidos.csv \
  --saida /tmp/teste_galpao \
  --minimo-pedidos 10 \
  --iteracoes 200 \
  --vitrine
```

### Passo 3 — Rodar no histórico completo

Remova `--minimo-pedidos` (ou mantenha o padrão `1000` para estabilidade estatística) e execute com o histórico completo:

```bash
PYTHONPATH=motor motor/.venv/bin/python motor/run.py \
  --grafo meu_layout.json \
  --skus meus_skus.csv \
  --pedidos pasta_pedidos/ \
  --saida resultados/meu_galpao \
  --modelo afinidade_sa \
  --vitrine
```

---

## 4. Privacidade

Mantenha `meu_layout.json`, `meus_skus.csv` e `pedidos/` **apenas na sua máquina local** (ou em uma pasta ignorada pelo Git). Nunca versione dados operacionais reais em repositórios públicos.
