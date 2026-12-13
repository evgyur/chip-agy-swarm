import curses as c
from unittest import TestCase
from unittest.mock import patch

from terminal_board import Board, wrap


class Fake:
    @staticmethod
    def read(sid):
        return "demo", [
            dict(id="demo",name="root",model="model",status="working",steps=1,
                 posts=[("2026-01-01T10:00:00Z","@review Check the patch")]),
            dict(id="worker",name="review",model="model",status="done",steps=3,
                 posts=[("2026-01-01T10:01:00Z","@root Checked")])]

    @staticmethod
    def recent():
        return ["demo","other"]


class Screen:
    def __init__(self, h, w):
        self.size = h,w

    def getmaxyx(self):
        return self.size

    def erase(self):
        self.text = []

    def addstr(self,y,x,text,style):
        assert y < self.size[0] and x < self.size[1]
        self.text.append(text)


class Views(TestCase):
    @patch("terminal_board.c.has_colors",return_value=False)
    def test_views(self, _):
        for h,w in ((24,80),(63,109),(16,60)):
            b = Board(Fake,"codex","demo")
            b.scr = Screen(h,w)
            b.refresh()
            def check(keys, word):
                for key in keys:
                    b.key(key)
                b.draw()
                self.assertIn(word, " ".join(b.scr.text))
            check("", "Posts")
            check("z","[zoom]")
            check("\x1b\t","Message")
            check("z","Checked")
            check("zo","review")
            check("\x1bp","All senders")
            check("jj\n","@review")
            check("a/patch\n","patch")
            check("a3","Graph")
            check("\x1bs","other")
            check("\x1b?","Keys")
            check("\x1b1z","Roster")
            check("0","Overview")
            check("2","Posts")
            check(" \n","Posts")
            b.key(c.KEY_UP)
            self.assertFalse(b.follow)
            b.key("f")
            self.assertTrue(b.follow)
            self.assertIsNone(b.key("c"))
            self.assertEqual(b.runtime,"codex")

    def test_width(self):
        self.assertEqual("".join(wrap("界"*74, 76)), "界"*74)

    def test_ambiguous(self):
        b = Board(Fake,"prime",None,True)
        b.refresh()
        self.assertEqual(b.modal,"Sessions")
        self.assertFalse(b.members)
        b.key("j")
        b.key("\n")
        self.assertEqual(b.sid,"other")
