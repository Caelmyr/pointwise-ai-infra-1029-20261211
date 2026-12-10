from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .contracts import encode, headers, parse_content
from .routes import Console


class Protocol(BaseHTTPRequestHandler):
    def __init__(self,*args,console,**kwargs):
        self.console = console
        super().__init__(*args,**kwargs)

    def do_GET(self):
        self.write(*self.console.act('GET',self.path,{}))

    def do_POST(self):
        try:
            request = parse_content(self.rfile,self.headers.get('Content-Length'))
        except (ValueError,UnicodeError) as exc:
            self.write(400,{'status':'body','detail':str(exc)})
            return
        self.write(*self.console.act('POST',self.path,request))

    def write(self,status,result):
        encoded = encode(result)
        self.send_response(status)
        for key,value in headers(status,result,encoded).items():
            self.send_header(key,value)
        self.end_headers()
        self.wfile.write(encoded)


def serve(path,port,bind):
    endpoint = partial(Protocol,console=Console(path))
    with ThreadingHTTPServer((bind,port),endpoint) as service:
        service.serve_forever()
