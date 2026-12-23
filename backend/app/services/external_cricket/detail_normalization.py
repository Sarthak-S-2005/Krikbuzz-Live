import re

from app.schemas.external_intelligence import (
    Batter, Bowler, DetailData, DetailedInnings, Extras, Fall, MatchInfo, Partnership, Person, Squad, SquadMember,
)


def text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value[:400] if value and not re.search(r"[\x00-\x1f\x7f]", value) else None


def number(value: object) -> int | None:
    if type(value) is int and 0 <= value <= 100000:
        return value
    return None


def rate(value: object) -> float | None:
    return float(value) if type(value) in (int, float) and 0 <= value <= 100000 else None


def boolean(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def legal_balls(value: object) -> int | None:
    """Decode over notation. An over suffix is a ball index, not a decimal fraction."""
    parts = re.fullmatch(r"(\d{1,4})(?:\.([0-5]))?", str(value))
    return int(parts[1]) * 6 + int(parts[2] or 0) if parts else None


def person(value: object) -> Person | None:
    obj = value if isinstance(value, dict) else {"name": value}
    name = text(obj.get("name"))
    if not name:
        return None
    identity = text(obj.get("id"))
    if identity and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", identity):
        identity = None
    return Person(name=name, id=identity)


def rows(value: object, limit: int) -> list[dict]:
    return [item for item in value[:limit] if isinstance(item, dict)] if isinstance(value, list) else []


def info_payload(row: dict) -> DetailData:
    choice = (text(row.get("tossChoice")) or "").lower()
    umpires = row.get("umpires")
    return DetailData(info=MatchInfo(
        toss_winner=text(row.get("tossWinner")), toss_decision=choice if choice in {"bat", "bowl", "field"} else None,
        winner=text(row.get("matchWinner")), player_of_match=person(row.get("playerOfTheMatch")),
        umpires=[name for value in umpires[:4] if (name := text(value))] if isinstance(umpires, list) else [],
        third_umpire=text(row.get("thirdUmpire")), referee=text(row.get("matchReferee")),
        fantasy_available=boolean(row.get("fantasyEnabled")),
    ))


def scorecard_payload(data: dict) -> DetailData:
    scores = {name.casefold(): row for row in rows(data.get("score"), 12) if (name := text(row.get("inning")))}
    innings: dict[str, DetailedInnings] = {}
    for row in rows(data.get("scorecard"), 12):
        label = text(row.get("inning"))
        if label is None:
            continue
        identity = label.casefold()
        totals = row.get("totals")
        totals = totals if isinstance(totals, dict) else scores.get(identity, {})
        raw = row.get("extras")
        extras = Extras(total=number(raw.get("r")), wides=number(raw.get("wd")), no_balls=number(raw.get("nb")),
                        byes=number(raw.get("b")), leg_byes=number(raw.get("lb")), penalty=number(raw.get("p"))) if isinstance(raw, dict) else None
        batting = [
            Batter(player=player, dismissal=text(line.get("dismissal-text")), runs=number(line.get("r")),
                   balls=number(line.get("b")), fours=number(line.get("4s")), sixes=number(line.get("6s")),
                   strike_rate=rate(line.get("sr")))
            for line in rows(row.get("batting"), 30) if (player := person(line.get("batsman")))
        ]
        bowling = [
            Bowler(player=player, balls=legal_balls(line.get("o")), maidens=number(line.get("m")),
                   runs=number(line.get("r")), wickets=number(line.get("w")), economy=rate(line.get("eco")),
                   wides=number(line.get("wd")), no_balls=number(line.get("nb")))
            for line in rows(row.get("bowling"), 30) if (player := person(line.get("bowler")))
        ]
        falls = [
            Fall(player=person(line.get("batsman")), runs=number(line.get("r")), wickets=number(line.get("w")), balls=legal_balls(line.get("o")))
            for line in rows(row.get("fow"), 20)
        ]
        unused = row.get("didNotBat")
        unused = [player for item in unused[:30] if (player := person(item))] if isinstance(unused, list) else []
        partnerships = [
            Partnership(players=[player for key in ("batsman1", "batsman2") if (player := person(line.get(key)))],
                        runs=number(line.get("r")), balls=number(line.get("b")))
            for line in rows(row.get("partnerships"), 20)
        ]
        if batting or bowling or totals or falls or extras or unused or partnerships:
            innings.setdefault(identity, DetailedInnings(
                id=identity, label=label, runs=number(totals.get("r")), wickets=number(totals.get("w")),
                balls=legal_balls(totals.get("o")), batting=batting, bowling=bowling, extras=extras,
                falls=falls, did_not_bat=unused, partnerships=partnerships,
            ))
    return DetailData(innings=list(innings.values()))


def squads_payload(data: object) -> DetailData:
    squads = []
    for row in rows(data, 4):
        name = text(row.get("teamName"))
        if not name:
            continue
        squad = []
        seen = set()
        for line in rows(row.get("players"), 40):
            player = person(line)
            if player is None or (key := player.id or player.name.casefold()) in seen:
                continue
            seen.add(key)
            squad.append(SquadMember(
                **player.model_dump(), role=text(line.get("role")), playing=boolean(line.get("playingXI")),
                captain=boolean(line.get("captain")), keeper=boolean(line.get("wicketKeeper")),
                substitute=boolean(line.get("substitute")),
            ))
        if squad:
            squads.append(Squad(team=name, players=squad))
    return DetailData(squads=squads)
