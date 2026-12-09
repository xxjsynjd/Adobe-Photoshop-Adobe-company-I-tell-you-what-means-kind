import sys,time
sys.path.insert(0,'.')
import psdstudio as S, psdoptions as OPT
def log(s):
    open('/data/data/com.termux/files/home/tb.log','a').write(s+"\n")
op=OPT.TitleBar._press; om=OPT.TitleBar._drag_move
def p(self,e):
    try: st=self.studio.state()
    except Exception as ex: st=repr(ex)
    log(f"press root=({e.x_root},{e.y_root}) state={st} maxed={self._maxed}")
    return op(self,e)
def m(self,e):
    log(f"move root=({e.x_root},{e.y_root}) drag={self._drag}")
    return om(self,e)
OPT.TitleBar._press=p; OPT.TitleBar._drag_move=m
app=S.Studio(); app.geometry("700x500+700+300"); app.update(); log("ready geo="+app.geometry()); app.mainloop()
