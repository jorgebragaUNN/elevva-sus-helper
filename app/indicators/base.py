from dataclasses import dataclass
from typing import Literal

Cor = Literal["vermelho", "amarelo", "verde", "azul"]
Polaridade = Literal["maior_melhor", "menor_melhor"]

# Classes tailwind por cor semântica (mantém o mesmo código de cores da referência,
# em tons mais suaves/modernos).
CORES_TAILWIND = {
    "vermelho": "bg-rose-400",
    "amarelo": "bg-amber-400",
    "verde": "bg-emerald-400",
    "azul": "bg-sky-500",
}

CORES_TEXTO_TAILWIND = {
    "vermelho": "text-rose-600",
    "amarelo": "text-amber-600",
    "verde": "text-emerald-600",
    "azul": "text-sky-600",
}


@dataclass(frozen=True)
class Faixa:
    label: str
    cor: Cor
    minimo: float
    maximo: float


@dataclass
class ResultadoIndicador:
    valor: float
    numerador: float | None = None
    denominador: float | None = None
    calculado_em: str | None = None


@dataclass
class PacientePendente:
    nome: str
    cns_ou_cpf: str
    data_nascimento: str
    equipe: str
    criterio_pendente: str


@dataclass
class IndicadorDef:
    codigo: str
    nome: str
    componente: str
    unidade: str
    escala_min: float
    escala_max: float
    faixas: list[Faixa]
    polaridade: Polaridade = "maior_melhor"
    resultado: ResultadoIndicador | None = None

    def faixa_atingida(self) -> Faixa | None:
        if self.resultado is None:
            return None
        for faixa in self.faixas:
            if faixa.minimo <= self.resultado.valor <= faixa.maximo:
                return faixa
        return None


def montar_barra(indicador: IndicadorDef) -> dict:
    """Pré-computa os segmentos coloridos (% da largura) e a posição do marcador
    de valor atual, para o template desenhar a barra sem lógica no Jinja."""
    escala = indicador.escala_max - indicador.escala_min or 1
    segmentos = []
    for faixa in sorted(indicador.faixas, key=lambda f: f.minimo):
        ini = max(faixa.minimo, indicador.escala_min)
        fim = min(faixa.maximo, indicador.escala_max)
        if fim <= ini:
            continue
        largura_pct = (fim - ini) / escala * 100
        segmentos.append({"cor": CORES_TAILWIND[faixa.cor], "largura_pct": largura_pct})

    marcador_pct = 0.0
    if indicador.resultado is not None:
        valor = min(max(indicador.resultado.valor, indicador.escala_min), indicador.escala_max)
        marcador_pct = (valor - indicador.escala_min) / escala * 100

    faixa_atual = indicador.faixa_atingida()
    return {
        "segmentos": segmentos,
        "marcador_pct": marcador_pct,
        "cor_texto": CORES_TEXTO_TAILWIND[faixa_atual.cor] if faixa_atual else "text-slate-500",
        "faixa_label": faixa_atual.label if faixa_atual else "Sem cálculo",
    }
