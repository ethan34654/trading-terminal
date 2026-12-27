"""Runs the app for start.bat. The other way, python -m uvicorn backend.app:app, works too, but on Windows it can stop answering.

There uvicorn picks an event loop that closes its listening socket for good when a single connection breaks off while it
is being accepted, which browsers do now and then. The window then still looks fine, while the page only gets "Failed to
fetch". The selector loop skips such a connection and goes on.
"""
import asyncio
import sys

import uvicorn


def main(port=8000):
    # Without a line for every request, because Windows holds up a program that writes while text in its window is selected
    server = uvicorn.Server(uvicorn.Config("backend.app:app", host="127.0.0.1", port=port, access_log=False))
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
    main(*map(int, sys.argv[1:2]))
