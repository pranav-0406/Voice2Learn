"""Private fixture for guided.mjs. A fresh in-memory app on its own loopback port."""
import os
import socket
import sys
import threading

import httpx
import uvicorn


def no_model(request):
    raise AssertionError("This journey must not call the language model")


class NoMicrophone:
    def reset(self):
        pass

    def __call__(self, samples):
        raise AssertionError("Unexpected microphone input")


class NoSpeech:
    def prepare(self, *args):
        raise AssertionError("Keyboard mode requested speech")


def serve():
    # Bind before announcing the address. Never fall back to an existing app.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        os.environ["V2L_PORT"] = str(port)
        from server import main

        class OfflineMind(main.Mind):
            async def ask_json(self, messages, form, **kwargs):
                if "kind" in form["properties"]:
                    return {"kind": "fine"}  # second safety opinion on the fixture name
                raise AssertionError("Unexpected model call")

        main.SpeechDetector, main.Voice = NoMicrophone, NoSpeech
        client = httpx.AsyncClient(transport=httpx.MockTransport(no_model), base_url="http://fixture")
        app = main.create_app(database=":memory:", warm=False, mind=OfflineMind(client))
        app.state.ready.update(understanding="ready", voice="ready", hearing="ready")
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))

        def stop_on_eof():
            sys.stdin.buffer.read()
            server.should_exit = True

        threading.Thread(target=stop_on_eof, daemon=True).start()
        listener.listen()
        print(port, flush=True)
        server.run(sockets=[listener])


if __name__ == "__main__":
    serve()
