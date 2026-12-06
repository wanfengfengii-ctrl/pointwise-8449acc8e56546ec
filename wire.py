import http.client
import json
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class ApiError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def text(data, key):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ApiError(400, 'invalid_' + key)
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise ApiError(400, 'invalid_' + key) from exc
    return value


def answer_turn(data):
    value = data.get('turn')
    if type(value) is not int or value not in (1, 2):
        raise ApiError(400, 'invalid_turn')
    return value


def non_negative_int(data, key):
    value = data.get(key)
    if type(value) is not int or value < 0:
        raise ApiError(400, 'invalid_' + key)
    return value


def clause_list(data, key):
    value = data.get(key)
    if not isinstance(value, list) or not value:
        raise ApiError(400, 'invalid_' + key)
    checked = []
    for clause in value:
        if not isinstance(clause, str) or not clause.strip():
            raise ApiError(400, 'invalid_' + key)
        try:
            clause.encode('utf-8')
        except UnicodeEncodeError as exc:
            raise ApiError(400, 'invalid_' + key) from exc
        checked.append(clause)
    return checked


def pending(code='handoff_pending'):
    return ApiError(202, code)


def payload(value):
    return asdict(value) if value is not None else None


def same_request(saved, submitted):
    if saved != submitted:
        raise ApiError(409, 'request_conflict')


def post(base, path, data, *, with_status=False):
    if not base:
        raise ApiError(503, 'peer_unavailable')
    request = Request(base + path, encode(data).encode('utf-8'), method='POST',
                      headers={'Content-Type': 'application/json', 'Connection': 'close'})
    try:
        with urlopen(request, timeout=5) as response:
            body = json.load(response)
            return (response.getcode(), body) if with_status else body
    except HTTPError as exc:
        with exc:
            try:
                body = json.load(exc)
                code = body['error']
            except (ValueError, TypeError, KeyError):
                code = 'peer_http_error'
        raise ApiError(exc.code, code) from exc
    except (OSError, http.client.HTTPException) as exc:
        raise ApiError(503, 'peer_unavailable') from exc


def attempt_delivery(operation):
    try:
        operation()
    except ApiError as exc:
        if exc.status != 503:
            raise
        return {'status': 'pending'}
    return {'status': 'delivered'}


class JsonRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_POST(self):
        try:
            if self.headers.get_content_type() != 'application/json':
                raise ApiError(415, 'expected_json')
            length = self.headers.get('Content-Length', '')
            if not length.isascii() or not length.isdecimal() or len(length) > 7:
                raise ApiError(400, 'invalid_content_length')
            if not 0 < int(length) <= 1024 * 1024:
                raise ApiError(413, 'invalid_body_size')
            try:
                body = json.loads(self.rfile.read(int(length)).decode('utf-8'))
            except (ValueError, RecursionError) as exc:
                raise ApiError(400, 'invalid_json') from exc
            if not isinstance(body, dict):
                raise ApiError(400, 'expected_object')
            result = self.dispatch(self.path, body)
        except ApiError as exc:
            self.respond(exc.status, {'error': exc.code})
        else:
            self.respond(200, result)

    def respond(self, status, value):
        body = encode(value).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
