"""
Detect which ATS platform a job URL belongs to.
"""


def detect_ats(url: str) -> str:
    """
    Returns one of: greenhouse | lever | workday | ashby | taleo |
                    icims | smartrecruiters | linkedin | unknown
    """
    url_lower = url.lower()

    if "greenhouse.io" in url_lower or "boards.greenhouse" in url_lower:
        return "greenhouse"
    if "lever.co" in url_lower or "jobs.lever" in url_lower:
        return "lever"
    if "myworkdayjobs.com" in url_lower or "workday.com" in url_lower:
        return "workday"
    if "ashbyhq.com" in url_lower or "jobs.ashbyhq" in url_lower:
        return "ashby"
    if "taleo.net" in url_lower:
        return "taleo"
    if "icims.com" in url_lower:
        return "icims"
    if "smartrecruiters.com" in url_lower:
        return "smartrecruiters"
    if "linkedin.com" in url_lower:
        return "linkedin"
    if "bamboohr.com" in url_lower:
        return "bamboohr"
    if "jobvite.com" in url_lower:
        return "jobvite"

    return "unknown"
