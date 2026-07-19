from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.db_app import get_app_engine


class Base(DeclarativeBase):
    pass


class ResultadoIndicadorCache(Base):
    """Último resultado calculado de um indicador (agregado no nível do município,
    somando numerador/denominador de todas as equipes elegíveis), por competência.

    O cálculo é sob demanda (botão "Calcular" na UI), não em tempo real a cada
    carregamento de página -- por isso precisa de cache: consultar o e-SUS PEC em
    produção toda vez que alguém abre o painel seria pesado e desnecessário.
    """

    __tablename__ = "resultado_indicador_cache"
    __table_args__ = (UniqueConstraint("codigo", "competencia_id", name="uq_codigo_competencia"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(20), index=True)
    competencia_id: Mapped[str] = mapped_column(String(10), index=True)
    valor: Mapped[float] = mapped_column(Float)
    numerador: Mapped[float | None] = mapped_column(Float, nullable=True)
    denominador: Mapped[float | None] = mapped_column(Float, nullable=True)
    calculado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class QualidadeCadastroCache(Base):
    """Último resultado calculado do painel 'Qualidade dos Cadastros' (Corrigir/
    Atualizar/Cadastro Ok/Inativos), por tipo (individuais/domiciliares) e
    competência."""

    __tablename__ = "qualidade_cadastro_cache"
    __table_args__ = (UniqueConstraint("tipo", "competencia_id", name="uq_tipo_competencia"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(20), index=True)
    competencia_id: Mapped[str] = mapped_column(String(10), index=True)
    corrigir: Mapped[int] = mapped_column(Integer)
    atualizar: Mapped[int] = mapped_column(Integer)
    cadastro_ok: Mapped[int] = mapped_column(Integer)
    inativos: Mapped[int] = mapped_column(Integer)
    calculado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


def criar_tabelas() -> None:
    Base.metadata.create_all(get_app_engine())
