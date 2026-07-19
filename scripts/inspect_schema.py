"""Introspecção do schema real do e-SUS PEC.

Conecta com a role somente leitura (config via .env) e lista, para cada conceito
documentado em app/schema/esus_reflection.py, quais tabelas reais do banco batem
com os padrões candidatos -- para confirmarmos os nomes antes de escrever SQL de
indicador contra eles.

Uso:
    .venv/Scripts/python.exe scripts/inspect_schema.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402

from app.core.db_esus import sessao_esus  # noqa: E402
from app.schema.esus_reflection import CONCEITOS  # noqa: E402

SQL_TODAS_TABELAS = text(
    """
    SELECT table_schema, table_name
    FROM information_schema.tables
    WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
      AND table_type = 'BASE TABLE'
    ORDER BY table_schema, table_name
    """
)

SQL_COLUNAS = text(
    """
    SELECT column_name, data_type
    FROM information_schema.columns
    WHERE table_schema = :schema AND table_name = :tabela
    ORDER BY ordinal_position
    """
)


def _tabela_bate_padrao(nome_tabela: str, padroes: list[str]) -> bool:
    nome = nome_tabela.lower()
    for padrao in padroes:
        termo = padrao.strip("%").lower()
        if termo in nome:
            return True
    return False


def main() -> None:
    with sessao_esus() as sessao:
        todas = sessao.execute(SQL_TODAS_TABELAS).fetchall()

    print(f"Total de tabelas encontradas (fora dos schemas internos do Postgres): {len(todas)}\n")

    linhas_relatorio = [f"# Relatório de introspecção do schema — {len(todas)} tabelas\n"]

    for conceito in CONCEITOS:
        candidatas = [
            (schema, nome) for schema, nome in todas
            if _tabela_bate_padrao(nome, conceito.padroes_candidatos)
        ]
        print(f"## {conceito.conceito}" + (f" ({conceito.modelo_informacao})" if conceito.modelo_informacao else ""))
        linhas_relatorio.append(
            f"\n## {conceito.conceito}" + (f" ({conceito.modelo_informacao})" if conceito.modelo_informacao else "")
        )
        if not candidatas:
            print("  (nenhuma tabela encontrada para os padrões: %s)" % ", ".join(conceito.padroes_candidatos))
            linhas_relatorio.append(f"Nenhuma tabela encontrada para os padrões: {', '.join(conceito.padroes_candidatos)}")
        for schema, nome in candidatas:
            print(f"  - {schema}.{nome}")
            linhas_relatorio.append(f"- `{schema}.{nome}`")
            with sessao_esus() as sessao:
                colunas = sessao.execute(SQL_COLUNAS, {"schema": schema, "tabela": nome}).fetchall()
            linhas_relatorio.append("  Colunas: " + ", ".join(f"{c}:{t}" for c, t in colunas))
        print()

    linhas_relatorio.append("\n\n## Todas as tabelas do banco (inventário completo)\n")
    for schema, nome in todas:
        linhas_relatorio.append(f"- {schema}.{nome}")

    saida = Path(__file__).resolve().parent.parent / "data" / "schema_report.md"
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text("\n".join(linhas_relatorio), encoding="utf-8")
    print(f"Relatório completo salvo em: {saida}")


if __name__ == "__main__":
    main()
