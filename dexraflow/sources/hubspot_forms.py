"""Demo requests from HubSpot forms (the form ids listed in rules.yaml)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from .base import LeadSource


class HubSpotForms(LeadSource):
    name = "hubspot_forms"
    kind = "form"
    status = "official"
    env_vars = ("HUBSPOT_ACCESS_TOKEN", "HUBSPOT_PORTAL_ID")

    def fetch(self, since: datetime, until: datetime, ctx: Any) -> list[dict]:
        if not hasattr(ctx.crm, "form_submissions"):
            return []                                    # another CRM is connected
        out: list[dict] = []
        for form_id in ctx.rules.get("hubspot_form_ids") or []:
            out += ctx.crm.form_submissions(str(form_id), since, until)
        return out

    def parts(self, ctx: Any) -> list[str]:
        if not hasattr(ctx.crm, "form_submissions"):
            return []
        return [str(f) for f in ctx.rules.get("hubspot_form_ids") or []]

    def part_label(self, part: str) -> str:
        return f"HubSpot form {part}"

    def fetch_part(self, part: str, since: datetime, until: datetime, ctx: Any) -> list[dict]:
        return [{**s, "form": self.part_label(part)} for s in ctx.crm.form_submissions(part, since, until)]
