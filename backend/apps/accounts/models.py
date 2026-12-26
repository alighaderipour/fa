from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Approved Phase 0 v2.6.2 user model.

    Physical table: accounts_user (DATABASE_SCHEMA.md §1).
    AUTH_USER_MODEL = "accounts.User".
    No fields are removed; all AbstractUser fields are inherited.
    """

    class Meta:
        db_table = "accounts_user"
        verbose_name = "user"
        verbose_name_plural = "users"