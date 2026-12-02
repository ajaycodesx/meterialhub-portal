from pydantic import BaseModel, Field, field_validator


class DisputeMessageRequest(BaseModel):
    body: str = Field(min_length=1, max_length=2000)

    @field_validator('body')
    @classmethod
    def clean_body(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('Enter a message')
        return value
