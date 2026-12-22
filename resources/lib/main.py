import sys
import xbmc
import xbmcaddon
import xbmcgui

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo('id')


def log(msg, level=xbmc.LOGDEBUG):
    xbmc.log(f'[{ADDON_ID}] {msg}', level)


def get_setting_string(key, default=''):
    try:
        return ADDON.getSettingString(key) or default
    except (TypeError, AttributeError):
        return ADDON.getSetting(key) or default


def set_setting_string(key, value):
    try:
        ADDON.setSettingString(key, value)
    except (TypeError, AttributeError):
        ADDON.setSetting(key, value)


def get_localized_string(string_id):
    return ADDON.getLocalizedString(string_id)


def get_setting_bool(key, default=False):
    try:
        return bool(ADDON.getSettingBool(key))
    except (TypeError, AttributeError):
        return ADDON.getSetting(key) in ('true', 'True', '1')


def set_setting_bool(key, value):
    try:
        ADDON.setSettingBool(key, value)
    except (TypeError, AttributeError):
        ADDON.setSetting(key, 'true' if value else 'false')


def _candidate_urls(server, use_https):
    base = server.strip()
    for scheme in ('https://', 'http://'):
        if base.startswith(scheme):
            base = base[len(scheme):]
    base = base.split('/')[0].strip().rstrip('/')

    has_port = False
    idx = base.rfind(':')
    if idx != -1:
        tail = base[idx + 1:]
        if tail and tail.isdigit():
            has_port = True

    schemes = ['https', 'http'] if use_https else ['http', 'https']
    candidates = []
    if has_port:
        for scheme in schemes:
            candidates.append('%s://%s' % (scheme, base))
    else:
        for scheme in schemes:
            candidates.append('%s://%s:8096' % (scheme, base))
        for scheme in schemes:
            candidates.append('%s://%s' % (scheme, base))

    seen = set()
    result = []
    for url in candidates:
        if url not in seen:
            seen.add(url)
            result.append(url)
    return result


def _probe(url, timeout, verify_ssl):
    import ssl
    import urllib.error
    import urllib.request

    target = url.rstrip('/') + '/System/Info/Public'
    context = None
    if url.startswith('https://') and not verify_ssl:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    try:
        request = urllib.request.Request(target, method='GET')
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
            return 200 <= response.status < 300
    except urllib.error.HTTPError:
        return True  # the server answered, so the address is reachable
    except urllib.error.URLError:
        return False
    except Exception:
        return False


def test_connection():
    use_https = get_setting_bool('use_https')
    verify_ssl = get_setting_bool('verify_ssl')
    try:
        timeout = int(get_setting_string('connect_timeout', '10') or 10)
    except ValueError:
        timeout = 10

    server = get_setting_string('server_address', '').strip()
    dialog = xbmcgui.Dialog()
    if not server:
        dialog.ok(get_localized_string(30104), get_localized_string(30202))
        return

    candidates = _candidate_urls(server, use_https)
    log(f'Test connection: probing {len(candidates)} candidate URLs from "{server}"')

    for url in candidates:
        log(f'Test connection: trying {url}')
        if _probe(url, timeout, verify_ssl):
            scheme, hostport = url.split('://', 1)
            hostport = hostport.rstrip('/')
            set_setting_string('server_address', hostport)
            want_https = scheme == 'https'
            if want_https != use_https:
                set_setting_bool('use_https', want_https)
            log(f'Test connection: success using {url}')
            dialog.notification(
                ADDON.getAddonInfo('name'),
                get_localized_string(30209),
                xbmcgui.NOTIFICATION_INFO
            )
            return

    log(f'Test connection: no reachable address among {candidates}', xbmc.LOGERROR)
    dialog.ok(get_localized_string(30104), get_localized_string(30210), *candidates)


# The content types and their labels; a library's collection type names the content type it holds
CONTENT_TYPES = (('movies', 30011), ('tvshows', 30012), ('musicvideos', 30014), ('music', 30013))


def _libraries():
    """The user's libraries on the server; None if it can't be reached."""
    from jellyfin.client import ApiError, Client, Unreachable, server_url
    client = Client(server_url(get_setting_string('server_address'), get_setting_bool('use_https')),
                    get_setting_string('device_id'), get_setting_string('access_token'),
                    get_setting_string('user_id'), get_setting_bool('verify_ssl'),
                    ADDON.getSettingInt('connect_timeout') or 10)
    try:
        # Channels and live TV are no libraries, and gathering them can take the server seconds
        views = client.get('UserViews', userId=client.user_id, includeExternalContent=False)
    except (Unreachable, ApiError) as e:
        log(f'Select libraries: {e}', xbmc.LOGWARNING)
        return None
    log(f'Select libraries: the server listed the libraries in {client.waited:.1f} s')
    return (views or {}).get('Items', [])


def select_libraries():
    """Lets the user choose, for each content type with several libraries that may hold it, all
    libraries or one of them. A library without a collection type may hold any."""
    dialog = xbmcgui.Dialog()
    name = ADDON.getAddonInfo('name')
    libraries = _libraries()
    if libraries is None:
        dialog.ok(name, get_localized_string(30202))
        return
    if not libraries:
        dialog.ok(name, get_localized_string(30205))
        return
    chosen = {}
    for content_type, label in CONTENT_TYPES:
        chosen[content_type] = get_setting_string(f'library_{content_type}')
        if not get_setting_bool(f'content_{content_type}'):
            continue
        fitting = [lib for lib in libraries if lib.get('CollectionType') in (content_type, None)]
        if len(fitting) <= 1:
            chosen[content_type] = ''
            continue
        ids = [''] + [lib['Id'] for lib in fitting]
        labels = [get_localized_string(30208)] + [lib.get('Name', '') for lib in fitting]
        index = dialog.select(get_localized_string(30206).format(get_localized_string(label)),
                              labels, preselect=ids.index(chosen[content_type])
                              if chosen[content_type] in ids else 0)
        if index < 0:
            return
        chosen[content_type] = ids[index]
    names = {lib['Id']: lib.get('Name', '') for lib in libraries}
    for content_type, _ in CONTENT_TYPES:
        set_setting_string(f'library_{content_type}', chosen[content_type])
    set_setting_string('libraries_shown', ', '.join(
        f'{get_localized_string(label)}: {names.get(chosen[t], chosen[t])}'
        for t, label in CONTENT_TYPES if chosen[t]) or get_localized_string(30208))
    log(f'Select libraries: {chosen}')
    # The settings dialog this was started from shows the values it had before
    ADDON.openSettings()


if __name__ == '__main__':
    action = sys.argv[1] if len(sys.argv) > 1 else 'test_connection'
    if action == 'test_connection':
        test_connection()
    elif action == 'select_libraries':
        select_libraries()
    else:
        log(f'Unknown action: {action}', xbmc.LOGWARNING)
