from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configurações da aplicação. Valores reais via .env (nunca commitado)."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="", extra="ignore")

    app_nome: str = "ELEVVA SUS | Helper"

    # Banco de produção do e-SUS PEC (Postgres, acesso somente leitura).
    # Deixe em branco enquanto não há conexão real: o app roda em modo demonstração.
    # 5433 é a porta padrão do Postgres embarcado no instalador do e-SUS PEC.
    esus_db_host: str = ""
    esus_db_port: int = 5433
    esus_db_name: str = ""
    esus_db_user: str = ""
    esus_db_password: str = ""

    # Banco local do app (cache de resultados calculados, config).
    app_db_url: str = "sqlite:///./data/app.db"

    # Faixa populacional do município, usada no parâmetro de pessoas vinculadas
    # por equipe do CVAT (Portaria SAPS/MS nº 161/2024, Anexo III).
    # Valores possíveis: ate_20k | 20k_50k | 50k_100k | acima_100k
    municipio_faixa_populacional: str = "ate_20k"

    @property
    def esus_db_url(self) -> str | None:
        if not (self.esus_db_host and self.esus_db_name and self.esus_db_user):
            return None
        usuario = quote_plus(self.esus_db_user)
        senha = quote_plus(self.esus_db_password)
        return (
            f"postgresql+psycopg2://{usuario}:{senha}"
            f"@{self.esus_db_host}:{self.esus_db_port}/{self.esus_db_name}"
        )

    @property
    def modo_demonstracao(self) -> bool:
        return self.esus_db_url is None


settings = Settings()
