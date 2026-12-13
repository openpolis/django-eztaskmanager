"""Define settings for the taskmanager app."""

from typing import Any, Dict, Optional

from django.conf import settings as django_project_settings

EZTASKMANAGER_QUEUE_SERVICE_TYPE: str = getattr(
    django_project_settings, "EZTASKMANAGER_QUEUE_SERVICE_TYPE", 'RQ'
)

EZTASKMANAGER_QUEUE_NAME: str = getattr(
    django_project_settings, "EZTASKMANAGER_QUEUE_NAME", 'default'
)
"""Name of the RQ queue (a key of ``RQ_QUEUES``) where tasks are enqueued and scheduled."""

EZTASKMANAGER_JOB_TIMEOUT: Optional[int] = getattr(
    django_project_settings, "EZTASKMANAGER_JOB_TIMEOUT", None
)
"""
Maximum duration of a task run, in seconds; the worker kills the run after it.

Applies to immediate and scheduled runs alike. When ``None``, the ``DEFAULT_TIMEOUT``
of the queue in ``RQ_QUEUES`` applies (and RQ's own 180 seconds if that is not set).
Use -1 for no limit.
"""

EZTASKMANAGER_BASE_URL: Optional[str] = getattr(
    django_project_settings, "EZTASKMANAGER_BASE_URL", None
)

EZTASKMANAGER_N_LINES_IN_REPORT_LOG: int = getattr(
    django_project_settings, "EZTASKMANAGER_N_LINES_IN_REPORT_LOG", 10
)

EZTASKMANAGER_N_REPORTS_INLINE: int = getattr(
    django_project_settings, "EZTASKMANAGER_N_REPORTS_INLINE", 5
)

EZTASKMANAGER_SHOW_LOGVIEWER_LINK: bool = getattr(
    django_project_settings, "EZTASKMANAGER_SHOW_LOGVIEWER_LINK", True
)

EZTASKMANAGER_USE_FILTER_COLLAPSE: bool = getattr(
    django_project_settings, "EZTASKMANAGER_USE_FILTER_COLLAPSE", True
)

EZTASKMANAGER_NOTIFICATION_HANDLERS: Dict[str, Dict[str, Any]] = getattr(
    django_project_settings, "EZTASKMANAGER_NOTIFICATION_HANDLERS", {}
)
"""
Configure notification handlers.

Example:

    EZTASKMANAGER_NOTIFICATION_HANDLERS = {
        "slack": {
            "class": "eztaskmanager.services.notifications.SlackNotificationHandler",
            "level": "warnings",
            "token": "<token>",
            "channel": "id-or-name-of-channel",
        },
        "slack-all": {
            "class": "eztaskmanager.services.notifications.SlackNotificationHandler",
            "level": "ok",
            "token": "<token>",
            "channel": "id-or-name-of-channel",
        },
        "slack-failures": {
            "class": "eztaskmanager.services.notifications.SlackNotificationHandler",
            "level": "failed",
            "token": "<token>",
            "channel": "id-or-name-of-channel",
        },
        "email-failures": {
            "class": "eztaskmanager.services.notifications.EmailNotificationHandler",
            "level": "failed",
            "from_email": "admin@example.com",
            "recipients": ["admin@example.com",],
        },
    }

NOTE: Email feature relies on Django built-in `send_mail()`.
Thus, an email backend (e.g. SMTP) should be configured by setting these options:
- EMAIL_HOST
- EMAIL_PORT
- EMAIL_HOST_USER
- EMAIL_HOST_PASSWORD

"""
