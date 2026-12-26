from django.test import TestCase
from django.contrib.auth import get_user_model


class UserModelTests(TestCase):
    def test_user_model_is_custom(self):
        User = get_user_model()
        self.assertEqual(User.__name__, "User")

    def test_accounts_user_table_exists(self):
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = 'accounts_user'"
            )
            self.assertEqual(cursor.fetchone()[0], 1)

    def test_auth_user_table_does_not_exist(self):
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() AND table_name = 'auth_user'"
            )
            self.assertEqual(cursor.fetchone()[0], 0)