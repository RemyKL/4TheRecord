from math import ceil

from django.db.models import Avg, Count, Q
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from knowledge.access import can_access_chat
from knowledge.models import CareProfile
from .models import QueryLog


@never_cache
@require_GET
def index(request):
    if not can_access_chat(request.user):
        return render(request, "knowledge/chat_access.html", status=403)

    summary = QueryLog.objects.aggregate(
        query_count=Count("pk"),
        average_response_time_ms=Avg("response_time_ms"),
        **{
            f"status_{status}": Count("pk", filter=Q(status=status))
            for status, _ in QueryLog.Status.choices
        },
        error_count=Count(
            "pk",
            filter=Q(status__in=(
                QueryLog.Status.UNAVAILABLE,
                QueryLog.Status.INVALID_RESPONSE,
                QueryLog.Status.ERROR,
            )),
        ),
    )
    status_counts = [
        {"label": label, "count": summary[f"status_{status}"]}
        for status, label in QueryLog.Status.choices
    ]
    query_count = summary["query_count"]
    summary["failure_rate_percent"] = (
        summary["error_count"] / query_count * 100 if query_count else None
    )
    summary["p95_response_time_ms"] = (
        QueryLog.objects.order_by("response_time_ms")
        .values_list("response_time_ms", flat=True)[ceil(0.95 * query_count) - 1]
        if query_count else None
    )
    entries = QueryLog.objects.all()[:100]
    profile = CareProfile.objects.filter(display_name__regex=r"^\[DEMO\]").order_by("pk").first()
    return render(request, "log/index.html", {
        **summary,
        "status_counts": status_counts,
        "entries": entries,
        "profile": profile,
        "active_page": "logs",
        "can_chat": True,
    })
