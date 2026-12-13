"""Reschedule every scheduled task with the current scheduling logic."""
from django.core.management import BaseCommand
from django.utils import timezone

from eztaskmanager.models import Task
from eztaskmanager.services.queues import TaskQueueException, get_task_service


class Command(BaseCommand):
    """
    Reschedule every task in the SCHEDULED status.

    Each task's job is cancelled and created again: run it after upgrading from
    0.5, whose periodic tasks are interval jobs that drift, or after restoring
    Redis. A periodic task starts at its next occurrence; a one-off task whose
    scheduling is in the past is left as it is and listed.
    """

    help = "Reschedule every scheduled task (cancel its job and create it again)."

    def add_arguments(self, parser):
        """Add the --dry-run option."""
        parser.add_argument(
            "--dry-run", action="store_true",
            help="List what would be rescheduled, without changing anything.",
        )

    def handle(self, *args, **options):
        """Reschedule the tasks."""
        dry_run = options["dry_run"]
        service = get_task_service()
        now = timezone.now()
        n_done, n_skipped = 0, 0

        for task in Task.objects.filter(status=Task.STATUS_SCHEDULED).order_by("id"):
            if not task.scheduling:
                self.stdout.write(f"skipped  #{task.id} {task.name}: no scheduling")
                n_skipped += 1
                continue
            if not task.is_periodic and task.scheduling < now:
                self.stdout.write(f"skipped  #{task.id} {task.name}: one-off scheduling in the past")
                n_skipped += 1
                continue

            if dry_run:
                when = service.next_periodic_time(task) if task.is_periodic else task.scheduling
                self.stdout.write(f"would reschedule #{task.id} {task.name} at {when.isoformat()}")
                n_done += 1
                continue

            try:
                service.add(task)
            except TaskQueueException as e:
                self.stderr.write(f"failed   #{task.id} {task.name}: {e}")
                n_skipped += 1
                continue
            self.stdout.write(f"rescheduled #{task.id} {task.name}, next run {task.cached_next_ride}")
            n_done += 1

        verb = "would be rescheduled" if dry_run else "rescheduled"
        self.stdout.write(f"{n_done} tasks {verb}, {n_skipped} skipped.")
