import re

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

_PHONE_RE = re.compile(r"^\+?[0-9][0-9 ()\-]{6,24}$")


class EnquiryIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    business_name: str = Field(min_length=1, max_length=200)
    contact_person: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str = Field(min_length=7, max_length=25)
    business_type: str = Field(min_length=1, max_length=200)
    needs: str = Field(min_length=5, max_length=3000)
    # Honeypot: real visitors never see or fill this field.
    website: str = Field(default="", max_length=200)

    @field_validator("phone")
    @classmethod
    def phone_looks_valid(cls, value: str) -> str:
        if not _PHONE_RE.match(value):
            raise ValueError("Enter a valid phone number, e.g. +254700000000")
        digits = re.sub(r"\D", "", value)
        if not 7 <= len(digits) <= 15:
            raise ValueError("Enter a valid phone number, e.g. +254700000000")
        return ("+" if value.startswith("+") else "") + digits


class EnquiryReceived(BaseModel):
    status: str = "received"
    reference: str | None = None
