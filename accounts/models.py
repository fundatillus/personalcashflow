from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Custom user from day one, because swapping it in later is painful."""
