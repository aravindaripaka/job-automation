"""
Find recruiter/HR emails using Hunter.io API.
"""
import re
import requests
from urllib.parse import urlparse


def get_company_domain(company_name: str, job_url: str = "") -> str:
    """Extract or infer company domain."""
    # Try from job URL first
    if job_url and "linkedin.com" not in job_url:
        parsed = urlparse(job_url)
        if parsed.netloc:
            return parsed.netloc.lstrip("www.")

    # Normalize company name to domain guess
    slug = re.sub(r"[^\w]", "", company_name.lower())
    return f"{slug}.com"


def find_recruiter_emails(company_name: str, api_key: str, job_url: str = "") -> list[dict]:
    """
    Search Hunter.io for HR/recruiter emails at a company.
    Returns list of {email, first_name, last_name, position}.
    """
    domain = get_company_domain(company_name, job_url)
    url = "https://api.hunter.io/v2/domain-search"
    params = {
        "domain": domain,
        "api_key": api_key,
        "limit": 10,
        "type": "personal",
        "seniority": "senior,executive",
        "department": "hr,recruiting,management",
    }

    try:
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        emails = data.get("data", {}).get("emails", [])

        # Filter to HR/recruiting/leadership roles
        recruiter_keywords = {"hr", "recruit", "talent", "people", "hiring", "founder", "cto", "vp", "head"}
        results = []
        for e in emails:
            position = (e.get("position") or "").lower()
            if any(k in position for k in recruiter_keywords) or not position:
                results.append({
                    "email": e["value"],
                    "first_name": e.get("first_name", ""),
                    "last_name": e.get("last_name", ""),
                    "position": e.get("position", ""),
                })

        return results

    except Exception as ex:
        print(f"  [Hunter] Failed for {company_name} ({domain}): {ex}")
        return []


def verify_email(email: str, api_key: str) -> bool:
    """Verify a single email via Hunter.io."""
    url = "https://api.hunter.io/v2/email-verifier"
    try:
        resp = requests.get(url, params={"email": email, "api_key": api_key}, timeout=10)
        data = resp.json()
        status = data.get("data", {}).get("status", "")
        return status in ("valid", "accept_all")
    except Exception:
        return True  # Assume valid if can't verify
