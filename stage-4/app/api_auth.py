"""POST /auth/signup and POST /auth/login (stage-1.md §6)."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response

from app.http import ApiError, json_response, read_json_object, unauthenticated, validation
from app.inputs import is_valid_email, string_fields
from app.passwords import hash_password, verify_password
from app.state import Service, User, new_id

MIN_PASSWORD = 8
MAX_DISPLAY_NAME = 100


def _service(request: Request) -> Service:
    return request.app.state.service


async def signup(request: Request) -> Response:
    body = await read_json_object(request)
    fields = string_fields(body, ("email", "password", "display_name"))
    email, password, display_name = fields["email"], fields["password"], fields["display_name"]
    if not is_valid_email(email):
        raise validation("email must be of the form local@domain")
    if len(password) < MIN_PASSWORD:
        raise validation(f"password must be at least {MIN_PASSWORD} characters")
    if not display_name.strip() or len(display_name) > MAX_DISPLAY_NAME:
        raise validation(f"display_name must be 1 to {MAX_DISPLAY_NAME} characters")
    service = _service(request)
    if service.state.user_by_email(email) is not None:
        raise ApiError(409, "email_taken", "email already registered")
    password_hash = await hash_password(password)
    state = service.state  # the state current after hashing; checked again since another signup may have won
    if state.user_by_email(email) is not None:
        raise ApiError(409, "email_taken", "email already registered")
    user = User(id=new_id("u"), email=email, password_hash=password_hash, display_name=display_name)
    state.add_user(user)
    token = state.issue_token(user.id)
    state.save(users=[user], tokens=[token])
    return json_response({"user_id": user.id, "display_name": user.display_name, "token": token}, 201)


async def login(request: Request) -> Response:
    body = await read_json_object(request)
    fields = string_fields(body, ("email", "password"))
    service = _service(request)
    while True:
        state = service.state
        user = state.user_by_email(fields["email"])
        if user is None:
            raise unauthenticated("wrong email or password")
        if not await verify_password(fields["password"], user.password_hash):
            raise unauthenticated("wrong email or password")
        if service.state is state:
            token = state.issue_token(user.id)
            state.save(tokens=[token])
            return json_response({"user_id": user.id, "display_name": user.display_name, "token": token})
        # The state was replaced while the password was checked: log in against the new one.
