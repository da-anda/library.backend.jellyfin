import xbmc
import xbmcaddon
import json
import uuid
import ssl
import urllib.request
import urllib.error
from urllib.parse import quote, urlencode

ADDON_ID = xbmcaddon.Addon().getAddonInfo('id')


def get_device_id():
    addon = xbmcaddon.Addon()
    device_id = addon.getSetting('device_id')
    if not device_id:
        device_id = str(uuid.uuid4())
        addon.setSetting('device_id', device_id)
    return device_id


def get_setting(key, default=None):
    return xbmcaddon.Addon().getSetting(key) or default


def set_setting(key, value):
    xbmcaddon.Addon().setSetting(key, value)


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
        use_https = xbmcaddon.Addon().getSettingBool('use_https')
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
            
            verify_ssl = xbmcaddon.Addon().getSettingBool('verify_ssl')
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
            log('connect: No server URL configured', xbmc.LOGERROR)
            return False
            
        self.token = get_setting('access_token')
        self.user_id = get_setting('user_id')
        
        log(f'connect: server={self.server}, has_token={bool(self.token)}, has_user_id={bool(self.user_id)}')
        
        if self.token and self.user_id:
            result = self.get('System/Info')
            if result:
                self._connected = True
                log(f'Connected to {self.server} using stored credentials')
                return True
            else:
                log('System/Info check failed, re-authenticating...', xbmc.LOGWARNING)
        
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
    
    def _item_fields(self, include_details=False):
        fields = ('Path,Genres,Studios,Overview,Taglines,ProviderIds,ImageTags,ImageTypes,'
                  'ProductionYear,RunTimeTicks,DateCreated,CommunityRating,OfficialRating,'
                  'Album,AlbumArtist,Artists,PlayCount,SeriesName,IndexNumber,'
                  'ParentIndexNumber,SeasonName')
        if include_details:
            fields += ',People,MediaSources'
        return fields

    def get_items(self, parent_id=None, item_type=None, limit=None, offset=None, sort_by=None, sort_order=None, filters=None):
        params = {
            'UserId': self.user_id,
            'Recursive': 'true',
            'Fields': self._item_fields(include_details=bool(limit))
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
        return self.get(f'Users/{self.user_id}/Items/{item_id}',
                        params={'Fields': self._item_fields(include_details=True)})
    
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
        if result:
            items = result.get('Items', []) if isinstance(result, dict) else result
            return [{'Id': g.get('Id', ''), 'Name': g.get('Name', '')} for g in items if g.get('Name')]
        return []

    def get_persons(self, person_types=None, parent_id=None):
        params = {
            'UserId': self.user_id,
            'Fields': 'PrimaryImageAspectRatio',
            'EnableImageTypes': 'Primary',
        }
        if person_types:
            params['personTypes'] = person_types
        if parent_id:
            params['ParentId'] = parent_id
        result = self.get('Persons', params=params)
        if not result:
            return []
        items = result.get('Items', []) if isinstance(result, dict) else result
        return [{'Id': p.get('Id', ''), 'Name': p.get('Name', ''),
                 'PrimaryImageTag': (p.get('ImageTags') or {}).get('Primary', '')}
                for p in items if p.get('Name')]

    def get_studios(self, parent_id=None):
        params = {'UserId': self.user_id}
        if parent_id:
            params['ParentId'] = parent_id
        result = self.get('Studios', params=params)
        if result:
            items = result.get('Items', []) if isinstance(result, dict) else result
            return [{'Id': s.get('Id', ''), 'Name': s.get('Name', '')} for s in items if s.get('Name')]
        return []

    def get_artists_music(self, parent_id=None):
        params = {'UserId': self.user_id}
        if parent_id:
            params['ParentId'] = parent_id
        result = self.get('Artists', params=params)
        if result:
            items = result.get('Items', []) if isinstance(result, dict) else result
            return [{'Id': a.get('Id', ''), 'Name': a.get('Name', '')} for a in items if a.get('Name')]
        return []

    def get_albums_list(self, parent_id=None):
        params = {
            'UserId': self.user_id,
            'IncludeItemTypes': 'MusicAlbum'
        }
        if parent_id:
            params['ParentId'] = parent_id
        result = self.get('Items', params=params)
        if result:
            items = result.get('Items', [])
            return [{'Id': a.get('Id', ''), 'Name': a.get('Name', '')} for a in items if a.get('Name')]
        return []

    def get_filters(self, parent_id=None, item_type=None):
        params = {'UserId': self.user_id}
        if parent_id:
            params['ParentId'] = parent_id
        if item_type:
            params['IncludeItemTypes'] = item_type
        result = self.get('Items/Filters', params=params)
        return result or {}

    def get_years(self, parent_id=None, item_type=None):
        params = {'UserId': self.user_id}
        if parent_id:
            params['ParentId'] = parent_id
        if item_type:
            params['IncludeItemTypes'] = item_type
        result = self.get('Years', params=params)
        if result:
            items = result.get('Items', []) if isinstance(result, dict) else result
            years = []
            for y in items:
                name = y.get('Name', '')
                if name:
                    years.append({'Id': name, 'Name': name})
            years.sort(key=lambda y: y['Name'], reverse=True)
            return years
        return []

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
    
    def set_user_data(self, item_id, data):
        """Updates the user's data of an item: PlaybackPositionTicks, Rating, ..."""
        if not self.user_id:
            return False
        result = self.request('POST', f'UserItems/{item_id}/UserData',
                              params={'userId': self.user_id}, data=data)
        return result is not None

    def update_item_fields(self, item_id, fields):
        """Changes fields of an item's metadata: Name, SortName, ..."""
        item = self.get_item(item_id)
        if not item:
            return False
        item.update(fields)
        return self.request('POST', f'Items/{item_id}', data=item) is not None

    def get_remote_images(self, item_id, image_type):
        result = self.get(f'Items/{item_id}/RemoteImages', params={'type': image_type})
        return [i.get('Url') for i in (result or {}).get('Images', []) if i.get('Url')]

    def download_remote_image(self, item_id, image_type, url):
        result = self.request('POST', f'Items/{item_id}/RemoteImages/Download',
                              params={'type': image_type, 'imageUrl': url})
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
