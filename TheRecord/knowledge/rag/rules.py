"""Admin-managed prompt rules (US8): look up the first matching PromptRule."""
from dataclasses import replace

from django.db.models import F, Q
from django.utils import timezone

from .intents import STRATEGY_BY_INTENT, classify_question


def find_rule(profile_id, question):
    from knowledge.models import PromptRule

    rules = PromptRule.objects.filter(enabled=True).filter(
        Q(care_profile__isnull=True) | Q(care_profile_id=profile_id)
    )
    for rule in rules:  # Meta.ordering: priority, then creation order.
        if rule.matches(question):
            PromptRule.objects.filter(pk=rule.pk).update(
                match_count=F("match_count") + 1, last_matched_at=timezone.now(),
            )
            return rule
    return None


def strategy_for(rule, question):
    """The rule's base strategy with the admin's instructions appended."""
    base = STRATEGY_BY_INTENT.get(rule.base_intent) or classify_question(question).strategy
    return replace(base, instructions=(
        f"{base.instructions}\n\nADMIN INSTRUCTIONS for this question (style and focus only; "
        f"the grounding and evidence rules above still apply):\n{rule.instructions.strip()}"
    ))
