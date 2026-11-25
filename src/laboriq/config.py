"""Project-wide settings. Secrets come from environment variables / a local .env file."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")  # does nothing if .env does not exist

DATA = ROOT / "data"
DEFAULT_DB = DATA / "processed" / "laboriq.sqlite"

# ---- Study area -----------------------------------------------------------
REGION_NAME = "Orlando-Kissimmee-Sanford, FL"
OEWS_AREA_CODE = "36740"  # BLS/OMB metropolitan area code for Orlando-Kissimmee-Sanford
ADZUNA_LOCATION = os.getenv("ADZUNA_LOCATION", "Orlando, Florida")
ADZUNA_DISTANCE_KM = int(os.getenv("ADZUNA_DISTANCE_KM", "40") or 40)

# ---- Greenhouse (optional source) ---------------------------------------------
GREENHOUSE_BOARDS_FILE = DATA / "greenhouse_boards.txt"   # one board token per line
GREENHOUSE_LOCATION_TERMS = [
    "Orlando", "Kissimmee", "Sanford", "Winter Park", "Winter Garden", "Lake Mary", "Altamonte Springs",
    "Maitland", "Oviedo", "Apopka", "Clermont", "Ocoee", "Longwood", "Casselberry", "Windermere",
    "Celebration", "St. Cloud", "Lake Nona",
]

# ---- Ten technology occupation categories -----------------------------------
# Keys are the internal names; the lists are job-title phrases used to (a) search
# Adzuna and (b) classify downloaded titles. The FIRST phrase is the main search term.
OCCUPATIONS: dict[str, list[str]] = {
    "software_developer": ["software developer", "software engineer", "application developer", "programmer"],
    "data_analyst": ["data analyst", "business intelligence analyst", "bi analyst"],
    "data_scientist": ["data scientist", "research scientist"],
    "data_engineer": ["data engineer", "analytics engineer"],
    "cybersecurity_analyst": ["cybersecurity analyst", "security analyst", "information security analyst", "soc analyst"],
    "systems_administrator": ["systems administrator", "system administrator", "sysadmin"],
    "network_engineer": ["network engineer", "network administrator"],
    "cloud_engineer": ["cloud engineer", "cloud architect", "cloud infrastructure engineer"],
    "it_project_manager": ["it project manager", "technical project manager", "information technology project manager"],
    "ai_ml_engineer": ["machine learning engineer", "ml engineer", "ai engineer", "artificial intelligence engineer"],
}

OCCUPATION_LABELS = {k: k.replace("_", " ").title().replace("Ai Ml", "AI/ML").replace("It ", "IT ")
                     for k in OCCUPATIONS}

# ---- SOC crosswalk (SUGGESTED STARTING POINT - please verify) ----------------
# BLS OEWS uses Standard Occupational Classification (SOC) codes, which do not line
# up one-to-one with job titles. These are reasonable approximations, not official
# equivalences. Several groups (e.g. data analyst, data engineer, cloud engineer) have
# no exact SOC code. Review against https://www.bls.gov/soc/ and document any change.
SOC_CROSSWALK: dict[str, list[str]] = {
    "software_developer": ["15-1252"],
    "data_analyst": ["15-2051"],
    "data_scientist": ["15-2051"],
    "data_engineer": ["15-1243", "15-1242"],
    "cybersecurity_analyst": ["15-1212"],
    "systems_administrator": ["15-1244"],
    "network_engineer": ["15-1241"],
    "cloud_engineer": ["15-1241", "15-1244"],
    "it_project_manager": ["13-1082"],
    "ai_ml_engineer": ["15-1221"],
}

# ---- Skill keywords -----------------------------------------------------------
# skill name -> regular-expression pattern searched (case-insensitive) in descriptions.
SKILLS: dict[str, str] = {
    "Python": r"\bpython\b", "SQL": r"\bsql\b", "Java": r"\bjava\b(?!\s*script)",
    "JavaScript": r"\bjava\s?script\b", "TypeScript": r"\btype\s?script\b", "C#": r"c#|\.net\b",
    "C++": r"c\+\+", "Go": r"\bgolang\b|\bgo (?:lang|developer)\b", "R": r"\br programming\b|\bin r\b",
    "React": r"\breact(?:\.js|js)?\b", "Node.js": r"\bnode\.?js\b", "REST APIs": r"\brest(?:ful)?\b|\bapis?\b",
    "Git": r"\bgit(?:hub|lab)?\b", "Docker": r"\bdocker\b", "Kubernetes": r"\bkubernetes\b|\bk8s\b",
    "AWS": r"\baws\b|amazon web services", "Azure": r"\bazure\b", "GCP": r"\bgcp\b|google cloud",
    "Terraform": r"\bterraform\b", "CI/CD": r"\bci/cd\b|\bjenkins\b|continuous integration",
    "Linux": r"\blinux\b", "Windows Server": r"windows server|active directory",
    "Networking": r"\btcp/ip\b|\bcisco\b|\brouting\b|\bswitching\b|\bvpn\b", "Firewalls": r"\bfirewalls?\b",
    "SIEM": r"\bsiem\b|\bsplunk\b", "Incident Response": r"incident response",
    "Penetration Testing": r"penetration test|pen test", "Cybersecurity": r"cyber ?security|information security",
    "Excel": r"\bexcel\b", "Tableau": r"\btableau\b", "Power BI": r"power ?bi",
    "Data Visualization": r"data visuali[sz]ation|dashboard", "Statistics": r"\bstatistic(?:s|al)\b",
    "Machine Learning": r"machine learning|\bml\b", "Deep Learning": r"deep learning",
    "TensorFlow": r"\btensorflow\b", "PyTorch": r"\bpytorch\b", "LLMs": r"\bllms?\b|large language model|generative ai",
    "NLP": r"\bnlp\b|natural language", "Spark": r"\bspark\b", "Airflow": r"\bairflow\b",
    "ETL": r"\betl\b|data pipelines?", "Snowflake": r"\bsnowflake\b", "Data Warehousing": r"data warehous",
    "Agile": r"\bagile\b|\bscrum\b", "PMP": r"\bpmp\b", "Project Management": r"project management",
    "Communication": r"\bcommunication\b", "Bash/PowerShell": r"\bbash\b|\bpowershell\b|shell script",
    "Security Clearance": r"security clearance|\bclearance\b",
}

# ---- Analysis rules (kept here so they are easy to find and explain) ----------------
FORECAST_HORIZON_WEEKS = 4        # the project forecasts four weeks ahead
MIN_WEEKS_FOR_FORECAST = 16       # below this we do not forecast at all
RELIABLE_HISTORY_WEEKS = 52       # below this every forecast is labeled "experimental"
EVAL_ORIGINS = 8                  # number of walk-forward test points per occupation
ANOMALY_WINDOW_WEEKS = 12
ANOMALY_Z_THRESHOLD = 3.5
