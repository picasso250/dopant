from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from threading import Thread
import os, subprocess, tempfile, time, ssl, shutil
ROOT=Path(__file__).resolve().parents[2]
QI=ROOT/"build"/("dopant.exe" if os.name=="nt" else "dopant")
seen=[]
class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    def log_message(self,*a): pass
    def send(self, code, data, headers=None):
        self.send_response(code)
        self.send_header("Connection","close")
        self.send_header("Content-Length",str(len(data)))
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers()
        if self.command!="HEAD":
            try:self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError,ssl.SSLError):pass
    def do_HEAD(self): self.send(200,b"head")
    def do_POST(self):
        data=self.rfile.read(int(self.headers["Content-Length"]))
        seen.append(("POST",self.path,self.headers.get("Authorization"),data))
        self.send(201,data)
    def do_GET(self):
        seen.append(("GET",self.path))
        if self.path.startswith("/get"):
            self.send(200,self.path.encode(),{"X-Test":"hello"})
        elif self.path=="/chunk":
            self.send_response(200);self.send_header("Transfer-Encoding","chunked");self.end_headers()
            self.wfile.write(b"4\r\nWiki\r\n5\r\npedia\r\n0\r\n\r\n")
        elif self.path=="/redirect":self.send(302,b"",{"Location":"/must-not-visit"})
        elif self.path=="/missing":self.send(404,b"missing")
        elif self.path=="/large":self.send(200,b"x"*2000)
        elif self.path=="/slow":
            time.sleep(8);self.send(200,b"late")
        else:self.send(200,b"unexpected")

def build(src,exe,target):
    p=subprocess.run([str(QI),"build","--target",target,"-o",str(exe),str(src)],cwd=ROOT,capture_output=True,timeout=60)
    assert p.returncode==0,(p.stdout,p.stderr)
    return exe

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"build",prefix="httpclient-") as td:
        d=Path(td)
        source=ROOT/"tests/httpclient/client.dp"
        win=build(source,d/"client.exe","windows")
        lin=build(source,d/"client","linux")
        assert win.read_bytes()[:2]==b"MZ" and lin.read_bytes()[:4]==b"\x7fELF"
        if os.name!="nt":
            print("PASS HTTP client PE/ELF compilation; Windows backend only")
            return
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        server.daemon_threads=True
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            p=subprocess.run([str(win),f"http://127.0.0.1:{server.server_port}"],cwd=ROOT,capture_output=True,timeout=15)
            assert p.returncode==0 and p.stdout.strip()==b"HTTPCLIENT_OK",(p.returncode,p.stdout,p.stderr,seen)
            assert ("GET","/must-not-visit") not in seen,seen
            assert ("POST","/echo","Bearer mock-only","中文".encode()+b"\x00\xff") in seen,seen
            assert len(seen)==7,seen # HEAD intentionally not recorded
            print("PASS HTTP GET/query, binary POST/auth, dechunk, no redirects, 404, HEAD, size/timeout, URL/header guards")
        finally:server.shutdown();server.server_close()
        # No trust-store changes: test rejection of a local untrusted cert if openssl is installed.
        openssl=shutil.which("openssl")
        if openssl:
            cert=d/"cert.pem";key=d/"key.pem"
            subprocess.run([openssl,"req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=127.0.0.1","-addext","subjectAltName=IP:127.0.0.1","-keyout",str(key),"-out",str(cert)],capture_output=True,check=True,timeout=15)
            tls=ThreadingHTTPServer(("127.0.0.1",0),Handler)
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert,key)
            tls.socket=ctx.wrap_socket(tls.socket,server_side=True)
            Thread(target=tls.serve_forever,daemon=True).start()
            try:
                src=ROOT/"tests/httpclient/reject_cert.dp"
                exe=build(src,d/"reject.exe","windows")
                p=subprocess.run([str(exe),f"https://127.0.0.1:{tls.server_port}/"],cwd=ROOT,capture_output=True,timeout=15)
                assert p.returncode==0 and p.stdout.strip()==b"CERT_REJECTED",(p.returncode,p.stdout,p.stderr)
                print("PASS TLS untrusted-certificate rejection")
            finally:tls.shutdown();tls.server_close()
        else:print("SKIP TLS local negative test: openssl not installed")
if __name__=="__main__":main()
