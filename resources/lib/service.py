import xbmc
import xbmcaddon
import xbmcgui
import json
import sys
import os

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo('id')

_lib_path = os.path.join(ADDON.getAddonInfo('path'), 'resources', 'lib')
if _lib_path not in sys.path:
    sys.path.insert(0, _lib_path)


def log(msg, level=xbmc.LOGDEBUG):
    xbmc.log(f'[{ADDON_ID}] {msg}', level)


LIBRARY_TYPE_MOVIES = 1
LIBRARY_TYPE_TVSHOWS = 2
LIBRARY_TYPE_EPISODES = 4
LIBRARY_TYPE_MUSICVIDEOS = 8
LIBRARY_TYPE_MUSIC = 16
LIBRARY_TYPE_ALBUMS = 32
LIBRARY_TYPE_ARTISTS = 64


class JellyfinService(xbmc.Monitor):
    def __init__(self):
        xbmc.Monitor.__init__(self)
        self.backend = None
        self._running = True
        self._registered = False
        log('Service starting...')
    
    def run(self):
        self._register_backend()
        
        while not self.abortRequested() and self._running:
            if self.waitForAbort(10):
                break
        
        self._unregister_backend()
        log('Service stopped')
    
    def _register_backend(self):
        from backend import JellyfinLibraryBackend
        
        self.backend = JellyfinLibraryBackend()
        
        if not self.backend.initialize():
            log('Failed to initialize backend', xbmc.LOGERROR)
            xbmcgui.Dialog().notification(
                ADDON.getAddonInfo('name'),
                'Failed to connect to Jellyfin server',
                xbmcgui.NOTIFICATION_ERROR
            )
            return
        
        try:
            import xbmclibrary
            supported_types = self.backend.get_supported_content_types()
            priority = self.backend.get_priority()
            
            xbmclibrary.register_backend(
                self.backend.get_identifier(),
                self.backend.get_name(),
                supported_types,
                priority
            )
            self._registered = True
            log(f'Backend registered: {self.backend.get_name()} (types={supported_types}, priority={priority})')
        except ImportError as e:
            log(f'xbmclibrary module not available - running in standalone mode: {e}', xbmc.LOGWARNING)
        except Exception as e:
            log(f'Failed to register backend: {e}', xbmc.LOGERROR)
    
    def _unregister_backend(self):
        if self.backend:
            self.backend.deinitialize()
        
        if self._registered:
            try:
                import xbmclibrary
                xbmclibrary.unregister_backend('jellyfin')
            except ImportError:
                pass
            except Exception as e:
                log(f'Failed to unregister backend: {e}', xbmc.LOGERROR)
        
        self._registered = False
    
    def onSettingsChanged(self):
        log('Settings changed, reconnecting...')
        
        if self.backend:
            self.backend.deinitialize()
            xbmc.sleep(1000)
            
            if self.backend.initialize():
                log('Reconnected successfully')
            else:
                log('Reconnection failed', xbmc.LOGERROR)
    
    def onNotification(self, sender, method, data):
        if sender != ADDON_ID:
            return
        
        log(f'Notification: {method}')
        
        if method == 'Connect':
            if self.backend:
                self.backend.deinitialize()
                xbmc.sleep(500)
                self.backend.initialize()
        
        elif method == 'RefreshLibraries':
            if self.backend:
                self.backend._load_libraries()
                self.backend._update_supported_types()
        
        elif method == 'SelectLibraries':
            self._select_libraries()
    
    def _select_libraries(self):
        if not self.backend or not self.backend.client.is_connected():
            xbmcgui.Dialog().ok(
                ADDON.getAddonInfo('name'),
                'Not connected to Jellyfin server'
            )
            return
        
        libraries = self.backend.client.get_libraries()
        if not libraries:
            xbmcgui.Dialog().ok(
                ADDON.getAddonInfo('name'),
                'No libraries found on Jellyfin server'
            )
            return
        
        options = [lib['name'] for lib in libraries]
        selected = xbmcgui.Dialog().multiselect(
            'Select Libraries to Sync',
            options
        )
        
        if selected is not None:
            selected_ids = [libraries[i]['id'] for i in selected]
            ADDON.setSettingString('selected_libraries', ','.join(selected_ids))
            log(f'Selected libraries: {selected_ids}')
            
            self.backend._load_libraries()
            self.backend._update_supported_types()


def show_server_setup():
    dialog = xbmcgui.Dialog()
    
    address = dialog.input('Server Address', type=xbmcgui.INPUT_ALPHANUM)
    if not address:
        return False
    
    use_https = dialog.yesno('Connection', 'Use HTTPS?')
    
    from jellyfin.client import JellyfinClient
    client = JellyfinClient()
    
    server = f'{"https" if use_https else "http"}://{address}'
    client.server = server
    
    info = client.get_public_info()
    if not info:
        dialog.ok('Error', 'Could not connect to server')
        return False
    
    server_name = info.get('ServerName', address)
    ADDON.setSettingString('server_address', address)
    ADDON.setSettingString('server_name', server_name)
    ADDON.setSettingBool('use_https', use_https)
    
    username = dialog.input('Username', type=xbmcgui.INPUT_ALPHANUM)
    if not username:
        return False
    
    password = dialog.input('Password', type=xbmcgui.INPUT_ALPHANUM, option=xbmcgui.ALPHANUM_HIDE_INPUT)
    
    ADDON.setSettingString('username', username)
    ADDON.setSettingString('password', password)
    
    if client.authenticate(username, password):
        dialog.ok('Success', f'Connected to {server_name}')
        return True
    else:
        dialog.ok('Error', 'Authentication failed')
        return False


if __name__ == '__main__':
    server_address = ADDON.getSettingString('server_address')
    
    if not server_address:
        show_server_setup()
    
    service = JellyfinService()
    service.run()
