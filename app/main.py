from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.core.config import settings
from app.models_app import criar_tabelas
from app.web.routes import router as web_router

app = FastAPI(title=settings.app_nome)

app.mount("/static", StaticFiles(directory="app/web/static"), name="static")
app.include_router(web_router)


@app.on_event("startup")
def _startup() -> None:
    criar_tabelas()
