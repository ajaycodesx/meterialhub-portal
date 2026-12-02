from datetime import datetime, timezone


def utc_value(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def bid_validity(valid_until: datetime | None, now: datetime | None = None) -> str:
    if valid_until is None:
        return 'unspecified'
    return 'expired' if utc_value(valid_until) <= (now or datetime.now(timezone.utc)) else 'valid'
