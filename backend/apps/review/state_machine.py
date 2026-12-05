"""
The one place that decides which state changes are allowed. No endpoint changes
Node.state directly. Everything goes through transition().
"""

from django.db import transaction

from .models import Node, ReviewAction

S = Node.State
A = ReviewAction.Action
PROFESSOR, TA = "professor", "ta"

# (from_state, action) -> (to_state, roles allowed)
TRANSITIONS = {
    (S.TA_REVIEW, A.APPROVE): (S.PROF_REVIEW, {TA, PROFESSOR}),
    (S.TA_REVIEW, A.EDIT): (S.TA_REVIEW, {TA, PROFESSOR}),
    (S.TA_REVIEW, A.FLAG): (S.FLAGGED, {TA, PROFESSOR}),
    (S.TA_REVIEW, A.REGENERATE): (S.PROCESSING, {TA, PROFESSOR}),
    (S.FLAGGED, A.UNFLAG): (S.TA_REVIEW, {TA, PROFESSOR}),
    (S.PROF_REVIEW, A.APPROVE): (S.APPROVED, {PROFESSOR}),
    (S.PROF_REVIEW, A.EDIT): (S.PROF_REVIEW, {PROFESSOR}),
    (S.PROF_REVIEW, A.SEND_BACK): (S.REVISING, {PROFESSOR}),
}


class TransitionError(Exception):
    pass


def transition(node: Node, action: str, *, actor, role: str, comment: str = "") -> ReviewAction:
    key = (node.state, action)
    if key not in TRANSITIONS:
        raise TransitionError(f"Can't {action} a node that is {node.get_state_display().lower()}.")
    to_state, roles = TRANSITIONS[key]
    if role not in roles:
        raise TransitionError(f"Only a {' or '.join(sorted(roles))} can do that.")
    if action == A.SEND_BACK and not comment.strip():
        raise TransitionError("Sending a node back needs a comment.")

    record = ReviewAction(node=node, version=node.current_version, actor=actor, role=role,
                          action=action, comment=comment, from_state=node.state, to_state=to_state)
    node.state = to_state
    if action in (A.FLAG, A.SEND_BACK):
        # A flag's reason, or the professor's note when sending back; the TA sees it on the card.
        node.flag_reason = comment
    elif action in (A.UNFLAG, A.APPROVE):
        node.flag_reason = ""
    node.save(update_fields=["state", "flag_reason", "updated_at"])
    record.save()
    return record


def bulk_approve(nodes: list[Node], *, actor) -> list[ReviewAction]:
    """Professor approves many nodes at once. All succeed or none do."""
    with transaction.atomic():
        not_ready = [n for n in nodes if n.state != S.PROF_REVIEW]
        if not_ready:
            raise TransitionError(f"{len(not_ready)} of these nodes are not waiting for a professor yet.")
        return [transition(n, A.APPROVE, actor=actor, role=PROFESSOR) for n in nodes]


# States the AI is working in after a regenerate or send-back.
AI_WORKING = {S.PROCESSING, S.REVISING}


def finish_revision(revision_id) -> Node | None:
    """
    Close the loop after the AI prepared (or failed to prepare) a revision.

    Ready  -> the new AI version becomes current and the node returns to TA review.
    Failed -> the node keeps its current version and is flagged with the reason, so a
              person sees it instead of the node sitting in "processing" forever.
    Stale  -> nothing; someone changed the node while the AI worked.

    This is a system step, not a person's action, so it records a NodeVersion
    (via apply_revision) but no ReviewAction. Called by review.signals when the
    revise_node worker task finishes.
    """
    from apps.pipeline.models import RevisionDraft
    from apps.pipeline.service import apply_revision

    with transaction.atomic():
        revision = RevisionDraft.objects.select_for_update().get(pk=revision_id)
        node = Node.objects.select_for_update().get(pk=revision.node_id)
        if node.state not in AI_WORKING or node.current_version_id != revision.base_version_id:
            return None
        if revision.status == "ready":
            # Keep a professor's send-back note so the TA can see what was asked for.
            node.state = S.TA_REVIEW
            node.save(update_fields=["state", "updated_at"])
            apply_revision(revision.pk)
        elif revision.status == "failed":
            node.state = S.FLAGGED
            node.flag_reason = f"AI revision failed: {revision.error or 'unknown error'}"
            node.save(update_fields=["state", "flag_reason", "updated_at"])
        else:
            return None
    node.refresh_from_db()
    return node
