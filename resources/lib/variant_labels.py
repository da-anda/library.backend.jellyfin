"""The labels of a version, read from its file name as release names write them."""
import os
import re

import xbmc

# Editions as Kodi names its version types (string id, English name), or by a name of their own
EDITIONS = [
    (r"ultimate collector'?s edition", 40414, "Ultimate Collector's Edition"),
    (r"collector'?s edition", 40413, "Collector's Edition"),
    (r"director'?s cut|directors cut", 40407, "Director's Cut"),
    (r"extended(?: (?:cut|edition|version))?", 40401, 'Extended Edition'),
    (r"unrated", 40402, 'Unrated Version'),
    (r"uncut", 40403, 'Uncut Version'),
    (r"remaster(?:ed)?", 40404, 'Remastered Version'),
    (r"theatrical(?: (?:cut|edition|version))?", 40406, 'Theatrical Cut'),
    (r"special edition", 40408, 'Special Edition'),
    (r"limited edition", 40409, 'Limited Edition'),
    (r"complete edition", 40410, 'Complete Edition'),
    (r"final cut", 40411, 'The Final Cut'),
    (r"criterion(?: collection)?", 40415, 'Criterion Collection Edition'),
    (r"fan edit", 40416, 'Fan Edit'),
    (r"black (?:and|&) white", 40417, 'Black and White Edition'),
    (r"imax", 0, 'IMAX'),
    (r"open matte", 0, 'Open Matte'),
]
ANNIVERSARIES = {10: 40431, 20: 40432, 25: 40433, 30: 40434, 40: 40435, 50: 40436}
ANNIVERSARY = r"(\d+)(?:st|nd|rd|th) anniversary(?: edition)?"

# Releases, the first that matches; a remux by what it was made from
REMUX = r"\b(?:bd)?remux\b"
RELEASES = [
    (r"\buhd\b", 'UHD Blu-ray'),
    (r"\bblu-?ray\b|\bbdrip\b|\bbrrip\b", 'Blu-ray'),
    (r"\bweb-?dl\b", 'WEB-DL'),
    (r"\bwebrip\b", 'WEBRip'),
    (r"\bhdtv\b|\bpdtv\b", 'HDTV'),
    (r"\bdvd(?:rip|r|5|9)?\b", 'DVD'),
]
VIDEO_EXTENSIONS = {'mkv', 'mp4', 'm4v', 'avi', 'mov', 'wmv', 'mpg', 'mpeg', 'ts', 'm2ts', 'vob',
                    'iso', 'webm', 'strm'}

EXPLICIT_EDITION = re.compile(r"\{edition-([^}]+)\}", re.IGNORECASE)
YEAR = re.compile(r"(?<![0-9])(?:19|20)[0-9]{2}(?![0-9])")


def _localized(string_id, english):
    return (xbmc.getLocalizedString(string_id) if string_id else '') or english


def _tags(path, title):
    """The part of a file name after the title: after its last year, else after " - ", else the
    name without the title. Separators become spaces."""
    name = os.path.basename(path.replace('\\', '/').rstrip('/'))
    stem, ext = os.path.splitext(name)
    if ext[1:].lower() in VIDEO_EXTENSIONS:
        name = stem
    text = re.sub(r"[._\[\]()]+", ' ', name)
    years = list(YEAR.finditer(text))
    if years:
        return text[years[-1].end():]
    if ' - ' in text:
        return text.split(' - ', 1)[1]
    simple = text.lower()
    if title and simple.startswith(title.lower()):
        return text[len(title):]
    return text


def _edition_of(match):
    for pattern, string_id, english in EDITIONS:
        if re.fullmatch(pattern, match, re.IGNORECASE):
            return _localized(string_id, english)
    years = int(re.match(r"\d+", match).group())
    return _localized(ANNIVERSARIES.get(years, 0), f'{match.split()[0]} Anniversary Edition')


def labels_of(path, title=''):
    """The edition and release a file name gives, by their label types; empty if it gives none."""
    labels = {}
    if not path:
        return labels
    explicit = EXPLICIT_EDITION.search(path)
    tags = _tags(EXPLICIT_EDITION.sub(' ', path), title)
    if explicit:
        labels['edition'] = explicit.group(1).strip()
    else:
        alternatives = '|'.join([p for p, _, _ in EDITIONS] + [ANNIVERSARY])
        editions = []
        for match in re.finditer(rf"\b(?:{alternatives})\b", tags, re.IGNORECASE):
            edition = _edition_of(match.group())
            if edition not in editions:
                editions.append(edition)
        if editions:
            labels['edition'] = ' – '.join(editions)
    release = next((r for p, r in RELEASES if re.search(p, tags, re.IGNORECASE)), '')
    if re.search(REMUX, tags, re.IGNORECASE):
        release = f"{release or 'Blu-ray'} Remux"
    if release:
        labels['release'] = release
    return labels
