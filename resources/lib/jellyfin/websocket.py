"""A minimal websocket client (RFC 6455) for Jellyfin's messages: text frames, ping and close."""
import base64
import json
import os
import socket
import ssl
import struct
import urllib.parse


class Closed(Exception):
    """The connection is closed."""


class WebSocket:
    def __init__(self, url, headers=None, verify_ssl=True, timeout=10):
        parts = urllib.parse.urlsplit(url)
        secure = parts.scheme == 'wss'
        port = parts.port or (443 if secure else 80)
        sock = socket.create_connection((parts.hostname, port), timeout=timeout)
        if secure:
            context = ssl.create_default_context()
            if not verify_ssl:
                context.check_hostname = False
                context.verify_mode = ssl.CERT_NONE
            sock = context.wrap_socket(sock, server_hostname=parts.hostname)
        self._sock = sock
        self._buffer = b''
        key = base64.b64encode(os.urandom(16)).decode()
        path = parts.path or '/'
        if parts.query:
            path += '?' + parts.query
        host = parts.hostname if not parts.port else f'{parts.hostname}:{parts.port}'
        extra = ''.join(f'{name}: {value}\r\n' for name, value in (headers or {}).items())
        sock.sendall((f'GET {path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\n'
                      f'Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n'
                      f'Sec-WebSocket-Version: 13\r\n{extra}\r\n').encode())
        while b'\r\n\r\n' not in self._buffer:
            self._buffer += self._receive()
        header, self._buffer = self._buffer.split(b'\r\n\r\n', 1)
        status = header.split(b'\r\n', 1)[0].split()
        if len(status) < 2 or status[1] != b'101':
            raise Closed(f'handshake refused: {header.splitlines()[0].decode(errors="replace")}')

    def settimeout(self, seconds):
        self._sock.settimeout(seconds)

    def _receive(self):
        data = self._sock.recv(65536)
        if not data:
            raise Closed('closed by the server')
        return data

    def _frame(self):
        """The next frame (opcode, final, payload), taken from the buffer only once complete, so
        a timeout while waiting loses nothing."""
        while True:
            frame = self._parse()
            if frame:
                return frame
            self._buffer += self._receive()

    def _parse(self):
        data = self._buffer
        if len(data) < 2:
            return None
        first, second = data[0], data[1]
        length, offset = second & 0x7F, 2
        if length == 126:
            if len(data) < 4:
                return None
            length, offset = struct.unpack('!H', data[2:4])[0], 4
        elif length == 127:
            if len(data) < 10:
                return None
            length, offset = struct.unpack('!Q', data[2:10])[0], 10
        mask = None
        if second & 0x80:
            if len(data) < offset + 4:
                return None
            mask, offset = data[offset:offset + 4], offset + 4
        if len(data) < offset + length:
            return None
        payload = data[offset:offset + length]
        self._buffer = data[offset + length:]
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return first & 0x0F, bool(first & 0x80), payload

    def _send(self, opcode, payload=b''):
        header = bytes([0x80 | opcode])
        length = len(payload)
        if length < 126:
            header += bytes([0x80 | length])
        elif length < 65536:
            header += bytes([0x80 | 126]) + struct.pack('!H', length)
        else:
            header += bytes([0x80 | 127]) + struct.pack('!Q', length)
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(header + mask + masked)

    def send_json(self, message):
        self._send(0x1, json.dumps(message).encode())

    def receive_json(self):
        """The next text message, decoded; raises socket.timeout when none comes in time."""
        message = b''
        while True:
            opcode, final, payload = self._frame()
            if opcode == 0x8:
                raise Closed('closed by the server')
            if opcode == 0x9:
                self._send(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            message += payload
            if final:
                try:
                    return json.loads(message.decode('utf-8'))
                except ValueError:
                    message = b''

    def close(self):
        try:
            self._send(0x8)
        except OSError:
            pass
        self._sock.close()
