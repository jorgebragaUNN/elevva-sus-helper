"""CVAT -- Componente de Vínculo e Acompanhamento Territorial.

Regras: NT 30/2025-CGESCO/DESCO/SAPS/MS. Parâmetro de pessoas vinculadas:
Portaria SAPS/MS nº 161/2024, Anexo III (ver app/indicators/parametros_cvat.py).
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.indicators import populacao
from app.indicators.parametros_cvat import parametro_esf

LIMITE_LISTA_PENDENTES = 500


@dataclass
class ResultadoCvat:
    valor: float  # percentual (0-100) usado no card do indicador
    pontos: float  # pontuação oficial (X ou Y) usada no Score Final
    numerador: float
    denominador: float


def _classificar(resultado_pct: float, pontos_por_faixa: tuple[float, float, float, float]) -> float:
    """pontos_por_faixa = (regular, suficiente, bom, otimo)"""
    regular, suficiente, bom, otimo = pontos_por_faixa
    if resultado_pct > 85:
        return otimo
    if resultado_pct >= 65:
        return bom
    if resultado_pct >= 45:
        return suficiente
    return regular


def calcular_dimensao_cadastro(sessao: Session, competencia_fim: date) -> ResultadoCvat:
    equipes = populacao.listar_equipes(sessao, "vinculo")
    populacao_por_equipe = populacao.pessoas_cadastradas_por_equipe(sessao, competencia_fim)
    parametro = parametro_esf()

    soma_pontuado = sum(populacao_por_equipe.get(e.nu_ine, populacao.PopulacaoEquipe(e.nu_ine, 0, 0)).pontuado
                         for e in equipes)
    soma_parametro = parametro * len(equipes) if equipes else 0

    resultado_pct = (soma_pontuado / soma_parametro * 100) if soma_parametro else 0.0
    pontos = _classificar(resultado_pct, (0.75, 1.50, 2.25, 3.00))
    return ResultadoCvat(valor=round(resultado_pct, 2), pontos=pontos,
                          numerador=soma_pontuado, denominador=soma_parametro)


def calcular_dimensao_acompanhamento(sessao: Session, competencia_fim: date) -> ResultadoCvat:
    equipes = populacao.listar_equipes(sessao, "vinculo")
    acompanhamento_por_equipe = populacao.pessoas_acompanhadas_por_equipe(sessao, competencia_fim)
    parametro = parametro_esf()

    soma_pontuado = sum(
        acompanhamento_por_equipe.get(e.nu_ine, populacao.AcompanhamentoEquipe(e.nu_ine, 0, 0, 0, 0)).pontuado
        for e in equipes
    )
    soma_parametro = parametro * len(equipes) if equipes else 0

    resultado_pct = (soma_pontuado / soma_parametro * 100) if soma_parametro else 0.0
    pontos = _classificar(resultado_pct, (1.75, 3.50, 5.25, 7.00))
    return ResultadoCvat(valor=round(resultado_pct, 2), pontos=pontos,
                          numerador=soma_pontuado, denominador=soma_parametro)


def calcular_score_final(sessao: Session, competencia_fim: date) -> ResultadoCvat:
    """Score Final (NT 30/2025) = X (Dimensão Cadastro) + Y (Dimensão Acompanhamento).

    Não inclui o bônus de satisfação do usuário (app Meu SUS Digital): essa
    informação não está disponível no banco do e-SUS PEC.
    """
    cadastro = calcular_dimensao_cadastro(sessao, competencia_fim)
    acompanhamento = calcular_dimensao_acompanhamento(sessao, competencia_fim)
    total = round(cadastro.pontos + acompanhamento.pontos, 2)
    return ResultadoCvat(valor=total, pontos=total, numerador=total, denominador=10)


def listar_pendentes(sessao: Session, codigo: str, competencia_fim: date) -> list[dict]:
    """Lista nominal de pessoas vinculadas (grupo 'vinculo': eSF/eAP) que não
    atendem ao critério do indicador -- para a equipe corrigir a tempo."""
    if codigo == "cadastro":
        data_corte = competencia_fim.replace(year=competencia_fim.year - 2)
        sql = text(
            """
            SELECT c.no_cidadao AS nome, coalesce(c.nu_cns, c.nu_cpf, '-') AS documento,
                   c.dt_nascimento, e.no_equipe,
                   CASE
                       WHEN nf.co_cidadao IS NULL THEN 'Sem cadastro domiciliar/territorial vinculado'
                       WHEN nf.dt_ultima_atualizacao < :data_corte THEN 'Cadastro domiciliar desatualizado (> 24 meses)'
                       ELSE 'Cadastro individual desatualizado (> 24 meses)'
                   END AS criterio
            FROM tb_cidadao c
            JOIN tb_cidadao_vinculacao_equipe v ON v.co_cidadao = c.co_seq_cidadao
            JOIN tb_equipe e ON e.nu_ine = v.nu_ine
            JOIN tb_tipo_equipe te ON te.co_seq_tipo_equipe = e.tp_equipe
            LEFT JOIN (
                SELECT co_cidadao, nu_ine, max(dt_ultima_atualizacao) AS dt_ultima_atualizacao
                FROM tb_cidadao_nucleo_familiar
                GROUP BY co_cidadao, nu_ine
            ) nf ON nf.co_cidadao = c.co_seq_cidadao AND nf.nu_ine = v.nu_ine
            WHERE c.st_ativo = 1 AND e.st_ativo = 1
              AND te.sg_tipo_equipe IN ('ESF', 'EAP')
              AND coalesce(c.st_fora_area, 0) = 0
              AND coalesce(v.st_saida_cadastro_territorio, 0) = 0
              AND coalesce(v.st_saida_cadastro_obito, 0) = 0
              AND (
                    coalesce(v.dt_atualizacao_cadastro::date, c.dt_atualizado, c.dt_atualizado_cadsus) < :data_corte
                    OR nf.co_cidadao IS NULL
                    OR nf.dt_ultima_atualizacao < :data_corte
              )
            ORDER BY c.no_cidadao
            LIMIT :limite
            """
        )
    elif codigo == "acompanhamento":
        data_corte = competencia_fim.replace(year=competencia_fim.year - 1)
        sql = text(
            """
            WITH contatos AS (
                SELECT fp.co_cidadao AS co_cidadao, ai.dt_inicial_atendimento::date AS dt_contato, 'pratica' AS categoria
                FROM tb_fat_atendimento_individual ai
                JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
                WHERE ai.dt_inicial_atendimento::date >= :data_corte
                UNION ALL
                SELECT fp.co_cidadao, ao.dt_inicial_atendimento::date, 'pratica'
                FROM tb_fat_atendimento_odonto ao
                JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ao.co_fat_cidadao_pec
                WHERE ao.dt_inicial_atendimento::date >= :data_corte
                UNION ALL
                SELECT fp.co_cidadao, dt.dt_registro, 'pratica'
                FROM tb_fat_visita_domiciliar vd
                JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = vd.co_fat_cidadao_pec
                JOIN tb_dim_tempo dt ON dt.co_seq_dim_tempo = vd.co_dim_tempo
                WHERE dt.dt_registro >= :data_corte
                UNION ALL
                SELECT c.co_seq_cidadao, f.dt_ficha::date, 'procedimento'
                FROM tb_cds_vacinacao v
                JOIN tb_cds_ficha_vacinacao f ON f.co_seq_cds_ficha_vacinacao = v.co_cds_ficha_vacinacao
                JOIN tb_cidadao c ON c.nu_cns = v.nu_cartao_sus
                WHERE v.nu_cartao_sus IS NOT NULL AND f.dt_ficha::date >= :data_corte
            ),
            contagem AS (
                SELECT co_cidadao, count(DISTINCT dt_contato) AS qt_contatos,
                       count(*) FILTER (WHERE categoria = 'pratica') AS qt_praticas
                FROM contatos GROUP BY co_cidadao
            )
            SELECT c.no_cidadao AS nome, coalesce(c.nu_cns, c.nu_cpf, '-') AS documento,
                   c.dt_nascimento, e.no_equipe,
                   'Menos de 2 contatos assistenciais nos últimos 12 meses (ou nenhum deles prática de cuidado)' AS criterio
            FROM tb_cidadao c
            JOIN tb_cidadao_vinculacao_equipe v ON v.co_cidadao = c.co_seq_cidadao
            JOIN tb_equipe e ON e.nu_ine = v.nu_ine
            JOIN tb_tipo_equipe te ON te.co_seq_tipo_equipe = e.tp_equipe
            LEFT JOIN contagem cg ON cg.co_cidadao = c.co_seq_cidadao
            WHERE c.st_ativo = 1 AND e.st_ativo = 1
              AND te.sg_tipo_equipe IN ('ESF', 'EAP')
              AND (coalesce(cg.qt_contatos, 0) < 2 OR coalesce(cg.qt_praticas, 0) < 1)
            ORDER BY c.no_cidadao
            LIMIT :limite
            """
        )
    else:
        return []

    linhas = sessao.execute(sql, {"data_corte": data_corte, "limite": LIMITE_LISTA_PENDENTES}).fetchall()
    return [
        {
            "nome": r.nome or "(sem nome registrado)",
            "cns_ou_cpf": r.documento,
            "data_nascimento": r.dt_nascimento.strftime("%d/%m/%Y") if r.dt_nascimento else "-",
            "equipe": r.no_equipe,
            "criterio_pendente": r.criterio,
        }
        for r in linhas
    ]
