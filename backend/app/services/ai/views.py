from sqlalchemy import and_, func, literal_column, select

from app.core.errors import ApiError
from app.models.cricket import Match, MatchEvent
from app.models.engagement import ChatMessage
from app.models.intelligence import AIWork
from app.models.user import User
from app.schemas.intelligence import Insights
from app.services.ai.context import commentary_options, context_for, delivery_facts, innings_summary, match_summary, result_text
from app.services.ai.worker import consistent_read
from app.services.chat import removal_join

PAGE_SIZE = 40
FLAG_PAGE_SIZE = 20


def insight_view(factory, match_id, before, mode: str) -> Insights:
    with consistent_read(factory) as session:
        match = session.get(Match, match_id)
        if match is None:
            raise ApiError(404, "match_not_found", "Match not found.")
        query = select(MatchEvent, AIWork).outerjoin(
            AIWork, and_(AIWork.match_id == MatchEvent.match_id, AIWork.delivery_sequence == MatchEvent.sequence),
        ).where(MatchEvent.match_id == match_id, MatchEvent.kind == "delivery")
        if before is not None:
            query = query.where(MatchEvent.sequence < before)
        rows = session.execute(query.order_by(MatchEvent.sequence.desc()).limit(PAGE_SIZE)).all()
        needs_local = any(work is None or not work.result for _, work in rows)
        names = ({player.id: player.name for team in (match.home, match.away) for player in team.players}
                 if needs_local else {})
        first_score = match.innings[0].score["runs"] if needs_local and match.innings else 0
        context = None
        commentary = []
        for event, work in reversed(rows):
            if work is None or not work.result:
                # Ground each line immediately, including deliveries whose optional narration is pending.
                facts = delivery_facts(event, names)
                if facts["phase"] == "completed" and context is None:
                    context = context_for(session, match_id)
                text = commentary_options(
                    facts, target=first_score + 1 if event.innings_number == 2 else None,
                    max_balls=match.overs_limit * 6, result=result_text(context) if context else None,
                )[0]
                source = "local"
            else:
                result = work.result or {}
                text, source = result.get("commentary"), result.get("source", "local")
            commentary.append({"sequence": event.sequence, "text": text, "source": source})
        summaries = {}
        if before is None and any(item.score["completed"] for item in match.innings):
            milestones = session.scalars(select(AIWork).where(
                AIWork.match_id == match_id, AIWork.milestone, AIWork.finished_at.is_not(None),
            ).order_by(AIWork.delivery_sequence.desc()).limit(2)).all()
            for work in milestones:
                if innings := work.result.get("innings"):
                    key = f"innings-{innings['number']}"
                    summaries[key] = {"key": key, "text": innings["text"], "source": work.result["source"]}
                if text := work.result.get("match"):
                    summaries["match"] = {"key": "match", "text": text, "source": work.result["source"]}
            if len(summaries) < sum(item.score["completed"] for item in match.innings) + (match.status == "completed"):
                context = context or context_for(session, match_id)
                for innings in context["innings"]:
                    if innings["completed"]:
                        key = f"innings-{innings['number']}"
                        if key not in summaries:
                            summaries[key] = {"key": key, "text": innings_summary(context, innings), "source": "local"}
                if match.status == "completed" and "match" not in summaries:
                    summaries["match"] = {"key": "match", "text": match_summary(context), "source": "local"}
        return Insights(commentary=commentary, summaries=[summaries[key] for key in sorted(summaries)], mode=mode)


def flagged_query(match_id):
    return (AIWork.match_id == match_id, AIWork.message_id.is_not(None),
            func.jsonb_array_length(AIWork.result.op("->")(literal_column("'labels'"))) > 0)


def flags(session, match_id, before):
    if session.get(Match, match_id) is None:
        raise ApiError(404, "match_not_found", "Match not found.")
    removed, link = removal_join()
    query = select(AIWork, ChatMessage, User.name, removed.id).join(
        ChatMessage, and_(ChatMessage.match_id == AIWork.match_id, ChatMessage.id == AIWork.message_id),
    ).join(User, User.id == ChatMessage.sender_id).outerjoin(removed, link).where(*flagged_query(match_id))
    if before is not None:
        query = query.where(AIWork.id < before)
    rows = session.execute(query.order_by(AIWork.id.desc()).limit(FLAG_PAGE_SIZE + 1)).all()
    return {"items": [{
        "id": str(work.id), "message_id": str(message.id), "sender": name, "body": message.body,
        "labels": work.result["labels"], "source": work.result["source"], "policy": work.result["policy"],
        "finished_at": work.finished_at, "reviewed_at": work.reviewed_at, "reviewer_id": work.reviewer_id,
        "removed": removal_id is not None,
    } for work, message, name, removal_id in rows[:FLAG_PAGE_SIZE]], "has_more": len(rows) > FLAG_PAGE_SIZE}


def acknowledge(session, match_id, work_id, reviewer):
    item = session.scalar(select(AIWork).where(AIWork.id == work_id, *flagged_query(match_id)).with_for_update())
    if item is None:
        raise ApiError(404, "recommendation_not_found", "Recommendation not found in this match.")
    if item.reviewed_at is None:
        item.reviewed_at = session.scalar(select(func.clock_timestamp()))
        item.reviewer_id = reviewer.id
    result = {"id": str(item.id), "reviewed_at": item.reviewed_at, "reviewer_id": item.reviewer_id}
    session.commit()
    return result
