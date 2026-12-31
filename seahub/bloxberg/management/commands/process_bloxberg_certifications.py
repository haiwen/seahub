import time

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from ...manager import process_pending_certifications
from ...settings import is_bloxberg_enabled


class Command(BaseCommand):
    help = 'Process pending Bloxberg certifications.'
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='Process available tasks and exit.')
        parser.add_argument('--interval', type=int, default=30, help='Seconds between checks for available tasks.')

    def handle(self, *args, **options):
        if not is_bloxberg_enabled():
            self.stdout.write('Bloxberg certification is disabled.')
            return
        if options['once']:
            process_pending_certifications()
            return
        interval = options['interval']
        if interval <= 0:
            raise CommandError('--interval must be positive.')
        while is_bloxberg_enabled():
            close_old_connections()
            process_pending_certifications()
            time.sleep(interval)
