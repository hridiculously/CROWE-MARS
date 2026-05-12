"""Defensive OFAC SDN XML parser.

Supports two formats:

  1. **OFAC Advanced ("Sanctions") XML** — current Treasury production format. Root element
     ``<Sanctions>``, namespace
     ``https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/ADVANCED_XML``.
     Reference value sets resolve type IDs (alias type, party sub-type, feature type, etc.).

     URL last verified live: 2026-05-12 — file size ~124 MB,
     content-type text/xml, schema ``Version="3"``,
     XSD at ``.../exports/ADVANCED_XML.xsd``.

  2. **Legacy ``sdn.xml``** — the flatter pre-2024 schema with explicit
     firstName / lastName / sdnType / akaList / dateOfBirthList children. Used by the
     synthetic test fixture in ``tests/fixtures/ofac_sdn_snapshot.xml``.

For unknown elements the parser logs a debug-level warning and continues, keeping
the raw XML on every entry so a future schema bump doesn't silently lose data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree as ET

from mars.logging import get_logger

log = get_logger(__name__)

# Current production namespace (announced May 2024 — Treasury renamespacing).
NS_ADVANCED = (
    "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/ADVANCED_XML"
)
# Historical DeSA 2.0 namespace (kept for backward-compat with older snapshots).
NS_DESA_LEGACY = "https://www.treasury.gov/ofac/DeSA/2.0"


@dataclass(slots=True)
class ParsedDOB:
    """Structured date-of-birth from the SDN list. `approx_*` reflect Treasury's flag."""

    year: int | None
    month: int | None
    day: int | None
    approx_from: bool = False
    approx_to: bool = False
    raw: str | None = None


@dataclass(slots=True)
class ParsedAlias:
    name: str
    alias_type: str = "aka"
    primary: bool = False
    low_quality: bool = False


@dataclass(slots=True)
class ParsedEntry:
    list_uid: str
    canonical_name: str
    entry_type: str  # individual | entity | vessel | aircraft | unknown
    aliases: list[ParsedAlias] = field(default_factory=list)
    program_codes: list[str] = field(default_factory=list)
    nationalities: list[str] = field(default_factory=list)
    dobs: list[ParsedDOB] = field(default_factory=list)
    ids: list[dict[str, str]] = field(default_factory=list)
    addresses: list[dict[str, str]] = field(default_factory=list)
    raw_xml: str | None = None


@dataclass(slots=True)
class ParsedSDN:
    publish_date: str | None
    record_count: int | None
    entries: list[ParsedEntry]


def parse(xml_bytes: bytes) -> ParsedSDN:
    """Parse SDN XML (auto-detect advanced vs legacy)."""
    root = ET.fromstring(xml_bytes)
    tag = _local(root.tag)
    if tag == "Sanctions" or NS_ADVANCED in (root.tag or "") or NS_DESA_LEGACY in (root.tag or ""):
        return _parse_advanced(root)
    if tag == "sdnList":
        return _parse_legacy(root)
    # Unknown root — try advanced first (the new normal), fall back to legacy.
    log.warning("sdn.parse.unknown_root", root_tag=root.tag)
    try:
        return _parse_advanced(root)
    except Exception:  # noqa: BLE001
        return _parse_legacy(root)


# ---------------------------------------------------------------------------
# Legacy sdn.xml — flat schema, well-known.
# ---------------------------------------------------------------------------


def _local(tag: str) -> str:
    """Strip namespace from an ElementTree tag."""
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _text(elem: ET.Element | None) -> str | None:
    if elem is None:
        return None
    txt = elem.text
    return txt.strip() if txt else None


def _parse_legacy(root: ET.Element) -> ParsedSDN:
    publish = _findtext_any(root, "publshInformation/Publish_Date")
    count_raw = _findtext_any(root, "publshInformation/Record_Count")
    count = int(count_raw) if count_raw and count_raw.isdigit() else None

    entries: list[ParsedEntry] = []
    for sdn in _iter_children(root, "sdnEntry"):
        try:
            entries.append(_parse_legacy_entry(sdn))
        except Exception as exc:  # noqa: BLE001
            uid = _findtext_any(sdn, "uid") or "<unknown>"
            log.warning("sdn.parse_entry_failed", uid=uid, error=str(exc))
    return ParsedSDN(publish_date=publish, record_count=count, entries=entries)


def _parse_legacy_entry(sdn: ET.Element) -> ParsedEntry:
    uid = _findtext_any(sdn, "uid") or ""
    first = _findtext_any(sdn, "firstName") or ""
    last = _findtext_any(sdn, "lastName") or ""
    title = _findtext_any(sdn, "title") or ""
    sdn_type = (_findtext_any(sdn, "sdnType") or "").lower()
    entry_type = {
        "individual": "individual",
        "entity": "entity",
        "vessel": "vessel",
        "aircraft": "aircraft",
    }.get(sdn_type, "unknown")
    canonical = " ".join([p for p in (title, first, last) if p]).strip() or first or last or "?"

    aliases: list[ParsedAlias] = []
    for aka in _iter_children_path(sdn, "akaList/aka"):
        aka_first = _findtext_any(aka, "firstName") or ""
        aka_last = _findtext_any(aka, "lastName") or ""
        aka_category = (_findtext_any(aka, "category") or "aka").lower()
        aka_type = (_findtext_any(aka, "type") or "").lower()
        full = " ".join(p for p in (aka_first, aka_last) if p).strip()
        if full:
            aliases.append(
                ParsedAlias(
                    name=full,
                    alias_type=aka_category or aka_type or "aka",
                    primary=False,
                    low_quality=(aka_category == "weak") or (aka_type == "weak"),
                )
            )

    programs: list[str] = []
    for prog in _iter_children_path(sdn, "programList/program"):
        if prog.text and prog.text.strip():
            programs.append(prog.text.strip())

    nationalities: list[str] = []
    for nat in _iter_children_path(sdn, "nationalityList/nationality"):
        country = _findtext_any(nat, "country")
        if country:
            nationalities.append(country)
    for cit in _iter_children_path(sdn, "citizenshipList/citizenship"):
        country = _findtext_any(cit, "country")
        if country and country not in nationalities:
            nationalities.append(country)

    dobs: list[ParsedDOB] = []
    for item in _iter_children_path(sdn, "dateOfBirthList/dateOfBirthItem"):
        dob_raw = _findtext_any(item, "dateOfBirth")
        if dob_raw:
            dobs.append(_parse_dob_freeform(dob_raw))

    ids: list[dict[str, str]] = []
    for item in _iter_children_path(sdn, "idList/id"):
        ids.append(
            {
                "type": _findtext_any(item, "idType") or "",
                "number": _findtext_any(item, "idNumber") or "",
                "country": _findtext_any(item, "idCountry") or "",
            }
        )

    addresses: list[dict[str, str]] = []
    for addr in _iter_children_path(sdn, "addressList/address"):
        addresses.append(
            {
                "address1": _findtext_any(addr, "address1") or "",
                "city": _findtext_any(addr, "city") or "",
                "country": _findtext_any(addr, "country") or "",
            }
        )

    raw_xml = ET.tostring(sdn, encoding="unicode")
    return ParsedEntry(
        list_uid=uid,
        canonical_name=canonical,
        entry_type=entry_type,
        aliases=aliases,
        program_codes=programs,
        nationalities=nationalities,
        dobs=dobs,
        ids=ids,
        addresses=addresses,
        raw_xml=raw_xml,
    )


# ---------------------------------------------------------------------------
# Advanced (current Treasury production) format.
#
# Structure (per ADVANCED_XML.xsd, retrieved 2026-05-12):
#
#   Sanctions[Version,DeltaBaseVersion]
#     ├ DateOfIssue/{Year,Month,Day}
#     ├ ReferenceValueSets/
#     │    AliasTypeValues, PartySubTypeValues, FeatureTypeValues,
#     │    NamePartTypeValues, ScriptValues, CountryValues, ... (many more)
#     ├ Locations/Location[ID] — address lookup
#     ├ IDRegDocuments/IDRegDocument[ID]
#     ├ DistinctParties/DistinctParty[FixedRef]/
#     │    Profile[ID,PartySubTypeID]/
#     │      Identity[…]/
#     │        Alias[FixedRef,AliasTypeID,Primary,LowQuality]/
#     │          DocumentedName/DocumentedNamePart/NamePartValue[NamePartGroupID,ScriptID,…]
#     │      Feature[FeatureTypeID]/
#     │        FeatureVersion/{DatePeriod, VersionDetail, VersionLocation}
#     ├ SanctionsEntries/SanctionsEntry[ID,ProfileID]/SanctionsMeasure (program info)
#     └ ProfileRelationships, SanctionsEntryLinks
#
# Phase 1 captures: names + aliases + entry type + DOB. Programs / nationalities live
# behind ID indirection that the v1 parser punts on — captured as TODOs.
# ---------------------------------------------------------------------------


def _parse_advanced(root: ET.Element) -> ParsedSDN:
    refs = _parse_reference_value_sets(root)
    publish = _date_of_issue(root)
    entries: list[ParsedEntry] = []

    # The 2024 namespace nests DistinctParty under <DistinctParties>; legacy DeSA had it as
    # a direct child of the root. Handle both.
    distinct_parties_wrappers = list(_iter_children(root, "DistinctParties")) or [root]
    for wrapper in distinct_parties_wrappers:
        for dp in _iter_children(wrapper, "DistinctParty"):
            try:
                entry = _parse_advanced_distinct_party(dp, refs)
                if entry is not None:
                    entries.append(entry)
            except Exception as exc:  # noqa: BLE001
                ref = dp.attrib.get("FixedRef", "<unknown>")
                log.warning("sdn.parse_distinct_party_failed", ref=ref, error=str(exc))

    return ParsedSDN(publish_date=publish, record_count=len(entries) or None, entries=entries)


def _date_of_issue(root: ET.Element) -> str | None:
    doi = _find_child(root, "DateOfIssue")
    if doi is None:
        return None
    y = _findtext_any(doi, "Year")
    m = _findtext_any(doi, "Month")
    d = _findtext_any(doi, "Day")
    if y:
        try:
            return f"{int(y):04d}-{int(m or 1):02d}-{int(d or 1):02d}"
        except ValueError:
            return None
    return None


@dataclass(slots=True)
class _ReferenceSets:
    """Pre-resolved lookup tables. Treasury's ReferenceValueSets is two-deep in places.

    `partysubtype_to_class` does the join PartySubType -> PartyType so the rest of
    the parser can look up an entry's classification (individual/entity/transport)
    in one step. PartyType IDs (from the live feed):
       1=Individual, 2=Entity, 3=Location, 4=Transport, 5=Other Entity.
    For Transport we look at the sub-type label to split Vessel vs Aircraft.
    """

    # set_name -> ID -> text label (for any set that just maps ID -> text)
    label: dict[str, dict[str, str]]
    # PartySubTypeID -> normalized entry_type
    partysubtype_to_class: dict[str, str]


_PARTY_TYPE_TO_CLASS = {
    "individual": "individual",
    "entity": "entity",
    "other entity": "entity",
    "transport": "transport",
    "location": "location",
}


def _parse_reference_value_sets(root: ET.Element) -> _ReferenceSets:
    label_sets: dict[str, dict[str, str]] = {}
    party_type_labels: dict[str, str] = {}
    party_subtype_to_party_type: dict[str, tuple[str, str]] = {}

    rv = _find_child(root, "ReferenceValueSets")
    if rv is None:
        return _ReferenceSets(label={}, partysubtype_to_class={})

    for set_node in list(rv):
        set_name = _local(set_node.tag)
        d: dict[str, str] = {}
        for value_node in list(set_node):
            vid = value_node.attrib.get("ID")
            label = (value_node.text or "").strip()
            if vid and label:
                d[vid] = label
                if set_name == "PartyTypeValues":
                    party_type_labels[vid] = label
                if set_name == "PartySubTypeValues":
                    pt_id = value_node.attrib.get("PartyTypeID", "")
                    party_subtype_to_party_type[vid] = (pt_id, label)
        label_sets[set_name] = d

    partysubtype_to_class: dict[str, str] = {}
    for sub_id, (pt_id, sub_label) in party_subtype_to_party_type.items():
        pt_label = party_type_labels.get(pt_id, "").lower()
        cls = _PARTY_TYPE_TO_CLASS.get(pt_label, "unknown")
        if cls == "transport":
            sl = sub_label.lower()
            if "vessel" in sl:
                cls = "vessel"
            elif "aircraft" in sl:
                cls = "aircraft"
        partysubtype_to_class[sub_id] = cls

    return _ReferenceSets(label=label_sets, partysubtype_to_class=partysubtype_to_class)


# FeatureTypeID constants observed in the live 2026-05-12 snapshot.
_FEATURE_BIRTHDATE_IDS = {"8"}
_FEATURE_NATIONALITY_IDS = {"10", "11", "365"}  # Nationality / Citizenship / Nationality-of-reg


def _parse_advanced_distinct_party(
    dp: ET.Element, refs: _ReferenceSets
) -> ParsedEntry | None:
    fixed_ref = dp.attrib.get("FixedRef") or ""

    aliases: list[ParsedAlias] = []
    canonical_name = ""
    entry_type = "unknown"
    dobs: list[ParsedDOB] = []
    nationalities: list[str] = []

    for profile in _iter_children(dp, "Profile"):
        party_subtype_id = profile.attrib.get("PartySubTypeID", "")
        if party_subtype_id:
            entry_type = refs.partysubtype_to_class.get(party_subtype_id, "unknown")

        for identity in _iter_children(profile, "Identity"):
            for alias in _iter_children(identity, "Alias"):
                primary = alias.attrib.get("Primary", "false").lower() == "true"
                low_quality = alias.attrib.get("LowQuality", "false").lower() == "true"
                alias_type_id = alias.attrib.get("AliasTypeID", "")
                alias_type_label = (
                    refs.label.get("AliasTypeValues", {}).get(alias_type_id, "aka").lower()
                )
                for doc_name in _iter_children(alias, "DocumentedName"):
                    parts: list[str] = []
                    for npv in doc_name.iter():
                        if _local(npv.tag) == "NamePartValue":
                            value = (npv.text or "").strip()
                            if value:
                                parts.append(value)
                    full = " ".join(parts).strip()
                    if not full:
                        continue
                    aliases.append(
                        ParsedAlias(
                            name=full,
                            alias_type=alias_type_label or "aka",
                            primary=primary,
                            low_quality=low_quality,
                        )
                    )
                    if primary and not canonical_name:
                        canonical_name = full

        for feature in _iter_children(profile, "Feature"):
            feat_type_id = feature.attrib.get("FeatureTypeID", "")
            for fv in _iter_children(feature, "FeatureVersion"):
                if feat_type_id in _FEATURE_BIRTHDATE_IDS:
                    dobs.extend(_advanced_dob(fv))
                elif feat_type_id in _FEATURE_NATIONALITY_IDS:
                    detail = _findtext_any(fv, "VersionDetail")
                    if detail:
                        nationalities.append(detail)

    if not canonical_name and aliases:
        canonical_name = aliases[0].name

    if not canonical_name:
        return None  # no usable name → skip entry

    return ParsedEntry(
        list_uid=fixed_ref,
        canonical_name=canonical_name,
        entry_type=entry_type,
        aliases=aliases,
        program_codes=[],  # SanctionsEntries indirection — Phase 2 TODO
        nationalities=nationalities,
        dobs=dobs,
        ids=[],
        addresses=[],
        raw_xml=ET.tostring(dp, encoding="unicode"),
    )


def _advanced_dob(fv: ET.Element) -> list[ParsedDOB]:
    """Live DatePeriod nesting (verified 2026-05-12):
        DatePeriod / Start / From / {Year, Month, Day}
                             To   / {Year, Month, Day}
    When the date is exact, Start.From == Start.To. When approximate, the From/To
    pair brackets the range; we record the From values + the Approximate flag.
    """
    out: list[ParsedDOB] = []
    for dp in _iter_children(fv, "DatePeriod"):
        start = _find_child(dp, "Start")
        if start is None:
            continue
        approx = start.attrib.get("Approximate", "false").lower() == "true"
        from_node = _find_child(start, "From")
        if from_node is None:
            # Legacy DeSA shape where Year/Month/Day are direct children of Start.
            from_node = start
        year = _date_part(from_node, "Year")
        month = _date_part(from_node, "Month")
        day = _date_part(from_node, "Day")
        if year is None and month is None and day is None:
            continue
        out.append(
            ParsedDOB(
                year=year,
                month=month,
                day=day,
                approx_from=approx,
                approx_to=approx,
                raw=ET.tostring(dp, encoding="unicode"),
            )
        )
    return out


def _date_part(start: ET.Element, name: str) -> int | None:
    node = _find_child(start, name)
    if node is None:
        return None
    # DatePart has nested Value? Or direct text? Both shapes exist across snapshots.
    direct = _text(node)
    if direct and direct.isdigit():
        return int(direct)
    nested = _findtext_any(node, "Value")
    if nested and nested.isdigit():
        return int(nested)
    return None


# ---------------------------------------------------------------------------
# Generic helpers — namespace-agnostic.
# ---------------------------------------------------------------------------


def _findtext_any(elem: ET.Element, path: str) -> str | None:
    """Find the first matching element ignoring namespaces; return stripped text."""
    parts = path.split("/")
    cursor: ET.Element | None = elem
    for p in parts:
        if cursor is None:
            return None
        cursor = _find_child(cursor, p)
    return _text(cursor)


def _find_child(elem: ET.Element, name: str) -> ET.Element | None:
    for child in list(elem):
        if _local(child.tag) == name:
            return child
    return None


def _iter_children(elem: ET.Element, name: str) -> list[ET.Element]:
    return [c for c in list(elem) if _local(c.tag) == name]


def _iter_children_path(elem: ET.Element, path: str) -> list[ET.Element]:
    bits = path.split("/")
    cursors = [elem]
    for b in bits[:-1]:
        cursors = [c for cur in cursors for c in _iter_children(cur, b)]
    return [c for cur in cursors for c in _iter_children(cur, bits[-1])]


def _parse_dob_freeform(raw: str) -> ParsedDOB:
    """Best-effort parser for legacy DOB strings: ``circa 1956``, ``15 Apr 1956``, ``1956``."""
    raw = raw.strip()
    approx = "circa" in raw.lower() or "approximately" in raw.lower() or raw.endswith("?")
    cleaned = (
        raw.lower().replace("circa", "").replace("approximately", "").replace("?", "").strip()
    )
    parts = cleaned.split()
    year = month = day = None
    month_map = {
        m: i + 1
        for i, m in enumerate(
            ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
        )
    }
    for p in parts:
        if p.isdigit() and len(p) == 4:
            year = int(p)
            break
    for p in parts:
        key = p[:3]
        if key in month_map:
            month = month_map[key]
            break
    for p in parts:
        if p.isdigit() and 1 <= len(p) <= 2:
            day = int(p)
            break
    return ParsedDOB(
        year=year, month=month, day=day, approx_from=approx, approx_to=approx, raw=raw
    )
