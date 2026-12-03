from .i18n import get_request_lang


def language_context(request):
    lang = get_request_lang(request)
    return {
        'lang': lang,
        'is_en': lang == 'en',
    }
