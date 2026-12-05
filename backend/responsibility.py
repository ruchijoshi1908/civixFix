"""Bengaluru-first civic-responsibility intelligence and source-backed matching."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Optional

from .authority_research import load_authorities, load_source_registry, research_authorities
from .data.gazetteer import GAZETTEER
from .department_mapping import department_for_category

CITY_PROFILES = {
    "bengaluru": {"name": "Bengaluru", "state": "Karnataka"},
}
DEFAULT_CITY_SLUG = "bengaluru"
_BENGALURU_BOUNDS = {
    "lat_min": 12.70,
    "lat_max": 13.25,
    "lon_min": 77.35,
    "lon_max": 77.88,
}
_DATA_DIR = Path(__file__).resolve().parent / "data"

_INFRASTRUCTURE_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("national_highway", ("national highway", "nhai", "nh 44", "nh-44", "nh44", "nh 48", "nh-48", "nh48", "nh 75", "nh-75", "nh75", "elevated expressway", "toll plaza", "hebbal flyover", "electronic city flyover", "hosur road", "tumakuru road", "airport road")),
    ("expressway_concession", ("nice road", "nice expressway", "nandi corridor", "bmic", "bmicapa")),
    ("metro_corridor", ("metro", "bmrcl", "namma metro", "metro pillar", "metro barricade", "viaduct", "station approach")),
    ("electrical_grid", ("bescom", "transformer", "electric pole", "power outage", "power cut", "live wire", "snapped wire", "sparking", "feeder", "short circuit", "high tension", "ht line", "lt line", "electricity")),
    ("water_pipeline", ("water leak", "leaking pipe", "water pipeline", "no water", "water supply", "burst pipe", "cauvery", "drinking water", "contaminated water", "bwssb")),
    ("sewerage_ugd", ("sewage", "sewer", "sanitary manhole", "manhole", "ugd", "underground drain", "sewage overflow", "foul smell")),
    ("stormwater_drain", ("stormwater", "storm water", "rajakaluve", "rainwater drain", "waterlogging", "flooding", "choked drain", "drain", "culvert")),
    ("bus_shelter", ("bus shelter", "bus stop", "bmtc", "ttmc", "bus stand", "bus bay", "passenger shelter")),
    ("state_highway", ("state highway", "kpwd", "krdcl", "pwd road")),
    ("bda_layout", ("bda layout", "arkavathy", "kempegowda layout", "bda complex", "bda flyover")),
    ("railway_crossing", ("railway", "level crossing", "railway gate", "railway underpass", "railway bridge")),
    ("solid_waste", ("garbage", "trash", "waste", "rubbish", "litter", "blackspot", "dumping", "bswml", "debris")),
    ("municipal_streetlight", ("streetlight", "street light", "street lamp", "led light", "flickering", "dark street")),
    ("municipal_road", ("pothole", "footpath", "sidewalk", "kerb", "median", "road damage", "guard rail", "asphalt")),
)


def _point_in_ring(longitude: float, latitude: float, ring: list) -> bool:
    if len(ring) < 3:
        return False
    inside = False
    previous = ring[-1]
    for current in ring:
        x1, y1 = previous[:2]
        x2, y2 = current[:2]
        if (y1 > latitude) != (y2 > latitude):
            crossing = (x2 - x1) * (latitude - y1) / (y2 - y1) + x1
            if longitude < crossing:
                inside = not inside
        previous = current
    return inside


def _contains(geometry: dict, longitude: float, latitude: float) -> bool:
    kind = geometry.get("type")
    coordinates = geometry.get("coordinates", [])
    polygons = [coordinates] if kind == "Polygon" else coordinates if kind == "MultiPolygon" else []
    for polygon in polygons:
        if not polygon or not _point_in_ring(longitude, latitude, polygon[0]):
            continue
        if not any(_point_in_ring(longitude, latitude, hole) for hole in polygon[1:]):
            return True
    return False


def _read_json(path: Path, label: str):
    if not path.is_file():
        return None, f"{label} file is unavailable: {path.name}"
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"{label} file could not be read: {exc}"


def _configured_boundaries() -> tuple[list[dict], Optional[dict], Optional[str], Optional[str]]:
    configured = os.getenv("CIVICFIX_BOUNDARIES_FILE", "").strip()
    if not configured:
        return [], None, None, None
    content, error = _read_json(Path(configured), "Configured Bengaluru boundary")
    if error:
        return [], None, None, error
    if not isinstance(content, dict) or content.get("type") != "FeatureCollection":
        return [], None, None, "Configured boundaries must be a GeoJSON FeatureCollection."
    features = content.get("features")
    if not isinstance(features, list):
        return [], None, None, "Configured GeoJSON boundaries must contain a features list."
    valid_features = [
        feature for feature in features
        if isinstance(feature, dict) and isinstance(feature.get("geometry"), dict)
    ]
    boundary_reference = {
        "title": content.get("source"),
        "url": content.get("source_url"),
        "verification": "verified_boundary_source" if content.get("boundary_verified") is True else "unverified_boundary_source",
        "last_verified_date": content.get("last_verified_date"),
        "used_for_match": False,
    }
    return (
        valid_features,
        boundary_reference if boundary_reference["title"] or boundary_reference["url"] else None,
        content.get("city_slug"),
        None,
    )


def _configured_rules() -> tuple[list[dict], Optional[str], Optional[str]]:
    configured = os.getenv("CIVICFIX_RESPONSIBILITY_RULES_FILE", "").strip()
    path = Path(configured) if configured else _DATA_DIR / "responsibility_mappings.json"
    content, error = _read_json(path, "Configured responsibility rules")
    if error:
        return [], None, error
    if not isinstance(content, dict) or not isinstance(content.get("rules"), list):
        return [], None, "Configured responsibility rules must contain a rules list."
    if any(not isinstance(rule, dict) for rule in content["rules"]):
        return [], None, "Each configured responsibility rule must be an object."
    return content["rules"], content.get("city_slug"), None


def _candidate_sources(category: str) -> list[dict]:
    sources = load_source_registry()
    if not sources:
        return []
    organizations = {
        "pothole": {"BBMP", "Karnataka State Remote Sensing Applications Centre"},
        "road_infrastructure": {"BBMP", "Karnataka State Remote Sensing Applications Centre"},
        "garbage": {"BBMP"},
        "streetlight": {"BBMP", "BESCOM"},
        "drainage": {"BBMP", "BWSSB"},
        "water_supply": {"BWSSB"},
        "other": {"BBMP"},
    }.get(category, set())
    return [
        {
            "organization": source["organization"],
            "title": source["title"],
            "url": source["url"],
            "verification": source["verification"],
            "scope": source["scope"],
            "used_for_match": False,
        }
        for source in sources
        if source.get("organization") in organizations
    ]


def _in_bengaluru_bbox(latitude: Optional[float], longitude: Optional[float]) -> bool:
    if latitude is None or longitude is None:
        return False
    return (
        _BENGALURU_BOUNDS["lat_min"] <= latitude <= _BENGALURU_BOUNDS["lat_max"]
        and _BENGALURU_BOUNDS["lon_min"] <= longitude <= _BENGALURU_BOUNDS["lon_max"]
    )


def _bengaluru_locality_tokens() -> set[str]:
    tokens = {"bengaluru", "bangalore"}
    for entry in GAZETTEER:
        tokens.add(entry["name"].lower())
        for alias in entry.get("aliases", []):
            if len(alias.strip()) >= 4:
                tokens.add(alias.strip().lower())
    for auth in load_authorities():
        for place in auth.get("corridors_and_localities", []):
            if len(place.strip()) >= 4:
                tokens.add(place.strip().lower())
    return tokens


def _matches_bengaluru_locality(text: Optional[str]) -> bool:
    if not text:
        return False
    low = text.lower()
    if "simulated bengaluru sample" in low:
        return False
    for token in _bengaluru_locality_tokens():
        if re.search(rf"\b{re.escape(token)}\b", low):
            return True
    return False


def infer_infrastructure_type(
    category: str,
    description: Optional[str] = None,
    location: Optional[str] = None,
    explicit_type: Optional[str] = None,
) -> Optional[str]:
    if explicit_type and explicit_type.strip():
        return explicit_type.strip()
    combined = " ".join(part for part in (description or "", location or "") if part).lower()
    if combined:
        for infra_type, keywords in _INFRASTRUCTURE_RULES:
            if any(keyword in combined for keyword in keywords):
                return infra_type
    return {
        "pothole": "municipal_road",
        "road_infrastructure": "municipal_road",
        "garbage": "solid_waste",
        "streetlight": "municipal_streetlight",
        "drainage": "stormwater_drain",
        "water_supply": "water_pipeline",
    }.get(category)


def _score_authority_records(
    *,
    category: str,
    description: Optional[str],
    location: Optional[str],
    infrastructure_type: Optional[str],
    live_research: bool = False,
) -> list[tuple[float, dict, list[str]]]:
    authorities = (
        research_authorities(live_web=True) if live_research else load_authorities()
    )
    text = " ".join(part for part in (description or "", location or "") if part).lower()
    loc_text = (location or "").lower()
    scored: list[tuple[float, dict, list[str]]] = []

    for record in authorities:
        score = 0.0
        reasons: list[str] = []

        if category in record.get("responsibility_categories", []):
            score += 0.25
            reasons.append(f"handles '{category.replace('_', ' ')}' category")

        if infrastructure_type and infrastructure_type in record.get("infrastructure_types", []):
            score += 0.42
            reasons.append(f"responsible for '{infrastructure_type.replace('_', ' ')}' infrastructure")

        matched_keywords = [
            kw for kw in record.get("keywords", [])
            if kw.lower() in text
        ]
        if matched_keywords:
            kw_bonus = min(0.30, 0.14 + 0.06 * len(matched_keywords))
            score += kw_bonus
            reasons.append(f"text matches domain signals ({', '.join(matched_keywords[:3])})")

        matched_corridors = [
            corridor for corridor in record.get("corridors_and_localities", [])
            if corridor.lower() in text or corridor.lower() in loc_text
        ]
        if matched_corridors and (matched_keywords or infrastructure_type in record.get("infrastructure_types", [])):
            score += 0.08
            reasons.append(f"corridor/locality context ({', '.join(matched_corridors[:2])})")

        if score >= 0.25:
            scored.append((min(0.88, round(score, 2)), record, reasons))

    scored.sort(key=lambda item: (item[0], item[1].get("organization_type") == "municipal"), reverse=True)
    return scored


def _sources_from_record(record: dict, *, used_for_match: bool) -> list[dict]:
    sources: list[dict] = []
    live = record.get("live_retrieval") or {}
    if record.get("source_title") or record.get("source_url"):
        sources.append({
            "organization": record.get("short_name") or record.get("organization_name"),
            "title": record.get("source_title"),
            "url": record.get("source_url"),
            "verification": live.get("retrieval_mode") or record.get("verification_status", "official_catalog_verified"),
            "last_verified_date": record.get("last_checked_date"),
            "used_for_match": used_for_match,
            "scope": record.get("geographic_jurisdiction"),
        })
    for extra in record.get("additional_sources", []):
        if isinstance(extra, dict):
            sources.append({
                "organization": record.get("short_name") or record.get("organization_name"),
                "title": extra.get("title"),
                "url": extra.get("url"),
                "verification": extra.get("verification", "official_portal_verified"),
                "last_verified_date": record.get("last_checked_date"),
                "used_for_match": used_for_match,
            })
    return sources


def _format_alternatives(scored: list[tuple[float, dict, list[str]]], exclude_id: Optional[str]) -> list[dict]:
    alternatives: list[dict] = []
    for score, record, reasons in scored:
        if record.get("id") == exclude_id:
            continue
        if len(alternatives) >= 3:
            break
        alternatives.append({
            "organization": record.get("organization_name"),
            "short_name": record.get("short_name"),
            "department": record.get("department"),
            "confidence": score,
            "reason": "; ".join(reasons).capitalize() if reasons else "Secondary category overlap.",
            "official_contact": record.get("official_contact"),
            "source_url": record.get("source_url"),
            "source_title": record.get("source_title"),
            "verification_status": record.get("verification_status"),
            "last_checked_date": record.get("last_checked_date"),
        })
    return alternatives


def _base_result(
    latitude: Optional[float],
    longitude: Optional[float],
    location: Optional[str],
    category: str,
    city_slug: str,
    infrastructure_type: Optional[str] = None,
) -> dict:
    profile = CITY_PROFILES[city_slug]
    missing_location = latitude is None and not (location and location.strip())
    return {
        "city_scope": {
            "slug": city_slug,
            "name": profile["name"],
            "state": profile["state"],
            "verified": False,
        },
        "detected_location": {
            "latitude": latitude,
            "longitude": longitude,
            "label": location,
        },
        "infrastructure_type": infrastructure_type,
        "responsible_organization": None,
        "suggested_authority": None,
        "department": None,
        "suggested_department": None,
        "geographic_jurisdiction": None,
        "ward": None,
        "zone": None,
        "service_area": None,
        "local_office": None,
        "supervising_authority": None,
        "official_contact": None,
        "official": None,
        "reason": (
            "Location coordinates or a recognizable Bengaluru locality are required to identify responsibility."
            if missing_location
            else "No verified Bengaluru jurisdiction and asset-ownership mapping is available."
        ),
        "confidence": None,
        "status": "insufficient_location_data" if latitude is None else "needs_manual_review",
        "verification_status": "Insufficient information" if latitude is None else "Needs manual review",
        "data_source": "CivicFix assessment: no verified Bengaluru boundary or asset-owner record is configured.",
        "source_reference": _candidate_sources(category),
        "alternative_authorities": [],
        "last_verified_date": None,
        "manual_review_required": True,
        "simulated": False,
        "decision": None,
        "decision_reason": None,
        "authority_coordination": {
            "status": "not_contacted",
            "updated_at": None,
            "note": None,
            "simulated": False,
        },
    }


def assess_responsibility(
    latitude: Optional[float],
    longitude: Optional[float],
    category: str,
    location: Optional[str] = None,
    demo: bool = False,
    city_slug: str = DEFAULT_CITY_SLUG,
    description: Optional[str] = None,
    infrastructure_type: Optional[str] = None,
    live_research: bool = False,
) -> dict:
    if city_slug not in CITY_PROFILES:
        raise ValueError(f"Unsupported responsibility city '{city_slug}'.")
    if (latitude is None) != (longitude is None):
        raise ValueError("Coordinates must include both latitude and longitude.")
    if latitude is not None and not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("The supplied location coordinates are invalid.")

    detected_infra = infer_infrastructure_type(category, description, location, infrastructure_type)
    result = _base_result(latitude, longitude, location, category, city_slug, detected_infra)

    in_bengaluru = _in_bengaluru_bbox(latitude, longitude) or _matches_bengaluru_locality(
        " ".join(part for part in (location or "", description or "") if part)
    )

    if demo:
        is_demo_sample = bool(location and "simulated bengaluru sample" in location.casefold())
        in_sample_area = (
            city_slug == "bengaluru"
            and (in_bengaluru or is_demo_sample)
        )
        return _demo_result(
            result,
            category=category,
            description=description,
            location=location,
            infrastructure_type=detected_infra,
            in_sample_area=in_sample_area,
            live_research=live_research,
        )

    if latitude is None and not in_bengaluru:
        return result

    boundaries, boundary_reference, boundary_city, boundary_error = _configured_boundaries()
    boundary_source = boundary_reference.get("title") if boundary_reference else None
    rules, rules_city, rules_error = _configured_rules()
    matched_feature = (
        next(
            (
                feature for feature in boundaries
                if (
                    (
                        (feature.get("properties") or {}).get("city_slug")
                        or (feature.get("properties") or {}).get("city")
                        or boundary_city
                    )
                    and str(
                        (feature.get("properties") or {}).get("city_slug")
                        or (feature.get("properties") or {}).get("city")
                        or boundary_city
                    ).casefold() == city_slug
                    and _contains(feature["geometry"], longitude, latitude)
                )
            ),
            None,
        )
        if latitude is not None and longitude is not None
        else None
    )

    if matched_feature:
        properties = matched_feature.get("properties") or {}
        matched_city = (
            properties.get("city_slug")
            or properties.get("city")
            or boundary_city
        )
        if matched_city and str(matched_city).casefold() == city_slug:
            feature_source = properties.get("source")
            feature_source_url = properties.get("source_url")
            feature_boundary_verified = (
                properties.get("boundary_verified") is True
                and bool(feature_source or feature_source_url)
            )
            collection_boundary_verified = bool(
                boundary_city
                and boundary_reference
                and boundary_reference.get("verification") == "verified_boundary_source"
            )
            boundary_verified = feature_boundary_verified or collection_boundary_verified
            result["city_scope"]["verified"] = bool(boundary_verified)
            result["geographic_jurisdiction"] = (
                properties.get("jurisdiction")
                or properties.get("municipality")
                or f"{CITY_PROFILES[city_slug]['name']}, {CITY_PROFILES[city_slug]['state']}"
            )
            result["ward"] = properties.get("ward") or properties.get("ward_name")
            result["zone"] = properties.get("zone") or properties.get("zone_name")
            result["service_area"] = properties.get("service_area") or properties.get("subdivision")
            if boundary_reference:
                result["source_reference"] = [{
                    **boundary_reference,
                    "organization": "Boundary publisher",
                    "used_for_match": collection_boundary_verified,
                }]
                result["data_source"] = boundary_source
                result["last_verified_date"] = boundary_reference.get("last_verified_date")
            if feature_source or feature_source_url:
                result["source_reference"].append({
                    "organization": properties.get("source_organization") or "Boundary publisher",
                    "title": feature_source,
                    "url": feature_source_url,
                    "verification": "verified_boundary_source" if feature_boundary_verified else "unverified_boundary_source",
                    "last_verified_date": properties.get("last_verified_date"),
                    "used_for_match": feature_boundary_verified,
                })
                result["data_source"] = feature_source or boundary_source
                if properties.get("last_verified_date"):
                    result["last_verified_date"] = properties["last_verified_date"]

            for rule in rules:
                rule_city = rule.get("city_slug") or rules_city
                if not rule_city or str(rule_city).casefold() != city_slug:
                    continue
                if rule.get("category") not in {category, "*"}:
                    continue
                if rule.get("ward") and rule["ward"] != result["ward"]:
                    continue
                if rule.get("zone") and rule["zone"] != result["zone"]:
                    continue
                if (
                    rule.get("service_area")
                    and result["service_area"]
                    and rule["service_area"] != result["service_area"]
                ):
                    continue
                organization = rule.get("organization") or rule.get("authority")
                department = rule.get("department")
                source = rule.get("source")
                if not organization or not department or not source:
                    continue
                ownership_verified = rule.get("ownership_verified") is True
                match_verified = ownership_verified and bool(boundary_verified)
                office = rule.get("local_office") or rule.get("office")
                office_source = rule.get("office_source")
                if office and not office_source:
                    office = None
                official = None
                if (
                    rule.get("official_verified") is True
                    and rule.get("official_source")
                    and (rule.get("official_name") or rule.get("official_designation"))
                ):
                    official = {
                        "name": rule.get("official_name"),
                        "designation": rule.get("official_designation"),
                        "source": rule["official_source"],
                    }
                result.update({
                    "responsible_organization": organization,
                    "suggested_authority": organization,
                    "department": department,
                    "suggested_department": department,
                    "local_office": office,
                    "official_contact": rule.get("official_contact") if rule.get("contact_source") else None,
                    "official": official,
                    "supervising_authority": (
                        rule.get("supervising_authority")
                        if rule.get("supervising_authority_source")
                        else None
                    ),
                    "reason": rule.get("reason") or "Configured category, jurisdiction and asset-ownership rule.",
                    "confidence": 1.0 if match_verified else 0.65,
                    "status": "verified" if match_verified else "probable_match",
                    "verification_status": "Verified" if match_verified else "Probable match",
                    "data_source": source,
                    "source_reference": [
                        *result["source_reference"],
                        {
                            "organization": organization,
                            "title": source,
                            "url": rule.get("source_url"),
                            "verification": "asset_ownership_verified" if ownership_verified else "unverified_for_match",
                            "last_verified_date": rule.get("last_verified_date"),
                            "used_for_match": match_verified,
                        },
                    ],
                    "last_verified_date": rule.get("last_verified_date"),
                    "manual_review_required": not match_verified,
                })
                if office and office_source:
                    result["source_reference"].append({
                        "organization": organization,
                        "title": office_source,
                        "url": rule.get("office_source_url"),
                        "verification": "verified_office_source",
                        "last_verified_date": rule.get("last_verified_date"),
                        "used_for_match": True,
                    })
                supervisor = result["supervising_authority"]
                if supervisor:
                    result["source_reference"].append({
                        "organization": supervisor,
                        "title": rule.get("supervising_authority_source"),
                        "url": rule.get("supervising_authority_source_url"),
                        "verification": "verified_supervisory_source",
                        "last_verified_date": rule.get("last_verified_date"),
                        "used_for_match": True,
                    })
                if official:
                    result["source_reference"].append({
                        "organization": organization,
                        "title": official["source"],
                        "url": rule.get("official_source_url"),
                        "verification": "verified_official_source",
                        "last_verified_date": rule.get("last_verified_date"),
                        "used_for_match": True,
                    })
                if result["service_area"] is None:
                    result["service_area"] = rule.get("service_area")
                if result["geographic_jurisdiction"] is None:
                    result["geographic_jurisdiction"] = rule.get("jurisdiction")
                break
            else:
                result["reason"] = "Bengaluru jurisdiction matched, but no category-specific asset-ownership rule matched."
        else:
            result["reason"] = "Coordinates matched a boundary without a verified Bengaluru city identifier."
            result["data_source"] = boundary_source or result["data_source"]
    elif boundaries:
        result["reason"] = "No matching Bengaluru boundary record covers the submitted coordinates."
        result["data_source"] = boundary_source or result["data_source"]
    elif in_bengaluru:
        is_demo_marker = bool(location and "simulated bengaluru sample" in location.casefold())
        has_domain_context = bool((description and description.strip()) or infrastructure_type or (_matches_bengaluru_locality(location) and not is_demo_marker))
        scored = _score_authority_records(
            category=category,
            description=description,
            location=location,
            infrastructure_type=detected_infra,
            live_research=live_research,
        )
        if has_domain_context and scored:
            top_score, top_record, top_reasons = scored[0]
            result.update({
                "responsible_organization": top_record["organization_name"],
                "suggested_authority": top_record["organization_name"],
                "department": top_record["department"],
                "suggested_department": top_record["department"],
                "geographic_jurisdiction": top_record.get("geographic_jurisdiction"),
                "local_office": top_record.get("office_or_subdivision"),
                "official_contact": top_record.get("official_contact"),
                "reason": (
                    f"Probable Bengaluru authority match ({'; '.join(top_reasons)}). "
                    "Complaint-specific ward/subdivision boundary and asset-ownership records are not verified automatically; "
                    "Admin review is required before official assignment."
                ),
                "confidence": top_score,
                "status": "probable_match",
                "verification_status": "Probable match",
                "data_source": top_record.get("source_title") or "Bengaluru Authority Knowledge Base",
                "source_reference": _sources_from_record(top_record, used_for_match=True),
                "alternative_authorities": _format_alternatives(scored, top_record.get("id")),
                "last_verified_date": top_record.get("last_checked_date"),
                "manual_review_required": True,
            })
        elif scored:
            result["alternative_authorities"] = _format_alternatives(scored, None)

    if boundary_error or rules_error:
        result["reason"] = " ".join(
            part for part in (result["reason"], boundary_error, rules_error) if part
        )
    return result


def _demo_result(
    result: dict,
    *,
    category: str,
    description: Optional[str],
    location: Optional[str],
    infrastructure_type: Optional[str],
    in_sample_area: bool,
    live_research: bool = False,
) -> dict:
    result["simulated"] = True
    result["authority_coordination"] = {
        "status": "not_contacted",
        "updated_at": None,
        "note": "Simulated guest demo — no real government authority is contacted.",
        "simulated": True,
    }
    if not in_sample_area:
        result["data_source"] = "CivicFix isolated guest-demo mappings (simulated; not official data)"
        result["source_reference"] = [{
            "organization": "CivicFix demo",
            "title": "Simulated guest-demo rule",
            "url": None,
            "verification": "simulated",
            "used_for_match": False,
        }]
        result["status"] = (
            "needs_manual_review"
            if result["detected_location"]["latitude"] is not None
            else "insufficient_location_data"
        )
        result["verification_status"] = (
            "Needs manual review"
            if result["detected_location"]["latitude"] is not None
            else "Insufficient information"
        )
        result["reason"] = "Outside the clearly labelled simulated Bengaluru demo sample area."
        return result

    scored = _score_authority_records(
        category=category,
        description=description,
        location=location,
        infrastructure_type=infrastructure_type,
        live_research=live_research,
    )

    is_generic_sample_pothole = (
        category == "pothole"
        and (
            not scored
            or scored[0][1].get("id") == "bbmp-gba-roads"
        )
    )
    if is_generic_sample_pothole:
        top_record = scored[0][1] if scored else None
        organization = "Simulated BBMP Civic Works Authority"
        dept = "Pothole Response"
        top_reasons = scored[0][2] if scored else ["simulated pothole category rule"]
        top_conf = scored[0][0] if scored else 0.7
    elif scored:
        top_conf, top_record, top_reasons = scored[0]
        short = top_record.get("short_name") or top_record.get("organization_name")
        organization = f"Simulated {short} Authority"
        dept = top_record.get("department") or department_for_category(category)
    else:
        top_record = None
        organization = "Simulated BBMP Civic Works Authority"
        dept = department_for_category(category)
        top_reasons = [f"simulated rule for {category.replace('_', ' ')}"]
        top_conf = 0.65

    kb_sources = _sources_from_record(top_record, used_for_match=False) if top_record else []
    result.update({
        "city_scope": {
            "slug": "bengaluru",
            "name": "Bengaluru",
            "state": "Karnataka",
            "verified": False,
        },
        "responsible_organization": organization,
        "suggested_authority": organization,
        "local_office": top_record.get("office_or_subdivision") if top_record else None,
        "official_contact": top_record.get("official_contact") if top_record else None,
        "supervising_authority": None,
        "official": None,
        "department": dept,
        "suggested_department": dept,
        "geographic_jurisdiction": (
            top_record.get("geographic_jurisdiction")
            if top_record
            else "Simulated Bengaluru demo jurisdiction"
        ),
        "ward": "Simulated Ward 01",
        "zone": "Simulated Bengaluru Demo Zone",
        "reason": (
            f"Simulated assessment ({'; '.join(top_reasons)}). "
            "Official portal links are from the Bengaluru Authority Knowledge Base, while this complaint assignment is a simulated demo match."
        ),
        "confidence": top_conf,
        "status": "probable_match",
        "verification_status": "Probable match (simulated)",
        "data_source": "CivicFix simulated demo assessment + Bengaluru Authority Knowledge Base",
        "source_reference": [
            {
                "organization": "CivicFix demo",
                "title": "Simulated guest-demo assessment (fictional complaint data)",
                "url": None,
                "verification": "simulated",
                "used_for_match": False,
            },
            *kb_sources,
        ],
        "alternative_authorities": _format_alternatives(scored, top_record.get("id") if top_record else None),
        "last_verified_date": top_record.get("last_checked_date") if top_record else None,
        "manual_review_required": True,
    })
    return result


def responsibility_matches_department(result: dict, department: Optional[str]) -> bool:
    suggested = result.get("department") or result.get("suggested_department")
    return bool(suggested and department and suggested.casefold() == department.casefold())
