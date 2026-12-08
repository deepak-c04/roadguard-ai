"""Canonical revision IDs for the material fields in a public incident report."""
import hashlib
import json
import re
from typing import Any


def report_revision(report: dict[str, Any]) -> str:
    normalized = {
        "title": re.sub(r"\s+", " ", str(report.get("title", ""))).strip().casefold(),
        "location": re.sub(r"\s+", " ", str(report.get("location", ""))).strip().casefold(),
        "description": re.sub(r"\s+", " ", str(report.get("description", ""))).strip().casefold(),
        "lat": round(float(report.get("lat", 0)), 6), "lng": round(float(report.get("lng", 0)), 6),
        "destination_lat": report.get("destination_lat"), "destination_lng": report.get("destination_lng"),
    }
    return hashlib.sha256(json.dumps(normalized, sort_keys=True).encode()).hexdigest()


def evidence_revision(incident: dict[str, Any]) -> str:
    """Bind workflow decisions to the report, officer attestation and current Routes evidence."""
    sources = [item for item in incident.get("evidence_provenance", [])
               if item.get("source") in ("authorized_traffic_police", "google_routes_api")]
    material = {
        "report_revision": incident.get("report_fingerprint"),
        "verification": incident.get("verification"),
        "location_verified": incident.get("location_verified") is True,
        "route_version": int(incident.get("route_version", 0)),
        "route_request_id": incident.get("route_request_id"),
        "routes": incident.get("routes", []),
        "trusted_sources": sources,
    }
    encoded = json.dumps(material, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()
