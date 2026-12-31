"""A library backend showing a Jellyfin server's movies, TV shows, music videos and music.

It answers what maps onto Jellyfin's /Items parameters and refuses the rest. Play state, user
ratings, artwork, titles, refreshing and removing go to the server. Items play from the server's
static streams, and art is given relative to the server, so the token only reaches Kodi through
describeAccess() and resolveSource(). The server's websocket messages tell Kodi what changed there.
What Kodi plays of the server is reported to it, so it shows on the server's dashboard; the server
can't control Kodi's playback.
"""
import os
import queue
import re
import socket
import sys
import threading
import time
import urllib.parse
import uuid

import kodilibrary
import xbmc
import xbmcaddon
import xbmcvfs

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo('id')
sys.path.insert(0, os.path.join(xbmcvfs.translatePath(ADDON.getAddonInfo('path')), 'resources',
                                'lib'))

import art  # noqa: E402
from jellyfin.client import TICKS, ApiError, Client, Unreachable, new_device_id, \
    server_url  # noqa: E402
from jellyfin.websocket import Closed, WebSocket  # noqa: E402
from listing import JELLYFIN_TYPES, KODI_TYPES, Lister, content_of, server_id  # noqa: E402

CONTENT_TYPES = ('movies', 'tvshows', 'musicvideos', 'music')
# How often it checks whether the server can be reached while the websocket is down, in seconds
CHECK_INTERVAL = 60
# How long a change the backend stored itself isn't reported again when the server announces it
OWN_WRITE_SECONDS = 10
# How often the server is told how far playback is, in seconds
PROGRESS_INTERVAL = 10
# How many sources it handed out it remembers, to know them when Kodi plays them
SOURCES_KEPT = 20
PLAY_STATE = ('PlayCount', 'Played', 'LastPlayedDate', 'PlaybackPositionTicks')


def log(message, level=xbmc.LOGINFO):
    xbmc.log(f'[library.backend.jellyfin] {message}', level)


def read_settings():
    addon = xbmcaddon.Addon()
    device_id = addon.getSetting('device_id')
    if not device_id:
        device_id = new_device_id()
        addon.setSetting('device_id', device_id)
    return {'server': server_url(addon.getSetting('server_address'),
                                 addon.getSettingBool('use_https')),
            'username': addon.getSetting('username'), 'password': addon.getSetting('password'),
            'verify_ssl': addon.getSettingBool('verify_ssl'),
            'timeout': addon.getSettingInt('connect_timeout') or 10,
            'device_id': device_id, 'token': addon.getSetting('access_token'),
            'user_id': addon.getSetting('user_id'),
            'content': {t for t in CONTENT_TYPES if addon.getSettingBool(f'content_{t}')},
            'hide_stubs': addon.getSettingBool('hide_disc_stubs'),
            'libraries': {t: addon.getSetting(f'library_{t}') for t in CONTENT_TYPES
                          if addon.getSetting(f'library_{t}')}}


def instance_of(settings):
    """The instance id of a configured server: its address and the user."""
    address = settings['server'].split('://', 1)[-1] if settings['server'] else 'unconfigured'
    name = f'{address}.{settings["username"]}' if settings['username'] else address
    return re.sub(r'[^a-z0-9._-]', '-', name.lower())[:64]


class Backend(kodilibrary.Backend):
    def __init__(self):
        super().__init__()
        self.online = True
        self.own_writes = {}
        self.lock = threading.Lock()
        # What resolveSource() handed out, by the item's id
        self.sources = {}
        # The play state to give the server back when playback of an item stops: as it was
        # before, with what Kodi stored meanwhile
        self.played = {}
        self.play_state_lock = threading.Lock()
        self.configure()

    def configure(self):
        self.settings = read_settings()
        s = self.settings
        self.client = Client(s['server'], s['device_id'], s['token'], s['user_id'],
                             s['verify_ssl'], s['timeout'])
        self.lister = Lister(self.client, s['hide_stubs'], s['libraries'])

    # Connection

    def sign_in(self):
        """Signs in with the stored token, or with the user name and password; True if signed in."""
        if self.client.token and self.client.ping():
            return True
        if not self.settings['username']:
            return False
        try:
            self.client.authenticate(self.settings['username'], self.settings['password'])
        except (Unreachable, ApiError) as e:
            log(f'can\'t sign in: {e}', xbmc.LOGWARNING)
            return False
        addon = xbmcaddon.Addon()
        addon.setSetting('access_token', self.client.token)
        addon.setSetting('user_id', self.client.user_id)
        log(f'signed in as {self.settings["username"]}')
        # Art Kodi reads with the old token would be refused
        self.notifyAccessChanged()
        return True

    def set_online(self, online):
        if online == self.online:
            return
        self.online = online
        log(f'server {"reachable" if online else "unreachable"}')
        self.notifyState(online)
        if online:
            # Kodi learns again what there is; the server may have changed meanwhile
            for content_type in CONTENT_TYPES:
                self.notifyContentChanged(content_type)

    def check(self):
        online = self.sign_in()
        if online:
            try:
                self.client.post('Sessions/Capabilities/Full',
                                 {'PlayableMediaTypes': ['Video', 'Audio'], 'SupportedCommands': [],
                                  'SupportsMediaControl': False})
            except (Unreachable, ApiError) as e:
                log(f'can\'t tell the server the capabilities: {e}', xbmc.LOGDEBUG)
        self.set_online(online)

    def _call(self, function, *args, **kwargs):
        try:
            return function(*args, **kwargs)
        except Unreachable as e:
            log(f'server unreachable: {e}', xbmc.LOGWARNING)
            self.set_online(False)
            raise RuntimeError(f'server unreachable: {e}') from e
        except ApiError as e:
            raise RuntimeError(f'the server refused: {e}') from e

    def _stored(self, references, aspects):
        """Reports changes it stored, and keeps the server's announcements of them from being
        reported again."""
        with self.lock:
            now = time.monotonic()
            for reference in references:
                self.own_writes[reference.getId()] = now
        self.notifyChanged(references, aspects)

    def own_write(self, item_id):
        with self.lock:
            self.own_writes[item_id] = time.monotonic()

    def is_own_write(self, item_id):
        with self.lock:
            stored = self.own_writes.get(item_id)
            return stored is not None and time.monotonic() - stored < OWN_WRITE_SECONDS

    def serves(self, kind, of=''):
        """Whether the settings let it serve items of a kind; listings of a content type turned
        off are empty, so Kodi takes it as having none."""
        content = content_of(kind, of)
        return not content or content in self.settings['content']

    # Reading

    def list(self, request):
        if not self.serves(request.getKind(), request.getMediaType()):
            log(f'list {request.getKind()} of {request.getMediaType()}: turned off', xbmc.LOGDEBUG)
            return
        result = self._call(self.lister.answer, request)
        parent = request.getParent()
        role = f' ({request.getRole()})' if request.getRole() else ''
        log(f'list {request.getKind()}{role} of {request.getMediaType()}, parent '
            f'{parent.getType() + "/" + parent.getId() if parent else None}, '
            f'query {request.getQuery()!r}, sort {request.getSort().getField()!r}, '
            f'page {request.getStart()}..{request.getEnd()}, ids {request.getIds()}: {result}')

    def getItem(self, request):
        reference = request.getReference()
        if not self.serves(reference.getType()):
            return
        item = self._call(self.lister.item_of, reference.getType(), reference.getId(),
                          request.getDetails())
        if item:
            request.setItem(item)

    def resolveSource(self, request):
        reference = request.getReference()
        if reference.getType() not in ('movie', 'episode', 'musicvideo', 'song', 'extra'):
            return
        entry = self._call(self.client.item, reference.getId())
        if not entry:
            log(f'resolve {reference.getType()}/{reference.getId()}: gone', xbmc.LOGWARNING)
            return
        if entry.get('VideoType') in ('Dvd', 'BluRay'):
            # A disc folder can't be streamed as one file
            log(f'resolve {reference.getType()}/{reference.getId()}: a disc folder, not playable',
                xbmc.LOGWARNING)
            return
        audio = reference.getType() == 'song' or entry.get('MediaType') == 'Audio'
        media = 'Audio' if audio else 'Videos'
        url = self.client.url(f'{media}/{reference.getId()}/stream',
                              {'static': True, 'mediaSourceId': request.getSourceId(),
                               'deviceId': self.client.device_id})
        # The file as the server sees it, which Kodi plays itself if it reaches it (path substitution)
        source = next((s for s in entry.get('MediaSources') or []
                       if s.get('Id') == request.getSourceId()), {})
        path = source.get('Path') or entry.get('Path')
        direct_path = None
        if path and source.get('Protocol', 'File') == 'File':
            direct_path = path
            direct = kodilibrary.PlaybackOption(path)
            direct.setPlayMethod('directpath')
            request.addPlaybackOption(direct)
        stream = kodilibrary.PlaybackOption(url)
        stream.setHeaders(self.client.headers())
        request.addPlaybackOption(stream)
        user_data = entry.get('UserData') or {}
        with self.lock:
            self.sources.pop(reference.getId(), None)
            self.sources[reference.getId()] = {
                'ItemId': reference.getId(), 'MediaSourceId': request.getSourceId(),
                'PlaySessionId': uuid.uuid4().hex, 'path': direct_path,
                'play_state': {k: user_data[k] for k in PLAY_STATE if k in user_data}}
            while len(self.sources) > SOURCES_KEPT:
                del self.sources[next(iter(self.sources))]
        log(f'resolve {reference.getType()}/{reference.getId()}: '
            f'{path + " or " if path else ""}{url}')

    def source_played(self, file, item_path):
        """What it handed out for a file Kodi plays, and the server's name of how it's played;
        None if it isn't its."""
        file = file.split('|', 1)[0]
        url = urllib.parse.urlsplit(file)
        stream = re.search(r'/(?:Videos|Audio)/([^/]+)/stream$', url.path)
        with self.lock:
            if stream and file.startswith(self.client.server + '/'):
                source_id = dict(urllib.parse.parse_qsl(url.query)).get('mediaSourceId')
                given = self.sources.get(stream[1])
                if given and given['MediaSourceId'] == source_id:
                    return given, 'DirectStream'
                return None
            given = next((g for g in self.sources.values() if g['path'] == file), None)
            if given:
                return given, 'DirectPlay'
            # A file Kodi reaches by path substitution is known by the item's path:
            # media://backends/<provider>/<instance>/items/<type>/<id>
            parts = [urllib.parse.unquote(p) for p in item_path.split('?', 1)[0].split('/')]
            if parts[:6] != ['media:', '', 'backends', ADDON_ID, instance_of(self.settings),
                             'items'] or len(parts) < 8:
                return None
            given = self.sources.get(parts[7])
            return (given, 'DirectStream' if stream else 'DirectPlay') if given else None

    def describeAccess(self, request):
        request.setBaseUrl(self.client.server + '/')
        request.setHeaders(self.client.headers())

    # Writing

    def update(self, reference, changes):
        item_id = server_id(reference.getId())
        if reference.getType() in ('tvshow', 'season', 'set'):
            self._mark(reference, item_id, changes)
            return
        aspects = []
        user_data = {}
        if changes.hasPlayCount():
            user_data['PlayCount'] = changes.getPlayCount()
            user_data['Played'] = changes.getPlayCount() > 0
        if changes.hasLastPlayed():
            user_data['LastPlayedDate'] = changes.getLastPlayed() or None
        if changes.hasResumePoint():
            user_data['PlaybackPositionTicks'] = int(changes.getResumePosition() * TICKS)
        if user_data:
            aspects.append('progress')
        if changes.hasUserRating():
            user_data['Rating'] = changes.getUserRating()
            aspects.append('userrating')
        if user_data:
            with self.play_state_lock:
                self._call(self.client.post, f'UserItems/{item_id}/UserData', user_data,
                           userId=self.client.user_id)
                if item_id in self.played:
                    self.played[item_id].update(user_data)

        art_types = changes.getArtTypes()
        for art_type in art_types:
            self._call(art.store, self.client, item_id, art_type, changes.getArt(art_type),
                       changes.isArtFile(art_type))
        if art_types:
            aspects.append('chooseart')

        if changes.hasTitle() or changes.hasSortTitle():
            entry = self._call(self.client.item, item_id)
            if not entry:
                raise RuntimeError(f'no item {item_id}')
            # The server gives it, but fails to read it back (TrickplayInfoDto)
            entry.pop('Trickplay', None)
            if changes.hasTitle():
                entry['Name'] = changes.getTitle()
            if changes.hasSortTitle():
                entry['ForcedSortName'] = changes.getSortTitle()
            self._call(self.client.post, f'Items/{item_id}', entry)
            aspects.append('editdetails')

        log(f'update {reference.getType()}/{item_id}: {", ".join(aspects)}')
        self._stored([reference], aspects)

    def _mark(self, reference, item_id, changes):
        """Marks a series, season or box set played or unplayed as a whole (declared as holders in
        addon.xml): the server marks every episode or movie in it, clearing their positions, and
        announces each of them. They are reported with the holder instead, so Kodi lists the
        holder's listings again once rather than again for the announcement."""
        if not changes.hasPlayCount():
            raise RuntimeError(f'only marking a {reference.getType()} played or unplayed')
        entries, _ = self._call(self.client.items, parentId=item_id, recursive=True,
                                enableImages=False, enableUserData=False)
        held = [kodilibrary.Reference(KODI_TYPES[e['Type']], e['Id']) for e in entries
                if KODI_TYPES.get(e.get('Type')) in JELLYFIN_TYPES]
        if changes.getPlayCount() > 0:
            self._call(self.client.post, f'UserPlayedItems/{item_id}', userId=self.client.user_id,
                       datePlayed=changes.getLastPlayed() if changes.hasLastPlayed() else None)
        else:
            self._call(self.client.delete, f'UserPlayedItems/{item_id}',
                       userId=self.client.user_id)
        log(f'update {reference.getType()}/{item_id}: '
            f'{"played" if changes.getPlayCount() > 0 else "unplayed"}')
        self._stored([reference] + held, ['progress'])

    def refresh(self, reference):
        self._call(self.client.post, f'Items/{server_id(reference.getId())}/Refresh',
                   metadataRefreshMode='FullRefresh', imageRefreshMode='FullRefresh',
                   replaceAllMetadata=False, replaceAllImages=False)
        # The server refreshes in the background and announces the changed item
        log(f'refresh {reference.getType()}/{reference.getId()}')

    def remove(self, reference):
        self._call(self.client.delete, f'Items/{server_id(reference.getId())}')
        log(f'remove {reference.getType()}/{reference.getId()}')
        with self.lock:
            self.own_writes[reference.getId()] = time.monotonic()
        self.notifyRemoved([reference])

    def listArtTypes(self, request):
        for art_type in art.art_types(request.getReference().getType()):
            request.addArtType(art_type)

    def listArt(self, request):
        reference = request.getReference()
        count = self._call(art.choices, self.client, server_id(reference.getId()),
                           request.getArtType(),
                           request.getFolder(), request)
        log(f'art {request.getArtType()} of {reference.getType()}/{reference.getId()}'
            f'{" from " + request.getFolder() if request.getFolder() else ""}: {count} images')


class Announcements:
    """Tells Kodi what the server announces over its websocket: changed play state, added,
    changed and removed items. Checks whether the server can be reached while it can't listen."""

    def __init__(self, backend, monitor):
        self.backend = backend
        self.monitor = monitor
        self.restart = threading.Event()
        self.warned = False

    def run(self):
        while not self.monitor.abortRequested():
            self.restart.clear()
            backend = self.backend
            backend.check()
            if backend.online:
                try:
                    self.listen(backend)
                except (OSError, Closed) as e:
                    # Without it, changes made on the server don't reach Kodi
                    log(f'can\'t listen to the server: {e}',
                        xbmc.LOGDEBUG if self.warned else xbmc.LOGWARNING)
                    self.warned = True
                if self.monitor.abortRequested():
                    break
                backend.check()
            if self.monitor.waitForAbort(1 if self.restart.is_set() else CHECK_INTERVAL):
                break

    def listen(self, backend):
        client = backend.client
        ws = WebSocket(client.websocket_url(), client.headers(), backend.settings['verify_ssl'],
                       backend.settings['timeout'])
        log('listening to the server')
        self.warned = False
        keep_alive, last_sent = 30, time.monotonic()
        ws.settimeout(1)
        try:
            while not self.monitor.abortRequested() and not self.restart.is_set():
                if time.monotonic() - last_sent > keep_alive:
                    ws.send_json({'MessageType': 'KeepAlive'})
                    last_sent = time.monotonic()
                try:
                    message = ws.receive_json()
                except socket.timeout:
                    continue
                kind, data = message.get('MessageType'), message.get('Data')
                if kind == 'ForceKeepAlive' and data:
                    keep_alive = max(int(data) // 2, 5)
                elif kind == 'UserDataChanged' and data:
                    ids = [d.get('ItemId') for d in data.get('UserDataList') or []]
                    self.report(backend, 'changed', ids, ['progress', 'userrating'])
                elif kind == 'LibraryChanged' and data:
                    self.report(backend, 'added', data.get('ItemsAdded') or [])
                    self.report(backend, 'changed', data.get('ItemsUpdated') or [])
                    self.report(backend, 'removed', data.get('ItemsRemoved') or [])
        finally:
            ws.close()

    def report(self, backend, what, ids, aspects=None):
        ids = [i for i in ids if i and not backend.is_own_write(i)]
        if not ids:
            return
        types = dict((i, backend.lister.types[i]) for i in ids if i in backend.lister.types)
        unknown = [i for i in ids if i not in types]
        if unknown and what != 'removed':
            try:
                entries, _ = backend.client.items(ids=','.join(unknown))
                types.update((e['Id'], KODI_TYPES[e['Type']]) for e in entries
                             if e.get('Type') in KODI_TYPES)
            except (Unreachable, ApiError) as e:
                log(f'can\'t look up announced items: {e}', xbmc.LOGWARNING)
        references = [kodilibrary.Reference(t, i) for i, t in types.items()
                      if t in JELLYFIN_TYPES and backend.serves(t)]
        if references:
            log(f'server: {what} {len(references)} items', xbmc.LOGDEBUG)
            if what == 'added':
                backend.notifyAdded(references)
            elif what == 'removed':
                backend.notifyRemoved(references)
            else:
                backend.notifyChanged(references, aspects or [])
        if what == 'removed' and unknown:
            # Items it never listed: what they were is gone with them
            for content_type in CONTENT_TYPES:
                backend.notifyContentChanged(content_type)


class Playback(xbmc.Player):
    """Reports to the server what Kodi plays of it: when it starts, how far it is, and when it
    stops. The callbacks only queue what happened; the reports go from another thread."""

    def __init__(self, backend, monitor):
        super().__init__()
        self.backend = backend
        self.monitor = monitor
        self.events = queue.Queue()
        self.playing = None
        self.position = 0.0
        self.paused = False
        self.reported = 0.0

    def _queue(self, *event):
        self.events.put(event)

    def onAVStarted(self):
        try:
            self._queue('start', self.getPlayingFile(), self.getPlayingItem().getPath(),
                        self.getTime())
        except RuntimeError:
            pass

    def _progress(self, paused):
        try:
            self._queue('progress', paused, self.getTime())
        except RuntimeError:
            pass

    def onPlayBackPaused(self):
        self._progress(True)

    def onPlayBackResumed(self):
        self._progress(False)

    def onPlayBackSeek(self, position, offset):
        self._queue('progress', None, position / 1000)

    def onPlayBackStopped(self):
        self._queue('stop')

    onPlayBackEnded = onPlayBackError = onPlayBackStopped

    def run(self):
        while not self.monitor.abortRequested():
            try:
                event = self.events.get(timeout=1)
            except queue.Empty:
                event = None
            self.handle(event)
        # Kodi stops playback before its add-ons, so the server still learns that it ended
        while True:
            try:
                self.handle(self.events.get_nowait())
            except queue.Empty:
                break
        if self.playing:
            self.stop()

    def handle(self, event):
        """Reports an event the callbacks queued; None checks whether progress is due."""
        kind = event[0] if event else None
        if kind in ('start', 'stop') and self.playing:
            self.stop()
        if kind == 'start':
            found = self.backend.source_played(event[1], event[2])
            if not found:
                return
            given, method = found
            self.playing = dict(given, PlayMethod=method)
            self.position, self.paused = event[3], False
            with self.backend.play_state_lock:
                self.backend.played[given['ItemId']] = dict(given['play_state'])
            self.report(self.playing['ItemId'], 'Sessions/Playing', self.info())
        elif self.playing and kind == 'progress':
            if event[1] is not None:
                self.paused = event[1]
            self.position = event[2]
            self.report(self.playing['ItemId'], 'Sessions/Playing/Progress', self.info())
        elif self.playing and kind is None:
            try:
                self.position = self.getTime()
            except RuntimeError:
                pass
            if time.monotonic() - self.reported >= PROGRESS_INTERVAL:
                self.report(self.playing['ItemId'], 'Sessions/Playing/Progress', self.info())

    def info(self):
        p = self.playing
        return {'ItemId': p['ItemId'], 'MediaSourceId': p['MediaSourceId'],
                'PlaySessionId': p['PlaySessionId'], 'PlayMethod': p['PlayMethod'],
                'CanSeek': True, 'IsPaused': self.paused,
                'PositionTicks': int(self.position * TICKS)}

    def stop(self):
        p, self.playing = self.playing, None
        backend = self.backend
        with backend.play_state_lock:
            self.report(p['ItemId'], 'Sessions/Playing/Stopped',
                        {'ItemId': p['ItemId'], 'MediaSourceId': p['MediaSourceId'],
                         'PlaySessionId': p['PlaySessionId'],
                         'PositionTicks': int(self.position * TICKS)})
            # The server counts plays and keeps resume points of its own when told of playback;
            # the play state Kodi stored stands
            play_state = backend.played.pop(p['ItemId'], None)
            if play_state:
                self.report(p['ItemId'], f'UserItems/{p["ItemId"]}/UserData', play_state,
                            userId=backend.client.user_id)

    def report(self, item_id, path, body, **params):
        """Posts a report; the server's announcement of the play state it changes isn't
        reported to Kodi, and a failure doesn't disturb playback."""
        self.reported = time.monotonic()
        self.backend.own_write(item_id)
        try:
            self.backend.client.post(path, body, **params)
        except (Unreachable, ApiError) as e:
            log(f'can\'t report playback ({path}): {e}', xbmc.LOGDEBUG)
        finally:
            self.backend.own_write(item_id)


class Settings(xbmc.Monitor):
    def __init__(self, backend):
        super().__init__()
        self.backend = backend
        self.announcements = None

    def onSettingsChanged(self):
        before = (instance_of(self.backend.settings), self.backend.settings['server'],
                  self.backend.settings['username'], self.backend.settings['password'])
        content = self.backend.settings['content']
        hide_stubs = self.backend.settings['hide_stubs']
        libraries = self.backend.settings['libraries']
        self.backend.configure()
        settings = self.backend.settings
        if before[1:] == (settings['server'], settings['username'], settings['password']):
            # A content type turned on or off, disc stubs shown or hidden, or another library
            # chosen: Kodi learns again what there is of it
            changed = content ^ settings['content']
            if hide_stubs != settings['hide_stubs']:
                changed |= {'movies', 'tvshows', 'musicvideos'} & settings['content']
            changed |= {t for t in settings['content']
                        if libraries.get(t) != settings['libraries'].get(t)}
            for content_type in sorted(changed):
                self.backend.notifyContentChanged(content_type)
            return
        # Another server or user: sign in anew
        xbmcaddon.Addon().setSetting('access_token', '')
        self.backend.client.token = ''
        self.backend.notifyAccessChanged()
        instance = instance_of(settings)
        if instance != before[0]:
            # Another server is another instance; Kodi takes it as online until told otherwise
            if not kodilibrary.register(self.backend, instance):
                log(f'could not register as {instance}', xbmc.LOGERROR)
            self.backend.online = True
        for content_type in CONTENT_TYPES:
            self.backend.notifyContentChanged(content_type)
        if self.announcements:
            self.announcements.restart.set()


backend = Backend()
settings = Settings(backend)
if kodilibrary.register(backend, instance_of(backend.settings)):
    log(f'serving {instance_of(backend.settings)}')
    settings.announcements = Announcements(backend, settings)
    listening = threading.Thread(target=settings.announcements.run, daemon=True)
    listening.start()
    playback = Playback(backend, settings)
    reporting = threading.Thread(target=playback.run, daemon=True)
    reporting.start()
    backend.serve()
    # The server learns that Kodi is gone: the websocket closes, and playback is reported stopped
    for thread in (listening, reporting):
        thread.join(timeout=backend.settings['timeout'] + 2)
else:
    log('could not register', xbmc.LOGERROR)
