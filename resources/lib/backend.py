import xbmc
import xbmcaddon

ADDON_ID = xbmcaddon.Addon().getAddonInfo("id")

LIBRARY_TYPE_MOVIES = 1
LIBRARY_TYPE_TVSHOWS = 2
LIBRARY_TYPE_EPISODES = 4
LIBRARY_TYPE_MUSICVIDEOS = 8
LIBRARY_TYPE_MUSIC = 16
LIBRARY_TYPE_ALBUMS = 32
LIBRARY_TYPE_ARTISTS = 64

_backend_instance = None


def get_backend():
    global _backend_instance
    return _backend_instance


def log(msg, level=xbmc.LOGDEBUG):
    xbmc.log(f"[{ADDON_ID}] {msg}", level)


def get_setting_string(key, default=""):
    addon = xbmcaddon.Addon()
    try:
        return addon.getSettingString(key) or default
    except (TypeError, AttributeError):
        return addon.getSetting(key) or default


def get_setting_bool(key, default=False):
    addon = xbmcaddon.Addon()
    try:
        return addon.getSettingBool(key)
    except (TypeError, AttributeError):
        val = addon.getSetting(key)
        return val.lower() in ("true", "1", "yes") if val else default


def get_setting_int(key, default=0):
    addon = xbmcaddon.Addon()
    try:
        return addon.getSettingInt(key)
    except (TypeError, AttributeError):
        val = addon.getSetting(key)
        return int(val) if val and val.isdigit() else default

class JellyfinLibraryBackend:
    def __init__(self):
        from jellyfin.client import JellyfinClient
        self.client = JellyfinClient()
        self._enabled = False
        self._libraries = []
        self._selected_libraries = []
        self._supported_types = 0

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
        log("initialize: Starting...")
        if not self.client.connect():
            log("Failed to connect to Jellyfin server", xbmc.LOGERROR)
            return False

        try:
            self._load_libraries()
            self._update_supported_types()
        except Exception as e:
            log(f"Failed to load libraries: {e}", xbmc.LOGERROR)
            import traceback
            log(traceback.format_exc(), xbmc.LOGERROR)
            return False
        
        self._enabled = True
        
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
            self._apply_people(tag, item)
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
            self._apply_people(tag, item)
        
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
            self._apply_people(tag, item)
        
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
            self._apply_people(tag, item)
        self._add_stream_info(tag, item)
        
        li.setProperty("jellyfin_id", item_id)
        li.setProperty("jellyfin_tvshow_id", series_id)
        li.setProperty("season", str(season_number))
        li.setProperty("library_backend_id", "jellyfin")
        li.setPath(stream_url)
        
        return li

    def _song_to_listitem(self, item):
        import xbmcgui

        item_id = item.get("Id", "")
        stream_url = self._get_audio_stream_url(item)

        li = xbmcgui.ListItem(label=item.get("Name", ""), path=stream_url)

        li.setArt({
            "thumb": self._get_image_url(item, "Primary"),
            "fanart": self._get_image_url(item, "Backdrop"),
        })

        tag = li.getMusicInfoTag()
        if tag:
            tag.setTitle(item.get("Name", ""))
            tag.setArtist(self._primary_artist(item))
            tag.setAlbum(item.get("Album", ""))
            tag.setTrack(item.get("IndexNumber", 0))
            tag.setDuration(item.get("RunTimeTicks", 0) // 10000000)
            tag.setYear(item.get("ProductionYear", 0))
            tag.setPlayCount(item.get("PlayCount", 0))

        li.setProperty("jellyfin_id", item_id)
        li.setProperty("library_backend_id", "jellyfin")
        li.setPath(stream_url)

        return li

    def _album_to_listitem(self, item):
        import xbmcgui

        item_id = item.get("Id", "")
        path = f"plugin://{ADDON_ID}/?action=get_songs&album_id={item_id}"

        li = xbmcgui.ListItem(label=item.get("Name", ""), path=path)
        li.setIsFolder(True)

        li.setArt({
            "thumb": self._get_image_url(item, "Primary"),
            "fanart": self._get_image_url(item, "Backdrop"),
            "poster": self._get_image_url(item, "Primary"),
        })

        tag = li.getMusicInfoTag()
        if tag:
            tag.setTitle(item.get("Name", ""))
            tag.setArtist(self._primary_artist(item))
            tag.setAlbumArtist(self._primary_artist(item))
            tag.setYear(item.get("ProductionYear", 0))
            tag.setPlayCount(item.get("PlayCount", 0))

        li.setProperty("jellyfin_id", item_id)
        li.setProperty("library_backend_id", "jellyfin")
        li.setPath(path)

        return li

    def _artist_to_listitem(self, item):
        import xbmcgui

        item_id = item.get("Id", "")
        name = item.get("Name", "")
        path = f"plugin://{ADDON_ID}/?action=get_albums&artist_id={item_id}"

        li = xbmcgui.ListItem(label=name, path=path)
        li.setIsFolder(True)

        li.setArt({
            "thumb": self._get_image_url(item, "Primary"),
            "fanart": self._get_image_url(item, "Backdrop"),
        })

        tag = li.getMusicInfoTag()
        if tag:
            tag.setTitle(name)
            tag.setArtist(name)

        li.setProperty("jellyfin_id", item_id)
        li.setProperty("library_backend_id", "jellyfin")
        li.setPath(path)

        return li

    def _primary_artist(self, item):
        artists = item.get("Artists") or []
        if artists:
            return artists[0]
        return item.get("AlbumArtist", "")

    def _get_stream_url(self, item):
        item_id = item.get("Id", "")
        if not item_id:
            return ""
        
        params = {"Static": "true", "MediaSourceId": item_id, "DeviceId": self.client.device_id}
        
        if self.client.token:
            params["api_key"] = self.client.token
        
        from urllib.parse import urlencode
        return f"{self.client.server}/Videos/{item_id}/stream?{urlencode(params)}"

    def _get_audio_stream_url(self, item):
        item_id = item.get("Id", "")
        if not item_id:
            return ""
        
        params = {"Static": "true", "MediaSourceId": item_id, "DeviceId": self.client.device_id}
        
        if self.client.token:
            params["api_key"] = self.client.token
        
        from urllib.parse import urlencode
        return f"{self.client.server}/Audios/{item_id}/stream?{urlencode(params)}"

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

    def _get_person_image_url(self, person):
        person_id = person.get("Id")
        image_tag = (person.get("ImageTags") or {}).get("Primary")
        if person_id and image_tag:
            return f"{self.client.server}/Persons/{person_id}/Images/Primary?tag={image_tag}"
        return ""

    def _apply_people(self, tag, item):
        if not tag:
            return
        people = item.get("People") or []
        if not people:
            return
        directors = []
        writers = []
        cast = []
        director_types = {"Director"}
        writer_types = {"Writer", "Screenwriter", "Lyricist"}
        cast_types = {"Actor", "GuestStar", "Artist"}
        for order, person in enumerate(people):
            name = person.get("Name")
            if not name:
                continue
            ptype = person.get("Type") or ""
            if ptype in director_types:
                directors.append(name)
            elif ptype in writer_types:
                writers.append(name)
            elif ptype in cast_types:
                cast.append(xbmc.Actor(name, person.get("Role") or "", order, self._get_person_image_url(person)))
        if cast:
            tag.setCast(cast)
        if directors:
            tag.setDirectors(directors)
        if writers:
            tag.setWriters(writers)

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
        sync_music = get_setting_bool('sync_music', False)
        sync_musicvideos = get_setting_bool('sync_musicvideos', False)

        for lib in self._selected_libraries:
            lib_type = lib.get("type", "").lower()
            if lib_type == "movies" and sync_movies:
                self._supported_types |= LIBRARY_TYPE_MOVIES
            elif lib_type == "tvshows" and sync_tvshows:
                self._supported_types |= LIBRARY_TYPE_TVSHOWS | LIBRARY_TYPE_EPISODES
            elif lib_type == "music" and sync_music:
                self._supported_types |= LIBRARY_TYPE_MUSIC | LIBRARY_TYPE_ALBUMS | LIBRARY_TYPE_ARTISTS
            elif lib_type == "musicvideos" and sync_musicvideos:
                self._supported_types |= LIBRARY_TYPE_MUSICVIDEOS

    def has_content_type(self, content_type):
        return (self._supported_types & content_type) != 0

    def _get_library_ids_for_type(self, content_type):
        type_map = {
            LIBRARY_TYPE_MOVIES: ["movies"],
            LIBRARY_TYPE_TVSHOWS: ["tvshows"],
            LIBRARY_TYPE_EPISODES: ['tvshows'],
            LIBRARY_TYPE_MUSIC: ['music'],
            LIBRARY_TYPE_ALBUMS: ['music'],
            LIBRARY_TYPE_ARTISTS: ['music'],
            LIBRARY_TYPE_MUSICVIDEOS: ['musicvideos']
        }
        types_lower = [t.lower() for t in type_map.get(content_type, [])]
        return [lib["id"] for lib in self._selected_libraries if lib.get("type", "").lower() in types_lower]

    def get_movies(self, limit=0, offset=0, sort_by='SortName', sort_order='Ascending'):
        if not self.has_content_type(LIBRARY_TYPE_MOVIES):
            return []
        
        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_MOVIES)
        if not library_ids:
            return []
        
        all_items = []
        for lib_id in library_ids:
            result = self.client.get_items(
                parent_id=lib_id,
                item_type='Movie',
                limit=limit,
                offset=offset,
                sort_by=sort_by,
                sort_order=sort_order
            )
            if result:
                all_items.extend(result.get("Items", []))
        
        return all_items

    def get_tv_shows(self, limit=0, offset=0, sort_by='SortName', sort_order='Ascending'):
        if not self.has_content_type(LIBRARY_TYPE_TVSHOWS):
            return []
        
        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_TVSHOWS)
        if not library_ids:
            return []
        
        all_items = []
        for lib_id in library_ids:
            result = self.client.get_items(
                parent_id=lib_id,
                item_type='Series',
                limit=limit,
                offset=offset,
                sort_by=sort_by,
                sort_order=sort_order
            )
            if result:
                all_items.extend(result.get("Items", []))
        
        return all_items

    def get_seasons(self, tvshow_id):
        if not self.has_content_type(LIBRARY_TYPE_TVSHOWS):
            return []

        result = self.client.get(f'Shows/{tvshow_id}/Seasons', params={'UserId': self.user_id, 'Fields': 'People'})
        return result.get('Items', []) if result else []

    def get_episodes(self, tvshow_id=None, season_id=None, limit=None, offset=None):
        if not self.has_content_type(LIBRARY_TYPE_EPISODES):
            return []
        
        params = {'UserId': self.user_id, 'Fields': 'People'}
        if tvshow_id:
            params['SeriesId'] = tvshow_id
        if season_id:
            params['SeasonId'] = season_id
        if limit:
            params['Limit'] = str(limit)
        if offset:
            params['StartIndex'] = str(offset)
            
        result = self.client.get('Shows/Episodes', params=params)
        return result.get('Items', []) if result else []     

    def get_music_artists(self, limit=0, offset=0, sort_by='SortName', sort_order='Ascending'):
        if not self.has_content_type(LIBRARY_TYPE_ARTISTS):
            return []

        library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_ARTISTS)
        if not library_ids:
            return []

        all_items = []
        for lib_id in library_ids:
            result = self.client.get_items(
                parent_id=lib_id,
                item_type='MusicArtist',
                limit=limit,
                offset=offset,
                sort_by=sort_by,
                sort_order=sort_order
            )
            if result:
                all_items.extend(result.get("Items", []))

        return all_items

    def get_music_albums(self, artist_id=None, limit=0, offset=0, sort_by='SortName', sort_order='Ascending'):
        if not artist_id:
            if not self.has_content_type(LIBRARY_TYPE_ALBUMS):
                return []
            library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_ALBUMS)
        else:
            library_ids = [None]
        if not library_ids:
            return []

        all_items = []
        for lib_id in library_ids:
            result = self.client.get_items(
                parent_id=lib_id,
                item_type='MusicAlbum',
                limit=limit,
                offset=offset,
                sort_by=sort_by,
                sort_order=sort_order,
                filters={'ArtistId': artist_id} if artist_id else None
            )
            if result:
                all_items.extend(result.get("Items", []))

        return all_items

    def get_songs(self, album_id=None, artist_id=None, limit=0, offset=0, sort_by='SortName', sort_order='Ascending'):
        if not album_id and not artist_id:
            if not self.has_content_type(LIBRARY_TYPE_MUSIC):
                return []
            library_ids = self._get_library_ids_for_type(LIBRARY_TYPE_MUSIC)
        else:
            library_ids = [None]
        if not library_ids:
            return []

        filters = {}
        if album_id:
            filters['AlbumId'] = album_id
        if artist_id:
            filters['ArtistId'] = artist_id

        all_items = []
        for lib_id in library_ids:
            result = self.client.get_items(
                parent_id=lib_id,
                item_type='Audio',
                limit=limit,
                offset=offset,
                sort_by=sort_by,
                sort_order=sort_order,
                filters=filters if filters else None
            )
            if result:
                all_items.extend(result.get("Items", []))

        return all_items

    def get_genres(self, parent_id=None):
        params = {'UserId': self.user_id}
        if parent_id:
            params['ParentId'] = parent_id
        result = self.client.get('Genres', params=params)
        return result.get('Items', []) if result else []

    def get_music_videos(self, parent_id=None, limit=None, offset=None):
        return self.client.get_items(
            parent_id=parent_id,
            item_type='MusicVideo',
            limit=limit,
            offset=offset
        )
    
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