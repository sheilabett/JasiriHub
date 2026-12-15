"""Subscription plans offered at self-serve signup. Prices and payment instructions come from settings."""

from dataclasses import dataclass

from app.config import settings


@dataclass(frozen=True)
class Plan:
    key: str
    label: str
    description: str
    services: tuple[str, ...]

    @property
    def price(self) -> str:
        return {"standard": settings.plan_standard_price, "premium": settings.plan_premium_price}[self.key]


PLANS: dict[str, Plan] = {
    "standard": Plan(
        "standard",
        "Standard",
        "Your product catalogue and stock, plus WhatsApp enquiries answered from your own records.",
        ("catalogue", "whatsapp_ai"),
    ),
    "premium": Plan(
        "premium",
        "Premium",
        "Everything in Standard, plus orders: payment methods, delivery and pickup, and order handling.",
        ("catalogue", "whatsapp_ai", "orders"),
    ),
}
BILLING_MODES = ("trial", "paid")
