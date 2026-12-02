from decimal import Decimal


def paise(amount) -> int:
    return int(round(Decimal(str(amount)) * 100))
