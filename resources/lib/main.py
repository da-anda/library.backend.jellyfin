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


def select_libraries():
    from jellyfin.client import JellyfinClient
    
    client = JellyfinClient()
    
    if not client.connect():
        xbmcgui.Dialog().ok(
            ADDON.getAddonInfo('name'),
            get_localized_string(30202)
        )
        return
    
    libraries = client.get_libraries()
    
    if not libraries:
        xbmcgui.Dialog().ok(
            ADDON.getAddonInfo('name'),
            get_localized_string(30205)
        )
        return
    
    library_names = [f"{lib['name']} ({lib.get('type', 'unknown')})" for lib in libraries]
    library_ids = [lib['id'] for lib in libraries]
    
    current_selection = get_setting_string('selected_libraries')
    preselected = []
    if current_selection:
        selected_ids = set(current_selection.split(','))
        preselected = [i for i, lib_id in enumerate(library_ids) if lib_id in selected_ids]
    
    selected_indices = xbmcgui.Dialog().multiselect(
        get_localized_string(30206),
        library_names,
        preselect=preselected
    )
    
    if selected_indices is not None:
        selected_ids = [library_ids[i] for i in selected_indices]
        
        set_setting_string('selected_libraries', ','.join(selected_ids))
        
        log(f'Selected libraries: {selected_ids}')
        
        xbmcgui.Dialog().notification(
            ADDON.getAddonInfo('name'),
            get_localized_string(30207).format(len(selected_ids)),
            xbmcgui.NOTIFICATION_INFO
        )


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


if __name__ == '__main__':
    if len(sys.argv) > 1:
        action = sys.argv[1]
        log(f'Main called with action: {action}')

        if action == 'select_libraries':
            select_libraries()
        elif action == 'test_connection':
            test_connection()
        else:
            log(f'Unknown action: {action}', xbmc.LOGWARNING)
    else:
        select_libraries()
