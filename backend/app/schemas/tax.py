from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


class SellerTaxProfile(BaseModel):
    """Registration details entered by an administrator; no tax document is issued here."""
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

    legalName: Annotated[str, StringConstraints(min_length=1, max_length=150)]
    gstin: str = Field(pattern=r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]$')
    address: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    stateName: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    stateCode: str = Field(pattern=r'^[0-9]{2}$')
    pincode: str = Field(pattern=r'^[1-9][0-9]{5}$')
    eInvoiceStatus: Literal['unknown', 'required', 'not_required'] = 'unknown'

    @field_validator('gstin', mode='before')
    @classmethod
    def normalize_gstin(cls, value):
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode='after')
    def match_gstin_state(self):
        if self.gstin[:2] != self.stateCode:
            raise ValueError('GSTIN state code must match the registered state code')
        return self


class ProductTaxProfile(BaseModel):
    """Tax classification supplied by an administrator, not automatically applied to checkout."""
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    hsn: str = Field(pattern=r'^(?:[0-9]{4}|[0-9]{6}|[0-9]{8})$')
    unitCode: str = Field(pattern=r'^[A-Z0-9]{2,10}$')
    taxRateBps: int = Field(strict=True, ge=0, le=10000)

    @field_validator('unitCode', mode='before')
    @classmethod
    def normalize_unit(cls, value):
        return value.strip().upper() if isinstance(value, str) else value


class BuyerBillingProfileInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    legalName: Annotated[str, StringConstraints(min_length=1, max_length=150)]
    gstin: str | None = Field(default=None, pattern=r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]$')
    address: Annotated[str, StringConstraints(min_length=1, max_length=255)]
    stateName: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    stateCode: str = Field(pattern=r'^[0-9]{2}$')
    pincode: str = Field(pattern=r'^[1-9][0-9]{5}$')

    @field_validator('gstin', mode='before')
    @classmethod
    def normalize_gstin(cls, value):
        return (value.strip().upper() or None) if isinstance(value, str) else value

    @model_validator(mode='after')
    def match_gstin_state(self):
        if self.gstin and self.gstin[:2] != self.stateCode:
            raise ValueError('GSTIN state code must match the billing state code')
        return self


class TaxPreviewItem(BaseModel):
    model_config = ConfigDict(extra='forbid')
    productId: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    quantity: int = Field(strict=True, ge=1, le=10000)


class TaxPreviewRequest(BaseModel):
    """Explicit simulation inputs; this request never places an order."""
    model_config = ConfigDict(extra='forbid')
    items: list[TaxPreviewItem] = Field(min_length=1, max_length=100)
    placeOfSupplyStateCode: str = Field(pattern=r'^[0-9]{2}$')
    taxTreatment: Literal['cgst_sgst', 'cgst_utgst', 'igst']
    freightTaxablePaise: int = Field(strict=True, ge=0, le=100_000_000_000, default=0)
    freightTaxRateBps: int | None = Field(strict=True, ge=0, le=10000, default=None)

    @model_validator(mode='after')
    def validate_freight(self):
        if self.freightTaxablePaise and self.freightTaxRateBps is None:
            raise ValueError('Specify the assumed freight tax rate for the preview')
        return self
