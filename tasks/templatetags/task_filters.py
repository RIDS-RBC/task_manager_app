from django import template
from django.utils.html import strip_tags
import re

register = template.Library()

@register.filter(name='clean_description')
def clean_description(value):
    """Clean HTML tags and entities from text"""
    if not value:
        return ""
    
    # First strip HTML tags
    cleaned = strip_tags(value)
    
    # Replace HTML entities
    entities = {
        '&rsquo;': "'",
        '&lsquo;': "'",
        '&ndash;': "-",
        '&mdash;': "-",
        '&nbsp;': " ",
        '&quot;': '"',
        '&ldquo;': '"',
        '&rdquo;': '"',
        '&amp;': '&',
        '&#39;': "'",
        '&hellip;': "...",
        '&gt;': ">",
        '&lt;': "<",
        '&deg;': "°",
        '&copy;': "©",
        '&reg;': "®",
        '&trade;': "™",
        '&euro;': "€",
        '&pound;': "£",
        '&cent;': "¢",
        '&micro;': "µ",
        '&para;': "¶",
        '&sect;': "§"
    }
    
    for entity, replacement in entities.items():
        cleaned = cleaned.replace(entity, replacement)
    
    # Remove multiple spaces and normalize newlines
    cleaned = re.sub(r'\s+', ' ', cleaned)
    # Remove any remaining HTML tags
    cleaned = re.sub(r'<[^>]+>', '', cleaned)
    return cleaned.strip()