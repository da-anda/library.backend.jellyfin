import xbmc
import xbmcaddon
import xbmcgui
from .jellyfin.client import JellyfinClient, log, get_setting

ADDON = xbmcaddon.Addon()

LIBRARY_TYPE_MOVIES = 1
LIBRARY_TYPE_TVSHOWS = 2
LIBRARY_TYPE_EPISODES = 4
LIBRARY_TYPE_MUSICVIDEOS = 8
LIBRARY_TYPE_MUSIC = 16
LIBRARY_TYPE_ALBUMS = 32
LIBRARY_TYPE_ARTISTS = 64


def ticks_to_minutes(ticks):
    if not ticks:
        return 0
    return int(ticks / 600000000)


def ticks_to_seconds(ticks):
    if not ticks:
        return 0
    return int(ticks / 10000000)


class JellyfinLibraryBackend:
    def __init__(self):
        self.client = JellyfinClient()
        self._enabled = False
        self._libraries = []
        self._selected_libraries = []
        self._supported_types = 0
        
    def get_identifier(self):
        return 'jellyfin'
    
    def get_name(self):
        return 'Jellyfin'
    
    def get_supported_content_types(self):
        return self._supported_types
    
    def is_enabled(self):
        return self._enabled
    
    def get_priority(self):
        return int(get_setting('backend_priority', 50))
    
    def initialize(self):
        if not self.client.connect():
            log('Failed to connect to Jellyfin server', xbmc.LOGERROR)
            return False
        
        self._load_libraries()
        self._update_supported_types()
        self._enabled = True
        log(f'Jellyfin backend initialized with {len(self._selected_libraries)} libraries')
        return True
    
    def deinitialize(self):
        self.client.disconnect()
        self._enabled = False
        self._libraries = []
        self._selected_libraries = []
    
    def _load_libraries(self):
        self._libraries = self.client.get_libraries()
        
        selected = get_setting('selected_libraries', '')
        if selected:
            selected_ids = set(selected.split(','))
            self._selected_libraries = [
                lib for lib in self._libraries
                if lib['id'] in selected_ids
            ]
        else:
            self._selected_libraries = self._libraries
    
    def _update_supported_types(self):
        self._supported_types = 0
        sync_movies = ADDON.getSettingBool('sync_movies')
        sync_tvshows = ADDON.getSettingBool('sync_tvshows')
        sync_music = ADDON.getSettingBool('sync_music')
        sync_musicvideos = ADDON.getSettingBool('sync_musicvideos')
        
        for lib in self._selected_libraries:
            lib_type = lib.get('type', '').lower()
            
            if lib_type == 'movies' and sync_movies:
                self._supported_types |= LIBRARY_TYPE_MOVIES
            elif lib_type == 'tvshows' and sync_tvshows:
                self._supported_types |= LIBRARY_TYPE_TVSHOWS
                self._supported_types |= LIBRARY_TYPE_EPISODES
            elif lib_type == 'music' and sync_music:
                self._supported_types |= LIBRARY_TYPE_MUSIC
                self._supported_types |= LIBRARY_TYPE_ALBUMS
                self._supported_types |= LIBRARY_TYPE_ARTISTS
            elif lib_type == 'musicvideos' and sync_musicvideos:
                self._supported_types |= LIBRARY_TYPE_MUSICVIDEOS
    
    def has_content_type(self, content_type):
        return (self._supported_types & content_type) != 0
    
    def _get_library_ids_for_type(self, content_type):
        type_map = {
            LIBRARY_TYPE_MOVIES: ['movies'],
            LIBRARY_TYPE_TVSHOWS: ['tvshows'],
            LIBRARY_TYPE_EPISODES: ['tvshows'],
            LIBRARY_TYPE_MUSIC: ['music'],
            LIBRARY_TYPE_ALBUMS: ['music'],
            LIBRARY_TYPE_ARTISTS: ['music'],
            LIBRARY_TYPE_MUSICVIDEOS: ['musicvideos']
        }
        
        types = type_map.get(content_type, [])
        return [
            lib['id'] for lib in self._selected_libraries
            if lib.get('type', '').lower() in types
        ]
    
    def _item_to_video_info(self, item):
        from datetime import datetime
        
        info = {
            'dbid': None,
            'title': item.get('Name', ''),
            'plot': item.get('Overview', ''),
            'plotoutline': item.get('ShortOverview', ''),
            'tagline': item.get('Taglines', [''])[0] if item.get('Taglines') else '',
            'year': item.get('ProductionYear'),
            'rating': item.get('CommunityRating'),
            'votes': str(int(item.get('VoteCount', 0))),
            'mpaa': item.get('OfficialRating', ''),
            'duration': ticks_to_seconds(item.get('RunTimeTicks', 0)),
            'dateadded': item.get('DateCreated', ''),
            'mediatype': '',
            'playcount': 1 if item.get('UserData', {}).get('Played', False) else 0,
            'lastplayed': item.get('UserData', {}).get('LastPlayedDate', ''),
            'jellyfin_id': item.get('Id'),
            'jellyfin_backend': 'jellyfin'
        }
        
        genres = item.get('Genres', [])
        if genres:
            info['genre'] = ' / '.join(genres)
        
        studios = item.get('Studios', [])
        if studios:
            info['studio'] = ' / '.join(s.get('Name', '') for s in studios)
        
        people = item.get('People', [])
        directors = [p.get('Name', '') for p in people if p.get('Type') == 'Director']
        writers = [p.get('Name', '') for p in people if p.get('Type') == 'Writer']
        actors = [(p.get('Name', ''), p.get('Role', '')) for p in people if p.get('Type') == 'Actor']
        
        if directors:
            info['director'] = ' / '.join(directors)
        if writers:
            info['writer'] = ' / '.join(writers)
        if actors:
            info['cast'] = actors
            info['castandrole'] = actors
        
        provider_ids = item.get('ProviderIds', {})
        if provider_ids:
            info['imdbnumber'] = provider_ids.get('Imdb', '')
            info['tmdbid'] = provider_ids.get('Tmdb', '')
            info['tvdbid'] = provider_ids.get('Tvdb', '')
        
        media_sources = item.get('MediaSources', [])
        if media_sources:
            source = media_sources[0]
            path = source.get('Path', '')
            info['filenameandpath'] = self.client.get_play_url(item.get('Id'), source.get('Id'))
        
        return info
    
    def _item_to_file_item(self, item, content_type):
        import xbmcgui
        
        info = self._item_to_video_info(item)
        info['mediatype'] = content_type
        
        file_item = xbmcgui.ListItem(info['title'], offscreen=True)
        file_item.setInfo('video', info)
        
        image_tags = item.get('ImageTags', {})
        art = {}
        
        if image_tags.get('Primary'):
            art['thumb'] = f'{self.client.server}/Items/{item.get("Id")}/Images/Primary?maxWidth=500&tag={image_tags.get("Primary")}'
            art['poster'] = art['thumb']
        if image_tags.get('Backdrop'):
            art['fanart'] = f'{self.client.server}/Items/{item.get("Id")}/Images/Backdrop/0?maxWidth=1920&tag={image_tags.get("Backdrop")}'
        
        if art:
            file_item.setArt(art)
        
        file_item.setProperty('jellyfin_id', item.get('Id', ''))
        file_item.setProperty('jellyfin_backend', 'jellyfin')
        file_item.setProperty('library_backend_id', 'jellyfin')
        
        return file_item
    
    def get_movies(self, filter_dict=None, limit=None, offset=None, sort_by=None, sort_order=None):
        if not self.has_content_type(LIBRARY_TYPE_MOVIES):
            return []
        
        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_MOVIES)
        all_items = []
        
        jf_sort_map = {
            'title': 'SortName',
            'year': 'ProductionYear',
            'dateadded': 'DateCreated',
            'rating': 'CommunityRating',
            'runtime': 'Runtime'
        }
        jf_sort = jf_sort_map.get(sort_by, 'SortName')
        jf_order = 'Ascending' if sort_order != 'Descending' else 'Descending'
        
        for lib_id in library_ids:
            result = self.client.get_movies(
                parent_id=lib_id,
                limit=limit,
                offset=offset,
                sort_by=jf_sort,
                sort_order=jf_order
            )
            all_items.extend(result.get('Items', []))
        
        items = []
        for item in all_items:
            file_item = self._item_to_file_item(item, 'movie')
            items.append((file_item.getProperty('jellyfin_id'), file_item))
        
        return items
    
    def get_movie_count(self):
        if not self.has_content_type(LIBRARY_TYPE_MOVIES):
            return 0
        
        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_MOVIES)
        total = 0
        
        for lib_id in library_ids:
            result = self.client.get_movies(parent_id=lib_id, limit=1)
            total += result.get('TotalRecordCount', 0)
        
        return total
    
    def get_tv_shows(self, filter_dict=None, limit=None, offset=None, sort_by=None, sort_order=None):
        if not self.has_content_type(LIBRARY_TYPE_TVSHOWS):
            return []
        
        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_TVSHOWS)
        all_items = []
        
        jf_sort_map = {
            'title': 'SortName',
            'year': 'ProductionYear',
            'dateadded': 'DateCreated',
            'rating': 'CommunityRating'
        }
        jf_sort = jf_sort_map.get(sort_by, 'SortName')
        jf_order = 'Ascending' if sort_order != 'Descending' else 'Descending'
        
        for lib_id in library_ids:
            result = self.client.get_tv_shows(
                parent_id=lib_id,
                limit=limit,
                offset=offset,
                sort_by=jf_sort,
                sort_order=jf_order
            )
            all_items.extend(result.get('Items', []))
        
        items = []
        for item in all_items:
            file_item = self._item_to_file_item(item, 'tvshow')
            items.append((file_item.getProperty('jellyfin_id'), file_item))
        
        return items
    
    def get_tv_show_count(self):
        if not self.has_content_type(LIBRARY_TYPE_TVSHOWS):
            return 0
        
        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_TVSHOWS)
        total = 0
        
        for lib_id in library_ids:
            result = self.client.get_tv_shows(parent_id=lib_id, limit=1)
            total += result.get('TotalRecordCount', 0)
        
        return total
    
    def get_seasons(self, tvshow_id):
        seasons = self.client.get_seasons(tvshow_id)
        items = []
        
        for season in seasons:
            info = {
                'title': season.get('Name', ''),
                'season': season.get('IndexNumber', 0),
                'tvshowtitle': season.get('SeriesName', ''),
                'mediatype': 'season',
                'jellyfin_id': season.get('Id'),
                'jellyfin_backend': 'jellyfin'
            }
            
            import xbmcgui
            file_item = xbmcgui.ListItem(info['title'], offscreen=True)
            file_item.setInfo('video', info)
            file_item.setProperty('jellyfin_id', season.get('Id', ''))
            file_item.setProperty('library_backend_id', 'jellyfin')
            
            items.append((season.get('Id'), file_item))
        
        return items
    
    def get_episodes(self, tvshow_id=None, season_id=None, filter_dict=None, limit=None, offset=None):
        if not self.has_content_type(LIBRARY_TYPE_EPISODES):
            return []
        
        result = self.client.get_episodes(
            series_id=tvshow_id,
            season_id=season_id,
            limit=limit,
            offset=offset
        )
        
        items = []
        for item in result.get('Items', []):
            info = self._item_to_video_info(item)
            info['mediatype'] = 'episode'
            info['season'] = item.get('SeasonNumber', 0)
            info['episode'] = item.get('IndexNumber', 0)
            info['tvshowtitle'] = item.get('SeriesName', '')
            
            import xbmcgui
            file_item = xbmcgui.ListItem(info['title'], offscreen=True)
            file_item.setInfo('video', info)
            file_item.setProperty('jellyfin_id', item.get('Id', ''))
            file_item.setProperty('library_backend_id', 'jellyfin')
            
            items.append((item.get('Id'), file_item))
        
        return items
    
    def get_episode_count(self):
        if not self.has_content_type(LIBRARY_TYPE_EPISODES):
            return 0
        
        result = self.client.get_episodes(limit=1)
        return result.get('TotalRecordCount', 0)
    
    def get_recently_added_movies(self, limit=20):
        if not self.has_content_type(LIBRARY_TYPE_MOVIES):
            return []
        
        items = self.client.get_recently_added(item_type='Movie', limit=limit)
        result = []
        for item in items:
            file_item = self._item_to_file_item(item, 'movie')
            result.append((item.get('Id'), file_item))
        return result
    
    def get_recently_added_episodes(self, limit=20):
        if not self.has_content_type(LIBRARY_TYPE_EPISODES):
            return []
        
        items = self.client.get_recently_added(item_type='Episode', limit=limit)
        result = []
        for item in items:
            file_item = self._item_to_file_item(item, 'episode')
            result.append((item.get('Id'), file_item))
        return result
    
    def get_genres(self, content_type):
        type_map = {
            LIBRARY_TYPE_MOVIES: 'movies',
            LIBRARY_TYPE_TVSHOWS: 'tvshows',
            LIBRARY_TYPE_MUSIC: 'music'
        }
        
        parent_ids = self._get_library_ids_for_type(content_type)
        all_genres = []
        
        for parent_id in parent_ids:
            genres = self.client.get_genres(parent_id=parent_id)
            all_genres.extend(genres)
        
        return all_genres
    
    def search(self, query, content_type=None):
        type_map = {
            LIBRARY_TYPE_MOVIES: 'Movie',
            LIBRARY_TYPE_TVSHOWS: 'Series',
            LIBRARY_TYPE_EPISODES: 'Episode',
            LIBRARY_TYPE_MUSICVIDEOS: 'MusicVideo'
        }
        
        item_types = None
        if content_type and content_type in type_map:
            item_types = type_map[content_type]
        
        result = self.client.search(query, item_types=item_types)
        items = []
        
        for item in result.get('Items', []):
            item_type = item.get('Type', '')
            mediatype = 'movie' if item_type == 'Movie' else 'tvshow' if item_type == 'Series' else 'episode' if item_type == 'Episode' else 'video'
            
            file_item = self._item_to_file_item(item, mediatype)
            items.append((item.get('Id'), file_item))
        
        return items
    
    def refresh_item(self, item_id):
        return self.client.refresh_item(item_id)
    
    def delete_item(self, item_id):
        return self.client.delete_item(item_id)
    
    def set_played(self, item_id, played=True):
        return self.client.set_played(item_id, played)
    
    def set_favorite(self, item_id, favorite=True):
        return self.client.set_favorite(item_id, favorite)
