"""Services (modules) a tenant can be granted. A tenant sees and can call only the services enabled for it.

Granting is a platform-administrator action (CLI); tenant users cannot change their own entitlements.
`core` is always available and is not listed here: sign-in, business profile, own users, audit log.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Service:
    key: str
    label: str
    description: str
    available: bool  # False = planned; can be recorded but exposes no features yet


SERVICES: dict[str, Service] = {
    s.key: s
    for s in [
        Service(
            "catalogue", "Catalogue and inventory", "Products, size/colour variants, stock and price.", True
        ),
        Service("whatsapp_ai", "WhatsApp AI assistant", "Customer FAQs and the WhatsApp channel.", True),
        Service(
            "orders",
            "Orders and fulfilment",
            "Payment methods, delivery zones, pickup locations, orders.",
            True,
        ),
        Service("sales_payments", "Sales and payment automation", "Payment matching and reporting.", False),
        Service(
            "workflow_automation", "Business workflow automation", "Connected business applications.", False
        ),
        Service("test_automation", "AI and software test automation", "Automated quality workflows.", False),
    ]
}
PILOT_SERVICES = ("catalogue", "whatsapp_ai", "orders")
