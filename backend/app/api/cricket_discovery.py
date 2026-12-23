from datetime import UTC, date, datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from app.api.external_cricket import active_sync
from app.core.database import DbSession
from app.core.errors import ApiError
from app.schemas.cricket_discovery import (
    Category, DiscoveryMatch, DiscoveryOptions, DiscoveryPage, DiscoveryWindow, IndiaOverview, Navigation,
    SeriesDetail, SeriesState,
    SeriesSummary, TeamDetail, TeamSummary,
)
from app.schemas.external_cricket import ProviderHealth
from app.services.external_cricket.classification import normal
from app.services.external_cricket.discovery import Catalog, evidence, link, order_matches, ticker

router = APIRouter(prefix="/api/external-cricket/discovery", tags=["cricket discovery"])


class Filters(BaseModel):
    q: str = Field(default="", max_length=120, pattern=r"^[^\x00-\x1f\x7f]*$")
    category: Category | None = None
    country: str | None = Field(default=None, max_length=80)
    india: bool = False
    limit: int = Field(default=24, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=1500)


class FixtureFilters(Filters):
    window: DiscoveryWindow = "all"
    order: Literal["time", "priority"] = "time"
    format: str | None = Field(default=None, max_length=40)
    series: UUID | None = None
    team: UUID | None = None
    day: date | None = None
    tz: str = Field(default="UTC", max_length=64)


class SeriesFilters(Filters):
    state: SeriesState | None = None
    team: UUID | None = None


def context(request: Request, session: DbSession) -> tuple[Catalog, ProviderHealth, datetime]:
    sync = active_sync(request)
    if sync is None:
        return Catalog((), {}, {}), ProviderHealth(status="disabled"), datetime.now(UTC)
    return request.app.state.cricket_discovery.get(session, sync), sync.health(session), sync.clock()


ReadContext = Annotated[tuple[Catalog, ProviderHealth, datetime], Depends(context)]


def select_page(rows: list, filters: Filters, catalog: Catalog, health: ProviderHealth) -> dict:
    end = filters.offset + filters.limit
    return {"items": rows[filters.offset:end], "has_more": end < len(rows),
            "truncated": catalog.truncated, "health": health}


def text_match(query: str, *values: str | None) -> bool:
    return not query or any(query in normal(value) for value in values)


def zoned(tz: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz)
    except (ValueError, ZoneInfoNotFoundError, OSError):
        raise ApiError(422, "invalid_discovery_timezone", "Choose a valid time zone.") from None


def in_window(match: DiscoveryMatch, filters: FixtureFilters, now: datetime, zone: ZoneInfo) -> bool:
    if filters.window == "today":
        return (match.result_at or match.scheduled_at).astimezone(zone).date() == now.astimezone(zone).date()
    if filters.day is not None:
        when = match.result_at if filters.window == "recent" else match.scheduled_at
        if when is None or when.astimezone(zone).date() != filters.day:
            return False
        if filters.window == "upcoming":
            return match.status == "scheduled" and match.scheduled_at >= now
        if filters.window == "recent":
            return when <= now
    state = evidence(match, now)
    return state is not None and (filters.window == "all" or state == {
        "live": "current", "upcoming": "upcoming", "recent": "recent",
    }.get(filters.window))


@router.get("/fixtures", response_model=DiscoveryPage[DiscoveryMatch])
def fixtures(scope: ReadContext, filters: Annotated[FixtureFilters, Query()]):
    catalog, health, now = scope
    zone = zoned(filters.tz)
    q, country, format = normal(filters.q), normal(filters.country), normal(filters.format)
    matches = [
        match for match in catalog.fixtures
        if (not filters.india or match.india)
        and (filters.category is None or match.category == filters.category)
        and (filters.series is None or match.series_id == filters.series)
        and (filters.team is None or filters.team in match.team_ids)
        and (not country or any(normal(item) == country for item in match.countries))
        and (not format or normal(match.format) == format)
        and in_window(match, filters, now, zone)
        and text_match(q, match.name, match.series_name, match.venue,
                       *(value for team in match.teams for value in (team.name, team.code)))
    ]
    return select_page(order_matches(matches, by_priority=filters.order == "priority"), filters, catalog, health)


@router.get("/series", response_model=DiscoveryPage[SeriesSummary])
def series_list(scope: ReadContext, filters: Annotated[SeriesFilters, Query()]):
    catalog, health, _ = scope
    q, country = normal(filters.q), normal(filters.country)
    related = {row.series_id for row in catalog.fixtures if filters.team in row.team_ids} if filters.team else None
    rows = [
        series for series in catalog.series.values()
        if (not filters.india or series.india)
        and (filters.category is None or series.category == filters.category)
        and (filters.state is None or filters.state in series.states)
        and (related is None or series.id in related)
        and (not country or any(normal(item) == country for item in series.countries))
        and text_match(q, series.name, *(team.name for team in series.teams))
    ]
    rows.sort(key=lambda item: (not bool(item.states), item.priority, -item.ends_at.timestamp(), normal(item.name), item.id))
    return select_page(rows, filters, catalog, health)


@router.get("/teams", response_model=DiscoveryPage[TeamSummary])
def teams_list(scope: ReadContext, filters: Annotated[Filters, Query()]):
    catalog, health, _ = scope
    q, country = normal(filters.q), normal(filters.country)
    rows = [
        team for team in catalog.teams.values()
        if (not filters.india or team.india)
        and (filters.category is None or team.category == filters.category)
        and (not country or normal(team.country) == country)
        and text_match(q, team.name, team.code)
    ]
    rows.sort(key=lambda item: (not item.india, item.category == "other", normal(item.name), item.id))
    return select_page(rows, filters, catalog, health)


@router.get("/series/{entity_id}")
def series_detail(scope: ReadContext, entity_id: UUID) -> SeriesDetail:
    catalog, _, _ = scope
    series = catalog.series.get(entity_id)
    if series is None:
        raise ApiError(404, "series_not_in_cache", "This series is unavailable in the discovery cache.")
    return series


@router.get("/teams/{entity_id}")
def team_detail(scope: ReadContext, entity_id: UUID) -> TeamDetail:
    catalog, _, _ = scope
    team = catalog.teams.get(entity_id)
    if team is None:
        raise ApiError(404, "team_not_in_cache", "This team is unavailable in the discovery cache.")
    return team


@router.get("/navigation")
def navigation(scope: ReadContext) -> Navigation:
    catalog, health, now = scope
    series = sorted(catalog.series.values(), key=lambda item: (item.priority, -item.ends_at.timestamp(), item.id))
    teams = sorted(catalog.teams.values(), key=lambda item: (item.country != "India", normal(item.name), item.id))
    series_groups = {
        state: [link(row) for row in series if state in row.states][:4]
        for state in ("current", "upcoming", "recent")
    }
    series_groups.update({
        category: [link(row) for row in series if category == row.category][:4]
        for category in ("international", "domestic", "franchise", "women")
    })
    team_groups = {
        category: [link(row) for row in teams if category == row.category
                   and (category != "women" or row.country is not None)][:4]
        for category in ("international", "women", "associate", "franchise", "youth")
    }
    team_groups["india"] = [link(row) for row in teams if row.country == "India" and row.category != "domestic"][:4]
    team_groups["indian_domestic"] = [link(row) for row in teams if row.category == "domestic" and row.country == "India"][:4]
    team_groups["other_domestic"] = [link(row) for row in teams if row.category == "domestic" and row.country != "India"][:4]
    return Navigation(health=health, truncated=catalog.truncated, ticker=ticker(catalog, now),
                      series=series_groups, teams=team_groups)

@router.get("/options")
def options(scope: ReadContext) -> DiscoveryOptions:
    catalog, _, _ = scope
    def order(item):
        return (not item.india, normal(item.name), item.id)
    return DiscoveryOptions(
        countries=sorted({country for match in catalog.fixtures for country in match.countries}),
        series=[link(row) for row in sorted(catalog.series.values(), key=order)[:48]],
        teams=[link(row) for row in sorted(catalog.teams.values(), key=order)[:48]],
    )


@router.get("/india")
def india_overview(scope: ReadContext, category: Category | None = None) -> IndiaOverview:
    catalog, health, now = scope
    rows = order_matches([match for match in catalog.fixtures if match.india and (not category or match.category == category)],
                         by_priority=True)
    matches = {label: [row for row in rows if evidence(row, now) == state][:6]
               for label, state in (("live", "current"), ("upcoming", "upcoming"), ("recent", "recent"))}
    related_series = {row.series_id for row in rows if row.series_id and evidence(row, now)}
    summaries = sorted((catalog.series[sid] for sid in related_series), key=lambda item: (-item.ends_at.timestamp(), item.id))
    teams = {tid for row in rows if evidence(row, now) for tid in row.team_ids}
    ordered_teams = sorted((catalog.teams[tid] for tid in teams), key=lambda team: (not team.india, normal(team.name), team.id))
    return IndiaOverview(
        health=health, truncated=catalog.truncated, matches=matches,
        series={state: [link(series) for series in summaries if state in series.states][:6]
                for state in ("current", "upcoming", "recent")},
        teams=[link(team) for team in ordered_teams[:18]],
    )
