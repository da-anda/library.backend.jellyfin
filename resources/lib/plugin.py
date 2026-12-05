"""Entry point Kodi runs for the library backend protocol.

Kodi calls plugin://library.backend.jellyfin/?action=<action>&... and reads the answer from
xbmcplugin.addDirectoryItems(). Every item names its Jellyfin id in the "id" property.

Actions:
  identify  one item whose "id" property is this instance's id: server id and user
  list      kind, role, of, parent, parentkind, parentrole, query, sortby, sortorder, start, end
  update    type, id and what changed: playcount, lastplayed, resume, total, userrating, art.<type>,
            title, sorttitle
  art       type, id, arttype: an item per image to choose from, its path the image
  refresh   type, id: refresh the item's metadata on the server
  delete    type, id: delete the item on the server
"""
import os
import re
import sys
import urllib.parse

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo('id')

_lib_path = os.path.dirname(os.path.abspath(__file__))
if _lib_path not in sys.path:
    sys.path.insert(0, _lib_path)


def log(msg, level=xbmc.LOGDEBUG):
    xbmc.log(f'[{ADDON_ID}] {msg}', level)


# Kodi media type -> the add-on's content type
CONTENT_OF = {
    'movie': 'movies',
    'tvshow': 'tvshows',
    'season': 'seasons',
    'episode': 'episodes',
    'musicvideo': 'musicvideos',
    'song': 'songs',
    'album': 'albums',
    'artist': 'artists',
}

# Kind of a collection node (and the role of a person) -> the add-on's group
GROUP_OF = {
    ('genre', ''): 'genres',
    ('studio', ''): 'studios',
    ('tag', ''): 'tags',
    ('set', ''): 'sets',
    ('country', ''): 'countries',
    ('year', ''): 'years',
    ('person', 'actor'): 'actors',
    ('person', 'director'): 'directors',
    ('person', 'artist'): 'artists',
    ('album', ''): 'albums',
}


def group_of(kind, role):
    return GROUP_OF.get((kind, role if kind == 'person' else ''))


def parse_query(argv):
    return dict(urllib.parse.parse_qsl(argv.lstrip('?'), keep_blank_values=True))


def backend_params(params):
    """The add-on's query parameters from Kodi's request."""
    out = {}
    if params.get('query'):
        out['filter'] = params['query']
    if params.get('sortby'):
        out['sortBy'] = params['sortby']
        out['sortOrder'] = params.get('sortorder', 'ascending')
    if params.get('end'):
        start = int(params.get('start') or 0)
        out['offset'] = str(start)
        out['limit'] = str(int(params['end']) - start)
    return out


def instance_id(backend):
    """Server id and user, as Kodi allows them in an instance id."""
    client = backend._require_client()
    if not client:
        return None
    info = client.get_public_info() or {}
    server = info.get('Id') or ''
    if not server:
        return None
    raw = f'{server}.{client.user_id or ""}'.lower()
    return re.sub(r'[^a-z0-9._-]', '', raw)[:64] or None


def add_media(handle, items, content_type, backend):
    folder = backend.is_folder(content_type)
    tuples = []
    for item in items:
        li = backend.to_listitem(item, content_type)
        li.setProperty('id', item.get('Id', ''))
        url = backend.item_path(item, content_type) if not folder else \
            f'plugin://{ADDON_ID}/?action=list&id={item.get("Id", "")}'
        if not folder:
            li.setProperty('IsPlayable', 'true')
        tuples.append((url, li, folder))
    xbmcplugin.addDirectoryItems(handle, tuples, len(tuples))
    if content_type in CONTENT_OF.values():
        xbmcplugin.setContent(handle, content_type)


def add_collections(handle, items, group, backend):
    tuples = []
    for item in items:
        name = item.get('Name', '')
        value = item.get('Id', '') or name
        li = xbmcgui.ListItem(name)
        li.setProperty('id', str(value))
        art = backend.collection_art(item, group)
        if art:
            li.setArt(art)
        tuples.append((f'plugin://{ADDON_ID}/?action=list&id={value}', li, True))
    xbmcplugin.addDirectoryItems(handle, tuples, len(tuples))


def list_items(handle, params, backend):
    kind = params.get('kind', '')
    role = params.get('role', '')
    of = params.get('of', '')
    parent = params.get('parent', '')
    parent_kind = params.get('parentkind', '')
    parent_role = params.get('parentrole', '')
    query = backend_params(params)

    group = group_of(kind, role)
    if group and kind != of:
        add_collections(handle, backend.get_collection_list(CONTENT_OF.get(of, ''), group), group,
                        backend)
        return True

    content_type = CONTENT_OF.get(kind)
    if not content_type:
        log(f'Cannot list {kind}', xbmc.LOGWARNING)
        return False

    if not parent:
        add_media(handle, backend.get_media(content_type, query), content_type, backend)
        return True

    if parent_kind in ('tvshow', 'season', 'album', 'artist'):
        if parent_kind == 'artist':
            query['filter'] = ''
            items = backend.get_collection_items(content_type, 'artists', parent, query)
        else:
            query['parentId'] = parent
            items = backend.get_media(content_type, query)
        add_media(handle, items, content_type, backend)
        return True

    parent_group = group_of(parent_kind, parent_role)
    if not parent_group:
        log(f'Cannot list {kind} of a {parent_kind}', xbmc.LOGWARNING)
        return False
    add_media(handle, backend.get_collection_items(content_type, parent_group, parent, query),
              content_type, backend)
    return True


# Kodi art type -> Jellyfin image type
IMAGE_TYPE_OF = {'poster': 'Primary', 'thumb': 'Primary', 'fanart': 'Backdrop',
                 'landscape': 'Backdrop', 'banner': 'Banner', 'clearlogo': 'Logo'}


def art_candidates(handle, params, backend):
    client = backend._require_client()
    image_type = IMAGE_TYPE_OF.get(params.get('arttype', ''))
    if not client or not image_type:
        return False
    urls = client.get_remote_images(params.get('id', ''), image_type)
    xbmcplugin.addDirectoryItems(handle, [(u, xbmcgui.ListItem(u), False) for u in urls], len(urls))
    return True


def update_item(params, backend):
    client = backend._require_client()
    if not client:
        return False
    item_id = params.get('id', '')
    ok = True
    if 'playcount' in params:
        ok = client.set_played(item_id, int(params['playcount']) > 0) and ok
    if 'resume' in params:
        ticks = int(max(float(params['resume']), 0) * 10000000)
        ok = client.set_user_data(item_id, {'PlaybackPositionTicks': ticks}) and ok
    for key, url in params.items():
        image_type = IMAGE_TYPE_OF.get(key[4:]) if key.startswith('art.') else None
        if image_type:
            ok = client.download_remote_image(item_id, image_type, url) and ok
    fields = {}
    if 'title' in params:
        fields['Name'] = params['title']
    if 'sorttitle' in params:
        fields['ForcedSortName'] = params['sorttitle']
    if fields:
        ok = client.update_item_fields(item_id, fields) and ok
    if 'userrating' in params:
        ok = client.set_user_data(item_id, {'Rating': float(params['userrating'])}) and ok
    return ok


def main():
    handle = int(sys.argv[1]) if len(sys.argv) > 1 else -1
    params = parse_query(sys.argv[2] if len(sys.argv) > 2 else '')
    action = params.get('action', '')

    try:
        from backend import JellyfinLibraryBackend

        backend = JellyfinLibraryBackend()
        if not backend.initialize():
            log('Failed to initialize Jellyfin backend - check server settings', xbmc.LOGERROR)
            xbmcplugin.endOfDirectory(handle, False)
            return

        if action == 'identify':
            declared = instance_id(backend)
            if declared:
                li = xbmcgui.ListItem(backend.get_name())
                li.setProperty('id', declared)
                xbmcplugin.addDirectoryItems(handle, [('', li, False)], 1)
            succeeded = declared is not None
        elif action == 'list':
            succeeded = list_items(handle, params, backend)
        elif action == 'update':
            succeeded = update_item(params, backend)
        elif action == 'art':
            succeeded = art_candidates(handle, params, backend)
        elif action in ('refresh', 'delete'):
            client = backend._require_client()
            item_id = params.get('id', '')
            succeeded = bool(client and item_id and
                             (client.refresh_item(item_id) if action == 'refresh'
                              else client.delete_item(item_id)) is not None)
        else:
            log(f'Unknown action: {action}', xbmc.LOGERROR)
            succeeded = False
        xbmcplugin.endOfDirectory(handle, succeeded)

    except Exception as e:
        log(f'Plugin error: {e}', xbmc.LOGERROR)
        import traceback
        log(traceback.format_exc(), xbmc.LOGERROR)
        xbmcplugin.endOfDirectory(handle, False)


if __name__ == '__main__':
    main()
