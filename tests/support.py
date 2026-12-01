import unittest
from contextlib import contextmanager
from dataclasses import dataclass, field
from html.parser import HTMLParser
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode

from jobs.catalog import open_database, transaction
from jobs.intake import open_job
from proof.server import initialize_workbench, serve
from proof.workbench import submit_pick, view


@dataclass
class Form:
    action: str
    fields: dict[str, str] = field(default_factory=dict)

    def point(self, x, y):
        return dict(self.fields, x=str(x), y=str(y))


class Page(HTMLParser):
    def __init__(self, html, location=None):
        super().__init__()
        self.html = html
        self.location = location
        self.forms = {}
        self.attributes = []
        self._form = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        self.attributes.append(attrs)
        if tag == 'form' and 'data-pick' in attrs:
            self._form = Form(attrs['action'])
            self.forms[attrs['data-pick']] = self._form
        elif tag == 'input' and self._form is not None and attrs.get('type') == 'hidden':
            self._form.fields[attrs['name']] = attrs['value']

    def handle_endtag(self, tag):
        if tag == 'form':
            self._form = None

    def values(self, name):
        return [attrs[name] for attrs in self.attributes if name in attrs]

    def only(self, name):
        value, = self.values(name)
        return value

    def marks(self, role):
        key = f'data-{role}-mark'
        return [(int(attrs[key]), attrs['data-medium'], (int(attrs['data-x']), int(attrs['data-y'])))
                for attrs in self.attributes if key in attrs]


class DatabaseCase(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'workbench.sqlite3'
        initialize_workbench(self.path)
        self.db = open_database(self.path)
        self.addCleanup(self.db.close)

    def job(self, job_no='A', *, paper=(40, 40), film=(32, 32), origin=(0, 0)):
        with transaction(self.db):
            return open_job(self.db, job_no, paper, film, origin).job

    def page(self, job_no='A'):
        with transaction(self.db):
            return view(self.db, job_no)

    def submit(self, job_no, fields):
        with transaction(self.db):
            status, html = submit_pick(self.db, job_no, fields)
        return status, Page(html)

    def saved_pick(self, medium, x, y, *, job_no='A'):
        form = Page(self.page(job_no).html).forms[medium]
        status, receipt = self.submit(job_no, form.point(x, y))
        self.assertEqual(status, 201, receipt.html)
        return int(receipt.only('data-pick-mark'))


class Browser:
    def __init__(self, port):
        self.port = port

    def _request(self, method, path, fields, expected):
        connection = HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            body = None if fields is None else urlencode(fields).encode('utf-8')
            headers = {} if fields is None else {'Content-Type': 'application/x-www-form-urlencoded'}
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            html = response.read().decode('utf-8')
            if response.status != expected:
                raise AssertionError(f'{method} {path} 返回 {response.status}，预期 {expected}。\n{html}')
            return Page(html, response.getheader('Location'))
        finally:
            connection.close()

    def get(self, path, expected=200):
        return self._request('GET', path, None, expected)

    def post(self, path, fields=None, expected=200):
        return self._request('POST', path, {} if fields is None else fields, expected)


@contextmanager
def browser():
    with TemporaryDirectory() as directory:
        database = Path(directory) / 'workbench.sqlite3'
        with serve(database, 0) as server:
            worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
            worker.start()
            try:
                yield Browser(server.server_port)
            finally:
                server.shutdown()
                worker.join()
