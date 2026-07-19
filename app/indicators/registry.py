"""Catálogo dos indicadores por componente.

Fase M1 (scaffolding visual): os resultados abaixo são dados de demonstração,
fiéis aos exemplos do sistema de referência, apenas para validar o layout.
A partir do M3 cada indicador passa a ter uma função `calcular()` que roda
contra o banco do e-SUS PEC (ver app/indicators/cvat.py e afins).

Faixas de corte, numeradores/denominadores e janelas temporais vêm das notas
metodológicas oficiais (NT 30/2025-CGESCO/DESCO/SAPS/MS para o CVAT; fichas
técnicas C1-C7, B1-B6, M1-M2 e R1-R6 do gov.br/saude/saps).
"""

from app.indicators.base import Faixa, IndicadorDef


def _faixas_0_100_padrao() -> list[Faixa]:
    """Usada por C2-C7, R2-R6, B2: Regular<=25; Suficiente 25-50; Bom 50-75; Ótimo>75."""
    return [
        Faixa("Regular", "vermelho", 0, 25),
        Faixa("Suficiente", "amarelo", 25, 50),
        Faixa("Bom", "verde", 50, 75),
        Faixa("Ótimo", "azul", 75, 100),
    ]


def _faixas_mais_acesso() -> list[Faixa]:
    """C1/R1: faixa Ótimo é uma janela intermediária (>50 e <=70); acima disso já é Regular de novo."""
    return [
        Faixa("Regular", "vermelho", 0, 10),
        Faixa("Suficiente", "amarelo", 10, 30),
        Faixa("Bom", "verde", 30, 50),
        Faixa("Ótimo", "azul", 50, 70),
        Faixa("Regular", "vermelho", 70, 100),
    ]


def _faixas_score_cvat() -> list[Faixa]:
    return [
        Faixa("Regular", "vermelho", 0, 5),
        Faixa("Suficiente", "amarelo", 5, 7),
        Faixa("Bom", "verde", 7, 8.5),
        Faixa("Ótimo", "azul", 8.5, 10),
    ]


def _faixas_dimensao_cvat() -> list[Faixa]:
    return [
        Faixa("Regular", "vermelho", 0, 45),
        Faixa("Suficiente", "amarelo", 45, 65),
        Faixa("Bom", "verde", 65, 85),
        Faixa("Ótimo", "azul", 85, 100),
    ]


def _montar_vinculo() -> list[IndicadorDef]:
    return [
        IndicadorDef("cadastro", "Dimensão Cadastro", "vinculo", "%", 0, 100,
                     _faixas_dimensao_cvat(), resultado=None),
        IndicadorDef("acompanhamento", "Dimensão Acompanhamento", "vinculo", "%", 0, 100,
                     _faixas_dimensao_cvat(), resultado=None),
        IndicadorDef("score_final", "Score Final", "vinculo", "pontos", 0, 10,
                     _faixas_score_cvat(), resultado=None),
    ]


def _montar_bucal() -> list[IndicadorDef]:
    faixas_razao_pequena = [
        Faixa("Regular", "vermelho", 0, 0.25),
        Faixa("Suficiente", "amarelo", 0.25, 0.75),
        Faixa("Bom", "verde", 0.75, 1.25),
        Faixa("Ótimo", "azul", 1.25, 2),
    ]
    faixas_escovacao = [
        Faixa("Regular", "vermelho", 0, 0.25),
        Faixa("Suficiente", "amarelo", 0.25, 0.5),
        Faixa("Bom", "verde", 0.5, 1),
        Faixa("Ótimo", "azul", 1, 2),
    ]
    faixas_exodontia = [
        Faixa("Ótimo", "azul", 3, 10),
        Faixa("Bom", "verde", 10, 12),
        Faixa("Suficiente", "amarelo", 12, 14),
        Faixa("Regular", "vermelho", 14, 100),
        Faixa("Regular", "vermelho", 0, 3),
    ]
    faixas_preventivos = [
        Faixa("Regular", "vermelho", 0, 40),
        Faixa("Suficiente", "amarelo", 40, 55),
        Faixa("Bom", "verde", 55, 65),
        Faixa("Ótimo", "azul", 65, 85),
        Faixa("Regular", "vermelho", 85, 100),
    ]
    faixas_atraumatico = [
        Faixa("Regular", "vermelho", 0, 3),
        Faixa("Suficiente", "amarelo", 3, 6),
        Faixa("Bom", "verde", 6, 8),
        Faixa("Ótimo", "azul", 8, 15),
    ]
    return [
        IndicadorDef("b1", "B1 - Primeira Consulta", "bucal", "razão", 0, 2,
                     faixas_razao_pequena, resultado=None),
        IndicadorDef("b2", "B2 - Tratamentos Concluídos", "bucal", "%", 0, 100,
                     _faixas_0_100_padrao(), resultado=None),
        IndicadorDef("b3", "B3 - Taxa de Exodontias", "bucal", "%", 0, 20,
                     faixas_exodontia, polaridade="menor_melhor", resultado=None),
        IndicadorDef("b4", "B4 - Escovação Supervisionada", "bucal", "razão", 0, 2,
                     faixas_escovacao, resultado=None),
        IndicadorDef("b5", "B5 - Procedimentos Preventivos", "bucal", "%", 0, 100,
                     faixas_preventivos, resultado=None),
        IndicadorDef("b6", "B6 - Tratamentos Atraumáticos", "bucal", "%", 0, 15,
                     faixas_atraumatico, resultado=None),
    ]


def _montar_boas_praticas() -> list[IndicadorDef]:
    padrao = _faixas_0_100_padrao()
    indicadores = [
        IndicadorDef("c1", "C1 - Mais Acesso", "boas_praticas", "%", 0, 100,
                     _faixas_mais_acesso(), resultado=None),
        IndicadorDef("c2", "C2 - Desenvolvimento Infantil", "boas_praticas", "%", 0, 100,
                     padrao, resultado=None),
        IndicadorDef("c3", "C3 - Gestantes e Puérpera", "boas_praticas", "%", 0, 100,
                     padrao, resultado=None),
        IndicadorDef("c4", "C4 - Pessoas com Diabetes", "boas_praticas", "%", 0, 100,
                     padrao, resultado=None),
        IndicadorDef("c5", "C5 - Pessoas com Hipertensão", "boas_praticas", "%", 0, 100,
                     padrao, resultado=None),
        IndicadorDef("c6", "C6 - Pessoas Idosas", "boas_praticas", "%", 0, 100,
                     padrao, resultado=None),
        IndicadorDef("c7", "C7 - Prevenção do Câncer na Mulher", "boas_praticas", "%", 0, 100,
                     padrao, resultado=None),
    ]
    return indicadores


def _montar_emulti() -> list[IndicadorDef]:
    faixas_m1 = [
        Faixa("Regular", "vermelho", 0, 1),
        Faixa("Suficiente", "amarelo", 1, 2),
        Faixa("Bom", "verde", 2, 3),
        Faixa("Ótimo", "azul", 3, 5),
    ]
    faixas_m2 = [
        Faixa("Regular", "vermelho", 0, 1),
        Faixa("Suficiente", "amarelo", 1, 2.5),
        Faixa("Bom", "verde", 2.5, 5),
        Faixa("Ótimo", "azul", 5, 10),
    ]
    return [
        IndicadorDef("m1", "M1 - Média de Atendimentos por Pessoa", "emulti", "média", 0, 5,
                     faixas_m1, resultado=None),
        IndicadorDef("m2", "M2 - Ações Interprofissionais/Compartilhadas", "emulti", "média", 0, 10,
                     faixas_m2, resultado=None),
    ]


def _montar_ribeirinha() -> list[IndicadorDef]:
    padrao = _faixas_0_100_padrao()
    return [
        IndicadorDef("r1", "R1 - Mais Acesso", "ribeirinha", "%", 0, 100,
                     _faixas_mais_acesso(), resultado=None),
        IndicadorDef("r2", "R2 - Desenvolvimento Infantil", "ribeirinha", "%", 0, 100,
                     padrao, resultado=None),
        IndicadorDef("r3", "R3 - Gestantes e Puérpera", "ribeirinha", "%", 0, 100,
                     padrao, resultado=None),
        IndicadorDef("r4", "R4 - Pessoas com Diabetes", "ribeirinha", "%", 0, 100,
                     padrao, resultado=None),
        IndicadorDef("r5", "R5 - Pessoas com Hipertensão", "ribeirinha", "%", 0, 100,
                     padrao, resultado=None),
        IndicadorDef("r6", "R6 - Prevenção do Câncer na Mulher", "ribeirinha", "%", 0, 100,
                     padrao, resultado=None),
    ]


COMPONENTES = [
    {"id": "vinculo", "label": "Vínculo", "montar": _montar_vinculo},
    {"id": "bucal", "label": "Bucal", "montar": _montar_bucal},
    {"id": "boas_praticas", "label": "Boas Práticas", "montar": _montar_boas_praticas},
    {"id": "emulti", "label": "Emulti", "montar": _montar_emulti},
    {"id": "ribeirinha", "label": "Ribeirinha", "montar": _montar_ribeirinha},
]


def listar_componentes() -> list[dict]:
    return [{"id": c["id"], "label": c["label"]} for c in COMPONENTES]


def obter_indicadores(componente_id: str) -> list[IndicadorDef]:
    componente = next((c for c in COMPONENTES if c["id"] == componente_id), None)
    if componente is None:
        raise ValueError(f"Componente desconhecido: {componente_id}")
    return componente["montar"]()


def obter_indicador(codigo: str) -> IndicadorDef | None:
    for componente in COMPONENTES:
        for indicador in componente["montar"]():
            if indicador.codigo == codigo:
                return indicador
    return None


def listar_qualidade_cadastros() -> list[dict]:
    """Painel 'Qualidade dos Cadastros' (CVAT): contagem de cadastros por tipo,
    nas categorias Corrigir/Atualizar/Cadastro Ok/Inativos."""
    return [
        {"id": "individuais", "label": "1 - Individuais", "valor": None},
        {"id": "domiciliares", "label": "2 - Domiciliares e Territoriais", "valor": None},
    ]
