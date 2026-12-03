# 4. Opening hours in the database, other clinic facts in a YAML file

- Status: accepted
- Date: 2026-12-03

## Context

The agent may only state clinic facts from a known source: in the spike, the LLM invented an
"emergency line". Opening hours are both a fact to tell callers and an input to booking.

## Decision

- **Opening hours and closures live only in the database.** Booking uses them, and
  `get_clinic_info("hours")` reads them from there.
- **All other facts live in `knowledge/clinic.yaml`**: address, services, prices, insurance,
  policies, emergency procedure. Every text is in English and Dutch.
- The YAML is checked with Pydantic when it is loaded. Unknown keys and missing translations stop
  the app from starting.

## Why

One source per fact: hours in two places would drift apart, and booking must use the same hours the
agent tells callers. Hours will also be edited by staff later (holidays), which needs a database.
The other facts change rarely and are easiest to review as a text file in git.

## Consequences

- The agent can only answer topics the YAML (or the hours table) covers; anything else gets "a
  colleague will confirm that".
- Real facts such as the out-of-hours number must be checked by a person; the file says when and
  where they were checked.
