import os
import yaml
from pathlib import Path

CONFIG_PATH = Path(__file__).parent / "settings.yaml"

def load_config() -> dict:
    with open(CONFIG_PATH) as f:
        config = yaml.safe_load(f)

    # Pull secrets from environment variables if not set in yaml
    li = config.setdefault("linkedin", {})
    li["email"]    = li.get("email")    or os.environ.get("LINKEDIN_EMAIL", "")
    li["password"] = li.get("password") or os.environ.get("LINKEDIN_PASSWORD", "")

    em = config.setdefault("email", {})
    em["email_address"] = em.get("email_address") or os.environ.get("EMAIL_ADDRESS", "")
    em["email_password"] = em.get("email_password") or os.environ.get("EMAIL_PASSWORD", "")
    em["hunter_api_key"] = em.get("hunter_api_key") or os.environ.get("HUNTER_API_KEY", "")

    gm = config.setdefault("github_models", {})
    gm["token"] = gm.get("token") or os.environ.get("GIT_TOKEN", "")

    return config
