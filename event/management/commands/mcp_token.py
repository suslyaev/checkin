from django.core import signing
from django.core.management.base import BaseCommand, CommandError

from event.models import CustomUser

SALT = "attendly.mcp.v1"
MAX_AGE = 30 * 86400


class Command(BaseCommand):
    help = "Выпустить ключ локального MCP на 30 дней. По умолчанию только чтение."

    def add_arguments(self, parser):
        parser.add_argument("user_id", type=int)
        parser.add_argument("--write", action="store_true")

    def handle(self, user_id, write, **options):
        try:
            user = CustomUser.objects.get(pk=user_id, is_active=True, is_staff=True)
        except CustomUser.DoesNotExist:
            raise CommandError("Нужен действующий сотрудник.") from None
        return signing.dumps(
            {"uid": user.pk, "write": write, "session": user.get_session_auth_hash()},
            salt=SALT,
        )
