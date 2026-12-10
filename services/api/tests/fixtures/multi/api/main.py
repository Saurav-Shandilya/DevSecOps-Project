import os

from fastapi import FastAPI

app = FastAPI()
required = os.getenv("DATABASE_URL")
optional = os.environ.get("CACHE_URL")
