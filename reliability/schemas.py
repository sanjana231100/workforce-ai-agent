"""Strict input schemas for the agent tools."""

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class WebSearchInput(StrictModel):
    query: str = Field(..., min_length=1, max_length=500)


class TenantScopedInput(StrictModel):
    tenant_id: str | None = Field(
        default=None,
        max_length=100,
        description="Optional. Leave unset; data is always limited to the caller's tenant.",
    )


class SqlQueryInput(TenantScopedInput):
    query: str = Field(..., min_length=1, max_length=4000)

    @field_validator("query")
    @classmethod
    def query_must_be_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be empty")
        return value


class SchemaLookupInput(TenantScopedInput):
    dummy: str = Field(default="", max_length=200)


class CalculatorInput(StrictModel):
    expression: str = Field(..., min_length=1, max_length=500)
