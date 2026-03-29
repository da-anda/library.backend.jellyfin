import xbmc
import xbmcaddon
import xbmcgui
import json
import sys

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo('id')


def log(msg, level=xbmc.LOGDEBUG):
    xbmc.log(f'[{ADDON_ID}] {msg}', level)


def get_setting_string(key, default=''):
    try:
        return ADDON.getSettingString(key) or default
    except (TypeError, AttributeError):
        return ADDON.getSetting(key) or default


def get_setting_bool(key, default=False):
    try:
        return ADDON.getSettingBool(key)
    except (TypeError, AttributeError):
        val = ADDON.getSetting(key)
        return val.lower() in ('true', '1', 'yes') if val else default


def get_setting_int(key, default=0):
    try:
        return ADDON.getSettingInt(key)
    except (TypeError, AttributeError):
        val = ADDON.getSetting(key)
        return int(val) if val and val.isdigit() else default


LIBRARY_TYPE_MOVIES = 1
LIBRARY_TYPE_TVSHOWS = 2
LIBRARY_TYPE_EPISODES = 4
LIBRARY_TYPE_MUSICVIDEOS = 8
LIBRARY_TYPE_MUSIC = 16
LIBRARY_TYPE_ALBUMS = 32
LIBRARY_TYPE_ARTISTS = 64


class JellyfinLibraryBackend:
    def __init__(self):
        from jellyfin.client import JellyfinClient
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
        return get_setting_int('backend_priority', 50)
    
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
        
        selected = get_setting_string('selected_libraries')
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
        sync_movies = get_setting_bool('sync_movies', True)
        sync_tvshows = get_setting_bool('sync_tvshows', True)
        sync_music = get_setting_bool('sync_music', False)
        sync_musicvideos = get_setting_bool('sync_musicvideos', False)
        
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
    
    def get_movies(self, limit=0, offset=0):
        if not self.has_content_type(LIBRARY_TYPE_MOVIES):
            return []
        
        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_MOVIES)
        all_items = []
        
        for lib_id in library_ids:
            result = self.client.get_movies(parent_id=lib_id, limit=limit, offset=offset)
            all_items.extend(result.get('Items', []))
        
        return all_items
    
    def get_tv_shows(self, limit=0, offset=0):
        if not self.has_content_type(LIBRARY_TYPE_TVSHOWS):
            return []
        
        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_TVSHOWS)
        all_items = []
        
        for lib_id in library_ids:
            result = self.client.get_tv_shows(parent_id=lib_id, limit=limit, offset=offset)
            all_items.extend(result.get('Items', []))
        
        return all_items
    
    def get_episodes(self, tvshow_id=None, season_id=None, limit=0, offset=0):
        if not self.has_content_type(LIBRARY_TYPE_EPISODES):
            return []
        
        result = self.client.get_episodes(
            series_id=tvshow_id,
            season_id=season_id,
            limit=limit,
            offset=offset
        )
        
        return result.get('Items', [])
    
    def get_seasons(self, tvshow_id):
        seasons = self.client.get_seasons(tvshow_id)
        return seasons
    
    def get_movie_count(self):
        if not self.has_content_type(LIBRARY_TYPE_MOVIES):
            return 0
        
        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_MOVIES)
        total = 0
        
        for lib_id in library_ids:
            result = self.client.get_movies(parent_id=lib_id, limit=1)
            total += result.get('TotalRecordCount', 0)
        
        return total
    
    def get_tv_show_count(self):
        if not self.has_content_type(LIBRARY_TYPE_TVSHOWS):
            return 0
        
        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_TVSHOWS)
        total = 0
        
        for lib_id in library_ids:
            result = self.client.get_tv_shows(parent_id=lib_id, limit=1)
            total += result.get('TotalRecordCount', 0)
        
        return total
    
    def get_episode_count(self):
        if not self.has_content_type(LIBRARY_TYPE_EPISODES):
            return 0
        
        result = self.client.get_episodes(limit=1)
        return result.get('TotalRecordCount', 0)
    
    def get_recently_added_movies(self, limit=20):
        if not self.has_content_type(LIBRARY_TYPE_MOVIES):
            return []
        
        return self.client.get_recently_added(item_type='Movie', limit=limit)
    
    def get_recently_added_episodes(self, limit=20):
        if not self.has_content_type(LIBRARY_TYPE_EPISODES):
            return []
        
        return self.client.get_recently_added(item_type='Episode', limit=limit)
    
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
        return result.get('Items', [])
    
    def refresh_item(self, item_id):
        return self.client.refresh_item(item_id)
    
    def delete_item(self, item_id):
        return self.client.delete_item(item_id)
