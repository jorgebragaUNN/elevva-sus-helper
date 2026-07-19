"""Painel 'Qualidade dos Cadastros' -- classifica os cadastros individuais e
domiciliares/territoriais em Corrigir / Atualizar / Cadastro Ok / Inativos.

'Cidadãos' (a 3ª linha do painel) ainda não tem regra própria definida com
confiança e continua em modo demonstração -- ver nota em routes.py.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session


@dataclass
class QualidadeCadastro:
    corrigir: int
    atualizar: int
    cadastro_ok: int
    inativos: int


def calcular_individuais(sessao: Session, competencia_fim: date) -> QualidadeCadastro:
    data_corte = competencia_fim.replace(year=competencia_fim.year - 2)
    sql = text(
        """
        SELECT
            count(*) FILTER (WHERE st_ativo = 1 AND nu_cns IS NULL AND nu_cpf IS NULL) AS corrigir,
            count(*) FILTER (
                WHERE st_ativo = 1 AND (nu_cns IS NOT NULL OR nu_cpf IS NOT NULL)
                  AND coalesce(dt_atualizado, dt_atualizado_cadsus) < :data_corte
            ) AS atualizar,
            count(*) FILTER (
                WHERE st_ativo = 1 AND (nu_cns IS NOT NULL OR nu_cpf IS NOT NULL)
                  AND coalesce(dt_atualizado, dt_atualizado_cadsus) >= :data_corte
            ) AS cadastro_ok,
            count(*) FILTER (WHERE st_ativo = 0) AS inativos
        FROM tb_cidadao
        """
    )
    r = sessao.execute(sql, {"data_corte": data_corte}).one()
    return QualidadeCadastro(corrigir=r.corrigir, atualizar=r.atualizar,
                              cadastro_ok=r.cadastro_ok, inativos=r.inativos)


def calcular_domiciliares(sessao: Session, competencia_fim: date) -> QualidadeCadastro:
    data_corte = competencia_fim.replace(year=competencia_fim.year - 2)
    sql = text(
        """
        SELECT
            count(*) FILTER (WHERE st_ativo = 1 AND coalesce(st_possui_inconsistencia, 0) = 1) AS corrigir,
            count(*) FILTER (
                WHERE st_ativo = 1 AND coalesce(st_possui_inconsistencia, 0) = 0
                  AND dt_ultima_atualizacao < :data_corte
            ) AS atualizar,
            count(*) FILTER (
                WHERE st_ativo = 1 AND coalesce(st_possui_inconsistencia, 0) = 0
                  AND dt_ultima_atualizacao >= :data_corte
            ) AS cadastro_ok,
            count(*) FILTER (WHERE st_ativo = 0) AS inativos
        FROM tb_cds_domicilio
        """
    )
    r = sessao.execute(sql, {"data_corte": data_corte}).one()
    return QualidadeCadastro(corrigir=r.corrigir, atualizar=r.atualizar,
                              cadastro_ok=r.cadastro_ok, inativos=r.inativos)
