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
    
    log(f"Plugin called: action={action}, tvshow_id={tvshow_id}, season={season}")
    
    if not action:
        xbmcplugin.endOfDirectory(handle, False)
        return
    
    try:
        from backend import JellyfinLibraryBackend
        
        backend = JellyfinLibraryBackend()
        if not backend.initialize():
            log("Failed to initialize backend", xbmc.LOGERROR)
            xbmcplugin.endOfDirectory(handle, False)
            return
        
        import kodilibrary
        
        if action == "get_movies":
            movies = backend.get_movies(limit=0)
            items = [backend._movie_to_listitem(m) for m in movies if m]
            kodilibrary.set_movies_items("jellyfin", items)
            log(f"Returned {len(items)} movies")
            
        elif action == "get_tvshows":
            tvshows = backend.get_tv_shows(limit=0)
            items = [backend._tvshow_to_listitem(t) for t in tvshows if t]
            kodilibrary.set_tvshows_items("jellyfin", items)
            log(f"Returned {len(items)} tvshows")
            
        elif action == "get_seasons" and tvshow_id:
            seasons = backend.get_seasons(tvshow_id)
            items = [backend._season_to_listitem(s, tvshow_id) for s in seasons if s]
            kodilibrary.set_seasons_items("jellyfin", tvshow_id, items)
            log(f"Returned {len(items)} seasons")
            
        elif action == "get_episodes":
            episodes = backend.get_episodes(tvshow_id=tvshow_id, season_id=season)
            items = [backend._episode_to_listitem(e) for e in episodes if e]
            kodilibrary.set_episodes_items("jellyfin", items)
            log(f"Returned {len(items)} episodes")
        else:
            log(f"Unknown action: {action}", xbmc.LOGWARNING)
        
        xbmcplugin.endOfDirectory(handle, True)
        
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
