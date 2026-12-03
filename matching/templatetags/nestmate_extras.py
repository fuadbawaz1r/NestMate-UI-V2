from django import template

from matching.i18n import translate_reason, translate_size_note, translate_text

register = template.Library()


@register.filter
def rupiah(value):
    try:
        amount = int(value)
    except (TypeError, ValueError):
        return value
    return f"Rp {amount:,}".replace(",", ".")


@register.filter
def sleep_label(value, lang='id'):
    if lang == 'en':
        mapping = {
            'early': 'Early Bird (< 22:30)',
            'night': 'Night Owl (> 23:30)',
            'flex': 'Flexible',
        }
    else:
        mapping = {
            'early': 'Early Bird (< 22.30)',
            'night': 'Night Owl (> 23.30)',
            'flex': 'Fleksibel',
        }
    return mapping.get(value, value)


@register.filter
def status_badge(value, lang='id'):
    labels_en = {
        'survey': 'Fill Survey',
        'looking': 'Looking for Roommate',
        'matched': 'Mutual Match',
        'confirmed': 'Confirmed',
        'waitlisted': 'Waitlisted',
        'assigned': 'Room Assigned',
        'cancelled': 'Cancelled',
    }
    labels_id = {
        'survey': 'Isi Survey',
        'looking': 'Mencari Roommate',
        'matched': 'Mutual Match',
        'confirmed': 'Terkonfirmasi',
        'waitlisted': 'Waitlist',
        'assigned': 'Kamar Ditetapkan',
        'cancelled': 'Dibatalkan',
    }
    styles = {
        'survey': 'bg-stone-100 text-stone-700 border-stone-300',
        'looking': 'bg-ui-tint text-ui-bronze border-amber-300',
        'matched': 'bg-sky-50 text-sky-900 border-sky-200',
        'confirmed': 'bg-emerald-50 text-emerald-900 border-emerald-200',
        'waitlisted': 'bg-amber-50 text-amber-900 border-amber-300',
        'assigned': 'bg-ink text-ui-yellow border-ink',
        'cancelled': 'bg-rose-50 text-rose-800 border-rose-200',
    }
    label = (labels_en if lang == 'en' else labels_id).get(value, value)
    style = styles.get(value, 'bg-stone-100 text-stone-700 border-stone-300')
    return (label, style)


@register.simple_tag(takes_context=True)
def bi(context, id_text, en_text):
    return en_text if context.get('lang') == 'en' else id_text


@register.simple_tag(takes_context=True)
def bi_reason(context, reason):
    return translate_reason(reason, context.get('lang', 'id'))


@register.simple_tag(takes_context=True)
def bi_text(context, text):
    return translate_text(text, context.get('lang', 'id'))


@register.filter
def bi_size(value, lang='id'):
    return translate_size_note(value, lang)

