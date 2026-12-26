"""python -m unittest test_serve"""
import asyncio
import socket
import unittest
from unittest import mock

import uvicorn

import serve


async def slow_app(scope, receive, send):
    """Stands in for app.py, and takes a moment to start."""
    if scope["type"] == "lifespan":
        await receive()
        await asyncio.sleep(0.2)
        await send({"type": "lifespan.startup.complete"})
        await receive()
        await send({"type": "lifespan.shutdown.complete"})


class Opening(unittest.TestCase):
    def run_app(self, show, port):
        """What was opened, as (address, whether the port took connections by then)."""
        opened = []

        def answers():
            with socket.socket() as s:
                return s.connect_ex(("127.0.0.1", port)) == 0

        class Stopping(serve.Server):
            async def startup(self, *args, **options):
                await super().startup(*args, **options)
                await asyncio.sleep(0.2)    # for the thread that opens the page
                self.should_exit = True

        config = uvicorn.Config(slow_app, host="127.0.0.1", port=port, log_level="critical")
        with mock.patch.object(serve, "Server", Stopping), mock.patch.object(serve.uvicorn, "Config", return_value=config), \
                mock.patch.object(serve.webbrowser, "open", side_effect=lambda address: opened.append((address, answers()))), mock.patch("builtins.print"):
            serve.main(port, show)
        return opened

    def setUp(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]

    def test_the_page_opens_once_when_the_app_can_answer(self):
        self.assertEqual(self.run_app(True, self.port), [(f"http://127.0.0.1:{self.port}", True)])

    def test_nothing_opens_without_being_asked(self):
        self.assertEqual(self.run_app(False, self.port), [])

    def test_nothing_opens_when_the_app_cannot_start(self):
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", self.port))
            taken.listen()
            with mock.patch.object(serve.webbrowser, "open") as opened, self.assertRaises(SystemExit):
                self.run_app(True, self.port)
            opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()
