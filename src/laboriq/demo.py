"""Synthetic DEMO data generator.

Everything produced here is invented by a random number generator so the dashboard can
run without API keys. It is NOT real job postings and says nothing about the real
Orlando labor market. Every record carries is_demo=True.
"""
from __future__ import annotations

import math
import random
from datetime import date, timedelta

from .config import OCCUPATIONS, REGION_NAME

DEMO_START = date(2024, 1, 1)   # a Monday; fixed so demo output is reproducible
DEMO_WEEKS = 104

# Invented skill profiles used only to write synthetic descriptions.
_PROFILES = {
    "software_developer": ["Python", "Java", "JavaScript", "React", "Git", "REST APIs", "SQL", "Docker", "Agile"],
    "data_analyst": ["SQL", "Excel", "Tableau", "Power BI", "Python", "Statistics", "Data Visualization"],
    "data_scientist": ["Python", "Machine Learning", "Statistics", "SQL", "TensorFlow", "PyTorch", "NLP"],
    "data_engineer": ["Python", "SQL", "Spark", "Airflow", "ETL", "Snowflake", "AWS", "Data Warehousing"],
    "cybersecurity_analyst": ["Cybersecurity", "SIEM", "Incident Response", "Firewalls", "Linux", "Penetration Testing"],
    "systems_administrator": ["Linux", "Windows Server", "Bash/PowerShell", "Azure", "Networking", "Docker"],
    "network_engineer": ["Networking", "Firewalls", "Linux", "Bash/PowerShell", "Azure", "Security Clearance"],
    "cloud_engineer": ["AWS", "Azure", "Terraform", "Kubernetes", "Docker", "CI/CD", "Python", "Linux"],
    "it_project_manager": ["Project Management", "Agile", "PMP", "Communication", "Excel"],
    "ai_ml_engineer": ["Python", "Machine Learning", "Deep Learning", "PyTorch", "LLMs", "NLP", "AWS", "Docker"],
}
# Demo-only story so the skill-trend view has something to show: "LLMs" grows over time.
_RISING = {"LLMs": 0.9}


def _week_level(rng, occ_index, week, spike_weeks):
    base = 12 + occ_index * 2.2
    trend = 1 + 0.004 * week
    season = 1 + 0.18 * math.sin(2 * math.pi * week / 52)
    mean = base * trend * season
    level = mean + rng.gauss(0, math.sqrt(mean))   # count-like noise: spread grows with the level
    if week in spike_weeks:
        level *= 2.4
    return max(2, int(round(level)))


def _description(rng, occ, week):
    skills = list(_PROFILES[occ])
    chosen = rng.sample(skills, k=min(len(skills), rng.randint(3, 5)))
    for skill, max_share in _RISING.items():
        if occ == "ai_ml_engineer" and skill not in chosen and rng.random() < max_share * week / DEMO_WEEKS:
            chosen.append(skill)
    return ("SYNTHETIC DEMO POSTING - not a real job. Requirements include "
            + ", ".join(chosen) + ".")


def demo_records(weeks=DEMO_WEEKS, seed=7):
    """Return a list of synthetic posting dicts (same shape as normalized API records)."""
    rng = random.Random(seed)
    records = []
    for oi, occ in enumerate(OCCUPATIONS):
        titles = OCCUPATIONS[occ]
        spike_weeks = {rng.randrange(20, max(21, weeks - 4)) for _ in range(2)} if weeks > 24 else set()
        for week in range(weeks):
            monday = DEMO_START + timedelta(weeks=week)
            for j in range(_week_level(rng, oi, week, spike_weeks)):
                created = monday + timedelta(days=rng.randrange(7))
                low = 62000 + oi * 2500 + rng.randrange(30000)
                records.append({
                    "id": f"DEMO-{occ}-{week}-{j}",
                    "title": titles[j % len(titles)].title(),
                    "company": f"Demo Employer {rng.randrange(1, 40)}",
                    "location": {"display_name": REGION_NAME},
                    "created": created.isoformat(),
                    "salary_min": low if rng.random() < 0.55 else None,   # many real postings omit pay
                    "salary_max": low + 15000 + rng.randrange(25000) if rng.random() < 0.55 else None,
                    "description": _description(rng, occ, week),
                    "search_occupation": occ,
                    "is_demo": True,
                })
    return records
