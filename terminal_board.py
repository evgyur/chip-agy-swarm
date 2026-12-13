"""Keyboard-driven Swarm TUI. The adapter is fixed for the lifetime of a board."""
import curses as c
from datetime import datetime
import re
import sqlite3
import time
import unicodedata

# Half-block pixel rows, two per terminal line.
BEE = """
AAAABAAAAAAAAAAA
AABABABCAAAAAAAA
AADEFEDGCHIJJAAA
AACKLLMNGIIIJJAA
ACKLLKMNGGOGHAAA
CKKPQKROGGOGCHAA
HGGQQGGOGGOCCHHH
HSTGGGGOGGQCCHAA
AHGGGGOQCCQCHAAA
AAHCCCQQCQQHAAAA
AAAHHHQCHHHAAAAA
AAAAAAHHAAAAAAAA
""".split()
INK = dict(zip("ABCDEFGHIJKLMNOPQRST",
               [-1,223,130,172,221,167,185,94,103,109,222,230,239,239,235,231,234,222,215,216]))
FG, BLUE, SKY, GREEN, VIOLET, DIM, RED = 146, 111, 110, 149, 141, 103, 210
STATUS = {"working": ("● working", GREEN), "idle": ("○ waiting", SKY),
          "done": ("✓ done", SKY), "failed": ("× failed", RED)}
PANES = ["Overview", "Roster", "Posts", "Message"]
ERRORS = (OSError, ValueError, sqlite3.Error)
UP, DOWN = (c.KEY_UP, "k"), (c.KEY_DOWN, "j")


def width(ch):
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in "WF" else 1


def fit(value, limit):
    text = "".join(ch if ch.isprintable() else " " for ch in str(value))
    used = 0
    for i, ch in enumerate(text):
        used += width(ch)
        if used > limit:
            return text[:max(0, i-1)]+"…" if limit else ""
    return text


def wrap(text, cols):
    for line in text.split("\n"):
        start = used = 0
        for i, ch in enumerate(line):
            if used + width(ch) > cols:
                yield line[start:i]
                start, used = i, 0
            used += width(ch)
        yield line[start:]


def stamp(ts):
    try:
        dt = datetime.fromisoformat(ts).astimezone()
        seconds = max(0, int(time.time()-dt.timestamp()))
        age = f"{seconds}s" if seconds < 60 else f"{seconds//60}m" if seconds < 3600 else f"{seconds//3600}h"
        return dt.strftime("%H:%M:%S"), age+" ago"
    except (ValueError, TypeError):
        return "--:--:--", ""


def label(name):
    return "coordinator" if name == "root" else name


class Board:
    def __init__(self, adapter, runtime, sid, choose=False):
        self.adapter, self.runtime, self.sid = adapter, runtime, sid
        self.choose = choose
        self.colors = {}
        self.reset()

    def reset(self):
        self.focus = 2
        self.detail, self.follow = True, True
        self.expanded = self.zoom = False
        self.modal = self.filter = None
        self.query = self.error = ""
        self.members, self.posts, self.rows = [], [], []
        self.idx = self.person = self.offset = self.cursor = 0
        self.next_read = 0
        self.anchor = None

    def refresh(self):
        self.next_read = time.monotonic()+2
        try:
            if self.choose:
                options = self.adapter.recent()
                if len(options) != 1:
                    self.options = options
                    self.modal = "Sessions"
                    self.error = "" if options else "Waiting for a saved session…"
                    return
                self.sid, self.choose = options[0], False
            self.sid, self.members = self.adapter.read(self.sid)
            self.error = ""
            if self.modal=="Sessions" and not self.options:
                self.modal = None
        except ERRORS as exc:
            self.error = str(exc)
            return
        self.posts = sorted((ts, m["name"], text) for m in self.members for ts, text in m["posts"])
        self.person = min(self.person, max(0, len(self.members)-1))
        self.select_rows()

    def select_rows(self):
        self.rows = [(i, *p) for i, p in enumerate(self.posts, 1)
                     if (not self.filter or p[1] == self.filter)
                     and self.query.casefold() in (p[1]+" "+p[2]).casefold()]
        if self.follow:
            self.idx = max(0, len(self.rows)-1)
        elif self.anchor:
            self.idx = next((i for i, p in enumerate(self.rows) if p[1:] == self.anchor),
                            min(self.idx, max(0, len(self.rows)-1)))
        if not self.rows and self.focus == 3:
            self.focus, self.zoom = 2, False
        if self.rows and self.anchor != self.rows[self.idx][1:]:
            self.offset = 0
            self.anchor = self.rows[self.idx][1:]

    def ink(self, fg, bg=-1):
        if not c.has_colors():
            return 0
        if c.COLORS < 256:
            fg, bg = {GREEN:2, SKY:6, BLUE:6, RED:1, VIOLET:5}.get(fg, 7), -1
        if (fg,bg) not in self.colors:
            n = len(self.colors)+1
            if n >= c.COLOR_PAIRS:
                return 0
            c.init_pair(n, fg, bg)
            self.colors[fg,bg] = c.color_pair(n)
        return self.colors[fg,bg]

    def put(self, y, x, text, color=FG, bold=False, size=None, bg=-1):
        if not (0 <= y < self.h and 0 <= x < self.w-1):
            return
        n = min(self.w-x-1, size if size is not None else self.w)
        if n <= 0:
            return
        try:
            self.scr.addstr(y, x, fit(text, n), self.ink(color,bg) | (c.A_BOLD if bold else 0))
        except c.error:
            pass  # resize during a frame

    def rule(self, y):
        self.put(y, 1, "─"*(self.w-2), DIM)

    def header(self):
        bee = self.h >= 32 and self.w >= 72 and not self.zoom and not self.modal
        y, x = (3,20) if bee else (0,1)
        if bee:
            for j in range(6):
                for i, (a,b) in enumerate(zip(BEE[2*j], BEE[2*j+1])):
                    if a != "A" or b != "A":
                        self.put(j, 2+i, "▀", INK[a], bg=INK[b])
        self.put(y, x, "Swarm board", BLUE, True)
        title = self.runtime.upper()+" · "+(self.sid or "sessions")
        suffix = f" · {len(self.posts)} posts · "
        status = "[follow: on]" if self.follow else "[follow: off]"
        end = self.w-len(status)-2
        self.put(y, x+12, title, FG, True, end-len(suffix)-x-12)
        self.put(y, end-len(suffix), suffix)
        self.put(y, end, status, GREEN if self.follow else DIM, True)
        return 6 if bee else 1

    def section(self, y, i, note):
        self.rule(y)
        title = PANES[i]
        self.put(y+1, 1, title, BLUE if self.focus == i else FG, True)
        self.put(y+1, 1+len(title), " · "+note+("  [zoom]" if self.zoom else ""), SKY)

    def overview(self, y, n):
        workers = self.members[1:]
        done = sum(m["status"] == "done" for m in workers)
        self.section(y, 0, f"{done} of {len(workers)} workers done")
        if n:
            active = [label(m["name"]) for m in self.members if m["status"] == "working"]
            count = round(10*done/max(1,len(workers)))
            self.put(y+2, 3, "● Workers", BLUE, True)
            self.put(y+2, 15, "■"*count, GREEN)
            self.put(y+2, 15+count, "■"*(10-count), DIM)
            self.put(y+2, 27, f"{done}/{len(workers)}", SKY)
            self.put(y+2, 35, ", ".join(active)+" working" if active else "No active agents", VIOLET)
        if n > 1:
            failed = [m["name"] for m in workers if m["status"] == "failed"]
            self.put(y+3, 3, "Failed · "+", ".join(failed) if failed else
                     (self.posts[-1][2] if self.posts else "Waiting for posts…"), RED if failed else SKY)
        for i,m in enumerate(workers[:max(0,n-2)]):
            self.put(y+4+i, 3, f"{m['name']}  ·  {m['status']}  ·  {m['steps']} steps  ·  {len(m['posts'])} posts")

    def roster(self, y, n):
        waiting = sum(m["status"]=="idle" for m in self.members)
        self.section(y, 1, f"{len(self.members)} members, {waiting} waiting")
        start = max(0, min(self.person-n//2, len(self.members)-n))
        model = min(32,self.w//3)
        state = min(56,self.w-14,model+self.w//4)
        for j,m in enumerate(self.members[start:start+n]):
            row = y+2+j
            sel = self.focus==1 and self.person==start+j
            self.put(row, 1, "› 🐝 " if sel else "  🐝 ", BLUE)
            self.put(row, 6, label(m["name"]), BLUE if sel else FG, sel, model-7)
            self.put(row, model, m["model"] or "—", SKY, False, state-model-1)
            status,color = STATUS[m["status"]]
            self.put(row, state, status, color, m["status"]=="working")
            if m["posts"]:
                self.put(row, state+12, "posted "+stamp(m["posts"][-1][0])[1], SKY)

    def feed(self,y,n):
        stride = 3 if self.expanded and n>=3 else 1
        count = max(1,n//stride)
        start = max(0,min(self.idx-count//2,len(self.rows)-count))
        end = min(len(self.rows),start+count)
        info = f"{len(self.rows)} total · rows {start+1 if end else 0}–{end} of {len(self.rows)}"
        if self.filter:
            info += " · @"+label(self.filter)
        if self.query:
            info += " · /"+self.query
        if not self.follow and self.rows:
            info += f" · {len(self.rows)-self.idx-1} newer"
        self.section(y, 2, info)
        if not self.rows:
            self.put(y+2, 3, "No matches" if self.posts else "Waiting for posts…", DIM)
        x = min(38,max(20,self.w//3))
        for j,(seq,ts,name,msg) in enumerate(self.rows[start:end]):
            row = y+2+j*stride
            sel = start+j == self.idx
            color = BLUE if sel else FG
            self.put(row, 1, ("> " if sel else "  ")+f"#{seq:<4} {stamp(ts)[0][:5]}", color, True)
            self.put(row, 15, label(name), color, True, x-16)
            msg = msg.replace("@root ", "@coordinator ")
            bodies = [msg] if stride == 1 else wrap(msg,self.w-x-2)
            for line,body in zip(range(stride), bodies):
                self.rich(row+line,x,body)

    def rich(self,y,x,text):
        for part in re.split(r"(@[\w./-]+)",fit(text,self.w-x-1)):
            self.put(y,x,part,VIOLET if part.startswith("@") else SKY)
            x += sum(map(width,part))

    def message(self,y,n):
        if not self.rows:
            return
        seq,ts,name,msg = self.rows[self.idx]
        lines = list(wrap(msg,self.w-5))
        self.limit = max(0,len(lines)-n)
        self.offset = max(0,min(self.offset,self.limit))
        self.section(y,3,f"#{seq} {label(name)} · {stamp(ts)[0]} · lines {self.offset+1}–{min(self.offset+n,len(lines))} of {len(lines)}")
        for i,line in enumerate(lines[self.offset:self.offset+n]):
            self.rich(y+2+i,3,line)

    def overlay(self,y,n):
        title = self.modal
        if title == "Member":
            m = self.members[self.person]
            title = "🐝 "+label(m["name"])
            rows = [m["model"]+" · "+m["status"], m["id"],
                    f"{m['steps']} steps · {len(m['posts'])} posts", ""]
            for ts,msg in reversed(m["posts"]):
                rows.append(stamp(ts)[0]+"  "+stamp(ts)[1])
                rows.extend(wrap(msg,self.w-5))
                rows.append("")
        elif title == "Graph":
            rows = []
            for i,m in enumerate(self.members):
                rows.append(("◆ " if not i else "└── " if i==len(self.members)-1 else "├── ")+
                            label(m["name"])+"  ·  "+m["status"])
                for other in self.members:
                    name = other["name"]
                    hits = sum(bool(re.search("@"+re.escape(name)+r"(?![\w-])", msg))
                               for _,msg in m["posts"])
                    if hits:
                        rows.append(f"      → {label(name)} ×{hits}")
        elif title == "Keys":
            rows = ["Tab / Shift+Tab    Switch pane", "↑ ↓ / j k          Move or scroll",
                    "← →                Previous / next post", "PgUp PgDn          Page",
                    "Home End           First / last", "Enter              Show / hide message",
                    "Space              Expand / collapse posts", "z                  Zoom focused pane",
                    "p                  Filter by sender", "/                  Search posts",
                    "a                  Clear filters", "o                  Open member and history",
                    "f                  Toggle follow", "s                  Choose session",
                    "0 1 2 3            Overview / Roster / Posts / Graph",
                    "Esc                Back to chat or previous view", "q                  Close"]
        elif title == "Search":
            rows = ["/ "+self.query+"▏", "Enter to apply · Esc to cancel"]
        else:
            rows = self.options
        self.rule(y)
        self.put(y+1,1,title,BLUE,True)
        count = max(1,n-2)
        self.cursor = max(0,min(self.cursor,len(rows)-1))
        start = min(self.cursor, max(0,len(rows)-count))
        if self.modal in ("Sessions","Filter"):
            start = max(0,min(self.cursor-count//2,len(rows)-count))
        for i,row in enumerate(rows[start:start+count],start):
            sel = self.modal in ("Sessions","Filter") and i==self.cursor
            self.put(y+2+i-start,1,("› " if sel else "  ")+row,GREEN if sel else SKY,sel)

    def draw(self):
        self.h,self.w = self.scr.getmaxyx()
        self.scr.erase()
        if self.h < 12 or self.w < 44:
            self.put(0,0,"Resize to 44×12 · q quit")
            return
        y = self.header()
        room = self.h-y-3
        panes = [self.overview,self.roster,self.feed,self.message]
        if self.modal:
            self.overlay(y,room)
        elif self.zoom or room < 13:
            panes[self.focus](y,room-2)
        else:
            ov = 2 if room >= 21 else 1
            roster = min(len(self.members),max(1,(room-8-ov)//3))
            rest = room-ov-roster-6
            msg = min(9,max(1,(rest-2)//3)) if self.detail and self.rows else 0
            feed = rest-(msg+2 if msg else 0)
            for i,lines in enumerate([ov,roster,feed,msg]):
                if lines:
                    panes[i](y,lines)
                    y += lines+2
        self.rule(self.h-3)
        info = "Waiting for posts…"
        if self.rows:
            seq,ts,name,_ = self.rows[self.idx]
            when,age = stamp(ts)
            info = f"Post {self.idx+1}/{len(self.rows)} (seq #{seq} by {label(name)} at {when}, {age})"
        self.put(self.h-2,1,self.error or info,RED if self.error else SKY)
        hints = "tab pane · enter message · space expand · p filter · o open · f follow · z zoom · ? keys · esc back"
        if self.modal:
            hints = "↑↓ move · enter select · esc back" if self.modal in ("Sessions","Filter") else "↑↓ scroll · esc back"
        elif self.w < 99:
            hints = "tab pane · z zoom · ? keys · esc back"
        self.put(self.h-1,1,hints,BLUE)

    def move(self,key):
        if key in UP or key==c.KEY_LEFT:
            return -1
        if key in DOWN or key==c.KEY_RIGHT:
            return 1
        return {c.KEY_PPAGE:-max(1,self.h//3),c.KEY_NPAGE:max(1,self.h//3),
                c.KEY_HOME:-10**9,c.KEY_END:10**9}.get(key,0)

    def modal_key(self,k):
        if self.modal=="Search":
            if k=="\x1b":
                self.query = self.old_query
            elif k in (c.KEY_BACKSPACE,"\x7f","\b"):
                self.query = self.query[:-1]
                return
            elif isinstance(k,str) and k.isprintable():
                self.query += k
                return
            elif k not in ("\n","\r"):
                return
            self.modal = None
            self.follow = True
            self.select_rows()
            return
        if k in ("\x1b","q"):
            if self.choose:
                return False
            self.modal = None
        elif k in ("\n","\r") and self.modal in ("Sessions","Filter") and self.options:
            if self.modal=="Sessions":
                self.sid = self.options[self.cursor]
                self.choose = False
                self.reset()
            else:
                self.filter = self.members[self.cursor-1]["name"] if self.cursor else None
                self.modal = None
                self.follow = True
                self.focus = 2
                self.select_rows()
        else:
            self.cursor += self.move(k)

    def key(self,k):
        if self.modal:
            return self.modal_key(k)
        delta = self.move(k)
        if k=="q":
            return False
        if k=="\x1b":
            if self.zoom:
                self.zoom = False
            elif self.filter or self.query:
                self.key("a")
            else:
                return False
        elif k in ("0","1","2"):
            self.focus = int(k)
        elif k in ("\t",c.KEY_BTAB):
            count = 4 if self.detail and self.rows else 3
            self.focus = (self.focus+(1 if k=="\t" else -1))%count
        elif k in ("\n","\r"):
            self.detail = not self.detail
            if self.focus==3 or self.zoom:
                self.focus = 2 if not self.detail or not self.rows else 3
        elif k=="z":
            self.zoom = not self.zoom
        elif k==" ":
            self.expanded = not self.expanded
        elif k=="f":
            self.follow = not self.follow
            self.select_rows()
        elif k=="a":
            self.query,self.filter,self.follow = "",None,True
            self.select_rows()
        elif k=="/":
            self.old_query,self.query,self.modal = self.query,"","Search"
        elif k=="p":
            self.options = ["All senders"]+[label(m["name"]) for m in self.members]
            self.modal,self.cursor = "Filter",0
        elif k=="s":
            try:
                self.options = self.adapter.recent()
                self.modal,self.cursor = "Sessions",0
            except ERRORS as exc:
                self.error = str(exc)
        elif k in ("?","3"):
            self.modal,self.cursor = ("Keys" if k=="?" else "Graph"),0
        elif k=="o" and self.members:
            if self.focus!=1 and self.rows:
                self.person = next(i for i,m in enumerate(self.members) if m["name"]==self.rows[self.idx][2])
            self.modal,self.cursor = "Member",0
        elif delta:
            if self.focus==1 and k not in (c.KEY_LEFT,c.KEY_RIGHT):
                self.person = max(0,min(self.person+delta,len(self.members)-1))
            elif self.focus==3 and k not in (c.KEY_LEFT,c.KEY_RIGHT):
                self.offset = max(0,self.offset+delta)
            elif self.rows:
                self.idx = max(0,min(self.idx+delta,len(self.rows)-1))
                self.anchor = self.rows[self.idx][1:]
                self.follow = self.idx==len(self.rows)-1
                self.offset = 0

    def run(self,scr):
        self.scr = scr
        c.curs_set(0)
        c.set_escdelay(30)
        if c.has_colors():
            c.use_default_colors()
        scr.timeout(700)
        while True:
            if time.monotonic() >= self.next_read:
                self.refresh()
            self.draw()
            scr.refresh()
            try:
                k = scr.get_wch()
            except c.error:
                continue
            if self.key(k) is False:
                break
