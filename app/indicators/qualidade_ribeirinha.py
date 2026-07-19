"""Componente de Qualidade -- Equipe de Saúde da Família Ribeirinha (eSFR)
(R1-R6). Fichas técnicas: gov.br/saude/saps, publicações/fichas-técnicas/
equipe-de-saude-da-familia-ribeirinha.

Neste município não há, até o momento, nenhuma equipe tipada como ESFR/ESFF
no CNES (confirmado via app/indicators/populacao.py -> GRUPOS_TIPO_EQUIPE
"ribeirinha" = ['ESFR', 'ESFF']) -- os indicadores abaixo devem retornar 0/0
enquanto isso não mudar, mas ficam prontos para o dia em que uma equipe for
tipada corretamente.

R2, R3 e R6 têm pontuação/critérios reduzidos em relação aos equivalentes
C2, C3 e C7 (ver ficha técnica de cada um) -- não são apenas um alias com
população trocada, por isso têm implementação própria. R1, R4 e R5 têm a
mesma lógica de C1/C4/C5, só troca a população/CBOs -- reaproveitados
diretamente de qualidade_esf.py.
"""

from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.indicators import condicoes, populacao
from app.indicators.qualidade_esf import (
    IMUNOBIOLOGICOS_HPV,
    PROCED_CITOPATOLOGICO,
    TESTE_HEPATITE_B_GESTANTE,
    TESTE_HEPATITE_C_GESTANTE,
    TESTE_HIV_GESTANTE,
    TESTE_SIFILIS_GESTANTE,
    ResultadoBoaPratica,
    _calcular_mais_acesso,
    _subtrair_meses,
    calcular_c4_diabetes,
    calcular_c5_hipertensao,
)

GRUPO_RIBEIRINHA = "ribeirinha"

# CBOs válidos para R1: só médico ESF/generalista/família e enfermeiro
# ESF/enfermeiro -- ficha técnica R1 não inclui clínico geral nem
# ginecologista/obstetra (diferente de C1).
CBOS_R1 = ["225142", "225170", "225130", "223565", "223505"]


def calcular_r1_mais_acesso(sessao: Session, competencia_inicio: date, competencia_fim: date) -> ResultadoBoaPratica:
    """R1 -- idêntico a C1 na lógica (demanda programada ÷ total), com CBOs
    reduzidos e restrito às equipes eSFR/eSFF."""
    return _calcular_mais_acesso(sessao, competencia_inicio, competencia_fim, CBOS_R1, ["ESFR", "ESFF"])


def calcular_r4_diabetes(sessao: Session, competencia_fim: date) -> ResultadoBoaPratica:
    """R4 -- idêntico a C4 (mesmos pesos/critérios), população eSFR."""
    return calcular_c4_diabetes(sessao, competencia_fim, grupo=GRUPO_RIBEIRINHA)


def calcular_r5_hipertensao(sessao: Session, competencia_fim: date) -> ResultadoBoaPratica:
    """R5 -- idêntico a C5 (mesmos pesos/critérios), população eSFR."""
    return calcular_c5_hipertensao(sessao, competencia_fim, grupo=GRUPO_RIBEIRINHA)


def calcular_r2_desenvolvimento_infantil(sessao: Session, competencia_fim: date) -> ResultadoBoaPratica:
    """R2 -- versão reduzida de C2 para crianças até 2 anos vinculadas à eSFR
    (ficha técnica R2), 25 pontos cada: (A) >=6 consultas; (B) >=6 registros
    de peso/altura; (C) >=6 visitas domiciliares (1ª até 30 dias, 2ª até 6
    meses); (D) vacinação em dia (mesma aproximação via st_vacinacao_em_dia
    usada em C2)."""
    populacao_criancas = condicoes.criancas_ate_2_anos(sessao, competencia_fim)
    vinculados = populacao.cidadaos_vinculados(sessao, GRUPO_RIBEIRINHA)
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
        if r.qt_consultas >= 6:
            total_pontos += 25
        if r.qt_peso_altura >= 6:
            total_pontos += 25
        if r.tem_visita_30d and r.qt_visitas_180d >= 6:
            total_pontos += 25
        if r.ultimo_vacina_em_dia == 1:
            total_pontos += 25

    denominador = len(ids) * 100
    valor = round(total_pontos / denominador * 100, 2) if denominador else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=total_pontos, denominador=denominador)


def calcular_r3_gestantes_puerperas(
    sessao: Session, competencia_inicio: date, competencia_fim: date
) -> ResultadoBoaPratica:
    """R3 -- versão reduzida de C3 (ficha técnica R3), 9 critérios (sem vacina
    dTpa isolada, thresholds menores): (A) >=5 consultas -- 15; (B) >=5 PA --
    10; (C) >=5 peso/altura -- 10; (D) >=3 visitas domiciliares pós 1ª
    consulta -- 10; (E) testes 1º trimestre -- 10; (F) testes 3º trimestre --
    10; (G) consulta puerpério -- 10; (H) visita puerpério -- 10; (I) saúde
    bucal na gestação -- 15."""
    populacao_gestacao = condicoes.gestantes_puerperas(sessao, competencia_inicio, competencia_fim)
    vinculados = populacao.cidadaos_vinculados(sessao, GRUPO_RIBEIRINHA)
    populacao_gestacao = {k: v for k, v in populacao_gestacao.items() if k in vinculados}
    if not populacao_gestacao:
        return ResultadoBoaPratica(valor=0.0, numerador=0, denominador=0)

    ids = list(populacao_gestacao.keys())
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
        testes AS (
            SELECT pr.co_cidadao, er.co_proced,
                   coalesce(er.dt_realizacao, er.dt_solicitacao)::date AS dt
            FROM tb_exame_requisitado er
            JOIN tb_prontuario pr ON pr.co_seq_prontuario = er.co_prontuario
            JOIN base b ON b.co_cidadao = pr.co_cidadao
            WHERE er.co_proced IN (:t_sifilis, :t_hiv, :t_hepb, :t_hepc)
        )
        SELECT
            b.co_cidadao,
            (SELECT count(DISTINCT c.dt) FROM consultas c WHERE c.co_cidadao = b.co_cidadao) AS qt_consultas,
            (SELECT count(DISTINCT c.dt) FROM consultas c WHERE c.co_cidadao = b.co_cidadao
                AND (c.nu_pressao_sistolica IS NOT NULL OR c.nu_pressao_diastolica IS NOT NULL)) AS qt_pa,
            (SELECT count(DISTINCT c.dt) FROM consultas c WHERE c.co_cidadao = b.co_cidadao
                AND (c.nu_peso IS NOT NULL OR c.nu_altura IS NOT NULL)) AS qt_peso_altura,
            (SELECT count(DISTINCT v.dt) FROM visitas v WHERE v.co_cidadao = b.co_cidadao
                AND v.dt BETWEEN b.dt_inicio AND b.dt_fim) AS qt_visitas_gestacao,
            (o.co_cidadao IS NOT NULL) AS tem_odonto,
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
        """
    )
    linhas = sessao.execute(
        sql,
        {
            "ids": ids, "inicios": inicios, "fins": fins,
            "t_sifilis": TESTE_SIFILIS_GESTANTE, "t_hiv": TESTE_HIV_GESTANTE,
            "t_hepb": TESTE_HEPATITE_B_GESTANTE, "t_hepc": TESTE_HEPATITE_C_GESTANTE,
        },
    ).fetchall()

    total_pontos = 0
    for r in linhas:
        if r.qt_consultas >= 5:
            total_pontos += 15
        if r.qt_pa >= 5:
            total_pontos += 10
        if r.qt_peso_altura >= 5:
            total_pontos += 10
        if r.qt_visitas_gestacao >= 3:
            total_pontos += 10
        if r.qt_testes_1tri >= 4:
            total_pontos += 10
        if r.qt_testes_3tri >= 2:
            total_pontos += 10
        if r.qt_consultas_puerperio >= 1:
            total_pontos += 10
        if r.qt_visitas_puerperio >= 1:
            total_pontos += 10
        if r.tem_odonto:
            total_pontos += 15

    denominador = len(ids) * 100
    valor = round(total_pontos / denominador * 100, 2) if denominador else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=total_pontos, denominador=denominador)


def calcular_r6_prevencao_cancer_mulher(sessao: Session, competencia_fim: date) -> ResultadoBoaPratica:
    """R6 -- versão reduzida de C7 (ficha técnica R6), só 2 sub-práticas, 50
    pontos cada: (A) rastreamento de colo do útero 25-64 anos, últimos 36
    meses; (B) vacina HPV meninas 9-14 anos (sem janela temporal)."""
    vinculados = populacao.cidadaos_vinculados(sessao, GRUPO_RIBEIRINHA)
    corte_36m = _subtrair_meses(competencia_fim, 36)

    sql = text(
        """
        SELECT
            count(*) FILTER (WHERE no_sexo = 'FEMININO' AND idade BETWEEN 25 AND 64) AS pop_a,
            count(*) FILTER (
                WHERE no_sexo = 'FEMININO' AND idade BETWEEN 25 AND 64
                AND co_seq_cidadao IN (
                    SELECT pr.co_cidadao FROM tb_exame_requisitado er
                    JOIN tb_prontuario pr ON pr.co_seq_prontuario = er.co_prontuario
                    WHERE er.co_proced = ANY(:citopatologico)
                      AND coalesce(er.dt_realizacao, er.dt_solicitacao)::date >= :corte_36m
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
            ) AS num_b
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
            "citopatologico": PROCED_CITOPATOLOGICO, "hpv_vacina": IMUNOBIOLOGICOS_HPV, "corte_36m": corte_36m,
        },
    ).one()

    a = (r.num_a / r.pop_a * 50) if r.pop_a else 0.0
    b = (r.num_b / r.pop_b * 50) if r.pop_b else 0.0
    valor = round(a + b, 2)
    return ResultadoBoaPratica(valor=valor, numerador=valor, denominador=100)
