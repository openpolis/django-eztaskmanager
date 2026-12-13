"""System checks for eztaskmanager."""
from django.conf import settings
from django.core.checks import Error, register
from django.utils.module_loading import import_string

SCHEDULER_CLASS_PATH = "eztaskmanager.services.queues.Scheduler"


@register()
def check_scheduler_class(app_configs, **kwargs):
    """
    With RQ, the scheduler must be eztaskmanager's Scheduler (or a subclass).

    Periodic tasks are one-shot jobs that eztaskmanager's Scheduler puts back at
    their next occurrence after each run: with another scheduler class they would
    run once and never again.
    """
    try:
        from eztaskmanager.services.queues import Scheduler
    except ImportError:
        # django-rq or rq-scheduler not installed: RQ is not in use
        return []

    configured = getattr(settings, "RQ", {}).get("SCHEDULER_CLASS")
    if isinstance(configured, str):
        try:
            configured = import_string(configured)
        except ImportError:
            configured = None

    if isinstance(configured, type) and issubclass(configured, Scheduler):
        return []

    return [
        Error(
            "The RQ scheduler class is not eztaskmanager's Scheduler: "
            "periodic tasks would run only once.",
            hint=f'Set RQ = {{"SCHEDULER_CLASS": "{SCHEDULER_CLASS_PATH}"}} in the settings.',
            id="eztaskmanager.E001",
        )
    ]
