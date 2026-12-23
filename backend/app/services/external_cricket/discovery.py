from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from threading import Lock
from time import monotonic
from uuid import NAMESPACE_URL, UUID, uuid5

import re
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.external_cricket import ExternalFixture
from app.schemas.cricket_discovery import (
    CATALOG_LIMIT, DiscoveryMatch, EntityLink, SeriesDetail, SeriesState, TeamDetail,
)
from app.schemas.external_cricket import TERMINAL, WINDOW, FixtureView
from app.services.external_cricket.classification import SEASON, classify, competition, fixture_priority, normal
from app.services.external_cricket.sync import CricketSync

CATALOG_TTL_SECONDS = 20
RELATED_LIMIT = 48
FIXTURE_LABEL = re.compile(
    r"(?:match \d+|\d+(?:st|nd|rd|th) (?:test|odi|t20i?|t10|match)|"
    r"group [a-z0-9]+|(?:semi[- ]?)?final(?: \d+)?|qualifier(?: \d+)?|eliminator)",
    re.I,
)


def identifier(provider: str, kind: str, key: tuple) -> UUID:
    return uuid5(NAMESPACE_URL, repr(("krikbuzz", provider, kind, key)))


def stage_label(name: str) -> str | None:
    return ", ".join(part for value in name.split(",")[1:] if FIXTURE_LABEL.fullmatch(part := value.strip())) or None


@dataclass(frozen=True)
class Observation:
    match: FixtureView
    last_seen_live_at: datetime | None = None


@dataclass(frozen=True)
class Catalog:
    fixtures: tuple[DiscoveryMatch, ...]
    series: dict[UUID, SeriesDetail]
    teams: dict[UUID, TeamDetail]
    truncated: bool = False


def evidence(match: DiscoveryMatch, now: datetime) -> SeriesState | None:
    if match.status == "live":
        return "current"
    if match.status == "scheduled" and now <= match.scheduled_at <= now + WINDOW:
        return "upcoming"
    if match.result_at and now - WINDOW <= match.result_at <= now:
        return "recent"
    return None


def link(entity: EntityLink) -> EntityLink:
    return EntityLink(id=entity.id, name=entity.name, category=entity.category, india=entity.india,
                      country=entity.country, code=entity.code)


def build_catalog(observations: list[Observation], now: datetime, truncated: bool = False) -> Catalog:
    fixtures: list[DiscoveryMatch] = []
    series_rows: dict[UUID, list[DiscoveryMatch]] = defaultdict(list)
    team_rows: dict[UUID, list[DiscoveryMatch]] = defaultdict(list)
    series_ids: dict[UUID, set[str]] = defaultdict(set)
    team_ids: dict[UUID, set[str]] = defaultdict(set)
    team_links: dict[UUID, EntityLink] = {}
    season_by_id: dict[UUID, str | None] = {}
    labels = [classify(row.match) for row in observations]
    explicit: dict[tuple, set[str]] = defaultdict(set)

    def series_key(match: FixtureView) -> tuple:
        label = normal(match.series_name)
        return (match.provider, "series", label, None if SEASON.search(label) else match.scheduled_at.year)

    def team_key(match: FixtureView, name: str, scope: str) -> tuple:
        return (match.provider, "team", normal(name), scope)

    for row, meta in zip(observations, labels, strict=True):
        match = row.match
        if match.series_id and match.series_name:
            explicit[series_key(match)].add(match.series_id)
        for team, t in zip(match.teams, meta.teams, strict=True):
            if team.external_id:
                explicit[team_key(match, team.name, t.scope)].add(team.external_id)

    # Prefer the stable label/scope across sparse and enriched responses. A known
    # collision gets separate routes instead of silently merging different IDs.
    def resolve(key: tuple, upstream_id: str | None) -> UUID:
        return identifier(key[0], key[1], (*key[2:], upstream_id if len(explicit[key]) > 1 else None))

    for row, meta in zip(observations, labels, strict=True):
        match = row.match
        sid = resolve(series_key(match), match.series_id) if match.series_name else None
        tids = []
        for team, t in zip(match.teams, meta.teams, strict=True):
            tid = resolve(team_key(match, team.name, t.scope), team.external_id)
            tids.append(tid)
            if team.external_id:
                team_ids[tid].add(team.external_id)
            if tid not in team_links or (not team_links[tid].code and team.code):
                team_links[tid] = EntityLink(id=tid, name=team.name, code=team.code,
                                             category=t.category, country=t.country, india=t.country == "India")
        result_at = None
        if match.status in TERMINAL:
            result_at = match.completed_at or row.last_seen_live_at or match.scheduled_at
        fixture = DiscoveryMatch(
            id=match.id, provider=match.provider, name=match.name, teams=match.teams, team_ids=tids,
            series_id=sid, series_name=match.series_name, category=meta.category, level=meta.level,
            priority=fixture_priority(match, meta), countries=meta.countries,
            india=meta.india, fixture_label=stage_label(match.name), format=match.format, venue=match.venue,
            status=match.status, phase=match.phase, status_text=match.status_text, result=match.result,
            scheduled_at=match.scheduled_at, result_at=result_at, last_synced_at=match.last_synced_at,
            stale=match.stale, team_scores=match.team_scores,
        )
        fixtures.append(fixture)
        for tid in set(tids):
            team_rows[tid].append(fixture)
        if sid:
            series_rows[sid].append(fixture)
            match_season = SEASON.search(match.series_name)
            season_by_id[sid] = match_season[1] if match_season else None
            if match.series_id:
                series_ids[sid].add(match.series_id)

    series = {}
    for sid, rows in series_rows.items():
        first = rows[0]
        countries = tuple(sorted({country for row in rows for country in row.countries}))
        category = Counter(row.category for row in rows).most_common(1)[0][0]
        team_set = {tid for row in rows for tid in row.team_ids}
        teams = sorted((team_links[tid] for tid in team_set), key=lambda team: (not team.india, normal(team.name), team.id))
        available = {evidence(row, now) for row in rows}
        series[sid] = SeriesDetail(
            id=sid, name=first.series_name, category=category, india=any(row.india for row in rows),
            priority=min(row.priority for row in rows if evidence(row, now)) if available - {None} else min(row.priority for row in rows),
            countries=countries, season=season_by_id[sid], states=tuple(s for s in ("current", "upcoming", "recent") if s in available),
            fixture_count=len(rows), starts_at=min(row.scheduled_at for row in rows),
            ends_at=max(row.scheduled_at for row in rows), last_synced_at=max(row.last_synced_at for row in rows),
            external_ids=tuple(sorted(series_ids[sid])), provider=first.provider,
            teams=teams[:RELATED_LIMIT], venues=sorted({row.venue for row in rows if row.venue})[:RELATED_LIMIT],
        )

    teams = {}
    for tid, rows in team_rows.items():
        related = {row.series_id for row in rows if row.series_id}
        links = sorted((link(series[sid]) for sid in related), key=lambda item: (not item.india, normal(item.name), item.id))
        teams[tid] = TeamDetail(
            **team_links[tid].model_dump(), fixture_count=len(rows), provider=rows[0].provider,
            formats=tuple(sorted({row.format for row in rows if row.format})),
            last_synced_at=max(row.last_synced_at for row in rows),
            external_ids=tuple(sorted(team_ids[tid])), series=links[:RELATED_LIMIT],
        )
    return Catalog(tuple(fixtures), series, teams, truncated)


class DiscoveryCache:
    def __init__(self):
        self.lock = Lock()
        self.current: tuple[CricketSync, float, Catalog] | None = None

    def get(self, session: Session, sync: CricketSync) -> Catalog:
        with self.lock:
            if self.current and self.current[0] is sync and monotonic() < self.current[1]:
                return self.current[2]
            now = sync.clock()
            model = ExternalFixture
            rows = list(session.scalars(
                select(model).where(model.provider == sync.provider.name)
                .order_by(model.last_synced_at.desc(), model.id).limit(CATALOG_LIMIT + 1)
            ))
            catalog = build_catalog(
                [Observation(sync.view(row, now), row.last_seen_live_at) for row in rows[:CATALOG_LIMIT]],
                now, len(rows) > CATALOG_LIMIT,
            )
            self.current = (sync, monotonic() + CATALOG_TTL_SECONDS, catalog)
            return catalog


def order_matches(rows: list[DiscoveryMatch], *, by_priority: bool = False) -> list[DiscoveryMatch]:
    def priority(match: DiscoveryMatch):
        rank = match.priority if by_priority else 0
        if match.status == "live":
            return (0, rank, -match.scheduled_at.timestamp(), match.id)
        if match.result_at:
            return (2, rank, -match.result_at.timestamp(), match.id)
        return (1, rank, match.scheduled_at.timestamp(), match.id)

    return sorted(rows, key=priority)


def ticker(catalog: Catalog, now: datetime) -> list[DiscoveryMatch]:
    available = order_matches([match for match in catalog.fixtures if evidence(match, now)], by_priority=True)
    selected = []
    seen = set()
    competitions: Counter[str] = Counter()

    def take(candidates: list[DiscoveryMatch], limit: int) -> None:
        added = 0
        for match in candidates:
            if len(selected) == 12 or added == limit:
                break
            circuit = competition(match.series_name) or "|".join(sorted(normal(team.name) for team in match.teams))
            if match.id not in seen and competitions[circuit] < 2:
                selected.append(match)
                seen.add(match.id)
                competitions[circuit] += 1
                added += 1

    for state, slots in (("current", 5), ("upcoming", 4), ("recent", 3)):
        take([match for match in available if evidence(match, now) == state], slots)
    take(available, 12 - len(selected))
    return order_matches(selected, by_priority=True)
