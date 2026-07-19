from dataclasses import dataclass
from datetime import date


# Cada quadrimestre avaliativo do Novo Financiamento da APS: (nº, mês inicial, mês final)
_QUADRIMESTRES = [
    (1, 1, 4),
    (2, 5, 8),
    (3, 9, 12),
]


@dataclass(frozen=True)
class Competencia:
    ano: int
    quadrimestre: int
    inicio: date
    fim: date

    @property
    def id(self) -> str:
        return f"{self.ano}-Q{self.quadrimestre}"

    @property
    def label(self) -> str:
        return (
            f"Q{self.quadrimestre}-{self.ano} "
            f"({self.inicio.strftime('%d/%m')} até {self.fim.strftime('%d/%m')})"
        )


def _ultimo_dia_mes(ano: int, mes: int) -> int:
    if mes == 12:
        proximo = date(ano + 1, 1, 1)
    else:
        proximo = date(ano, mes + 1, 1)
    return (proximo - date(ano, mes, 1)).days


def montar_competencia(ano: int, quadrimestre: int) -> Competencia:
    _, mes_ini, mes_fim = next(q for q in _QUADRIMESTRES if q[0] == quadrimestre)
    inicio = date(ano, mes_ini, 1)
    fim = date(ano, mes_fim, _ultimo_dia_mes(ano, mes_fim))
    return Competencia(ano=ano, quadrimestre=quadrimestre, inicio=inicio, fim=fim)


def competencia_atual(referencia: date | None = None) -> Competencia:
    hoje = referencia or date.today()
    quadrimestre = 1
    for q, mes_ini, mes_fim in _QUADRIMESTRES:
        if mes_ini <= hoje.month <= mes_fim:
            quadrimestre = q
            break
    return montar_competencia(hoje.year, quadrimestre)


def competencias_disponiveis(referencia: date | None = None, anos_anteriores: int = 1) -> list[Competencia]:
    """Lista de competências para o seletor: do ano corrente até N anos anteriores, mais recente primeiro."""
    hoje = referencia or date.today()
    atual = competencia_atual(hoje)
    lista: list[Competencia] = []
    for ano in range(atual.ano, atual.ano - anos_anteriores - 1, -1):
        for q, *_ in reversed(_QUADRIMESTRES):
            comp = montar_competencia(ano, q)
            if comp.inicio <= atual.fim:
                lista.append(comp)
    return lista


def buscar_competencia(competencia_id: str) -> Competencia:
    ano_str, q_str = competencia_id.split("-Q")
    return montar_competencia(int(ano_str), int(q_str))
