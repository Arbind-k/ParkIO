"""Optional local OCR smoke test. A typeset test string is not a real street sign."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
import subprocess
from backend.search import Engine
from backend.server import make_server

phrase = "NO PARKING"
pixels = subprocess.check_output(["convert", "-size", "840x200", "xc:white", "-font",
    "DejaVu-Sans-Bold", "-pointsize", "86", "-fill", "black", "-gravity", "center",
    "-annotate", "0", phrase, "-depth", "8", "gray:-"])
with make_server(Engine(),port=0,sign_ocr=True) as server, ThreadPoolExecutor(max_workers=1) as pool:
    pool.submit(server.serve_forever)
    try:
        conn=HTTPConnection("127.0.0.1",server.server_port,timeout=15)
        conn.request("POST","/api/sign",pixels,{"Content-Type":"application/octet-stream",
                                                "X-Width":"840","X-Height":"200"})
        reply=conn.getresponse()
        result=json.load(reply)
        print(reply.status,result)
        assert reply.status==200 and result["text"]==phrase
    finally:
        server.shutdown()
