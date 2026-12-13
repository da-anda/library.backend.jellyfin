"""A small client for the Jellyfin REST API.

Requests raise Unreachable when the server can't be reached or refuses the credentials, and
ApiError for any other error answer, so the backend can tell a server that is down from a request
it can't serve.
"""
import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

CLIENT_NAME = 'Kodi library backend'
CLIENT_VERSION = '2.0.0'
DEVICE_NAME = 'Kodi'

# 100 ns ticks per second, as Jellyfin counts times
TICKS = 10_000_000


class Unreachable(Exception):
    """The server didn't answer, or refused the credentials."""


class ApiError(Exception):
    def __init__(self, code, message):
        super().__init__(f'{message} ({code})')
        self.code = code


def new_device_id():
    return str(uuid.uuid4())


def server_url(address, use_https):
    """The base URL of a server from the address the user entered, without a trailing slash."""
    address = address.strip().rstrip('/')
    if not address:
        return ''
    if not address.startswith(('http://', 'https://')):
        address = f'{"https" if use_https else "http"}://{address}'
    return address


class Client:
    def __init__(self, server, device_id, token='', user_id='', verify_ssl=True, timeout=10):
        self.server = server
        self.device_id = device_id
        self.token = token
        self.user_id = user_id
        self.timeout = timeout
        # Seconds spent waiting for the server, for the log
        self.waited = 0.0
        self._context = None
        if server.startswith('https://') and not verify_ssl:
            self._context = ssl.create_default_context()
            self._context.check_hostname = False
            self._context.verify_mode = ssl.CERT_NONE

    def authorization(self):
        """The Authorization header Jellyfin identifies the client and the user by."""
        quote = urllib.parse.quote
        value = (f'MediaBrowser Client="{quote(CLIENT_NAME)}", Device="{quote(DEVICE_NAME)}", '
                 f'DeviceId="{quote(self.device_id)}", Version="{CLIENT_VERSION}"')
        if self.token:
            value += f', Token="{self.token}"'
        return value

    def headers(self):
        """The headers every request of Kodi to the server needs, such as for art and streams."""
        return {'Authorization': self.authorization()}

    def url(self, path, params=None):
        url = f'{self.server}/{path.lstrip("/")}'
        if params:
            url += '?' + urllib.parse.urlencode(
                {k: _param(v) for k, v in params.items() if v is not None and v != ''})
        return url

    def request(self, method, path, params=None, data=None, body=None, content_type=None):
        """The decoded JSON answer, or None for an empty one."""
        if not self.server:
            raise Unreachable('no server set')
        headers = {'Accept': 'application/json', 'Authorization': self.authorization()}
        if data is not None:
            body = json.dumps(data).encode('utf-8')
            content_type = 'application/json'
        if content_type:
            headers['Content-Type'] = content_type
        request = urllib.request.Request(self.url(path, params), body, headers, method=method)
        started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=self.timeout,
                                        context=self._context) as response:
                content = response.read()
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise Unreachable('the server refused the credentials') from e
            raise ApiError(e.code, e.reason) from e
        except (OSError, ValueError) as e:
            # URLError and timeouts are OSErrors
            raise Unreachable(str(e)) from e
        finally:
            self.waited += time.monotonic() - started
        if not content:
            return None
        try:
            return json.loads(content.decode('utf-8'))
        except ValueError:
            return None

    def get(self, path, **params):
        return self.request('GET', path, params)

    def post(self, path, data=None, **params):
        return self.request('POST', path, params, data)

    def delete(self, path, **params):
        return self.request('DELETE', path, params)

    def authenticate(self, username, password):
        """Signs in; the token and user id are kept on the client."""
        self.token = ''
        result = self.post('Users/AuthenticateByName', {'Username': username, 'Pw': password or ''})
        self.token = result.get('AccessToken', '')
        self.user_id = result.get('User', {}).get('Id', '')
        if not self.token or not self.user_id:
            raise Unreachable('the server gave no token')

    def ping(self):
        """Whether the server answers and takes the token."""
        try:
            self.get(f'Users/{self.user_id}') if self.user_id else self.get('System/Info/Public')
            return True
        except (Unreachable, ApiError):
            return False

    def server_id(self):
        return self.get('System/Info/Public').get('Id', '')

    def items(self, **params):
        """The items of the user /Items lists with these parameters, and their total count."""
        result = self.get('Items', userId=self.user_id, **params) or {}
        return result.get('Items', []), result.get('TotalRecordCount', 0)

    def item(self, item_id, **params):
        """One item of the user; None if the server doesn't have it."""
        try:
            return self.get(f'Items/{item_id}', userId=self.user_id, **params)
        except ApiError as e:
            if e.code in (400, 404):
                return None
            raise

    def websocket_url(self):
        scheme = 'wss' if self.server.startswith('https://') else 'ws'
        host = self.server.split('://', 1)[1]
        # The token goes in the handshake's Authorization header (headers()): newer servers refuse
        # it as a query parameter
        return f'{scheme}://{host}/socket?' + urllib.parse.urlencode({'deviceId': self.device_id})


def _param(value):
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (list, tuple, set)):
        return ','.join(str(v) for v in value)
    return value
