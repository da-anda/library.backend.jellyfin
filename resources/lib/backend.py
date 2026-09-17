import json

import xbmcgui

from jellyfin import client as jfclient


class LibraryContentType:
    MOVIES = 1 << 0
    TVSHOWS = 1 << 1
    EPISODES = 1 << 2
    MUSICVIDEOS = 1 << 3
    SONGS = 1 << 4
    ALBUMS = 1 << 5
    ARTISTS = 1 << 6
    SEASONS = 1 << 7

    @staticmethod
    def all():
        return (
            LibraryContentType.MOVIES
            | LibraryContentType.TVSHOWS
            | LibraryContentType.EPISODES
            | LibraryContentType.MUSICVIDEOS
            | LibraryContentType.SONGS
            | LibraryContentType.ALBUMS
            | LibraryContentType.ARTISTS
            | LibraryContentType.SEASONS
        )


# Kodi content type (query "type") -> Jellyfin item type.
CONTENT_TO_ITEM_TYPE = {
    'movies': 'Movie',
    'tvshows': 'Series',
    'seasons': 'Season',
    'episodes': 'Episode',
    'musicvideos': 'MusicVideo',
    'songs': 'Audio',
    'albums': 'MusicAlbum',
    'artists': 'MusicArtist',
}

# Content type -> Kodi media type (ListInfoTag mediatype).
CONTENT_TO_MEDIATYPE = {
    'movies': 'movie',
    'tvshows': 'tvshow',
    'seasons': 'season',
    'episodes': 'episode',
    'musicvideos': 'musicvideo',
    'songs': 'song',
    'albums': 'album',
    'artists': 'artist',
}

# Content type -> Jellyfin CollectionType used to resolve the parent library view.
CONTENT_TO_COLLECTION = {
    'movies': 'movies',
    'tvshows': 'tvshows',
    'seasons': 'tvshows',
    'episodes': 'tvshows',
    'musicvideos': 'musicvideos',
    'songs': 'music',
    'albums': 'music',
    'artists': 'music',
}

# Content types whose directory entry is a drill-down folder rather than a playable item.
FOLDER_CONTENT_TYPES = {'tvshows', 'seasons', 'albums', 'artists'}

# Kodi sort method (query "sortBy") -> Jellyfin ItemSortBy.
SORT_TO_JELLYFIN = {
    'label': 'SortName',
    'title': 'SortName',
    'sorttitle': 'SeriesSortName',
    'artist': 'Artist',
    'album': 'Album',
    'year': 'ProductionYear',
    'date': 'PremiereDate',
    'dateadded': 'DateCreated',
    'rating': 'CommunityRating',
    'votes': 'CommunityRating',
    'playcount': 'PlayCount',
    'studio': 'Studio',
    'lastplayed': 'DatePlayed',
    'episode': 'AiredEpisodeOrder',
    'season': 'ParentIndexNumber',
}

# Smart-playlist operators with no server-side equivalent (skipped).
UNSUPPORTED_OPS = {'isnot', 'doesnotcontain', 'notcontains'}

# Smart-playlist fields that filter by a person.
PERSON_FIELDS = {'director', 'trailer', 'producer', 'writer', 'actor'}
PERSON_TYPE = {
    'director': 'Director',
    'trailer': 'Director',
    'producer': 'Producer',
    'writer': 'Writer',
    'actor': 'Actor',
}

# Smart-playlist fields -> Jellyfin /Items query parameter.
FIELD_TO_PARAM = {
    'title': 'SearchTerm',
    'label': 'SearchTerm',
    'genre': 'Genres',
    'studio': 'Studios',
    'artist': 'Artists',
    'album': 'Albums',
    'tags': 'Tags',
    'tagsort': 'Tags',
    'year': 'Years',
    'boxset': 'BoxSetId',
    'set': 'BoxSetId',
}


class JellyfinLibraryBackend:
    def __init__(self):
        self.client = None
        self.enabled = False
        self._resolved_libraries = {}

    # -- registration --------------------------------------------------------
    def get_identifier(self):
        return 'jellyfin'

    def get_name(self):
        return 'Jellyfin'

    def get_supported_content_types(self):
        return LibraryContentType.all()

    def get_priority(self):
        return 50

    def initialize(self):
        return self.connect()

    def deinitialize(self):
        self.disable()

    def enable(self):
        self.enabled = True

    def disable(self):
        self.enabled = False
        self.disconnect()

    def _require_client(self):
        if self.client is None or not self.enabled:
            self.connect()
        return self.client

    # -- connection ----------------------------------------------------------
    def connect(self):
        if self.client is None:
            self.client = jfclient.JellyfinClient()
        if self.client.connect():
            self._load_libraries()
            self.enabled = True
            return True
        self.client = None
        self.enabled = False
        return False

    def disconnect(self):
        if self.client:
            self.client.disconnect()
        self.client = None
        self.enabled = False
        self._resolved_libraries = {}

    def _load_libraries(self):
        try:
            libs = self.client.get_libraries()
            self._resolved_libraries = {lb['id']: lb['type'] for lb in libs}
        except Exception:
            self._resolved_libraries = {}

    # -- generic API ---------------------------------------------------------
    def get_media(self, content_type, params=None):
        client = self._require_client()
        if not client:
            return []
        jf = self._query_for(content_type, params or {})
        if jf is None:
            return []
        return self._items(client.get_items(
            item_type=jf['item_type'],
            parent_id=jf['parent_id'],
            limit=jf['limit'],
            offset=jf['offset'],
            sort_by=jf['sort_by'],
            sort_order=jf['sort_order'],
            filters=jf['filters'],
        ))

    def get_media_count(self, content_type, params=None):
        client = self._require_client()
        if not client:
            return 0
        jf = self._query_for(content_type, params or {})
        if jf is None:
            return 0
        filters = dict(jf['filters'])
        filters['EnableTotalRecordCount'] = 'true'
        result = client.get_items(
            item_type=jf['item_type'],
            parent_id=jf['parent_id'],
            limit=1,
            offset=0,
            sort_by=jf['sort_by'],
            sort_order=jf['sort_order'],
            filters=filters,
        )
        try:
            return int(result.get('TotalRecordCount', 0))
        except (ValueError, TypeError, AttributeError):
            return 0

    def get_media_by_id(self, content_type, media_id):
        client = self._require_client()
        if not client or not media_id:
            return []
        item = client.get_item(media_id)
        if not item:
            return []
        return [item]

    def search(self, content_type, query, params=None):
        client = self._require_client()
        if not client:
            return []
        jf = self._query_for(content_type, params or {})
        if jf is None:
            return []
        filters = dict(jf['filters'])
        filters['SearchTerm'] = query
        return self._items(client.get_items(
            item_type=jf['item_type'],
            parent_id=jf['parent_id'],
            limit=jf['limit'],
            offset=jf['offset'],
            sort_by=jf['sort_by'],
            sort_order=jf['sort_order'],
            filters=filters,
        ))

    def extract_group(self, filter_json):
        if not filter_json:
            return None
        try:
            spec = json.loads(filter_json)
        except (ValueError, TypeError):
            return None
        if not isinstance(spec, dict):
            return None
        group = spec.get('group')
        if group in ('genres', 'actors', 'directors', 'studios', 'years',
                     'sets', 'tags', 'countries', 'artists', 'albums'):
            return group
        return None

    def content_section(self, content_type):
        return CONTENT_TO_COLLECTION.get(content_type, '')

    def get_collection_list(self, content_type, group):
        client = self._require_client()
        if not client:
            return []
        jf = self._query_for(content_type, {})
        if jf is None:
            return []
        items = self._items(client.get_items(
            item_type=jf['item_type'],
            parent_id=jf['parent_id'],
            limit=500,
            offset=0,
            sort_by=jf['sort_by'],
            sort_order=jf['sort_order'],
            filters={},
        ))
        return self._extract_collection_values(items, group)

    def get_collection_items(self, content_type, group, collection_id, params=None):
        client = self._require_client()
        if not client:
            return []
        jf = self._query_for(content_type, params or {})
        if jf is None:
            return []
        filters = dict(jf['filters'])
        self._apply_collection_filter(filters, group, collection_id)
        return self._items(client.get_items(
            item_type=jf['item_type'],
            parent_id=jf['parent_id'],
            limit=jf['limit'],
            offset=jf['offset'],
            sort_by=jf['sort_by'],
            sort_order=jf['sort_order'],
            filters=filters,
        ))

    def _apply_collection_filter(self, filters, group, collection_id):
        if group == 'genres':
            filters['Genres'] = collection_id
        elif group == 'actors':
            filters['Person'] = collection_id
            filters['PersonTypes'] = 'Actor'
        elif group == 'directors':
            filters['Person'] = collection_id
            filters['PersonTypes'] = 'Director'
        elif group == 'studios':
            filters['Studios'] = collection_id
        elif group == 'years':
            filters['Years'] = collection_id
        elif group == 'sets':
            filters['BoxSetId'] = collection_id
        elif group == 'tags':
            filters['Tags'] = collection_id
        elif group == 'artists':
            filters['Artists'] = collection_id
        elif group == 'albums':
            filters['Albums'] = collection_id

    def _extract_collection_values(self, items, group):
        seen = set()
        result = []
        for item in items:
            for value in self._collection_values_for(item, group):
                if value and value not in seen:
                    seen.add(value)
                    result.append({'Id': value, 'Name': value})
        return result

    def _collection_values_for(self, item, group):
        if group == 'genres':
            return item.get('Genres') or []
        elif group == 'actors':
            return [p.get('Name') for p in (item.get('People') or [])
                    if 'Actor' in (p.get('PersonType') or '')]
        elif group == 'directors':
            return [p.get('Name') for p in (item.get('People') or [])
                    if 'Director' in (p.get('PersonType') or '')]
        elif group == 'studios':
            return item.get('Studios') or []
        elif group == 'years':
            year = item.get('ProductionYear')
            return [str(year)] if year else []
        elif group == 'sets':
            box_set = item.get('Series')
            return [box_set] if box_set else []
        elif group == 'tags':
            return item.get('Tags') or []
        elif group == 'artists':
            return item.get('Artists') or []
        elif group == 'albums':
            album = item.get('Album')
            return [album] if album else []
        return []

    @staticmethod
    def _items(result):
        if isinstance(result, dict):
            return result.get('Items', []) or []
        if isinstance(result, list):
            return result
        return []

    # -- query building -------------------------------------------------------
    def _query_for(self, content_type, params):
        item_type = CONTENT_TO_ITEM_TYPE.get(content_type)
        if not item_type:
            return None

        parent_id = self._resolve_parent(content_type, params.get('parentId', ''))
        if parent_id is False:
            return None

        limit = self._int(params.get('limit'), 100)
        offset = self._int(params.get('offset'), 0)

        sort_by = SORT_TO_JELLYFIN.get(params.get('sortBy', 'label'), 'SortName')
        sort_order = 'Descending' if params.get('sortOrder', 'ascending') == 'descending' else 'Ascending'

        filters = {}
        raw = params.get('filter')
        if raw:
            filters = self._rules_to_params(raw)

        return {
            'item_type': item_type,
            'parent_id': parent_id or None,
            'limit': limit,
            'offset': offset,
            'sort_by': sort_by,
            'sort_order': sort_order,
            'filters': filters,
        }

    @staticmethod
    def _int(value, default):
        try:
            return int(value)
        except (ValueError, TypeError):
            return default

    def _resolve_parent(self, content_type, parent_id):
        # A drill-down parent id ("showGuid" or "showGuid:seasonGuid") always wins.
        if parent_id:
            segment = parent_id.split(':')[-1].strip()
            return segment or None

        # Otherwise fall back to the selected library view for this collection.
        collection = CONTENT_TO_COLLECTION.get(content_type)
        if not collection:
            return None
        for key, lib_type in self._resolved_libraries.items():
            if lib_type == collection:
                return key
        return None

    # -- smart-playlist rules -------------------------------------------------
    def _rules_to_params(self, raw):
        try:
            spec = json.loads(raw)
        except (ValueError, TypeError):
            return {}
        rules = spec.get('rules', spec) if isinstance(spec, dict) else {}
        filters = {}
        for rule in self._flatten_rules(rules):
            self._apply_rule(rule, filters)
        return self._stringify_filters(filters)

    def _flatten_rules(self, node):
        # Yields flat rule dicts, resolving and/or combinations (best effort).
        if not isinstance(node, dict):
            return
        if 'and' in node or 'or' in node:
            for rule in node.get('and', []) + node.get('or', []):
                if self._is_combo(rule):
                    yield from self._flatten_rules(rule)
                else:
                    yield rule
        elif 'not' in node:
            pass
        else:
            yield node

    @staticmethod
    def _is_combo(rule):
        return isinstance(rule, dict) and any(k in rule for k in ('and', 'or', 'not'))

    def _apply_rule(self, rule, filters):
        if not isinstance(rule, dict) or self._is_combo(rule):
            return
        field = (rule.get('field') or '').strip().lower()
        operator = (rule.get('operator') or 'is').strip().lower()
        if operator in UNSUPPORTED_OPS:
            return
        values = self._values(rule.get('value'))
        if not field or not values:
            return

        if field in PERSON_FIELDS:
            filters.setdefault('Person', values[0])
            filters.setdefault('PersonTypes', [PERSON_TYPE[field]])
            return

        param = FIELD_TO_PARAM.get(field)
        if not param:
            return
        if param in ('SearchTerm', 'BoxSetId'):
            value = values[0]
            if param == 'BoxSetId':
                value = self._resolve_box_set_id(value)
                if not value:
                    return
            filters.setdefault(param, value)
        else:
            bucket = filters.setdefault(param, [])
            for value in values:
                if value not in bucket:
                    bucket.append(value)

    @staticmethod
    def _values(value):
        if value is None:
            return []
        if isinstance(value, str):
            value = [value]
        return [str(v).strip() for v in value if str(v).strip()]

    def _resolve_box_set_id(self, boxset_name):
        if not self.client:
            return None
        try:
            found = self._items(self.client.get_items(
                item_type='BoxSet',
                limit=1,
                filters={'SearchTerm': boxset_name},
            ))
        except Exception:
            return None
        return found[0].get('Id') if found else None

    @staticmethod
    def _stringify_filters(filters):
        # Jellyfin accepts comma-separated multi-values; urlencode needs plain strings.
        out = {}
        for key, value in filters.items():
            if isinstance(value, list):
                out[key] = ','.join(str(v) for v in value)
            elif not isinstance(value, str):
                out[key] = str(value)
            else:
                out[key] = value
        return out

    # -- mapping --------------------------------------------------------------
    def item_path(self, item, content_type):
        guid = item.get('Id', '')
        if not guid:
            return ''
        if content_type in ('movies', 'musicvideos', 'episodes', 'songs'):
            return self._stream_path(item)
        if content_type == 'tvshows':
            return f'media://jellyfin/tvshows/titles/{guid}/'
        if content_type == 'seasons':
            show = item.get('SeriesId') or item.get('ParentId') or ''
            return f'media://jellyfin/tvshows/titles/{show}/{guid}/'
        if content_type == 'albums':
            return f'media://jellyfin/music/albums/{guid}/'
        if content_type == 'artists':
            return f'media://jellyfin/music/artists/{guid}/'
        return ''

    def is_folder(self, content_type):
        return content_type in FOLDER_CONTENT_TYPES

    def to_listitem(self, item, content_type):
        li = xbmcgui.ListItem()
        guid = item.get('Id', '')
        li.setProperty('jellyfin_id', guid)
        li.setProperty('library_backend_id', 'jellyfin')
        li.setProperty('mediatype', CONTENT_TO_MEDIATYPE.get(content_type, 'video'))

        name = item.get('Name') or item.get('SeriesName') or item.get('Album') or guid
        if content_type == 'episodes':
            season = item.get('ParentIndexNumber')
            episode = item.get('IndexNumber')
            if season is not None and episode is not None:
                name = f'S{int(season):02d} E{int(episode):02d} - {name}'
        li.setLabel(name)

        year = item.get('ProductionYear')
        if year:
            li.setProperty('year', str(year))
        rating = item.get('CommunityRating')
        if rating is not None:
            li.setProperty('rating', str(rating))
            li.setProperty('votes', '1')
        playcount = item.get('PlayCount')
        if playcount:
            li.setProperty('playcount', str(playcount))
        official = item.get('OfficialRating')
        if official:
            li.setProperty('mpa', str(official))
        genres = item.get('Genres')
        if genres:
            li.setProperty('genre', ','.join(str(g) for g in genres))
        taglines = item.get('Taglines')
        if taglines:
            li.setProperty('tagline', ', '.join(str(t) for t in taglines))
        overview = item.get('Overview')
        if overview:
            li.setInfo('video', {'plot': str(overview)})
        studio = self._first(item.get('Studios'))
        if studio:
            li.setProperty('studio', studio)

        path = self.item_path(item, content_type)
        if path:
            li.setPath(path)

        art = self._art_for(item)
        if art:
            li.setArt(art)
        return li

    def _art_for(self, item):
        guid = item.get('Id', '')
        if not guid or not self.client:
            return {}
        base = f'{self.client.server}/Items/{guid}/Images'
        api_key = self.client.token or ''
        tags = item.get('ImageTags') or {}
        types = item.get('ImageTypes') or []
        art = {}
        if 'Primary' in types and tags.get('Primary'):
            url = f'{base}/Primary?tag={tags["Primary"]}&api_key={api_key}'
            art['poster'] = url
            art['thumb'] = url
            art['fanart'] = url
        if 'Backdrop' in types and tags.get('Backdrop'):
            art['landscape'] = f'{base}/Backdrop?tag={tags["Backdrop"]}&api_key={api_key}'
        if 'Logo' in types and tags.get('Logo'):
            art['banner'] = f'{base}/Logo?tag={tags["Logo"]}&api_key={api_key}'
        return art

    def _stream_path(self, item):
        try:
            return self.client.get_play_url(item.get('Id', '')) or ''
        except Exception:
            return ''

    @staticmethod
    def _first(values):
        if not values:
            return ''
        if isinstance(values, list):
            return str(values[0]) if values else ''
        return str(values)
