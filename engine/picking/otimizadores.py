"""Otimizadores avançados: empacotamento/busca com afinidade, Simulated Annealing incremental e referência aleatória."""
import copy
import math

import numpy as np

from picking import dados, grafo, rotas
from picking.afinidade import cabe_nos_andares, empacotar_com_afinidade, matriz_afinidade
from picking.busca_local import Busca, arranjo_guloso, conferir_tamanho
from picking.empacotamento import Alocacao, Longarina, empacotar
from picking.rotas import menor_caminho, serpentina, subgrafo


def _capacidades_por_classe(documento: dict) -> dict[str, tuple[int, int]]:
    tipos = {t["id"]: t for t in documento["containerTypes"]}
    area_rack = {a["id"] for a in documento["areas"] if a["fill"] == "rack-first-fit"}
    caps: dict[str, tuple[int, int]] = {}
    for c in documento["containers"]:
        if c["area"] in area_rack:
            for cl, info in tipos[c["type"]]["capacity"].items():
                caps[cl] = (int(info["bins"]), int(info["binSize"]))
    return caps


class _EstadoIncremental:
    """Avaliação incremental exata em mm inteiros para movimentos de SKUs e estantes."""

    def __init__(self, fixada, alocacao: Alocacao, arranjo: np.ndarray, skus: dados.Skus, pedidos: dados.Pedidos):
        self.fixada = fixada
        self.avaliador = fixada.avaliador
        self.rota = self.avaliador.rota
        self.skus = skus
        self.pedidos = pedidos
        self.alocacao = copy.deepcopy(alocacao)
        self.arranjo = np.asarray(arranjo, dtype=np.int64).copy()
        self.n_pedidos = self.avaliador.n_pedidos
        self.n_long = len(self.alocacao.longarinas)
        self.capacidades_classe = _capacidades_por_classe(self.rota.documento)

        # Mapeamento sku -> longarina (apenas SKUs em estantes)
        self.lg_do_sku: dict[str, int] = {}
        for lg_idx, lg in enumerate(self.alocacao.longarinas):
            for s in lg.skus:
                self.lg_do_sku[s] = lg_idx

        # Por pedido: lista de SKUs em estantes e índice invertido sku -> pedidos
        self.skus_estante_pedido: list[list[str]] = [[] for _ in range(self.n_pedidos)]
        self.pedidos_por_sku: dict[str, list[int]] = {}
        for p_idx, s_idx in zip(self.avaliador.linhas_pedido.tolist(), self.avaliador.linhas_sku.tolist()):
            sku = self.avaliador.skus[s_idx]
            if sku in self.lg_do_sku:
                self.skus_estante_pedido[p_idx].append(sku)
                self.pedidos_por_sku.setdefault(sku, []).append(p_idx)
        for sku, lst in self.pedidos_por_sku.items():
            self.pedidos_por_sku[sku] = list(dict.fromkeys(lst))

        # Índice invertido longarina -> conjunto de pedidos
        self.pedidos_por_lg: list[set[int]] = [set() for _ in range(self.n_long)]
        for sku, p_lista in self.pedidos_por_sku.items():
            lg_idx = self.lg_do_sku[sku]
            self.pedidos_por_lg[lg_idx].update(p_lista)

        # Offsets (usados quando `fixada` for `FixadaBaia`)
        self.eh_baia = isinstance(fixada, subgrafo.FixadaBaia)
        self.eh_serpentina = isinstance(fixada, serpentina.Fixada)
        self.offsets = fixada.offsets_padrao(self.arranjo) if self.eh_baia else []

        # Estado inicial exato de todos os pedidos
        v, h, ativo = fixada.percurso(self.arranjo)
        self.dist_p = (v + h + fixada.custo).tolist()
        self.ativo_p = ativo.tolist()
        self.n_ativos = int(ativo.sum())
        self.soma_total = int((v + h + fixada.custo)[ativo].sum())

    def _custo_pedido(self, p: int) -> int:
        fix = self.fixada
        skus_p = self.skus_estante_pedido[p]
        if self.eh_serpentina:
            mascara = int(fix.mascara_bolsao[p])
            for sku in skus_p:
                rua = int(self.arranjo[self.lg_do_sku[sku]])
                mascara |= 1 << (rua - 1)
            if mascara == 0 and not fix.ativo[p]:
                return 0
            passagens, r_fim = self.rota.passagens_e_fim(np.array([mascara], dtype=np.int64))
            p_val, r_val = int(passagens[0]), int(r_fim[0])
            alcance = max(r_val, int(fix.alcance_bolsao[p]))
            vertical = p_val * self.rota.comprimento_rua
            horizontal = int(fix.compilada.horizontal[alcance])
            impar = (p_val & 1) == 1
            no_fundo = impar and (alcance == r_val)
            sai_fundo = impar and (alcance > r_val)
            na_frente = (alcance > 0) and not no_fundo
            comp = fix.compilada
            if sai_fundo:
                vertical += self.rota.comprimento_rua
            if no_fundo:
                vertical += int(comp.retorno_fundo_v[alcance])
                horizontal += int(comp.retorno_fundo_h[alcance])
            elif na_frente:
                vertical += int(comp.retorno_frente_v[alcance])
                horizontal += int(comp.retorno_frente_h[alcance])
            return vertical + horizontal + int(fix.custo[p])

        if self.eh_baia:
            por_aresta: dict[int, list[int]] = {}
            for e_idx, y in fix._bolsao_por_pedido[p]:
                lst = por_aresta.get(e_idx)
                if lst is None:
                    por_aresta[e_idx] = [y]
                else:
                    lst.append(y)
            for sku in skus_p:
                lg_idx = self.lg_do_sku[sku]
                rua = int(self.arranjo[lg_idx])
                e_idx = int(fix._aresta_idx_rua[rua])
                lst = por_aresta.get(e_idx)
                if lst is None:
                    por_aresta[e_idx] = [self.offsets[lg_idx]]
                else:
                    lst.append(self.offsets[lg_idx])
            if not por_aresta:
                return int(fix.custo[p])
            t, _ = fix._custo_chave(fix._resumir_chave(por_aresta))
            return t + int(fix.custo[p])

        # menor_caminho.Fixada
        if fix._usa_mascara:
            mascara = int(fix._mascara_bolsao[p])
            for sku in skus_p:
                rua = int(self.arranjo[self.lg_do_sku[sku]])
                mascara |= 1 << int(fix._rua_para_bit[rua])
            if mascara == 0:
                return int(fix.custo[p])
            t, _ = fix._custo_mascara(mascara)
            return t + int(fix.custo[p])

        conjunto = set(fix._bolsao_sets[p])
        for sku in skus_p:
            rua = int(self.arranjo[self.lg_do_sku[sku]])
            conjunto.add(fix._arestas_por_bit[int(fix._rua_para_bit[rua])])
        if not conjunto:
            return int(fix.custo[p])
        t, _ = fix._custo_paradas(tuple(sorted(conjunto)))
        return t + int(fix.custo[p])

    def _atualizar_offsets_se_preciso(self, afetados: set[int]) -> list[int] | None:
        if not self.eh_baia:
            return None
        novos = self.fixada.offsets_padrao(self.arranjo)
        for i in range(self.n_long):
            if novos[i] != self.offsets[i]:
                afetados.update(self.pedidos_por_lg[i])
        return novos

    def avaliar_afetados(self, afetados: set[int]) -> tuple[int, dict[int, int]]:
        novos: dict[int, int] = {}
        delta = 0
        for p in afetados:
            if not self.ativo_p[p]:
                continue
            novo = self._custo_pedido(p)
            antigo = self.dist_p[p]
            if novo != antigo:
                novos[p] = novo
                delta += novo - antigo
        return delta, novos

    def tentar_trocar_skus(self, s1: str, s2: str | None, r2_destino: int | None, temp: float, rng: np.random.Generator) -> bool:
        """Tenta trocar `s1` <-> `s2` ou mover `s1` para `r2_destino` se `s2 is None`. Aceita por SA."""
        r1 = self.lg_do_sku[s1]
        r2 = self.lg_do_sku[s2] if s2 is not None else r2_destino
        if r2 is None or r1 == r2:
            return False
        lg1, lg2 = self.alocacao.longarinas[r1], self.alocacao.longarinas[r2]
        if lg1.classe != lg2.classe:
            return False
        if not self.eh_baia and self.arranjo[r1] == self.arranjo[r2]:
            return False

        n_bins, bin_size = self.capacidades_classe[lg1.classe]
        novos_s1 = [x for x in lg1.skus if x != s1] + ([s2] if s2 is not None else [])
        novos_s2 = ([x for x in lg2.skus if x != s2] if s2 is not None else list(lg2.skus)) + [s1]
        and1 = cabe_nos_andares([self.skus.footprint[x] for x in novos_s1], n_bins, bin_size)
        if and1 is None:
            return False
        and2 = cabe_nos_andares([self.skus.footprint[x] for x in novos_s2], n_bins, bin_size)
        if and2 is None:
            return False

        # Aplica provisoriamente
        ant_s1, ant_s2 = lg1.skus, lg2.skus
        ant_and1, ant_and2 = lg1.andares, lg2.andares
        ant_pen1, ant_pen2 = lg1.penetracao, lg2.penetracao
        ant_offsets = self.offsets

        lg1.skus, lg1.andares = novos_s1, and1
        lg2.skus, lg2.andares = novos_s2, and2
        pen = self.pedidos.penetracao
        lg1.penetracao = sum(pen.get(x, 0) for x in novos_s1)
        lg2.penetracao = sum(pen.get(x, 0) for x in novos_s2)
        self.lg_do_sku[s1] = r2
        if s2 is not None:
            self.lg_do_sku[s2] = r1

        afetados = set(self.pedidos_por_sku.get(s1, ()))
        if s2 is not None:
            afetados.update(self.pedidos_por_sku.get(s2, ()))
        novos_offsets = self._atualizar_offsets_se_preciso(afetados)
        if novos_offsets is not None:
            self.offsets = novos_offsets

        delta, novos_dist = self.avaliar_afetados(afetados)
        aceita = delta < 0 or (temp > 1e-6 and delta > 0 and rng.random() < math.exp(-delta / temp))
        if aceita:
            self.soma_total += delta
            for p, v in novos_dist.items():
                self.dist_p[p] = v
            self.pedidos_por_lg[r1] = {p for x in novos_s1 for p in self.pedidos_por_sku.get(x, ())}
            self.pedidos_por_lg[r2] = {p for x in novos_s2 for p in self.pedidos_por_sku.get(x, ())}
            return True

        # Reverte
        lg1.skus, lg1.andares, lg1.penetracao = ant_s1, ant_and1, ant_pen1
        lg2.skus, lg2.andares, lg2.penetracao = ant_s2, ant_and2, ant_pen2
        self.lg_do_sku[s1] = r1
        if s2 is not None:
            self.lg_do_sku[s2] = r2
        self.offsets = ant_offsets
        return False

    def tentar_mover_estante(
        self,
        r1: int,
        r2: int | None,
        rua_destino: int | None,
        temp: float,
        rng: np.random.Generator,
    ) -> bool:
        """Troca ruas de `r1 <-> r2` ou move `r1` para `rua_destino` (vaga livre). Aceita por SA."""
        ant_r1 = int(self.arranjo[r1])
        ant_offsets = self.offsets
        if r2 is not None:
            ant_r2 = int(self.arranjo[r2])
            if ant_r1 == ant_r2:
                return False
            self.arranjo[r1] = ant_r2
            self.arranjo[r2] = ant_r1
            afetados = set(self.pedidos_por_lg[r1]) | set(self.pedidos_por_lg[r2])
        else:
            if rua_destino is None or rua_destino == ant_r1:
                return False
            self.arranjo[r1] = rua_destino
            afetados = set(self.pedidos_por_lg[r1])

        novos_offsets = self._atualizar_offsets_se_preciso(afetados)
        if novos_offsets is not None:
            self.offsets = novos_offsets

        delta, novos_dist = self.avaliar_afetados(afetados)
        aceita = delta < 0 or (temp > 1e-6 and delta > 0 and rng.random() < math.exp(-delta / temp))
        if aceita:
            self.soma_total += delta
            for p, v in novos_dist.items():
                self.dist_p[p] = v
            return True

        self.arranjo[r1] = ant_r1
        if r2 is not None:
            self.arranjo[r2] = ant_r2
        self.offsets = ant_offsets
        return False


def _ordenar_longarinas_por_penetracao(
    alocacao: Alocacao,
    arranjo: np.ndarray,
) -> tuple[Alocacao, np.ndarray]:
    pareado = sorted(zip(alocacao.longarinas, arranjo.tolist()), key=lambda t: t[0].penetracao, reverse=True)
    copia = copy.deepcopy(alocacao)
    copia.longarinas = [lg for lg, _ in pareado]
    return copia, np.array([rua for _, rua in pareado], dtype=np.int64)


def otimizar_afinidade_sa(
    avaliador,
    iteracoes: int,
    semente: int,
    skus: dados.Skus | None = None,
    pedidos: dados.Pedidos | None = None,
) -> tuple[Busca, Alocacao]:
    """Otimizador em dois níveis (trocas de SKUs com alto suporte por afinidade + SA em estantes/ruas)."""
    documento = avaliador.rota.documento
    conferir_tamanho(documento)
    candidatas = grafo.candidatas(documento)
    n = len(avaliador.alocacao.longarinas)
    gerador = np.random.default_rng(semente)

    # 1) Varredura gulosa das candidatas
    ranking, capacidades = [], {}
    for candidata in candidatas:
        fixada = avaliador.fixar(candidata)
        capacidades[candidata] = fixada.compilada.capacidade
        ranking.append((fixada.avaliar(arranjo_guloso(n, capacidades[candidata]))[0], candidata))
    ranking.sort(key=lambda x: x[0])
    distancia_gulosa, gulosa = ranking[0]

    # 2) Ingênuo: última candidata com arranjo embaralhado
    ingenua = candidatas[-1]
    embaralhado = gerador.permutation(arranjo_guloso(n, capacidades[ingenua]))
    distancia_ingenua = avaliador.fixar(ingenua).avaliar(embaralhado)[0]

    fixada_gulosa = avaliador.fixar(gulosa)
    parada = "baia" if isinstance(fixada_gulosa, subgrafo.FixadaBaia) else "aresta"
    arranjo_inicial = arranjo_guloso(n, capacidades[gulosa])
    melhor_alocacao = copy.deepcopy(avaliador.alocacao)
    melhor_arranjo = arranjo_inicial.copy()

    if iteracoes > 0 and n > 0 and skus is not None and pedidos is not None:
        cache_baia = fixada_gulosa._cache if isinstance(fixada_gulosa, subgrafo.FixadaBaia) else None

        def _fixar_com_cache(aloc_c: Alocacao, peds_c: dados.Pedidos, cand: tuple = gulosa):
            fx = rotas.construir_avaliador(documento, aloc_c, peds_c, parada=parada).fixar(cand)
            if cache_baia is not None and isinstance(fx, subgrafo.FixadaBaia) and cand == gulosa:
                fx._cache = cache_baia
            return fx

        # Guarda interna de validação (sem acesso a conjunto externo de teste)
        if pedidos.n_pedidos >= 500:
            pedidos_opt, pedidos_val = dados.dividir_pedidos(pedidos, 0.2)
            fix_opt_base = _fixar_com_cache(avaliador.alocacao, pedidos_opt)
            fix_val_base = _fixar_com_cache(avaliador.alocacao, pedidos_val)
        else:
            pedidos_opt, pedidos_val = pedidos, None
            fix_opt_base = fixada_gulosa
            fix_val_base = None

        def _score_val(aloc_c: Alocacao, arr_c: np.ndarray, mesmo_aloc: bool = False) -> float:
            if fix_val_base is None:
                fix = fix_opt_base if mesmo_aloc else _fixar_com_cache(aloc_c, pedidos_opt)
                return float(fix.avaliar(arr_c)[0])
            fix = fix_val_base if mesmo_aloc else _fixar_com_cache(aloc_c, pedidos_val)
            return float(fix.avaliar(arr_c)[0])

        cand0_aloc = copy.deepcopy(melhor_alocacao)
        checkpoints: list[tuple[float, Alocacao, np.ndarray]] = [
            (_score_val(cand0_aloc, melhor_arranjo, mesmo_aloc=True), cand0_aloc, melhor_arranjo.copy())
        ]

        # Candidato 1: empacotamento inicial ciente de afinidade (com suporte mínimo alto para evitar ruído)
        aloc_af = empacotar_com_afinidade(documento, skus, pedidos_opt, peso_afinidade=1.0, min_suporte=4)
        init_aloc, init_arr = cand0_aloc, melhor_arranjo.copy()
        sc_cand0 = checkpoints[0][0]
        if len(aloc_af.longarinas) == n:
            arr_af = arranjo_guloso(n, capacidades[gulosa])
            sc_af = _score_val(aloc_af, arr_af)
            checkpoints.append((sc_af, aloc_af, arr_af))
            if sc_af < sc_cand0 - 0.002:
                init_aloc, init_arr = aloc_af, arr_af

        # Parte do melhor candidato inicial pela validação interna
        fix_opt_init = fix_opt_base if init_aloc is cand0_aloc else _fixar_com_cache(init_aloc, pedidos_opt)
        estado = _EstadoIncremental(fix_opt_init, init_aloc, init_arr, skus, pedidos_opt)
        melhor_opt_soma = estado.soma_total
        melhor_opt_aloc = copy.deepcopy(estado.alocacao)
        melhor_opt_arr = estado.arranjo.copy()

        # Fase A (30%): trocas apenas entre SKUs com suporte mínimo (evita overfitting na cauda longa)
        min_pen = max(8, int(pedidos_opt.n_pedidos * 0.0008))
        por_classe: dict[str, list[int]] = {}
        for idx, lg in enumerate(estado.alocacao.longarinas):
            por_classe.setdefault(lg.classe, []).append(idx)
        pen_opt = pedidos_opt.penetracao
        skus_trocaveis = [
            s for s, r in estado.lg_do_sku.items()
            if len(por_classe[estado.alocacao.longarinas[r].classe]) >= 2 and pen_opt.get(s, 0) >= min_pen
        ]
        cooc = matriz_afinidade(pedidos_opt, set(skus_trocaveis), min_suporte=4) if skus_trocaveis else {}
        vizinhos_ordenados = {
            s: sorted(cooc.get(s, {}).items(), key=lambda kv: kv[1], reverse=True)[:10]
            for s in skus_trocaveis
        }

        passos_sku = (iteracoes * 3) // 10 if skus_trocaveis else 0
        passos_lg = iteracoes - passos_sku

        temp_ini = max(4_000.0, float(estado.soma_total) / max(1, estado.n_ativos) * 0.04)
        temp_fim = 25.0
        passos_sa_sku = max(1, (passos_sku * 3) // 4)
        fator_sku = (temp_fim / temp_ini) ** (1.0 / passos_sa_sku) if passos_sku > 0 else 1.0
        temp = temp_ini

        for step_a in range(passos_sku):
            t_atual = 0.0 if step_a >= passos_sa_sku else temp
            s1 = skus_trocaveis[int(gerador.integers(0, len(skus_trocaveis)))]
            r1 = estado.lg_do_sku[s1]
            cl = estado.alocacao.longarinas[r1].classe
            r2_dest: int | None = None

            parceiros = vizinhos_ordenados.get(s1, [])
            if parceiros and gerador.random() < 0.75:
                p_alvo, _ = parceiros[int(gerador.integers(0, len(parceiros)))]
                r_alvo = estado.lg_do_sku.get(p_alvo)
                if r_alvo is not None:
                    rua_alvo = int(estado.arranjo[r_alvo])
                    mesma_rua_classe = [
                        r for r in por_classe[cl]
                        if r != r1 and int(estado.arranjo[r]) == rua_alvo
                    ]
                    if mesma_rua_classe:
                        r2_dest = mesma_rua_classe[int(gerador.integers(0, len(mesma_rua_classe)))]

            if r2_dest is None:
                cands_r = [r for r in por_classe[cl] if r != r1]
                r2_dest = cands_r[int(gerador.integers(0, len(cands_r)))]

            lg2_skus = [x for x in estado.alocacao.longarinas[r2_dest].skus if pen_opt.get(x, 0) >= min_pen]
            if not lg2_skus or gerador.random() < 0.15:
                aceitou = estado.tentar_trocar_skus(s1, None, r2_dest, t_atual, gerador)
            else:
                s2 = lg2_skus[int(gerador.integers(0, len(lg2_skus)))]
                aceitou = estado.tentar_trocar_skus(s1, s2, None, t_atual, gerador)

            if aceitou and estado.soma_total < melhor_opt_soma:
                melhor_opt_soma = estado.soma_total
                melhor_opt_aloc = copy.deepcopy(estado.alocacao)
                melhor_opt_arr = estado.arranjo.copy()
            temp *= fator_sku

        aloc_a, arr_a = _ordenar_longarinas_por_penetracao(melhor_opt_aloc, melhor_opt_arr)
        sc_a = _score_val(aloc_a, arr_a)
        checkpoints.append((sc_a, aloc_a, arr_a))

        # Fase B (70%): escolhe o melhor checkpoint pela validação (com margem mínima) e otimiza estantes
        checkpoints.sort(key=lambda t: t[0])
        melhor_sc_b, base_b_aloc, base_b_arr = checkpoints[0]
        if melhor_sc_b >= sc_cand0 - 0.002:
            base_b_aloc, base_b_arr = cand0_aloc, melhor_arranjo.copy()
        fix_opt_b = fix_opt_base if base_b_aloc is cand0_aloc else _fixar_com_cache(base_b_aloc, pedidos_opt)
        estado = _EstadoIncremental(fix_opt_b, base_b_aloc, base_b_arr, skus, pedidos_opt)
        melhor_opt_soma = estado.soma_total
        melhor_opt_aloc = copy.deepcopy(estado.alocacao)
        melhor_opt_arr = estado.arranjo.copy()

        cap_gulosa = capacidades[gulosa]
        ruas_lista = sorted(cap_gulosa)
        ocupacao = {r: 0 for r in ruas_lista}
        for r in estado.arranjo.tolist():
            ocupacao[int(r)] = ocupacao.get(int(r), 0) + 1

        passos_sa_lg = max(1, (passos_lg * 2) // 3)
        fator_lg = (temp_fim / temp_ini) ** (1.0 / passos_sa_lg) if passos_lg > 0 else 1.0
        temp = temp_ini

        for step_b in range(passos_lg):
            t_atual = 0.0 if step_b >= passos_sa_lg else temp
            r1 = int(gerador.integers(0, n))
            ant_rua = int(estado.arranjo[r1])
            ruas_livres = [r for r in ruas_lista if r != ant_rua and ocupacao[r] < cap_gulosa[r]]
            if ruas_livres and gerador.random() < 0.35:
                rua_dest = ruas_livres[int(gerador.integers(0, len(ruas_livres)))]
                if estado.tentar_mover_estante(r1, None, rua_dest, t_atual, gerador):
                    ocupacao[ant_rua] -= 1
                    ocupacao[rua_dest] += 1
                    if estado.soma_total < melhor_opt_soma:
                        melhor_opt_soma = estado.soma_total
                        melhor_opt_aloc = copy.deepcopy(estado.alocacao)
                        melhor_opt_arr = estado.arranjo.copy()
            elif n >= 2:
                r2 = int(gerador.integers(0, n))
                if r1 != r2 and estado.arranjo[r1] != estado.arranjo[r2]:
                    if estado.tentar_mover_estante(r1, r2, None, t_atual, gerador):
                        if estado.soma_total < melhor_opt_soma:
                            melhor_opt_soma = estado.soma_total
                            melhor_opt_aloc = copy.deepcopy(estado.alocacao)
                            melhor_opt_arr = estado.arranjo.copy()
            temp *= fator_lg

        aloc_b, arr_b = _ordenar_longarinas_por_penetracao(melhor_opt_aloc, melhor_opt_arr)
        sc_b = _score_val(aloc_b, arr_b)
        checkpoints.append((sc_b, aloc_b, arr_b))
        checkpoints.sort(key=lambda t: t[0])
        if checkpoints[0][0] < sc_cand0 - 0.002:
            _, melhor_alocacao, melhor_arranjo = checkpoints[0]
        else:
            melhor_alocacao, melhor_arranjo = cand0_aloc, melhor_arranjo.copy()

    # Mantém invariante: estantes ordenadas por penetração decrescente
    melhor_alocacao, melhor_arranjo = _ordenar_longarinas_por_penetracao(melhor_alocacao, melhor_arranjo)

    # Avaliador reconstruído sobre a alocação final; nunca regride em relação ao guloso no conjunto de treino
    avaliador_final = (
        rotas.construir_avaliador(documento, melhor_alocacao, pedidos, parada=parada)
        if pedidos is not None
        else avaliador
    )
    cache_gul = fixada_gulosa._cache if isinstance(fixada_gulosa, subgrafo.FixadaBaia) else None
    fixadas_finais = {}
    for c in candidatas:
        if capacidades[c] == capacidades[gulosa]:
            fx = avaliador_final.fixar(c)
            if cache_gul is not None and isinstance(fx, subgrafo.FixadaBaia) and c == gulosa:
                fx._cache = cache_gul
            fixadas_finais[c] = fx

    final = sorted(
        ((fixadas_finais[c].avaliar(melhor_arranjo)[0], c) for c in fixadas_finais),
        key=lambda x: x[0],
    )
    distancia_final, escolhida = final[0]
    if distancia_final > distancia_gulosa:
        melhor_alocacao = copy.deepcopy(avaliador.alocacao)
        melhor_arranjo = arranjo_inicial.copy()
        avaliador_final = avaliador
        final = sorted(
            ((avaliador_final.fixar(c).avaliar(melhor_arranjo)[0], c)
             for c in candidatas if capacidades[c] == capacidades[gulosa]),
            key=lambda x: x[0],
        )
        distancia_final, escolhida = final[0]
        _, ativos = avaliador_final.fixar(escolhida).avaliar(melhor_arranjo)
    else:
        _, ativos = fixadas_finais[escolhida].avaliar(melhor_arranjo)

    busca = Busca(
        candidatas, ranking, final, ingenua, distancia_ingenua, gulosa, distancia_gulosa,
        escolhida, distancia_final, melhor_arranjo, ativos, iteracoes, embaralhado,
    )
    return busca, melhor_alocacao


def avaliar_aleatorio_sku(
    documento: dict,
    skus: dados.Skus,
    pedidos: dados.Pedidos,
    n_seeds: int = 10,
    semente: int = 1,
    parada: str = "aresta",
) -> dict:
    """Mede a distância média embaralhando SKUs diretamente por todas as vagas do galpão (`n_seeds` seeds)."""
    candidatas = grafo.candidatas(documento)
    todos_skus = list(skus.classe)
    dists: list[float] = []
    cache_baia_por_cand: dict[tuple, dict] = {}

    for offset in range(n_seeds):
        rng = np.random.default_rng(semente + offset)
        ordem = rng.permutation(len(todos_skus))
        pen_falsa = {todos_skus[idx]: len(todos_skus) - pos for pos, idx in enumerate(ordem.tolist())}
        aloc = empacotar(documento, skus, pen_falsa)
        av = rotas.construir_avaliador(documento, aloc, pedidos, parada=parada)
        cand = candidatas[int(rng.integers(0, len(candidatas)))]
        fix = av.fixar(cand)
        if isinstance(fix, subgrafo.FixadaBaia):
            fix._cache = cache_baia_por_cand.setdefault(cand, {(): (0, 0)})
        cap = fix.compilada.capacidade
        vagas_todas = [rua for rua in sorted(cap) for _ in range(cap[rua])]
        rng.shuffle(vagas_todas)
        arr = np.array(vagas_todas[:len(aloc.longarinas)], dtype=np.int64)
        # No modo baia, também embaralha os offsets entre vagas livres de cada rua
        if isinstance(fix, subgrafo.FixadaBaia):
            offs_por_rua: dict[int, list[int]] = {}
            for r, off_lista in fix._offsets_rua.items():
                copia = list(off_lista)
                rng.shuffle(copia)
                offs_por_rua[r] = copia
            usados: dict[int, int] = {}
            offs = []
            for r in arr.tolist():
                k = usados.get(r, 0)
                offs.append(offs_por_rua[r][k])
                usados[r] = k + 1
            d_m, _ = fix.avaliar(arr, offsets=offs)
        else:
            d_m, _ = fix.avaliar(arr)
        dists.append(float(d_m))

    return {
        "media_m": float(np.mean(dists)),
        "desvio_m": float(np.std(dists)),
        "n_seeds": int(n_seeds),
    }


def _registrar_dummy_para_modelo(avaliador, iteracoes, semente):
    return otimizar_afinidade_sa(avaliador, iteracoes, semente)[0]


__all__ = [
    "Longarina",
    "avaliar_aleatorio_sku",
    "menor_caminho",
    "otimizar_afinidade_sa",
]
