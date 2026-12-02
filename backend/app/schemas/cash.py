from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints


class CashAmount(BaseModel):
    amountPaise: int = Field(strict=True, gt=0, le=100_000_000_000_000)


class CashRemittanceRequest(CashAmount):
    reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=128)]
