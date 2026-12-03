"""Answers about the clinic: from the knowledge file, and opening hours from the database."""

from datetime import date, timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from receptionist.db.models import Closure
from receptionist.domain.dates import say_date, weekday_name
from receptionist.knowledge import Knowledge, Lang
from receptionist.services.booking import load_calendar

Topic = Literal["hours", "address", "services", "prices", "insurance", "policies", "emergency"]
CLOSURES_AHEAD = timedelta(days=60)


async def clinic_info(
    session: AsyncSession, knowledge: Knowledge, topic: Topic, lang: Lang, today: date
) -> dict[str, Any]:
    """Facts for one topic, in the caller's language. The agent may only use these."""
    if topic == "hours":
        return await _hours(session, lang, today)
    if topic == "address":
        a = knowledge.clinic.address
        return {
            "clinic": knowledge.clinic.name,
            "address": f"{a.street}, {a.postal_code} {a.city}, {a.country.get(lang)}",
            "accessibility_parking": knowledge.policies.accessibility_parking.get(lang),
        }
    if topic == "services":
        return {"services": knowledge.services.get(lang)}
    if topic == "prices":
        return {
            "prices": [
                {
                    "treatment": p.label.get(lang),
                    "eur": p.eur,
                    **({"note": p.note.get(lang)} if p.note else {}),
                }
                for p in knowledge.prices
            ]
        }
    if topic == "insurance":
        i = knowledge.insurance
        return {
            "belgium": i.belgium.get(lang),
            "netherlands": i.netherlands.get(lang),
            "third_party_payment": i.third_party_payment.get(lang),
        }
    if topic == "policies":
        p = knowledge.policies
        return {
            "cancellation": p.cancellation.text.get(lang),
            "new_patients": p.new_patients.get(lang),
            "children": p.children.get(lang),
            "payment": p.payment.get(lang),
        }
    e = knowledge.emergency
    return {
        "life_threatening": e.life_threatening.text.get(lang),
        "during_opening_hours": e.during_hours.get(lang),
        "outside_opening_hours": e.out_of_hours.text.get(lang),
    }


async def _hours(session: AsyncSession, lang: Lang, today: date) -> dict[str, Any]:
    calendar = await load_calendar(session)
    closed = "closed" if lang == "en" else "gesloten"
    week = {
        weekday_name(day, lang): ", ".join(
            f"{opens:%H:%M}-{closes:%H:%M}" for opens, closes in sorted(calendar.hours.get(day, []))
        )
        or closed
        for day in range(7)
    }
    closures = await session.scalars(
        select(Closure)
        .where(Closure.end_date >= today, Closure.start_date <= today + CLOSURES_AHEAD)
        .order_by(Closure.start_date)
    )
    return {
        "opening_hours": week,
        "closed_on": [
            say_date(c.start_date, lang)
            if c.start_date == c.end_date
            else f"{say_date(c.start_date, lang)} - {say_date(c.end_date, lang)}"
            for c in closures
        ],
    }
