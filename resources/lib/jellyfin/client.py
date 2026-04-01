import xbmc
import xbmcaddon
import json
import uuid
import ssl
import urllib.request
import urllib.error
from urllib.parse import quote, urlencode

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo('id')


def get_device_id():
    device_id = ADDON.getSetting('device_id')
    if not device_id:
        device_id = str(uuid.uuid4())
        ADDON.setSetting('device_id', device_id)
    return device_id


def get_setting(key, default=None):
    return ADDON.getSetting(key) or default


def set_setting(key, value):
    ADDON.setSetting(key, value)


def log(msg, level=xbmc.LOGDEBUG):
    xbmc.log(f'[{ADDON_ID}] {msg}', level)


class JellyfinClient:
    def __init__(self):
        self.server = None
        self.user_id = None
        self.token = None
        self.device_id = get_device_id()
        self.device_name = 'Kodi'
        self.client_name = 'Jellyfin Library Backend'
        self.client_version = '1.0.0'
        self._connected = False
        self._timeout = 10
        
    def get_server_url(self):
        server = get_setting('server_address')
        if not server:
            return None
        use_https = ADDON.getSettingBool('use_https')
        scheme = 'https' if use_https else 'http'
        server = server.rstrip('/')
        if not server.startswith(('http://', 'https://')):
            server = f'{scheme}://{server}'
        return server
    
    def get_headers(self):
        headers = {
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'Authorization': f'MediaBrowser Client="{quote(self.client_name)}", Device="{quote(self.device_name)}", DeviceId="{quote(self.device_id)}", Version="{quote(self.client_version)}"'
        }
        if self.token:
            headers['X-MediaBrowser-Token'] = self.token
            headers['Authorization'] += f', Token="{quote(self.token)}"'
        return headers
    
    def request(self, method, path, params=None, data=None, timeout=None):
        if not self.server:
            self.server = self.get_server_url()
        if not self.server:
            return None
        
        url = f'{self.server}/{path}'
        timeout = timeout or int(get_setting('connect_timeout', 10))
        
        if params:
            url = f'{url}?{urlencode(params)}'
        
        log(f'Request URL: {method} {url}')
        
        try:
            req = urllib.request.Request(url, method=method)
            for key, value in self.get_headers().items():
                req.add_header(key, value)
            
            body = None
            if data:
                body = json.dumps(data).encode('utf-8')
            
            verify_ssl = ADDON.getSettingBool('verify_ssl')
            ctx = None
            if not verify_ssl:
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
            
            with urllib.request.urlopen(req, body, timeout=timeout, context=ctx) as response:
                log(f'{method} {path}: {response.status}')
                if response.status == 200:
                    result = json.loads(response.read().decode('utf-8'))
                    if isinstance(result, dict):
                        log(f'{method} {path} response: keys={list(result.keys())}')
                        if 'Items' in result:
                            log(f'{method} {path} response: Items count={len(result.get("Items", []))}')
                    elif isinstance(result, list):
                        log(f'{method} {path} response: list with {len(result)} items')
                    else:
                        log(f'{method} {path} response: {type(result).__name__}')
                    return result
                return None
                
        except urllib.error.HTTPError as e:
            log(f'{method} {path}: {e.code}', xbmc.LOGERROR)
            if e.code == 401:
                log('Authentication failed', xbmc.LOGERROR)
            return None
        except urllib.error.URLError as e:
            log(f'Connection error: {e.reason}', xbmc.LOGERROR)
            return None
        except Exception as e:
            log(f'Request error: {e}', xbmc.LOGERROR)
            return None
    
    def get(self, path, params=None):
        return self.request('GET', path, params=params)
    
    def post(self, path, data=None, params=None):
        return self.request('POST', path, params=params, data=data)
    
    def delete(self, path, params=None):
        return self.request('DELETE', path, params=params)
    
    def authenticate(self, username=None, password=None):
        username = username or get_setting('username')
        password = password or get_setting('password')
        
        if not username:
            log('No username provided', xbmc.LOGERROR)
            return False
            
        if not self.server:
            self.server = self.get_server_url()
        if not self.server:
            log('No server configured', xbmc.LOGERROR)
            return False
        
        data = {
            'Username': username,
            'Pw': password or ''
        }
        
        result = self.post('Users/AuthenticateByName', data=data)
        
        if result:
            self.user_id = result.get('User', {}).get('Id')
            self.token = result.get('AccessToken')
            self._connected = True
            
            set_setting('access_token', self.token or '')
            set_setting('user_id', self.user_id or '')
            
            log(f'Authenticated as {username}')
            return True
        
        return False
    
    def connect(self):
        self.server = self.get_server_url()
        if not self.server:
            return False
            
        self.token = get_setting('access_token')
        self.user_id = get_setting('user_id')
        
        if self.token and self.user_id:
            result = self.get('System/Info')
            if result:
                self._connected = True
                log(f'Connected to {self.server}')
                return True
        
        return self.authenticate()
    
    def disconnect(self):
        self._connected = False
        self.token = None
        self.user_id = None
    
    def is_connected(self):
        return self._connected
    
    def get_public_info(self):
        return self.get('System/Info/Public')
    
    def get_views(self):
        if not self.user_id:
            log("get_views: no user_id", xbmc.LOGWARNING)
            return []
        result = self.get(f'Users/{self.user_id}/Views')
        if result:
            items = result.get('Items', [])
            log(f"get_views: got {len(items)} items")
            for item in items:
                log(f"  View: Id={item.get('Id')}, Name={item.get('Name')}, CollectionType={item.get('CollectionType')}")
            return items
        log("get_views: result was None", xbmc.LOGWARNING)
        return []
    
    def get_libraries(self):
        views = self.get_views()
        libraries = []
        for view in views:
            libraries.append({
                'id': view.get('Id'),
                'name': view.get('Name'),
                'type': view.get('CollectionType', 'unknown')
            })
        return libraries
    
    def get_items(self, parent_id=None, item_type=None, limit=None, offset=None, sort_by=None, sort_order=None, filters=None):
        params = {
            'UserId': self.user_id,
            'Recursive': 'true',
            'Fields': 'Path,Genres,Studios,People,Overview,Taglines,ProviderIds,MediaSources,ProductionYear,RunTimeTicks,DateCreated,CommunityRating,OfficialRating'
        }
        
        if parent_id:
            params['ParentId'] = parent_id
        if item_type:
            params['IncludeItemTypes'] = item_type
        if limit:
            params['Limit'] = str(limit)
        if offset:
            params['StartIndex'] = str(offset)
        if sort_by:
            params['SortBy'] = sort_by
        if sort_order:
            params['SortOrder'] = sort_order
        if filters:
            params.update(filters)
        
        log(f"get_items: params={params}")
        result = self.get('Items', params=params)
        
        if result:
            items = result.get('Items', [])
            total = result.get('TotalRecordCount', 0)
            log(f"get_items: Got {len(items)} items (TotalRecordCount={total})")
        else:
            log("get_items: No result returned", xbmc.LOGWARNING)
            
        return result if result else {'Items': [], 'TotalRecordCount': 0}
    
    def get_item(self, item_id):
        if not self.user_id:
            return None
        return self.get(f'Users/{self.user_id}/Items/{item_id}')
    
    def get_movie(self, item_id):
        return self.get_item(item_id)
    
    def get_movies(self, parent_id=None, limit=None, offset=None, sort_by='SortName', sort_order='Ascending'):
        return self.get_items(
            parent_id=parent_id,
            item_type='Movie',
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order
        )
    
    def get_tv_shows(self, parent_id=None, limit=None, offset=None, sort_by='SortName', sort_order='Ascending'):
        return self.get_items(
            parent_id=parent_id,
            item_type='Series',
            limit=limit,
            offset=offset,
            sort_by=sort_by,
            sort_order=sort_order
        )
    
    def get_seasons(self, series_id):
        if not self.user_id:
            return []
        result = self.get(f'Shows/{series_id}/Seasons', params={'UserId': self.user_id})
        return result.get('Items', []) if result else []
    
    def get_episodes(self, series_id=None, season_id=None, limit=None, offset=None):
        params = {'UserId': self.user_id}
        if series_id:
            params['SeriesId'] = series_id
        if season_id:
            params['SeasonId'] = season_id
        if limit:
            params['Limit'] = str(limit)
        if offset:
            params['StartIndex'] = str(offset)
            
        result = self.get('Shows/Episodes', params=params)
        return result if result else {'Items': [], 'TotalRecordCount': 0}
    
    def get_music_artists(self, parent_id=None, limit=None, offset=None):
        return self.get_items(
            parent_id=parent_id,
            item_type='MusicArtist',
            limit=limit,
            offset=offset
        )
    
    def get_music_albums(self, parent_id=None, limit=None, offset=None):
        return self.get_items(
            parent_id=parent_id,
            item_type='MusicAlbum',
            limit=limit,
            offset=offset
        )
    
    def get_songs(self, parent_id=None, album_id=None, artist_id=None, limit=None, offset=None):
        params = {}
        if parent_id:
            params['ParentId'] = parent_id
        if album_id:
            params['AlbumId'] = album_id
        if artist_id:
            params['ArtistId'] = artist_id
        if limit:
            params['Limit'] = str(limit)
        if offset:
            params['StartIndex'] = str(offset)
            
        return self.get_items(item_type='Audio', **params)
    
    def get_music_videos(self, parent_id=None, limit=None, offset=None):
        return self.get_items(
            parent_id=parent_id,
            item_type='MusicVideo',
            limit=limit,
            offset=offset
        )
    
    def get_recently_added(self, item_type=None, limit=20, parent_id=None):
        params = {
            'UserId': self.user_id,
            'Limit': str(limit),
            'Fields': 'Path,Genres,Studios,People,Overview,ProviderIds,MediaSources,ProductionYear'
        }
        if item_type:
            params['IncludeItemTypes'] = item_type
        if parent_id:
            params['ParentId'] = parent_id
            
        result = self.get(f'Users/{self.user_id}/Items/Latest', params=params)
        return result if result else []
    
    def get_genres(self, parent_id=None):
        params = {'UserId': self.user_id}
        if parent_id:
            params['ParentId'] = parent_id
        result = self.get('Genres', params=params)
        return result.get('Items', []) if result else []
    
    def get_play_url(self, item_id, media_source_id=None):
        if not self.server or not self.user_id:
            return None
        return f'{self.server}/Videos/{item_id}/stream?Static=true&MediaSourceId={media_source_id or item_id}&api_key={self.token}'
    
    def set_played(self, item_id, played=True):
        if not self.user_id:
            return False
        method = 'POST' if played else 'DELETE'
        result = self.request(method, f'Users/{self.user_id}/PlayedItems/{item_id}')
        return result is not None
    
    def set_favorite(self, item_id, favorite=True):
        if not self.user_id:
            return False
        method = 'POST' if favorite else 'DELETE'
        result = self.request(method, f'Users/{self.user_id}/FavoriteItems/{item_id}')
        return result is not None
    
    def refresh_item(self, item_id):
        return self.post(f'Items/{item_id}/Refresh', data={
            'Recursive': True,
            'ImageRefreshMode': 'FullRefresh',
            'MetadataRefreshMode': 'FullRefresh'
        })
    
    def delete_item(self, item_id):
        return self.delete(f'Items/{item_id}')
    
    def search(self, query, item_types=None, limit=50):
        params = {
            'UserId': self.user_id,
            'SearchTerm': query,
            'Limit': str(limit),
            'Recursive': 'true',
            'Fields': 'Path,Genres,Studios,People,Overview,ProviderIds,ProductionYear'
        }
        if item_types:
            params['IncludeItemTypes'] = ','.join(item_types) if isinstance(item_types, list) else item_types
            
        result = self.get('Items', params=params)
        return result if result else {'Items': [], 'TotalRecordCount': 0}
