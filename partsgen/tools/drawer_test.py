"""drawer.py の検査（外へは通信しない。画像 API は手元の代役サーバー）: python3 partsgen/tools/drawer_test.py"""
import base64, json, os, pathlib, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drawer


class Api(BaseHTTPRequestHandler):
    reply = (200, {"data": [{"b64_json": base64.b64encode(b"PNGDATA").decode()}]})
    seen = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Api.seen.append((self.path, self.headers["Authorization"], body))
        code, data = Api.reply
        self.send_response(code); self.end_headers(); self.wfile.write(json.dumps(data).encode())

    def log_message(self, *a):
        pass


class OpenAiTest(unittest.TestCase):
    def setUp(self):
        Api.seen, Api.reply = [], (200, {"data": [{"b64_json": base64.b64encode(b"PNGDATA").decode()}]})
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Api)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close); self.addCleanup(self.srv.shutdown)
        env = {"KESHIN2D_DRAW": "openai", "OPENAI_API_KEY": "test-key", "OPENAI_BASE_URL": "http://127.0.0.1:%d/v1" % self.srv.server_port}
        p = mock.patch.dict(os.environ, env); p.start(); self.addCleanup(p.stop)
        self.job = tempfile.mkdtemp()
        for n in ("base", "nohair"):
            pathlib.Path(self.job, n + ".png").write_bytes(n.encode())

    def gen(self, prompt):
        return drawer.generate(drawer.require(), self.job, ["base", "nohair"], "03_front", prompt, 30)

    def test_saves_returned_image_and_sends_inputs_in_order(self):
        self.assertEqual(self.gen("縦長 1024×1536。背景は透過にしてください。"), "")
        self.assertEqual(pathlib.Path(self.job, "03_front.png").read_bytes(), b"PNGDATA")
        path, auth, body = Api.seen[0]
        self.assertEqual((path, auth), ("/v1/images/edits", "Bearer test-key"))
        self.assertEqual([base64.b64decode(i["image_url"].split(",", 1)[1]) for i in body["images"]], [b"base", b"nohair"])
        self.assertIn("1 枚目 = base.png、2 枚目 = nohair.png", body["prompt"])
        self.assertEqual((body["size"], body["background"], body["model"]), ("1024x1536", "transparent", "gpt-image-2.6-sunburst"))

    def test_leaves_size_and_background_to_api_when_prompt_does_not_fix_them(self):
        self.gen("背景・透過は気にしなくてかまいません。1536×1024 と 1024×1536")
        body = Api.seen[0][2]
        self.assertEqual((body["size"], body["background"]), ("auto", "auto"))

    def test_api_error_is_logged_without_key(self):
        Api.reply = (400, {"error": {"message": "bad model"}})
        self.assertIn("400", self.gen("x"))
        log = pathlib.Path(self.job, "out.txt").read_text(encoding="utf-8")
        self.assertIn("bad model", log); self.assertNotIn("test-key", log)
        self.assertFalse(os.path.exists(os.path.join(self.job, "03_front.png")))


class SelectTest(unittest.TestCase):
    def test_openai_without_key_stops(self):
        with mock.patch.dict(os.environ, {"KESHIN2D_DRAW": "openai"}, clear=True):
            self.assertRaises(SystemExit, drawer.require)

    def test_unknown_backend_stops(self):
        with mock.patch.dict(os.environ, {"KESHIN2D_DRAW": "opneai"}, clear=True):
            self.assertRaises(SystemExit, drawer.require)

    def test_default_is_codex(self):
        with mock.patch.dict(os.environ, {"CODEX_EXE": "/x/codex"}, clear=True):
            self.assertEqual(drawer.require(), "/x/codex")


if __name__ == "__main__":
    unittest.main()
