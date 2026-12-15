"""Deterministic assistant. No AI: every answer comes from the tenant's own records or fixed templates.

Rules (spec section 8): never invent prices, stock, delivery promises or payment details; offer a human
whenever unsure; only describe services the tenant has been granted.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    DeliveryZone,
    FaqEntry,
    PaymentMethod,
    Product,
    ProductVariant,
    StoreLocation,
    Tenant,
)

MAX_PRODUCTS = 8
FALLBACKS_BEFORE_HANDOVER = 2

TEXT = {
    "en": {
        "menu_head": "Hello! Welcome to {shop}. Reply with a number:",
        "menu_tail": "Or just type your question.",
        "opt_products": "Products and prices",
        "opt_delivery": "Delivery and pickup",
        "opt_payment": "How to pay",
        "opt_human": "Talk to a person",
        "products_head": "Here is what we have:",
        "products_none": "Our product list is not available right now. Reply with the number for 'Talk to a person'.",
        "products_tail": "To order or ask about sizes, choose 'Talk to a person' and our team will help.",
        "in_stock": "in stock",
        "out_of_stock": "currently out of stock",
        "sizes": "sizes",
        "from": "from",
        "delivery_head": "Delivery and pickup:",
        "delivery_none": "Please choose 'Talk to a person' for delivery and pickup details.",
        "delivery_zones": "Delivery areas:",
        "pickup": "Pickup:",
        "hours": "Opening hours:",
        "payment_head": "You can pay by:",
        "payment_none": "Please choose 'Talk to a person' for payment details.",
        "human": "Thank you. A member of our team will reply as soon as they can.",
        "human_hours": "Our hours: {hours}",
        "fallback": "Sorry, I did not understand that. Reply MENU to see the options.",
        "fallback_handover": "I could not find an answer, so I have asked our team to help you.",
        "opt_out": "You have been unsubscribed and will not get further messages. Reply START to receive them again.",
        "opt_in": "Welcome back! Reply MENU to see the options.",
        "cod": "Pay cash on delivery",
        "pickup_pay": "Pay when you collect",
    },
    "sw": {
        "menu_head": "Karibu {shop}! Jibu kwa nambari:",
        "menu_tail": "Au andika swali lako.",
        "opt_products": "Bidhaa na bei",
        "opt_delivery": "Uwasilishaji na kuchukua",
        "opt_payment": "Njia za malipo",
        "opt_human": "Ongea na mtu",
        "products_head": "Hizi ndizo bidhaa tulizo nazo:",
        "products_none": "Orodha ya bidhaa haipatikani kwa sasa. Jibu nambari ya 'Ongea na mtu'.",
        "products_tail": "Ili kuagiza au kuuliza kuhusu saizi, chagua 'Ongea na mtu' na timu yetu itakusaidia.",
        "in_stock": "ipo",
        "out_of_stock": "imeisha kwa sasa",
        "sizes": "saizi",
        "from": "kuanzia",
        "delivery_head": "Uwasilishaji na kuchukua:",
        "delivery_none": "Tafadhali chagua 'Ongea na mtu' kwa maelezo ya uwasilishaji na kuchukua.",
        "delivery_zones": "Maeneo ya uwasilishaji:",
        "pickup": "Kuchukua dukani:",
        "hours": "Saa za kazi:",
        "payment_head": "Unaweza kulipa kwa:",
        "payment_none": "Tafadhali chagua 'Ongea na mtu' kwa maelezo ya malipo.",
        "human": "Asante. Mmoja wa timu yetu atakujibu hivi karibuni.",
        "human_hours": "Saa zetu: {hours}",
        "fallback": "Samahani, sijaelewa. Jibu MENU kuona chaguo.",
        "fallback_handover": "Sikupata jibu, kwa hivyo nimeomba timu yetu ikusaidie.",
        "opt_out": "Umeondolewa kwenye orodha na hutapokea ujumbe zaidi. Jibu ANZA kupokea tena.",
        "opt_in": "Karibu tena! Jibu MENU kuona chaguo.",
        "cod": "Lipa pesa taslimu unapopokea",
        "pickup_pay": "Lipa unapochukua",
    },
}

SW_MARKERS = {
    "habari",
    "mambo",
    "sasa",
    "bei",
    "ngapi",
    "tafadhali",
    "asante",
    "karibu",
    "nataka",
    "unauza",
    "uwasilishaji",
    "malipo",
    "jambo",
    "hujambo",
    "niaje",
    "bidhaa",
    "lipa",
    "mtu",
    "msaada",
    "naomba",
    "ninaomba",
    "kuchukua",
    "usafirishaji",
    "ipo",
    "zipo",
    "saizi",
    "rangi",
    "acha",
    "anza",
    "ndio",
    "hapana",
    "pesa",
    "duka",
}
GREETINGS = {
    "hi",
    "hello",
    "hey",
    "menu",
    "help",
    "habari",
    "jambo",
    "hujambo",
    "mambo",
    "sasa",
    "niaje",
    "oya",
    "good morning",
    "good afternoon",
    "good evening",
    "start over",
}
OPT_OUT = {"stop", "unsubscribe", "acha", "jiondoe", "stop all"}
OPT_IN = {"start", "unstop", "anza", "jiunge", "subscribe"}
KEYWORDS = {
    "products": {
        "price",
        "prices",
        "product",
        "products",
        "catalogue",
        "catalog",
        "stock",
        "bei",
        "bidhaa",
        "unauza",
        "mnauza",
        "what do you sell",
    },
    "delivery": {
        "delivery",
        "deliver",
        "pickup",
        "pick up",
        "collect",
        "uwasilishaji",
        "usafirishaji",
        "kuchukua",
        "mnaleta",
        "unaleta",
    },
    "payment": {"pay", "payment", "mpesa", "m-pesa", "till", "paybill", "lipa", "malipo", "how to pay"},
    "human": {
        "human",
        "agent",
        "person",
        "staff",
        "owner",
        "someone",
        "mtu",
        "msaidizi",
        "mhudumu",
        "speak to",
        "talk to",
    },
}
STOPWORDS = {
    "the",
    "a",
    "an",
    "is",
    "are",
    "do",
    "you",
    "your",
    "i",
    "we",
    "to",
    "of",
    "for",
    "in",
    "on",
    "and",
    "or",
    "what",
    "how",
    "can",
    "my",
    "me",
    "it",
    "ni",
    "na",
    "ya",
    "wa",
    "kwa",
    "je",
    "hii",
    "hizi",
}


@dataclass
class BotResult:
    reply: str | None
    context: dict = field(default_factory=dict)
    handover: bool = False
    opt_out: bool | None = None  # True = opted out, False = opted back in
    language: str = "en"


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s\-+]", " ", text.lower())).strip()


def _tokens(text: str) -> set[str]:
    return {t for t in normalise(text).split() if t not in STOPWORDS and len(t) > 1}


def detect_language(text: str, current: str | None, default: str) -> str:
    words = set(normalise(text).split())
    if words & SW_MARKERS:
        return "sw"
    return current or default


def _money(currency: str, amount: Decimal) -> str:
    whole = amount == amount.to_integral_value()
    return f"{currency} {amount:,.0f}" if whole else f"{currency} {amount:,.2f}"


def build_menu(tenant: Tenant, services: set[str], lang: str) -> tuple[str, list[str]]:
    t = TEXT[lang]
    options: list[str] = []
    if "catalogue" in services:
        options.append("products")
    if "orders" in services:
        options += ["delivery", "payment"]
    options.append("human")
    lines = [t["menu_head"].format(shop=tenant.name)]
    lines += [f"{i}. {t['opt_' + key]}" for i, key in enumerate(options, 1)]
    lines.append(t["menu_tail"])
    return "\n".join(lines), options


def _products(db: Session, tenant: Tenant, lang: str) -> str:
    t = TEXT[lang]
    products = list(
        db.scalars(
            select(Product)
            .where(Product.tenant_id == tenant.id, Product.active.is_(True))
            .order_by(Product.name)
            .limit(MAX_PRODUCTS)
        )
    )
    lines: list[str] = []
    for product in products:
        variants = list(
            db.scalars(
                select(ProductVariant).where(
                    ProductVariant.tenant_id == tenant.id,
                    ProductVariant.product_id == product.id,
                    ProductVariant.active.is_(True),
                )
            )
        )
        if not variants:
            continue
        low = min(v.price for v in variants)
        available = [v for v in variants if v.stock_qty - v.reserved_qty > 0]
        if available:
            sizes = sorted({v.size for v in available if v.size})
            extra = f", {t['sizes']} {', '.join(sizes)}" if sizes else ""
            status = f"{t['in_stock']}{extra}"
        else:
            status = t["out_of_stock"]
        lines.append(f"• {product.name}: {t['from']} {_money(tenant.currency, low)} ({status})")
    if not lines:
        return t["products_none"]
    return "\n".join([t["products_head"], *lines, "", t["products_tail"]])


def _delivery(db: Session, tenant: Tenant, lang: str) -> str:
    t = TEXT[lang]
    zones = list(
        db.scalars(
            select(DeliveryZone)
            .where(DeliveryZone.tenant_id == tenant.id, DeliveryZone.active.is_(True))
            .order_by(DeliveryZone.name)
        )
    )
    spots = list(
        db.scalars(
            select(StoreLocation)
            .where(StoreLocation.tenant_id == tenant.id, StoreLocation.pickup_enabled.is_(True))
            .order_by(StoreLocation.name)
        )
    )
    if not zones and not spots:
        return t["delivery_none"]
    lines = [t["delivery_head"]]
    if zones:
        lines.append(t["delivery_zones"])
        lines += [f"• {z.name}: {_money(tenant.currency, z.fee)}" for z in zones]
    if spots:
        lines.append(t["pickup"])
        lines += [f"• {s.name}, {s.address}" + (f" ({s.hours})" if s.hours else "") for s in spots]
    if tenant.business_hours:
        lines.append(f"{t['hours']} {tenant.business_hours}")
    return "\n".join(lines)


def _method_text(pm: PaymentMethod, lang: str) -> str:
    own = pm.instructions_sw if lang == "sw" else pm.instructions_en
    text = own or pm.instructions_en or pm.instructions_sw
    if text:
        return text
    d, t = pm.details or {}, TEXT[lang]
    kinds = {
        "mpesa_paybill": lambda: f"Paybill {d.get('paybill_number')}, {d.get('account_format')}",
        "mpesa_till": lambda: f"Till {d.get('till_number')}",
        "mpesa_send_money": lambda: f"M-PESA {d.get('phone')} ({d.get('registered_name')})",
        "bank_transfer": lambda: f"{d.get('bank')}, {d.get('account_name')}, {d.get('account_number')}",
        "cash_on_delivery": lambda: t["cod"],
        "pay_on_pickup": lambda: t["pickup_pay"],
    }
    return kinds[pm.type]() if pm.type in kinds else pm.label


def _payment(db: Session, tenant: Tenant, lang: str) -> str:
    t = TEXT[lang]
    methods = list(
        db.scalars(
            select(PaymentMethod)
            .where(PaymentMethod.tenant_id == tenant.id, PaymentMethod.enabled.is_(True))
            .order_by(PaymentMethod.sort_order, PaymentMethod.label)
        )
    )
    if not methods:
        return t["payment_none"]
    return "\n".join([t["payment_head"], *[f"• {m.label}: {_method_text(m, lang)}" for m in methods]])


def _human(tenant: Tenant, lang: str) -> str:
    t = TEXT[lang]
    text = t["human"]
    if tenant.business_hours:
        text += "\n" + t["human_hours"].format(hours=tenant.business_hours)
    return text


def match_faq(faqs: list[FaqEntry], text: str) -> FaqEntry | None:
    """Pick the FAQ whose question shares most meaningful words with the message (needs >= 50% overlap)."""
    wanted = _tokens(text)
    best, best_score = None, 0.0
    for faq in faqs:
        q = _tokens(faq.question)
        if not q or not wanted:
            continue
        shared = len(q & wanted)
        score = shared / len(q)
        if (
            shared >= 1
            and score >= 0.5
            and (
                score > best_score or (score == best_score and best and len(q) > len(_tokens(best.question)))
            )
        ):
            best, best_score = faq, score
    return best


def _intent(text: str, menu: list[str]) -> tuple[str | None, str]:
    """Return (intent, source). source is 'exact' (menu number, greeting, STOP/START) or 'keyword'."""
    n = normalise(text)
    if n in OPT_OUT:
        return "opt_out", "exact"
    if n in OPT_IN:
        return "opt_in", "exact"
    if n.isdigit() and menu and 1 <= int(n) <= len(menu):
        return menu[int(n) - 1], "exact"
    if n in GREETINGS:
        return "menu", "exact"
    padded = f" {n} "
    for key, words in KEYWORDS.items():
        if any(f" {w} " in padded for w in words):
            return key, "keyword"
    return None, "none"


def compose(
    db: Session,
    tenant: Tenant,
    services: set[str],
    text: str,
    *,
    language: str | None,
    context: dict,
    opted_out: bool,
) -> BotResult:
    lang = detect_language(text, language, tenant.default_language)
    ctx = dict(context or {})
    menu = ctx.get("menu") or []
    intent, source = _intent(text, menu)

    if intent == "opt_in":
        return BotResult(TEXT[lang]["opt_in"], {**ctx, "fallbacks": 0}, opt_out=False, language=lang)
    if opted_out:
        return BotResult(None, ctx, language=lang)  # opted out: stay silent until they send START
    if intent == "opt_out":
        return BotResult(TEXT[lang]["opt_out"], ctx, opt_out=True, language=lang)

    # The shop's own written FAQ beats a generic keyword guess ("do you accept returns" is not "products").
    faq = None
    if "whatsapp_ai" in services and source != "exact":
        faqs = list(
            db.scalars(
                select(FaqEntry).where(
                    FaqEntry.tenant_id == tenant.id, FaqEntry.active.is_(True), FaqEntry.language == lang
                )
            )
        )
        faq = match_faq(faqs, text)
        if faq is not None:
            return BotResult(faq.answer, {**ctx, "fallbacks": 0}, language=lang)

    # Intents for services the tenant does not have are treated as unknown, never answered.
    allowed = {"products": "catalogue", "delivery": "orders", "payment": "orders"}
    if intent in allowed and allowed[intent] not in services:
        intent = None

    if intent == "menu":
        body, options = build_menu(tenant, services, lang)
        return BotResult(body, {"menu": options, "fallbacks": 0}, language=lang)
    if intent == "products":
        return BotResult(_products(db, tenant, lang), {**ctx, "fallbacks": 0}, language=lang)
    if intent == "delivery":
        return BotResult(_delivery(db, tenant, lang), {**ctx, "fallbacks": 0}, language=lang)
    if intent == "payment":
        return BotResult(_payment(db, tenant, lang), {**ctx, "fallbacks": 0}, language=lang)
    if intent == "human":
        return BotResult(_human(tenant, lang), {**ctx, "fallbacks": 0}, handover=True, language=lang)

    fallbacks = int(ctx.get("fallbacks", 0)) + 1
    if fallbacks >= FALLBACKS_BEFORE_HANDOVER:
        return BotResult(
            f"{TEXT[lang]['fallback_handover']}\n{_human(tenant, lang)}",
            {**ctx, "fallbacks": 0},
            handover=True,
            language=lang,
        )
    return BotResult(TEXT[lang]["fallback"], {**ctx, "fallbacks": fallbacks}, language=lang)
