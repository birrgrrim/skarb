from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from skarb import auth
from skarb.api.deps import ERROR_RESPONSES, SESSION_COOKIE, ErrorMessage, SessionDep

router = APIRouter(prefix="/auth", tags=["auth"], responses=ERROR_RESPONSES)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(max_length=1000)


@router.post(
    "/login",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={429: {"model": ErrorMessage, "description": "Too many failed attempts"}},
)
def login(request: Request, response: Response, session: SessionDep, body: Login) -> None:
    limiter: auth.LoginLimiter = request.app.state.login_limiter
    user_id: int = request.app.state.owner_id
    client = request.client.host if request.client else ""
    if wait := limiter.begin(client):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Too many attempts. Try again in {wait // 60 + 1} min",
            headers={"Retry-After": str(wait)},
        )
    if not auth.check_password(session, user_id, body.password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong password")
    limiter.succeed(client)
    response.set_cookie(
        SESSION_COOKIE,
        auth.start_session(session, user_id),
        max_age=int(auth.SESSION_LIFETIME.total_seconds()),
        httponly=True,
        samesite="strict",
        # Behind Caddy the scheme comes from X-Forwarded-Proto. Development uses plain HTTP.
        secure=request.url.scheme == "https",
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    session: SessionDep,
    token: Annotated[str | None, Cookie(alias=SESSION_COOKIE, include_in_schema=False)] = None,
) -> None:
    if token is not None:
        auth.end_session(session, token)
    response.delete_cookie(SESSION_COOKIE)
