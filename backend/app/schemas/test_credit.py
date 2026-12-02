from pydantic import BaseModel, ConfigDict, Field, model_validator


class TestCreditLine(BaseModel):
    model_config = ConfigDict(extra='forbid')
    productId: str = Field(min_length=1, max_length=50)
    quantity: int = Field(strict=True, ge=1, le=10000)


class TestCreditAllocationRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    refundId: str = Field(min_length=1, max_length=36)
    items: list[TestCreditLine] = Field(default_factory=list, max_length=100)
    freightTaxablePaise: int = Field(strict=True, ge=0, le=100_000_000_000, default=0)

    @model_validator(mode='after')
    def nonempty_unique(self):
        ids = [item.productId for item in self.items]
        if len(set(ids)) != len(ids):
            raise ValueError('Each material may be allocated once')
        if not ids and not self.freightTaxablePaise:
            raise ValueError('Select a material or freight amount')
        return self
