from django.utils.cache import add_never_cache_headers


class PrivateResponseMiddleware:
    """Stop browsers and proxies from storing pages shown to a signed-in user."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.user.is_authenticated:
            add_never_cache_headers(response)
        return response
