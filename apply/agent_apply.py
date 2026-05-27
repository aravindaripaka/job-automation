"""
LLM-powered Playwright agent that fills any job application form.
Uses GitHub Models (GPT-4o) via OpenAI-compatible API — free with GitHub Student Pack.

Instead of hardcoded per-ATS selectors, the LLM sees the page accessibility tree
and decides what to fill, click, and upload at every step.
"""
import asyncio
import json
import os
import re
from pathlib import Path

from openai import OpenAI
from playwright.async_api import Page

# ── Tools the LLM can call ────────────────────────────────────────────────────

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "fill_field",
            "description": "Fill a text input, textarea, or email/phone field by its label, placeholder, or aria-label.",
            "parameters": {
                "type": "object",
                "properties": {
                    "label": {"type": "string", "description": "The visible label, placeholder, or aria-label of the field"},
                    "value": {"type": "string", "description": "Value to type into the field"},
                },
                "required": ["label", "value"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "select_option",
            "description": "Select a value from a <select> dropdown by its label.",
            "parameters": {
                "type": "object",
                "properties": {
                    "label": {"type": "string", "description": "The visible label of the dropdown"},
                    "value": {"type": "string", "description": "The option text to select (e.g. 'Yes', 'United States')"},
                },
                "required": ["label", "value"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "click_radio_or_checkbox",
            "description": "Click a radio button or checkbox by its label text.",
            "parameters": {
                "type": "object",
                "properties": {
                    "label": {"type": "string", "description": "The label text of the radio/checkbox option to select"},
                },
                "required": ["label"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "upload_resume",
            "description": "Upload the resume PDF to a file input. Call this when you see a resume/CV upload field.",
            "parameters": {
                "type": "object",
                "properties": {
                    "label": {"type": "string", "description": "Label or aria-label of the file upload field, or 'resume' if unclear"},
                },
                "required": ["label"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "click_button",
            "description": "Click a button by its visible text (e.g. 'Next', 'Continue', 'Submit', 'Apply').",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Visible button text to click"},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "form_complete",
            "description": "Signal that the form has been successfully submitted and the application is done.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]


# ── Page state extraction ─────────────────────────────────────────────────────

async def _get_page_state(page: Page) -> str:
    """Return a compact, LLM-readable summary of all interactive elements."""
    try:
        snapshot = await page.accessibility.snapshot(interesting_only=True)
        return _flatten_tree(snapshot)
    except Exception:
        pass
    # Fallback: extract from DOM
    return await page.evaluate("""() => {
        const items = [];
        document.querySelectorAll('input, select, textarea, button, [role="radio"], [role="checkbox"], [role="combobox"]').forEach(el => {
            if (!el.offsetParent) return;
            const label = el.getAttribute('aria-label') || el.getAttribute('placeholder') ||
                          el.getAttribute('name') || el.id || '';
            const type = el.tagName.toLowerCase() + (el.type ? '[' + el.type + ']' : '');
            const val = el.value || el.innerText || '';
            items.push(type + ' label="' + label + '" value="' + val.slice(0, 60) + '"');
        });
        return items.join('\\n');
    }""")


def _flatten_tree(node, depth=0) -> str:
    if not node:
        return ""
    parts = []
    role = node.get("role", "")
    name = node.get("name", "")
    value = node.get("value", "")
    if role and name:
        parts.append(f"{'  ' * depth}{role}: \"{name}\"" + (f' = "{value}"' if value else ""))
    for child in node.get("children", []):
        parts.append(_flatten_tree(child, depth + 1))
    return "\n".join(p for p in parts if p)


# ── Tool execution ─────────────────────────────────────────────────────────────

async def _execute_tool(page: Page, name: str, args: dict, resume_pdf: Path) -> str:
    try:
        if name == "fill_field":
            label = args["label"]
            value = args["value"]
            filled = await page.evaluate(f"""(label, value) => {{
                const lc = label.toLowerCase();
                const candidates = [...document.querySelectorAll('input, textarea')].filter(el => {{
                    const text = (el.getAttribute('aria-label') || el.getAttribute('placeholder') ||
                                  el.getAttribute('name') || el.id || '').toLowerCase();
                    return text.includes(lc) || lc.includes(text.split(' ')[0]);
                }});
                for (const el of candidates) {{
                    if (!el.offsetParent) continue;
                    el.focus();
                    el.value = '';
                    el.dispatchEvent(new Event('input', {{bubbles: true}}));
                    el.value = value;
                    el.dispatchEvent(new Event('input', {{bubbles: true}}));
                    el.dispatchEvent(new Event('change', {{bubbles: true}}));
                    el.blur();
                    return true;
                }}
                return false;
            }}""", label, value)
            return "filled" if filled else f"field '{label}' not found"

        elif name == "select_option":
            label = args["label"]
            value = args["value"]
            result = await page.evaluate(f"""(label, value) => {{
                const lc = label.toLowerCase();
                const selects = [...document.querySelectorAll('select')].filter(el => {{
                    const lid = el.getAttribute('aria-label') || el.getAttribute('name') || el.id || '';
                    if (lid.toLowerCase().includes(lc)) return true;
                    const lfor = document.querySelector('label[for="' + el.id + '"]');
                    return lfor && lfor.innerText.toLowerCase().includes(lc);
                }});
                for (const sel of selects) {{
                    const opts = [...sel.options];
                    const match = opts.find(o => o.text.toLowerCase().includes(value.toLowerCase()));
                    if (match) {{
                        sel.value = match.value;
                        sel.dispatchEvent(new Event('change', {{bubbles: true}}));
                        return 'selected: ' + match.text;
                    }}
                }}
                return 'select not found';
            }}""", label, value)
            return result

        elif name == "click_radio_or_checkbox":
            label = args["label"]
            clicked = await page.evaluate("""(label) => {
                const lc = label.toLowerCase();
                const candidates = [...document.querySelectorAll('input[type="radio"], input[type="checkbox"], [role="radio"], [role="checkbox"]')];
                for (const el of candidates) {
                    const id = el.id || '';
                    const lfor = id ? document.querySelector('label[for="' + id + '"]') : null;
                    const text = (lfor ? lfor.innerText : el.getAttribute('aria-label') || el.value || '').toLowerCase();
                    if (text.includes(lc) || lc.includes(text)) {
                        el.click();
                        return true;
                    }
                }
                return false;
            }""", label)
            return "clicked" if clicked else f"radio/checkbox '{label}' not found"

        elif name == "upload_resume":
            file_inputs = await page.query_selector_all('input[type="file"]')
            for fi in file_inputs:
                try:
                    await fi.set_input_files(str(resume_pdf))
                    await asyncio.sleep(1.5)
                    return "uploaded"
                except Exception:
                    continue
            return "no file input found"

        elif name == "click_button":
            text = args["text"]
            for sel in [
                f'button:has-text("{text}")',
                f'[role="button"]:has-text("{text}")',
                f'input[type="submit"][value*="{text}" i]',
                f'a:has-text("{text}")',
            ]:
                try:
                    btn = await page.query_selector(sel)
                    if btn and await btn.is_visible():
                        await btn.click()
                        await asyncio.sleep(2)
                        return f"clicked '{text}'"
                except Exception:
                    continue
            return f"button '{text}' not found"

        elif name == "form_complete":
            return "done"

    except Exception as e:
        return f"error: {e}"

    return "unknown tool"


# ── System prompt ─────────────────────────────────────────────────────────────

def _system_prompt(profile: dict, job: dict) -> str:
    return f"""You are a job application form-filling agent. Your job is to fill out and submit an online job application form completely and accurately.

Candidate profile:
- Name: {profile.get('full_name', 'Aravind Aripaka')}
- Email: {profile.get('email', '')}
- Phone: {profile.get('phone', '')}
- LinkedIn: {profile.get('linkedin_profile', '')}
- GitHub: {profile.get('github', '')}
- Portfolio: {profile.get('portfolio', '')}
- City: {profile.get('city', '')}
- ZIP: {profile.get('zip', '')}
- Work Authorization: {profile.get('work_auth', 'Yes')} (legally authorized to work in US)
- Requires Sponsorship: {profile.get('require_sponsor', 'No')}

Target job: {job.get('title', '')} at {job.get('company', '')}

Instructions:
1. Look at the current page state (accessibility tree of interactive elements).
2. Fill ALL visible unfilled fields using the tools provided.
3. Upload the resume when you see a file upload field.
4. For work authorization questions: answer Yes (authorized), No (no sponsorship needed).
5. For salary: answer "Open" or "80000" if a number is required.
6. For "how did you hear about us": answer "LinkedIn".
7. For start date: answer "Immediately" or today's date.
8. For cover letter text areas: write a brief 2-sentence cover letter mentioning the role and company.
9. After filling all fields on a step, click Next/Continue. On the final step, click Submit.
10. If the form looks complete and submitted, call form_complete.
11. Do NOT skip required fields. Do NOT make up credentials or experience.
12. Make ALL tool calls needed for the current step in one response — batch them."""


# ── Main agent loop ────────────────────────────────────────────────────────────

async def agent_fill_form(
    page: Page,
    profile: dict,
    job: dict,
    resume_pdf: Path,
    github_token: str,
    max_steps: int = 25,
) -> bool:
    """
    LLM agent loop: observe page → decide actions → execute → repeat until submitted.
    Returns True if application was submitted.
    """
    client = OpenAI(
        base_url="https://models.inference.ai.azure.com",
        api_key=github_token,
    )

    messages = [
        {"role": "system", "content": _system_prompt(profile, job)},
    ]

    for step in range(max_steps):
        await asyncio.sleep(1.5)

        # Check for success before asking LLM
        if await _is_success_page(page):
            print(f"      [Agent] Success page detected at step {step}")
            return True

        page_state = await _get_page_state(page)
        page_url = page.url

        messages.append({
            "role": "user",
            "content": (
                f"Step {step + 1}. Current URL: {page_url}\n\n"
                f"Page elements:\n{page_state[:4000]}\n\n"
                "Fill all unfilled required fields, then advance or submit. "
                "Call form_complete if the application was successfully submitted."
            ),
        })

        try:
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=messages,
                tools=TOOLS,
                tool_choice="auto",
                max_tokens=1500,
            )
        except Exception as e:
            print(f"      [Agent] LLM error at step {step}: {e}")
            break

        msg = response.choices[0].message
        messages.append(msg.model_dump())

        if not msg.tool_calls:
            print(f"      [Agent] No tool calls at step {step} — stopping")
            break

        tool_results = []
        done = False
        for tc in msg.tool_calls:
            fn = tc.function.name
            args = json.loads(tc.function.arguments)
            print(f"        → {fn}({args})")
            result = await _execute_tool(page, fn, args, resume_pdf)
            print(f"          {result}")
            tool_results.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": result,
            })
            if fn == "form_complete":
                done = True

        messages.extend(tool_results)

        if done:
            return True

        await asyncio.sleep(1)

    return await _is_success_page(page)


async def _is_success_page(page: Page) -> bool:
    try:
        content = (await page.content()).lower()
        return any(phrase in content for phrase in [
            "thank you", "application submitted", "successfully applied",
            "application received", "we've received", "you've applied",
            "your application has been", "application complete", "you have applied",
        ])
    except Exception:
        return False
