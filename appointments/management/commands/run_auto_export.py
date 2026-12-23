from django.core.management.base import BaseCommand

from appointments.export_service import is_auto_export_due, run_export
from appointments.models import ExportLog, ExportSettings


class Command(BaseCommand):
    help = "Run scheduled automatic clinic data export (use --force to export immediately)."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Export immediately even if not due.")

    def handle(self, *args, **options):
        cfg = ExportSettings.get_solo()
        if not options["force"] and not is_auto_export_due(cfg):
            self.stdout.write("Auto export not due right now.")
            return
        trigger = ExportLog.Trigger.MANUAL if options["force"] else ExportLog.Trigger.AUTO
        log, _, fname = run_export(trigger=trigger, user=None)
        self.stdout.write(
            self.style.SUCCESS(f"Exported {fname}: Folder1=[{log.destination_1_status}] | Folder2=[{log.destination_2_status}]")
            if log.success
            else self.style.WARNING(f"Export completed with warnings ({fname}): {log.destination_1_status} | {log.destination_2_status}")
        )
