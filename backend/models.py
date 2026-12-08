from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator


class PublicReport(BaseModel):
    title: str = Field(min_length=4, max_length=120)
    location: str = Field(min_length=3, max_length=180)
    description: str = Field(min_length=8, max_length=1600)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    destination_lat: float | None = Field(default=None, ge=-90, le=90)
    destination_lng: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def destination_is_a_pair(self):
        if (self.destination_lat is None) != (self.destination_lng is None):
            raise ValueError("Both destination coordinates must be supplied together")
        return self


class OfficerVerification(BaseModel):
    confirm_reported_pin: bool = False


class OfficerRejection(BaseModel):
    rejection_note: str = Field(min_length=8, max_length=500)


class OperatorLogin(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)


class Handoff(BaseModel):
    incident_id: str
    goal: str
    evidence: list[str] = Field(default_factory=list)
    evidence_provenance: list[dict[str, Any]] = Field(default_factory=list)
    prior_findings: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = None
    status: Literal["ready", "blocked", "needs_review", "complete"] = "ready"


class TraceStep(BaseModel):
    id: str
    agent: str
    kind: str
    input: str
    output: str
    observation: str
    state: str = "done"
    at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class Incident(BaseModel):
    id: str
    title: str
    location: str
    description: str
    severity: str
    status: str
    created_at: str
    lat: float
    lng: float
    trace: list[TraceStep] = Field(default_factory=list)
    routes: list[dict[str, Any]] = Field(default_factory=list)
    alert_state: str = "draft"
    verification: str = "unverified"
    source: str = "public_report"
    destination_lat: float | None = None
    destination_lng: float | None = None
    evidence_provenance: list[dict[str, Any]] = Field(default_factory=list)
    location_verified: bool = False
    report_fingerprint: str | None = None
    duplicate_report_count: int = 0
    route_version: int = 0
    route_request_id: str | None = None
