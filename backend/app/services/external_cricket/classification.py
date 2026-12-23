import re
from dataclasses import dataclass

from app.schemas.cricket_discovery import Category, Level
from app.schemas.external_cricket import Fixture

FULL_MEMBERS = frozenset(
    "Afghanistan|Australia|Bangladesh|England|India|Ireland|New Zealand|Pakistan|South Africa|Sri Lanka|West Indies|Zimbabwe".split("|")
)
# Exact labels used to annotate observed representative sides. Unlisted teams are still discoverable.
ASSOCIATES = frozenset((
    "Bahrain|Bhutan|Canada|Denmark|Finland|France|Germany|Hong Kong|Indonesia|Italy|Japan|Jersey|Kenya|Kuwait|"
    "Malaysia|Maldives|Malta|Namibia|Nepal|Netherlands|Nigeria|Oman|Papua New Guinea|Philippines|Qatar|"
    "Rwanda|Saudi Arabia|Scotland|Singapore|Spain|Tanzania|Thailand|Uganda|United Arab Emirates|United States|Vanuatu"
).split("|"))
NATIONS = {name.casefold(): name for name in FULL_MEMBERS | ASSOCIATES}
NATIONS.update({"uae": "United Arab Emirates", "usa": "United States", "hong kong china": "Hong Kong"})
INDIAN_DOMESTIC = (
    "ranji trophy", "vijay hazare trophy", "syed mushtaq ali trophy", "duleep trophy", "irani cup",
    "irani trophy", "deodhar trophy", "challenger trophy", "senior women's one day trophy",
    "senior women's one-day trophy", "senior women's t20 trophy", "vijay merchant trophy", "cooch behar trophy",
)
INDIAN_LEAGUES = ("indian premier league", "ipl", "women's premier league", "womens premier league", "wpl")
INDIAN_DOMESTIC_NAMES = frozenset((
    "andhra|arunachal pradesh|assam|baroda|bengal|bihar|chandigarh|chhattisgarh|delhi|goa|gujarat|haryana|"
    "himachal pradesh|hyderabad|jammu and kashmir|jammu & kashmir|jharkhand|karnataka|kerala|madhya pradesh|"
    "maharashtra|manipur|meghalaya|mizoram|mumbai|nagaland|odisha|puducherry|punjab|railways|rajasthan|"
    "saurashtra|services|sikkim|tamil nadu|tripura|uttar pradesh|uttarakhand|vidarbha"
).split("|"))
LEAGUES = INDIAN_LEAGUES + (
    "big bash league", "women's big bash league", "womens big bash league", "wbbl", "bbl", "sa20",
    "caribbean premier league", "women's caribbean premier league", "pakistan super league",
    "bangladesh premier league", "lanka premier league", "major league cricket", "international league t20",
    "the hundred", "super smash", "indian softball cricket league",
)
DOMESTIC = INDIAN_DOMESTIC + (
    "sheffield shield", "county championship", "royal london one-day cup", "one-day cup",
    "csa t20 challenge", "plunket shield", "ford trophy", "vitality blast",
)
SEASON = re.compile(r"(?<!\d)(20\d{2}(?:\s*[-/–]\s*(?:20)?\d{2})?)(?!\d)")
YOUTH = re.compile(r"\b(?:under[- ]?(?:16|17|18|19|21|23)|u[- ]?(?:16|17|18|19|21|23)|development|emerging)\b")
WOMEN = re.compile(r"\b(?:women(?:'s|s)?|ladies)\b")


def normal(value: str | None) -> str:
    return " ".join((value or "").casefold().replace("’", "'").split())


def competition(value: str | None) -> str:
    return SEASON.sub("", normal(value)).strip(" ,-–")


def has_label(text: str, labels: tuple[str, ...]) -> bool:
    return any(text == label or text.startswith(label + " ") or text.startswith(label + ",") for label in labels)


def designation(name: str) -> tuple[str | None, bool, bool]:
    text = normal(name)
    women = bool(WOMEN.search(text))
    youth = bool(YOUTH.search(text) or name.endswith(" A"))
    base = re.sub(r"\s+(?:women(?:'s|s)?|ladies|a|u[- ]?19|under[- ]?19|men)(?:\s+.*)?$", "", text)
    return NATIONS.get(base), women, youth


@dataclass(frozen=True)
class TeamClass:
    category: Category = "other"
    country: str | None = None
    scope: str = "unclassified"


@dataclass(frozen=True)
class MatchClass:
    category: Category
    level: Level
    india: bool
    teams: tuple[TeamClass, TeamClass]
    countries: tuple[str, ...]


def team_class(name: str, nation: str | None, women: bool, youth: bool, *,
               representative: bool, domestic: bool, franchise: bool, indian_domestic: bool, circuit: str) -> TeamClass:
    if representative and nation:
        category = "youth" if youth else "women" if women else "associate" if nation in ASSOCIATES else "international"
        scope = "development" if youth else "women" if women else "open"
        return TeamClass(category, nation, f"representative:{scope}")
    if youth or YOUTH.search(circuit):
        return TeamClass("youth", scope=f"youth:{circuit or 'unclassified'}")
    if franchise:
        return TeamClass("franchise", scope=f"franchise:{circuit}")
    if domestic:
        roster_name = WOMEN.sub("", normal(name)).strip()
        indian_side = indian_domestic and roster_name in INDIAN_DOMESTIC_NAMES
        return TeamClass("domestic", "India" if indian_side else None,
                         "domestic:india" if indian_side else f"domestic:{circuit}")
    if women:
        return TeamClass("women", scope="women:unclassified")
    return TeamClass()


def classify(match: Fixture) -> MatchClass:
    circuit = competition(match.series_name)
    designated = [designation(team.name) for team in match.teams]
    recognized = [item[0] for item in designated]
    indian_domestic = has_label(circuit, INDIAN_DOMESTIC)
    indian_league = has_label(circuit, (*INDIAN_LEAGUES, "indian softball cricket league"))
    domestic = has_label(circuit, DOMESTIC)
    franchise = has_label(circuit, LEAGUES)
    # A nation-like team label alone is insufficient. The competition or a specifically
    # international format must corroborate it, and domestic contexts take precedence.
    recognized_tour = " tour of " in circuit and all(recognized)
    icc_event = circuit.startswith("icc ") and bool(re.search(r"\b(world cup|champions trophy|world test championship)\b", circuit))
    representative = not (domestic or franchise) and (
        recognized_tour or icc_event or normal(match.format) in {"t20i", "odi international", "test international"}
    )
    series_women = bool(WOMEN.search(circuit)) or has_label(circuit, ("wpl", "wbbl"))
    series_youth = bool(YOUTH.search(circuit))
    teams = tuple(team_class(
        team.name, nation, team_women or series_women, team_youth or series_youth,
        representative=representative, domestic=domestic, franchise=franchise, indian_domestic=indian_domestic, circuit=circuit,
    ) for team, (nation, team_women, team_youth) in zip(match.teams, designated, strict=True))
    women = series_women or any(item[1] for item in designated)
    youth = series_youth or any(item[2] for item in designated)
    countries = {team.country for team in teams if team.country}
    india = "India" in countries or indian_domestic or indian_league
    if india:
        countries.add("India")
    if youth:
        category = "youth"
    elif women:
        category = "women"
    elif domestic:
        category = "domestic"
    elif franchise:
        category = "franchise"
    elif countries & ASSOCIATES:
        category = "associate"
    elif representative and countries:
        category = "international"
    else:
        category = "other"
    level = ("development" if youth else "domestic" if domestic else "franchise" if franchise else
             "international" if representative and countries else "unknown")
    return MatchClass(category, level, india, teams, tuple(sorted(countries)))



def fixture_priority(match: Fixture, meta: MatchClass) -> int:
    if meta.level == "international":
        if meta.india:
            return 1 if meta.category == "women" else 0
        return 3 if any(country in ASSOCIATES for country in meta.countries) else 2
    if meta.level == "franchise" and not has_label(competition(match.series_name), ("indian softball cricket league",)):
        return 4
    if meta.level == "domestic":
        return 5 if meta.india else 6
    return 7 if meta.level == "development" else 8
