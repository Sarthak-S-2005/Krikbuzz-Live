from sqlalchemy import select

from app.core.errors import ApiError
from app.models.cricket import Match, MatchEvent
from app.services.matches import match_view
from app.services.scoring import overs, rate

RECENT_DELIVERIES = 32
EXTRAS = {"wide": "wide", "no_ball": "no-ball", "bye": "bye", "leg_bye": "leg bye"}


def context_for(session, match_id) -> dict:
    model = session.get(Match, match_id)
    if model is None:
        raise ApiError(404, "match_not_found", "Match not found.")
    match = match_view(model)
    recent = session.scalars(
        select(MatchEvent).where(MatchEvent.match_id == match_id, MatchEvent.kind == "delivery")
        .order_by(MatchEvent.sequence.desc()).limit(RECENT_DELIVERIES)
    ).all()
    teams = {team.id: team.name for team in (match.home, match.away)}
    names = {player.id: player.name for team in (match.home, match.away) for player in team.players}
    names_by_key = {str(key): name for key, name in names.items()}
    innings = []
    for row in match.innings:
        batting = [
            {"name": names_by_key[key], **figures.model_dump()} for key, figures in row.batting.items()
        ]
        bowling = [
            {"name": names_by_key[key], **figures.model_dump()} for key, figures in row.bowling.items()
        ]
        innings.append({
            "number": row.number, "team": teams[row.batting_team_id], "opponent": teams[row.bowling_team_id],
            "runs": row.runs, "wickets": row.wickets, "legal_balls": row.legal_balls, "overs": row.overs,
            "run_rate": row.run_rate, "required_rate": row.required_run_rate, "target": row.target,
            "remaining": match.overs_limit * 6 - row.legal_balls, "completed": row.completed,
            "batting": batting, "bowling": bowling,
            "striker": names.get(row.striker_id), "non_striker": names.get(row.non_striker_id),
            "bowler": names.get(row.bowler_id),
        })
    return {
        "match_id": str(match.id), "venue": match.venue, "sequence": match.last_sequence, "teams": [match.home.name, match.away.name], "format": match.format,
        "overs_limit": match.overs_limit, "status": match.status, "phase": match.phase, "simulated": match.simulated,
        "toss": {"winner": teams.get(match.toss_winner_id), "decision": match.toss_decision},
        "innings": innings, "winner": teams.get(match.winner_id), "result": match.result, "margin": match.margin,
        "recent": [delivery_facts(event, names) for event in reversed(recent)],
    }


def delivery_facts(event, names: dict) -> dict:
    return {
        "sequence": event.sequence, "innings": event.innings_number, "over": event.over_number,
        "ball": event.ball_number, "legal": event.legal, "bat_runs": event.bat_runs,
        "extra": event.extra_type, "extra_runs": event.extra_runs, "dismissal": event.dismissal,
        "batter": names.get(event.striker_id, "The batter"),
        "bowler": names.get(event.bowler_id, "The bowler"), "dismissed": names.get(event.dismissed_id, "The batter"),
        "runs": event.data["runs"], "wickets": event.data["wickets"], "legal_balls": event.data["legal_balls"],
        "phase": event.data["phase"], "free_hit": event.data.get("free_hit", False),
    }


def play_text(ball: dict) -> str:
    parts = []
    bat = ball["bat_runs"]
    if bat:
        scoring = {1: "takes a single", 4: "hits four", 6: "hits six"}.get(bat, f"scores {bat} runs")
        parts.append(f"{ball['batter']} {scoring}")
    if ball["extra"]:
        extras = EXTRAS[ball["extra"]]
        parts.append(f"{ball['extra_runs']} extra {'run' if ball['extra_runs'] == 1 else 'runs'} ({extras})")
    if ball["dismissal"]:
        parts.append(f"{ball['dismissed']} is out {ball['dismissal'].replace('_', ' ')}")
    return ", ".join(parts) if parts else "Dot ball"


def result_text(context: dict) -> str:
    if context["status"] != "completed":
        return "Play has not finished."
    if context["result"] == "tie":
        return "The match ended in a tie."
    if context["winner"] and context["margin"] and context["result"] in ("runs", "wickets"):
        unit = context["result"]
        if context["margin"] == 1:
            unit = unit.rstrip("s")
        return f"{context['winner']} won by {context['margin']} {unit}."
    return "The match ended without a declared winner."


def batting_leader(innings: list[dict]) -> str:
    ranked = sorted(
        (player for item in innings for player in item["batting"]),
        key=lambda player: (-player["runs"], player["balls"], player["name"].casefold()),
    )
    if not ranked or ranked[0]["runs"] <= 0:
        return "No runs off the bat are recorded yet."
    best = ranked[0]["runs"]
    tied = [player["name"] for player in ranked if player["runs"] == best]
    if len(tied) > 1:
        names = ", ".join(tied[:3])
        extra = f" and {len(tied) - 3} more" if len(tied) > 3 else ""
        return f"{names}{extra} share the lead on {best} runs."
    player = ranked[0]
    return f"{player['name']} leads with {best} runs from {player['balls']} balls."


def bowling_leader(innings: dict) -> str:
    ranked = sorted(innings["bowling"], key=lambda player: (-player["wickets"], player["runs"], player["name"].casefold()))
    if not ranked or not ranked[0]["wickets"]:
        return ""
    best = ranked[0]
    return f"{best['name']} took {best['wickets']} for {best['runs']}."


def key_delivery(context: dict, number: int | None = None) -> str:
    recent = [ball for ball in context["recent"] if number is None or ball["innings"] == number]
    key = next((ball for ball in reversed(recent) if ball["dismissal"] or ball["bat_runs"] in (4, 6)), None)
    if not key:
        return "The available recent deliveries show no wicket or boundary to highlight."
    return f"At {key['over'] - 1}.{key['ball']} in innings {key['innings']}, {play_text(key).rstrip('.')}."


def innings_text(innings: dict) -> str:
    return f"{innings['team']} {'finished on' if innings['completed'] else 'are on'} " \
           f"{innings['runs']}/{innings['wickets']} after {innings['overs']} overs."


def chase_text(innings: dict) -> str:
    if innings["target"] is None:
        return "The chase has yet to begin."
    needed = max(0, innings["target"] - innings["runs"])
    if innings["completed"]:
        return (f"{innings['team']} reached the target of {innings['target']}." if needed == 0 else
                f"{innings['team']} finished {needed} {'run' if needed == 1 else 'runs'} short of the target of {innings['target']}.")
    left = innings["remaining"]
    unit = "delivery" if left == 1 else "deliveries"
    return f"{innings['team']} need {needed} from {left} legal {unit} to reach {innings['target']}."


def innings_summary(context: dict, innings: dict, *, highlights: bool = True) -> str:
    score = innings_text(innings)
    if innings["target"] is not None:
        score += " " + chase_text(innings)
    batting = batting_leader([innings])
    bowling = bowling_leader(innings) or "No bowler was credited with a wicket."
    recent = [ball for ball in context["recent"] if ball["innings"] == innings["number"]]
    if highlights and any(ball["dismissal"] or ball["bat_runs"] in (4, 6) for ball in recent):
        moment = key_delivery(context, innings["number"])
    else:
        moment = f"The innings used {innings['legal_balls']} legal balls."
    return f"{score} Highlights: 1) {batting} 2) {bowling} 3) {moment}"


def match_summary(context: dict, *, highlights: bool = True) -> str:
    parts = [result_text(context), *(innings_text(item) for item in context["innings"]), batting_leader(context["innings"])]
    if context["innings"] and context["innings"][-1]["target"] is not None:
        parts.append(chase_text(context["innings"][-1]))
    if highlights:
        parts.append(key_delivery(context, context["innings"][-1]["number"] if context["innings"] else None))
    return " ".join(parts)


def commentary_options(ball: dict, *, target: int | None, max_balls: int, result: str | None = None) -> list[str]:
    play = play_text(ball)
    score = f"{ball['runs']}/{ball['wickets']}"
    legal = ball["legal_balls"]
    tail = []
    if ball["legal"] and legal and legal % 6 == 0:
        tail.append(f"Over {legal // 6} complete.")
    if ball["phase"] == "innings_break":
        tail.append("The first innings is complete.")
    elif ball["phase"] == "completed" and result:
        tail.append(result)
    elif target is not None:
        left = max_balls - legal
        unit = "delivery" if left == 1 else "deliveries"
        tail.append(f"{max(0, target - ball['runs'])} needed from {left} legal {unit}.")
    elif ball["free_hit"]:
        tail.append("Free hit next ball.")
    end = " ".join(tail)
    return [
        f"{play}. The score is {score}." + (f" {end}" if end else ""),
        f"{score} after {overs(legal)} overs. {play}." + (f" {end}" if end else ""),
    ]


TOPICS = {
    "situation": "Explain the match situation and who is currently winning",
    "chase": "Explain the target and runs required to win",
    "over": "Describe the previous completed over",
    "leader": "Identify the leading run scorer",
    "turning": "Identify a recent key wicket or boundary",
    "innings": "Summarize the current innings",
    "rate": "Explain how and why the required run rate changed",
    "toss": "Describe the toss result",
    "unavailable": "The request is outside this match or cannot be answered from its data",
}


def previous_over(context: dict, current: dict) -> str:
    over_number = current["legal_balls"] // 6
    if over_number == 0:
        return "An over has not been completed in this innings."
    balls = [ball for ball in context["recent"] if ball["innings"] == current["number"] and ball["over"] == over_number]
    if not balls:
        return "The previous over is outside the recent delivery window."
    end = balls[-1]
    start = next((ball for ball in reversed(context["recent"]) if ball["sequence"] < balls[0]["sequence"]
                  and ball["innings"] == current["number"] and ball["over"] < over_number), None)
    total = f"{end['runs']}/{end['wickets']}"
    if over_number == 1 and sum(1 for ball in balls if ball["legal"]) == 6 and end["legal_balls"] == 6:
        summary = f"Over {over_number} ended at {total}."
    elif start:
        summary = f"Over {over_number} added {end['runs'] - start['runs']} runs and {end['wickets'] - start['wickets']} wickets."
    else:
        summary = f"Over {over_number} ended at {total}. The earlier deliveries needed for an over total are unavailable."
    highlights = [play_text(ball) for ball in balls if ball["dismissal"] or ball["bat_runs"] >= 4 or ball["extra"]]
    return summary + (f" Recorded highlights include {'. '.join(highlights[-3:])}." if highlights else "")


def required_rate(context: dict, current: dict) -> str:
    if current["required_rate"] is None:
        return "A live required run rate is unavailable. " + chase_text(current)
    current_rate = current["required_rate"]
    balls = [ball for ball in context["recent"] if ball["innings"] == current["number"]]
    if not balls:
        return f"The chase opened at {current_rate:.2f} runs per over."
    previous = balls[-2] if len(balls) >= 2 else None
    previous_rate = rate(current["target"] - (previous["runs"] if previous else 0),
                         context["overs_limit"] * 6 - (previous["legal_balls"] if previous else 0))
    last = balls[-1]
    if current_rate > previous_rate:
        reason = "The last legal delivery used a ball without scoring fast enough to maintain the previous rate."
    elif current_rate < previous_rate:
        reason = "The runs from the last delivery reduced the required rate."
    else:
        reason = "The latest delivery left the displayed required rate unchanged."
    return (f"The required rate is {current_rate:.2f} runs per over, from {previous_rate:.2f} before "
            f"{last['over'] - 1}.{last['ball']}. {reason}")


def answer_topic(context: dict, topic: str) -> str:
    if topic == "unavailable":
        return "I can answer from this match's recorded score, chase, recent deliveries, toss and player figures."
    if topic == "toss":
        toss = context["toss"]
        return (f"{toss['winner']} won the toss and chose to {toss['decision']}." if toss["winner"]
                else "The toss has not been recorded.")
    innings = context["innings"]
    if not innings:
        return f"{context['teams'][0]} vs {context['teams'][1]} is scheduled. Play has not started."
    current = innings[-1]
    if topic == "leader":
        return batting_leader(innings)
    if topic == "chase":
        if context["phase"] == "innings_break":
            return f"{current['opponent']} will need {current['runs'] + 1} to win the chase."
        return chase_text(current)
    if topic == "rate":
        return required_rate(context, current)
    if topic == "over":
        return previous_over(context, current)
    if topic == "turning":
        return key_delivery(context)
    if topic == "innings":
        return innings_summary(context, current)
    if context["status"] == "completed":
        return match_summary(context)
    return f"{innings_text(current)} {chase_text(current)} The match has no official winner yet."
