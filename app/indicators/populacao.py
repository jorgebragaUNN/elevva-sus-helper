"""Vinculação de pessoas às equipes -- base para o CVAT e para os indicadores
de qualidade (que também usam "pessoas vinculadas à equipe" como denominador).

Tabelas confirmadas via scripts/inspect_schema.py (ver data/schema_report.md):
- tb_cidadao: cadastro individual (MICI). Colunas usadas: co_seq_cidadao,
  st_ativo, st_fora_area, dt_atualizado, dt_atualizado_cadsus.
- tb_cidadao_vinculacao_equipe: 1 linha por cidadão (confirmado sem
  duplicados em produção), com nu_ine da equipe atual, st_saida_cadastro_*
  (exclusões) e dt_atualizacao_cadastro.
- tb_cidadao_nucleo_familiar: cadastro domiciliar/territorial (MICDT) do
  cidadão -- presença de linha com dt_ultima_atualizacao recente = pessoa
  também tem cadastro domiciliar válido (fator 1,5 em vez de 0,75).
- tb_equipe / tb_tipo_equipe: metadados e tipo da equipe.

IMPORTANTE: a data exata usada como "dt_atualizado" (cadastro individual) e a
combinação com dt_atualizacao_cadastro/dt_atualizado_cadsus é uma
interpretação da NT 30/2025 sobre os campos reais do banco -- ainda não
validada cruzando com o relatório de indicadores nativo do e-SUS PEC. Vale
conferir isso antes de reportar números para decisões financeiras.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session

# Grupos de equipe relevantes (siglas de tb_tipo_equipe.sg_tipo_equipe).
# EMSI (saúde indígena), EACS, EPEN e afins ficam fora do escopo do sistema.
GRUPOS_TIPO_EQUIPE: dict[str, list[str]] = {
    "vinculo": ["ESF", "EAP"],
    "boas_praticas": ["ESF", "EAP"],
    "bucal": ["ESB"],
    "emulti": ["EMULTI"],
    "ribeirinha": ["ESFR", "ESFF"],
}


@dataclass
class Equipe:
    nu_ine: str
    nome: str
    tipo: str


@dataclass
class PopulacaoEquipe:
    nu_ine: str
    somente_individual: int
    com_domiciliar: int

    @property
    def total_pessoas(self) -> int:
        return self.somente_individual + self.com_domiciliar

    @property
    def pontuado(self) -> float:
        return self.somente_individual * 0.75 + self.com_domiciliar * 1.5


def listar_equipes(sessao: Session, grupo: str) -> list[Equipe]:
    siglas = GRUPOS_TIPO_EQUIPE.get(grupo, [])
    if not siglas:
        return []
    sql = text(
        """
        SELECT DISTINCT e.nu_ine, e.no_equipe, te.sg_tipo_equipe
        FROM tb_equipe e
        JOIN tb_tipo_equipe te ON te.co_seq_tipo_equipe = e.tp_equipe
        WHERE e.st_ativo = 1 AND te.sg_tipo_equipe = ANY(:siglas)
        ORDER BY e.no_equipe
        """
    )
    linhas = sessao.execute(sql, {"siglas": siglas}).fetchall()
    return [Equipe(nu_ine=nu_ine, nome=nome, tipo=tipo) for nu_ine, nome, tipo in linhas]


def cidadaos_vinculados(sessao: Session, grupo: str) -> set[int]:
    """Conjunto de co_seq_cidadao vinculados a alguma equipe ativa do grupo
    informado (ex.: 'boas_praticas' = eSF/eAP) -- usado para restringir
    populações de indicadores de qualidade à área de cobertura das equipes."""
    siglas = GRUPOS_TIPO_EQUIPE.get(grupo, [])
    if not siglas:
        return set()
    sql = text(
        """
        SELECT DISTINCT v.co_cidadao
        FROM tb_cidadao_vinculacao_equipe v
        JOIN tb_equipe e ON e.nu_ine = v.nu_ine
        JOIN tb_tipo_equipe te ON te.co_seq_tipo_equipe = e.tp_equipe
        WHERE e.st_ativo = 1 AND te.sg_tipo_equipe = ANY(:siglas)
        """
    )
    return {r[0] for r in sessao.execute(sql, {"siglas": siglas}).fetchall()}


def cidadaos_vinculados_a_equipes(sessao: Session, nu_ines: list[str]) -> set[int]:
    """Conjunto de co_seq_cidadao vinculados a um conjunto específico de
    equipes (por nu_ine) -- usado quando o denominador de um indicador não é
    "todas as eSF/eAP" mas sim a(s) equipe(s) de referência de uma eSB/eMulti."""
    if not nu_ines:
        return set()
    sql = text("SELECT DISTINCT co_cidadao FROM tb_cidadao_vinculacao_equipe WHERE nu_ine = ANY(:ines)")
    return {r[0] for r in sessao.execute(sql, {"ines": nu_ines}).fetchall()}


def equipes_referencia_esb(sessao: Session) -> list[dict]:
    """Para cada equipe de Saúde Bucal (eSB) ativa, retorna a(s) equipe(s)
    eSF/eAP de referência (vínculo registrado em tb_vinculacao_equipes)."""
    sql = text(
        """
        SELECT esb.nu_ine AS nu_ine_esb, ref.nu_ine AS nu_ine_referencia
        FROM tb_vinculacao_equipes ve
        JOIN tb_equipe esb ON esb.co_seq_equipe = ve.co_equipe_principal
        JOIN tb_tipo_equipe te_esb ON te_esb.co_seq_tipo_equipe = esb.tp_equipe
        JOIN tb_equipe ref ON ref.co_seq_equipe = ve.co_equipe_vinculada
        JOIN tb_tipo_equipe te_ref ON te_ref.co_seq_tipo_equipe = ref.tp_equipe
        WHERE esb.st_ativo = 1 AND te_esb.sg_tipo_equipe = 'ESB'
          AND ref.st_ativo = 1 AND te_ref.sg_tipo_equipe IN ('ESF', 'EAP')
        """
    )
    return [{"nu_ine_esb": r.nu_ine_esb, "nu_ine_referencia": r.nu_ine_referencia} for r in sessao.execute(sql)]


def pessoas_cadastradas_por_equipe(sessao: Session, competencia_fim: date) -> dict[str, PopulacaoEquipe]:
    """Conta, por equipe (nu_ine), quantas pessoas têm cadastro individual (MICI)
    atualizado nos últimos 24 meses (excluindo fora de área / mudança de
    território / óbito), separando quem também tem cadastro domiciliar
    (MICDT) atualizado no mesmo período (fator 1,5) de quem só tem o
    individual (fator 0,75) -- regras da NT 30/2025, Dimensão Cadastro.
    """
    data_corte = competencia_fim.replace(year=competencia_fim.year - 2)
    sql = text(
        """
        SELECT
            v.nu_ine,
            count(*) FILTER (
                WHERE nf.co_cidadao IS NULL OR nf.dt_ultima_atualizacao < :data_corte
            ) AS somente_individual,
            count(*) FILTER (
                WHERE nf.co_cidadao IS NOT NULL AND nf.dt_ultima_atualizacao >= :data_corte
            ) AS com_domiciliar
        FROM tb_cidadao c
        JOIN tb_cidadao_vinculacao_equipe v ON v.co_cidadao = c.co_seq_cidadao
        LEFT JOIN (
            SELECT co_cidadao, nu_ine, max(dt_ultima_atualizacao) AS dt_ultima_atualizacao
            FROM tb_cidadao_nucleo_familiar
            GROUP BY co_cidadao, nu_ine
        ) nf ON nf.co_cidadao = c.co_seq_cidadao AND nf.nu_ine = v.nu_ine
        WHERE c.st_ativo = 1
          AND coalesce(c.st_fora_area, 0) = 0
          AND coalesce(v.st_saida_cadastro_territorio, 0) = 0
          AND coalesce(v.st_saida_cadastro_obito, 0) = 0
          AND v.nu_ine IS NOT NULL
          AND coalesce(v.dt_atualizacao_cadastro::date, c.dt_atualizado, c.dt_atualizado_cadsus) >= :data_corte
        GROUP BY v.nu_ine
        """
    )
    linhas = sessao.execute(sql, {"data_corte": data_corte}).fetchall()
    return {
        nu_ine: PopulacaoEquipe(nu_ine=nu_ine, somente_individual=so_ind, com_domiciliar=com_dom)
        for nu_ine, so_ind, com_dom in linhas
    }


@dataclass
class AcompanhamentoEquipe:
    nu_ine: str
    peso_1_0: int  # grupo A: sem critério de vulnerabilidade
    peso_1_2: int  # grupo B: idoso (>=60) ou criança (<5 anos incompletos)
    peso_1_3: int  # grupo C: beneficiário PBF (BPC não disponível no e-SUS PEC)
    peso_2_5: int  # grupo D: idoso/criança + PBF

    @property
    def pontuado(self) -> float:
        return self.peso_1_0 * 1.0 + self.peso_1_2 * 1.2 + self.peso_1_3 * 1.3 + self.peso_2_5 * 2.5


def pessoas_acompanhadas_por_equipe(sessao: Session, competencia_fim: date) -> dict[str, AcompanhamentoEquipe]:
    """Conta, por equipe, pessoas acompanhadas nos últimos 12 meses (NT 30/2025,
    2.6.4): mais de um contato assistencial, sendo pelo menos um deles uma
    "prática de cuidado" (MIAI/MIAOI/MIVDT), combinada com um procedimento
    (MIV) ou com outra prática de cuidado -- ponderadas por grupo de
    vulnerabilidade (idoso/criança e beneficiário Bolsa Família).

    Limitações assumidas (ver data/schema_report.md para os nomes reais):
    - Atividade coletiva (MIAC) e marcadores de consumo alimentar (MIMCA) não
      entraram: não há chave de junção por cidadão nas tabelas encontradas
      (participação em atividade coletiva é só agregada por ficha, e
      marcadores de consumo alimentar não referencia o cidadão);
    - Procedimentos (MIP) fora a vacinação também ficaram de fora pelo mesmo
      motivo -- tb_fat_procedimento é agregada por ficha, sem cidadão;
    - Vacinação é casada por CNS (nu_cartao_sus = tb_cidadao.nu_cns);
    - BPC não é registrado no e-SUS PEC nesta instalação (a única tabela que
      referenciaria isso, rl_beneficio_cidadao_aldeado, está vazia) -- só o
      peso de Bolsa Família (1,3/2,5) é aplicado, casado por CNS via
      tb_cidadao_bolsa_familia (tp_documento='CNS'), usando a vigência mais
      recente disponível na tabela.
    """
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
            FROM contatos
            GROUP BY co_cidadao
            HAVING count(DISTINCT dt_contato) >= 2 AND count(*) FILTER (WHERE categoria = 'pratica') >= 1
        ),
        pbf_vigencia AS (
            SELECT max(ds_vigencia) AS vigencia FROM tb_cidadao_bolsa_familia
        ),
        pbf AS (
            SELECT DISTINCT bf.nu_documento AS nu_cns
            FROM tb_cidadao_bolsa_familia bf, pbf_vigencia
            WHERE bf.tp_documento = 'CNS' AND bf.ds_vigencia = pbf_vigencia.vigencia
        )
        SELECT
            v.nu_ine,
            count(*) FILTER (WHERE NOT vulneravel_idade AND NOT beneficiario_pbf) AS peso_1_0,
            count(*) FILTER (WHERE vulneravel_idade AND NOT beneficiario_pbf) AS peso_1_2,
            count(*) FILTER (WHERE NOT vulneravel_idade AND beneficiario_pbf) AS peso_1_3,
            count(*) FILTER (WHERE vulneravel_idade AND beneficiario_pbf) AS peso_2_5
        FROM (
            SELECT
                c.co_seq_cidadao,
                (date_part('year', age(:data_corte_idade, c.dt_nascimento)) >= 60
                 OR c.dt_nascimento > (:data_corte_idade - interval '5 years')) AS vulneravel_idade,
                (pbf.nu_cns IS NOT NULL) AS beneficiario_pbf
            FROM contagem cg
            JOIN tb_cidadao c ON c.co_seq_cidadao = cg.co_cidadao
            LEFT JOIN pbf ON pbf.nu_cns = c.nu_cns
        ) base
        JOIN tb_cidadao_vinculacao_equipe v ON v.co_cidadao = base.co_seq_cidadao
        WHERE v.nu_ine IS NOT NULL
        GROUP BY v.nu_ine
        """
    )
    linhas = sessao.execute(
        sql, {"data_corte": data_corte, "data_corte_idade": competencia_fim}
    ).fetchall()
    return {
        nu_ine: AcompanhamentoEquipe(nu_ine=nu_ine, peso_1_0=p10, peso_1_2=p12, peso_1_3=p13, peso_2_5=p25)
        for nu_ine, p10, p12, p13, p25 in linhas
    }
