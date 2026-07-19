from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

_engine: Engine | None = None
_SessionLocal: sessionmaker | None = None


def get_engine() -> Engine:
    """Engine somente leitura para o Postgres do e-SUS PEC.

    Além da role `esus_leitura` (sem GRANT de escrita), a sessão é aberta com
    `default_transaction_read_only=on`: qualquer INSERT/UPDATE/DELETE é
    rejeitado pelo próprio Postgres, mesmo que a role um dia ganhe permissões
    a mais por engano.
    """
    global _engine
    if _engine is None:
        if settings.esus_db_url is None:
            raise RuntimeError(
                "ESUS_DB_HOST/NAME/USER não configurados no .env — sistema em modo demonstração."
            )
        _engine = create_engine(
            settings.esus_db_url,
            pool_pre_ping=True,
            connect_args={"options": "-c default_transaction_read_only=on"},
        )
    return _engine


def get_session_factory() -> sessionmaker:
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), autoflush=False, autocommit=False)
    return _SessionLocal


@contextmanager
def sessao_esus():
    Sessao = get_session_factory()
    sessao: Session = Sessao()
    try:
        yield sessao
    finally:
        sessao.close()
