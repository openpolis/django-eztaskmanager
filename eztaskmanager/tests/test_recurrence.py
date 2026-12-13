"""Tests for the calendar recurrences of periodic tasks (0.6)."""
from datetime import datetime, timedelta, timezone as dt_timezone
from io import StringIO
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from django.core.checks import run_checks
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from eztaskmanager.models import AppCommand, Task
from eztaskmanager.services import recurrence, run_management_command
from eztaskmanager.services.queues import RQTaskQueueService, Scheduler

ROME = ZoneInfo("Europe/Rome")
UTC = dt_timezone.utc


def rome(*args):
    return datetime(*args, tzinfo=ROME)


class NextOccurrenceTest(SimpleTestCase):
    """next_occurrence counts from the anchor, on the local wall clock for days and longer."""

    def test_anchor_in_the_future_is_the_first_occurrence(self):
        anchor = rome(2026, 12, 20, 7, 15)
        nxt = recurrence.next_occurrence(anchor, "day", 1, after=rome(2026, 12, 13, 10, 0), tz=ROME)
        self.assertEqual(nxt, anchor)
        self.assertEqual(nxt.tzinfo, UTC)

    def test_daily_does_not_drift(self):
        """A run enqueued late does not move the next one: it is computed from the anchor."""
        anchor = rome(2025, 11, 13, 8, 15)
        # the scheduler polls every 60 s: the "after" is a few seconds past the due time
        nxt = recurrence.next_occurrence(anchor, "day", 1, after=rome(2026, 12, 13, 8, 15, 7), tz=ROME)
        self.assertEqual(nxt, rome(2026, 12, 14, 8, 15))

    def test_daily_follows_daylight_saving_time(self):
        anchor = rome(2026, 1, 10, 7, 15)  # CET, 06:15 UTC
        winter = recurrence.next_occurrence(anchor, "day", 1, after=rome(2026, 3, 28, 12, 0), tz=ROME)
        summer = recurrence.next_occurrence(anchor, "day", 1, after=rome(2026, 3, 29, 12, 0), tz=ROME)
        self.assertEqual(winter, datetime(2026, 3, 29, 5, 15, tzinfo=UTC))  # 07:15 CEST
        self.assertEqual(summer, datetime(2026, 3, 30, 5, 15, tzinfo=UTC))
        self.assertEqual(winter.astimezone(ROME).hour, 7)
        autumn = recurrence.next_occurrence(anchor, "day", 1, after=rome(2026, 10, 25, 1, 0), tz=ROME)
        self.assertEqual(autumn, datetime(2026, 10, 25, 6, 15, tzinfo=UTC))  # 07:15 CET again

    def test_time_in_the_spring_gap_moves_forward(self):
        anchor = rome(2026, 3, 1, 2, 30)
        nxt = recurrence.next_occurrence(anchor, "day", 1, after=rome(2026, 3, 29, 0, 0), tz=ROME)
        # 02:30 does not exist on 2026-03-29 in Rome: it becomes 03:30 CEST
        self.assertEqual(nxt, datetime(2026, 3, 29, 1, 30, tzinfo=UTC))

    def test_every_two_days_keeps_the_parity_of_the_anchor(self):
        anchor = rome(2026, 12, 1, 4, 0)
        nxt = recurrence.next_occurrence(anchor, "day", 2, after=rome(2026, 12, 13, 10, 0), tz=ROME)
        self.assertEqual(nxt, rome(2026, 12, 15, 4, 0))

    def test_weekly_keeps_the_weekday(self):
        anchor = rome(2026, 11, 2, 6, 0)  # a Monday
        nxt = recurrence.next_occurrence(anchor, "week", 1, after=rome(2026, 12, 13, 10, 0), tz=ROME)
        self.assertEqual(nxt, rome(2026, 12, 14, 6, 0))
        self.assertEqual(nxt.astimezone(ROME).weekday(), 0)
        # every two weeks from Nov 2: Nov 16, Nov 30, Dec 14, Dec 28
        fortnight = recurrence.next_occurrence(anchor, "week", 2, after=rome(2026, 12, 14, 10, 0), tz=ROME)
        self.assertEqual(fortnight, rome(2026, 12, 28, 6, 0))

    def test_monthly_clamps_to_the_month_length_and_comes_back(self):
        anchor = rome(2026, 1, 31, 3, 0)
        feb = recurrence.next_occurrence(anchor, "month", 1, after=rome(2026, 2, 1), tz=ROME)
        mar = recurrence.next_occurrence(anchor, "month", 1, after=rome(2026, 3, 1), tz=ROME)
        apr = recurrence.next_occurrence(anchor, "month", 1, after=rome(2026, 4, 1), tz=ROME)
        self.assertEqual(feb, rome(2026, 2, 28, 3, 0))
        self.assertEqual(mar, rome(2026, 3, 31, 3, 0))
        self.assertEqual(apr, rome(2026, 4, 30, 3, 0))

    def test_quarterly(self):
        anchor = rome(2026, 1, 15, 3, 0)
        nxt = recurrence.next_occurrence(anchor, "month", 3, after=rome(2026, 12, 13), tz=ROME)
        self.assertEqual(nxt, rome(2027, 1, 15, 3, 0))

    def test_hourly_is_absolute_time(self):
        anchor = datetime(2026, 12, 1, 0, 20, tzinfo=UTC)
        nxt = recurrence.next_occurrence(anchor, "hour", 6, after=datetime(2026, 12, 13, 13, 0, tzinfo=UTC))
        self.assertEqual(nxt, datetime(2026, 12, 13, 18, 20, tzinfo=UTC))

    def test_minutes(self):
        anchor = datetime(2026, 12, 13, 10, 3, tzinfo=UTC)
        after = datetime(2026, 12, 13, 10, 18, tzinfo=UTC)
        self.assertEqual(
            recurrence.next_occurrence(anchor, "minute", 5, after=after),
            datetime(2026, 12, 13, 10, 23, tzinfo=UTC),
        )
        # strictly after: an occurrence equal to "after" is not returned
        self.assertEqual(
            recurrence.next_occurrence(anchor, "minute", 5, after=datetime(2026, 12, 13, 10, 23, tzinfo=UTC)),
            datetime(2026, 12, 13, 10, 28, tzinfo=UTC),
        )

    def test_invalid_arguments(self):
        anchor = rome(2026, 1, 1)
        with self.assertRaises(ValueError):
            recurrence.next_occurrence(anchor, "year", 1, after=anchor)
        with self.assertRaises(ValueError):
            recurrence.next_occurrence(anchor, "day", 0, after=anchor)
        with self.assertRaises(ValueError):
            recurrence.next_occurrence(datetime(2026, 1, 1), "day", 1, after=anchor)

    def test_meta_round_trip(self):
        anchor = rome(2026, 1, 10, 7, 15)
        meta = recurrence.recurrence_meta(anchor, "day", 1, "Europe/Rome")
        self.assertEqual(
            recurrence.next_from_meta(meta, after=rome(2026, 7, 1, 12, 0)),
            rome(2026, 7, 2, 7, 15),
        )


class SchedulerTest(SimpleTestCase):
    """The Scheduler puts a recurrent job back at its next occurrence."""

    def _scheduler(self):
        scheduler = Scheduler.__new__(Scheduler)
        scheduler.connection = MagicMock()
        scheduler.log = MagicMock()
        return scheduler

    @patch("django_rq.queues.DjangoScheduler.enqueue_job")
    def test_recurrent_job_is_rescheduled(self, mock_super_enqueue):
        scheduler = self._scheduler()
        job = MagicMock(id="job-1")
        job.meta = {recurrence.META_KEY: recurrence.recurrence_meta(rome(2026, 1, 10, 7, 15), "day", 1, "Europe/Rome")}

        with patch("eztaskmanager.services.queues.timezone.now", return_value=rome(2026, 7, 1, 7, 15, 9)):
            scheduler.enqueue_job(job)

        mock_super_enqueue.assert_called_once_with(job)
        expected = int(rome(2026, 7, 2, 7, 15).timestamp())
        scheduler.connection.zadd.assert_called_once_with(scheduler.scheduled_jobs_key, {"job-1": expected})

    @patch("django_rq.queues.DjangoScheduler.enqueue_job")
    def test_one_off_job_is_not_rescheduled(self, mock_super_enqueue):
        scheduler = self._scheduler()
        job = MagicMock(id="job-2")
        job.meta = {}
        scheduler.enqueue_job(job)
        mock_super_enqueue.assert_called_once_with(job)
        scheduler.connection.zadd.assert_not_called()


class SchedulerClassCheckTest(SimpleTestCase):

    def _errors(self):
        return [e for e in run_checks() if e.id == "eztaskmanager.E001"]

    def test_configured(self):
        self.assertEqual(self._errors(), [])

    @override_settings(RQ={})
    def test_missing(self):
        self.assertEqual(len(self._errors()), 1)

    @override_settings(RQ={"SCHEDULER_CLASS": "django_rq.queues.DjangoScheduler"})
    def test_other_class(self):
        self.assertEqual(len(self._errors()), 1)


@patch("django_rq.get_queue", return_value=MagicMock())
@patch("django_rq.get_scheduler", return_value=MagicMock())
class AddPeriodicTaskTest(TestCase):
    """add() of a periodic task."""

    def setUp(self):
        command = AppCommand.objects.create(name="test_command", app_name="eztaskmanager")
        self.task = Task.objects.create(
            name="daily", command=command,
            scheduling=rome(2025, 11, 13, 8, 15),
            repetition_period=Task.REPETITION_PERIOD_DAY, repetition_rate=1,
        )

    def test_past_scheduling_starts_at_the_next_occurrence(self, mock_get_scheduler, mock_get_queue):
        service = RQTaskQueueService()
        service.scheduler.schedule.return_value = MagicMock(id="new-job")
        service.scheduler.get_jobs.return_value = []
        with patch("eztaskmanager.services.queues.timezone.now", return_value=rome(2026, 12, 13, 10, 0)):
            service.add(self.task)
        first_run = service.scheduler.schedule.call_args.args[0]
        self.assertEqual(first_run, rome(2026, 12, 14, 8, 15))
        self.assertEqual(self.task.status, Task.STATUS_SCHEDULED)
        self.assertEqual(self.task.scheduled_job_id, "new-job")

    @patch("eztaskmanager.services.queues.EZTASKMANAGER_JOB_TIMEOUT", new=6 * 3600)
    def test_job_timeout_is_passed(self, mock_get_scheduler, mock_get_queue):
        service = RQTaskQueueService()
        service.scheduler.schedule.return_value = MagicMock(id="new-job")
        service.scheduler.get_jobs.return_value = []
        service.add(self.task)
        self.assertEqual(service.scheduler.schedule.call_args.kwargs["timeout"], 6 * 3600)

        self.task.scheduling = None
        service.add(self.task)
        service.queue.enqueue.assert_called_once()
        self.assertEqual(service.queue.enqueue.call_args.kwargs["job_timeout"], 6 * 3600)

    @patch("eztaskmanager.services.queues.EZTASKMANAGER_QUEUE_NAME", new="tasks")
    def test_queue_name(self, mock_get_scheduler, mock_get_queue):
        RQTaskQueueService()
        mock_get_queue.assert_called_with("tasks")
        mock_get_scheduler.assert_called_with("tasks", interval=60)


class TaskPeriodicityTest(TestCase):

    def setUp(self):
        self.command = AppCommand.objects.create(name="test_command", app_name="eztaskmanager")

    def test_blank_period_is_not_periodic(self):
        task = Task(name="t", command=self.command, repetition_period="", repetition_rate=3)
        self.assertFalse(task.is_periodic)

    def test_clean_requires_both_period_and_rate(self):
        task = Task(name="t", command=self.command, scheduling=timezone.now(), repetition_period="day")
        with self.assertRaises(ValidationError):
            task.clean()

    def test_clean_requires_scheduling_for_periodic(self):
        task = Task(name="t", command=self.command, repetition_period="week", repetition_rate=1)
        with self.assertRaises(ValidationError):
            task.clean()

    def test_week_is_a_choice(self):
        self.assertIn(Task.REPETITION_PERIOD_WEEK, dict(Task.REPETITION_PERIOD_CHOICES))


class RunKeepsAdminChangesTest(TestCase):
    """A task stopped from the admin during a run stays stopped after the run."""

    def setUp(self):
        command = AppCommand.objects.create(name="test_command", app_name="eztaskmanager")
        self.task = Task.objects.create(
            name="long", command=command, status=Task.STATUS_SCHEDULED, scheduled_job_id="job-1",
            scheduling=rome(2025, 11, 13, 8, 15),
            repetition_period=Task.REPETITION_PERIOD_DAY, repetition_rate=1,
        )

    def _run(self, during_run):
        service = MagicMock()
        service.fetch_job_with_next_time.return_value = (None, None)
        with patch("eztaskmanager.services.get_task_service", return_value=service), \
                patch("eztaskmanager.services.emit_notifications"), \
                patch("eztaskmanager.services.call_command", side_effect=lambda *a, **k: during_run()):
            run_management_command(self.task.id)
        self.task.refresh_from_db()

    def test_stopped_during_the_run(self):
        def stop():
            Task.objects.filter(id=self.task.id).update(status=Task.STATUS_IDLE, scheduled_job_id=None)
        self._run(stop)
        self.assertEqual(self.task.status, Task.STATUS_IDLE)
        self.assertIsNone(self.task.scheduled_job_id)

    def test_renamed_during_the_run(self):
        def rename():
            Task.objects.filter(id=self.task.id).update(name="renamed")
        self._run(rename)
        self.assertEqual(self.task.name, "renamed")
        self.assertEqual(self.task.status, Task.STATUS_SCHEDULED)
        self.assertEqual(self.task.scheduled_job_id, "job-1")
        self.assertIsNotNone(self.task.cached_last_invocation_datetime)


class RescheduleTasksCommandTest(TestCase):

    def setUp(self):
        command = AppCommand.objects.create(name="test_command", app_name="eztaskmanager")
        self.periodic = Task.objects.create(
            name="periodic", command=command, status=Task.STATUS_SCHEDULED, scheduled_job_id="old",
            scheduling=rome(2025, 11, 13, 8, 15),
            repetition_period=Task.REPETITION_PERIOD_DAY, repetition_rate=1,
        )
        self.past_one_off = Task.objects.create(
            name="one-off", command=command, status=Task.STATUS_SCHEDULED,
            scheduling=timezone.now() - timedelta(days=1),
        )
        Task.objects.create(name="idle", command=command)

    @patch("eztaskmanager.management.commands.reschedule_tasks.get_task_service")
    def test_reschedules_periodic_and_skips_past_one_off(self, mock_get_service):
        service = mock_get_service.return_value
        out = StringIO()
        call_command("reschedule_tasks", stdout=out)
        service.add.assert_called_once()
        self.assertEqual(service.add.call_args.args[0].id, self.periodic.id)
        self.assertIn("1 tasks rescheduled, 1 skipped", out.getvalue())

    @patch("eztaskmanager.management.commands.reschedule_tasks.get_task_service")
    def test_dry_run_changes_nothing(self, mock_get_service):
        service = mock_get_service.return_value
        service.next_periodic_time.return_value = rome(2026, 12, 14, 8, 15)
        out = StringIO()
        call_command("reschedule_tasks", "--dry-run", stdout=out)
        service.add.assert_not_called()
        self.assertIn("would reschedule", out.getvalue())
