import xbmc
import xbmcaddon
import xbmcvfs
import sys
import os
import threading

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo("id")

_lib_path = os.path.join(ADDON.getAddonInfo("path"), "resources", "lib")
if _lib_path not in sys.path:
    sys.path.insert(0, _lib_path)


def log(msg, level=xbmc.LOGDEBUG):
    xbmc.log(f"[{ADDON_ID}] {msg}", level)


class JellyfinService(xbmc.Monitor):
    def __init__(self):
        xbmc.Monitor.__init__(self)
        self.backend = None
        self._running = True
        self._registered = False
        log("Service starting...")
    
    def run(self):
        xbmc.sleep(1000)
        
        if not self.abortRequested():
            self._register_backend()
        
        while not self.abortRequested() and self._running:
            if self.waitForAbort(10):
                break
        
        self._unregister_backend()
        log("Service stopped")
    
    def _register_backend(self):
        try:
            from backend import JellyfinLibraryBackend
            
            self.backend = JellyfinLibraryBackend()
            
            if not self.backend.initialize():
                log("Failed to initialize backend", xbmc.LOGERROR)
                return
            
            try:
                import kodilibrary
                kodilibrary.register_backend(
                    self.backend.get_identifier(),
                    self.backend.get_name(),
                    self.backend.get_supported_content_types(),
                    self.backend.get_priority()
                )
                kodilibrary.register_backend_callback(
                    self.backend.get_identifier(),
                    f"plugin://{ADDON_ID}"
                )
                self._registered = True
                log(f"Backend registered: {self.backend.get_name()}")
                
            except ImportError as e:
                log(f"kodilibrary module not available: {e}", xbmc.LOGWARNING)
            except Exception as e:
                log(f"Failed to register with kodilibrary: {e}", xbmc.LOGERROR)
                import traceback
                log(traceback.format_exc(), xbmc.LOGERROR)
                
        except Exception as e:
            log(f"Failed to register backend: {e}", xbmc.LOGERROR)
            import traceback
            log(traceback.format_exc(), xbmc.LOGERROR)
    
    def _unregister_backend(self):
        if self.backend:
            self.backend.deinitialize()
        
        if self._registered:
            try:
                import kodilibrary
                kodilibrary.unregister_backend("jellyfin")
            except ImportError:
                pass
            except Exception as e:
                log(f"Failed to unregister backend: {e}", xbmc.LOGERROR)
        
        self._registered = False
    
    def onSettingsChanged(self):
        log("Settings changed, reconnecting...")
        
        if self.backend:
            self.backend.deinitialize()
            xbmc.sleep(1000)
            
            if self.backend.initialize():
                try:
                    import kodilibrary
                    kodilibrary.register_backend(
                        self.backend.get_identifier(),
                        self.backend.get_name(),
                        self.backend.get_supported_content_types(),
                        self.backend.get_priority()
                    )
                    kodilibrary.register_backend_callback(
                        self.backend.get_identifier(),
                        f"plugin://{ADDON_ID}"
                    )
                except:
                    pass
                log("Reconnected successfully")
            else:
                log("Reconnection failed", xbmc.LOGERROR)


if __name__ == "__main__":
    service = JellyfinService()
    service.run()
