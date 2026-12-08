import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

MAX_ALIASES = 10


class MemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    aliases: list[str] = Field(default_factory=list)
    notify_enabled: bool = True

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be blank.")
        return value

    @field_validator("aliases")
    @classmethod
    def _clean_aliases(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for alias in values:
            alias = alias.strip()
            if alias and alias.lower() not in seen:
                seen.add(alias.lower())
                cleaned.append(alias[:100])
        if len(cleaned) > MAX_ALIASES:
            raise ValueError(f"At most {MAX_ALIASES} aliases are allowed.")
        return cleaned


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: str
    aliases: list[str]
    notify_enabled: bool
    created_at: datetime