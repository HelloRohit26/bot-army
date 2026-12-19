"""Every configurable thing, as validated Pydantic models.

The API exposes each model's JSON Schema at /api/meta/schemas, so a frontend can build
its forms straight from these definitions: add a field here and it becomes customizable.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

# ---------------------------------------------------------------- personas


class Persona(BaseModel):
    id: str | None = None
    name: str = Field(..., min_length=1, max_length=80)
    age: int = Field(30, ge=5, le=110)
    occupation: str = ""
    country: str = ""
    language: str = Field("English", description="Language the bot thinks and types in")
    locale: str = Field("en-US", description="Browser locale, e.g. en-IN, hi-IN, de-DE")
    timezone: str = Field("UTC", description="IANA timezone, e.g. Asia/Kolkata")
    device: str = Field("desktop", description="Device preset key, see /api/meta")
    network: str = Field("wifi", description="Network preset key, see /api/meta")
    tech_skill: int = Field(3, ge=1, le=5, description="1 = struggles with apps, 5 = expert")
    patience: int = Field(3, ge=1, le=5, description="1 = gives up fast, 5 = very patient")
    reading: Literal["skims", "normal", "careful"] = "normal"
    chaos: int = Field(0, ge=0, le=5, description="How often the bot tries odd inputs and edge cases")
    goals: str = ""
    behavior: str = ""
    frustrations: str = ""
    accessibility: str = Field("", description="e.g. 'low vision', 'keyboard only', 'dyslexia'")
    tags: list[str] = []
    builtin: bool = False


# ---------------------------------------------------------------- brains

Provider = Literal["claude", "gemini", "monkey"]


class BrainConfig(BaseModel):
    provider: Provider = "claude"
    model: str | None = Field(None, description="Model ID; empty = the default from settings")
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = Field(
        None, description="Claude only: how hard the model thinks")
    temperature: float | None = Field(None, ge=0, le=2, description="Gemini only")
    max_output_tokens: int = Field(16000, ge=256, le=64000)
    vision: bool = Field(False, description="Send a screenshot with each page view (better UI feedback, more tokens)")
    price_input_per_mtok: float | None = None
    price_output_per_mtok: float | None = None


# ---------------------------------------------------------------- explore (smart / monkey bots)


class SuccessCriterion(BaseModel):
    type: Literal["url_contains", "text_present", "element_present"]
    value: str


class FunnelStep(BaseModel):
    name: str
    url_contains: str | None = None
    text_present: str | None = None


class AuditOptions(BaseModel):
    accessibility: bool = True
    performance: bool = True
    console_errors: bool = True
    broken_links: bool = True


class Budget(BaseModel):
    max_total_tokens: int | None = Field(None, ge=1000)
    max_cost_usd: float | None = Field(None, gt=0)


class ExploreConfig(BaseModel):
    name: str = ""
    url: str
    task: str = Field(..., min_length=3, description="What the bots try to do, in plain language")
    bots: int = Field(5, ge=1)
    persona_ids: list[str] = Field([], description="Empty = use every persona")
    personas: list[Persona] = Field([], description="Extra one-off personas just for this run")
    distribution: Literal["even", "random"] = "even"
    brain: BrainConfig = BrainConfig()
    max_steps: int = Field(25, ge=3)
    parallel: int = Field(5, ge=1)
    headless: bool = True
    browser: Literal["auto", "chromium", "msedge", "chrome"] = "auto"
    device_override: str | None = None
    network_override: str | None = None
    human_typing: bool = Field(False, description="Type key by key with persona-based speed")
    screenshots: Literal["every_step", "issues_only", "off"] = "every_step"
    audits: AuditOptions = AuditOptions()
    success_criteria: list[SuccessCriterion] = []
    funnel: list[FunnelStep] = []
    test_data: dict[str, str] = Field({}, description="Test credentials / data the bots may use")
    rules: list[str] = Field([], description="Extra rules, e.g. 'Never click Delete account'")
    extra_allowed_hosts: list[str] = Field([], description="Other hosts bots may visit, e.g. your login domain")
    budget: Budget = Budget()
    ai_insights: bool = Field(True, description="Ask the brain to cluster issues and write an executive summary")
    generate_tests: bool = Field(True, description="Turn successful sessions into Playwright test scripts")
    seed: int | None = None


# ---------------------------------------------------------------- load (swarm bots)


class Check(BaseModel):
    type: Literal["status", "status_below", "body_contains", "body_not_contains",
                  "max_latency_ms", "json_path_exists", "header_exists"]
    value: Any = None


class Extract(BaseModel):
    var: str
    source: Literal["json", "regex", "header", "cookie"] = "json"
    path: str = Field("", description="json: dotted path a.b.0.c | regex: pattern with one group | header/cookie: name")


class HttpStep(BaseModel):
    name: str = ""
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"] = "GET"
    path: str = "/"
    headers: dict[str, str] = {}
    query: dict[str, str] = {}
    json_body: Any = None
    form: dict[str, str] | None = None
    body: str | None = None
    checks: list[Check] = []
    extract: list[Extract] = []
    think_min_s: float | None = None
    think_max_s: float | None = None

    @property
    def label(self) -> str:
        return self.name or f"{self.method} {self.path}"


class Scenario(BaseModel):
    id: str | None = None
    name: str = "default"
    weight: int = Field(1, ge=1, description="Relative share of virtual users running this scenario")
    steps: list[HttpStep] = Field(..., min_length=1)
    think_min_s: float = Field(0.5, ge=0)
    think_max_s: float = Field(2.0, ge=0)


class Stage(BaseModel):
    duration_s: float = Field(..., gt=0)
    users: int = Field(..., ge=0)


class Threshold(BaseModel):
    metric: Literal["p50_ms", "p95_ms", "p99_ms", "avg_ms", "error_rate", "server_failure_rate",
                    "rps", "check_pass_rate"]
    op: Literal["<", "<=", ">", ">="] = "<"
    value: float


class AutoStop(BaseModel):
    enabled: bool = True
    server_failure_rate: float = Field(0.5, gt=0, le=1)
    sustained_s: int = Field(10, ge=1)


class LoadConfig(BaseModel):
    name: str = ""
    url: str
    scenarios: list[Scenario] = []
    scenario_ids: list[str] = []
    paths: list[str] = Field([], description="Shortcut: GET these paths in order (used if no scenarios)")
    pattern: Literal["ramp", "spike", "soak", "stress", "custom"] = "ramp"
    users: int = Field(100, ge=1)
    duration_s: float = Field(60, gt=0)
    ramp_s: float = Field(30, ge=0)
    stages: list[Stage] = Field([], description="Used when pattern = custom")
    workers: int = Field(1, ge=1, description="Separate processes generating load (use more for 5k+ users)")
    timeout_s: float = Field(30, gt=0)
    thresholds: list[Threshold] = []
    data_rows: list[dict[str, str]] = Field([], description="Test data; each virtual user takes one row")
    breaking_point_failure_rate: float = 0.05
    breaking_point_p95_ms: float = 2000
    auto_stop: AutoStop = AutoStop()
    follow_redirects: bool = True


# ---------------------------------------------------------------- chat eval (AI product tester)


class ChatEndpoint(BaseModel):
    url: str
    method: Literal["POST", "GET"] = "POST"
    headers: dict[str, str] = {}
    body_template: str = Field(
        '{"message": "{{message}}", "session_id": "{{session_id}}"}',
        description="JSON body; placeholders: {{message}} {{session_id}} {{history_json}}")
    response_path: str = Field("answer", description="Dotted path to the reply text in the JSON response")


class EvalCase(BaseModel):
    id: str | None = None
    question: str
    expected: str = Field("", description="The correct answer or facts the reply must contain")
    must_include: list[str] = []
    must_not_include: list[str] = []
    follow_ups: int = Field(0, ge=0, le=5, description="Extra persona follow-up turns")


class ChatEvalConfig(BaseModel):
    name: str = ""
    endpoint: ChatEndpoint
    cases: list[EvalCase] = Field(..., min_length=1)
    persona_ids: list[str] = []
    personas_per_case: int = Field(1, ge=1, le=20)
    brain: BrainConfig = Field(BrainConfig(), description="Plays the users and rewrites questions in their voice")
    judge: BrainConfig | None = Field(None, description="Scores answers; empty = same as brain")
    rephrase: bool = Field(True, description="Ask in each persona's own words instead of verbatim")
    parallel: int = Field(4, ge=1)
    timeout_s: float = 60
    seed: int | None = None


# ---------------------------------------------------------------- hybrid


class HybridConfig(BaseModel):
    """Smart bots explore first; the journeys they took become the load-test scenario."""
    explore: ExploreConfig
    load: LoadConfig


# ---------------------------------------------------------------- platform objects


class Target(BaseModel):
    id: str | None = None
    url: str
    name: str = ""
    verified: bool = False
    token: str | None = None

    @field_validator("url")
    @classmethod
    def _http(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://")
        return v.rstrip("/")


RunKind = Literal["explore", "load", "chat_eval", "hybrid"]


class RunRequest(BaseModel):
    kind: RunKind
    config: dict
    name: str = ""


class Plan(BaseModel):
    """A saved, reusable test (any kind)."""
    id: str | None = None
    name: str
    kind: RunKind
    config: dict
    description: str = ""


class Schedule(BaseModel):
    id: str | None = None
    name: str = ""
    plan_id: str
    every_minutes: int = Field(60, ge=5)
    enabled: bool = True
    next_run_at: float | None = None
    last_run_id: str | None = None


class Webhook(BaseModel):
    id: str | None = None
    url: str
    format: Literal["generic", "slack", "discord"] = "generic"
    events: list[Literal["run.completed", "run.failed", "run.threshold_failed"]] = ["run.completed", "run.failed"]
    enabled: bool = True


class PersonaGenerateRequest(BaseModel):
    description: str = Field(..., min_length=5, description="Who uses your product, e.g. 'Indian shop owners using a GST app'")
    count: int = Field(5, ge=1, le=30)
    brain: BrainConfig = BrainConfig()
    save: bool = False


CONFIG_MODELS = {
    "explore": ExploreConfig,
    "load": LoadConfig,
    "chat_eval": ChatEvalConfig,
    "hybrid": HybridConfig,
}
