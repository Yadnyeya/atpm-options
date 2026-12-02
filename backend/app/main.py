from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.options.router import router

app = FastAPI(title="Options Lab")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5180"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router, prefix="/api/v1/options")
