from fastapi import FastAPI, Request, status, Depends, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi_pagination import add_pagination
from fastapi_pagination.default import Page, Params
import logging
import sys
import os

logger = logging.getLogger(__name__)

BASEDIR = os.path.abspath(os.path.dirname(__file__))

sys.path.append(BASEDIR)


#system routes
from routers import test
from routers import seed
from routers import webhook
from routers import public
from routers.miscellaneous import globe
from routers.authentication import auth
from routers.user import pro
from routers.user import list
from routers.project import man, tea
from routers.transaction import wall
from routers.transaction import ban
from routers.transaction import trans

# Main app section here
app = FastAPI(title="Geeg Main API Service")

app.include_router(globe.router)
app.include_router(auth.router)
app.include_router(pro.router)
app.include_router(list.router)
app.include_router(man.router)
app.include_router(tea.router)
app.include_router(wall.router)
app.include_router(ban.router)
app.include_router(trans.router)
app.include_router(webhook.router)
app.include_router(public.router)

if os.getenv("ENABLE_DEV_ROUTES", "false").lower() == "true":
    app.include_router(test.router)
    app.include_router(seed.router)


async def catch_exceptions_middleware(request: Request, call_next):
    try:
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, public, max-age=0"
        response.headers["Expires"] = "0"
        response.headers["Pragma"] = "no-cache"
        return response
    except Exception:
        logger.exception("Unhandled exception for %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=jsonable_encoder({"detail": "Internal server error"}),
        )


app.middleware('http')(catch_exceptions_middleware)

_allowed_origins_env = os.getenv("ALLOWED_ORIGINS", "")
if _allowed_origins_env.strip():
    _allow_origins = [o.strip() for o in _allowed_origins_env.split(",") if o.strip()]
    _allow_credentials = True
else:
    _allow_origins = ["*"]
    _allow_credentials = False

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allow_origins,
    allow_credentials=_allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
async def root():
    return {"message": "Hello World! Geeg User"}

_SENSITIVE_FIELDS = {"password", "pin", "token", "token_str", "bvn", "nin"}

def _scrub_body(body):
    if isinstance(body, dict):
        return {k: ("***" if k.lower() in _SENSITIVE_FIELDS else _scrub_body(v)) for k, v in body.items()}
    if isinstance(body, list):
        return [_scrub_body(item) for item in body]
    return body

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=jsonable_encoder({"detail": exc.errors(), "body": _scrub_body(exc.body), "url": request.base_url}),
    )

Params.max_size = 2000
add_pagination(app)