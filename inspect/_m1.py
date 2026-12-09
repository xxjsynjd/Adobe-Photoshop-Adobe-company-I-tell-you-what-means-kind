import sys,time
sys.path.insert(0,'.')
import psdstudio as S
app=S.Studio(); app.geometry("900x700+100+80"); app.update(); time.sleep(.6)
tb=app.titlebar
print("before", app.geometry(), app.state(), tb._maxed, tb._norm, flush=True)
tb._toggle_max(); app.update(); time.sleep(.6)
print("max", app.geometry(), app.state(), tb._maxed, tb._norm, flush=True)
tb._toggle_max(); app.update(); time.sleep(.6)
print("restore", app.geometry(), app.state(), tb._maxed, tb._norm, flush=True)
app.after(200, app.quit); app.mainloop()
