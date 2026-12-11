import json
import unittest
from unittest.mock import Mock

from PySide6.QtCore import QCoreApplication, QObject, Signal
from PySide6.QtNetwork import QNetworkReply, QNetworkRequest

from spotdesk.updates import API, MAX_NOTES, MAX_RESPONSE, RELEASES, ReleaseCheck, parse_release


def payload(**changes):
    return json.dumps(dict(dict(tag_name="v0.1.0", draft=False, prerelease=False,
                                body="Release notes"), **changes)).encode()


class ReleaseTests(unittest.TestCase):
    def test_stable_replaces_development(self):
        release = parse_release(payload(), "0.1.0-dev")
        self.assertEqual(release.tag, "v0.1.0")
        self.assertEqual(release.notes, "Release notes")
        self.assertEqual(release.url, RELEASES + "v0.1.0")

    def test_numeric_comparison_and_no_downgrades(self):
        self.assertIsNone(parse_release(payload(), "0.1.0"))
        self.assertIsNone(parse_release(payload(), "0.2.0"))
        self.assertIsNotNone(parse_release(payload(tag_name="v0.10.0"), "0.9.9"))

    def test_remote_url_and_assets_are_never_used(self):
        release = parse_release(payload(html_url="https://example.com", assets=[{"url": "https://example.com"}]))
        self.assertEqual(release.url, RELEASES + "v0.1.0")

    def test_invalid_or_nonstable_release(self):
        for changes in (dict(draft=True), dict(prerelease=True), dict(tag_name="../bad"),
                        dict(tag_name="v0.1.0-rc1"), dict(tag_name="01.1.0"),
                        dict(tag_name=None), dict(body=[])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                parse_release(payload(**changes))

    def test_bounds_and_invalid_json(self):
        with self.assertRaises(ValueError):
            parse_release(b" " * (MAX_RESPONSE + 1))
        with self.assertRaises(ValueError):
            parse_release(b"{")
        with self.assertRaises(ValueError):
            parse_release(b"[]")
        self.assertEqual(len(parse_release(payload(body="a" * (MAX_NOTES + 1))).notes), MAX_NOTES)

    def test_notes_are_optional(self):
        self.assertEqual(parse_release(payload(body=None)).notes, "")



class FakeReply(QObject):
    readyRead = Signal()
    finished = Signal()

    def __init__(self):
        super().__init__()
        self.status = 200
        self.code = QNetworkReply.NetworkError.NoError
        self.body = b""
        self.aborted = False

    def setReadBufferSize(self, size):
        self.buffer_size = size

    def readAll(self):
        body, self.body = self.body, b""
        return body

    def attribute(self, key):
        return self.status

    def error(self):
        return self.code

    def abort(self):
        self.aborted = True
        self.code = QNetworkReply.NetworkError.OperationCanceledError
        self.finished.emit()

    def finish(self, status, code, body=b""):
        self.status, self.code, self.body = status, code, body
        self.finished.emit()


class ReleaseCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.check = ReleaseCheck()
        self.reply = FakeReply()
        self.check.manager = Mock()
        self.check.manager.get.return_value = self.reply
        self.results = []
        self.check.finished.connect(lambda status, release: self.results.append((status, release)))

    def tearDown(self):
        self.check.cancel()

    def test_explicit_fixed_endpoint_no_redirect_and_single_request(self):
        self.check.manager.get.assert_not_called()
        self.assertTrue(self.check.start())
        self.assertFalse(self.check.start())
        request = self.check.manager.get.call_args.args[0]
        self.assertEqual(request.url().toString(), API)
        self.assertEqual(request.attribute(QNetworkRequest.Attribute.RedirectPolicyAttribute),
                         QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        self.assertTrue(self.check.timer.isActive())
        self.reply.finish(200, QNetworkReply.NetworkError.NoError, payload())
        self.assertEqual(self.results[0][0], "available")
        self.assertFalse(self.check.timer.isActive())
        self.assertIsNone(self.check.reply)

    def test_no_public_release(self):
        self.check.start()
        self.reply.finish(404, QNetworkReply.NetworkError.ContentNotFoundError)
        self.assertEqual(self.results, [("no_release", None)])

    def test_redirect_is_not_followed(self):
        self.check.start()
        self.reply.finish(302, QNetworkReply.NetworkError.NoError, payload())
        self.assertEqual(self.results, [("error", None)])
        self.check.manager.get.assert_called_once()

    def test_timeout_aborts_and_finishes(self):
        self.check.start()
        self.check.timer.timeout.emit()
        self.assertTrue(self.reply.aborted)
        self.assertEqual(self.results, [("error", None)])

    def test_oversized_stream_aborts(self):
        self.check.start()
        for _ in range(9):
            self.reply.body = b"x" * 65536
            self.reply.readyRead.emit()
        self.assertTrue(self.reply.aborted)
        self.assertEqual(self.results, [("error", None)])

    def test_http_failure_and_malformed_json(self):
        self.check.start()
        self.reply.finish(403, QNetworkReply.NetworkError.ContentAccessDenied)
        self.assertEqual(self.results, [("error", None)])


if __name__ == "__main__":
    unittest.main()
