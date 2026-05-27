"""
Uses Claude to tailor resume content for a specific job, then renders to LaTeX + PDF.
"""
import json
import re
import subprocess
import tempfile
from pathlib import Path

import os

from openai import OpenAI
from jinja2 import Environment, FileSystemLoader


TEMPLATE_DIR = Path(__file__).parent / "templates"
OUTPUT_DIR = Path(__file__).parent.parent / "output" / "resumes"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def _latex_escape(text: str) -> str:
    """Escape special LaTeX characters."""
    replacements = [
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
        ("~", r"\textasciitilde{}"),
        ("^", r"\textasciicircum{}"),
    ]
    for old, new in replacements:
        text = text.replace(old, new)
    return text


def tailor_resume(resume_text: str, job: dict, config: dict) -> dict:
    """
    Ask GitHub Models (GPT-4o) to rewrite the resume tailored to this specific job.
    Returns a structured dict ready for LaTeX rendering.
    """
    cfg = config.get("github_models", {})
    model = cfg.get("model", "gpt-4o-mini")
    token = cfg.get("token") or os.environ.get("GIT_TOKEN", "")
    profile = config.get("profile", {})

    prompt = f"""You are an expert ATS-optimized resume writer. Tailor the resume below for the job posting.
Rules:
- Do NOT fabricate any experience or credentials — only reframe what exists.
- Write 4-5 strong bullet points per job (start with action verbs, include metrics).
- Write 3-4 bullet points per project describing technical impact.
- Summary: 3 sentences, keyword-rich for the specific role.
- Skills: group into categories, include ALL relevant skills from the base resume that match the job.
- Include achievements section if base resume has any.
- Target 1-2 full pages of content — do not leave it sparse.
- Return ONLY valid JSON, no extra text, no markdown fences.

JSON structure:
{{
  "name": "Aravind Aripaka",
  "email": "{profile.get('email', 'aripakaaravind@aol.com')}",
  "phone": "{profile.get('phone', '716-446-6013')}",
  "linkedin": "{profile.get('linkedin_profile', 'https://linkedin.com/in/aravind-aripaka')}",
  "github": "{profile.get('github', 'https://github.com/aravind-aripaka')}",
  "portfolio": "{profile.get('portfolio', '')}",
  "summary": "3-sentence tailored summary with keywords from job description",
  "skills": {{
    "Languages": ["Python", "Go", "Java", "C++", "JavaScript"],
    "Frameworks & Libraries": ["React", "FastAPI", "Spring Boot", "Node.js", "Django"],
    "Cloud & DevOps": ["AWS", "Docker", "Kubernetes", "Git"],
    "Databases": ["MongoDB", "SQL"],
    "Concepts": ["Distributed Systems", "Microservices", "REST APIs", "ML", "NLP"]
  }},
  "experience": [
    {{
      "title": "Software Engineering Intern",
      "company": "IBM",
      "location": "",
      "dates": "Jan 2024 to June 2024",
      "bullets": [
        "Bullet 1 with metric",
        "Bullet 2 with metric",
        "Bullet 3 with metric",
        "Bullet 4 with metric"
      ]
    }}
  ],
  "projects": [
    {{
      "name": "Project Name",
      "url": "",
      "dates": "2024",
      "description": "One-line description",
      "bullets": ["Technical bullet 1", "Technical bullet 2", "Technical bullet 3"]
    }}
  ],
  "education": [
    {{
      "school": "University at Buffalo",
      "degree": "Master of Science in Computer Science",
      "location": "Buffalo, NY",
      "dates": "Aug 2024 to Dec 2025",
      "details": ["GPA: 3.7/4.0", "Relevant Coursework: Advanced Data Structures, Distributed Systems, Cloud Computing, Machine Learning, NLP"]
    }}
  ],
  "achievements": [
    "1500+ rating on LeetCode, top 10 at University at Buffalo on GeeksforGeeks problem solving"
  ]
}}

Base Resume:
{resume_text}

Target Job Title: {job['title']}
Company: {job['company']}
Job Description:
{job.get('description', 'Not available — use job title to infer requirements')}

Output ONLY the JSON object, nothing else."""

    client = OpenAI(base_url="https://models.inference.ai.azure.com", api_key=token)
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=4096,
        temperature=0.3,
    )
    raw = response.choices[0].message.content.strip()
    match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", raw, re.DOTALL)
    if match:
        raw = match.group(1)

    return json.loads(raw)


def render_to_pdf(resume_data: dict, job: dict) -> Path:
    """Render resume_data dict to LaTeX then compile to PDF. Returns PDF path."""
    from datetime import datetime

    import re as _re
    env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)))
    env.filters["latex_escape"] = _latex_escape
    env.filters["regex_user"] = lambda url: _re.split(r"[/@]", url.rstrip("/"))[-1] if url else ""
    template = env.get_template("base.tex")

    latex_source = template.render(**resume_data)

    # Organized folder: output/resumes/YYYY-MM-DD/
    date_dir = OUTPUT_DIR / datetime.now().strftime("%Y-%m-%d")
    date_dir.mkdir(parents=True, exist_ok=True)

    # Sanitized filename: Company_Title
    safe_company = re.sub(r'[^\w\-]', '_', job['company'])[:25]
    safe_title = re.sub(r'[^\w\-]', '_', job['title'])[:25]
    filename = f"{safe_company}_{safe_title}"

    # Save .tex source for reference
    (date_dir / f"{filename}.tex").write_text(latex_source, encoding="utf-8")

    with tempfile.TemporaryDirectory() as tmpdir:
        tex_path = Path(tmpdir) / f"{filename}.tex"
        tex_path.write_text(latex_source, encoding="utf-8")

        pdflatex_bin = "/Library/TeX/texbin/pdflatex"
        result = subprocess.run(
            [pdflatex_bin, "-interaction=nonstopmode", str(tex_path)],
            cwd=tmpdir,
            capture_output=True,
            text=True,
        )

        pdf_tmp = Path(tmpdir) / f"{filename}.pdf"
        if not pdf_tmp.exists():
            print(f"[LaTeX] Compilation failed:\n{result.stdout[-1000:]}")
            raise RuntimeError("pdflatex failed to produce PDF")

        out_path = date_dir / f"{filename}.pdf"
        out_path.write_bytes(pdf_tmp.read_bytes())

    print(f"[Resume] Saved: {out_path}")
    return out_path


def generate_resume(resume_text: str, job: dict, config: dict) -> Path:
    """Full pipeline: tailor via Claude → render LaTeX → compile PDF."""
    print(f"[Resume] Tailoring for {job['title']} at {job['company']}...")
    data = tailor_resume(resume_text, job, config)
    return render_to_pdf(data, job)
