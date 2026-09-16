import sys
import xbmc
import xbmcplugin
import xbmcaddon

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo("id")

_lib_path = ADDON.getAddonInfo("path") + "/resources/lib"
if _lib_path not in sys.path:
    sys.path.insert(0, _lib_path)


def log(msg, level=xbmc.LOGDEBUG):
    xbmc.log(f"[{ADDON_ID}] {msg}", level)


def main():
    handle = int(sys.argv[1]) if len(sys.argv) > 1 else -1
    
    params = {}
    if len(sys.argv) > 2 and "?" in sys.argv[2]:
        import urllib.parse
        query = sys.argv[2].split("?", 1)[1]
        for pair in query.split("&"):
            if "=" in pair:
                key, value = pair.split("=", 1)
                params[key] = urllib.parse.unquote_plus(value)
    
    action = params.get("action", "")
    tvshow_id = params.get("tvshowId")
    season = params.get("season")
    album_id = params.get("album_id")
    artist_id = params.get("artist_id")

    if tvshow_id:
        try:
            tvshow_id = int(tvshow_id)
        except (ValueError, TypeError):
            tvshow_id = None
    
    if season:
        try:
            season = int(season)
        except (ValueError, TypeError):
            season = None

    limit = 0
    if params.get("limit"):
        try:
            limit = int(params["limit"])
        except (ValueError, TypeError):
            limit = 0

    log(f"Plugin called: action={action}, tvshow_id={tvshow_id}, season={season}, album_id={album_id}, artist_id={artist_id}, limit={limit}")
    
    if not action:
        xbmcplugin.endOfDirectory(handle, False)
        return
    
    try:
        from backend import JellyfinLibraryBackend
        
        backend = JellyfinLibraryBackend()
        log("Initializing backend...")
        if not backend.initialize():
            log("Failed to initialize backend - check Jellyfin connection settings", xbmc.LOGERROR)
            xbmcplugin.endOfDirectory(handle, False)
            return
        log("Backend initialized successfully")
        
        items = []
        
        if action == "get_movies":
            movies = backend.get_movies(limit=0)
            items = [backend._movie_to_listitem(m) for m in movies if m]
            log(f"Returned {len(items)} movies")
            
        elif action == "get_tvshows":
            tvshows = backend.get_tv_shows(limit=0)
            items = [backend._tvshow_to_listitem(t) for t in tvshows if t]
            log(f"Returned {len(items)} tvshows")
            
        elif action == "get_seasons" and tvshow_id:
            seasons = backend.get_seasons(tvshow_id)
            items = [backend._season_to_listitem(s, tvshow_id) for s in seasons if s]
            log(f"Returned {len(items)} seasons")
            
        elif action == "get_episodes":
            episodes = backend.get_episodes(tvshow_id=tvshow_id, season_id=season)
            items = [backend._episode_to_listitem(e) for e in episodes if e]
            log(f"Returned {len(items)} episodes")

        elif action == "get_songs":
            songs = backend.get_songs(album_id=album_id, artist_id=artist_id, limit=limit)
            items = [backend._song_to_listitem(s) for s in songs if s]
            log(f"Returned {len(items)} songs")

        elif action == "get_albums":
            albums = backend.get_music_albums(artist_id=artist_id, limit=limit)
            items = [backend._album_to_listitem(a) for a in albums if a]
            log(f"Returned {len(items)} albums")

        elif action == "get_artists":
            artists = backend.get_music_artists(limit=limit)
            items = [backend._artist_to_listitem(a) for a in artists if a]
            log(f"Returned {len(items)} artists")
        else:
            log(f"Unknown action: {action}", xbmc.LOGWARNING)
        
        if items:
            directory_items = []
            for item in items:
                is_folder = item.isFolder() if hasattr(item, 'isFolder') else False
                directory_items.append((item.getPath(), item, is_folder))
            xbmcplugin.addDirectoryItems(handle, directory_items)
            xbmcplugin.endOfDirectory(handle, True)
        else:
            xbmcplugin.endOfDirectory(handle, False)
        
    except ImportError as e:
        log(f"Import error: {e}", xbmc.LOGWARNING)
        xbmcplugin.endOfDirectory(handle, False)
    except Exception as e:
        log(f"Plugin error: {e}", xbmc.LOGERROR)
        import traceback
        log(traceback.format_exc(), xbmc.LOGERROR)
        xbmcplugin.endOfDirectory(handle, False)


if __name__ == "__main__":
    main()
