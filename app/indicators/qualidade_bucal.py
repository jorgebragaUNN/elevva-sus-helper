"""Componente de Qualidade -- Equipe de Saúde Bucal (B1-B6). Fichas técnicas:
gov.br/saude/saps, publicações/fichas-técnicas/equipe-de-saude-bucal.

A eSB não tem população própria: herda a população da(s) eSF/eAP de
referência (tb_vinculacao_equipes, ver populacao.equipes_referencia_esb).
Não ajustei o denominador pela regra de carga horária (eSB 20h vinculada a
uma eSF 40h conta a população ÷2) -- não encontrei carga horária confiável
por equipe em tb_equipe para essa distinção nesta base.

Procedimentos (B3/B5/B6) são identificados no campo texto
`ds_filtro_procedimentos` de tb_fat_atendimento_odonto (formato
"|codigo1|codigo2|", pode ter tanto códigos SIGTAP quanto códigos internos
"ABPOxxx"/"ABPGxxx" do e-SUS PEC para o mesmo procedimento).
"""

from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.indicators import populacao
from app.indicators.qualidade_esf import ResultadoBoaPratica

CODIGOS_EXODONTIA = ["0414020120", "0414020138", "0414020146", "0414020430", "ABPO011", "ABPO012"]
CODIGOS_PREVENTIVOS = [
    "0101020058", "ABPO003",  # cariostático
    "0101020066", "ABPO004",  # selante
    "0101020082", "ABPO010",  # evidenciação de placa
    "0101020104", "ABPO015",  # orientação de higiene bucal
    "0307030040", "ABPO016",  # profilaxia/remoção de placa
]
CODIGOS_RESTAURADORES = [
    "0307010023", "0307010031", "0307010040", "0307010074", "0307010082",
    "0307010090", "0307010104", "0307010112", "0307010120", "0307010139",
    "ABPO021", "ABPO022", "ABPO023",
]
CODIGOS_ART = ["0307010074"]
CODIGOS_TODOS_PROCEDIMENTOS = CODIGOS_EXODONTIA + CODIGOS_PREVENTIVOS + CODIGOS_RESTAURADORES

# tb_dim_tipo_consulta_odonto: 1 = Primeira consulta odontológica programática.
TIPO_CONSULTA_PRIMEIRA_PROGRAMATICA = 1


def _condicao_contem_algum(coluna: str, codigos: list[str]) -> str:
    partes = " OR ".join(f"{coluna} LIKE '%|{c}|%'" for c in codigos)
    return f"({partes})"


def _populacao_referencia_geral(sessao: Session) -> set[int]:
    referencias = populacao.equipes_referencia_esb(sessao)
    ines = list({r["nu_ine_referencia"] for r in referencias})
    return populacao.cidadaos_vinculados_a_equipes(sessao, ines)


def calcular_b1_primeira_consulta(sessao: Session, competencia_inicio: date, competencia_fim: date) -> ResultadoBoaPratica:
    """B1 -- nº de pessoas com 1ª consulta odontológica programática pela eSB
    no quadrimestre ÷ população de referência (eSF/eAP vinculada à eSB)."""
    populacao_referencia = _populacao_referencia_geral(sessao)
    if not populacao_referencia:
        return ResultadoBoaPratica(valor=0.0, numerador=0, denominador=0)

    sql = text(
        """
        SELECT count(DISTINCT fp.co_cidadao)
        FROM tb_fat_atendimento_odonto ao
        JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ao.co_fat_cidadao_pec
        WHERE ao.dt_inicial_atendimento::date BETWEEN :inicio AND :fim
          AND ao.co_dim_tipo_consulta = :tipo_primeira
        """
    )
    numerador = sessao.execute(
        sql, {"inicio": competencia_inicio, "fim": competencia_fim, "tipo_primeira": TIPO_CONSULTA_PRIMEIRA_PROGRAMATICA}
    ).scalar() or 0
    denominador = len(populacao_referencia)
    valor = round(numerador / denominador, 2) if denominador else 0.0  # razão, não percentual
    return ResultadoBoaPratica(valor=valor, numerador=numerador, denominador=denominador)


def calcular_b2_tratamento_concluido(sessao: Session, competencia_inicio: date, competencia_fim: date) -> ResultadoBoaPratica:
    """B2 -- nº de pessoas com tratamento odontológico concluído ÷ nº de
    pessoas com 1ª consulta odontológica programática, no quadrimestre."""
    sql = text(
        """
        SELECT
            count(DISTINCT fp.co_cidadao) FILTER (WHERE ao.co_dim_tipo_consulta = :tipo_primeira) AS primeira_consulta,
            count(DISTINCT fp.co_cidadao) FILTER (WHERE ao.st_conduta_tratamento_concluid = 1) AS tratamento_concluido
        FROM tb_fat_atendimento_odonto ao
        JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ao.co_fat_cidadao_pec
        WHERE ao.dt_inicial_atendimento::date BETWEEN :inicio AND :fim
        """
    )
    r = sessao.execute(
        sql, {"inicio": competencia_inicio, "fim": competencia_fim, "tipo_primeira": TIPO_CONSULTA_PRIMEIRA_PROGRAMATICA}
    ).one()
    denominador = r.primeira_consulta or 0
    numerador = r.tratamento_concluido or 0
    valor = round(numerador / denominador * 100, 2) if denominador else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=numerador, denominador=denominador)


def calcular_b3_taxa_exodontia(sessao: Session, competencia_inicio: date, competencia_fim: date) -> ResultadoBoaPratica:
    """B3 -- % de atendimentos com exodontia entre todos os atendimentos com
    procedimento individual (preventivo, curativo ou exodontia). Polaridade
    invertida: quanto menor, melhor."""
    sql = text(
        f"""
        SELECT
            count(*) FILTER (WHERE {_condicao_contem_algum('ao.ds_filtro_procedimentos', CODIGOS_EXODONTIA)}) AS exodontias,
            count(*) FILTER (WHERE {_condicao_contem_algum('ao.ds_filtro_procedimentos', CODIGOS_TODOS_PROCEDIMENTOS)}) AS todos
        FROM tb_fat_atendimento_odonto ao
        WHERE ao.dt_inicial_atendimento::date BETWEEN :inicio AND :fim
        """
    )
    r = sessao.execute(sql, {"inicio": competencia_inicio, "fim": competencia_fim}).one()
    denominador = r.todos or 0
    numerador = r.exodontias or 0
    valor = round(numerador / denominador * 100, 2) if denominador else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=numerador, denominador=denominador)


def calcular_b4_escovacao_supervisionada(sessao: Session, competencia_inicio: date, competencia_fim: date) -> ResultadoBoaPratica:
    """B4 -- nº de crianças de 6-12 anos participantes de escovação dental
    supervisionada (ação coletiva, SIGTAP 0101020031) pela eSB, no
    quadrimestre, ÷ crianças de 6-12 anos na população de referência.

    Usa a contagem agregada de participantes da própria atividade coletiva
    (nu_participantes_registrados), não uma lista nominal -- a tabela de
    atividade coletiva não guarda a lista de participantes por criança de
    forma confiável nesta base (mesma limitação encontrada no CVAT/MIAC)."""
    populacao_referencia = _populacao_referencia_geral(sessao)
    if not populacao_referencia:
        return ResultadoBoaPratica(valor=0.0, numerador=0, denominador=0)

    sql_criancas = text(
        """
        SELECT count(*) FROM tb_cidadao
        WHERE st_ativo = 1 AND co_seq_cidadao = ANY(:ids)
          AND dt_nascimento > (:fim - interval '13 years')
          AND dt_nascimento <= (:fim - interval '6 years')
        """
    )
    denominador = sessao.execute(
        sql_criancas, {"ids": list(populacao_referencia), "fim": competencia_fim}
    ).scalar() or 0

    sql_participantes = text(
        """
        SELECT coalesce(sum(fac.nu_participantes_registrados), 0)
        FROM tb_fat_atividade_coletiva fac
        JOIN tb_dim_procedimento dp ON dp.co_seq_dim_procedimento = fac.co_dim_procedimento
        JOIN tb_dim_tempo dt ON dt.co_seq_dim_tempo = fac.co_dim_tempo
        WHERE dp.co_proced = '0101020031' AND dt.dt_registro BETWEEN :inicio AND :fim
        """
    )
    numerador = sessao.execute(sql_participantes, {"inicio": competencia_inicio, "fim": competencia_fim}).scalar() or 0

    valor = round(numerador / denominador, 2) if denominador else 0.0  # razão, não percentual
    return ResultadoBoaPratica(valor=valor, numerador=numerador, denominador=denominador)


def calcular_b5_procedimentos_preventivos(sessao: Session, competencia_inicio: date, competencia_fim: date) -> ResultadoBoaPratica:
    """B5 -- % de atendimentos com procedimento preventivo (cariostático,
    selante, evidenciação de placa, orientação de higiene, profilaxia) entre
    todos os atendimentos com procedimento individual."""
    sql = text(
        f"""
        SELECT
            count(*) FILTER (WHERE {_condicao_contem_algum('ao.ds_filtro_procedimentos', CODIGOS_PREVENTIVOS)}) AS preventivos,
            count(*) FILTER (WHERE {_condicao_contem_algum('ao.ds_filtro_procedimentos', CODIGOS_TODOS_PROCEDIMENTOS)}) AS todos
        FROM tb_fat_atendimento_odonto ao
        WHERE ao.dt_inicial_atendimento::date BETWEEN :inicio AND :fim
        """
    )
    r = sessao.execute(sql, {"inicio": competencia_inicio, "fim": competencia_fim}).one()
    denominador = r.todos or 0
    numerador = r.preventivos or 0
    valor = round(numerador / denominador * 100, 2) if denominador else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=numerador, denominador=denominador)


def calcular_b6_tratamento_atraumatico(sessao: Session, competencia_inicio: date, competencia_fim: date) -> ResultadoBoaPratica:
    """B6 -- % de atendimentos com Tratamento Restaurador Atraumático (ART)
    entre todos os atendimentos com procedimento restaurador."""
    sql = text(
        f"""
        SELECT
            count(*) FILTER (WHERE {_condicao_contem_algum('ao.ds_filtro_procedimentos', CODIGOS_ART)}) AS art,
            count(*) FILTER (WHERE {_condicao_contem_algum('ao.ds_filtro_procedimentos', CODIGOS_RESTAURADORES)}) AS todos
        FROM tb_fat_atendimento_odonto ao
        WHERE ao.dt_inicial_atendimento::date BETWEEN :inicio AND :fim
        """
    )
    r = sessao.execute(sql, {"inicio": competencia_inicio, "fim": competencia_fim}).one()
    denominador = r.todos or 0
    numerador = r.art or 0
    valor = round(numerador / denominador * 100, 2) if denominador else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=numerador, denominador=denominador)
