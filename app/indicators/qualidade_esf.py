"""Componente de Qualidade -- Equipe de Atenção Primária e Equipe de Saúde
da Família (C1-C7). Fichas técnicas: gov.br/saude/saps, publicações/fichas-
técnicas/equipe-de-atencao-primaria-e-saude-da-familia.
"""

import calendar
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.indicators import condicoes, populacao


def _subtrair_meses(referencia: date, meses: int) -> date:
    """Subtrai `meses` de uma data, ajustando o dia se o mês de destino for
    mais curto (ex.: 31/08 - 6 meses -> 28 ou 29/02, nunca 31/02)."""
    total_meses = referencia.year * 12 + (referencia.month - 1) - meses
    ano, mes = divmod(total_meses, 12)
    mes += 1
    ultimo_dia_mes = calendar.monthrange(ano, mes)[1]
    return date(ano, mes, min(referencia.day, ultimo_dia_mes))

# CBOs válidos para C1 (médico/enfermeiro ESF) -- ficha técnica C1.
CBOS_C1 = ["225142", "225170", "225130", "225125", "225250", "223565", "223505"]

# co_dim_tipo_atendimento (tb_dim_tipo_atendimento) confirmados via introspecção:
# 2=Consulta agendada programada/Cuidado continuado, 3=Consulta agendada (=> "programada")
# 5=Escuta inicial/Orientação, 6=Consulta no dia, 7=Atendimento de urgência (=> "espontânea")
TIPOS_PROGRAMADA = (2, 3)
TIPOS_ESPONTANEA = (5, 6, 7)
TIPOS_TODOS = TIPOS_PROGRAMADA + TIPOS_ESPONTANEA


@dataclass
class ResultadoBoaPratica:
    valor: float  # percentual (0-100) exibido no card
    numerador: float
    denominador: float


def _calcular_mais_acesso(
    sessao: Session, competencia_inicio: date, competencia_fim: date, cbos: list[str], siglas_equipe: list[str]
) -> ResultadoBoaPratica:
    """Base comum de C1/R1 -- nº atendimentos por demanda programada ÷ nº
    total de atendimentos (programada + espontânea), no quadrimestre."""
    sql = text(
        """
        SELECT
            count(*) FILTER (WHERE ai.co_dim_tipo_atendimento = ANY(:programada)) AS programada,
            count(*) FILTER (WHERE ai.co_dim_tipo_atendimento = ANY(:todos)) AS todos
        FROM tb_fat_atendimento_individual ai
        JOIN tb_dim_cbo cbo ON cbo.co_seq_dim_cbo = ai.co_dim_cbo_1
        JOIN tb_dim_equipe de ON de.co_seq_dim_equipe = ai.co_dim_equipe_1
        JOIN tb_equipe e ON e.nu_ine = de.nu_ine
        JOIN tb_tipo_equipe te ON te.co_seq_tipo_equipe = e.tp_equipe
        WHERE ai.dt_inicial_atendimento::date BETWEEN :inicio AND :fim
          AND cbo.nu_cbo = ANY(:cbos)
          AND te.sg_tipo_equipe = ANY(:siglas)
        """
    )
    r = sessao.execute(
        sql,
        {
            "programada": list(TIPOS_PROGRAMADA),
            "todos": list(TIPOS_TODOS),
            "inicio": competencia_inicio,
            "fim": competencia_fim,
            "cbos": cbos,
            "siglas": siglas_equipe,
        },
    ).one()
    valor = round(r.programada / r.todos * 100, 2) if r.todos else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=r.programada or 0, denominador=r.todos or 0)


def calcular_c1_mais_acesso(sessao: Session, competencia_inicio: date, competencia_fim: date) -> ResultadoBoaPratica:
    """C1 -- Mais Acesso: nº atendimentos por demanda programada ÷ nº total de
    atendimentos (programada + espontânea), no quadrimestre, pelas eSF/eAP."""
    return _calcular_mais_acesso(sessao, competencia_inicio, competencia_fim, CBOS_C1, ["ESF", "EAP"])


def _pontuar_cronicos(
    sessao: Session, ids: list[int], competencia_fim: date, incluir_exames: bool
) -> dict[int, dict[str, bool]]:
    """Para cada cidadão em `ids`, verifica as boas práticas de C4/C5/R4/R5:
    consulta (6m), aferição de PA (6m), registro de peso/altura (12m) e
    2+ visitas domiciliares com intervalo >=30 dias (12m). Quando
    `incluir_exames` (C4/diabetes), também verifica hemoglobina glicada (12m).

    'Avaliação dos pés' (C4-F) não entrou: não encontrei nenhum registro
    rastreável por paciente para esse procedimento nas tabelas de exame do
    e-SUS PEC desta instalação (tentei tb_exame_requisitado.co_proced e
    tb_proced_exame_especifico) -- fica sempre como não atendida.
    """
    if not ids:
        return {}
    corte_6m = _subtrair_meses(competencia_fim, 6)
    corte_12m = _subtrair_meses(competencia_fim, 12)

    sql = text(
        """
        WITH base AS (
            SELECT unnest(:ids) AS co_cidadao
        ),
        consulta AS (
            SELECT DISTINCT fp.co_cidadao
            FROM tb_fat_atendimento_individual ai
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
            WHERE ai.dt_inicial_atendimento::date BETWEEN :corte_6m AND :fim
              AND fp.co_cidadao = ANY(:ids)
        ),
        pa AS (
            SELECT DISTINCT fp.co_cidadao
            FROM tb_fat_atendimento_individual ai
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
            WHERE ai.dt_inicial_atendimento::date BETWEEN :corte_6m AND :fim
              AND (ai.nu_pressao_sistolica IS NOT NULL OR ai.nu_pressao_diastolica IS NOT NULL)
              AND fp.co_cidadao = ANY(:ids)
        ),
        peso_altura AS (
            SELECT DISTINCT fp.co_cidadao
            FROM tb_fat_atendimento_individual ai
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
            WHERE ai.dt_inicial_atendimento::date BETWEEN :corte_12m AND :fim
              AND (ai.nu_peso IS NOT NULL OR ai.nu_altura IS NOT NULL)
              AND fp.co_cidadao = ANY(:ids)
        ),
        visitas AS (
            SELECT fp.co_cidadao
            FROM tb_fat_visita_domiciliar vd
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = vd.co_fat_cidadao_pec
            JOIN tb_dim_tempo dt ON dt.co_seq_dim_tempo = vd.co_dim_tempo
            WHERE dt.dt_registro BETWEEN :corte_12m AND :fim
              AND fp.co_cidadao = ANY(:ids)
            GROUP BY fp.co_cidadao
            HAVING count(DISTINCT dt.dt_registro) >= 2
               AND (max(dt.dt_registro) - min(dt.dt_registro)) >= 30
        ),
        hba1c AS (
            SELECT DISTINCT pr.co_cidadao
            FROM tb_exame_hemoglobina_glicada hg
            JOIN tb_exame_requisitado er ON er.co_seq_exame_requisitado = hg.co_exame_requisitado
            JOIN tb_prontuario pr ON pr.co_seq_prontuario = er.co_prontuario
            WHERE coalesce(er.dt_realizacao, er.dt_solicitacao)::date BETWEEN :corte_12m AND :fim
              AND pr.co_cidadao = ANY(:ids)
        )
        SELECT
            b.co_cidadao,
            (c.co_cidadao IS NOT NULL) AS tem_consulta,
            (p.co_cidadao IS NOT NULL) AS tem_pa,
            (pa2.co_cidadao IS NOT NULL) AS tem_peso_altura,
            (v.co_cidadao IS NOT NULL) AS tem_visitas,
            (h.co_cidadao IS NOT NULL) AS tem_hba1c
        FROM base b
        LEFT JOIN consulta c ON c.co_cidadao = b.co_cidadao
        LEFT JOIN pa p ON p.co_cidadao = b.co_cidadao
        LEFT JOIN peso_altura pa2 ON pa2.co_cidadao = b.co_cidadao
        LEFT JOIN visitas v ON v.co_cidadao = b.co_cidadao
        LEFT JOIN hba1c h ON h.co_cidadao = b.co_cidadao
        """
    )
    linhas = sessao.execute(
        sql, {"ids": ids, "corte_6m": corte_6m, "corte_12m": corte_12m, "fim": competencia_fim}
    ).fetchall()
    return {
        r.co_cidadao: {
            "consulta": r.tem_consulta, "pa": r.tem_pa,
            "peso_altura": r.tem_peso_altura, "visitas": r.tem_visitas,
            "hba1c": r.tem_hba1c if incluir_exames else False,
        }
        for r in linhas
    }


def _calcular_boas_praticas_cronicos(
    sessao: Session, populacao_condicao: set[int], competencia_fim: date, incluir_exames: bool,
    grupo: str = "boas_praticas",
) -> ResultadoBoaPratica:
    vinculados = populacao.cidadaos_vinculados(sessao, grupo)
    ids = list(populacao_condicao & vinculados)
    if not ids:
        return ResultadoBoaPratica(valor=0.0, numerador=0, denominador=0)

    pesos = (
        {"consulta": 20, "pa": 15, "peso_altura": 15, "visitas": 20, "hba1c": 15}
        if incluir_exames
        else {"consulta": 25, "pa": 25, "peso_altura": 25, "visitas": 25}
    )
    flags_por_pessoa = _pontuar_cronicos(sessao, ids, competencia_fim, incluir_exames)

    total_pontos = 0
    for pessoa in ids:
        flags = flags_por_pessoa.get(pessoa, {})
        total_pontos += sum(peso for criterio, peso in pesos.items() if flags.get(criterio))

    denominador = len(ids) * 100
    valor = round(total_pontos / denominador * 100, 2) if denominador else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=total_pontos, denominador=denominador)


def calcular_c4_diabetes(sessao: Session, competencia_fim: date, grupo: str = "boas_praticas") -> ResultadoBoaPratica:
    populacao_diabetes = condicoes.pessoas_com_diabetes(sessao)
    return _calcular_boas_praticas_cronicos(sessao, populacao_diabetes, competencia_fim, incluir_exames=True, grupo=grupo)


def calcular_c5_hipertensao(sessao: Session, competencia_fim: date, grupo: str = "boas_praticas") -> ResultadoBoaPratica:
    populacao_hipertensao = condicoes.pessoas_com_hipertensao(sessao)
    return _calcular_boas_praticas_cronicos(sessao, populacao_hipertensao, competencia_fim, incluir_exames=False, grupo=grupo)


# Vacina influenza (tb_imunobiologico): 33=trivalente, 77=tetravalente,
# 110=tetravalente alta dosagem, 64=trivalente ID.
IMUNOBIOLOGICOS_INFLUENZA = [33, 77, 110, 64]


def calcular_c6_pessoas_idosas(sessao: Session, competencia_fim: date) -> ResultadoBoaPratica:
    """C6 -- boas práticas para pessoas com 60 anos ou mais (ficha técnica C6):
    consulta (12m), peso/altura (12m), 2+ visitas domiciliares c/ intervalo
    >=30 dias (12m) e dose de vacina influenza (12m), 25 pontos cada."""
    populacao_idosos = condicoes.idosos_60_mais(sessao, competencia_fim)
    vinculados = populacao.cidadaos_vinculados(sessao, "boas_praticas")
    ids = list(populacao_idosos & vinculados)
    if not ids:
        return ResultadoBoaPratica(valor=0.0, numerador=0, denominador=0)

    corte_12m = _subtrair_meses(competencia_fim, 12)
    sql = text(
        """
        WITH base AS (
            SELECT unnest(:ids) AS co_cidadao
        ),
        consulta AS (
            SELECT DISTINCT fp.co_cidadao
            FROM tb_fat_atendimento_individual ai
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
            WHERE ai.dt_inicial_atendimento::date BETWEEN :corte_12m AND :fim
              AND fp.co_cidadao = ANY(:ids)
        ),
        peso_altura AS (
            SELECT DISTINCT fp.co_cidadao
            FROM tb_fat_atendimento_individual ai
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
            WHERE ai.dt_inicial_atendimento::date BETWEEN :corte_12m AND :fim
              AND (ai.nu_peso IS NOT NULL OR ai.nu_altura IS NOT NULL)
              AND fp.co_cidadao = ANY(:ids)
        ),
        visitas AS (
            SELECT fp.co_cidadao
            FROM tb_fat_visita_domiciliar vd
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = vd.co_fat_cidadao_pec
            JOIN tb_dim_tempo dt ON dt.co_seq_dim_tempo = vd.co_dim_tempo
            WHERE dt.dt_registro BETWEEN :corte_12m AND :fim
              AND fp.co_cidadao = ANY(:ids)
            GROUP BY fp.co_cidadao
            HAVING count(DISTINCT dt.dt_registro) >= 2
               AND (max(dt.dt_registro) - min(dt.dt_registro)) >= 30
        ),
        influenza AS (
            SELECT DISTINCT pr.co_cidadao
            FROM tb_registro_vacinacao rv
            JOIN tb_vacinacao v ON v.co_seq_vacinacao = rv.co_vacinacao
            JOIN tb_prontuario pr ON pr.co_seq_prontuario = v.co_prontuario
            WHERE rv.co_imunobiologico = ANY(:influenza)
              AND rv.dt_aplicacao::date BETWEEN :corte_12m AND :fim
              AND pr.co_cidadao = ANY(:ids)
        )
        SELECT
            b.co_cidadao,
            (c.co_cidadao IS NOT NULL) AS tem_consulta,
            (pa.co_cidadao IS NOT NULL) AS tem_peso_altura,
            (v.co_cidadao IS NOT NULL) AS tem_visitas,
            (i.co_cidadao IS NOT NULL) AS tem_influenza
        FROM base b
        LEFT JOIN consulta c ON c.co_cidadao = b.co_cidadao
        LEFT JOIN peso_altura pa ON pa.co_cidadao = b.co_cidadao
        LEFT JOIN visitas v ON v.co_cidadao = b.co_cidadao
        LEFT JOIN influenza i ON i.co_cidadao = b.co_cidadao
        """
    )
    linhas = sessao.execute(
        sql, {"ids": ids, "corte_12m": corte_12m, "fim": competencia_fim, "influenza": IMUNOBIOLOGICOS_INFLUENZA}
    ).fetchall()

    total_pontos = 0
    for r in linhas:
        if r.tem_consulta:
            total_pontos += 25
        if r.tem_peso_altura:
            total_pontos += 25
        if r.tem_visitas:
            total_pontos += 25
        if r.tem_influenza:
            total_pontos += 25

    denominador = len(ids) * 100
    valor = round(total_pontos / denominador * 100, 2) if denominador else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=total_pontos, denominador=denominador)


LIMITE_LISTA_PENDENTES = 500


def _identificacao_pessoas(sessao: Session, ids: list[int]) -> dict[int, dict]:
    """Nome, CNS/CPF, nascimento e nome da equipe vinculada para uma lista de
    cidadãos -- usado para montar a lista nominal de pendentes."""
    if not ids:
        return {}
    sql = text(
        """
        SELECT c.co_seq_cidadao AS co_cidadao, c.no_cidadao, coalesce(c.nu_cns, c.nu_cpf, '-') AS documento,
               c.dt_nascimento, e.no_equipe
        FROM tb_cidadao c
        LEFT JOIN tb_cidadao_vinculacao_equipe v ON v.co_cidadao = c.co_seq_cidadao
        LEFT JOIN tb_equipe e ON e.nu_ine = v.nu_ine
        WHERE c.co_seq_cidadao = ANY(:ids)
        """
    )
    linhas = sessao.execute(sql, {"ids": ids}).fetchall()
    return {
        r.co_cidadao: {
            "nome": r.no_cidadao or "(sem nome registrado)",
            "cns_ou_cpf": r.documento,
            "data_nascimento": r.dt_nascimento.strftime("%d/%m/%Y") if r.dt_nascimento else "-",
            "equipe": r.no_equipe or "-",
        }
        for r in linhas
    }


def _listar_pendentes_cronicos(
    sessao: Session, populacao_condicao: set[int], competencia_fim: date, incluir_exames: bool
) -> list[dict]:
    vinculados = populacao.cidadaos_vinculados(sessao, "boas_praticas")
    ids = list(populacao_condicao & vinculados)[:LIMITE_LISTA_PENDENTES]
    if not ids:
        return []
    flags_por_pessoa = _pontuar_cronicos(sessao, ids, competencia_fim, incluir_exames)
    identidades = _identificacao_pessoas(sessao, ids)

    rotulos = {
        "consulta": "sem consulta nos últimos 6 meses",
        "pa": "sem aferição de pressão arterial nos últimos 6 meses",
        "peso_altura": "sem registro de peso/altura nos últimos 12 meses",
        "visitas": "sem 2 visitas domiciliares (>=30 dias de intervalo) nos últimos 12 meses",
    }
    if incluir_exames:
        rotulos["hba1c"] = "sem hemoglobina glicada nos últimos 12 meses"

    pendentes = []
    for pessoa in ids:
        flags = flags_por_pessoa.get(pessoa, {})
        faltantes = [rotulo for criterio, rotulo in rotulos.items() if not flags.get(criterio)]
        if not faltantes:
            continue
        item = identidades.get(pessoa, {"nome": "?", "cns_ou_cpf": "-", "data_nascimento": "-", "equipe": "-"})
        pendentes.append({**item, "criterio_pendente": "; ".join(faltantes)})
    return pendentes


def listar_pendentes_c4(sessao: Session, competencia_fim: date) -> list[dict]:
    return _listar_pendentes_cronicos(sessao, condicoes.pessoas_com_diabetes(sessao), competencia_fim, True)


def listar_pendentes_c5(sessao: Session, competencia_fim: date) -> list[dict]:
    return _listar_pendentes_cronicos(sessao, condicoes.pessoas_com_hipertensao(sessao), competencia_fim, False)


def listar_pendentes_c6(sessao: Session, competencia_fim: date) -> list[dict]:
    populacao_idosos = condicoes.idosos_60_mais(sessao, competencia_fim)
    vinculados = populacao.cidadaos_vinculados(sessao, "boas_praticas")
    ids = list(populacao_idosos & vinculados)[:LIMITE_LISTA_PENDENTES]
    if not ids:
        return []

    corte_12m = _subtrair_meses(competencia_fim, 12)
    sql = text(
        """
        WITH base AS ( SELECT unnest(:ids) AS co_cidadao ),
        consulta AS (
            SELECT DISTINCT fp.co_cidadao FROM tb_fat_atendimento_individual ai
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
            WHERE ai.dt_inicial_atendimento::date BETWEEN :corte_12m AND :fim AND fp.co_cidadao = ANY(:ids)
        ),
        peso_altura AS (
            SELECT DISTINCT fp.co_cidadao FROM tb_fat_atendimento_individual ai
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
            WHERE ai.dt_inicial_atendimento::date BETWEEN :corte_12m AND :fim
              AND (ai.nu_peso IS NOT NULL OR ai.nu_altura IS NOT NULL) AND fp.co_cidadao = ANY(:ids)
        ),
        visitas AS (
            SELECT fp.co_cidadao FROM tb_fat_visita_domiciliar vd
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = vd.co_fat_cidadao_pec
            JOIN tb_dim_tempo dt ON dt.co_seq_dim_tempo = vd.co_dim_tempo
            WHERE dt.dt_registro BETWEEN :corte_12m AND :fim AND fp.co_cidadao = ANY(:ids)
            GROUP BY fp.co_cidadao
            HAVING count(DISTINCT dt.dt_registro) >= 2 AND (max(dt.dt_registro) - min(dt.dt_registro)) >= 30
        ),
        influenza AS (
            SELECT DISTINCT pr.co_cidadao FROM tb_registro_vacinacao rv
            JOIN tb_vacinacao v ON v.co_seq_vacinacao = rv.co_vacinacao
            JOIN tb_prontuario pr ON pr.co_seq_prontuario = v.co_prontuario
            WHERE rv.co_imunobiologico = ANY(:influenza) AND rv.dt_aplicacao::date BETWEEN :corte_12m AND :fim
              AND pr.co_cidadao = ANY(:ids)
        )
        SELECT b.co_cidadao, (c.co_cidadao IS NOT NULL) AS tem_consulta,
               (pa.co_cidadao IS NOT NULL) AS tem_peso_altura,
               (v.co_cidadao IS NOT NULL) AS tem_visitas, (i.co_cidadao IS NOT NULL) AS tem_influenza
        FROM base b
        LEFT JOIN consulta c ON c.co_cidadao = b.co_cidadao
        LEFT JOIN peso_altura pa ON pa.co_cidadao = b.co_cidadao
        LEFT JOIN visitas v ON v.co_cidadao = b.co_cidadao
        LEFT JOIN influenza i ON i.co_cidadao = b.co_cidadao
        """
    )
    linhas = sessao.execute(
        sql, {"ids": ids, "corte_12m": corte_12m, "fim": competencia_fim, "influenza": IMUNOBIOLOGICOS_INFLUENZA}
    ).fetchall()
    identidades = _identificacao_pessoas(sessao, ids)

    pendentes = []
    for r in linhas:
        faltantes = []
        if not r.tem_consulta:
            faltantes.append("sem consulta nos últimos 12 meses")
        if not r.tem_peso_altura:
            faltantes.append("sem registro de peso/altura nos últimos 12 meses")
        if not r.tem_visitas:
            faltantes.append("sem 2 visitas domiciliares (>=30 dias de intervalo) nos últimos 12 meses")
        if not r.tem_influenza:
            faltantes.append("sem dose de vacina influenza nos últimos 12 meses")
        if not faltantes:
            continue
        item = identidades.get(r.co_cidadao, {"nome": "?", "cns_ou_cpf": "-", "data_nascimento": "-", "equipe": "-"})
        pendentes.append({**item, "criterio_pendente": "; ".join(faltantes)})
    return pendentes


def listar_pendentes_c2(sessao: Session, competencia_fim: date) -> list[dict]:
    populacao_criancas = condicoes.criancas_ate_2_anos(sessao, competencia_fim)
    vinculados = populacao.cidadaos_vinculados(sessao, "boas_praticas")
    ids = list(populacao_criancas & vinculados)[:LIMITE_LISTA_PENDENTES]
    if not ids:
        return []

    sql = text(
        """
        WITH base AS (
            SELECT co_seq_cidadao AS co_cidadao, dt_nascimento FROM tb_cidadao WHERE co_seq_cidadao = ANY(:ids)
        ),
        consultas AS (
            SELECT fp.co_cidadao, ai.dt_inicial_atendimento::date AS dt,
                   ai.nu_peso, ai.nu_altura, ai.st_vacinacao_em_dia
            FROM tb_fat_atendimento_individual ai
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
            WHERE fp.co_cidadao = ANY(:ids) AND ai.dt_inicial_atendimento::date <= :fim
        ),
        visitas AS (
            SELECT fp.co_cidadao, dtm.dt_registro AS dt
            FROM tb_fat_visita_domiciliar vd
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = vd.co_fat_cidadao_pec
            JOIN tb_dim_tempo dtm ON dtm.co_seq_dim_tempo = vd.co_dim_tempo
            WHERE fp.co_cidadao = ANY(:ids) AND dtm.dt_registro <= :fim
        )
        SELECT
            b.co_cidadao,
            EXISTS(SELECT 1 FROM consultas co WHERE co.co_cidadao = b.co_cidadao
                AND co.dt <= b.dt_nascimento + 30) AS tem_1a_consulta,
            (SELECT count(DISTINCT co.dt) FROM consultas co WHERE co.co_cidadao = b.co_cidadao) AS qt_consultas,
            (SELECT count(DISTINCT co.dt) FROM consultas co WHERE co.co_cidadao = b.co_cidadao
                AND (co.nu_peso IS NOT NULL OR co.nu_altura IS NOT NULL)) AS qt_peso_altura,
            EXISTS(SELECT 1 FROM visitas v WHERE v.co_cidadao = b.co_cidadao
                AND v.dt <= b.dt_nascimento + 30) AS tem_visita_30d,
            (SELECT count(DISTINCT v.dt) FROM visitas v WHERE v.co_cidadao = b.co_cidadao
                AND v.dt <= b.dt_nascimento + 180) AS qt_visitas_180d,
            (SELECT co.st_vacinacao_em_dia FROM consultas co WHERE co.co_cidadao = b.co_cidadao
                AND co.st_vacinacao_em_dia IS NOT NULL ORDER BY co.dt DESC LIMIT 1) AS ultimo_vacina_em_dia
        FROM base b
        """
    )
    linhas = sessao.execute(sql, {"ids": ids, "fim": competencia_fim}).fetchall()
    identidades = _identificacao_pessoas(sessao, ids)

    pendentes = []
    for r in linhas:
        faltantes = []
        if not r.tem_1a_consulta:
            faltantes.append("sem 1ª consulta até o 30º dia de vida")
        if r.qt_consultas < 9:
            faltantes.append(f"apenas {r.qt_consultas} consulta(s) (mínimo 9)")
        if r.qt_peso_altura < 9:
            faltantes.append(f"apenas {r.qt_peso_altura} registro(s) de peso/altura (mínimo 9)")
        if not (r.tem_visita_30d and r.qt_visitas_180d >= 2):
            faltantes.append("sem as 2 visitas domiciliares esperadas (até 30 dias e até 6 meses)")
        if r.ultimo_vacina_em_dia != 1:
            faltantes.append("vacinação não confirmada em dia")
        if not faltantes:
            continue
        item = identidades.get(r.co_cidadao, {"nome": "?", "cns_ou_cpf": "-", "data_nascimento": "-", "equipe": "-"})
        pendentes.append({**item, "criterio_pendente": "; ".join(faltantes)})
    return pendentes


def calcular_c2_desenvolvimento_infantil(sessao: Session, competencia_fim: date) -> ResultadoBoaPratica:
    """C2 -- boas práticas para crianças com até 2 anos (ficha técnica C2), cada
    uma valendo 20 pontos: (A) 1ª consulta até o 30º dia de vida; (B) >=9
    consultas desde o nascimento; (C) >=9 registros de peso/altura desde o
    nascimento; (D) visita domiciliar até 30 dias + 2ª visita até 6 meses
    (180 dias); (E) vacinação em dia.

    (E) usa o campo `st_vacinacao_em_dia`, preenchido pelo profissional na
    própria consulta (tb_fat_atendimento_individual), em vez de recalcular a
    completude vacinal dose a dose -- é o valor mais recente preenchido para
    a criança; se nunca foi preenchido, conta como não atendido.
    """
    populacao_criancas = condicoes.criancas_ate_2_anos(sessao, competencia_fim)
    vinculados = populacao.cidadaos_vinculados(sessao, "boas_praticas")
    ids = list(populacao_criancas & vinculados)
    if not ids:
        return ResultadoBoaPratica(valor=0.0, numerador=0, denominador=0)

    sql = text(
        """
        WITH base AS (
            SELECT co_seq_cidadao AS co_cidadao, dt_nascimento
            FROM tb_cidadao WHERE co_seq_cidadao = ANY(:ids)
        ),
        consultas AS (
            SELECT fp.co_cidadao, ai.dt_inicial_atendimento::date AS dt,
                   ai.nu_peso, ai.nu_altura, ai.st_vacinacao_em_dia
            FROM tb_fat_atendimento_individual ai
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
            WHERE fp.co_cidadao = ANY(:ids) AND ai.dt_inicial_atendimento::date <= :fim
        ),
        visitas AS (
            SELECT fp.co_cidadao, dtm.dt_registro AS dt
            FROM tb_fat_visita_domiciliar vd
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = vd.co_fat_cidadao_pec
            JOIN tb_dim_tempo dtm ON dtm.co_seq_dim_tempo = vd.co_dim_tempo
            WHERE fp.co_cidadao = ANY(:ids) AND dtm.dt_registro <= :fim
        )
        SELECT
            b.co_cidadao,
            EXISTS(
                SELECT 1 FROM consultas co WHERE co.co_cidadao = b.co_cidadao
                AND co.dt <= b.dt_nascimento + 30
            ) AS tem_1a_consulta,
            (SELECT count(DISTINCT co.dt) FROM consultas co WHERE co.co_cidadao = b.co_cidadao) AS qt_consultas,
            (SELECT count(DISTINCT co.dt) FROM consultas co WHERE co.co_cidadao = b.co_cidadao
                AND (co.nu_peso IS NOT NULL OR co.nu_altura IS NOT NULL)) AS qt_peso_altura,
            EXISTS(
                SELECT 1 FROM visitas v WHERE v.co_cidadao = b.co_cidadao AND v.dt <= b.dt_nascimento + 30
            ) AS tem_visita_30d,
            (SELECT count(DISTINCT v.dt) FROM visitas v WHERE v.co_cidadao = b.co_cidadao
                AND v.dt <= b.dt_nascimento + 180) AS qt_visitas_180d,
            (SELECT co.st_vacinacao_em_dia FROM consultas co WHERE co.co_cidadao = b.co_cidadao
                AND co.st_vacinacao_em_dia IS NOT NULL ORDER BY co.dt DESC LIMIT 1) AS ultimo_vacina_em_dia
        FROM base b
        """
    )
    linhas = sessao.execute(sql, {"ids": ids, "fim": competencia_fim}).fetchall()

    total_pontos = 0
    for r in linhas:
        if r.tem_1a_consulta:
            total_pontos += 20
        if r.qt_consultas >= 9:
            total_pontos += 20
        if r.qt_peso_altura >= 9:
            total_pontos += 20
        if r.tem_visita_30d and r.qt_visitas_180d >= 2:
            total_pontos += 20
        if r.ultimo_vacina_em_dia == 1:
            total_pontos += 20

    denominador = len(ids) * 100
    valor = round(total_pontos / denominador * 100, 2) if denominador else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=total_pontos, denominador=denominador)


# Testes rápidos "em gestante" (tb_proced.co_seq_proced) -- ficha técnica C3/R3.
TESTE_SIFILIS_GESTANTE = 5184
TESTE_HIV_GESTANTE = 4457
TESTE_HEPATITE_B_GESTANTE = 5182
TESTE_HEPATITE_C_GESTANTE = 5189
# dTpa adulto (tb_imunobiologico.co_imunobiologico) -- ficha técnica C3/R3.
IMUNOBIOLOGICO_DTPA_ADULTO = 57


def _pontuar_gestantes(sessao: Session, populacao_gestacao: dict[int, dict]) -> dict[int, dict]:
    ids = list(populacao_gestacao.keys())
    if not ids:
        return {}
    inicios = [populacao_gestacao[i]["dt_inicio"] for i in ids]
    fins = [populacao_gestacao[i]["dt_fim_gestacao"] for i in ids]

    sql = text(
        """
        WITH base AS (
            SELECT unnest(:ids) AS co_cidadao, unnest(:inicios) AS dt_inicio, unnest(:fins) AS dt_fim
        ),
        consultas AS (
            SELECT fp.co_cidadao, ai.dt_inicial_atendimento::date AS dt,
                   ai.nu_pressao_sistolica, ai.nu_pressao_diastolica, ai.nu_peso, ai.nu_altura
            FROM tb_fat_atendimento_individual ai
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
            JOIN base b ON b.co_cidadao = fp.co_cidadao
            WHERE ai.dt_inicial_atendimento::date BETWEEN b.dt_inicio AND b.dt_fim
        ),
        visitas AS (
            SELECT fp.co_cidadao, dtm.dt_registro AS dt
            FROM tb_fat_visita_domiciliar vd
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = vd.co_fat_cidadao_pec
            JOIN tb_dim_tempo dtm ON dtm.co_seq_dim_tempo = vd.co_dim_tempo
            JOIN base b ON b.co_cidadao = fp.co_cidadao
            WHERE dtm.dt_registro <= b.dt_fim + 42
        ),
        odonto AS (
            SELECT DISTINCT fp.co_cidadao
            FROM tb_fat_atendimento_odonto ao
            JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ao.co_fat_cidadao_pec
            JOIN base b ON b.co_cidadao = fp.co_cidadao
            WHERE ao.dt_inicial_atendimento::date BETWEEN b.dt_inicio AND b.dt_fim
        ),
        dtpa AS (
            SELECT DISTINCT pr.co_cidadao
            FROM tb_registro_vacinacao rv
            JOIN tb_vacinacao v ON v.co_seq_vacinacao = rv.co_vacinacao
            JOIN tb_prontuario pr ON pr.co_seq_prontuario = v.co_prontuario
            JOIN base b ON b.co_cidadao = pr.co_cidadao
            WHERE rv.co_imunobiologico = :dtpa
              AND rv.dt_aplicacao::date BETWEEN (b.dt_inicio + 140) AND b.dt_fim
        ),
        testes AS (
            SELECT pr.co_cidadao, er.co_proced,
                   coalesce(er.dt_realizacao, er.dt_solicitacao)::date AS dt
            FROM tb_exame_requisitado er
            JOIN tb_prontuario pr ON pr.co_seq_prontuario = er.co_prontuario
            JOIN base b ON b.co_cidadao = pr.co_cidadao
            WHERE er.co_proced IN (:t_sifilis, :t_hiv, :t_hepb, :t_hepc)
        )
        SELECT
            b.co_cidadao, b.dt_inicio, b.dt_fim,
            (SELECT min(c.dt) FROM consultas c WHERE c.co_cidadao = b.co_cidadao) AS primeira_consulta,
            (SELECT count(DISTINCT c.dt) FROM consultas c WHERE c.co_cidadao = b.co_cidadao) AS qt_consultas,
            (SELECT count(DISTINCT c.dt) FROM consultas c WHERE c.co_cidadao = b.co_cidadao
                AND (c.nu_pressao_sistolica IS NOT NULL OR c.nu_pressao_diastolica IS NOT NULL)) AS qt_pa,
            (SELECT count(DISTINCT c.dt) FROM consultas c WHERE c.co_cidadao = b.co_cidadao
                AND (c.nu_peso IS NOT NULL OR c.nu_altura IS NOT NULL)) AS qt_peso_altura,
            (SELECT count(DISTINCT v.dt) FROM visitas v WHERE v.co_cidadao = b.co_cidadao
                AND v.dt BETWEEN b.dt_inicio AND b.dt_fim) AS qt_visitas_gestacao,
            (o.co_cidadao IS NOT NULL) AS tem_odonto,
            (d.co_cidadao IS NOT NULL) AS tem_dtpa,
            (SELECT count(DISTINCT t.co_proced) FROM testes t WHERE t.co_cidadao = b.co_cidadao
                AND t.dt BETWEEN b.dt_inicio AND b.dt_inicio + 91) AS qt_testes_1tri,
            (SELECT count(DISTINCT t.co_proced) FROM testes t WHERE t.co_cidadao = b.co_cidadao
                AND t.co_proced IN (:t_sifilis, :t_hiv) AND t.dt BETWEEN b.dt_inicio + 196 AND b.dt_fim
            ) AS qt_testes_3tri,
            (SELECT count(DISTINCT c.dt) FROM consultas c WHERE c.co_cidadao = b.co_cidadao
                AND c.dt BETWEEN b.dt_fim AND b.dt_fim + 42) AS qt_consultas_puerperio,
            (SELECT count(DISTINCT v.dt) FROM visitas v WHERE v.co_cidadao = b.co_cidadao
                AND v.dt BETWEEN b.dt_fim AND b.dt_fim + 42) AS qt_visitas_puerperio
        FROM base b
        LEFT JOIN odonto o ON o.co_cidadao = b.co_cidadao
        LEFT JOIN dtpa d ON d.co_cidadao = b.co_cidadao
        """
    )
    linhas = sessao.execute(
        sql,
        {
            "ids": ids, "inicios": inicios, "fins": fins, "dtpa": IMUNOBIOLOGICO_DTPA_ADULTO,
            "t_sifilis": TESTE_SIFILIS_GESTANTE, "t_hiv": TESTE_HIV_GESTANTE,
            "t_hepb": TESTE_HEPATITE_B_GESTANTE, "t_hepc": TESTE_HEPATITE_C_GESTANTE,
        },
    ).fetchall()

    resultado = {}
    for r in linhas:
        primeira_consulta_ate_12sem = (
            r.primeira_consulta is not None and r.primeira_consulta <= r.dt_inicio + timedelta(days=84)
        )
        resultado[r.co_cidadao] = {
            "1a_consulta": primeira_consulta_ate_12sem,
            "consultas": r.qt_consultas >= 7,
            "pa": r.qt_pa >= 7,
            "peso_altura": r.qt_peso_altura >= 7,
            "visitas_gestacao": r.qt_visitas_gestacao >= 3,
            "dtpa": r.tem_dtpa,
            "testes_1tri": r.qt_testes_1tri >= 4,
            "testes_3tri": r.qt_testes_3tri >= 2,
            "consulta_puerperio": r.qt_consultas_puerperio >= 1,
            "visita_puerperio": r.qt_visitas_puerperio >= 1,
            "odonto_gestacao": r.tem_odonto,
        }
    return resultado


# Pesos das boas práticas de C3 (ficha técnica): A=10, demais=9 (soma 100).
PESOS_C3 = {
    "1a_consulta": 10, "consultas": 9, "pa": 9, "peso_altura": 9, "visitas_gestacao": 9,
    "dtpa": 9, "testes_1tri": 9, "testes_3tri": 9, "consulta_puerperio": 9,
    "visita_puerperio": 9, "odonto_gestacao": 9,
}


def calcular_c3_gestantes_puerperas(
    sessao: Session, competencia_inicio: date, competencia_fim: date
) -> ResultadoBoaPratica:
    """C3 -- boas práticas para gestantes e puérperas (ficha técnica C3), 11
    critérios (A a K). Ver `_pontuar_gestantes` e `PESOS_C3`.

    Suposições que valem revisar: (G) "testes no 1º trimestre" exige os 4
    testes (sífilis/HIV/hepatite B/hepatite C); (H) "testes no 3º trimestre"
    exige sífilis+HIV; ambos usam os códigos de procedimento específicos
    "em gestante" (não os equivalentes de população geral).
    """
    populacao_gestacao = condicoes.gestantes_puerperas(sessao, competencia_inicio, competencia_fim)
    vinculados = populacao.cidadaos_vinculados(sessao, "boas_praticas")
    populacao_gestacao = {k: v for k, v in populacao_gestacao.items() if k in vinculados}
    if not populacao_gestacao:
        return ResultadoBoaPratica(valor=0.0, numerador=0, denominador=0)

    flags_por_pessoa = _pontuar_gestantes(sessao, populacao_gestacao)
    total_pontos = 0
    for pessoa in populacao_gestacao:
        flags = flags_por_pessoa.get(pessoa, {})
        total_pontos += sum(peso for criterio, peso in PESOS_C3.items() if flags.get(criterio))

    denominador = len(populacao_gestacao) * 100
    valor = round(total_pontos / denominador * 100, 2) if denominador else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=total_pontos, denominador=denominador)


def listar_pendentes_c3(sessao: Session, competencia_inicio: date, competencia_fim: date) -> list[dict]:
    populacao_gestacao = condicoes.gestantes_puerperas(sessao, competencia_inicio, competencia_fim)
    vinculados = populacao.cidadaos_vinculados(sessao, "boas_praticas")
    populacao_gestacao = {k: v for k, v in populacao_gestacao.items() if k in vinculados}
    ids = list(populacao_gestacao.keys())[:LIMITE_LISTA_PENDENTES]
    if not ids:
        return []
    populacao_gestacao = {i: populacao_gestacao[i] for i in ids}
    flags_por_pessoa = _pontuar_gestantes(sessao, populacao_gestacao)
    identidades = _identificacao_pessoas(sessao, ids)

    rotulos = {
        "1a_consulta": "sem 1ª consulta até a 12ª semana",
        "consultas": "menos de 7 consultas na gestação",
        "pa": "menos de 7 aferições de pressão arterial",
        "peso_altura": "menos de 7 registros de peso/altura",
        "visitas_gestacao": "menos de 3 visitas domiciliares na gestação",
        "dtpa": "sem vacina dTpa a partir da 20ª semana",
        "testes_1tri": "sífilis/HIV/hepatites B e C incompletos no 1º trimestre",
        "testes_3tri": "sífilis/HIV incompletos no 3º trimestre",
        "consulta_puerperio": "sem consulta no puerpério",
        "visita_puerperio": "sem visita domiciliar no puerpério",
        "odonto_gestacao": "sem atividade de saúde bucal na gestação",
    }

    pendentes = []
    for pessoa in ids:
        flags = flags_por_pessoa.get(pessoa, {})
        faltantes = [rotulo for criterio, rotulo in rotulos.items() if not flags.get(criterio)]
        if not faltantes:
            continue
        item = identidades.get(pessoa, {"nome": "?", "cns_ou_cpf": "-", "data_nascimento": "-", "equipe": "-"})
        pendentes.append({**item, "criterio_pendente": "; ".join(faltantes)})
    return pendentes


# Códigos de procedimento (tb_proced.co_seq_proced) -- ficha técnica C7/R6.
PROCED_CITOPATOLOGICO = [601, 4444, 4571, 130, 4499]
PROCED_HPV_MOLECULAR = [5258, 5077, 5076]
PROCED_MAMOGRAFIA = [648, 663, 4508, 4509]
# Vacina HPV (tb_imunobiologico.co_imunobiologico): 60=bivalente, 67=quadrivalente, 93=nonavalente.
IMUNOBIOLOGICOS_HPV = [60, 67, 93]
# CIAP-2 de planejamento familiar/saúde sexual e reprodutiva, buscados no
# campo `ds_filtro_ciaps` (formato "|COD1|COD2|") de cada atendimento --
# aproximação: a ficha técnica C7-C fala em "atendimento de saúde sexual e
# reprodutiva" sem listar códigos, então usei o grupo CIAP de contracepção/
# planejamento familiar (W10/W11/W12/W14/Y14) como proxy.
CIAPS_SAUDE_SEXUAL = ["W10", "W11", "W12", "W14", "Y14"]


def calcular_c7_prevencao_cancer_mulher(sessao: Session, competencia_fim: date) -> ResultadoBoaPratica:
    """C7 -- 4 sub-práticas, cada uma com população/denominador próprios
    (ficha técnica C7): (A) rastreamento de colo do útero 25-64 anos, peso 20;
    (B) vacina HPV meninas 9-14 anos, peso 30; (C) atendimento de saúde
    sexual/reprodutiva 14-69 anos, peso 30; (D) rastreamento de mama 50-69
    anos, peso 20. Resultado = soma dos 4 (a/b)*peso.

    Simplificações: (A) considera apenas mulheres (sexo feminino) -- não
    identifiquei no banco um campo de identidade de gênero preenchido para
    incluir homens trans, previsto na ficha técnica. (C) usa o grupo CIAP de
    planejamento familiar/contracepção (W10/W11/W12/W14/Y14) como proxy de
    "atendimento de saúde sexual e reprodutiva", já que a ficha não lista
    códigos específicos.
    """
    vinculados = populacao.cidadaos_vinculados(sessao, "boas_praticas")
    corte_36m = _subtrair_meses(competencia_fim, 36)
    corte_60m = _subtrair_meses(competencia_fim, 60)
    corte_12m = _subtrair_meses(competencia_fim, 12)
    corte_24m = _subtrair_meses(competencia_fim, 24)

    sql = text(
        """
        SELECT
            count(*) FILTER (WHERE no_sexo = 'FEMININO' AND idade BETWEEN 25 AND 64) AS pop_a,
            count(*) FILTER (
                WHERE no_sexo = 'FEMININO' AND idade BETWEEN 25 AND 64
                AND co_seq_cidadao IN (
                    SELECT pr.co_cidadao FROM tb_exame_requisitado er
                    JOIN tb_prontuario pr ON pr.co_seq_prontuario = er.co_prontuario
                    WHERE (er.co_proced = ANY(:citopatologico) AND coalesce(er.dt_realizacao, er.dt_solicitacao)::date >= :corte_36m)
                       OR (er.co_proced = ANY(:hpv_molecular) AND coalesce(er.dt_realizacao, er.dt_solicitacao)::date >= :corte_60m)
                )
            ) AS num_a,
            count(*) FILTER (WHERE no_sexo = 'FEMININO' AND idade BETWEEN 9 AND 14) AS pop_b,
            count(*) FILTER (
                WHERE no_sexo = 'FEMININO' AND idade BETWEEN 9 AND 14
                AND co_seq_cidadao IN (
                    SELECT pr.co_cidadao FROM tb_registro_vacinacao rv
                    JOIN tb_vacinacao v ON v.co_seq_vacinacao = rv.co_vacinacao
                    JOIN tb_prontuario pr ON pr.co_seq_prontuario = v.co_prontuario
                    WHERE rv.co_imunobiologico = ANY(:hpv_vacina)
                )
            ) AS num_b,
            count(*) FILTER (WHERE idade BETWEEN 14 AND 69) AS pop_c,
            count(*) FILTER (
                WHERE idade BETWEEN 14 AND 69
                AND co_seq_cidadao IN (
                    SELECT fp.co_cidadao FROM tb_fat_atendimento_individual ai
                    JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
                    WHERE ai.dt_inicial_atendimento::date >= :corte_12m
                      AND (
                          ai.ds_filtro_ciaps LIKE '%|W10|%' OR ai.ds_filtro_ciaps LIKE '%|W11|%'
                          OR ai.ds_filtro_ciaps LIKE '%|W12|%' OR ai.ds_filtro_ciaps LIKE '%|W14|%'
                          OR ai.ds_filtro_ciaps LIKE '%|Y14|%'
                      )
                )
            ) AS num_c,
            count(*) FILTER (WHERE no_sexo = 'FEMININO' AND idade BETWEEN 50 AND 69) AS pop_d,
            count(*) FILTER (
                WHERE no_sexo = 'FEMININO' AND idade BETWEEN 50 AND 69
                AND co_seq_cidadao IN (
                    SELECT pr.co_cidadao FROM tb_exame_requisitado er
                    JOIN tb_prontuario pr ON pr.co_seq_prontuario = er.co_prontuario
                    WHERE er.co_proced = ANY(:mamografia)
                      AND coalesce(er.dt_realizacao, er.dt_solicitacao)::date >= :corte_24m
                )
            ) AS num_d
        FROM (
            SELECT c.co_seq_cidadao, c.no_sexo,
                   date_part('year', age(:fim, c.dt_nascimento)) AS idade
            FROM tb_cidadao c
            WHERE c.st_ativo = 1 AND c.co_seq_cidadao = ANY(:vinculados)
        ) base
        """
    )
    r = sessao.execute(
        sql,
        {
            "vinculados": list(vinculados), "fim": competencia_fim,
            "citopatologico": PROCED_CITOPATOLOGICO, "hpv_molecular": PROCED_HPV_MOLECULAR,
            "mamografia": PROCED_MAMOGRAFIA, "hpv_vacina": IMUNOBIOLOGICOS_HPV,
            "corte_36m": corte_36m, "corte_60m": corte_60m, "corte_12m": corte_12m, "corte_24m": corte_24m,
        },
    ).one()

    a = (r.num_a / r.pop_a * 20) if r.pop_a else 0.0
    b = (r.num_b / r.pop_b * 30) if r.pop_b else 0.0
    c = (r.num_c / r.pop_c * 30) if r.pop_c else 0.0
    d = (r.num_d / r.pop_d * 20) if r.pop_d else 0.0
    valor = round(a + b + c + d, 2)
    return ResultadoBoaPratica(valor=valor, numerador=valor, denominador=100)
