"""Populações-base por condição de saúde, usadas nos indicadores de Boas
Práticas (C1-C7). Complementa app/indicators/populacao.py (que trata da
vinculação pessoa<->equipe em si).

Tabelas confirmadas via scripts/inspect_schema.py:
- tb_problema (co_prontuario, co_cid10, co_ciap, co_unico_problema)
- tb_problema_evolucao (co_unico_problema, co_situacao_problema [0=Ativo,
  1=Latente, 2=Resolvido], co_sequencial_evolucao -- usamos a evolução com
  maior sequencial por problema como situação atual)
- tb_prontuario.co_cidadao liga o problema ao cidadão
- tb_cid10.nu_cid10 (texto, ex.: 'E109'), tb_ciap.co_ciap (texto, ex.: 'T90')
"""

from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session


def pessoas_com_condicao_ativa(
    sessao: Session, cid_prefixos: list[str], ciap_codigos: list[str]
) -> set[int]:
    """Cidadãos (co_seq_cidadao) com problema/condição ATIVA cujo CID-10 comece
    com algum dos prefixos informados, ou cujo CIAP-2 esteja na lista."""
    condicoes_sql = []
    params: dict = {}
    if cid_prefixos:
        condicoes_sql.append(
            "cid.nu_cid10 LIKE ANY(:cid_prefixos)"
        )
        params["cid_prefixos"] = [f"{p}%" for p in cid_prefixos]
    if ciap_codigos:
        condicoes_sql.append("ciap.co_ciap = ANY(:ciap_codigos)")
        params["ciap_codigos"] = ciap_codigos
    if not condicoes_sql:
        return set()

    sql = text(
        f"""
        SELECT DISTINCT pr.co_cidadao
        FROM tb_problema p
        JOIN tb_prontuario pr ON pr.co_seq_prontuario = p.co_prontuario
        JOIN tb_problema_evolucao pe ON pe.co_unico_problema = p.co_unico_problema
        LEFT JOIN tb_cid10 cid ON cid.co_cid10 = p.co_cid10
        LEFT JOIN tb_ciap ciap ON ciap.co_seq_ciap = p.co_ciap
        WHERE pe.co_sequencial_evolucao = (
            SELECT max(pe2.co_sequencial_evolucao) FROM tb_problema_evolucao pe2
            WHERE pe2.co_unico_problema = p.co_unico_problema
        )
        AND pe.co_situacao_problema = 0
        AND ({' OR '.join(condicoes_sql)})
        """
    )
    linhas = sessao.execute(sql, params).fetchall()
    return {r[0] for r in linhas}


def pessoas_com_diabetes(sessao: Session) -> set[int]:
    """CID-10 E10/E11/E14, CIAP-2 T89/T90 -- ficha técnica C4/R4."""
    return pessoas_com_condicao_ativa(sessao, ["E10", "E11", "E14"], ["T89", "T90"])


def pessoas_com_hipertensao(sessao: Session) -> set[int]:
    """CID-10 I10-I15.9/O10-O11, CIAP-2 K86/K87 -- ficha técnica C5/R5."""
    return pessoas_com_condicao_ativa(
        sessao, ["I10", "I11", "I12", "I13", "I14", "I15", "O10", "O11"], ["K86", "K87"]
    )


def criancas_ate_2_anos(sessao: Session, competencia_fim: date) -> set[int]:
    """Cidadãos ativos com idade <= 2 anos completos na data de referência."""
    sql = text(
        """
        SELECT co_seq_cidadao FROM tb_cidadao
        WHERE st_ativo = 1 AND dt_nascimento > (:ref - interval '2 years')
        """
    )
    return {r[0] for r in sessao.execute(sql, {"ref": competencia_fim}).fetchall()}


def idosos_60_mais(sessao: Session, competencia_fim: date) -> set[int]:
    """Cidadãos ativos com 60 anos ou mais na data de referência."""
    sql = text(
        """
        SELECT co_seq_cidadao FROM tb_cidadao
        WHERE st_ativo = 1 AND dt_nascimento <= (:ref - interval '60 years')
        """
    )
    return {r[0] for r in sessao.execute(sql, {"ref": competencia_fim}).fetchall()}


def gestantes_puerperas(
    sessao: Session, competencia_inicio: date, competencia_fim: date
) -> dict[int, dict]:
    """Gestantes/puérperas (ficha técnica C3/R3) com gestação ou puerpério
    sobrepondo o quadrimestre avaliado.

    CIAP-2 W78/W79/W81/W84/W85 ou CID-10 O10-O99 (exclui O00-O09, que cobre os
    códigos de aborto excluídos pela ficha técnica) ou Z34/Z35 (supervisão de
    gravidez). Encerramento da gestação = data de fim do problema, ou 294 dias
    após o início quando não há data de fim registrada (a maioria dos casos
    nesta base). Puerpério = até 42 dias após o encerramento.

    Quando a pessoa tem mais de um episódio de gestação registrado, usa-se o
    mais recente que sobrepõe o quadrimestre.
    """
    sql = text(
        """
        WITH problemas_gestacao AS (
            SELECT pr.co_cidadao,
                   pe.dt_inicio_problema AS dt_inicio,
                   coalesce(pe.dt_fim_problema, pe.dt_inicio_problema + 294) AS dt_fim_gestacao
            FROM tb_problema p
            JOIN tb_prontuario pr ON pr.co_seq_prontuario = p.co_prontuario
            JOIN tb_problema_evolucao pe ON pe.co_unico_problema = p.co_unico_problema
            LEFT JOIN tb_cid10 cid ON cid.co_cid10 = p.co_cid10
            LEFT JOIN tb_ciap ciap ON ciap.co_seq_ciap = p.co_ciap
            WHERE pe.co_sequencial_evolucao = (
                SELECT max(pe2.co_sequencial_evolucao) FROM tb_problema_evolucao pe2
                WHERE pe2.co_unico_problema = p.co_unico_problema
            )
            AND pe.dt_inicio_problema IS NOT NULL
            AND (
                ciap.co_ciap IN ('W78', 'W79', 'W81', 'W84', 'W85')
                OR cid.nu_cid10 SIMILAR TO 'O(1[0-9]|[2-9][0-9])%'
                OR cid.nu_cid10 LIKE 'Z34%'
                OR cid.nu_cid10 LIKE 'Z35%'
            )
        ),
        mais_recente AS (
            SELECT DISTINCT ON (co_cidadao) co_cidadao, dt_inicio, dt_fim_gestacao
            FROM problemas_gestacao
            ORDER BY co_cidadao, dt_inicio DESC
        )
        SELECT co_cidadao, dt_inicio, dt_fim_gestacao
        FROM mais_recente
        WHERE dt_inicio <= :fim AND (dt_fim_gestacao + 42) >= :inicio
        """
    )
    linhas = sessao.execute(sql, {"inicio": competencia_inicio, "fim": competencia_fim}).fetchall()
    return {r.co_cidadao: {"dt_inicio": r.dt_inicio, "dt_fim_gestacao": r.dt_fim_gestacao} for r in linhas}
