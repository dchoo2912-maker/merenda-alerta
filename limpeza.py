"""
Removes personal data from texts before we save them.

It finds CPF and RG numbers, emails and phone numbers by their format.
It CANNOT find people's names, so always review texts before publishing them.
"""

import re

PATTERNS = [
    # CPF with dots, also when partly hidden: 123.456.789-00 or 123.***.***-00
    (re.compile(r"(?<![\d.*])[\d*]{3}\s?\.\s?[\d*]{3}\s?\.\s?[\d*]{3}\s?[-–/]\s?[\d*]{2}(?![\d*])"),
     "[CPF removido]"),
    # CPF without dots: 11 digits together
    (re.compile(r"(?<!\d)\d{11}(?!\d)"), "[CPF removido]"),
    (re.compile(r"\bRG\b[^\d*]{0,10}[\d*][\d.*xX-]{4,}"), "[RG removido]"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[email removido]"),
    # Phones: (11) 1234-5678, also when the text is cut in the middle
    (re.compile(r"\(\s?\d{2,3}\s?\)\s?\d{4,5}(?:\s?[-–.\s]\s?\d{0,4}|\d{4})?(?!\d)"), "[telefone removido]"),
]


def clean_text(text):
    """Return the text without personal data and without extra spaces."""
    text = " ".join((text or "").split())
    for pattern, replacement in PATTERNS:
        text = pattern.sub(replacement, text)
    return text
