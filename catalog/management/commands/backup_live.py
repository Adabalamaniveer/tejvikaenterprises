"""Copy the live website's data to this computer: saves a dated backup file in backups/ and replaces the
local database with the same data. Run it through backup_live.sh, which supplies the live database address.

To restore the live site from a backup file:
    DATABASE_URL="<live url>" python manage.py loaddata backups/tejvika-<date>.json
"""
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction

BACKUP_DIR = Path(settings.BASE_DIR) / "backups"
KEEP = 60  # newest backup files to keep
# Rebuilt automatically, or not worth keeping.
EXCLUDE = ["contenttypes", "auth.permission", "sessions", "admin.logentry"]


class Command(BaseCommand):
    help = "Back up the live website's data and copy it into the local database."

    def add_arguments(self, parser):
        parser.add_argument("--file-only", action="store_true", help="Only save the backup file; leave the local database alone.")

    def handle(self, *args, file_only=False, **options):
        if "live" not in settings.DATABASES:
            raise CommandError("LIVE_DATABASE_URL isn't set – run this through backup_live.sh.")
        # Never let the copy step wipe a server database: the local side must be the SQLite file.
        if connections["default"].vendor != "sqlite":
            raise CommandError("The local database isn't SQLite – unset DATABASE_URL so the live data can't be overwritten.")

        BACKUP_DIR.mkdir(exist_ok=True)
        backup = BACKUP_DIR / f"tejvika-{datetime.now():%Y%m%d-%H%M}.json"
        try:
            call_command("dumpdata", database="live", natural_foreign=True, exclude=EXCLUDE, indent=1, output=str(backup), verbosity=0)
        except Exception:
            backup.unlink(missing_ok=True)  # don't leave a half-written file that looks like a backup
            raise
        backup.chmod(0o600)  # customer details
        self.stdout.write(f"Saved {backup.relative_to(settings.BASE_DIR)} ({backup.stat().st_size // 1024} KB)")

        for old in sorted(BACKUP_DIR.glob("tejvika-*.json"))[:-KEEP]:
            old.unlink()

        if not file_only:
            call_command("migrate", verbosity=0)
            with transaction.atomic():
                call_command("flush", interactive=False, verbosity=0)
                call_command("loaddata", str(backup), verbosity=0)
            self.stdout.write("Local database now matches the live website.")
