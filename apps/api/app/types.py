from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, Field

_CENT = Decimal("0.01")

# Non-negative amount with at most 2 decimals, always stored and returned with exactly 2.
Money = Annotated[
    Decimal,
    Field(ge=0, max_digits=12, decimal_places=2),
    AfterValidator(lambda value: value.quantize(_CENT)),
]
