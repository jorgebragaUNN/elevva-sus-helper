"""Parâmetro de pessoas vinculadas por equipe (Dimensão Cadastro/Acompanhamento
do CVAT), por porte populacional do município.

Fonte confirmada: Portaria SAPS/MS nº 161/2024, Anexo III ("Faixa de Pessoas
Vinculadas e Acompanhadas por Equipe de Saúde da Família e Equipe de Atenção
Primária à Saúde"), que o Art. 12 dessa portaria remete como equivalente ao
Anexo XCIX da Portaria de Consolidação GM/MS nº 6/2017. Valor de eSF
confirmado de forma independente também no FAQ oficial do Ministério da
Saúde (gov.br/saude).
"""

from app.core.config import settings

# faixa -> {sigla_equipe: parâmetro de pessoas vinculadas}
PARAMETROS: dict[str, dict[str, int]] = {
    "ate_20k": {"ESF": 2000, "EAP_30H": 1500, "EAP_20H": 1000},
    "20k_50k": {"ESF": 2500, "EAP_30H": 1875, "EAP_20H": 1250},
    "50k_100k": {"ESF": 2750, "EAP_30H": 2063, "EAP_20H": 1375},
    "acima_100k": {"ESF": 3000, "EAP_30H": 2250, "EAP_20H": 1500},
}


def parametro_esf() -> int:
    """Parâmetro para eSF na faixa populacional configurada do município.

    Equipes eAP (30h/20h) não existem hoje neste banco (só ESF/ESB/EMULTI/EMSI
    foram encontrados na introspecção) -- quando existirem, a equipe precisa
    ser distinguida por carga horária (não há isso em tb_equipe hoje) para
    escolher entre EAP_30H/EAP_20H em vez de usar sempre o valor de ESF.
    """
    faixa = PARAMETROS.get(settings.municipio_faixa_populacional, PARAMETROS["ate_20k"])
    return faixa["ESF"]
