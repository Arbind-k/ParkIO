"""Local WebKitGTK driver for exercising ParkIO with its actual HTTP server."""
import ctypes as C
import time,json
P=C.c_void_p
S=C.c_char_p
I=C.c_int
cb=C.CFUNCTYPE(None,P,P,P)
class Error(C.Structure):
    _fields_=[('domain',I),('code',I),('message',S)]
lib=C.CDLL('libwebkit2gtk-4.1.so.0')
def fn(name,restype,*args):
    f=getattr(lib,name)
    f.argtypes=list(args); f.restype=restype
    return f
gtk=fn('gtk_init',None,P,P)
gtk(None,None)
loop=fn('g_main_context_iteration',I,P,I)
def wait(sec):
    t=time.monotonic()+sec
    while time.monotonic()<t:
        while loop(None,False): pass
        time.sleep(.003)
def async_result(start,finish):
    reply=[]
    @cb
    def done(obj,result,_):
        error=P()
        val=finish(obj,result,C.byref(error))
        msg=C.cast(error,C.POINTER(Error)).contents.message.decode() if error else ''
        reply.append((val,msg))
    start(done)
    deadline=time.monotonic()+8
    while not reply:
        wait(.005)
        if time.monotonic()>deadline: raise TimeoutError('WebKit operation timed out')
    val,msg=reply[0]
    if msg:raise RuntimeError(msg)
    return val
class Web:
    def __init__(self,w=1440,h=900):
        self.win=fn('gtk_window_new',P,I)(0)
        fn('gtk_window_set_decorated',None,P,I)(self.win,0)
        fn('gtk_window_set_default_size',None,P,I,I)(self.win,w,h)
        self.web=fn('webkit_web_view_new',P)()
        settings=fn('webkit_web_view_get_settings',P,P)(self.web)
        fn('webkit_settings_set_enable_write_console_messages_to_stdout',None,P,I)(settings,1)
        fn('gtk_container_add',None,P,P)(self.win,self.web)
        fn('gtk_widget_show_all',None,P)(self.win)
        wait(.1)
    def goto(self,url='http://127.0.0.1:8061/'):
        fn('webkit_web_view_load_uri',None,P,S)(self.web,url.encode())
        wait(.05)
        for _ in range(600):
            if not fn('webkit_web_view_is_loading',I,P)(self.web):return
            wait(.02)
        raise TimeoutError('load')
    def js(self,script):
        code=('JSON.stringify(('+script+'))').encode()
        val=async_result(lambda done:fn('webkit_web_view_evaluate_javascript',None,P,S,C.c_long,S,S,P,cb,P)(self.web,code,-1,None,None,None,done,None),fn('webkit_web_view_evaluate_javascript_finish',P,P,P,P))
        result=fn('jsc_value_to_string',P,P)(val)
        raw=C.string_at(result).decode()
        fn('g_free',None,P)(result)
        fn('g_object_unref',None,P)(val)
        return json.loads(raw) if raw!='undefined' else None
    def until(self,script):
        for i in range(400):
            if self.js(script): return
            wait(.006)
        raise AssertionError([script,self.js('document.body.innerText.slice(0,600)')])
    def size(self,w,h):
        fn('gtk_window_resize',None,P,I,I)(self.win,w,h)
        wait(.17)
        assert self.js('[innerWidth,innerHeight]')==[w,h],self.js('[innerWidth,innerHeight]')
    def shot(self,name):
        wait(.14)
        snap=async_result(lambda done:fn('webkit_web_view_get_snapshot',None,P,I,I,P,cb,P)(self.web,0,0,None,done,None),fn('webkit_web_view_get_snapshot_finish',P,P,P,P))
        assert fn('cairo_surface_write_to_png',I,P,S)(snap,str(name).encode())==0
        fn('cairo_surface_destroy',None,P)(snap)
    def close(self):
        fn('gtk_widget_destroy',None,P)(self.win)
        wait(.05)

    def zoom(self, value):
        fn('webkit_web_view_set_zoom_level',None,P,C.c_double)(self.web,value)
        wait(.15)

    def pointer(self, x, y, dx=0, dy=0):
        """Dispatch real pointer input to the isolated test view."""
        libx = C.CDLL("libX11.so.6")
        libxt = C.CDLL("libXtst.so.6")
        libx.XOpenDisplay.restype=P
        d=P(libx.XOpenDisplay(None))
        assert d
        def flush():
            libx.XFlush(d)
            wait(.04)
        libxt.XTestFakeMotionEvent(d, -1, round(x), round(y), 0)
        flush()
        libxt.XTestFakeButtonEvent(d, 1, 1, 0)
        flush()
        if dx or dy:
            libxt.XTestFakeMotionEvent(d, -1, round(x+dx), round(y+dy), 0)
            flush()
        libxt.XTestFakeButtonEvent(d, 1, 0, 0)
        flush()
        libx.XCloseDisplay(d)
