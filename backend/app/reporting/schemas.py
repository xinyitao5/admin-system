import re
from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

Money = Annotated[
    Decimal,
    Field(
        ge=0,
        le=Decimal("9999999999.99"),
        max_digits=12,
        decimal_places=2,
        allow_inf_nan=False,
    ),
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OperatorInput(Input):
    enabled: bool = True
    start_date: date
    version: int = Field(ge=0)


class PolicyInput(Input):
    project_id: int | None = Field(default=None, gt=0)
    operator_id: int | None = Field(default=None, gt=0)
    effective_date: date
    breakeven_roi: Decimal = Field(
        ge=1, le=1000, max_digits=10, decimal_places=6, allow_inf_nan=False
    )
    note: str = Field(default="", max_length=500)


class ReportingSettingsInput(Input):
    usd_to_cny: Decimal = Field(
        gt=0, le=1000, max_digits=10, decimal_places=6, allow_inf_nan=False
    )
    version: int = Field(ge=0)


class ReportInput(Input):
    version: int = Field(ge=0)
    revenue_usd: Money
    ad_spend_usd: Money
    orders: int = Field(ge=0, le=100000000)
    checkout_count: int | None = Field(default=None, ge=0, le=100000000)
    note: str = Field(default="", max_length=500)


class ProjectInput(Input):
    code: str = Field(
        min_length=1, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$"
    )
    name: str = Field(min_length=1, max_length=100)
    enabled: bool = True
    start_date: date
    version: int = Field(ge=0)
    member_ids: list[int] = Field(default_factory=list, max_length=500)

    @field_validator("name")
    @classmethod
    def name_required(cls, value):
        if not value.strip():
            raise ValueError("项目名称不能为空")
        return value.strip()

    @field_validator("member_ids")
    @classmethod
    def distinct_members(cls, value):
        if len(set(value)) != len(value) or any(v <= 0 for v in value):
            raise ValueError("运营列表不能重复")
        return value


class ActionInput(Input):
    version: int = Field(ge=0)
    reason: str = Field(default="", max_length=500)


class SkipInput(ActionInput):
    @field_validator("reason")
    @classmethod
    def reason_required(cls, value):
        if not value.strip():
            raise ValueError("请填写无需填报原因")
        return value.strip()


def month_bounds(value):
    if not re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])", value):
        raise ValueError("月份格式为 YYYY-MM，范围为2000—2099年")
    from calendar import monthrange

    year, month = map(int, value.split("-"))
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])
