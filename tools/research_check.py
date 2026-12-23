#!/usr/bin/env python3
"""Source check for a research answer (standard library only, writes no file).

  research_check.py --answer <file>

It reads each source of the answer again and looks for the quote and the version. It
proves that both are on the page, not that the quote supports the claim: read that.

The answer file (UTF-8):

  Q1: <the question>
  - claim: <one sentence>
    label: fetched | snippet
    url: https://docs.example.org/tool/1.25/flags
    version: <version or date as the page writes it> | undated
    quote: <text copied from the page, on one line, 12 characters or more>
    kind: absent          (optional: the claim says that something is not there)
  Q2: <the question>
  not verified: <why>

A page is read only for a `fetched` claim with all fields: https, port 443, a host name
whose addresses are all public, no proxy, redirects only on the same host (5 at most),
2,000,000 bytes and 20 seconds at most. A URL with a space, a backslash, a non-ASCII
character or a `.` or `..` path part is refused; write it percent-encoded, without dots.
A page that is too short, needs a script, or is a login or consent page is not judged.
Any page whose title or first heading names cookies or consent counts as a consent page.
The text of `title` and `noscript` is page text; `script`, `style`, `template` and
comments are not.

Output: `Q<n>.<m> pass|not verified|not checked|lead only: <reason>` for each claim, then
`Q<n> pass|not verified|not checked` for each question. Page text is never printed.

Exit codes: 0 every question passes, 1 a question is not verified, 2 none of those but
one is not checked; also 2 for a usage error, an answer file that cannot be judged, an
unexpected error, or a line that cannot be written.
"""
import argparse
import collections
import html
import http.client
import ipaddress
import os
import re
import socket
import ssl
import stat
import sys
import threading
import time
from urllib.parse import unquote, urljoin, urlsplit

PASS, NOT_VERIFIED, NOT_CHECKED, LEAD = "pass", "not verified", "not checked", "lead only"

# The answer file
QUESTION = re.compile(r"Q([0-9]+): +\S.*")
CLAIM = re.compile(r"- claim:(?:[ \t](.*))?")
FIELD = re.compile(r"[ \t]+(label|url|version|quote|kind):(?:[ \t](.*))?")
OPEN_END = re.compile(r"not verified: +\S.*")
MIN_QUOTE = 12
# The open must not wait for a writer (a FIFO) or take a terminal, as in tools/focus_check.py.
OPEN_FLAGS = os.O_RDONLY | (os.O_NONBLOCK | os.O_NOCTTY if os.name != "nt" else 0)

# Reading
MAX_BYTES = 2000000
SECONDS = 20
MAX_REDIRECTS = 5
HEADERS = {"User-Agent": "source-check/1.0", "Accept": "text/html, text/plain, */*;q=0.5",
           "Accept-Encoding": "identity"}
URL_TEXT = re.compile(r"[!-\[\]-~]+")      # printable ASCII without the space and the backslash
LABEL = r"[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?"
# A host name (its last part starts with a letter, so an IP address is none) and port 443 or none.
NETLOC = re.compile(r"((?:%s\.)*(?=[A-Za-z])%s)(?::(?:443)?)?" % (LABEL, LABEL))
# IPv6 ranges that carry an IPv4 address (mapped, 6to4, Teredo, NAT64 twice), and the old site-local range.
REFUSED_V6 = [ipaddress.ip_network(net) for net in
              ("::ffff:0:0/96", "2002::/16", "2001::/32", "64:ff9b::/96", "64:ff9b:1::/48", "fec0::/10")]
HTML_TYPES = ("text/html", "application/xhtml+xml")
TEXT_TYPES = ("text/plain", "text/markdown", "text/x-markdown", "application/json")

# Each charset name that a declaration may use, and the codec that reads it.
CODECS = {"utf-8": "utf-8", "utf8": "utf-8", "us-ascii": "ascii", "ascii": "ascii", "iso-8859-15": "iso-8859-15",
          "iso-8859-1": "cp1252", "latin-1": "cp1252", "latin1": "cp1252", "windows-1252": "cp1252", "cp1252": "cp1252"}
BAD_CHARSET = "bad charset declaration"
PREFIXED = "names with a prefix are not read"

# Judging a page
MIN_VISIBLE = 200
MIN_VISIBLE_SCRIPT = 1000
NEEDS_SCRIPT = re.compile(
    r"\b(?:enable|turn on|activate|requires) javascript\b"
    r"|\bjavascript (?:(?:is )?(?:required|disabled)|is needed|(?:is not|must be|needs to be) enabled)\b",
    re.IGNORECASE)
LOGIN = re.compile(r"sign[ -]in|log[ -]?in", re.IGNORECASE)
LOGIN_PARTS = ("login", "signin", "sign-in", "sso", "auth")
CONSENT = re.compile(
    r"\bconsent\b|\bcookies?\b|\bbefore you continue\b|\bprivacy (?:choices|preferences|settings|options)\b"
    r"|\b(?:value|respect|care about) your privacy\b", re.IGNORECASE)

# HTML: a tag or attribute name is compared without regard to case in ASCII only, as a browser does.
WS = " \t\n\r\f"
ASCII_LOWER = {code: code + 32 for code in range(ord("A"), ord("Z") + 1)}
TAG_NAME = re.compile(r"[A-Za-z][^%s/>]*" % WS)
XML_TAG_NAME = re.compile(r"(?:[A-Za-z_]|[^\x00-\x7f])[^%s/>]*" % WS)      # an XML name may start with more than a letter
PREFIXED_TAG = re.compile(r"<[^%s<>/:!?]*:" % WS)
TAG_GAP = re.compile(r"[%s/]*" % WS)
ATTRIBUTE = re.compile(
    r"(=?[^{0}/>=]*)(?:[{0}]*=[{0}]*(?:\"([^\"]*)\"|'([^']*)'|(?![{0}\"'])([^{0}>]*)))?".format(WS))
OPEN_QUOTE = re.compile("[%s]*=" % WS)
COMMENT_END = re.compile(r"--!?>")
# In XHTML an end tag in a CDATA section, a comment or a processing instruction is none.
XML_HIDDEN = r"<!\[CDATA\[.*?(?:\]\]>|\Z)|<!--.*?(?:-->|\Z)|<\?.*?(?:\?>|\Z)|"
XML_HIDDEN_PART = re.compile(XML_HIDDEN[:-1], re.DOTALL)
# An XHTML doctype with no subset; a `>` in a quoted part does not end it.
XML_DOCTYPE = re.compile(r"<!DOCTYPE[^\"'\[>]*(?:(?:\"[^\"]*\"|'[^']*')[^\"'\[>]*)*>")
RAW_TAGS = ("script", "style")
RAW_TEXT_TAGS = ("title", "textarea")      # character references count in these, tags do not
HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
BLOCK_TAGS = frozenset((
    "address article aside blockquote body br caption center dd details dialog dir div dl dt fieldset figcaption "
    "figure footer form h1 h2 h3 h4 h5 h6 head header hgroup hr html legend li main menu nav ol optgroup option p "
    "pre search section summary table tbody td textarea tfoot th thead title tr ul").split())

BLOCK_TAG = re.compile(r"</?(?:%s)(?=[%s/>])" % ("|".join(BLOCK_TAGS), WS),      # not its attributes
                       re.IGNORECASE | re.ASCII)

Page = collections.namedtuple("Page", "text path")


class Usage(Exception):
    pass


class BadAnswer(Exception):
    """An answer file that the tool cannot judge."""


class Unchecked(Exception):
    """A page that cannot be read or judged; the text is the reason."""


class NoConnection(Exception):
    """The TCP connection to one address failed; the argument is the error."""


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):      # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(**kwargs)

    def error(self, message):
        raise Usage(message)


def squeeze(text):
    """Every run of white space, the no-break space included, as one space."""
    return " ".join(text.split())


# ---- the answer file


class Question:
    def __init__(self, line):
        self.line = line
        self.claims = []
        self.open_end = False


def read_answer(path):
    try:
        fd = os.open(path, OPEN_FLAGS)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise BadAnswer("answer file: line 1: not a regular file")
            with open(fd, "rb", closefd=False) as handle:
                raw = handle.read()
        finally:
            os.close(fd)
    except (OSError, ValueError) as err:
        raise BadAnswer("answer file: line 1: %s" % type(err).__name__)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as err:
        raise BadAnswer("answer file: line %d: not UTF-8" % (raw.count(b"\n", 0, err.start) + 1))


def parse_answer(text):
    questions = []
    claim = None

    def bad(number, why):
        raise BadAnswer("answer file: line %d: %s" % (number, why))

    def close():
        if questions and not questions[-1].claims and not questions[-1].open_end:
            bad(questions[-1].line, "a question with no claim and no `not verified:`")

    for number, line in enumerate(text.split("\n"), 1):
        if line.endswith("\r"):
            line = line[:-1]
        line = line.rstrip(" \t")      # other white space stays: in a URL it is refused
        if not line:
            continue
        found = QUESTION.fullmatch(line)
        if found:
            close()
            if found.group(1) != str(len(questions) + 1):
                bad(number, "question number out of order")
            questions.append(Question(number))
            claim = None
            continue
        if not questions:
            bad(number, "text before the first question")
        question = questions[-1]
        found = CLAIM.fullmatch(line)
        if found:
            if question.open_end:
                bad(number, "a claim beside `not verified:`")
            claim = {"claim": (found.group(1) or "").strip(" \t")}
            question.claims.append(claim)
            continue
        if OPEN_END.fullmatch(line):
            if question.claims or question.open_end:
                bad(number, "`not verified:` beside a claim or repeated")
            question.open_end = True
            continue
        found = FIELD.fullmatch(line)
        if not found:
            bad(number, "a line of no known form")
        name = found.group(1)
        if claim is None:
            bad(number, "a field outside a claim")
        if name in claim:
            bad(number, "repeated field %s" % name)
        claim[name] = (found.group(2) or "").strip(" \t")
    if not questions:
        bad(1, "no question")
    close()
    return questions


# ---- reading a page


def lookup(host):
    return [info[4][0] for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]


def connect(address, host, seconds):
    """A TLS connection to that address, with the certificate checked against the host name."""
    # Not ssl.create_default_context: it can write a key log file that the environment names.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    try:
        plain_sock = socket.create_connection((address, 443), timeout=seconds)
    except OSError as err:
        raise NoConnection(err)
    try:
        return context.wrap_socket(plain_sock, server_hostname=host, suppress_ragged_eofs=False)
    except Exception:
        plain_sock.close()
        raise


def public(address):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6 and any(ip in net for net in REFUSED_V6):
        return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def split_url(url):
    """(parts, decoded path) of a URL or a `Location`, under the rules that hold whatever host it names."""
    refused = Unchecked("url not allowed")
    if not URL_TEXT.fullmatch(url):
        raise refused
    try:
        parts = urlsplit(url)
        name = parts.hostname or ""
        path = unquote(parts.path or "/", errors="strict")
    except ValueError:
        raise refused
    if len(name) > 253 or any(len(label) > 63 for label in name.split(".")):
        raise refused
    if re.search(r"[^@]\[|\][^:]", parts.netloc):      # text around a bracketed host
        raise refused
    return parts, path


def allowed(url):
    """(host, decoded path, request target) of a URL that may be read."""
    refused = Unchecked("url not allowed")
    parts, path = split_url(url)
    found = NETLOC.fullmatch(parts.netloc)
    if parts.scheme != "https" or not found:
        raise refused
    # A server drops dot parts, so a version could stand in the URL and not in the page's real path.
    if any(part in (".", "..") for part in path.split("/")):
        raise refused
    return found.group(1).lower(), path, (parts.path or "/") + ("?" + parts.query if parts.query else "")


def over_time():
    return Unchecked("over %s seconds" % SECONDS)


def left(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise over_time()
    return seconds


def open_socket(host, deadline):
    addresses = lookup(host)
    if not addresses or not all(public(address) for address in addresses):
        raise Unchecked("host address not public")
    failure = None
    for address in addresses:
        try:
            return connect(address, host, left(deadline))
        except NoConnection as err:      # any later error, a certificate error too, ends the read
            failure = err.args[0]
    raise failure


def redirect_url(url, host, location):
    location = location.strip(" \t")
    split_url(location)      # before urljoin, which drops a path part that a `..` follows
    try:
        target = urljoin(url, location)
        name = urlsplit(target).hostname
    except ValueError:
        raise Unchecked("url not allowed")
    if name != host:
        raise Unchecked("redirect to another host")
    return target


def read_body(response):
    headers = response.headers
    encodings = headers.get_all("Content-Encoding", [])
    if any(value.strip().lower() not in ("", "identity") for value in encodings):
        raise Unchecked("compressed body")
    lengths = set(headers.get_all("Content-Length", []))
    if len(lengths) > 1 or not all(re.fullmatch(r"[0-9]{1,18}", value) for value in lengths):
        raise Unchecked("bad Content-Length")
    body = bytearray()
    while len(body) <= MAX_BYTES:
        block = response.read(min(65536, MAX_BYTES + 1 - len(body)))
        if not block:
            break
        body += block
    if len(body) > MAX_BYTES:
        raise Unchecked("over %d bytes" % MAX_BYTES)
    if any(len(body) < int(value) for value in lengths):
        raise Unchecked("body shorter than its Content-Length")
    if body.startswith(b"\x1f\x8b"):
        raise Unchecked("compressed body")
    return bytes(body)


def load(url, deadline, socks):
    """The page at the URL, after its redirects."""
    for _ in range(MAX_REDIRECTS + 1):
        host, path, target = allowed(url)
        sock = open_socket(host, deadline)
        socks.append(sock)
        response = None
        try:
            sock.settimeout(left(deadline))
            connection = http.client.HTTPConnection(host, 443)
            connection.sock = sock      # the checked connection; http.client opens none of its own
            connection.request("GET", target, headers=dict(HEADERS, Host=host))
            response = connection.getresponse()
            if response.headers.defects:
                raise Unchecked("bad header")
            location = response.headers.get("Location")
            if response.status in (301, 302, 303, 307, 308) and location:
                url = redirect_url(url, host, location)
                continue
            # Not stripped: http.client takes only the exact word for a chunked body.
            transfer = response.headers.get_all("Transfer-Encoding", [])
            if any(value.lower() != "chunked" for value in transfer):
                raise Unchecked("bad header")
            types = response.headers.get_all("Content-Type", [])
            if len(types) > 1:
                raise Unchecked("content type not allowed")
            if response.status != 200:
                raise Unchecked("status %d" % response.status)
            kind = types[0].split(";")[0].strip(" \t").lower() if types else ""
            if kind not in HTML_TYPES + TEXT_TYPES:
                raise Unchecked("content type not allowed")
            return judge_page(read_body(response), kind, declared_codec(types[0]), path)
        finally:
            if response is not None:
                response.close()
            sock.close()
    raise Unchecked("more than %d redirects" % MAX_REDIRECTS)


def read_url(url):
    """(page, None) or (None, reason).

    The read runs in its own thread: no socket timeout covers a name lookup, or a server
    that sends one byte at a time.
    """
    result, socks, ended = [], [], []
    deadline = time.monotonic() + SECONDS

    def run():
        try:
            result.append((load(url, deadline, socks), None))
        except Unchecked as err:
            result.append((None, str(err)))
        except socket.timeout:
            result.append((None, str(over_time())))
        except Exception as err:
            result.append((None, "read failed: %s" % type(err).__name__))
        except BaseException as err:      # KeyboardInterrupt or SystemExit: it ends the run, not only this read
            ended.append(err)

    try:
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        thread.join(max(0, deadline - time.monotonic()))
        if ended:
            raise ended[0]
        if not result or time.monotonic() >= deadline:      # a result taken only after the deadline does not count
            for sock in list(socks):
                hang_up(sock)
            return None, str(over_time())
    except Exception as err:
        return None, "read failed: %s" % type(err).__name__
    return result[0]


def hang_up(sock):
    """End the wait of a read that is over its time; True if the socket was still open."""
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        return False
    return True


# ---- the text of a page


class Document:
    """The text of an HTML page, read in one pass with the comment, tag and raw text ends that a browser uses."""

    def __init__(self, source, xhtml=False):
        self.source = source
        self.xhtml = xhtml
        self.page, self.shown, self.unscripted = [], [], []
        self.title = ""
        self.headings = {}      # True: the first h1, False: the first h2 to h6; an empty one counts
        self.open_heading = None
        self.in_h1 = False
        self.codecs = []      # one for each charset declaration in a `<meta>`
        self.password = False
        self.templates = 0
        self.heads = 0
        self.in_noscript = False
        self.walk()
        self.end_heading()
        self.heading = self.headings.get(True, self.headings.get(False, ""))
        self.text = squeeze("".join(self.page))
        self.visible = squeeze("".join(self.shown))
        self.noscript = squeeze("".join(self.unscripted))

    def walk(self):
        source, at = self.source, 0
        tag_name = XML_TAG_NAME if self.xhtml else TAG_NAME
        while at < len(source):
            start = source.find("<", at)
            if start < 0:
                start = len(source)
            self.data(source[at:start])
            at = start
            if source.startswith("<!--", at):
                at = self.comment_end(at)
            elif self.xhtml and source.startswith("<?", at):
                at = self.after("?>", at + 2)
            elif self.xhtml and source.startswith("<!", at):
                doctype = XML_DOCTYPE.match(source, at)
                if not doctype:      # a CDATA section or a doctype subset: a tag in it is none
                    raise Unchecked("XHTML markup that is not read")
                at = doctype.end()
            elif source.startswith(("<!", "<?"), at):
                at = self.after(">", at)
            elif source.startswith("</", at):
                name = tag_name.match(source, at + 2)
                if name:
                    at = self.attributes(name.end())[1]
                    self.end(name.group().translate(ASCII_LOWER))
                else:
                    at = self.after(">", at)
            elif at < len(source):
                if self.xhtml and PREFIXED_TAG.match(source, at):
                    raise Unchecked(PREFIXED)
                name = tag_name.match(source, at + 1)
                if name:
                    at = self.tag(name.group().translate(ASCII_LOWER), name.end())
                else:
                    self.data("<")
                    at += 1

    def after(self, mark, at):
        found = self.source.find(mark, at)
        return len(self.source) if found < 0 else found + len(mark)

    def comment_end(self, at):
        if self.xhtml:
            return self.after("-->", at + 4)
        for short in ("<!-->", "<!--->"):
            if self.source.startswith(short, at):
                return at + len(short)
        found = COMMENT_END.search(self.source, at + 4)
        return found.end() if found else len(self.source)

    def attributes(self, at):
        """(attributes, the place after the tag, closed by `/>`); an unclosed tag takes the rest of the page."""
        source, found = self.source, {}
        while True:
            gap = TAG_GAP.match(source, at)
            at = gap.end()
            if at >= len(source):
                return found, at, False
            if source[at] == ">":
                return found, at + 1, gap.group().endswith("/")
            match = ATTRIBUTE.match(source, at)
            value = match.group(2) or match.group(3) or match.group(4) or ""
            found.setdefault(match.group(1).translate(ASCII_LOWER), html.unescape(value))
            if match.lastindex == 1 and OPEN_QUOTE.match(source, match.end()):
                return found, len(source), False        # a quote that never closes
            at = match.end()

    def tag(self, name, at):
        attributes, at, closed = self.attributes(at)
        self.start(name, attributes)
        if closed and self.xhtml:
            self.end(name)
        elif name in RAW_TAGS + RAW_TEXT_TAGS:
            ends = re.compile((XML_HIDDEN if self.xhtml else "") + "(</%s)(?=[%s/>])" % (name, WS),
                              re.IGNORECASE | re.ASCII | re.DOTALL)
            stop = next((end.start() for end in ends.finditer(self.source, at) if end.group(1)), len(self.source))
            if self.xhtml and PREFIXED_TAG.search(XML_HIDDEN_PART.sub("", self.source[at:stop])):
                raise Unchecked(PREFIXED)
            if name == "title" and not self.templates:
                self.title = self.title or squeeze(html.unescape(self.spaced(at, stop)))
            if name in RAW_TEXT_TAGS:
                self.data(self.source[at:stop], name)
            at = stop
        return at

    def spaced(self, at, stop):
        """The source of a title with each block tag, its attributes included, as a space."""
        text, found = "", BLOCK_TAG.search(self.source, at, stop)
        while found:
            text += self.source[at:found.start()] + " "
            at = self.attributes(found.end())[1]
            found = BLOCK_TAG.search(self.source, at, stop)
        return text + self.source[at:stop]

    def start(self, name, attributes):
        if name == "meta":
            self.codecs += meta_codecs(attributes)
        if name == "input" and attributes.get("type", "").strip().lower() == "password":
            self.password = True
        if name == "template":
            self.templates += 1
        if name == "noscript":
            self.in_noscript = True
            self.unscripted.append("|")      # no phrase is made up out of the texts of two elements
        if name == "head":
            self.heads += 1
        if name in HEADINGS and not self.templates and not self.in_noscript:
            self.end_heading()
            self.open_heading = []
            self.in_h1 = name == "h1"
        self.gap(name)

    def end(self, name):
        if name == "template" and self.templates:
            self.templates -= 1
        if name == "noscript":
            self.in_noscript = False
        if name == "head" and self.heads:
            self.heads -= 1
        if name in HEADINGS and not self.templates and not self.in_noscript:
            self.end_heading()
        self.gap(name)

    def gap(self, name):
        if name in BLOCK_TAGS:
            for pieces in (self.page, self.shown, self.unscripted):
                pieces.append(" ")
            if self.open_heading is not None:
                self.open_heading.append(" ")

    def end_heading(self):
        """Keep the first h1, and the first h2 to h6."""
        if self.open_heading is not None:
            self.headings.setdefault(self.in_h1, squeeze("".join(self.open_heading)))
        self.open_heading = None

    def data(self, text, inside=None):
        if self.templates:
            return
        text = html.unescape(text)
        self.page.append(text)
        if inside == "title":
            return      # not visible text; tag() keeps the title itself
        if self.in_noscript:
            self.unscripted.append(text)
        else:
            # In HTML a browser shows any text of the head but the title in the body; in XHTML it stays hidden.
            if not (self.xhtml and self.heads):
                self.shown.append(text)
            if self.open_heading is not None:
                self.open_heading.append(text)


def listed_codec(value):
    """The codec of a declared charset value, one pair of quotes around it taken off."""
    value = value.strip(" \t")
    if len(value) > 1 and value[0] in "\"'" and value[0] == value[-1]:
        value = value[1:-1]
    if value.lower() not in CODECS:
        raise Unchecked(BAD_CHARSET)
    return CODECS[value.lower()]


def declared_codec(content_type):
    """The codec that a content type names; None if the letters `charset` do not stand in it."""
    if "charset" not in content_type.lower():
        return None
    values = []
    for part in content_type.split(";")[1:]:
        name, equals, value = part.partition("=")
        if equals and name.strip(" \t").lower() == "charset":
            values.append(value)
    if len(values) != 1:
        raise Unchecked(BAD_CHARSET)
    return listed_codec(values[0])


def meta_codecs(attributes):
    """The codec of each charset declaration in one `<meta>`."""
    codecs = []
    if "charset" in attributes:
        codecs.append(listed_codec(attributes["charset"]))
    if attributes.get("http-equiv", "").strip().lower() == "content-type":
        codec = declared_codec(attributes.get("content", ""))
        if codec:
            codecs.append(codec)
    return codecs


def decode(body, codec):
    """The text; None, no declaration, is UTF-8."""
    try:
        return body.decode(codec or "utf-8")
    except ValueError:
        raise Unchecked("text does not decode with its charset")


def judge_page(body, kind, codec, path):
    """The page, or Unchecked for one that shows too little or is a login or consent page.

    `codec` is the one that the header declares, or None.
    """
    title = heading = noscript = ""
    password = False
    if kind in HTML_TYPES:
        xhtml = kind != "text/html"
        # Every codec of the list reads ASCII bytes alike, so the declarations can be found before the codec is known.
        for declared in Document(body.decode("latin-1"), xhtml).codecs:
            if codec and declared != codec:
                raise Unchecked(BAD_CHARSET)
            codec = declared
        document = Document(decode(body, codec), xhtml)
        text, visible, noscript = document.text, document.visible, document.noscript
        title, heading, password = document.title, document.heading, document.password
    else:
        text = visible = squeeze(decode(body, codec))
    parts = path.lower().split("/")
    if password or LOGIN.match(title) or LOGIN.match(heading) or any(part in LOGIN_PARTS for part in parts):
        raise Unchecked("login page")
    if CONSENT.search(title) or CONSENT.search(heading) or "consent" in parts:
        raise Unchecked("consent page")
    if len(visible) < MIN_VISIBLE:
        raise Unchecked("under %d characters of visible text" % MIN_VISIBLE)
    if len(visible) < MIN_VISIBLE_SCRIPT and (NEEDS_SCRIPT.search(visible) or NEEDS_SCRIPT.search(noscript)):
        raise Unchecked("page needs a script to show its text")
    return Page(text, path)


# ---- judging a claim


def bad_field(claim):
    """The name of the first missing or bad field, or None."""
    for name in ("claim", "label", "url", "version", "quote"):
        if not claim.get(name):
            return name
        if name == "label" and claim[name] not in ("fetched", "snippet"):
            return name
        if name == "version" and claim[name] != "undated" and not re.search(r"\d", claim[name]):
            return name
    return "kind" if claim.get("kind", "absent") != "absent" else None


def holds_version(text, version):
    """The version as a whole token: `1.2` is not in `1.25`, `11.2`, `1.2.5` or `3.1.2`."""
    return re.search(r"(?<!\d)(?<!\d\.)%s(?!\d)(?!\.\d)" % re.escape(version), text) is not None


def judge_claim(claim, pages):
    """(status, reason) of one claim; `pages` keeps each URL that was read."""
    if claim.get("kind") == "absent":
        return NOT_CHECKED, "absence cannot be shown by a quote"
    name = bad_field(claim)
    if name:
        return NOT_VERIFIED, "missing or bad field %s" % name
    quote, version = squeeze(claim["quote"]), squeeze(claim["version"])
    if len(quote) < MIN_QUOTE:
        return NOT_VERIFIED, "quote too short"
    if claim["label"] == "snippet":
        return LEAD, "snippet"
    try:
        allowed(claim["url"])      # the whole URL of each claim, also when its page was read before
    except Unchecked as err:
        return NOT_CHECKED, str(err)
    except Exception as err:
        return NOT_CHECKED, "read failed: %s" % type(err).__name__
    url = claim["url"].split("#")[0]
    if url not in pages:
        pages[url] = read_url(url)
    page, reason = pages[url]
    if page is None:
        return NOT_CHECKED, reason
    if quote not in page.text:
        return NOT_VERIFIED, "quote not on the page"
    if version == "undated":
        return PASS, "undated"
    if holds_version(page.text, version):
        return PASS, "version %s in page text" % version
    if holds_version(page.path, version):
        return PASS, "version %s in url path" % version
    return NOT_VERIFIED, "version not on the page"


def judge_question(question, statuses):
    """(status, reason or None) of a question from the statuses of its claims."""
    if question.open_end or NOT_VERIFIED in statuses:
        return NOT_VERIFIED, None
    if NOT_CHECKED in statuses:
        return NOT_CHECKED, None
    if PASS in statuses:
        return PASS, None
    return NOT_VERIFIED, "only snippets"


def work(path):
    """(output lines, exit code)"""
    questions = parse_answer(read_answer(path))
    pages, claim_lines, question_lines, results = {}, [], [], []
    for n, question in enumerate(questions, 1):
        statuses = []
        for m, claim in enumerate(question.claims, 1):
            status, reason = judge_claim(claim, pages)
            statuses.append(status)
            claim_lines.append("Q%d.%d %s: %s" % (n, m, status, reason))
        status, reason = judge_question(question, statuses)
        results.append(status)
        question_lines.append("Q%d %s%s" % (n, status, ": " + reason if reason else ""))
    code = 1 if NOT_VERIFIED in results else 2 if NOT_CHECKED in results else 0
    return claim_lines + question_lines, code


# ---- command line


def parse(argv):
    parser = Parser(prog="research_check.py", description=__doc__, allow_abbrev=False,
                    formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--answer", required=True, metavar="<file>", help="the saved answer")
    return parser.parse_args(argv)


def main(argv=None):
    try:
        args = parse(sys.argv[1:] if argv is None else argv)
    except Usage as err:
        put(sys.stderr, "usage error: %s" % err)
        return 2
    try:
        lines, code = work(args.answer)
    except BadAnswer as err:
        put(sys.stderr, "error: %s" % err)
        return 2
    except Exception as err:
        put(sys.stderr, "error: internal: %s" % type(err).__name__)
        return 2
    written = True
    for line in lines:
        written = put(sys.stdout, line) and written
    return code if written else 2


def plain(line):
    """The line with each control and non-ASCII character escaped, so that no output encoding can refuse it."""
    line = re.sub(r"[\x00-\x1f\x7f]", lambda found: "\\x%02x" % ord(found.group()), line)
    return line.encode("ascii", "backslashreplace").decode("ascii")


def put(stream, line):
    """Write one line; False if the stream refuses it (an encoding, a closed or missing stream)."""
    try:
        stream.write(plain(line) + "\n")
        stream.flush()
    except (OSError, ValueError, AttributeError):
        return False
    return True


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
