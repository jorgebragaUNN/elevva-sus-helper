import random
from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from app.core.competencia import Competencia, buscar_competencia, competencia_atual, competencias_disponiveis
from app.core.config import settings
from app.core.db_app import sessao_app
from app.core.db_esus import sessao_esus
from app.indicators import (
    cvat,
    qualidade_bucal as qbucal,
    qualidade_cadastros as qcad,
    qualidade_emulti as qemulti,
    qualidade_esf as qesf,
    qualidade_ribeirinha as qrib,
    registry,
)
from app.indicators.base import ResultadoIndicador, montar_barra
from app.models_app import QualidadeCadastroCache, ResultadoIndicadorCache

router = APIRouter()
templates = Jinja2Templates(directory="app/web/templates")

# Indicadores já calculados a partir do banco real, por aba. Cada função
# recebe (sessao, competencia) -- a competência inteira, não só a data-fim,
# porque C1 precisa também do início do quadrimestre.
CALCULADORAS_REAIS = {
    "cadastro": lambda s, c: cvat.calcular_dimensao_cadastro(s, c.fim),
    "acompanhamento": lambda s, c: cvat.calcular_dimensao_acompanhamento(s, c.fim),
    "score_final": lambda s, c: cvat.calcular_score_final(s, c.fim),
    "c1": lambda s, c: qesf.calcular_c1_mais_acesso(s, c.inicio, c.fim),
    "c2": lambda s, c: qesf.calcular_c2_desenvolvimento_infantil(s, c.fim),
    "c3": lambda s, c: qesf.calcular_c3_gestantes_puerperas(s, c.inicio, c.fim),
    "c4": lambda s, c: qesf.calcular_c4_diabetes(s, c.fim),
    "c5": lambda s, c: qesf.calcular_c5_hipertensao(s, c.fim),
    "c6": lambda s, c: qesf.calcular_c6_pessoas_idosas(s, c.fim),
    "c7": lambda s, c: qesf.calcular_c7_prevencao_cancer_mulher(s, c.fim),
    "b1": lambda s, c: qbucal.calcular_b1_primeira_consulta(s, c.inicio, c.fim),
    "b2": lambda s, c: qbucal.calcular_b2_tratamento_concluido(s, c.inicio, c.fim),
    "b3": lambda s, c: qbucal.calcular_b3_taxa_exodontia(s, c.inicio, c.fim),
    "b4": lambda s, c: qbucal.calcular_b4_escovacao_supervisionada(s, c.inicio, c.fim),
    "b5": lambda s, c: qbucal.calcular_b5_procedimentos_preventivos(s, c.inicio, c.fim),
    "b6": lambda s, c: qbucal.calcular_b6_tratamento_atraumatico(s, c.inicio, c.fim),
    "m1": lambda s, c: qemulti.calcular_m1_media_atendimentos(s, c.inicio, c.fim),
    "m2": lambda s, c: qemulti.calcular_m2_acoes_compartilhadas(s, c.inicio, c.fim),
    "r1": lambda s, c: qrib.calcular_r1_mais_acesso(s, c.inicio, c.fim),
    "r2": lambda s, c: qrib.calcular_r2_desenvolvimento_infantil(s, c.fim),
    "r3": lambda s, c: qrib.calcular_r3_gestantes_puerperas(s, c.inicio, c.fim),
    "r4": lambda s, c: qrib.calcular_r4_diabetes(s, c.fim),
    "r5": lambda s, c: qrib.calcular_r5_hipertensao(s, c.fim),
    "r6": lambda s, c: qrib.calcular_r6_prevencao_cancer_mulher(s, c.fim),
}

CALCULADORAS_CADASTROS = {
    "individuais": qcad.calcular_individuais,
    "domiciliares": qcad.calcular_domiciliares,
}

PENDENTES_BOAS_PRATICAS = {
    "c2": lambda s, c: qesf.listar_pendentes_c2(s, c.fim),
    "c3": lambda s, c: qesf.listar_pendentes_c3(s, c.inicio, c.fim),
    "c4": lambda s, c: qesf.listar_pendentes_c4(s, c.fim),
    "c5": lambda s, c: qesf.listar_pendentes_c5(s, c.fim),
    "c6": lambda s, c: qesf.listar_pendentes_c6(s, c.fim),
}


def _resolver_competencia(competencia_id: str | None) -> Competencia:
    if competencia_id:
        try:
            return buscar_competencia(competencia_id)
        except (ValueError, StopIteration):
            pass
    return competencia_atual()


def _cache_indicador_get(codigo: str, competencia_id: str) -> ResultadoIndicadorCache | None:
    with sessao_app() as sessao:
        return sessao.scalars(
            select(ResultadoIndicadorCache).where(
                ResultadoIndicadorCache.codigo == codigo,
                ResultadoIndicadorCache.competencia_id == competencia_id,
            )
        ).first()


def _cache_indicador_salvar(codigo: str, competencia_id: str, valor: float,
                             numerador: float | None, denominador: float | None) -> ResultadoIndicadorCache:
    with sessao_app() as sessao:
        existente = sessao.scalars(
            select(ResultadoIndicadorCache).where(
                ResultadoIndicadorCache.codigo == codigo,
                ResultadoIndicadorCache.competencia_id == competencia_id,
            )
        ).first()
        if existente is None:
            existente = ResultadoIndicadorCache(codigo=codigo, competencia_id=competencia_id)
            sessao.add(existente)
        existente.valor = valor
        existente.numerador = numerador
        existente.denominador = denominador
        existente.calculado_em = datetime.now()
        sessao.flush()
        sessao.refresh(existente)
        return existente


def _aplicar_cache_indicadores(indicadores: list, competencia_id: str) -> None:
    """Sobrescreve o resultado demo dos indicadores já calculáveis com o
    último valor calculado e cacheado (se houver) para esta competência."""
    for indicador in indicadores:
        if indicador.codigo not in CALCULADORAS_REAIS:
            continue
        cache = _cache_indicador_get(indicador.codigo, competencia_id)
        if cache is not None:
            indicador.resultado = ResultadoIndicador(
                valor=cache.valor,
                numerador=cache.numerador,
                denominador=cache.denominador,
                calculado_em=cache.calculado_em.strftime("%d/%m/%Y %H:%M"),
            )


def _contexto_base(request: Request, competencia_id: str | None, aba: str | None):
    competencia = _resolver_competencia(competencia_id)
    aba_atual = aba or "vinculo"
    return {
        "request": request,
        "competencia": competencia,
        "conexao_esus_configurada": not settings.modo_demonstracao,
        "competencias": competencias_disponiveis(),
        "aba_atual": aba_atual,
        "componentes": registry.listar_componentes(),
    }


def _montar_cadastros(competencia_id: str) -> list[dict]:
    itens = registry.listar_qualidade_cadastros()
    if settings.modo_demonstracao:
        return itens
    with sessao_app() as sessao:
        for item in itens:
            if item["id"] not in CALCULADORAS_CADASTROS:
                continue
            cache = sessao.scalars(
                select(QualidadeCadastroCache).where(
                    QualidadeCadastroCache.tipo == item["id"],
                    QualidadeCadastroCache.competencia_id == competencia_id,
                )
            ).first()
            if cache is not None:
                item["breakdown"] = {
                    "corrigir": cache.corrigir, "atualizar": cache.atualizar,
                    "cadastro_ok": cache.cadastro_ok, "inativos": cache.inativos,
                }
                item["calculado_em"] = cache.calculado_em.strftime("%d/%m/%Y %H:%M")
    return itens


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, competencia: str | None = None, aba: str | None = None):
    contexto = _contexto_base(request, competencia, aba)
    indicadores = registry.obter_indicadores(contexto["aba_atual"])
    if not settings.modo_demonstracao:
        _aplicar_cache_indicadores(indicadores, contexto["competencia"].id)
    contexto["cards"] = [(ind, montar_barra(ind)) for ind in indicadores]
    contexto["cadastros"] = _montar_cadastros(contexto["competencia"].id)
    return templates.TemplateResponse("dashboard.html", contexto)


@router.post("/indicador/{codigo}/calcular", response_class=HTMLResponse)
def calcular_indicador(request: Request, codigo: str, competencia: str | None = None):
    indicador = registry.obter_indicador(codigo)
    if indicador is None:
        return HTMLResponse(status_code=404, content="Indicador não encontrado")
    competencia_obj = _resolver_competencia(competencia)

    calculadora = CALCULADORAS_REAIS.get(codigo)
    if calculadora is not None and not settings.modo_demonstracao:
        with sessao_esus() as sessao:
            resultado = calculadora(sessao, competencia_obj)
        cache = _cache_indicador_salvar(codigo, competencia_obj.id, resultado.valor,
                                         resultado.numerador, resultado.denominador)
        indicador.resultado = ResultadoIndicador(
            valor=cache.valor, numerador=cache.numerador, denominador=cache.denominador,
            calculado_em=cache.calculado_em.strftime("%d/%m/%Y %H:%M"),
        )
    else:
        # Sem conexão real (ou indicador ainda não implementado): mantém o
        # comportamento de demonstração para não travar a navegação na UI.
        valor_demo = indicador.resultado.valor if indicador.resultado else round(
            random.uniform(indicador.escala_min, indicador.escala_max), 2
        )
        indicador.resultado = ResultadoIndicador(
            valor=valor_demo,
            calculado_em=datetime.now().strftime("%d/%m/%Y %H:%M"),
        )

    barra = montar_barra(indicador)
    return templates.TemplateResponse(
        "partials/indicator_card.html",
        {"request": request, "indicador": indicador, "barra": barra, "competencia": competencia_obj},
    )


@router.post("/cadastros/{tipo}/calcular", response_class=HTMLResponse)
def calcular_cadastro(request: Request, tipo: str, competencia: str | None = None):
    competencia_obj = _resolver_competencia(competencia)
    itens = registry.listar_qualidade_cadastros()
    item = next((i for i in itens if i["id"] == tipo), None)
    if item is None:
        return HTMLResponse(status_code=404, content="Item não encontrado")

    calculadora = CALCULADORAS_CADASTROS.get(tipo)
    if calculadora is not None and not settings.modo_demonstracao:
        with sessao_esus() as sessao:
            resultado = calculadora(sessao, competencia_obj.fim)
        with sessao_app() as sessao_cache:
            existente = sessao_cache.scalars(
                select(QualidadeCadastroCache).where(
                    QualidadeCadastroCache.tipo == tipo,
                    QualidadeCadastroCache.competencia_id == competencia_obj.id,
                )
            ).first()
            if existente is None:
                existente = QualidadeCadastroCache(tipo=tipo, competencia_id=competencia_obj.id)
                sessao_cache.add(existente)
            existente.corrigir = resultado.corrigir
            existente.atualizar = resultado.atualizar
            existente.cadastro_ok = resultado.cadastro_ok
            existente.inativos = resultado.inativos
            existente.calculado_em = datetime.now()
            sessao_cache.flush()
            item["breakdown"] = {
                "corrigir": existente.corrigir, "atualizar": existente.atualizar,
                "cadastro_ok": existente.cadastro_ok, "inativos": existente.inativos,
            }
            item["calculado_em"] = existente.calculado_em.strftime("%d/%m/%Y %H:%M")

    return templates.TemplateResponse(
        "partials/cadastro_item.html",
        {"request": request, "item": item, "competencia": competencia_obj},
    )


@router.get("/indicador/{codigo}/pendentes", response_class=HTMLResponse)
def listar_pendentes(request: Request, codigo: str, competencia: str | None = None):
    indicador = registry.obter_indicador(codigo)
    competencia_obj = _resolver_competencia(competencia)
    if indicador is None:
        return HTMLResponse(status_code=404, content="Indicador não encontrado")

    if codigo in ("cadastro", "acompanhamento") and not settings.modo_demonstracao:
        with sessao_esus() as sessao:
            pendentes = cvat.listar_pendentes(sessao, codigo, competencia_obj.fim)
        aviso = None
    elif codigo in PENDENTES_BOAS_PRATICAS and not settings.modo_demonstracao:
        with sessao_esus() as sessao:
            pendentes = PENDENTES_BOAS_PRATICAS[codigo](sessao, competencia_obj)
        aviso = None
    else:
        pendentes = [
            {"nome": "Maria da Silva Souza", "cns_ou_cpf": "700 0000 0000 0001", "data_nascimento": "12/03/1990",
             "equipe": "eSF 01 - Centro", "criterio_pendente": "Dado de demonstração"},
            {"nome": "João Pereira Lima", "cns_ou_cpf": "700 0000 0000 0002", "data_nascimento": "05/11/1985",
             "equipe": "eSF 02 - Vila Nova", "criterio_pendente": "Dado de demonstração"},
            {"nome": "Ana Beatriz Costa", "cns_ou_cpf": "700 0000 0000 0003", "data_nascimento": "27/07/2001",
             "equipe": "eSF 01 - Centro", "criterio_pendente": "Dado de demonstração"},
        ]
        aviso = "Dados de demonstração — a lista real de pacientes será obtida do e-SUS PEC a partir do próximo marco de implementação."

    return templates.TemplateResponse(
        "pendentes.html",
        {
            "request": request,
            "indicador": indicador,
            "competencia": competencia_obj,
            "pendentes": pendentes,
            "aviso": aviso,
        },
    )
