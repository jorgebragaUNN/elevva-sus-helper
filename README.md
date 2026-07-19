# ELEVVA SUS | Helper

Sistema de monitoramento dos indicadores do Novo Financiamento da Atenção Primária à Saúde (CVAT e Componente de Qualidade), lendo dados diretamente do banco de produção do e-SUS PEC.

## O problema

Gestores da Atenção Primária precisam acompanhar os indicadores de qualidade do financiamento federal (CVAT, Boas Práticas, Saúde Bucal, Equipes Multiprofissionais, Saúde da Família Ribeirinha) em tempo hábil para agir **dentro do próprio quadrimestre** — hoje, na prática, o resultado só é conhecido quando o período já fechou, tarde demais para corrigir o que está pendente. Os dados que alimentariam esse acompanhamento já existem no e-SUS PEC, mas ficam presos em um banco PostgreSQL de mais de mil tabelas, sem nenhuma visualização amigável nem uma lista acionável de quais pacientes especificamente estão pendentes em cada critério.

## A solução

O ELEVVA SUS | Helper conecta-se em modo **somente leitura** ao banco de produção do e-SUS PEC e calcula, direto das tabelas reais, os indicadores oficiais do Novo Financiamento da APS:

- **CVAT** — Dimensão Cadastro, Dimensão Acompanhamento e Score Final;
- **Boas Práticas (C1-C7)** — Equipe de Atenção Primária / Saúde da Família;
- **Saúde Bucal (B1-B6)**;
- **Equipes Multiprofissionais / eMulti (M1-M2)**;
- **Saúde da Família Ribeirinha (R1-R6)**.

Cada indicador é exibido com as faixas de corte oficiais (Regular/Suficiente/Bom/Ótimo), cálculo sob demanda com cache local (para não sobrecarregar o banco de produção a cada acesso), e — para os indicadores em que faz sentido — uma **lista nominal dos pacientes pendentes**, já indicando qual critério específico falta para cada um, para que a equipe corrija a tempo.

## Stack técnica

| Camada | Tecnologia |
|---|---|
| Backend / rotas | [FastAPI](https://fastapi.tiangolo.com/) 0.115 |
| Servidor ASGI | Uvicorn 0.30 |
| Frontend | Jinja2 3.1 (templates server-side) + HTMX (interações parciais, sem build de SPA) + Tailwind CSS (via CDN) |
| Acesso a dados | SQLAlchemy 2.0 |
| Banco de produção | PostgreSQL (e-SUS PEC), acesso somente leitura |
| Cache local | SQLite |
| Configuração | pydantic-settings 2.5 |
| Driver PostgreSQL | psycopg2-binary 2.9 |

Versões exatas em [`requirements.txt`](requirements.txt).

## Arquitetura

- **Conexão somente leitura ao e-SUS PEC**: usa uma *role* de banco dedicada (`esus_leitura`, sem permissão de escrita) e abre cada sessão com `default_transaction_read_only=on` — o próprio PostgreSQL rejeita qualquer `INSERT`/`UPDATE`/`DELETE`, mesmo que a role um dia ganhe permissões a mais por engano (ver `app/core/db_esus.py`).
- **Introspecção de schema**: o schema do e-SUS PEC varia entre instalações e versões, então o projeto documenta os conceitos esperados (`app/schema/esus_reflection.py`) e usa `scripts/inspect_schema.py` para confirmar contra o banco real quais tabelas/colunas existem de fato, antes de qualquer indicador depender de um nome específico.
- **Motor de indicadores modular** (`app/indicators/`): `populacao.py` (vinculação pessoa↔equipe), `condicoes.py` (populações por condição CID-10/CIAP-2), e um módulo por componente do financiamento (`cvat.py`, `qualidade_esf.py`, `qualidade_bucal.py`, `qualidade_emulti.py`, `qualidade_ribeirinha.py`), reaproveitando a base comum em vez de duplicar lógica.
- **Cache por competência**: cada indicador é recalculado sob demanda (botão "Calcular"/"Recalcular" na interface) e o resultado fica salvo no SQLite local por indicador e por competência (quadrimestre) — não há recálculo automático agendado nem cálculo em tempo real a cada carregamento de página.

## Como rodar localmente

Pré-requisitos: Python 3.12+ e acesso (mesmo que só para testes) a um PostgreSQL com o schema do e-SUS PEC.

```bash
# 1. Clonar o repositório
git clone <url-do-repositorio>
cd elevvasusgestao_aps

# 2. Criar e ativar o ambiente virtual
python -m venv .venv
source .venv/Scripts/activate      # Windows (Git Bash)
# .venv\Scripts\activate.bat       # Windows (cmd)
# source .venv/bin/activate        # Linux/macOS

# 3. Instalar as dependências
pip install -r requirements.txt

# 4. Configurar variáveis de ambiente
cp .env.example .env
# edite .env com host/porta/usuário/senha do e-SUS PEC (ver instruções de
# role somente leitura comentadas no próprio arquivo)

# 5. Rodar o servidor de desenvolvimento
uvicorn app.main:app --reload --port 8000
```

Acesse `http://localhost:8000`. Sem um `.env` configurado, o sistema sobe em modo demonstração (dados fictícios) em vez de falhar.

Para conferir o schema real do banco antes de ajustar qualquer indicador:

```bash
python scripts/inspect_schema.py
```

## Status

**Em desenvolvimento ativo.** Implementado e validado contra banco de produção real: CVAT, Boas Práticas (C1-C7), Saúde Bucal (B1-B6), eMulti (M1-M2) e Saúde da Família Ribeirinha (R1-R6). As decisões de simplificação tomadas onde a norma não pôde ser implementada de forma exata estão documentadas em [`docs/ressalvas-metodologicas.docx`](docs/ressalvas-metodologicas.docx).

Ainda não implementado: seção de relatórios detalhados (com gráficos), configuração da faixa populacional do município via interface (hoje é feita por variável de ambiente), suporte a múltiplos municípios/bancos na mesma instância.
