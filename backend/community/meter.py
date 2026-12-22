from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone

from .models import MeterVote, VoteChoice


def is_released(day):
    return day is not None and day <= timezone.localdate()


def summarize(counts, minimum):
    total = sum(counts.values())
    highest = max(counts.values())
    leaders = [choice for choice in VoteChoice if counts[choice] == highest]
    if total < minimum:
        verdict = "Not enough votes yet"
    elif len(leaders) > 1:
        verdict = "Mixed"
    else:
        verdict = leaders[0].label

    return {
        "total_votes": total,
        "minimum_votes": minimum,
        "verdict": verdict,
        "choices": [
            {
                "choice": choice.value,
                "label": choice.label,
                "count": counts[choice],
                "percentage": round(counts[choice] * 100 / total, 2) if total else 0,
            }
            for choice in VoteChoice
        ],
    }


def snapshot(movie, user, region, release_date):
    # Calculate the totals and the viewer's choice in the same database snapshot.
    rows = MeterVote.objects.filter(movie=movie).values("choice").annotate(
        votes=Count("pk"), own=Count("pk", filter=Q(user_id=user.pk)),
    )
    counts = dict.fromkeys(VoteChoice.values, 0)
    mine = None
    for row in rows:
        counts[row["choice"]] = row["votes"]
        if row["own"]:
            mine = row["choice"]
    released = is_released(release_date)
    return {
        **summarize(counts, settings.METER_MIN_VOTES),
        "my_vote": mine,
        "region": region,
        "release_date": release_date,
        "released": released,
        "can_vote": user.is_authenticated and released,
    }
