"""
Lane D's completion hook for Lane C's revise_node task.

Lane C's task only prepares a revision draft (see apps.pipeline.service). When the
worker finishes running it, successfully or not, this hands the result to
state_machine.finish_revision, which applies a ready draft or flags the node if the
AI failed. Retries (draft still "running") are ignored until the final attempt.
"""

from celery.signals import task_postrun

REVISE_TASK = "apps.pipeline.tasks.revise_node"


@task_postrun.connect
def finish_revision_after_revise(sender=None, task_id=None, task=None, args=None, kwargs=None, state=None, **_):
    if getattr(task, "name", None) != REVISE_TASK:
        return
    revision_id = (args or [None])[0] or (kwargs or {}).get("revision_id")
    if not revision_id:
        return
    from .state_machine import finish_revision

    finish_revision(revision_id)
