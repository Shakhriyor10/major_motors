from django.conf import settings
from django.utils import translation


class LanguageMiddleware:
    """Language chosen in the menu (a cookie). Russian until one is chosen, whatever the browser asks for."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        language = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME)
        if language not in dict(settings.LANGUAGES):
            language = settings.LANGUAGE_CODE
        with translation.override(language):
            request.LANGUAGE_CODE = language
            response = self.get_response(request)
        response.headers.setdefault('Content-Language', language)
        return response


def languages(request):
    current = translation.get_language()
    return {
        'ui_language': current,
        'ui_languages': [
            {'code': code, 'name': name, 'short': code.upper(), 'current': code == current}
            for code, name in settings.LANGUAGES
        ],
    }
