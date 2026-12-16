"""A minimal git LFS server on loopback, over HTTPS as git-annex requires."""

from __future__ import annotations

import base64
import json
import os
import ssl
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _reply(self, body: bytes = b""):
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.git-lfs+json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> bytes:
        return self.rfile.read(int(self.headers["Content-Length"]))

    def _authorized(self) -> bool:
        """Basic authentication with the server's token, if it has one."""
        # object URLs are handed out by the authenticated API, as real servers sign them
        if self.server.token is None or self.path.startswith("/objects/"):
            return True
        scheme, _, value = self.headers.get("Authorization", "").partition(" ")
        if scheme == "Bearer" and value == self.server.token:
            return True
        if scheme == "Basic" and base64.b64decode(value).decode().endswith(
                f":{self.server.token}"):
            return True
        if self.headers.get("Content-Length"):
            self._body()
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="lfs"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def _git(self, body: bytes = b""):
        """git's smart HTTP protocol, for the repositories under ``server.repos``."""
        path, _, query = self.path.partition("?")
        env = {**os.environ, "GIT_PROJECT_ROOT": str(self.server.repos),
               "GIT_HTTP_EXPORT_ALL": "1", "PATH_INFO": path, "QUERY_STRING": query,
               "REQUEST_METHOD": self.command, "REMOTE_USER": "faire",
               "CONTENT_TYPE": self.headers.get("Content-Type", ""),
               "CONTENT_LENGTH": str(len(body)),
               "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding", ""),
               "GIT_PROTOCOL": self.headers.get("Git-Protocol", "")}
        out = subprocess.run(["git", "http-backend"], input=body, env=env,
                             capture_output=True, check=True).stdout
        head, _, payload = out.partition(b"\r\n\r\n")
        headers = dict(line.split(": ", 1) for line in head.decode().split("\r\n"))
        self.send_response(int(headers.pop("Status", "200").split()[0]))
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _chunked_body(self) -> bytes:
        if self.headers.get("Transfer-Encoding") != "chunked":
            return self._body()
        body = b""
        while size := int(self.rfile.readline(), 16):
            body += self.rfile.read(size)
            self.rfile.readline()
        self.rfile.readline()
        return body

    def _status(self, code: int):
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _bare(self, path: str) -> Path:
        return self.server.repos / path

    def _create(self, body: dict):
        bare = self._bare(f"datasets/{body['organization']}/{body['name']}")
        if bare.exists():
            return self._status(409)
        group = body.get("resourceGroupId")
        if group and group not in self.server.groups:
            return self._status(400)  # unknown group, or a plan without resource groups
        create_repository(bare)
        self.server.created.append((bare.name, body["private"]))
        self.server.group_of[bare.name] = group
        self._status(200)

    def do_POST(self):
        if not self._authorized():
            return
        if self.path == "/api/repos/create":
            return self._create(json.loads(self._body()))
        if self.path.endswith(("/git-upload-pack", "/git-receive-pack")):
            return self._git(self._chunked_body())
        request = json.loads(self._body())
        base = f"https://{self.headers['Host']}/objects/"
        objects = []
        for obj in request["objects"]:
            held = (self.server.store / obj["oid"]).exists()
            reply = {"oid": obj["oid"], "size": obj["size"]}
            if request["operation"] == "upload" and not held:
                reply["actions"] = {"upload": {"href": base + obj["oid"]}}
            elif request["operation"] == "download":
                if held:
                    reply["actions"] = {"download": {"href": base + obj["oid"]}}
                else:
                    reply["error"] = {"code": 404, "message": "not found"}
            objects.append(reply)
        self._reply(json.dumps({"transfer": "basic", "objects": objects}).encode())

    def do_PUT(self):
        if not self._authorized():
            return
        (self.server.store / self.path.rsplit("/", 1)[1]).write_bytes(self._body())
        self._reply()

    def do_GET(self):
        if not self._authorized():
            return
        if self.path.startswith("/api/datasets/"):
            return self._status(200 if self._bare(self.path[5:]).exists() else 404)
        if "/info/refs" in self.path:
            return self._git()
        self._reply((self.server.store / self.path.rsplit("/", 1)[1]).read_bytes())


def create_repository(bare: Path) -> None:
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    subprocess.run(["git", "-C", str(bare), "config", "http.receivepack", "true"], check=True)


def serve(root: Path, token: str | None = None) -> tuple[ThreadingHTTPServer, str, Path]:
    """Start a server storing under ``root``: (server, repository URL, its certificate).

    Git history is served for the bare repositories in ``server.repos``; with ``token``,
    every request needs it."""
    cert, key = root / "cert.pem", root / "key.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
         "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
         "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.store = root / "store"
    server.store.mkdir()
    server.token, server.repos = token, root / "repos"
    server.repos.mkdir()
    server.groups = set()  # the resource groups the organisation has
    server.group_of = {}  # repository name -> group it was created in
    server.created = []  # (name, private) of the repositories created through the API
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"https://localhost:{server.server_port}/repo.git", cert
