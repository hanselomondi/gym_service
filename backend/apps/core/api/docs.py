"""The API docs page and the page its sign-in returns to.

Signing in opens Keycloak in a popup, and the popup hands the code back through
window.opener. Django's default Cross-Origin-Opener-Policy (same-origin) cuts that link as
soon as the popup leaves our origin, so these two pages relax it: the docs page keeps its
popups, and the return page stays reachable from the page that opened it.
"""

from django.http import HttpResponse
from django.templatetags.static import static
from drf_spectacular.utils import extend_schema
from drf_spectacular.views import SpectacularSwaggerView


class DocsView(SpectacularSwaggerView):
    @extend_schema(exclude=True)
    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        response["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
        return response


def docs_sign_in_return(request):
    script = static("drf_spectacular_sidecar/swagger-ui-dist/oauth2-redirect.js")
    response = HttpResponse(f'<!doctype html>\n<html lang="en"><body><script src="{script}"></script></body></html>')
    response["Cross-Origin-Opener-Policy"] = "unsafe-none"
    return response
