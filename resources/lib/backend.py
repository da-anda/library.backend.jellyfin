import xbmc
import xbmcaddon
import xbmcvfs
import json
import os
import threading

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo("id")

_backend_instance = None


def get_backend():
    global _backend_instance
    return _backend_instance


def log(msg, level=xbmc.LOGDEBUG):
    xbmc.log(f"[{ADDON_ID}] {msg}", level)


def get_setting_string(key, default=""):
    try:
        return ADDON.getSettingString(key) or default
    except (TypeError, AttributeError):
        return ADDON.getSetting(key) or default


def get_setting_bool(key, default=False):
    try:
        return ADDON.getSettingBool(key)
    except (TypeError, AttributeError):
        val = ADDON.getSetting(key)
        return val.lower() in ("true", "1", "yes") if val else default


def get_setting_int(key, default=0):
    try:
        return ADDON.getSettingInt(key)
    except (TypeError, AttributeError):
        val = ADDON.getSetting(key)
        return int(val) if val and val.isdigit() else default


LIBRARY_TYPE_MOVIES = 1
LIBRARY_TYPE_TVSHOWS = 2
LIBRARY_TYPE_EPISODES = 4


class JellyfinLibraryBackend:
    def __init__(self):
        from jellyfin.client import JellyfinClient
        self.client = JellyfinClient()
        self._enabled = False
        self._libraries = []
        self._selected_libraries = []
        self._supported_types = 0
        self._cache = {"movies": None, "tvshows": None, "episodes": {}}
        self._cache_lock = threading.Lock()
        self._cache_dir = os.path.join(
            xbmcvfs.translatePath("special://profile/"),
            "addon_data", ADDON_ID, "cache"
        )

    def get_identifier(self):
        return "jellyfin"

    def get_name(self):
        return "Jellyfin"

    def get_supported_content_types(self):
        return self._supported_types

    def is_enabled(self):
        return self._enabled

    def get_priority(self):
        return get_setting_int("backend_priority", 50)

    def initialize(self):
        if not self.client.connect():
            log("Failed to connect to Jellyfin server", xbmc.LOGERROR)
            return False

        try:
            self._load_libraries()
            self._update_supported_types()
        except Exception as e:
            log(f"Failed to load libraries: {e}", xbmc.LOGERROR)
            return False
        
        self._enabled = True
        self._load_cache_from_disk()
        
        global _backend_instance
        _backend_instance = self
        
        log(f"Jellyfin backend initialized with {len(self._selected_libraries)} libraries")
        return True

    def deinitialize(self):
        self._websocket_running = False
        self.client.disconnect()
        self._enabled = False
        self._libraries = []
        self._selected_libraries = []
        
        global _backend_instance
        _backend_instance = None

    def _get_cache_path(self, key):
        return os.path.join(self._cache_dir, f"{key}.json")

    def _load_cache_from_disk(self):
        try:
            if self.has_content_type(LIBRARY_TYPE_MOVIES):
                cached = self._load_from_disk("movies")
                if cached:
                    with self._cache_lock:
                        self._cache["movies"] = cached
                    log(f"Loaded {len(cached)} movies from disk cache")
            
            if self.has_content_type(LIBRARY_TYPE_TVSHOWS):
                cached = self._load_from_disk("tvshows")
                if cached:
                    with self._cache_lock:
                        self._cache["tvshows"] = cached
                    log(f"Loaded {len(cached)} tvshows from disk cache")
        except Exception as e:
            log(f"Failed to load disk cache: {e}", xbmc.LOGWARNING)

    def _load_from_disk(self, key):
        try:
            cache_path = self._get_cache_path(key)
            if xbmcvfs.exists(cache_path):
                with open(cache_path, "r") as f:
                    return json.load(f)
        except Exception as e:
            log(f"Failed to load {key} from disk: {e}", xbmc.LOGWARNING)
        return None

    def _save_to_disk(self, key, data):
        try:
            os.makedirs(self._cache_dir, exist_ok=True)
            cache_path = self._get_cache_path(key)
            with open(cache_path, "w") as f:
                json.dump(data, f)
        except Exception as e:
            log(f"Failed to save {key} to disk: {e}", xbmc.LOGWARNING)

    def _add_stream_info(self, tag, item):
        media_sources = item.get("MediaSources", [])
        if not media_sources:
            return
        
        import xbmc
        
        for media_source in media_sources:
            for stream in media_source.get("MediaStreams", []):
                stream_type = stream.get("Type", "").lower()
                
                if stream_type == "video":
                    video_stream = xbmc.VideoStreamDetail()
                    video_stream.setWidth(stream.get("Width", 0))
                    video_stream.setHeight(stream.get("Height", 0))
                    video_stream.setCodec(stream.get("Codec", ""))
                    video_stream.setLanguage(stream.get("Language", stream.get("DisplayTitle", "")))
                    hdr_type = stream.get("VideoRange", "")
                    if hdr_type:
                        video_stream.setHDRType(hdr_type)
                    tag.addVideoStream(video_stream)
                    
                elif stream_type == "audio":
                    audio_stream = xbmc.AudioStreamDetail()
                    audio_stream.setChannels(stream.get("Channels", -1))
                    audio_stream.setCodec(stream.get("Codec", ""))
                    audio_stream.setLanguage(stream.get("Language", "") or stream.get("DisplayTitle", ""))
                    tag.addAudioStream(audio_stream)
                    
                elif stream_type == "subtitle":
                    subtitle_stream = xbmc.SubtitleStreamDetail()
                    subtitle_stream.setLanguage(stream.get("Language", "") or stream.get("DisplayTitle", ""))
                    tag.addSubtitleStream(subtitle_stream)

    def _movie_to_listitem(self, item):
        import xbmcgui
        
        item_id = item.get("Id", "")
        stream_url = self._get_stream_url(item)
        
        li = xbmcgui.ListItem(label=item.get("Name", ""), path=stream_url)
        
        li.setArt({
            "thumb": self._get_image_url(item, "Primary"),
            "fanart": self._get_image_url(item, "Backdrop"),
            "poster": self._get_image_url(item, "Primary"),
        })
        
        tag = li.getVideoInfoTag()
        if tag:
            tag.setTitle(item.get("Name", ""))
            tag.setPlot(item.get("Overview", ""))
            tag.setYear(item.get("ProductionYear", 0))
            tag.setRating(item.get("CommunityRating", 0.0))
            tag.setMpaa(item.get("OfficialRating", ""))
            tag.setGenres(item.get("Genres", []))
            tag.setStudios([s.get("Name", s) if isinstance(s, dict) else s for s in item.get("Studios", [])])
            tag.setDuration((item.get("RunTimeTicks", 0) // 10000000) // 60)
            tag.setMediaType("movie")
            self._add_stream_info(tag, item)
        
        li.setProperty("jellyfin_id", item_id)
        li.setProperty("library_backend_id", "jellyfin")
        li.setPath(stream_url)
        
        return li

    def _tvshow_to_listitem(self, item):
        import xbmcgui
        
        item_id = item.get("Id", "")
        library_path = f"media://jellyfin/tvshows/titles/{item_id}/"
        
        li = xbmcgui.ListItem(label=item.get("Name", ""), path=library_path)
        li.setIsFolder(True)
        
        li.setArt({
            "thumb": self._get_image_url(item, "Primary"),
            "fanart": self._get_image_url(item, "Backdrop"),
            "poster": self._get_image_url(item, "Primary"),
        })
        
        tag = li.getVideoInfoTag()
        if tag:
            tag.setTitle(item.get("Name", ""))
            tag.setPlot(item.get("Overview", ""))
            tag.setYear(item.get("ProductionYear", 0))
            tag.setRating(item.get("CommunityRating", 0.0))
            tag.setGenres(item.get("Genres", []))
            tag.setMediaType("tvshow")
        
        li.setProperty("jellyfin_id", item_id)
        li.setProperty("library_backend_id", "jellyfin")
        li.setPath(library_path)
        
        return li

    def _season_to_listitem(self, item, tvshow_id):
        import xbmcgui
        
        season_id = item.get("Id", "")
        season_number = item.get("IndexNumber", 0)
        library_path = f"media://jellyfin/tvshows/titles/{tvshow_id}/{season_number}/"
        
        li = xbmcgui.ListItem(label=item.get("Name", f"Season {season_number}"), path=library_path)
        li.setIsFolder(True)
        
        li.setArt({
            "thumb": self._get_image_url(item, "Primary"),
            "fanart": self._get_image_url(item, "Backdrop"),
        })
        
        tag = li.getVideoInfoTag()
        if tag:
            tag.setTitle(item.get("Name", f"Season {season_number}"))
            tag.setSeason(season_number)
            tag.setMediaType("season")
        
        li.setProperty("jellyfin_id", season_id)
        li.setProperty("jellyfin_tvshow_id", str(tvshow_id))
        li.setProperty("season", str(season_number))
        li.setProperty("library_backend_id", "jellyfin")
        li.setPath(library_path)
        
        return li

    def _episode_to_listitem(self, item):
        import xbmcgui
        
        item_id = item.get("Id", "")
        stream_url = self._get_stream_url(item)
        series_id = item.get("SeriesId", "")
        season_number = item.get("ParentIndexNumber", 0)
        
        li = xbmcgui.ListItem(label=item.get("Name", ""), path=stream_url)
        
        li.setArt({
            "thumb": self._get_image_url(item, "Primary"),
            "fanart": self._get_image_url(item, "Backdrop"),
        })
        
        tag = li.getVideoInfoTag()
        if tag:
            tag.setTitle(item.get("Name", ""))
            tag.setPlot(item.get("Overview", ""))
            tag.setYear(item.get("ProductionYear", 0))
            tag.setSeason(season_number)
            tag.setEpisode(item.get("IndexNumber", 0))
            tag.setDuration((item.get("RunTimeTicks", 0) // 10000000) // 60)
            tag.setMediaType("episode")
            self._add_stream_info(tag, item)
        
        li.setProperty("jellyfin_id", item_id)
        li.setProperty("jellyfin_tvshow_id", series_id)
        li.setProperty("season", str(season_number))
        li.setProperty("library_backend_id", "jellyfin")
        li.setPath(stream_url)
        
        return li

    def _get_stream_url(self, item):
        item_id = item.get("Id", "")
        if not item_id:
            return ""
        
        params = {"Static": "true", "MediaSourceId": item_id, "DeviceId": self.client.device_id}
        
        if self.client.token:
            params["api_key"] = self.client.token
        
        from urllib.parse import urlencode
        return f"{self.client.server}/Videos/{item_id}/stream?{urlencode(params)}"

    def _get_image_url(self, item, image_type):
        image_id = item.get("Id")
        image_tag = None
        
        if image_type == "Primary":
            image_tag = item.get("ImageTags", {}).get("Primary")
        elif image_type == "Backdrop":
            backdrops = item.get("BackdropImageTags", [])
            image_tag = backdrops[0] if backdrops else None
        
        if image_id and image_tag:
            return f"{self.client.server}/Items/{image_id}/Images/{image_type}?tag={image_tag}"
        return ""

    def _load_libraries(self):
        self._libraries = self.client.get_libraries()
        selected = get_setting_string("selected_libraries")
        
        if selected:
            selected_ids = set(selected.split(","))
            self._selected_libraries = [lib for lib in self._libraries if lib["id"] in selected_ids]
        else:
            self._selected_libraries = list(self._libraries)
        
        log(f"Selected {len(self._selected_libraries)} libraries")

    def _update_supported_types(self):
        self._supported_types = 0
        sync_movies = get_setting_bool("sync_movies", True)
        sync_tvshows = get_setting_bool("sync_tvshows", True)

        for lib in self._selected_libraries:
            lib_type = lib.get("type", "").lower()
            if lib_type == "movies" and sync_movies:
                self._supported_types |= LIBRARY_TYPE_MOVIES
            elif lib_type == "tvshows" and sync_tvshows:
                self._supported_types |= LIBRARY_TYPE_TVSHOWS | LIBRARY_TYPE_EPISODES

    def has_content_type(self, content_type):
        return (self._supported_types & content_type) != 0

    def _get_library_ids_for_type(self, content_type):
        type_map = {
            LIBRARY_TYPE_MOVIES: ["movies"],
            LIBRARY_TYPE_TVSHOWS: ["tvshows"],
        }
        types_lower = [t.lower() for t in type_map.get(content_type, [])]
        return [lib["id"] for lib in self._selected_libraries if lib.get("type", "").lower() in types_lower]

    def get_movies(self, limit=0, offset=0):
        if not self.has_content_type(LIBRARY_TYPE_MOVIES):
            return []
        
        with self._cache_lock:
            if self._cache["movies"] is not None:
                return self._cache["movies"]
        
        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_MOVIES)
        if not library_ids:
            return []
        
        all_items = []
        for lib_id in library_ids:
            result = self.client.get_movies(parent_id=lib_id, limit=limit, offset=offset)
            if result:
                all_items.extend(result.get("Items", []))
        
        with self._cache_lock:
            self._cache["movies"] = all_items
        self._save_to_disk("movies", all_items)
        
        return all_items

    def get_tv_shows(self, limit=0, offset=0):
        if not self.has_content_type(LIBRARY_TYPE_TVSHOWS):
            return []
        
        with self._cache_lock:
            if self._cache["tvshows"] is not None:
                return self._cache["tvshows"]
        
        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_TVSHOWS)
        if not library_ids:
            return []
        
        all_items = []
        for lib_id in library_ids:
            result = self.client.get_tv_shows(parent_id=lib_id, limit=limit, offset=offset)
            if result:
                all_items.extend(result.get("Items", []))
        
        with self._cache_lock:
            self._cache["tvshows"] = all_items
        self._save_to_disk("tvshows", all_items)
        
        return all_items

    def get_seasons(self, tvshow_id):
        return self.client.get_seasons(tvshow_id)

    def get_episodes(self, tvshow_id=None, season_id=None, limit=0, offset=0):
        if not self.has_content_type(LIBRARY_TYPE_EPISODES):
            return []
        
        result = self.client.get_episodes(series_id=tvshow_id, season_id=season_id, limit=limit, offset=offset)
        return result.get("Items", [])
