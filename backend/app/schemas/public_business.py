from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=12000)]
Email = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=200, pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')]


class PublicBusinessInformation(BaseModel):
    model_config = ConfigDict(extra='forbid')

    legalName: ShortText
    address: ShortText
    customerCareEmail: Email
    customerCarePhone: ShortText
    grievanceOfficerName: ShortText
    grievanceOfficerDesignation: ShortText
    grievanceEmail: Email
    grievancePhone: ShortText
    terms: LongText
    privacy: LongText
    returns: LongText
