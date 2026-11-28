from django.conf import settings


def public_url(path: str) -> str:
    """
    Build an absolute, externally reachable URL for use outside of a request/response cycle,
    such as in emails or background jobs. Deliberately settings-based instead of
    request.build_absolute_uri(), so it works without a request and stays correct
    regardless of how proxies forward the Host header.
    """
    return f"{settings.PUBLIC_BASE_URL}{path}"
