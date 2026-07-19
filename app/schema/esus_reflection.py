"""Mapa de conceitos do e-SUS PEC para nomes de tabela.

Os nomes exatos de tabela variam entre versões/instalações do e-SUS PEC (e entre o
módulo "PEC" propriamente dito e o módulo CDS de importação). Em vez de apostar em
um nome único, cada conceito lista **padrões candidatos** (usados com ILIKE na
introspecção via `scripts/inspect_schema.py`) — o nome real confirmado deve ser
preenchido na coluna `confirmado` depois de rodar a introspecção contra o banco
de produção.

Cada indicador em app/indicators/*.py deve referenciar os nomes já confirmados
aqui, nunca um nome adivinhado direto na query.
"""

from dataclasses import dataclass


@dataclass
class ConceitoTabela:
    conceito: str
    modelo_informacao: str | None  # sigla oficial da NT 30/2025 (MICI, MIAI, ...), quando aplicável
    padroes_candidatos: list[str]
    confirmado: str | None = None  # nome real da tabela, preenchido após inspect_schema.py


CONCEITOS: list[ConceitoTabela] = [
    ConceitoTabela("Cadastro individual do cidadão", "MICI", ["%cidadao%"],
                   confirmado="tb_cidadao (+ tb_cidadao_vinculacao_equipe para vínculo com equipe)"),
    ConceitoTabela("Cadastro domiciliar/territorial", "MICDT", ["%domicilio%", "%familia%", "%territ%"],
                   confirmado="tb_familia + tb_cds_domicilio (fato: tb_fat_cad_dom_familia)"),
    ConceitoTabela("Atendimento individual", "MIAI", ["%atendimento_individual%", "%atend_individual%"],
                   confirmado="tb_cds_atend_individual (fato: tb_fat_atendimento_individual)"),
    ConceitoTabela("Atendimento odontológico individual", "MIAOI", ["%odont%"],
                   confirmado="tb_cds_atend_odonto (fato: tb_fat_atendimento_odonto)"),
    ConceitoTabela("Atividade coletiva", "MIAC", ["%atividade_coletiva%", "%ativ_coletiva%"],
                   confirmado="tb_atividade_coletiva (fato: tb_fat_atividade_coletiva)"),
    ConceitoTabela("Visita domiciliar e territorial", "MIVDT", ["%visita_domiciliar%", "%visita_territ%"],
                   confirmado="tb_cds_visita_domiciliar (fato: tb_fat_visita_domiciliar)"),
    ConceitoTabela("Procedimentos", "MIP", ["%procedimento%"],
                   confirmado="tb_fat_procedimento / tb_fat_atd_ind_procedimentos (dimensão: tb_dim_procedimento)"),
    ConceitoTabela("Vacinação", "MIV", ["%vacina%", "%imuniz%"],
                   confirmado="tb_cds_vacinacao (ficha: tb_cds_ficha_vacinacao)"),
    ConceitoTabela("Marcadores de consumo alimentar", "MIMCA", ["%consumo_alimentar%", "%marcador%"],
                   confirmado="tb_marcador_consumo_alimentar (ficha: tb_cds_ficha_consumo_alimentar)"),
    ConceitoTabela("Problemas/condições (CID-10/CIAP-2 ativos)", None, ["%problema%", "%condicao%", "%prontuario%"],
                   confirmado="tb_problema (a confirmar colunas de status ativo/resolvido no M3)"),
    ConceitoTabela("Equipes", None, ["%equipe%"], confirmado="tb_equipe"),
    ConceitoTabela("Lotação de profissionais", None, ["%lotacao%", "%profissional%"], confirmado="tb_lotacao"),
    ConceitoTabela("Estabelecimento/CNES/INE", None, ["%cnes%", "%estabelecimento%", "%ine%"], confirmado="tb_cnes"),
]

# Bônus encontrado na introspecção: o e-SUS PEC mantém um data warehouse próprio
# (tabelas tb_fat_* / tb_dim_*), incluindo tabelas já consolidadas por cidadão
# (tb_fat_consolidado_cidadao_fai, _fci, _fp, _fvd, _fad, _fao) com campos como
# st_hprtnsao_artrl_ultima_ficha, st_diabete_ultima_ficha, co_dim_tempo_has,
# st_vacinacao_em_dia_prcltra etc. Isso pode simplificar bastante o cálculo de
# várias boas práticas (C2-C6) que hoje dependem de "última ocorrência em N
# meses" -- vale investigar essas tabelas antes de montar as queries do zero
# a partir das tabelas CDS brutas, no M3/M4.
