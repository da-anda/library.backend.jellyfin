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


if __name__ == '__main__':
    if len(sys.argv) > 1:
        action = sys.argv[1]
        log(f'Main called with action: {action}')
        
        if action == 'select_libraries':
            select_libraries()
        else:
            log(f'Unknown action: {action}', xbmc.LOGWARNING)
    else:
        select_libraries()
