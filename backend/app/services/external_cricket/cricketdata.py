import json
import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPException, HTTPSConnection
from time import sleep
from urllib.parse import quote, urlencode, urlsplit

from app.core.config import Settings
from app.schemas.external_cricket import TERMINAL, Fixture, InningsTotal, ProviderCapabilities, Status
from app.services.external_cricket.provider import CricketProvider, FixtureBatch, ProviderError, ReserveRequest

MAX_RESPONSE_BYTES = 1024 * 1024
DEFAULT_RATE_BACKOFF = timedelta(hours=1)
RETRYABLE = {"timeout", "transport_error", "provider_unavailable"}
FORMATS = {
    "t20": "T20", "t20i": "T20I", "odi": "ODI", "test": "Test",
    "t10": "T10", "lista": "List A", "fc": "First-class", "hundred": "The Hundred",
}


def label(value: object) -> str | None:
    if isinstance(value, str):
        value = value.strip()
        if value and not re.search(r"[\x00-\x1f\x7f]", value):
            return value[:400]
    return None


def external_id(value: object) -> str | None:
    if type(value) is int:
        value = str(value)
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value) else None


def map_status(row: dict, message: str | None) -> Status:
    status = (message or "").casefold()
    if "abandoned" in status:
        return "abandoned"
    if re.search(r"\b(cancelled|canceled)\b", status):
        return "cancelled"
    if row.get("matchEnded") is True or re.search(r"\b(won by|won the match|no result|match tied|drawn|match completed)\b", status):
        return "completed"
    if "postponed" in status or "rescheduled" in status:
        return "postponed"
    if row.get("matchStarted") is True or status in {"in progress", "live", "innings break", "stumps", "tea", "lunch"}:
        return "live"
    if row.get("matchStarted") is False or status.startswith(("match starts at", "match not started", "not started", "scheduled")):
        return "scheduled"
    return "unknown"


def innings_total(item: dict) -> InningsTotal:
    overs = re.fullmatch(r"(\d{1,4})(?:\.([0-5]))?", str(item.get("o", "")))
    balls = int(overs[1]) * 6 + int(overs[2] or 0) if overs else None
    return InningsTotal(label=label(item.get("inning")), runs=item.get("r"), wickets=item.get("w"), balls=balls)


def normalize(row: object) -> Fixture:
    if not isinstance(row, dict):
        raise ValueError("Invalid fixture.")
    start = row.get("dateTimeGMT")
    if not isinstance(start, str) or ("T" not in start and " " not in start):
        raise ValueError("Missing fixture time.")
    # CricketData documents dateTimeGMT as UTC even when the offset is omitted.
    scheduled_at = datetime.fromisoformat(start)
    if scheduled_at.tzinfo is None:
        scheduled_at = scheduled_at.replace(tzinfo=UTC)
    message = label(row.get("status"))
    status = map_status(row, message)

    team_info = row.get("teamInfo")
    info_by_name = {
        item["name"].strip().casefold(): item
        for item in team_info if isinstance(item, dict) and label(item.get("name"))
    } if isinstance(team_info, list) else {}
    names = row.get("teams")
    if not isinstance(names, list) or len(names) != 2:
        names = [item["name"] for item in info_by_name.values()]
    teams = []
    for value in names:
        name = label(value)
        team = info_by_name.get((name or "").casefold(), {})
        teams.append({"name": name, "external_id": external_id(team.get("id")), "code": label(team.get("shortname"))})
    raw_scores = row.get("score")
    scores = None
    if isinstance(raw_scores, list):
        scores = [innings_total(item) for item in raw_scores if isinstance(item, dict)]

    match_format = label(row.get("matchType"))
    return Fixture(
        external_id=external_id(row.get("id")), name=label(row.get("name")), teams=teams,
        scheduled_at=scheduled_at, status=status, status_text=message,
        format=FORMATS.get(match_format.casefold(), match_format) if match_format else None,
        venue=label(row.get("venue")), series_id=external_id(row.get("series_id")),
        series_name=label(row.get("seriesName")), result=message if status in TERMINAL else None, scores=scores,
    )


def retry_after(value: str | None) -> timedelta:
    if value:
        if re.fullmatch(r"[0-9]{1,9}", value):
            return timedelta(seconds=int(value))
        try:
            until = parsedate_to_datetime(value)
            if until.tzinfo is not None:
                return max(timedelta(0), until - datetime.now(UTC))
        except (OverflowError, TypeError, ValueError):
            pass
    return DEFAULT_RATE_BACKOFF


class CricketDataProvider(CricketProvider):
    name = "cricketdata"
    capabilities = ProviderCapabilities(scorecard="innings_totals")

    def __init__(self, settings: Settings):
        self.base_url = urlsplit(settings.cricket_base_url)
        self.key = settings.cricket_api_key
        self.timeout = settings.cricket_timeout_seconds
        self.max_pages = settings.cricket_max_pages
        self.max_retries = settings.cricket_max_retries

    def _request(self, endpoint: str, params: dict) -> tuple[object, dict]:
        secret = self.key.get_secret_value() if self.key else ""
        if not secret.strip():
            raise ProviderError("provider_disabled")
        connection = HTTPSConnection(self.base_url.hostname, self.base_url.port, timeout=self.timeout)
        query = urlencode({"apikey": secret, **params})
        try:
            # The upstream requires a query credential. HTTPSConnection does not log request URLs or follow redirects.
            connection.request("GET", f"{self.base_url.path}/{endpoint}?{query}",
                               headers={"Accept": "application/json"})
            response = connection.getresponse()
            if response.status == 429:
                raise ProviderError("rate_limited", retry_after=retry_after(response.getheader("Retry-After")))
            if response.status in {401, 403}:
                raise ProviderError("authentication_failed")
            if response.status == 404:
                raise ProviderError("match_not_found" if endpoint == "match_info" else "invalid_response")
            if response.status >= 500:
                raise ProviderError("provider_unavailable")
            if response.status != 200:
                raise ProviderError("invalid_response")
            body = response.read(MAX_RESPONSE_BYTES + 1)
        except TimeoutError:
            raise ProviderError("timeout") from None
        except (OSError, HTTPException):
            raise ProviderError("transport_error") from None
        finally:
            connection.close()
        if len(body) > MAX_RESPONSE_BYTES:
            raise ProviderError("invalid_response")
        try:
            envelope = json.loads(body)
        except (UnicodeError, ValueError, RecursionError):
            raise ProviderError("invalid_response") from None
        if not isinstance(envelope, dict):
            raise ProviderError("invalid_response")
        quota = envelope.get("info")
        quota = quota if isinstance(quota, dict) else {}
        if envelope.get("status") != "success":
            reason = str(envelope.get("reason") or envelope.get("message") or "").casefold()
            if self._quota_exhausted(quota) or re.search(r"quota|hits? limit|limit exceeded|rate limit|too many requests", reason):
                raise ProviderError("rate_limited", retry_after=DEFAULT_RATE_BACKOFF)
            if re.search(r"api.?key|unauthori[sz]ed|access denied", reason):
                raise ProviderError("authentication_failed")
            if endpoint == "match_info" and "not found" in reason:
                raise ProviderError("match_not_found")
            raise ProviderError("invalid_response")

        # Some responses echo the API key in the envelope. Persist only the normalized data.
        data = envelope.get("data")
        try:
            encoded = json.dumps(data, ensure_ascii=False)
        except (ValueError, RecursionError):
            raise ProviderError("invalid_response") from None
        for value in {secret, quote(secret, safe=""), json.dumps(secret, ensure_ascii=False)[1:-1]}:
            if value in encoded:
                raise ProviderError("invalid_response")
        return data, quota

    @staticmethod
    def _quota_exhausted(info: dict) -> bool:
        today, limit = info.get("hitsToday"), info.get("hitsLimit")
        return type(today) is int and type(limit) is int and limit > 0 and today >= limit

    def _get(self, endpoint: str, reserve_request: ReserveRequest, **params) -> tuple[object, dict]:
        for attempt in range(self.max_retries + 1):
            reserve_request()
            try:
                return self._request(endpoint, params)
            except ProviderError as error:
                if error.code not in RETRYABLE or attempt == self.max_retries:
                    raise
                sleep(0.25)
        raise AssertionError("The configured request attempts were exhausted.")

    def fetch_fixtures(self, reserve_request: ReserveRequest) -> FixtureBatch:
        fixtures: dict[str, Fixture] = {}
        offset = 0
        skipped = False
        for _ in range(self.max_pages):
            try:
                data, info = self._get("currentMatches", reserve_request, offset=offset)
            except ProviderError as error:
                if fixtures and error.code in {"budget_exhausted", "rate_limited"}:
                    return FixtureBatch(tuple(fixtures.values()), partial=True, retry_after=error.retry_after)
                raise
            if not isinstance(data, list):
                raise ProviderError("invalid_response")
            count_before = len(fixtures)
            for row in data:
                try:
                    fixture = normalize(row)
                except (ValueError, OverflowError):
                    skipped = True
                    continue
                fixtures.setdefault(fixture.external_id, fixture)
            offset += len(data)
            total = info.get("totalRows")
            at_end = type(total) is int and total >= 0 and offset >= total
            exhausted = self._quota_exhausted(info)
            if at_end or exhausted or not data or len(fixtures) == count_before:
                if skipped and not fixtures:
                    raise ProviderError("invalid_response")
                return FixtureBatch(
                    tuple(fixtures.values()), partial=skipped or not at_end,
                    retry_after=DEFAULT_RATE_BACKOFF if exhausted else None,
                )
        return FixtureBatch(tuple(fixtures.values()), partial=True)

    def fetch_match(self, external_id: str, reserve_request: ReserveRequest) -> Fixture:
        data, _ = self._get("match_info", reserve_request, id=external_id)
        try:
            fixture = normalize(data)
        except (ValueError, OverflowError):
            raise ProviderError("invalid_response") from None
        if fixture.external_id != external_id:
            raise ProviderError("invalid_response")
        return fixture


def configured_provider(settings: Settings) -> CricketProvider | None:
    if (settings.cricket_provider == CricketDataProvider.name and settings.cricket_sync_enabled
            and settings.cricket_api_key and settings.cricket_api_key.get_secret_value().strip()):
        return CricketDataProvider(settings)
    return None

