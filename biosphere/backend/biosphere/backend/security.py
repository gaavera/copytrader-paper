"""Sesiones y roles. La cookie es HttpOnly y SameSite=Strict: ni la lee un script ni la
envía otro sitio, y todas las escrituras exigen JSON."""

import time
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import jwt
from biosphere.backend.config import Settings
from biosphere.database.passwords import hash_password, verify_password
from biosphere.database.schema import User
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

COOKIE = "biosphere_session"
SESSION_HOURS = 12
Role = Literal["viewer", "operator", "admin"]
RANK: dict[str, int] = {"viewer": 0, "operator": 1, "admin": 2}
_DUMMY = hash_password("comparación de tiempo constante")


class Identity(BaseModel):
    username: str
    role: Role


class LoginGuard:
    """Máximo de 5 fallos por usuario y minuto. En memoria: basta con un proceso de API."""

    def __init__(self) -> None:
        self._failures: defaultdict[str, deque[float]] = defaultdict(deque)

    def check(self, username: str) -> None:
        recent = self._failures[username]
        while recent and recent[0] < time.monotonic() - 60:
            recent.popleft()
        if len(recent) >= 5:
            raise HTTPException(429, "Demasiados intentos: espera un minuto")

    def failed(self, username: str) -> None:
        self._failures[username].append(time.monotonic())


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def authenticate(session: Session, guard: LoginGuard, username: str, password: str) -> User:
    guard.check(username)
    user = session.get(User, username)
    valid = verify_password(password, user.password_hash if user else _DUMMY)
    if user is None or not valid:
        guard.failed(username)
        raise HTTPException(401, "Usuario o contraseña incorrectos")
    return user


def issue_token(user: User, settings: Settings) -> str:
    claims = {"sub": user.username, "exp": datetime.now(UTC) + timedelta(hours=SESSION_HOURS)}
    return jwt.encode(claims, settings.secret_key.get_secret_value(), algorithm="HS256")


def current_user(request: Request, session: SessionDep) -> Identity:
    settings: Settings = request.app.state.settings
    try:
        claims = jwt.decode(
            request.cookies.get(COOKIE, ""), settings.secret_key.get_secret_value(), algorithms=["HS256"]
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Inicia sesión") from None
    user = session.get(User, claims["sub"])  # el rol se lee siempre de la base de datos
    if user is None:
        raise HTTPException(401, "Inicia sesión")
    return Identity.model_validate({"username": user.username, "role": user.role})


UserDep = Annotated[Identity, Depends(current_user)]


def _at_least(role: Role) -> Callable[[Identity], Identity]:
    def check(user: UserDep) -> Identity:
        if RANK[user.role] < RANK[role]:
            raise HTTPException(403, "Tu rol no permite esta acción")
        return user

    return check


OperatorDep = Annotated[Identity, Depends(_at_least("operator"))]
AdminDep = Annotated[Identity, Depends(_at_least("admin"))]
