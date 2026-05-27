"""
ATS-specific form fillers — Greenhouse, Workday, Lever, Ashby, and generic fallback.
"""
import asyncio
import re
from pathlib import Path
from playwright.async_api import Page


async def fill_and_submit(page: Page, resume_pdf: Path, profile: dict, ats: str) -> bool:
    fillers = {
        "greenhouse":     _fill_greenhouse,
        "lever":          _fill_lever,
        "workday":        _fill_workday,
        "ashby":          _fill_ashby,
        "bamboohr":       _fill_bamboohr,
        "jobvite":        _fill_jobvite,
        "smartrecruiters": _fill_smartrecruiters,
        "icims":          _fill_icims,
    }
    filler = fillers.get(ats, _fill_generic)
    try:
        return await filler(page, resume_pdf, profile)
    except Exception as e:
        print(f"      [FormFiller] {ats} error: {e}")
        return False


# ══════════════════════════════════════════════════════════════════════════════
# GREENHOUSE
# ══════════════════════════════════════════════════════════════════════════════

async def _fill_greenhouse(page: Page, resume_pdf: Path, profile: dict) -> bool:
    await asyncio.sleep(2)

    # ── Resume upload ──────────────────────────────────────────────────────────
    for sel in ['#resume', 'input[name="resume"]', 'input[type="file"][id*="resume"]']:
        el = await page.query_selector(sel)
        if el:
            await el.set_input_files(str(resume_pdf))
            await asyncio.sleep(1)
            break

    # ── Standard fields ────────────────────────────────────────────────────────
    field_map = {
        '#first_name':                                          profile.get("first_name", ""),
        '#last_name':                                           profile.get("last_name", ""),
        '#email':                                               profile.get("email", ""),
        '#phone':                                               profile.get("phone", ""),
        'input[name="job_application[linkedin_profile_url]"]':  profile.get("linkedin_profile", ""),
        'input[name="job_application[website]"]':               profile.get("portfolio", ""),
        'input[id*="github"], input[placeholder*="GitHub" i]':  profile.get("github", ""),
    }
    for sel, val in field_map.items():
        await _safe_fill(page, sel, val)

    # ── Custom questions ────────────────────────────────────────────────────────
    await _handle_greenhouse_custom_questions(page, profile)

    # ── Dropdowns & radios ─────────────────────────────────────────────────────
    await _handle_selects(page)
    await _handle_radios(page)

    # ── Submit ─────────────────────────────────────────────────────────────────
    return await _submit(page, '#submit_app, input[type="submit"][value*="Submit"], button[type="submit"]')


async def _handle_greenhouse_custom_questions(page: Page, profile: dict):
    """Handle common Greenhouse custom questions."""
    questions = await page.query_selector_all('.field, [class*="custom-field"]')
    for q in questions:
        try:
            label_el = await q.query_selector('label')
            label = (await label_el.inner_text()).lower().strip() if label_el else ""
            inp = await q.query_selector('input[type="text"], textarea, select')
            if not inp:
                continue
            val = await inp.input_value() if inp else ""
            if val:
                continue

            answer = _answer_common_question(label, profile)
            if answer:
                tag = await inp.evaluate("el => el.tagName.toLowerCase()")
                if tag == "select":
                    await _select_best_option(inp, answer)
                else:
                    await inp.fill(answer)
        except Exception:
            continue


# ══════════════════════════════════════════════════════════════════════════════
# WORKDAY
# ══════════════════════════════════════════════════════════════════════════════

async def _fill_workday(page: Page, resume_pdf: Path, profile: dict) -> bool:
    await asyncio.sleep(3)

    # Click Apply button if still on job description page
    for sel in [
        '[data-automation-id="applyButton"]',
        'a[data-automation-id="applyButton"]',
        'button[data-automation-id="applyButton"]',
    ]:
        btn = await page.query_selector(sel)
        if btn:
            await btn.click()
            await asyncio.sleep(3)
            break

    # Multi-step wizard — walk through all steps
    max_steps = 20
    for step in range(max_steps):
        await asyncio.sleep(2)
        print(f"      [Workday] Step {step + 1}...")

        # ── Resume upload ──────────────────────────────────────────────────────
        file_inputs = await page.query_selector_all('input[type="file"]')
        for fi in file_inputs:
            try:
                await fi.set_input_files(str(resume_pdf))
                await asyncio.sleep(2)
            except Exception:
                pass

        # ── Fill known Workday automation-id fields ────────────────────────────
        wd_fields = {
            '[data-automation-id="legalNameSection_firstName"]':     profile.get("first_name", ""),
            '[data-automation-id="legalNameSection_lastName"]':      profile.get("last_name", ""),
            '[data-automation-id="email"]':                          profile.get("email", ""),
            '[data-automation-id="phone-number"]':                   profile.get("phone", ""),
            '[data-automation-id="addressSection_addressLine1"]':    profile.get("city", ""),
            '[data-automation-id="addressSection_city"]':            profile.get("city", ""),
            '[data-automation-id="addressSection_postalCode"]':      profile.get("zip", ""),
            '[data-automation-id="linkedin"]':                       profile.get("linkedin_profile", ""),
            '[data-automation-id="website"]':                        profile.get("portfolio", ""),
        }
        for sel, val in wd_fields.items():
            await _safe_fill(page, sel, val)

        # ── Handle all visible empty required text inputs ──────────────────────
        inputs = await page.query_selector_all(
            'input[data-automation-id]:not([type="file"]):not([type="checkbox"]):not([type="radio"])'
        )
        for inp in inputs:
            try:
                if not await inp.is_visible():
                    continue
                val = await inp.input_value()
                if val:
                    continue
                aid = await inp.get_attribute("data-automation-id") or ""
                placeholder = (await inp.get_attribute("placeholder") or "").lower()
                label = await _workday_get_label(page, inp)
                answer = _answer_common_question(f"{aid} {placeholder} {label}", profile)
                if answer:
                    await inp.fill(answer)
            except Exception:
                continue

        # ── Workday dropdowns (combobox pattern) ───────────────────────────────
        await _handle_workday_dropdowns(page, profile)

        # ── Checkboxes (e.g. "I certify...") ──────────────────────────────────
        checkboxes = await page.query_selector_all('input[type="checkbox"]:not(:checked)')
        for cb in checkboxes:
            try:
                if await cb.is_visible():
                    await cb.check()
            except Exception:
                pass

        # ── Check for final Submit button ──────────────────────────────────────
        submit = await page.query_selector('[data-automation-id="bottom-navigation-next-button"]')
        if submit:
            label_text = (await submit.inner_text()).strip().lower()
            await submit.click()
            await asyncio.sleep(3)
            if any(w in label_text for w in ("submit", "send")):
                print("      [Workday] Submitted!")
                return True
        else:
            # Try any visible submit/next button
            for sel in ['button[type="submit"]', 'button:has-text("Submit")', 'button:has-text("Next")']:
                btn = await page.query_selector(sel)
                if btn and await btn.is_visible():
                    text = (await btn.inner_text()).lower()
                    await btn.click()
                    await asyncio.sleep(3)
                    if "submit" in text:
                        return True
                    break
            else:
                break  # No navigation found — done

        # Check for success page
        if await _is_success_page(page):
            return True

    return await _is_success_page(page)


async def _workday_get_label(page: Page, inp) -> str:
    try:
        uid = await inp.get_attribute("id")
        if uid:
            label_el = await page.query_selector(f'label[for="{uid}"]')
            if label_el:
                return (await label_el.inner_text()).lower()
        # Walk up to find label in parent
        return await inp.evaluate("""el => {
            let p = el.closest('[class*="field"], [class*="formField"]');
            if (p) {
                let l = p.querySelector('label');
                return l ? l.innerText.toLowerCase() : '';
            }
            return '';
        }""")
    except Exception:
        return ""


async def _handle_workday_dropdowns(page: Page, profile: dict):
    """Handle Workday's combobox/listbox dropdowns."""
    dropdowns = await page.query_selector_all('[data-automation-id$="-input"]:not([data-automation-id*="phone"])')
    for dd in dropdowns:
        try:
            if not await dd.is_visible():
                continue
            val = await dd.input_value()
            if val:
                continue
            label = await _workday_get_label(page, dd)
            answer = _answer_common_question(label, profile)
            if not answer:
                continue
            await dd.click()
            await asyncio.sleep(0.5)
            # Type to filter options
            await dd.fill(answer)
            await asyncio.sleep(0.5)
            option = await page.query_selector('[data-automation-id="promptOption"]')
            if option:
                await option.click()
        except Exception:
            continue


# ══════════════════════════════════════════════════════════════════════════════
# LEVER
# ══════════════════════════════════════════════════════════════════════════════

async def _fill_lever(page: Page, resume_pdf: Path, profile: dict) -> bool:
    await asyncio.sleep(2)

    fi = await page.query_selector('input[type="file"]')
    if fi:
        await fi.set_input_files(str(resume_pdf))
        await asyncio.sleep(1)

    fields = {
        'input[name="name"]':                  profile.get("full_name", ""),
        'input[name="email"]':                 profile.get("email", ""),
        'input[name="phone"]':                 profile.get("phone", ""),
        'input[name="org"]':                   "",
        'input[name="urls[LinkedIn]"]':        profile.get("linkedin_profile", ""),
        'input[name="urls[GitHub]"]':          profile.get("github", ""),
        'input[name="urls[Portfolio]"]':       profile.get("portfolio", ""),
        'input[name="urls[Other]"]':           profile.get("portfolio", ""),
    }
    for sel, val in fields.items():
        await _safe_fill(page, sel, val)

    # Custom questions
    custom_inputs = await page.query_selector_all('.application-question input, .application-question textarea')
    for inp in custom_inputs:
        try:
            val = await inp.input_value()
            if val:
                continue
            label = await _get_label_text(page, inp)
            answer = _answer_common_question(label, profile)
            if answer:
                await inp.fill(answer)
        except Exception:
            continue

    await _handle_selects(page)
    await _handle_radios(page)
    return await _submit(page, 'button[type="submit"], .lever-button-primary')


# ══════════════════════════════════════════════════════════════════════════════
# ASHBY
# ══════════════════════════════════════════════════════════════════════════════

async def _fill_ashby(page: Page, resume_pdf: Path, profile: dict) -> bool:
    await asyncio.sleep(2)

    fi = await page.query_selector('input[type="file"]')
    if fi:
        await fi.set_input_files(str(resume_pdf))
        await asyncio.sleep(1)

    # Ashby uses placeholder-heavy fields
    placeholder_fields = {
        'first': profile.get("first_name", ""),
        'last':  profile.get("last_name", ""),
        'email': profile.get("email", ""),
        'phone': profile.get("phone", ""),
        'linkedin': profile.get("linkedin_profile", ""),
        'github':   profile.get("github", ""),
        'website':  profile.get("portfolio", ""),
        'portfolio': profile.get("portfolio", ""),
    }
    inputs = await page.query_selector_all('input[type="text"], input[type="email"], input[type="tel"]')
    for inp in inputs:
        try:
            val = await inp.input_value()
            if val:
                continue
            placeholder = (await inp.get_attribute("placeholder") or "").lower()
            name = (await inp.get_attribute("name") or "").lower()
            combined = f"{placeholder} {name}"
            for key, fill_val in placeholder_fields.items():
                if key in combined and fill_val:
                    await inp.fill(fill_val)
                    break
        except Exception:
            continue

    await _handle_selects(page)
    await _handle_radios(page)
    return await _submit(page, 'button[type="submit"]')


# ══════════════════════════════════════════════════════════════════════════════
# SMARTRECRUITERS
# ══════════════════════════════════════════════════════════════════════════════

async def _fill_smartrecruiters(page: Page, resume_pdf: Path, profile: dict) -> bool:
    await asyncio.sleep(2)

    fi = await page.query_selector('input[type="file"]')
    if fi:
        await fi.set_input_files(str(resume_pdf))
        await asyncio.sleep(2)

    fields = {
        'input[name="firstName"]':  profile.get("first_name", ""),
        'input[name="lastName"]':   profile.get("last_name", ""),
        'input[name="email"]':      profile.get("email", ""),
        'input[name="phoneNumber"]': profile.get("phone", ""),
        'input[name="web.LinkedIn_Url"]': profile.get("linkedin_profile", ""),
        'input[name="web.Github"]':       profile.get("github", ""),
        'input[name="web.Website"]':      profile.get("portfolio", ""),
    }
    for sel, val in fields.items():
        await _safe_fill(page, sel, val)

    await _handle_selects(page)
    await _handle_radios(page)
    return await _submit(page, 'button[data-role="button"][type="submit"], button.btn-primary[type="submit"]')


# ══════════════════════════════════════════════════════════════════════════════
# iCIMS
# ══════════════════════════════════════════════════════════════════════════════

async def _fill_icims(page: Page, resume_pdf: Path, profile: dict) -> bool:
    await asyncio.sleep(2)

    fi = await page.query_selector('input[type="file"]')
    if fi:
        await fi.set_input_files(str(resume_pdf))
        await asyncio.sleep(2)

    fields = {
        'input[id*="firstname" i], input[name*="firstname" i]': profile.get("first_name", ""),
        'input[id*="lastname" i], input[name*="lastname" i]':   profile.get("last_name", ""),
        'input[id*="email" i], input[name*="email" i]':         profile.get("email", ""),
        'input[id*="phone" i], input[name*="phone" i]':         profile.get("phone", ""),
    }
    for sel, val in fields.items():
        await _safe_fill(page, sel, val)

    await _handle_selects(page)
    await _handle_radios(page)
    return await _submit(page, 'input[type="submit"], button[type="submit"]')


# ══════════════════════════════════════════════════════════════════════════════
# BAMBOOHR
# ══════════════════════════════════════════════════════════════════════════════

async def _fill_bamboohr(page: Page, resume_pdf: Path, profile: dict) -> bool:
    await asyncio.sleep(2)
    fi = await page.query_selector('input[type="file"]')
    if fi:
        await fi.set_input_files(str(resume_pdf))
        await asyncio.sleep(1)
    fields = {
        'input#firstName, input[name="firstName"]': profile.get("first_name", ""),
        'input#lastName,  input[name="lastName"]':  profile.get("last_name", ""),
        'input#email,     input[name="email"]':     profile.get("email", ""),
        'input#phone,     input[name="phone"]':     profile.get("phone", ""),
    }
    for sel, val in fields.items():
        await _safe_fill(page, sel, val)
    await _handle_selects(page)
    await _handle_radios(page)
    return await _submit(page, 'button[type="submit"], input[type="submit"]')


# ══════════════════════════════════════════════════════════════════════════════
# JOBVITE
# ══════════════════════════════════════════════════════════════════════════════

async def _fill_jobvite(page: Page, resume_pdf: Path, profile: dict) -> bool:
    await asyncio.sleep(2)
    fi = await page.query_selector('input[type="file"]')
    if fi:
        await fi.set_input_files(str(resume_pdf))
        await asyncio.sleep(1)
    fields = {
        'input[name="jvfirst_name"]': profile.get("first_name", ""),
        'input[name="jvlast_name"]':  profile.get("last_name", ""),
        'input[name="jvemail"]':      profile.get("email", ""),
        'input[name="jvphone"]':      profile.get("phone", ""),
    }
    for sel, val in fields.items():
        await _safe_fill(page, sel, val)
    await _handle_selects(page)
    await _handle_radios(page)
    return await _submit(page, 'button[type="submit"], input[type="submit"]')


# ══════════════════════════════════════════════════════════════════════════════
# GENERIC FALLBACK
# ══════════════════════════════════════════════════════════════════════════════

async def _fill_generic(page: Page, resume_pdf: Path, profile: dict) -> bool:
    await asyncio.sleep(2)

    # Upload resume
    for fi in await page.query_selector_all('input[type="file"]'):
        try:
            await fi.set_input_files(str(resume_pdf))
            await asyncio.sleep(1)
            break
        except Exception:
            continue

    # Fill all visible inputs based on label/placeholder/name
    inputs = await page.query_selector_all(
        'input[type="text"], input[type="email"], input[type="tel"], '
        'input:not([type]), textarea'
    )
    for inp in inputs:
        try:
            if not await inp.is_visible():
                continue
            val = await inp.input_value()
            if val:
                continue
            label = await _get_label_text(page, inp)
            answer = _answer_common_question(label, profile)
            if answer:
                await inp.fill(answer)
        except Exception:
            continue

    await _handle_selects(page)
    await _handle_radios(page)
    return await _submit(page, 'button[type="submit"], input[type="submit"]')


# ══════════════════════════════════════════════════════════════════════════════
# SHARED HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def _answer_common_question(label: str, profile: dict) -> str:
    """Map label text to profile values. Handles work auth, visa, etc."""
    label = label.lower()

    if any(w in label for w in ("first name", "fname", "given name")):
        return profile.get("first_name", "")
    if any(w in label for w in ("last name", "lname", "surname", "family name")):
        return profile.get("last_name", "")
    if "full name" in label or "your name" in label:
        return profile.get("full_name", "")
    if "email" in label:
        return profile.get("email", "")
    if any(w in label for w in ("phone", "mobile", "cell")):
        return profile.get("phone", "")
    if "linkedin" in label:
        return profile.get("linkedin_profile", "")
    if "github" in label:
        return profile.get("github", "")
    if any(w in label for w in ("website", "portfolio", "personal url")):
        return profile.get("portfolio", "")
    if any(w in label for w in ("city", "location")):
        return profile.get("city", "")
    if any(w in label for w in ("zip", "postal")):
        return profile.get("zip", "")
    if any(w in label for w in ("authorized", "work auth", "eligible to work", "legally authorized")):
        return profile.get("work_auth", "Yes")
    if any(w in label for w in ("sponsor", "visa", "require sponsorship")):
        return profile.get("require_sponsor", "No")
    if any(w in label for w in ("salary", "compensation", "expected")):
        return "Open"
    if any(w in label for w in ("start date", "available", "earliest")):
        return "Immediately"
    if any(w in label for w in ("hear about", "referred", "source")):
        return "LinkedIn"
    return ""


async def _get_label_text(page: Page, inp) -> str:
    try:
        uid = await inp.get_attribute("id")
        if uid:
            el = await page.query_selector(f'label[for="{uid}"]')
            if el:
                return (await el.inner_text()).lower()
        placeholder = await inp.get_attribute("placeholder") or ""
        name = await inp.get_attribute("name") or ""
        aria = await inp.get_attribute("aria-label") or ""
        return f"{placeholder} {name} {aria}".lower()
    except Exception:
        return ""


async def _safe_fill(page: Page, selector: str, value: str):
    if not value:
        return
    try:
        el = await page.query_selector(selector)
        if el and await el.is_visible():
            await el.fill(value)
    except Exception:
        pass


async def _handle_selects(page: Page):
    """Select best option in dropdowns based on label."""
    for sel in await page.query_selector_all("select"):
        try:
            if not await sel.is_visible():
                continue
            val = await sel.input_value()
            if val:
                continue
            label = await _get_label_text(page, sel)
            answer = _answer_common_question(label, {
                "work_auth": "Yes", "require_sponsor": "No"
            })
            if answer:
                await _select_best_option(sel, answer)
            else:
                await sel.select_option(index=1)
        except Exception:
            pass


async def _select_best_option(sel_el, preferred: str):
    """Pick the option that best matches preferred text."""
    try:
        options = await sel_el.query_selector_all("option")
        preferred_lower = preferred.lower()
        for opt in options:
            text = (await opt.inner_text()).lower()
            val = (await opt.get_attribute("value") or "").lower()
            if preferred_lower in text or preferred_lower in val:
                await sel_el.select_option(value=await opt.get_attribute("value"))
                return
        await sel_el.select_option(index=1)
    except Exception:
        pass


async def _handle_radios(page: Page):
    """Select first radio in each group that has none selected."""
    for fs in await page.query_selector_all("fieldset"):
        try:
            checked = await fs.query_selector('input[type="radio"]:checked')
            if checked:
                continue
            label_el = await fs.query_selector('legend')
            legend = (await label_el.inner_text()).lower() if label_el else ""
            answer = _answer_common_question(legend, {"work_auth": "Yes", "require_sponsor": "No"})

            radios = await fs.query_selector_all('input[type="radio"]')
            selected = False
            if answer:
                for r in radios:
                    rid = await r.get_attribute("id") or ""
                    val = (await r.get_attribute("value") or "").lower()
                    label_for = ""
                    if rid:
                        lel = await page.query_selector(f'label[for="{rid}"]')
                        label_for = (await lel.inner_text()).lower() if lel else ""
                    if answer.lower() in val or answer.lower() in label_for:
                        await r.click()
                        selected = True
                        break
            if not selected and radios:
                await radios[0].click()
        except Exception:
            pass


async def _submit(page: Page, selector: str) -> bool:
    try:
        btn = await page.query_selector(selector)
        if btn and await btn.is_visible():
            await btn.click()
            await asyncio.sleep(3)
            return await _is_success_page(page)
    except Exception:
        pass
    return False


async def _is_success_page(page: Page) -> bool:
    try:
        content = (await page.content()).lower()
        return any(phrase in content for phrase in [
            "thank you", "application submitted", "successfully applied",
            "application received", "we've received", "you've applied",
            "your application has been", "application complete",
        ])
    except Exception:
        return False
