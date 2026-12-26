"""Settings from the environment. The app refuses to start in public mode with a missing or weak secret."""

import os
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

SESSION_HOURS = 8
RUNS_PER_DAY = 5
REQUESTS_PER_MINUTE = 60

# US dollars per million tokens: input, output, cached input, cache write.
# Checked on 25 December 2026 at https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50"), Decimal("0.01"), Decimal("0.125")),
    "claude-sonnet-5-6": (Decimal("2.00"), Decimal("10.00"), Decimal("0.10"), Decimal("2.50")),
}
WEAK = {"", "changeme", "change-me", "secret", "password", "vouch", "dev-only-not-secret"}


@dataclass(frozen=True)
class Settings:
    env: str
    secret_key: str
    database_url: str
    oracle_dsn: str = ""
    oracle_user: str = ""
    oracle_password: str = ""
    sandbox_url: str = ""  # an empty PostgreSQL database to test on where there is no Oracle. Vouch wipes it
    llm_key: str = ""
    ai: str = "api"  # or "claude-code", on the developer's computer only
    worker: bool = True  # VOUCH_WORKER=off: this copy only serves pages, and others do the runs
    budget_project: Decimal = Decimal(10)
    budget_day: Decimal = Decimal(3)
    budget_run: Decimal = Decimal("0.50")
    github_token: str = ""
    github_repo: str = ""
    address_header: str = ""  # set by the host's own proxy, for example cf-connecting-ip
    alert_url: str = ""  # gets {"text": ...} for each problem, as Slack's incoming webhooks expect
    engineer_password: str = ""
    approver_password: str = ""

    @property
    def has_ai(self) -> bool:
        return bool(self.llm_key) or self.ai == "claude-code"

    @property
    def public(self) -> bool:
        return self.env == "public"


def load(environ=os.environ) -> Settings:
    settings = Settings(
        env=environ.get("APP_ENV", "dev"),
        secret_key=environ.get("SECRET_KEY", ""),
        database_url=environ.get("DATABASE_URL", ""),
        oracle_dsn=environ.get("ORACLE_DSN", ""),
        oracle_user=environ.get("ORACLE_USER", ""),
        oracle_password=environ.get("ORACLE_PASSWORD", ""),
        sandbox_url=environ.get("SANDBOX_URL", ""),
        llm_key=environ.get("VOUCH_LLM_KEY", ""),
        ai=environ.get("VOUCH_AI") or "api",
        worker=environ.get("VOUCH_WORKER") != "off",
        budget_project=dollars(environ, "AI_BUDGET_PROJECT_USD", "10"),
        budget_day=dollars(environ, "AI_BUDGET_DAY_USD", "3"),
        budget_run=dollars(environ, "AI_BUDGET_RUN_USD", "0.50"),
        github_token=environ.get("GITHUB_TOKEN", ""),
        github_repo=environ.get("GITHUB_RULEBOOK_REPO", ""),
        address_header=environ.get("CLIENT_ADDRESS_HEADER", ""),
        alert_url=environ.get("ALERT_WEBHOOK_URL", ""),
        engineer_password=environ.get("DEMO_ENGINEER_PASSWORD", ""),
        approver_password=environ.get("DEMO_APPROVER_PASSWORD", ""),
    )
    if problems := check(settings):
        raise SystemExit("Vouch cannot start: " + "; ".join(problems))
    return settings


def dollars(environ, name: str, normal: str) -> Decimal:
    try:
        value = Decimal(environ.get(name) or normal)
    except InvalidOperation:
        value = Decimal("NaN")
    if not value.is_finite() or value < 0:
        raise SystemExit(f"Vouch cannot start: {name} must be an amount in dollars, such as {normal}")
    return value


def check(settings: Settings) -> list[str]:
    """What is wrong, naming the setting but never showing its value."""
    problems = []
    if settings.env not in ("dev", "public"):
        problems.append("APP_ENV must be dev or public")
    if settings.ai not in ("api", "claude-code") or (settings.public and settings.ai != "api"):
        problems.append("VOUCH_AI must be api, or claude-code in dev mode")
    if not settings.database_url:
        problems.append("DATABASE_URL is missing")
    if settings.sandbox_url and settings.sandbox_url == settings.database_url:
        problems.append("SANDBOX_URL must be another database than DATABASE_URL, because Vouch wipes it")
    if not settings.public:
        return problems if settings.secret_key else [*problems, "SECRET_KEY is missing"]
    if len(settings.secret_key) < 32 or settings.secret_key.lower() in WEAK:
        problems.append("SECRET_KEY must have at least 32 characters")
    for name, value in (
        ("DEMO_ENGINEER_PASSWORD", settings.engineer_password),
        ("DEMO_APPROVER_PASSWORD", settings.approver_password),
    ):
        if len(value) < 10 or value.lower() in WEAK:
            problems.append(f"{name} must have at least 10 characters")
    if settings.engineer_password and settings.engineer_password == settings.approver_password:
        problems.append("the two demo passwords must differ")
    if settings.alert_url and not settings.alert_url.startswith("https://"):
        problems.append("ALERT_WEBHOOK_URL must start with https://")
    return problems
