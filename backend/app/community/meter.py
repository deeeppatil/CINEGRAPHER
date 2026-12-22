from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import today
from ..models import VOTE_CHOICES, MeterVote


def is_released(day):
    return day is not None and day <= today()


def summarize(counts, minimum):
    total = sum(counts.values())
    highest = max(counts.values())
    leaders = [choice for choice in VOTE_CHOICES if counts[choice] == highest]
    if total < minimum:
        verdict = "Not enough votes yet"
    elif len(leaders) > 1:
        verdict = "Mixed"
    else:
        verdict = VOTE_CHOICES[leaders[0]]

    return {
        "total_votes": total,
        "minimum_votes": minimum,
        "verdict": verdict,
        "choices": [
            {
                "choice": choice,
                "label": label,
                "count": counts[choice],
                "percentage": float(round(counts[choice] * 100 / total, 2)) if total else 0.0,
            }
            for choice, label in VOTE_CHOICES.items()
        ],
    }


def snapshot(db: Session, movie, user, region, release_date):
    # Calculate the totals and the viewer's choice in the same database snapshot.
    own = func.count(MeterVote.id).filter(MeterVote.user_id == (user.id if user else None))
    rows = db.execute(select(MeterVote.choice, func.count(MeterVote.id), own)
                      .where(MeterVote.movie_id == movie.id).group_by(MeterVote.choice))
    counts = dict.fromkeys(VOTE_CHOICES, 0)
    mine = None
    for choice, votes, own_votes in rows:
        counts[choice] = votes
        if own_votes:
            mine = choice
    released = is_released(release_date)
    return {
        **summarize(counts, settings.METER_MIN_VOTES),
        "my_vote": mine,
        "region": region,
        "release_date": release_date,
        "released": released,
        "can_vote": user is not None and released,
    }
