"""Componente de Qualidade -- Equipes Multiprofissionais (eMulti) (M1-M2).
Fichas técnicas: gov.br/saude/saps, publicações/fichas-técnicas/equipes-
multiprofissionais-emulti.
"""

from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.indicators.qualidade_esf import ResultadoBoaPratica

# tb_tema_reuniao: 5 = "Discussão de caso / Projeto terapêutico singular" --
# usado como proxy de "ação compartilhada" em reunião de equipe (M2).
TEMA_DISCUSSAO_CASO_PTS = "5"
# tb_dim_tipo_atividade: 1 = "Reunião de equipe".
TIPO_ATIVIDADE_REUNIAO_EQUIPE = 1


def _atendimentos_e_atividades_emulti(sessao: Session, competencia_inicio: date, competencia_fim: date) -> dict:
    sql = text(
        """
        SELECT
            count(DISTINCT ai.co_seq_fat_atd_ind) FILTER (WHERE ai.dt_inicial_atendimento::date BETWEEN :inicio AND :fim) AS atendimentos,
            count(DISTINCT fp.co_cidadao) FILTER (WHERE ai.dt_inicial_atendimento::date BETWEEN :inicio AND :fim) AS pessoas_atendidas
        FROM tb_fat_atendimento_individual ai
        JOIN tb_fat_cidadao_pec fp ON fp.co_seq_fat_cidadao_pec = ai.co_fat_cidadao_pec
        JOIN tb_dim_equipe de ON de.co_seq_dim_equipe = ai.co_dim_equipe_1
        JOIN tb_equipe e ON e.nu_ine = de.nu_ine
        JOIN tb_tipo_equipe te ON te.co_seq_tipo_equipe = e.tp_equipe
        WHERE te.sg_tipo_equipe = 'EMULTI'
        """
    )
    r = sessao.execute(sql, {"inicio": competencia_inicio, "fim": competencia_fim}).one()

    sql_coletiva = text(
        """
        SELECT
            count(*) AS atividades,
            coalesce(sum(fac.nu_participantes_registrados), 0) AS participantes,
            count(*) FILTER (
                WHERE fac.co_dim_tipo_atividade = :tipo_reuniao
                  AND fac.ds_filtro_tema_reuniao LIKE :tema
            ) AS discussoes_caso
        FROM tb_fat_atividade_coletiva fac
        JOIN tb_dim_equipe de ON de.co_seq_dim_equipe = fac.co_dim_equipe
        JOIN tb_equipe e ON e.nu_ine = de.nu_ine
        JOIN tb_tipo_equipe te ON te.co_seq_tipo_equipe = e.tp_equipe
        JOIN tb_dim_tempo dt ON dt.co_seq_dim_tempo = fac.co_dim_tempo
        WHERE te.sg_tipo_equipe = 'EMULTI' AND dt.dt_registro BETWEEN :inicio AND :fim
        """
    )
    r2 = sessao.execute(
        sql_coletiva,
        {"inicio": competencia_inicio, "fim": competencia_fim, "tipo_reuniao": TIPO_ATIVIDADE_REUNIAO_EQUIPE,
         "tema": f"%|{TEMA_DISCUSSAO_CASO_PTS}|%"},
    ).one()

    return {
        "atendimentos": r.atendimentos or 0,
        "pessoas_atendidas": r.pessoas_atendidas or 0,
        "atividades_coletivas": r2.atividades or 0,
        "participantes_coletivas": r2.participantes or 0,
        "discussoes_caso_pts": r2.discussoes_caso or 0,
    }


def calcular_m1_media_atendimentos(sessao: Session, competencia_inicio: date, competencia_fim: date) -> ResultadoBoaPratica:
    """M1 -- média de atendimentos (individuais + participações em atividade
    coletiva) por pessoa atendida pela eMulti, no quadrimestre.

    Limitação: o denominador (pessoas atendidas) só conta quem teve
    atendimento individual -- participantes exclusivos de atividade coletiva
    não são identificáveis nominalmente nesta base (mesma limitação de MIAC
    encontrada no CVAT e em B4), então entram no numerador mas não no
    denominador. Isso tende a inflar levemente a média.
    """
    dados = _atendimentos_e_atividades_emulti(sessao, competencia_inicio, competencia_fim)
    numerador = dados["atendimentos"] + dados["participantes_coletivas"]
    denominador = dados["pessoas_atendidas"]
    valor = round(numerador / denominador, 2) if denominador else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=numerador, denominador=denominador)


def calcular_m2_acoes_compartilhadas(sessao: Session, competencia_inicio: date, competencia_fim: date) -> ResultadoBoaPratica:
    """M2 -- ações compartilhadas (discussão de caso/PTS em reunião de
    equipe) por profissional lotado na eMulti, no quadrimestre.

    Simplificação relevante: não consegui confirmar de forma confiável nesta
    base o "atendimento individual compartilhado" (2 profissionais na mesma
    consulta) -- os campos co_dim_profissional_2/co_dim_equipe_2 de
    tb_fat_atendimento_individual estão preenchidos com um valor
    aparentemente genérico em 100% dos registros, não parecem indicar
    compartilhamento real. Por isso M2 conta apenas reuniões de equipe com
    tema "Discussão de caso/Projeto terapêutico singular" (tb_tema_reuniao
    id=5), dividido pelo nº de profissionais ativos lotados na eMulti -- uma
    aproximação, não a fórmula oficial exata da ficha técnica.
    """
    dados = _atendimentos_e_atividades_emulti(sessao, competencia_inicio, competencia_fim)
    sql_profissionais = text(
        """
        SELECT count(DISTINCT l.co_prof) FROM tb_lotacao l
        JOIN tb_equipe e ON e.co_seq_equipe = l.co_equipe
        JOIN tb_tipo_equipe te ON te.co_seq_tipo_equipe = e.tp_equipe
        WHERE te.sg_tipo_equipe = 'EMULTI' AND l.dt_desativacao_lotacao IS NULL
        """
    )
    denominador = sessao.execute(sql_profissionais).scalar() or 0
    numerador = dados["discussoes_caso_pts"]
    valor = round(numerador / denominador, 2) if denominador else 0.0
    return ResultadoBoaPratica(valor=valor, numerador=numerador, denominador=denominador)
