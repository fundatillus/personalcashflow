from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.exceptions import ValidationError

from .backends import is_locked
from .models import User


class LoginForm(AuthenticationForm):
    def get_invalid_login_error(self):
        # Shown for unknown usernames too, so it does not reveal which accounts exist.
        if is_locked(self.cleaned_data["username"]):
            return ValidationError("Too many attempts. Please try again in 15 minutes.")
        return super().get_invalid_login_error()


class SignUpForm(UserCreationForm):
    class Meta:
        model = User
        fields = ["username"]
