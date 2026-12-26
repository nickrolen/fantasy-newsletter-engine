"""NB3 (12-25): the hub's HTML with the managers' names plain again, for a test about anything but their color:
names.paint's <span class="v2-mgr ..."> round a name (and the plain <span> it puts round a row's whole text) taken
out. The color is tests/test_nb3_names.py's."""
import re

_ROW = re.compile(r'(<(?:span|a) class="(?:v2-bchip|v2-hm-swing)[^>]*>)<span>((?:[^<]|<span class="v2-mgr [^>]*>[^<]*</span>)*)</span>')
_NAME = re.compile(r'<span class="v2-mgr [^>]*>([^<]*)</span>')


def plain(h: str) -> str:
    return _NAME.sub(r"\1", _ROW.sub(r"\1\2", h))
