"""Password checks that slow down guessing.

This sits in the authentication backend so it covers every way to log in, including the
admin site. Counts are kept in memory for each server process, and hold no plain usernames.
"""

import hashlib

from django.contrib.auth.backends import ModelBackend
from django.core.cache import cache

MAX_ATTEMPTS = 10
WINDOW_SECONDS = 15 * 60


def _key(username: str) -> str:
    return "login:" + hashlib.sha256(username.casefold().encode()).hexdigest()


def is_locked(username: str) -> bool:
    return cache.get(_key(username), 0) >= MAX_ATTEMPTS


class ThrottledModelBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        key = _key(username)
        # Count first, so simultaneous guesses cannot slip past the limit. The window
        # starts at the first attempt and is not extended by later ones.
        cache.add(key, 0, WINDOW_SECONDS)
        if cache.incr(key) > MAX_ATTEMPTS:
            return None
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if user is not None:
            cache.delete(key)
        return user
