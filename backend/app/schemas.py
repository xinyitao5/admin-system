from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)

Role = Literal["admin", "user"]
Status = Literal["active", "disabled"]
Username = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=3, max_length=48, pattern=r"^[a-zA-Z0-9_.-]+$"
    ),
]
Password = Annotated[str, Field(min_length=12, max_length=128)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Payload):
    username: Annotated[str, Field(min_length=1, max_length=48)]
    password: Annotated[str, Field(min_length=1, max_length=128)]
    remember: bool = False


class NewPassword(Payload):
    password: Password


class ChangePassword(NewPassword):
    current_password: Annotated[str, Field(min_length=1, max_length=128)]


class Activate(NewPassword):
    token: Annotated[str, Field(min_length=40, max_length=80)]


class UserFields(Payload):
    nickname: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ]
    email: EmailStr | None = None
    role: Role
    status: Status


class CreateUser(UserFields, NewPassword):
    username: Username

    @field_validator("username")
    @classmethod
    def normalize(cls, value):
        return value.lower()
