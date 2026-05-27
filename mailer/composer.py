"""
Generate personalized cold emails using GitHub Models (GPT-4o-mini).
"""
import json
import os
import re

from openai import OpenAI


def _client(config: dict) -> OpenAI:
    token = config.get("github_models", {}).get("token") or os.environ.get("GIT_TOKEN", "")
    return OpenAI(base_url="https://models.inference.ai.azure.com", api_key=token)


def compose_cold_email(
    recruiter: dict,
    job: dict,
    resume_text: str,
    config: dict,
) -> dict:
    """Returns {subject, body} for a cold email."""
    cfg = config.get("github_models", {})
    model = cfg.get("model", "gpt-4o-mini")
    profile_cfg = config.get("profile", {})
    email_cfg = config.get("email", {})
    your_name = email_cfg.get("your_name", "Aravind Aripaka")

    prompt = f"""Write a concise, personalized cold email to a recruiter about a job opening.

Recruiter: {recruiter.get('first_name', '')} {recruiter.get('last_name', '')} ({recruiter.get('position', 'Recruiter')}) at {job['company']}
Job Title: {job['title']}
Job URL: {job['url']}

My background (from resume):
{resume_text[:1500]}

My name: {your_name}
GitHub: {profile_cfg.get('github', '')}
LinkedIn: {profile_cfg.get('linkedin_profile', '')}

Guidelines:
- Subject line: compelling, specific to the role
- Opening: reference their name and company specifically
- Body: 3 short paragraphs max
  1. Who I am + why this specific role/company excites me
  2. One concrete achievement relevant to this role
  3. Clear ask (15-min call or to review resume)
- Sign off with full name, LinkedIn, GitHub
- Tone: confident but not arrogant, human not templated
- Total length: under 200 words

Return JSON only:
{{"subject": "...", "body": "..."}}"""

    client = _client(config)
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=600,
        temperature=0.4,
    )
    raw = response.choices[0].message.content.strip()
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if match:
        return json.loads(match.group())

    return {"subject": f"Interest in {job['title']} at {job['company']}", "body": raw}
