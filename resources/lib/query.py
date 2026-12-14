"""Kodi's library query (CLibraryQuery JSON) translated to Jellyfin's /Items parameters.

A backend applies every rule of a query or refuses it, so only rules Jellyfin can apply exactly are
translated; any other field, operator or combination raises Unsupported, and the request is
refused. "Last played is set", which the recently played listings ask for, has no parameter: it is
applied to the answer, which is exact as long as the listing is sorted by last played, newest
first (items never played come last), so it is accepted only then.
"""
import json


class Unsupported(Exception):
    """The request has something this backend can't apply."""


# Rule fields matched by value, and the /Items parameter taking the values (pipe separated)
VALUE_PARAMS = {'genre': 'genres', 'tag': 'tags', 'studio': 'studios', 'year': 'years'}
# Rule fields naming a person, and Jellyfin's person type
PERSON_TYPES = {'actor': 'Actor', 'director': 'Director', 'writers': 'Writer'}
ARTIST_PARAMS = {'artist', 'albumartist'}

# Kodi's sort methods and Jellyfin's sortBy
SORTS = {
    'label': 'SortName', 'title': 'SortName', 'sorttitle': 'SortName',
    'originaltitle': 'Name', 'year': 'ProductionYear,SortName',
    'dateadded': 'DateCreated,SortName', 'lastplayed': 'DatePlayed,SortName',
    'playcount': 'PlayCount,SortName', 'rating': 'CommunityRating,SortName',
    'random': 'Random', 'episode': 'ParentIndexNumber,IndexNumber',
    'season': 'IndexNumber', 'track': 'ParentIndexNumber,IndexNumber',
    'album': 'Album,SortName', 'artist': 'AlbumArtist,SortName',
    'tvshowtitle': 'SeriesSortName,SortName', 'time': 'Runtime,SortName',
    'mpaa': 'OfficialRating,SortName', 'studio': 'Studio,SortName',
    'originaldate': 'PremiereDate,SortName', 'date': 'PremiereDate,SortName',
}
# The order of a listing that names none, by Kodi's media type
DEFAULT_SORTS = {'season': 'IndexNumber', 'episode': 'ParentIndexNumber,IndexNumber',
                 'song': 'ParentIndexNumber,IndexNumber,SortName'}


def _values(rule):
    value = rule.get('value', [])
    return [str(v) for v in (value if isinstance(value, list) else [value])]


class Query:
    """A request's query as /Items parameters, the order and limit it asks for, and what is left to
    apply to the answer."""

    def __init__(self, text):
        spec = json.loads(text) if text else {}
        if spec.get('group'):
            raise Unsupported('group')
        self.params = {}
        # The date items must have been played after; applied to the answer
        self.played_after = None
        # The roles artists must have; None for any
        self.roles = None
        rules = spec.get('rules')
        if rules:
            self._add(rules)
        order = spec.get('order', {})
        self.order = order.get('method', '')
        self.descending = order.get('direction') == 'descending'
        self.limit = spec.get('limit', 0)

    def _add(self, node):
        if 'or' in node:
            self._add_any(node['or'])
            return
        for rule in node.get('and', [node] if 'field' in node else []):
            if 'and' in rule:
                self._add(rule)
            elif 'or' in rule:
                self._add_any(rule['or'])
            else:
                self._add_rule(rule)

    def _add_any(self, rules):
        """Rules of which any applies: only "is" rules of one value field, which Jellyfin's value
        parameters take as alternatives."""
        fields = {r.get('field') for r in rules}
        if len(fields) != 1 or any('field' not in r or r.get('operator') != 'is' for r in rules) \
                or next(iter(fields)) not in VALUE_PARAMS:
            raise Unsupported('a combination other than alternative values')
        values = [v for r in rules for v in _values(r)]
        self._set_values(next(iter(fields)), values)

    def _set_values(self, field, values):
        param = VALUE_PARAMS[field]
        if param in self.params:
            raise Unsupported(f'two rules on {field}')
        separator = ',' if field == 'year' else '|'
        self.params[param] = separator.join(values)

    def _add_rule(self, rule):
        field, operator, values = rule.get('field'), rule.get('operator'), _values(rule)
        if field == 'inprogress' and operator in ('true', 'false'):
            if operator == 'false':
                raise Unsupported('not in progress')
            self._add_filter('IsResumable')
        elif field == 'playcount' and (operator, values) in (('is', ['0']), ('lessthan', ['1'])):
            self._set('isPlayed', False)
        elif field == 'playcount' and (operator, values) in (('greaterthan', ['0']),
                                                             ('isnot', ['0'])):
            self._set('isPlayed', True)
        elif field == 'lastplayed' and operator == 'after' and values:
            self.played_after = values[0]
        elif field in VALUE_PARAMS and operator == 'is':
            self._set_values(field, values)
        elif field in PERSON_TYPES and operator == 'is' and len(values) == 1:
            self._set('person', values[0])
            self._set('personTypes', PERSON_TYPES[field])
        elif field == 'title' and operator == 'startswith' and len(values) == 1:
            self._set('nameStartsWith', values[0])
        elif field == 'role' and operator == 'is' and self.roles is None:
            self.roles = set(values)
        elif field in ('favourite', 'favorite') and operator in ('true', 'false'):
            self._set('isFavorite', operator == 'true')
        else:
            raise Unsupported(f'rule {field} {operator}')

    def _set(self, param, value):
        if param in self.params and self.params[param] != value:
            raise Unsupported(f'two rules on {param}')
        self.params[param] = value

    def _add_filter(self, name):
        filters = [f for f in self.params.get('filters', '').split(',') if f]
        self.params['filters'] = ','.join(filters + [name])


def sort_of(method, descending, media_type):
    """Jellyfin's sortBy and sortOrder for a Kodi sort method."""
    if not method or method == 'none':
        return {'sortBy': DEFAULT_SORTS.get(media_type, 'SortName'), 'sortOrder': 'Ascending'}
    if method not in SORTS:
        raise Unsupported(f'sort {method}')
    return {'sortBy': SORTS[method], 'sortOrder': 'Descending' if descending else 'Ascending'}


def page_of(start, end, limit):
    """startIndex and limit for the page [start, end) of the first `limit` items (end -1 and limit
    0 for all); None for an empty page."""
    if limit and (end < 0 or end > limit):
        end = limit
    if 0 <= end <= start:
        return None
    page = {'startIndex': start}
    if end >= 0:
        page['limit'] = end - start
    return page
