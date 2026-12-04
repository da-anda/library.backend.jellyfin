import sys
import os
import urllib.parse

import xbmc
import xbmcplugin
import xbmcaddon
import xbmcgui

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo('id')

_lib_path = os.path.dirname(os.path.abspath(__file__))
if _lib_path not in sys.path:
    sys.path.insert(0, _lib_path)


def log(msg, level=xbmc.LOGDEBUG):
    xbmc.log(f'[{ADDON_ID}] {msg}', level)


def parse_query(argv):
    if not argv:
        return {}
    query = argv.lstrip('?')
    params = {}
    for pair in query.split('&'):
        if not pair:
            continue
        if '=' in pair:
            key, value = pair.split('=', 1)
        else:
            key, value = pair, ''
        params[key] = urllib.parse.unquote(value)
    return params


CONTENT_NAME = {
    'movies': 'movies',
    'tvshows': 'tvshows',
    'seasons': 'seasons',
    'episodes': 'episodes',
    'musicvideos': 'musicvideos',
    'songs': 'songs',
    'albums': 'albums',
    'artists': 'artists',
}


def add_items(handle, items, content_type, backend):
    if not items:
        return
    content = CONTENT_NAME.get(content_type)
    if content:
        try:
            xbmcplugin.setContent(handle, content)
        except Exception:
            pass
    folder = backend.is_folder(content_type)
    tuples = []
    for item in items:
        listitem = backend.to_listitem(item, content_type)
        url = backend.item_path(item, content_type)
        tuples.append((url, listitem, folder))
    if tuples:
        xbmcplugin.addDirectoryItems(handle, tuples)


def add_collection_nodes(handle, items, content_type, group, backend):
    if not items:
        return
    section = backend.content_section(content_type)
    tuples = []
    for item in items:
        name = item.get('Name', '')
        value = item.get('Id', '')
        listitem = xbmcgui.ListItem(name)
        listitem.setProperty('isFolder', 'true')
        path = 'media://{}/{}/{}/{}'.format(backend.get_identifier(), section, group, value)
        if name:
            path = '{}/{}'.format(path, urllib.parse.quote(name, safe=''))
        listitem.setPath(path)
        art = backend.collection_art(item, group)
        if art:
            listitem.setArt(art)
        tuples.append((path, listitem, True))
    if tuples:
        xbmcplugin.addDirectoryItems(handle, tuples)


def main():
    handle = int(sys.argv[1]) if len(sys.argv) > 1 else -1
    params = parse_query(sys.argv[2] if len(sys.argv) > 2 else '')

    action = params.get('action', '')
    content_type = params.get('type', '')

    if not action:
        xbmcplugin.endOfDirectory(handle, False)
        return

    try:
        from backend import JellyfinLibraryBackend

        backend = JellyfinLibraryBackend()
        if not backend.initialize():
            log('Failed to initialize Jellyfin backend - check server settings', xbmc.LOGERROR)
            xbmcplugin.endOfDirectory(handle, False)
            return

        if action == 'get_media':
            collection_type = params.get('collectionType', '')
            collection_id = params.get('collectionId', '')
            if collection_type and collection_id:
                items = backend.get_collection_items(content_type, collection_type, collection_id, params)
                add_items(handle, items, content_type, backend)
            else:
                group = backend.extract_group(params.get('filter', ''))
                if group:
                    items = backend.get_collection_list(content_type, group)
                    add_collection_nodes(handle, items, content_type, group, backend)
                else:
                    items = backend.get_media(content_type, params)
                    add_items(handle, items, content_type, backend)
        elif action == 'get_media_count':
            count = backend.get_media_count(content_type, params)
            item = xbmcgui.ListItem()
            item.setLabel('total')
            item.setProperty('total', str(count))
            xbmcplugin.addDirectoryItems(handle, [('', item, False)])
        elif action == 'get_media_by_id':
            items = backend.get_media_by_id(content_type, params.get('id', ''))
            add_items(handle, items, content_type, backend)
        elif action == 'search':
            items = backend.search(content_type, params.get('query', ''), params)
            add_items(handle, items, content_type, backend)
        else:
            log(f'Unknown action: {action}', xbmc.LOGERROR)
            xbmcplugin.endOfDirectory(handle, False)
            return

        xbmcplugin.endOfDirectory(handle, True)

    except ImportError as e:
        log(f'Import error: {e}', xbmc.LOGWARNING)
        xbmcplugin.endOfDirectory(handle, False)
    except Exception as e:
        log(f'Plugin error: {e}', xbmc.LOGERROR)
        import traceback
        log(traceback.format_exc(), xbmc.LOGERROR)
        xbmcplugin.endOfDirectory(handle, False)


if __name__ == '__main__':
    main()
