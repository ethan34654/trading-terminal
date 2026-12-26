"""Runs the app for start.bat. The other way, python -m uvicorn app:app, works too, but on Windows it can stop answering.

There uvicorn picks an event loop that closes its listening socket for good when a single connection breaks off while it
is being accepted, which browsers do now and then. The window then still looks fine, while the page only gets "Failed to
fetch". The selector loop skips such a connection and goes on.
"""
import asyncio
import sys
import threading
import webbrowser

import uvicorn


class Server(uvicorn.Server):
    """Calls ready once the app can answer. Loading it can take much longer than usual, such as after an update."""
    ready = staticmethod(lambda: None)

    async def startup(self, *args, **options):
        await super().startup(*args, **options)
        if self.started:
            self.ready()


def main(port=8000, show=False):
    """show: opens the page in the browser as soon as it can load."""
    # Without a line for every request, because Windows holds up a program that writes while text in its window is selected
    server = Server(uvicorn.Config("app:app", host="127.0.0.1", port=port, access_log=False))
    if show:
        address = f"http://127.0.0.1:{port}"
        print(f"Starting the app. The page opens by itself when it is ready, at {address}", flush=True)
        # In a thread, because some browsers hold up what opened them, and the page would wait for the app
        server.ready = threading.Thread(target=webbrowser.open, args=(address,), daemon=True).start
    loop = asyncio.SelectorEventLoop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(server.serve())
    except KeyboardInterrupt:    # Ctrl+C, after the server has stopped
        pass
    finally:
        # As asyncio.run does. It also gives the threads that answered requests the time to stop, or the program would hang here
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
        loop.close()


if __name__ == "__main__":
    numbers = [int(a) for a in sys.argv[1:] if a != "--open"]
    main(*numbers[:1], show="--open" in sys.argv)
