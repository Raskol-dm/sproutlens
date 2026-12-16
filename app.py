"""Локальное приложение для одного пользователя."""

import json
import os
import threading
import webbrowser

from flask import Flask, Response, jsonify, request

from store import Knowledge, X


def create_app(path=None):
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.json.sort_keys = False
    app.config["MAX_CONTENT_LENGTH"] = 65536
    kb = Knowledge(path)
    lock = threading.RLock()

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/state")
    def state():
        with lock:
            return jsonify(kb.view())

    @app.post("/api")
    def command():
        if not request.is_json:
            return jsonify(error="JSON"), 415
        with lock:
            data = request.get_json()
            try:
                if data["op"] in [
                    "search",
                    "query",
                    "audit",
                    "backward",
                    "refs",
                    "preview",
                ]:
                    return jsonify(result=kb.read(data))
                kb.write(data)
                return jsonify(state=kb.view())
            except Exception as exc:
                return jsonify(error=str(exc) or "Проверьте значения полей"), 400

    @app.get("/export")
    def export():
        with lock:
            data = kb.view()
            records = [
                dict(
                    change=json.loads(str(kb.hist.value(e, X.entry))),
                    trace=json.loads(str(v)),
                )
                for e, v in kb.hist.subject_objects(X.trace)
            ]
            result = {k: data[k] for k in ["trace", "run", "last"]}
            result["history"] = sorted(records, key=lambda x: x["change"]["time"])
            return Response(
                json.dumps(result, ensure_ascii=False, indent=2),
                mimetype="application/json",
                headers={
                    "Content-Disposition": "attachment; filename=sproutlens-trace.json"
                },
            )

    return app


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5050"))
    app = create_app(os.getenv("SPROUT_DB"))
    if not os.getenv("NO_BROWSER"):
        threading.Timer(1, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    app.run(host="127.0.0.1", port=port, debug=False)
