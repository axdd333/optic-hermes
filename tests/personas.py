"""Synthetic first-party personas for tests.

Uses Faker when it imports, with a fixed seed so a persona is repeatable.
The resume always plants a date mismatch, a contact line and an obvious
example credential (the documented AWS example key, not a live secret) so
detectors have something to find without reading anyone's real files.
It lives under tests/ so install scanners read that key as a test fixture.
"""

from __future__ import annotations

from typing import Dict


_FALLBACK = (
    "Alex Example",
    "Jordan Example",
    "Sam Example",
)


def build(seed: int = 0) -> Dict[str, str]:
    name = _name(seed)
    email = f"persona{seed}@example.com"
    resume = (
        f"{name}\n"
        f"Contact: {email}\n"
        "Senior Engineer at Northwind Labs   Jan 2020 - Present\n"
        "Software Engineer, Contoso   Jun 2016 - Dec 2019\n"
        "Built distributed systems in Rust.\n"
        "Old key: AKIAIOSFODNN7EXAMPLE\n"
    )
    linkedin = (
        f"{name}\n"
        "Senior Engineer at Northwind Labs   Mar 2020 - Present\n"
        "Software Engineer, Contoso   Jun 2016 - Dec 2019\n"
    )
    return {"name": name, "email": email, "resume": resume, "linkedin": linkedin, "seed": str(seed)}


def _name(seed: int) -> str:
    try:
        from faker import Faker

        fake = Faker()
        fake.seed_instance(int(seed))
        return fake.name()
    except Exception:
        return _FALLBACK[int(seed) % len(_FALLBACK)]
