"""Kağıttaki el yazısı satır etiketlerini karşılaştırılabilir hâle getirir.

Aynı protokol aydan aya farklı yazılabiliyor:
    "Under 5 hours of ST", "Under 5hrs of Screen Time*)", "under 5 hrs of screen time"
normalize_label bu farkları (büyük-küçük harf, işaretler, kısaltmalar, boşluklar) siler.
"""

import re

_ANNOTATION = re.compile(r"\*+\)?")  # "Exercise*)", "No Sugar*" gibi işaretler
_HOURS = re.compile(r"\bhours?\b")
_NUMBER_HRS = re.compile(r"(\d)\s*hrs\b")
_LITERS = re.compile(r"(?<=\d)\s*(?:liters?|litres?)\b|\b(?:liters?|litres?)\b")
_AROUND_OPERATORS = re.compile(r"\s*([/+])\s*")
_SPACES = re.compile(r"\s+")


def normalize_label(raw: str) -> str:
    label = raw.lower().strip()
    label = _ANNOTATION.sub("", label)
    label = _HOURS.sub("hrs", label)
    label = _NUMBER_HRS.sub(r"\1hrs", label)
    label = _LITERS.sub(" l", label)  # "2.5liters" -> "2.5 l"
    label = _AROUND_OPERATORS.sub(r"\1", label)
    label = _SPACES.sub(" ", label)
    return label.strip(" .")
