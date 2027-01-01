"""Answers Kodi's listing and item requests from a Jellyfin server."""
import time
from collections import namedtuple

import kodilibrary
import xbmc

from jellyfin.client import TICKS, ApiError
from query import Query, Unsupported, page_of, sort_of
from variant_labels import labels_of

# Kodi's media types and Jellyfin's item types
JELLYFIN_TYPES = {'movie': 'Movie', 'tvshow': 'Series', 'season': 'Season', 'episode': 'Episode',
                  'musicvideo': 'MusicVideo', 'artist': 'MusicArtist', 'album': 'MusicAlbum',
                  'song': 'Audio', 'set': 'BoxSet'}
KODI_TYPES = {v: k for k, v in JELLYFIN_TYPES.items()}
MUSIC_TYPES = ('artist', 'album', 'song')
PLAYABLE = ('movie', 'episode', 'musicvideo', 'song')
# The content type Kodi's media types belong to; the settings turn content types on and off and
# may narrow each to one library
CONTENT_OF = {'movie': 'movies', 'set': 'movies', 'tvshow': 'tvshows', 'season': 'tvshows',
              'episode': 'tvshows', 'musicvideo': 'musicvideos', 'artist': 'music',
              'album': 'music', 'song': 'music'}


def content_of(kind, of=''):
    """The content type of a listing of a kind of items or values of a media type."""
    return CONTENT_OF.get(kind) or CONTENT_OF.get(of)


# The types the server keeps disc stubs (.disc files) of, as placeholders
STUB_TYPES = ('movie', 'episode', 'musicvideo')

# What a parent of these types holds, listed by its id
CHILDREN = {'tvshow': 'season', 'season': 'episode', 'set': 'movie', 'artist': 'album',
            'album': 'song'}


def _within(parent_type, kind):
    """Whether items of a kind are below a parent of a type, a level or more."""
    child = CHILDREN.get(parent_type)
    while child:
        if child == kind:
            return True
        child = CHILDREN.get(child)
    return False


# Values a listing can be narrowed by, and the /Items parameter taking the value
VALUE_PARAMS = {'genre': 'genres', 'tag': 'tags', 'studio': 'studios', 'year': 'years',
                'person': 'personIds'}
# The category types the server keeps values of as items, and the /Items parameter taking their ids
CATEGORY_PARAMS = {'genre': 'genreIds', 'studio': 'studioIds'}
# Kodi's roles of people and Jellyfin's person types
ROLES = {'actor': 'Actor', 'director': 'Director', 'writer': 'Writer'}
ROLE_OF_TYPE = {person_type: role for role, person_type in ROLES.items()}

# A node of a listing between people and items, with the person's link to the item
Credited = namedtuple('Credited', 'item role label position')
# Music video artists are artists, not people; their ids are marked so a listing narrowed by one
# asks for its artist
ARTIST_ID = 'artist:'
# What the server does for a person: a server item it refreshes and has images of; renaming and
# removing people isn't offered. Genres, studios, tags, years and roles are listed by name and
# store nothing
PERSON_CAPABILITIES = ['chooseart', 'refresh']
# The count of a value's items of a type, which the server gives with the field ItemCounts
COUNT_FIELDS = {'movie': 'MovieCount', 'tvshow': 'SeriesCount', 'episode': 'EpisodeCount',
                'musicvideo': 'MusicVideoCount', 'album': 'AlbumCount', 'song': 'SongCount'}

# Fields every listed item is asked with, and those Kodi's details add. People (cast, directors,
# writers) are slow for the server to give, so only the details bring them
FIELDS = ['Overview', 'Genres', 'Studios', 'ProviderIds', 'DateCreated', 'SortName',
          'OriginalTitle', 'Taglines', 'ProductionLocations', 'RecursiveItemCount', 'ChildCount',
          'MediaSourceCount', 'LocalTrailerCount', 'SpecialFeatureCount']
DETAIL_FIELDS = {'tags': 'Tags', 'streamdetails': 'MediaStreams', 'people': 'People',
                 'variants': 'MediaSources'}

# Kodi's art types and Jellyfin's image types; the primary image is a poster or a thumb
PRIMARY_ART = {'movie': 'poster', 'tvshow': 'poster', 'season': 'poster', 'set': 'poster',
               'musicvideo': 'poster', 'episode': 'thumb', 'artist': 'thumb', 'album': 'thumb',
               'song': 'thumb'}
OTHER_ART = {'Logo': 'clearlogo', 'Banner': 'banner', 'Thumb': 'landscape', 'Art': 'clearart',
             'Disc': 'discart'}
# The image types of music artists, as Kodi's artists have them; one image of each
ARTIST_IMAGES = 'Primary,Backdrop,Logo,Banner,Thumb,Art'
# The fields of an artist that _artist_item() reads
ARTIST_FIELDS = 'Overview,SortName,Genres,ProviderIds'
IMAGE_TYPES = {'poster': 'Primary', 'thumb': 'Primary', 'fanart': 'Backdrop',
               'clearlogo': 'Logo', 'banner': 'Banner', 'landscape': 'Thumb', 'clearart': 'Art',
               'discart': 'Disc'}
# The art types the user can choose images of, by Kodi's media type
ART_TYPES = {
    'movie': ['poster', 'fanart', 'clearlogo', 'banner', 'landscape', 'clearart', 'discart'],
    'tvshow': ['poster', 'fanart', 'clearlogo', 'banner', 'landscape', 'clearart'],
    'season': ['poster', 'fanart', 'banner', 'landscape'],
    'episode': ['thumb'],
    'musicvideo': ['poster', 'fanart', 'clearlogo', 'landscape'],
    'set': ['poster', 'fanart', 'clearlogo', 'banner', 'landscape', 'clearart', 'discart'],
    'artist': ['thumb', 'fanart', 'clearlogo', 'banner'],
    'person': ['thumb', 'fanart', 'clearlogo', 'banner'],
    'album': ['thumb', 'fanart', 'discart'],
    'song': ['thumb'],
}

# Containers and the MIME types they are played as
MIME_TYPES = {'mkv': 'video/x-matroska', 'mp4': 'video/mp4', 'm4v': 'video/mp4',
              'avi': 'video/x-msvideo', 'ts': 'video/mp2t', 'm2ts': 'video/mp2t',
              'webm': 'video/webm', 'mov': 'video/quicktime', 'wmv': 'video/x-ms-wmv',
              'mp3': 'audio/mpeg', 'flac': 'audio/flac', 'm4a': 'audio/mp4', 'ogg': 'audio/ogg',
              'opus': 'audio/ogg', 'wav': 'audio/wav', 'aac': 'audio/aac'}
SOURCE_KINDS = {'Iso': 'discimage', 'Dvd': 'discfolder', 'BluRay': 'discfolder'}
THEME_TYPES = ('ThemeSong', 'ThemeVideo')

# Provider ids and the external ids Kodi knows them by
EXTERNAL_IDS = {'Imdb': 'imdb', 'Tmdb': 'tmdb', 'Tvdb': 'tvdb', 'TmdbCollection': 'tmdb',
                'MusicBrainzArtist': 'musicbrainz', 'MusicBrainzAlbum': 'musicbrainz',
                'MusicBrainzRecording': 'musicbrainz',
                'MusicBrainzReleaseGroup': 'musicbrainzreleasegroup'}
# For songs Jellyfin keeps the release track id too; the recording id names the song
TRACK_IDS = ('MusicBrainzRecording', 'MusicBrainzTrack')


def _category(category_type, name, value_id='', image_tags=None):
    """A genre, studio or country, with the server's id where it keeps the value as an item."""
    category = kodilibrary.Category(category_type, name)
    if value_id:
        category.setId(value_id)
    if value_id and (image_tags or {}).get('Primary'):
        category.setArt({'thumb': image_path(value_id, 'Primary', image_tags['Primary'])})
    return category


def _add_categories(item, entry, music=False):
    for genre in entry.get('GenreItems') or [{'Name': g} for g in entry.get('Genres') or []]:
        item.addCategory(_category('genre', genre.get('Name', ''), genre.get('Id', '')))
    if music:
        return
    for studio in entry.get('Studios') or []:
        item.addCategory(_category('studio', studio.get('Name', ''), studio.get('Id', '')))
    for country in entry.get('ProductionLocations') or []:
        item.addCategory(_category('country', country))


def image_path(item_id, image_type, tag, index=None):
    """An image of the server, relative to it; Kodi reads it through describeAccess()."""
    path = f'Items/{item_id}/Images/{image_type}'
    if index is not None:
        path += f'/{index}'
    return f'{path}?tag={tag}'


def _date(value):
    """A date and time the server recorded (added, last played) as Kodi's "YYYY-MM-DD HH:MM:SS";
    empty for none. The server fills in one it doesn't know with a placeholder such as
    0001-01-01 or 1601-01-01, which is none."""
    if not value or value[:4] < '1970':
        return ''
    return value[:19].replace('T', ' ')


def _art(entry, kodi_type):
    art = {}
    item_id, tags = entry['Id'], entry.get('ImageTags') or {}
    if tags.get('Primary'):
        art[PRIMARY_ART.get(kodi_type, 'thumb')] = image_path(item_id, 'Primary', tags['Primary'])
    for image_type, art_type in OTHER_ART.items():
        if tags.get(image_type):
            art[art_type] = image_path(item_id, image_type, tags[image_type])
    backdrops = entry.get('BackdropImageTags') or []
    if backdrops:
        art['fanart'] = image_path(item_id, 'Backdrop', backdrops[0], 0)

    # The art of the items holding it, as "<holder type>.<art type>"
    holder = {'episode': 'tvshow', 'season': 'tvshow', 'song': 'artist',
              'album': 'artist'}.get(kodi_type)
    if holder:
        if kodi_type in ('episode', 'season') and entry.get('SeriesPrimaryImageTag'):
            art['tvshow.poster'] = image_path(entry['SeriesId'], 'Primary',
                                              entry['SeriesPrimaryImageTag'])
        if entry.get('ParentBackdropItemId') and entry.get('ParentBackdropImageTags'):
            art[f'{holder}.fanart'] = image_path(entry['ParentBackdropItemId'], 'Backdrop',
                                                 entry['ParentBackdropImageTags'][0], 0)
        for field, art_type in (('Logo', 'clearlogo'), ('Thumb', 'landscape'), ('Art', 'clearart')):
            if entry.get(f'Parent{field}ItemId') and entry.get(f'Parent{field}ImageTag'):
                art[f'{holder}.{art_type}'] = image_path(entry[f'Parent{field}ItemId'], field,
                                                         entry[f'Parent{field}ImageTag'])
    if kodi_type == 'episode' and entry.get('ParentPrimaryImageItemId') and \
            entry.get('ParentPrimaryImageItemId') != entry.get('SeriesId') and \
            entry.get('ParentPrimaryImageTag'):
        art['season.poster'] = image_path(entry['ParentPrimaryImageItemId'], 'Primary',
                                          entry['ParentPrimaryImageTag'])
    if kodi_type == 'song' and entry.get('AlbumId') and entry.get('AlbumPrimaryImageTag'):
        art['album.thumb'] = image_path(entry['AlbumId'], 'Primary', entry['AlbumPrimaryImageTag'])
    return art


def _artist_item(entry):
    """A music artist as the person it is to Kodi (id marked "artist:"), with its art and what the
    music info dialog shows: biography, sort name, dates, genres, MusicBrainz id."""
    item = kodilibrary.Item(ARTIST_ID + entry['Id'], 'person')
    name = entry.get('Name', '')
    item.setTitle(name)
    if entry.get('SortName') and entry['SortName'] != name:
        item.setSortTitle(entry['SortName'])
    if entry.get('Overview'):
        item.setDescription(entry['Overview'])
    # Born or formed, died or disbanded
    if entry.get('PremiereDate'):
        item.setBegan(entry['PremiereDate'][:10])
    if entry.get('EndDate'):
        item.setEnded(entry['EndDate'][:10])
    if _external_ids(entry, 'artist'):
        item.setExternalIds(_external_ids(entry, 'artist'))
    _add_categories(item, entry, music=True)
    item.setArt(_art(entry, 'artist'))
    item.setCapabilities(PERSON_CAPABILITIES)
    return item


def server_id(item_id):
    """The server's id of an item Kodi names: music artists are marked "artist:"."""
    return item_id[len(ARTIST_ID):] if item_id.startswith(ARTIST_ID) else item_id


def _external_ids(entry, kodi_type):
    provider_ids = entry.get('ProviderIds') or {}
    ids = {}
    if kodi_type == 'song':
        track_id = next((provider_ids[k] for k in TRACK_IDS if provider_ids.get(k)), '')
        if track_id:
            ids['musicbrainz'] = track_id
    for name, value in provider_ids.items():
        if not value or name in TRACK_IDS:
            continue
        if name in EXTERNAL_IDS:
            # A movie's collection id isn't the movie's
            if name == 'TmdbCollection' and kodi_type != 'set':
                continue
            if name in ('MusicBrainzArtist', 'MusicBrainzAlbum') and \
                    {'MusicBrainzArtist': 'artist', 'MusicBrainzAlbum': 'album'}[name] != kodi_type:
                continue
            ids.setdefault(EXTERNAL_IDS[name], value)
        else:
            ids.setdefault(name.lower(), value)
    return ids


# The server's video ranges and ffmpeg's profiles of audio codecs, as Kodi names them
HDR_TYPES = {'HDR10': 'hdr10', 'HDR10Plus': 'hdr10plus', 'HLG': 'hlg'}
AUDIO_PROFILES = {
    'dts': {'DTS-HD MA': 'dtshd_ma', 'DTS-HD MA + DTS:X': 'dtshd_ma_x',
            'DTS-HD MA + DTS:X IMAX': 'dtshd_ma_x_imax', 'DTS-HD HRA': 'dtshd_hra',
            'DTS-ES': 'dts_es', 'DTS 96/24': 'dts_96_24', 'DTS Express': 'dts_express'},
    'aac': {'LC': 'aac_lc', 'HE-AAC': 'he_aac', 'HE-AACv2': 'he_aac_v2', 'SSR': 'aac_ssr',
            'LTP': 'aac_ltp'},
    'eac3': {'Dolby Digital Plus + Dolby Atmos': 'eac3_ddp_atmos'},
    'truehd': {'Dolby TrueHD + Dolby Atmos': 'truehd_atmos'},
}


def _hdr(stream):
    """The HDR type and detail of a video stream: a Dolby Vision profile, with the compatibility
    of its base layer for profile 8."""
    range_type = stream.get('VideoRangeType') or ''
    if range_type.startswith('DOVI') and range_type != 'DOVIInvalid':
        profile = stream.get('DvProfile')
        detail = str(profile) if profile else ''
        if profile == 8 and stream.get('DvBlSignalCompatibilityId') is not None:
            detail += f".{stream['DvBlSignalCompatibilityId']}"
        return 'dolbyvision', detail
    return HDR_TYPES.get(range_type, ''), ''


def _audio_codec(stream):
    codec = (stream.get('Codec') or '').lower()
    codec = 'dts' if codec == 'dca' else codec
    return AUDIO_PROFILES.get(codec, {}).get(stream.get('Profile') or '', codec)


# The server's 3D formats and Kodi's stereo modes, which don't tell half from full resolution
STEREO_MODES = {'HalfSideBySide': 'left_right', 'FullSideBySide': 'left_right',
                'HalfTopAndBottom': 'top_bottom', 'FullTopAndBottom': 'top_bottom',
                'MVC': 'block_lr'}


def _add_streams(item, entry):
    """The streams of an item or of one of its media sources, which has a 3D format of its own."""
    duration = int((entry.get('RunTimeTicks') or 0) / TICKS)
    stereo_mode = STEREO_MODES.get(entry.get('Video3DFormat') or '', '')
    for stream in entry.get('MediaStreams') or []:
        kind = stream.get('Type')
        if kind == 'Video':
            width, height = stream.get('Width') or 0, stream.get('Height') or 0
            aspect = width / height if height else 0.0
            item.addVideoStream(xbmc.VideoStreamDetail(
                width, height, aspect, duration, (stream.get('Codec') or '').lower(),
                stereo_mode, stream.get('Language') or '', *_hdr(stream)))
        elif kind == 'Audio':
            item.addAudioStream(xbmc.AudioStreamDetail(stream.get('Channels') or -1,
                                                      _audio_codec(stream),
                                                      stream.get('Language') or ''))
        elif kind == 'Subtitle':
            item.addSubtitleStream(xbmc.SubtitleStreamDetail(stream.get('Language') or ''))


def _source(entry):
    """Where an item is played from: the server streams the file as it is."""
    container = (entry.get('Container') or '').split(',')[0].lower()
    return kodilibrary.Source(entry['Id'], SOURCE_KINDS.get(entry.get('VideoType'), 'file'),
                              MIME_TYPES.get(container, ''))


def _began(entry):
    """When an item began: its premiere date, else its production year."""
    if entry.get('PremiereDate'):
        return entry['PremiereDate'][:10]
    return str(entry['ProductionYear']) if entry.get('ProductionYear') else ''


def _progress(item, user, runtime=0, resumes=True):
    """The play state the server keeps for the user. The server counts a play when playback starts,
    so its play count is a finish count only once it marks the item played."""
    position = (user.get('PlaybackPositionTicks') or 0) / TICKS if resumes else 0
    item.setProgress((user.get('PlayCount') or 1) if user.get('Played') else 0,
                     _date(user.get('LastPlayedDate')), position, runtime if position else 0)


def _video_item(entry, kodi_type, details):
    item = kodilibrary.Item(entry['Id'], kodi_type)
    name = entry.get('Name', '')
    item.setTitle(name)
    if entry.get('SortName') and entry['SortName'] != name:
        item.setSortTitle(entry['SortName'])
    if entry.get('OriginalTitle'):
        item.setOriginalTitle(entry['OriginalTitle'])
    if entry.get('Overview'):
        item.setDescription(entry['Overview'])
    if entry.get('OfficialRating'):
        # The server's rating system isn't named; the value alone
        item.addContentRating(entry['OfficialRating'])
    if kodi_type == 'movie':
        if entry.get('Taglines'):
            item.getMovie().setTagline(entry['Taglines'][0])
    elif kodi_type == 'tvshow':
        if entry.get('Taglines'):
            item.getTvShow().setTagline(entry['Taglines'][0])
        if entry.get('Status'):
            item.getTvShow().setStatus(entry['Status'])
    _add_categories(item, entry)
    if 'tags' in details:
        item.setTags(entry.get('Tags') or [])
    if _began(entry):
        item.setBegan(_began(entry))
    if entry.get('CommunityRating'):
        item.setRating('default', float(entry['CommunityRating']), 0, True)
    if 'ratings' in details and entry.get('CriticRating'):
        item.setRating('critics', float(entry['CriticRating']) / 10, 0,
                       not entry.get('CommunityRating'))
    runtime = int((entry.get('RunTimeTicks') or 0) / TICKS)
    if runtime:
        item.setDuration(runtime)
    if _date(entry.get('DateCreated')):
        item.setAdded(_date(entry['DateCreated']))

    if kodi_type == 'season':
        item.addHolder('tvshow', entry.get('SeriesId', ''), entry.get('SeriesName', ''),
                       entry.get('IndexNumber', 0))
    elif kodi_type == 'episode':
        numbers = (entry.get('IndexNumber', 0), entry.get('ParentIndexNumber', 0))
        # The numbers go with the direct holder, the season; the show's if the server names none
        if entry.get('SeasonId'):
            item.addHolder('season', entry['SeasonId'], entry.get('SeasonName', ''), *numbers)
            numbers = ()
        item.addHolder('tvshow', entry.get('SeriesId', ''), entry.get('SeriesName', ''), *numbers)
    if kodi_type == 'musicvideo':
        for artist in entry.get('ArtistItems') or \
                [{'Id': '', 'Name': a} for a in entry.get('Artists') or []]:
            item.addPerson(kodilibrary.PersonLink(ARTIST_ID + artist['Id'] if artist['Id'] else '',
                                                  artist.get('Name', ''), 'artist'))
        if entry.get('Album'):
            item.getMusicVideo().setAlbum(entry['Album'])

    people = entry.get('People') or []
    for role in ('director', 'writer'):
        for person in (p for p in people if p.get('Type') == ROLES[role]):
            item.addPerson(kodilibrary.PersonLink(person['Id'], person['Name'], role))
    if 'people' in details:
        for order, person in enumerate(p for p in people if p.get('Type') == 'Actor'):
            actor = kodilibrary.PersonLink(person['Id'], person['Name'], 'actor')
            actor.setCharacter(person.get('Role') or '')
            actor.setOrder(order)
            if person.get('PrimaryImageTag'):
                actor.setThumb(image_path(person['Id'], 'Primary', person['PrimaryImageTag']))
            item.addPerson(actor)

    if 'streamdetails' in details:
        _add_streams(item, entry)

    user = entry.get('UserData') or {}
    if kodi_type in ('tvshow', 'season', 'set'):
        total = entry.get('RecursiveItemCount') or 0
        unwatched = user.get('UnplayedItemCount', total) or 0
        item.setHasLinks('item', total, max(total - unwatched, 0))
        if kodi_type == 'tvshow':
            item.setHasLinks('child', entry.get('ChildCount') or 0)
        user = {k: v for k, v in user.items() if k != 'PlayCount'}
    _progress(item, user, runtime, kodi_type in PLAYABLE)
    if user.get('Rating'):
        item.setUserRating(int(round(user['Rating'])))
    return item


def _music_item(entry, kodi_type, details):
    item = kodilibrary.Item(entry['Id'], kodi_type)
    name = entry.get('Name', '')
    item.setTitle(name)
    if entry.get('Overview') and kodi_type in ('artist', 'album'):
        item.setDescription(entry['Overview'])
    if kodi_type != 'artist':
        album_artists = entry.get('AlbumArtists') or \
            ([{'Name': entry['AlbumArtist']}] if entry.get('AlbumArtist') else [])
        artists = entry.get('ArtistItems') or \
            [{'Name': a} for a in entry.get('Artists') or []] or album_artists
        for role, credited in (('artist', artists), ('albumartist', album_artists)):
            for artist in credited:
                item.addPerson(kodilibrary.PersonLink(
                    ARTIST_ID + artist['Id'] if artist.get('Id') else '', artist.get('Name', ''),
                    role))
        if kodi_type == 'song':
            item.addHolder('album', entry.get('AlbumId', ''), entry.get('Album', ''),
                           entry.get('IndexNumber') or -1, entry.get('ParentIndexNumber') or -1)
    _add_categories(item, entry, music=True)
    if _began(entry):
        item.setBegan(_began(entry))
    if _date(entry.get('DateCreated')):
        item.setAdded(_date(entry['DateCreated']))
    runtime = int((entry.get('RunTimeTicks') or 0) / TICKS)
    if runtime:
        item.setDuration(runtime)
    user = entry.get('UserData') or {}
    _progress(item, user, resumes=False)
    if user.get('Rating'):
        item.setUserRating(int(round(user['Rating'])))
    return item


def to_item(entry, kodi_type=None, details=(), variant_of=None):
    """The item of a Jellyfin item; None for a type Kodi doesn't know. An alternate version names
    its movie (variant_of) instead of having variants: asked for on its own, the server lists the
    movie's sources with it."""
    kodi_type = kodi_type or KODI_TYPES.get(entry.get('Type'))
    if not kodi_type:
        return None
    if kodi_type in MUSIC_TYPES:
        item = _music_item(entry, kodi_type, details)
    else:
        item = _video_item(entry, kodi_type, details)
    art = _art(entry, kodi_type)
    if art:
        item.setArt(art)
    ids = _external_ids(entry, kodi_type)
    if ids:
        item.setExternalIds(ids)
    if (entry.get('LocalTrailerCount') or 0) + (entry.get('SpecialFeatureCount') or 0):
        item.setHasLinks('extra')
    if kodi_type in PLAYABLE:
        item.setSource(_source(entry))
        if variant_of:
            item.setVariantOf(variant_of)
            # Streams tell versions apart; asked for on its own, the server gives them anyway
            if 'streamdetails' not in details:
                _add_streams(item, entry)
        elif (entry.get('MediaSourceCount') or 0) > 1:
            item.setHasLinks('variant')
            sources = entry.get('MediaSources') or []
            if 'variants' in details and sources:
                # The item's own media source is its default version, else the first
                default = next((s['Id'] for s in sources if s.get('Id') == entry['Id']),
                               sources[0].get('Id'))
                for source in sources:
                    item.addVariant(_variant_item(entry, source, kodi_type, details,
                                                  source.get('Id') == default))
    return item


def _variant_item(entry, source, kodi_type, details, default):
    """A version of an item: one of its media sources, an item of its own on the server (an
    alternate version), with what differs from the item. Kodi takes the rest from the item."""
    variant = kodilibrary.Item(source['Id'], kodi_type)
    # The server names a version by rules of its own; its name only for a file name without labels
    labels = labels_of(source.get('Path') or '', entry.get('Name', ''))
    if not labels and source.get('Name'):
        labels = {'edition': source['Name']}
    if labels:
        variant.setLabels(labels)
    variant.setDefaultVariant(default)
    # An alternate version can have a poster and fanart of its own. Media sources don't say whether
    # it has, so the addresses are guessed rather than asked for with an extra request per version.
    if source.get('Id') and source['Id'] != entry['Id']:
        variant.setArt({PRIMARY_ART.get(kodi_type, 'thumb'): f"Items/{source['Id']}/Images/Primary",
                        'fanart': f"Items/{source['Id']}/Images/Backdrop/0"})
    runtime = int((source.get('RunTimeTicks') or 0) / TICKS)
    if runtime:
        variant.setDuration(runtime)
    # Streams tell versions apart, and their media source carries them anyway
    _add_streams(variant, source)
    if default:
        # The server gives the play state of the item, which plays its default version
        _progress(variant, entry.get('UserData') or {},
                  runtime or int((entry.get('RunTimeTicks') or 0) / TICKS))
    variant.setSource(_source(source))
    return variant


def _extra_item(entry):
    """An extra: one of the server's local trailers or special features, whatever its media,
    which the MIME type of its source tells."""
    item = kodilibrary.Item(entry['Id'], 'extra')
    item.setTitle(entry.get('Name', ''))
    if entry.get('Overview'):
        item.setDescription(entry['Overview'])
    runtime = int((entry.get('RunTimeTicks') or 0) / TICKS)
    if runtime:
        item.setDuration(runtime)
    _progress(item, entry.get('UserData') or {}, resumes=False)
    art = _art(entry, 'extra')
    if art:
        item.setArt(art)
    item.setSource(_source(entry))
    return item


def _related_type(entry):
    """Kodi's related type of an extra: a trailer, or any other kind the server keeps (behind the
    scenes, deleted scene, interview, ...) as the generic extra."""
    return 'trailer' if entry.get('ExtraType') == 'Trailer' or entry.get('Type') == 'Trailer' \
        else 'extra'


def _value_item(value_id, label, entry=None, kind=''):
    """A genre, studio, tag, year or person; Kodi lists by it. A person is of the kind "person"."""
    item = kodilibrary.Item(value_id, kind)
    item.setTitle(label)
    item.setCapabilities(PERSON_CAPABILITIES if kind == 'person' else [])
    if entry and (entry.get('ImageTags') or {}).get('Primary'):
        item.setArt({'thumb': image_path(entry['Id'], 'Primary', entry['ImageTags']['Primary'])})
    return item


def fields_for(details):
    return ','.join(FIELDS + [DETAIL_FIELDS[d] for d in details if d in DETAIL_FIELDS])


class Lister:
    """Lists a request's items from the server. Remembers the type of every item it gave, so a
    removed item can be named to Kodi by its type."""

    def __init__(self, client, hide_stubs=False, libraries=None):
        self.client = client
        self.hide_stubs = hide_stubs
        # The one library a content type is shown of, by content type; any not named shows all
        self.libraries = libraries or {}
        self.types = {}
        # The movie of each alternate version seen, by the version's id
        self.versions = {}

    def _library(self, kind, of=''):
        """The parentId narrowing a listing to the library chosen for its content type."""
        # Box sets are kept in the server's collections folder and people in none, so neither is
        # below the chosen library, which would leave them out
        if kind in ('set', 'person'):
            return {}
        library = self.libraries.get(content_of(kind, of))
        return {'parentId': library} if library else {}

    def _remember(self, entries):
        for entry in entries:
            kodi_type = KODI_TYPES.get(entry.get('Type'))
            if kodi_type:
                self.types[entry['Id']] = kodi_type
            # The alternate versions of a movie, which are items of their own on the server. An
            # alternate version asked for on its own lists the movie's sources too, which don't make
            # the movie its alternate
            if entry['Id'] in self.versions or entry.get('PrimaryVersionId'):
                continue
            for source in entry.get('MediaSources') or []:
                if source.get('Id') and source['Id'] != entry['Id']:
                    self.versions[source['Id']] = entry['Id']

    def answer(self, request):
        """Adds the request's items to it, or refuses it. Returns a short description for the
        log."""
        started, self.client.waited = time.monotonic(), 0.0
        try:
            items = self._list(request)
        except Unsupported as e:
            request.refuse()
            return f'refused: {e}'
        for item in items:
            if isinstance(item, kodilibrary.Category):
                request.addCategory(item)
            elif isinstance(item, Credited):
                request.addCredited(item.item, item.role, item.label, item.position)
            elif isinstance(item, tuple):
                request.addRelated(*item)
            else:
                request.addItem(item)
        return (f'{len(items)} items in {time.monotonic() - started:.1f} s, '
                f'{self.client.waited:.1f} s of it waiting for the server')

    def _list(self, request):
        kind, of, parent = request.getKind(), request.getMediaType(), request.getParent()
        query = Query(request.getQuery())
        method, descending = request.getSort().getField(), request.getSort().isDescending()
        if not method or method == 'none':
            method, descending = query.order, query.descending
        if query.played_after is not None and (method != 'lastplayed' or not descending):
            raise Unsupported('last played set without sorting by it')
        page = page_of(request.getStart(), request.getEnd(), query.limit)
        details = request.getDetails()
        relation = request.getRelation()
        if relation == 'extra':
            return self._extras(parent, request.getRelatedType())
        if relation:
            # The server keeps no links between items
            raise Unsupported(f'{relation} items')

        ids = request.getIds()
        if ids:
            if parent or query.params or query.played_after is not None:
                raise Unsupported('ids with other conditions')
            return self.items_of(kind, ids, details)
        if page is None:
            return []

        if kind == 'person' and parent and parent.getType() in JELLYFIN_TYPES:
            return self._credited(parent, request.getRole(), query, page)
        if of in ('artist', 'album', 'song') and kind in ('person', 'role'):
            return self._music_people(kind, request.getRole(), parent, query, method, descending,
                                      page)
        if kind == 'category':
            kind = request.getCategoryType()
            if kind not in CATEGORY_PARAMS:
                raise Unsupported(f'category type {kind}')
        if kind in ('genre', 'studio', 'tag', 'year', 'person'):
            return self._values(request, kind, of, request.getRole(), parent, query, method,
                                descending, page)
        if kind == 'role' and of in ('movie', 'tvshow', 'episode', 'musicvideo'):
            if parent or query.params or query.played_after is not None:
                raise Unsupported('roles of a node or query')
            # The person types the server keeps, as Kodi's roles
            return [_value_item(role, role) for role in sorted(ROLES)]
        if kind not in JELLYFIN_TYPES:
            raise Unsupported(f'kind {kind}')

        params = dict(query.params)
        params.update(sort_of(method, descending, kind))
        params.update(page)
        params['includeItemTypes'] = JELLYFIN_TYPES[kind]
        params['recursive'] = True
        params['fields'] = fields_for(details) + (',ChildCount' if kind == 'set' else '')
        params['enableUserData'] = True
        params['imageTypeLimit'] = 1
        # Grouping movies into sets is Kodi's, by its own setting
        params['collapseBoxSetItems'] = False
        if self.hide_stubs and kind in STUB_TYPES:
            params['isPlaceHolder'] = False
        # A parent of the listing, narrowed to below, takes the place of the library
        params.update(self._library(kind))
        if parent:
            self._narrow(params, parent, kind, request.isRecursive())
            # A person's items come with the person's link to each of them
            if parent.getType() == 'person' and not parent.getId().startswith(ARTIST_ID):
                params['fields'] += ',People'

        if query.roles is not None and kind != 'artist':
            raise Unsupported(f'roles of {kind}s')
        if kind == 'artist':
            entries = self._artists(params, query.roles)
        else:
            entries, total = self.client.items(**params)
            # Filtered below, the listing has fewer items than the server counted
            if kind != 'set' and query.played_after is None:
                request.setTotal(total)
        if kind == 'set':
            # Kodi's library has no empty sets: a set goes with its last movie
            entries = [e for e in entries if e.get('ChildCount')]
        if query.played_after is not None:
            after = query.played_after
            entries = [e for e in entries
                       if _date((e.get('UserData') or {}).get('LastPlayedDate')) > after]
        self._remember(entries)
        if parent and parent.getType() == 'person':
            return self._credits_of(parent, entries, details)
        return [i for i in (to_item(e, details=details) for e in entries) if i]

    def _music_people(self, kind, role, parent, query, method, descending, page):
        """The people of music: its artists, as persons (ids marked "artist:"), in a role or in
        any; the roles of music are those the server keeps for artists."""
        if parent:
            raise Unsupported(f'{kind}s of music of a node')
        if kind == 'role':
            if query.params or query.played_after is not None:
                raise Unsupported('roles of a query')
            return [_value_item(r, r) for r in ('albumartist', 'artist')]
        params = dict(query.params)
        params.update(sort_of(method, descending, 'artist'))
        params.update(page)
        params.update(enableUserData=False, enableImageTypes=ARTIST_IMAGES, imageTypeLimit=1,
                      fields=ARTIST_FIELDS)
        params.update(self._library('artist'))
        entries = self._artists(params, {role} if role else query.roles)
        self._remember(entries)
        return [_artist_item(e) for e in entries]

    def _credited(self, parent, role, query, page):
        """The people credited on an item, in a role or in any: of an album or a song its album
        artists and artists (ids marked "artist:"), of a video its people of the server's person
        types."""
        if query.params or query.played_after is not None:
            raise Unsupported('people of an item and a query')
        if parent.getType() in ('album', 'song'):
            if role not in ('', 'albumartist', 'artist'):
                raise Unsupported(f'people of music as {role}')
            entry = self.client.item(parent.getId(), enableUserData=False) or {}
            fields = {'albumartist': [('albumartist', 'AlbumArtists')],
                      'artist': [('artist', 'ArtistItems')]}.get(
                role, [('albumartist', 'AlbumArtists'), ('artist', 'ArtistItems')])
            items = [Credited(_value_item(ARTIST_ID + a['Id'], a.get('Name', ''), None, 'person'),
                              credit, '', order)
                     for credit, field in fields
                     for order, a in enumerate(entry.get(field) or [])]
        else:
            if role and role not in ROLES:
                raise Unsupported(f'people of an item as {role}')
            entry = self.client.item(parent.getId(), fields='People', enableUserData=False) or {}
            # Once per role someone is credited in, in the order of the role
            items = []
            orders = {}
            for person in entry.get('People') or []:
                credit = ROLE_OF_TYPE.get(person.get('Type'))
                if not credit or (role and credit != role):
                    continue
                order = orders.get(credit, 0)
                orders[credit] = order + 1
                art = ({'Id': person['Id'], 'ImageTags': {'Primary': person['PrimaryImageTag']}}
                       if person.get('PrimaryImageTag') else None)
                items.append(Credited(_value_item(person['Id'], person.get('Name', ''), art,
                                                  'person'),
                                      credit, person.get('Role') or '' if credit == 'actor' else '',
                                      order))
        end = page['startIndex'] + page['limit'] if 'limit' in page else None
        return items[page['startIndex']:end]

    def _credits_of(self, person, entries, details):
        """A person's items, each once per role the person has on it, with the character an actor
        plays and the order of the role; an artist's albums and songs in the role asked for."""
        role, person_id = person.getRole(), person.getId()
        credited = []
        for entry in entries:
            if person_id.startswith(ARTIST_ID):
                item = to_item(entry, details=details)
                if item:
                    credited.append(Credited(item, role or 'artist', '', -1))
                continue
            orders = {}
            for linked in entry.get('People') or []:
                credit = ROLE_OF_TYPE.get(linked.get('Type'))
                if not credit:
                    continue
                order = orders.get(credit, 0)
                orders[credit] = order + 1
                item = (to_item(entry, details=details)
                        if linked.get('Id') == person_id and (not role or credit == role) else None)
                if item:
                    credited.append(Credited(item, credit,
                                             linked.get('Role') or '' if credit == 'actor' else '',
                                             order))
        return credited

    def _artists(self, params, roles):
        """The music artists in roles: album artists alone, or the artists of songs and albums for
        "artist" or any role. Other roles are people of songs on the server. Roles compare
        case-insensitively."""
        if 'isPlayed' in params:
            raise Unsupported('artists by play count')
        roles = {r.lower() for r in roles} if roles is not None else None
        if roles is not None and (not roles or not roles <= {'artist', 'albumartist'}):
            raise Unsupported(f'artists as {sorted(roles)}')
        endpoint = 'Artists/AlbumArtists' if roles == {'albumartist'} else 'Artists'
        params = {k: v for k, v in params.items() if k not in ('includeItemTypes', 'recursive')}
        result = self.client.get(endpoint, userId=self.client.user_id, **params) or {}
        return result.get('Items', [])

    def _narrow(self, params, parent, kind, recursive):
        """Narrows a listing to the children of a node, or when recursive to the items of a kind
        anywhere within it, or to the items of a value."""
        parent_type, parent_id = parent.getType(), parent.getId()
        if parent_type in CHILDREN:
            if CHILDREN[parent_type] != kind and not (recursive and _within(parent_type, kind)):
                raise Unsupported(f'{kind} of a {parent_type}')
            if parent_type == 'artist' and kind == 'song':
                # The songs the artist is credited on, and those of the artist's albums
                params['artistIds'] = parent_id
            elif parent_type == 'artist':
                params['albumArtistIds'] = parent_id
            elif parent_type == 'album':
                # An album gathers its songs by their tags; they needn't be below it as files
                params['albumIds'] = parent_id
            else:
                params['parentId'] = parent_id
        elif parent_type == 'person' and parent_id.startswith(ARTIST_ID):
            # An artist's items: as album artist, or in any role it is credited in
            param = 'albumArtistIds' if parent.getRole() == 'albumartist' else 'artistIds'
            if param in params:
                raise Unsupported('artist and a rule on it')
            params[param] = parent_id[len(ARTIST_ID):]
        elif parent_type == 'category':
            category_type = parent.getCategoryType()
            if category_type not in CATEGORY_PARAMS:
                raise Unsupported(f'items of a {category_type}')
            # A value merged from several backends comes by its text: the server keeps no external
            # ids of genres and studios
            param = CATEGORY_PARAMS[category_type] if parent_id else VALUE_PARAMS[category_type]
            if param in params:
                raise Unsupported(f'{category_type} and a rule on it')
            params[param] = parent_id or parent.getValue()
        elif parent_type in VALUE_PARAMS:
            param = VALUE_PARAMS[parent_type]
            if param in params:
                raise Unsupported(f'{parent_type} and a rule on it')
            params[param] = parent_id
            # A person's items in a role
            role = parent.getRole() if parent_type == 'person' else ''
            if role:
                if role not in ROLES:
                    raise Unsupported(f'items of a person as {role}')
                params['personTypes'] = ROLES[role]
        else:
            raise Unsupported(f'parent {parent_type}')

    def _person(self, person_id):
        """A person, or a music video artist, by id: both are items of the server."""
        artist = person_id.startswith(ARTIST_ID)
        server_id = person_id[len(ARTIST_ID):] if artist else person_id
        entry = self.client.item(server_id, enableUserData=False,
                                 enableImageTypes=ARTIST_IMAGES if artist else 'Primary',
                                 imageTypeLimit=1)
        if not entry:
            return None
        return _artist_item(entry) if artist else _value_item(person_id, entry.get('Name', ''),
                                                              entry, 'person')

    def _values(self, request, kind, of, role, parent, query, method, descending, page):
        if parent or query.params or query.played_after is not None:
            raise Unsupported(f'{kind}s of a node or query')
        if method not in ('', 'none', 'label', 'title', 'sorttitle', 'random'):
            raise Unsupported(f'sort {method} of {kind}s')
        item_type = JELLYFIN_TYPES.get(of)
        if not item_type:
            raise Unsupported(f'{kind}s of {of}')
        params = {'userId': self.client.user_id, 'includeItemTypes': item_type,
                  'recursive': True, 'sortBy': 'Random' if method == 'random' else 'SortName',
                  'sortOrder': 'Descending' if descending else 'Ascending'}
        library = self._library(kind, of)
        params.update(library)
        if kind == 'tag':
            # Tags have no listing of their own; the filters of the items name them
            result = self.client.get('Items/Filters', userId=self.client.user_id,
                                     includeItemTypes=item_type, **library) or {}
            tags = sorted(result.get('Tags') or [], key=str.lower, reverse=descending)
            end = page['startIndex'] + page['limit'] if 'limit' in page else None
            return [_value_item(t, t) for t in tags[page['startIndex']:end]]
        # Studios and people come in name order only
        if kind in ('studio', 'person') and (method == 'random' or descending):
            raise Unsupported(f'{kind}s in another order')
        params.update(page)
        if kind == 'person' and role == 'artist':
            if of != 'musicvideo':
                raise Unsupported(f'artists of {of}')
            params = {k: v for k, v in params.items() if k != 'recursive'}
            params.update(enableUserData=False, enableImageTypes=ARTIST_IMAGES, imageTypeLimit=1,
                          fields=ARTIST_FIELDS)
            result = self.client.get('Artists', **params) or {}
            return [_artist_item(a) for a in result.get('Items', [])]
        # The server counts a value's items of each type, in any role: exact only without one
        count = COUNT_FIELDS.get(of) if 'total' in request.getDetails() and not role else None
        if kind == 'person':
            params = {k: v for k, v in params.items()
                      if k not in ('includeItemTypes', 'recursive', 'sortBy', 'sortOrder')}
            if role:
                if role not in ROLES:
                    raise Unsupported(f'people as {role}')
                params['personTypes'] = ROLES[role]
            # Only the name and the primary image are used: no user data, other fields or other
            # images, which the server works out per person
            params.update(enableUserData=False, enableImageTypes='Primary', imageTypeLimit=1)
            if count:
                params['fields'] = 'ItemCounts'
            result = self.client.get('Persons', **params) or {}
            items = [(_value_item(p['Id'], p.get('Name', ''), p, 'person'), p)
                     for p in result.get('Items', [])]
        else:
            endpoint = {'genre': 'Genres', 'studio': 'Studios', 'year': 'Years'}[kind]
            if count:
                params['fields'] = 'ItemCounts'
            if kind in CATEGORY_PARAMS:
                params.update(enableImageTypes='Primary', imageTypeLimit=1)
            result = self.client.get(endpoint, **params) or {}
            if kind in CATEGORY_PARAMS:
                items = [(_category(kind, v.get('Name', ''), v.get('Id', ''), v.get('ImageTags')), v)
                         for v in result.get('Items', [])]
            else:
                items = [(_value_item(v.get('Name', ''), v.get('Name', '')), v)
                         for v in result.get('Items', [])]
        if 'TotalRecordCount' in result:
            request.setTotal(result['TotalRecordCount'])
        for item, entry in items:
            if count and entry.get(count) is not None:
                item.setTotal(entry[count])
        return [item for item, _ in items]

    def _extras(self, parent, related_type):
        """An item's local trailers, then its special features, in the server's order, each as
        (item, related type, position)."""
        if not parent:
            raise Unsupported('extras of nothing')
        entries = []
        for path in ('LocalTrailers', 'SpecialFeatures'):
            for entry in self.client.get(f'Items/{parent.getId()}/{path}',
                                         userId=self.client.user_id) or []:
                # Theme songs and videos play behind the item; they aren't extras to choose
                if entry.get('ExtraType') not in THEME_TYPES and \
                        all(e['Id'] != entry['Id'] for e in entries):
                    entries.append(entry)
        items = []
        for position, entry in enumerate(entries):
            kind = _related_type(entry)
            if related_type and kind != related_type:
                continue
            items.append((_extra_item(entry), kind, position))
        return items

    def items_of(self, kind, ids, details=()):
        """The items of a type with these ids, those the server has, in one request."""
        if kind not in JELLYFIN_TYPES:
            raise Unsupported(f'ids of {kind}')
        params = {'fields': fields_for(details), 'enableUserData': True, 'imageTypeLimit': 1}
        stubs = {'isPlaceHolder': False} if self.hide_stubs and kind in STUB_TYPES else {}
        library = self._library(kind)
        entries, _ = self.client.items(ids=','.join(ids), **params, **stubs, **library)
        # The server's listing leaves out the alternate versions of a movie, which are items of
        # their own; asked for alone, it gives them
        listed = {e.get('Id') for e in entries}
        for item_id in (i for i in ids if i not in listed):
            try:
                entry = self.client.item(item_id, **params)
            except ApiError:
                entry = None
            # An alternate version of a movie already listed is in the library with it; the
            # server may not count the library among its ancestors
            if entry and not (stubs and entry.get('IsPlaceHolder')) and \
                    (not library or item_id in self.versions or
                     self._in_library(item_id, library['parentId'])):
                entries.append(entry)
        self._remember(entries)
        items = []
        for entry in entries:
            if KODI_TYPES.get(entry.get('Type')) != kind:
                continue
            # An alternate version names its movie, whose other versions Kodi then offers
            movie = entry.get('PrimaryVersionId') or self.versions.get(entry['Id'])
            item = to_item(entry, kind, details, movie if movie != entry['Id'] else None)
            if item:
                items.append(item)
        return items

    def _in_library(self, item_id, library):
        """Whether an item is in a library, which is one of its ancestors."""
        try:
            ancestors = self.client.get(f'Items/{item_id}/Ancestors', userId=self.client.user_id)
        except ApiError:
            return False
        return any(a.get('Id') == library for a in ancestors or [])

    def item_of(self, kind, item_id, details=()):
        """The item of a type with an id; None if the server doesn't have it."""
        if kind == 'person':
            return self._person(item_id)
        if kind == 'extra':
            entry = self.client.item(item_id, fields=fields_for(details), enableUserData=True)
            return _extra_item(entry) if entry else None
        if kind not in JELLYFIN_TYPES:
            return None
        try:
            items = self.items_of(kind, [item_id], details)
        except ApiError:
            return None
        item = items[0] if items else None
        if item and kind == 'movie':
            self._add_sets(item, item_id)
        return item

    def _add_sets(self, item, movie_id):
        """Names the box sets a movie is in as its holders. The server tells them per movie only, so
        only for a movie asked for on its own, such as for its info."""
        try:
            entries = (self.client.get(f'Items/{movie_id}/Collections',
                                       userId=self.client.user_id) or {}).get('Items', [])
        except ApiError as e:
            xbmc.log(f'[library.backend.jellyfin] box sets of movie/{movie_id}: {e}',
                     xbmc.LOGDEBUG)
            return
        sets = [e for e in entries if e.get('Type') == 'BoxSet' and e.get('Id')]
        xbmc.log(f'[library.backend.jellyfin] box sets of movie/{movie_id}: '
                 f'{[e.get("Name") for e in sets]} of {len(entries)} collections', xbmc.LOGDEBUG)
        for entry in sets:
            item.addHolder('set', entry['Id'], entry.get('Name', ''))
