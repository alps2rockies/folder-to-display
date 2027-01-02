#!/usr/bin/env python3
"""Alpvio: serves the ImmichFrame slideshow UI from a folder tree (GPL-3.0)."""
import argparse, ctypes, errno, gzip, hashlib, hmac, io, itertools, json, math, mimetypes, os, random, re, secrets, shutil, sqlite3, stat, struct, subprocess, sys, threading, time, unicodedata, uuid, zlib
from collections import Counter, OrderedDict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection, HTTPException
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, unquote

from PIL import Image, ImageOps

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
VIDEO_EXTENSIONS = {".mp4", ".m4v", ".mov", ".webm"}  # that browsers can play, depending on what is inside
BATCH = 25
PROGRESS_SECONDS = 10  # between the lines in the log during the first scan
OLD_PHOTOS = Path("/photos")  # where the container read photos before there were sources
# Folders that computers, servers and other apps make for themselves, in lowercase. Others that start with a dot are shown.
SYSTEM_FOLDERS = {
    ".", "..", ".alpvio-trash",
    ".recycle", ".recycle.bin", ".recyclebin", ".recycler", ".trash", ".trashes", ".globaltrash", ".dtrash",
    ".thumbnails", ".thumbs", ".thumb", ".@__thumb", ".picasaoriginals", ".cache",
    ".spotlight-v100", ".fseventsd", ".temporaryitems", ".documentrevisions-v100", ".mobilebackups",
    ".appledouble", ".appledb", ".appledesktop",
    ".stversions", ".sync", ".dropbox.cache", ".tmp.drivedownload", ".tmp.driveupload", ".rsync-partial", ".~tmp~",
    ".snapshot", ".snapshots", ".zfs", ".git", ".svn", ".hg",
}
SYSTEM_STARTS = ("@", ".trash-", ".stfolder")  # such as @eaDir, .Trash-1000 and .stfolder.removed-20260102
HERE = Path(__file__).resolve().parent
WEB = HERE / "web" / "build"
RENAME = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)  # can rename without replacing. Not on every system.
AT_FDCWD = -100

DEFAULTS = {
    "photoTime": 20, "fadeTime": 1, "transition": "fade", "gridSpeed": 4, "layout": "splitview",
    "gridSize": 5, "gridShape": "4:3",
    "kenBurns": True, "imageFill": False, "keepTop": True,
    "showAlbumName": False, "style": "none", "language": "en",
    "baseFontSize": None, "theme": "night", "background": "blur", "borderSize": 2,
    "gridWideCells": True, "accent": "contrast",
    "keepAwake": True, "openIn": "slideshow", "gallerySize": 8, "galleryNames": True, "wallSize": 160, "wallVideos": False, "wallMotion": False, "favoritesFlat": False, "folderOrder": "name", "groupBySource": False,
    "favoriteTypes": ["favorite", "jewelry", "landscape", "transportation"], "favoriteOrder": [], "favoriteTop": [], "favoriteFilter": [],
    "favoriteKept": [], "favoriteLooks": {},  # which ones there are, and what was changed about them
    "cacheLimit": 0, "maxImageSize": 2560, "rescanMode": "every", "rescanSeconds": 3600, "rescanAt": "03:00", "photosProcessed": 4,
    "prefillMode": "off", "prefillDay": "sunday", "prefillAt": "04:00", "prefillCopies": "large",
    "sourcesOff": [], "defaultSource": "", "destructive": False,
    "videoSourcesOff": [], "defaultVideoSource": "",
    "zoomSet": {},  # how often each of ZOOMED was set for all screens, which ends the zoom of each browser
    "startChosen": False,  # whether the admin page was told which settings all screens start with, see Devices
    "sourcesHidden": [], "videoSourcesHidden": [],  # by the filter menu, which only has those that are on
}
# Features the folder version does not have
FIXED = {"showClock": False, "showImageDesc": False, "showPeopleDesc": False,
         "showTagsDesc": False, "showImageLocation": False, "playAudio": False}


class Library:
    """The photos of all sources. Each source is a folder tree with a name, and can be turned off."""
    WORD, EXTENSIONS, TOP = "photo", EXTENSIONS, "Photo Folders"  # TOP is the name of the first page of the gallery
    NEEDS_ONE = True  # at least one source stays on

    def __init__(self, folders, parent, rescan_seconds, off, hidden, default, trash, favorites=None):
        self.folders = folders  # name: folder, for those given one by one
        self.parent = parent  # every folder in this one is a source too
        self.rescan = rescan_seconds
        self.turned_off, self.hidden = set(off), set(hidden)  # on the admin page, and with the filter menu
        self.default = default  # name of the source for screens that show only that one, also if it is off
        self.sources = {}  # name: {id: file as text, which takes less memory than a Path}, also for sources that are off
        self.ids, self.scanned = [], 0.0  # ids: of the photos in sources that are on. scanned: when the last scan ended, 0 during the first one
        self.default_ids = []
        self.folders_in = {}  # name of a source: the ids of the photos in each of its folders, by the path inside it
        self.trees = {}  # name of a source: its Tree, made when the gallery first needs it
        self.shown = {}  # screen, whether it shows only the default source, and which types of favorites if only those: ids of the photos it got since it last started over
        self.reported = set()  # folders that can't be read, to log each only once
        self.roots = {}  # name: folder
        self.trash = trash
        trash.libraries[self.WORD] = self
        self.favorites = favorites or Favorites()
        self.types = FAVORITE_TYPES[:1]  # of favorites that are in use, chosen on the admin page
        self.type_names = {}  # type: what it is called now, which a search finds it by
        self.dates, self.order = None, "name"  # the Dates of the files, and how photos are sorted in folders, as in CHOICES
        self.filters = {}  # (whether shielded, types): (when, what the gallery shows with this filter, as in filtered)
        self.favorite_ids = {}  # (whether shielded, types): (when, sorted ids, how many there are)
        self.playable_ids = {}  # (whether shielded, types): (when, ids of all photos in the favorites of those types)
        self.changes = 0  # counts up whenever there are other photos or sources
        self.moved = {}  # (source, id): file, or None if it was deleted, for changes made during a scan, which may have missed them
        self.neighbors = OrderedDict()  # folder: (time of the scan, sorted ids), for the last few
        self.found = OrderedDict()  # the last few searches, as in find_named, for going through the photos of one
        self.names = {}  # (source, path inside it): (ids of the photos, their names), as in plain_names
        self.deleting = threading.Lock()  # one at a time
        self.plans = OrderedDict()  # id: what a screen asked about, until it is deleted. Only the last few.
        self.jobs = {}  # the last or current work on many files, see start_job
        self.lock = threading.Lock()  # for the photos and lists
        self.scanning = threading.Lock()  # held during a scan, which can take minutes
        self.seen = {}  # name of a source: what the running scan has found in it so far, as in scan_source, for the log
        self.started = threading.Event()  # set when the first scan has ended, also if it failed
        self.failed = None  # the error that ended a scan early

    def scan(self):
        """Returns when done. Screens keep getting photos meanwhile."""
        with self.scanning:
            self.scan_all()

    def scan_since(self, moment):
        """Like `scan`, but not if one that was running has ended after that moment."""
        with self.scanning:
            if self.scanned < moment:
                self.scan_all()

    def scan_soon(self):
        """Scans in the background, unless a scan is already running."""
        if self.scanning.acquire(blocking=False):
            threading.Thread(target=self.scan_and_release, daemon=True).start()

    def scan_and_release(self):
        try:
            self.scan_all()
        except Exception as error:
            self.failed = error
            raise
        finally:
            self.scanning.release()
            self.started.set()

    def scan_all(self):
        first = not self.scanned
        try:
            folders = self.find_folders()
            names = sorted(folders, key=lambda name: (name != self.default, name.lower()))
            with self.lock:  # each source keeps its photos until it has been scanned again
                self.sources = {name: self.sources.get(name, {}) for name in names}
                self.folders_in = {name: self.folders_in.get(name, {}) for name in names}
                self.trees = {name: tree for name, tree in self.trees.items() if name in folders}
                self.roots = folders
                self.moved.clear()
                self.select()
            for name in names:
                began = time.monotonic()
                if first:
                    log(f"Looking for {self.WORD}s in {name}")
                found, inside = self.scan_source(name, folders[name])
                with self.lock:
                    self.put(found, inside, [(key, path) for (source, key), path in self.moved.items() if source == name], folders[name])
                    self.sources[name], self.folders_in[name] = found, inside
                    self.trees.pop(name, None)
                    self.select()
                if first:
                    log(f"{self.WORD.capitalize()} source {name}: {self.amount([(found, inside)])} "
                        f"({'turned off, ' if name in self.off else ''}{seconds_since(began)})")
        finally:
            self.scanned = time.time()
            self.seen = {}
        if first:
            if self.problem() and (self.sources or self.WORD == "photo"):  # most have no videos
                log(f"WARNING: {self.problem()}")
            self.tidy_after_restart()

    def amount(self, sources):
        """Such as "1,200 photos in 30 folders", for pairs as in scan_source"""
        return (f"{number(sum(len(found) for found, _ in sources), self.WORD)} in "
                f"{number(sum(len(inside) for _, inside in sources), 'folder')}")

    def find_folders(self):
        folders = dict(self.folders)
        try:
            folders.update((f.name, f) for f in (self.parent.iterdir() if self.parent else ())
                           if os.path.isdir(f) and not is_system_folder(f.name))
        except FileNotFoundError:
            pass
        except OSError as error:
            self.report(error)
        return folders

    def report(self, error):
        if error.filename not in self.reported:
            self.reported.add(error.filename)
            print(f"Can't read {error.filename}: {error.strerror}")

    @staticmethod
    def photo_id(address):
        # Names in an old encoding have bytes that aren't valid text
        address = os.fsencode(address).decode("utf-8", "backslashreplace")
        return str(uuid.uuid5(uuid.NAMESPACE_URL, address))

    @classmethod
    def is_photo(cls, name):
        return not name.startswith(".") and os.path.splitext(name)[1].lower() in cls.EXTENSIONS

    def scan_source(self, source, root):
        # Kept simple and quick, because there can be more than a million photos
        found, folders, start = {}, {}, len(str(root))
        self.seen[source] = found, folders
        for folder, dirs, names in os.walk(str(root), onerror=self.report):
            dirs[:] = [d for d in dirs if not is_system_folder(d)]
            inside = folder[start:].replace(os.sep, "/").strip("/")
            # With the source, because two sources can have files with the same name
            prefix = f"{source}/{inside}/" if inside else f"{source}/"
            ids = []
            for name in names:
                if self.is_photo(name):
                    ids.append(key := self.photo_id(prefix + name))
                    found[key] = os.path.join(folder, name)
            if ids:
                folders[inside] = ids
        return found, folders

    @staticmethod
    def put(found, folders, moves, root):
        """Adds photos that were put back or moved here, and removes those without a path: [(id, path or None)]"""
        def folder_of(path):
            return os.path.dirname(path)[len(str(root)):].replace(os.sep, "/").strip("/")
        changed = {}  # folder: (ids that aren't in its list anymore, ids that are new in it)
        for key, path in dict(moves).items():
            old = found.pop(key, None)
            if old:
                changed.setdefault(folder_of(old), (set(), []))[0].add(key)
            if path:
                found[key] = path
                changed.setdefault(folder_of(path), (set(), []))[1].append(key)
        for inside, (gone, new) in changed.items():
            ids = [k for k in folders.get(inside, ()) if k not in gone] + new
            if ids:
                folders[inside] = ids
            else:
                folders.pop(inside, None)

    @property
    def off(self):
        """The sources that no screen shows, unless it is the default one of its shield."""
        off = self.turned_off | self.hidden
        # The ones that are left can be turned off on the admin page, or be gone from the container
        return self.turned_off if self.NEEDS_ONE and self.sources and off.issuperset(self.sources) else off

    def select(self):
        self.changes += 1
        off = self.off
        self.ids = [k for name, found in self.sources.items() if name not in off for k in found]
        self.default_ids = list(self.sources.get(self.default, ()))

    def choose(self, off, hidden, default):
        with self.lock:
            self.turned_off, self.hidden, self.default = set(off), set(hidden), default
            self.select()

    def choices(self):
        """The sources that the filter menu lists, and whether each is on"""
        with self.lock:
            off = self.off
            return [{"name": name, "on": name not in off} for name in sorted(self.sources, key=natural) if name not in self.turned_off]

    def hide(self, name, on):
        """Which sources are hidden after the filter menu turns this one on or off. ValueError if it can't."""
        with self.lock:
            if name not in self.sources or name in self.turned_off:
                raise ValueError("That source isn't there anymore")
            off = self.off
            hidden = {x for x in self.hidden if x not in self.sources or x in off} - {name}
            if not on:
                hidden.add(name)
                if self.NEEDS_ONE and (self.turned_off | hidden).issuperset(self.sources):
                    raise ValueError("At least one photo source must stay on")
            return sorted(hidden)

    def shows(self, key, default_only):
        """Whether this photo is in a source that the screen shows. `file` and `find` also take those that are off."""
        with self.lock:
            return any(key in self.sources.get(x, ()) for x in self.visible(default_only))

    def file(self, key, default_only=False):
        """Also from sources that are off: screens still ask for photos they have in their list."""
        sources = [self.sources.get(self.default, {})] if default_only else list(self.sources.values())
        path = next((found[key] for found in sources if key in found), None)
        return path and Path(path)

    def find(self, key, default_only):
        """The source and path of a photo, or ValueError. A shielded screen only gets the default source."""
        for name, found in list(self.sources.items()):
            if key in found and (name == self.default or not default_only):
                return name, found[key]
        raise ValueError(f"That {self.WORD} isn't there anymore")

    def among(self, key, default_only, wanted=(), search=None, flat=False, themselves=False):
        """The ids of the photos in the folder of this one, by file name, and the place of this one in them, from 0.

        With `wanted`, there are only photos of these types of favorites, unless none are. With `flat` too, it is in
        the list of all of these. With `themselves`, only those that are marked themselves are. With `search`, it is in what was found with that text.
        """
        source, path = self.find(key, default_only)
        folder = os.path.normpath(os.path.dirname(path))
        known = self.sources.get(source, {})
        cached = self.neighbors.get(folder)
        if not cached or cached[0] != self.scanned:
            inside = folder[len(str(self.roots[source])):].replace(os.sep, "/").strip("/")
            prefix = f"{source}/{inside}/" if inside else f"{source}/"
            try:
                with os.scandir(folder) as entries:
                    names = sorted((e.name for e in entries if self.is_photo(e.name)), key=natural)
            except OSError:
                raise ValueError(f"The folder of that {self.WORD} can't be read")
            cached = (self.scanned, [self.photo_id(prefix + name) for name in names])
            with self.lock:
                self.neighbors[folder] = cached
                while len(self.neighbors) > 4:
                    self.neighbors.popitem(last=False)
        ids = [k for k in cached[1] if k in known]
        playing = self.playable_favorites(default_only, wanted) if wanted else ()
        if playing:
            type_of = self.favorites.types.get
            ids = [k for k in ids if k == key or (type_of(k) in wanted if themselves else k in playing)]
        listed = ()
        if search is not None:
            listed = self.find_named(search, default_only, wanted)[1]
        elif flat and playing:
            listed = self.list_favorites(default_only, wanted)[0]
        if key in listed:  # or it was taken out of them meanwhile
            ids = listed
        if key not in ids:  # vanished meanwhile, so where it would be
            at = sum(natural(os.path.basename(known[k])) < natural(os.path.basename(path)) for k in ids)
            ids = [*ids[:at], key, *ids[at:]]
        ids, unread = self.sort(ids, 0.3)
        return ids, ids.index(key), unread

    def sort(self, ids, wait=1.0, read=True):
        """Puts ids that are in the order of the file names in the chosen order. Also says how many dates aren't known yet.

        They stay in the order of the names until all are, and are read in the background meanwhile, unless `read` is off.
        """
        order = self.order
        if order == "name" or not self.dates or not ids:
            return ids, 0
        with self.lock:
            sources = list(self.sources.values())
        dates, unread = self.dates.get(ids, lambda key: next((x[key] for x in sources if key in x), None), wait, read)
        if unread:
            return ids, unread
        ids = sorted(ids, key=dates.__getitem__)  # those of the same second stay in the order of their names
        return ids[::-1] if order == "newest" else ids, 0

    def part(self, key, start, size, *among):
        """A part of that list. Without a start, this photo is in the middle of it."""
        ids, at, unread = self.among(key, *among)
        start = max(0, min(at - size // 2, len(ids) - size)) if start is None else start
        return {"ids": list(ids[start:start + size]), "from": start, "position": at + 1, "count": len(ids),
                "order": "name" if unread else self.order}

    def beside(self, key, default_only, *among):
        """The photos before and after this one in that list. After the last comes the first."""
        ids, at, unread = self.among(key, default_only, *among)
        source, path = self.find(key, default_only)
        folder = os.path.normpath(os.path.dirname(path))
        steps = range(1, min(NEARBY, len(ids) - 1) + 1)
        before, after = [ids[at - i] for i in steps], [ids[(at + i) % len(ids)] for i in steps]
        root = os.path.normpath(self.roots[source])
        # Nothing above a source is shown
        name, above = [source if x == root else os.path.basename(x) for x in (folder, os.path.dirname(folder))]
        inside = "" if folder == root else folder[len(root):].replace(os.sep, "/").strip("/")
        with self.lock:
            tree = self.tree(source)
            folder_id = tree.ids.get(inside, "") if inside else ""
        return {"previous": before[0] if before else "", "next": after[0] if after else "", "version": version_of(path),
                "before": before, "after": after, "position": at + 1, "count": len(ids), "unread": unread,
                "folder": name, "folderId": folder_id, "folderMark": self.mark_of(folder_id),
                "folderCount": tree.counts.get(inside, 0), "folderNested": inside in tree.children, "parent": "" if folder == root else above, "mark": self.mark_of(key),
                "name": readable(os.path.basename(path))}

    def mark_of(self, key):
        """The type of favorite that a photo or folder is, or an empty text. Types that aren't chosen don't show."""
        kind = self.favorites.types.get(key, "")
        return kind if kind in self.types else ""

    def delete(self, key, version, default_only):
        """Moves a photo to the trash folder. Returns its entry in the list of deleted media.

        ValueError says why it can't be done. The photo is still in its place then.
        """
        with self.free_to_delete():
            source, path = self.find(key, default_only)
            item = {"photo": key, **self.trash.move(path, source, self.roots[source], version)}
            self.trash.remember(item)
            self.note_move(source, key, None)
        # Not at once, because the photo is often put back right away
        timer = threading.Timer(TIDY_AFTER, self.tidy, [item])
        timer.daemon = True
        timer.start()
        return item

    @contextmanager
    def free_to_delete(self):
        """A large video can take minutes, and a screen shouldn't wait for that."""
        if not self.deleting.acquire(timeout=10):
            raise ValueError("Something large is still being deleted, moved or put back. Try again when that is done.")
        try:
            yield
        finally:
            self.deleting.release()

    def words(self, text):
        return text

    def undelete(self, item):
        """Puts a photo from the list of deleted media back in its folder. ValueError says why it can't be done."""
        with self.free_to_delete():
            item = self.trash.find(item["id"], None)  # or someone else has put it back meanwhile
            root = self.roots.get(item["source"])
            if not root or not os.path.isdir(root):
                raise ValueError(f"The source {item['source']} isn't there anymore, so the photo can't be put back")
            if "count" in item:
                return self.undelete_many(item)
            self.trash.restore(item, root)
            path = os.path.join(str(root), item["inside"], item["name"])
            self.note_move(item["source"], item["photo"], path)
            cached = self.neighbors.get(os.path.dirname(path))
            if cached and item["photo"] not in cached[1]:
                self.neighbors.pop(os.path.dirname(path), None)
        return item

    def filtered(self, default_only, wanted):
        """The folders and photos that are left with this filter, by source: (tree, {path inside it: {id: file}}).

        None without a filter, and also if it matches nothing at all, because everything shows then.
        """
        if not wanted:
            return None
        if not self.playable_favorites(default_only, wanted):
            return {} if self.expects_favorites(default_only, wanted) else None
        with self.lock:
            stamp = (self.favorites.version, self.changes)
            known = self.filters.get((default_only, wanted))
            if not known or known[0] != stamp:
                sources = {}
                for (source, inside), group in self.group_favorites(default_only, wanted).items():
                    if group:
                        sources.setdefault(source, {})[inside] = group
                known = (stamp, {source: (Tree(source, groups), groups) for source, groups in sources.items()})
                self.keep(self.filters, (default_only, wanted), known)
            return known[1]

    def hidden_in(self, folders, default_only, wanted, themselves=False):
        """How many photos in these folders, by their ids, the filter hides, also further inside.

        With `themselves`, it hides those too that only belong to it by their folder, like the pages of the gallery.
        """
        shown = self.filtered(default_only, wanted)
        if shown is None:
            return 0
        hidden = 0
        if themselves:
            with self.lock:
                sources = {}
                for (source, inside), group in self.group_favorites(default_only, wanted, False).items():
                    sources.setdefault(source, {})[inside] = group
            shown = {source: (Tree(source, groups), groups) for source, groups in sources.items()}
        with self.lock:
            for source in self.visible(default_only):
                tree = self.tree(source) if self.folders_in.get(source) else None
                chosen = {tree.folders[x] for x in folders if x in tree.folders} if tree else ()
                for inside in chosen:
                    if not any(x != inside and (not x or inside.startswith(x + "/")) for x in chosen):  # or it counts already
                        hidden += tree.counts[inside] - (shown[source][0].counts.get(inside, 0) if source in shown else 0)
        return hidden

    def browse(self, key, default_only, wanted=(), whole=""):
        """What the gallery shows in a folder: the way to it, its folders, and its photos by file name.

        With `wanted`, these are only the folders and photos that are marked with these types themselves, unless nothing
        is. With `whole`, the id of a folder, everything shows in that one and further inside.

        Without a key, it is the first level of all sources together. A path doesn't name the source, except the
        path of a source itself, which a search can find. Nothing on disk is read. Without a key, `sources` are the names
        of all, and the `group` of each folder is its place in them, so that a screen can show them by source.
        """
        is_filtered = self.filtered(default_only, wanted) is not None
        type_of = self.favorites.types.get
        with self.lock:
            trees = {name: self.tree(name) for name in sorted(self.visible(default_only), key=natural) if self.folders_in.get(name)}
            path, from_source = [{"id": "", "name": self.TOP}], None
            if key:
                source = next((name for name, tree in trees.items() if key in tree.folders), None)
                if source is None:
                    raise ValueError("That folder isn't there anymore")
                tree, inside = trees[source], trees[source].folders[key]
                from_source = {"id": tree.ids[""], "name": readable(source)}
                parts = inside.split("/") if inside else []
                path += [{"id": tree.ids["/".join(parts[:i + 1])], "name": readable(part)} for i, part in enumerate(parts)]
                if not inside:
                    path.append(from_source)
                places = [(source, inside)]
            else:
                places = [(name, "") for name in trees]
            is_whole = bool(whole) and is_filtered and whole in [x["id"] for x in path]
            if is_whole:
                is_filtered = False
            in_marked = any(type_of(x["id"]) in wanted for x in path)
            folders, photos = [], []
            for group, (source, inside) in enumerate(places):
                found = self.sources[source]
                tree, inner = trees[source], self.folders_in[source]
                folders += [{**self.folder_tile(source, tree, x, inner), "source": readable(source), **({} if key else {"group": group})}
                            for x in tree.children.get(inside, ()) if not is_filtered or type_of(tree.ids[x]) in wanted]
                photos += [(k, os.path.basename(found[k])) for k in inner.get(inside, ()) if not is_filtered or type_of(k) in wanted]
        folders.sort(key=lambda x: (natural(x["name"]), natural(x["source"])))
        photos.sort(key=lambda x: natural(x[1]))
        called = dict(photos)
        ids, unread = self.sort(list(called))
        names = Counter(x["name"].lower() for x in folders)
        for folder in folders:  # the source only tells those with the same name apart
            if names[folder["name"].lower()] < 2:
                del folder["source"]
        return {"path": path, "from": from_source, "folders": folders, "filtered": is_filtered, "whole": is_whole, "inMarked": in_marked, "unread": unread,
                **({} if key else {"sources": [readable(x) for x in trees]}),
                "photos": [{"id": k, "name": readable(called[k]), "mark": self.mark_of(k)} for k in ids]}

    @staticmethod
    def keep(cached, key, value):
        """Adds it, and drops those that are out of date"""
        for old in [k for k, v in cached.items() if v[0] != value[0]]:
            del cached[old]
        cached[key] = value

    def visible(self, default_only):
        return [self.default] if default_only else [x for x in self.sources if x not in self.off]

    def browse_marked(self, default_only, wanted):
        """All folders and photos that are marked with these types, or None if there are none. Shaped like a folder of the gallery.

        Photos that only belong to them by their folder aren't listed, because that folder is.
        """
        if not wanted or not self.playable_favorites(default_only, wanted):
            return None
        ids, total = self.list_favorites(default_only, wanted)
        ids, unread = self.sort(ids)
        folders = []
        with self.lock:
            names = [x for x in self.visible(default_only) if self.folders_in.get(x)]
            for key, address in list(self.favorites.folders.items()):
                source, _, inside = address.partition("/")
                if source in names and inside in self.tree(source).counts and self.favorites.types.get(key) in wanted:
                    folders.append({**self.folder_tile(source, self.tree(source), inside, self.folders_in[source]), "where": readable(address)})
            photos = self.photo_tiles(ids, names)
        folders.sort(key=lambda x: (natural(x["name"]), natural(x["where"])))
        return {"path": [{"id": "", "name": self.TOP}], "folders": folders, "photos": photos, "total": total, "filtered": True, "everywhere": True, "unread": unread}

    def photo_tiles(self, ids, names):
        """These photos with their places, for a page with photos of many folders. Needs the lock."""
        tiles = []
        for key in ids:
            source = next((x for x in names if key in self.sources[x]), None)
            if source:  # or it was deleted meanwhile
                path = self.sources[source][key]
                tiles.append({"id": key, "name": readable(os.path.basename(path)), "mark": self.mark_of(key),
                              "where": readable(source + path[len(str(self.roots[source])):].replace(os.sep, "/"))})
        return tiles

    def browse_found(self, page, text, default_only, wanted=(), limit=None):
        """The folders and photos whose name has all words of the text, and those of a type of favorite that is
        called that. Shaped like a folder of the gallery, with `page` as its id.

        It looks through what this screen shows, with `wanted` only through what the gallery shows with that filter.
        """
        places, ids, total = self.find_named(text, default_only, wanted)
        ids, unread = self.sort(ids, read=not limit)  # not at each key that is pressed
        limit = limit or FOUND_SHOWN
        shown = self.filtered(default_only, wanted)
        with self.lock:
            names = [x for x in self.visible(default_only) if self.folders_in.get(x)]
            trees = {x: (self.tree(x), self.folders_in[x]) for x in names} if shown is None else shown
            folders = [{**self.folder_tile(source, trees[source][0], inside, trees[source][1]), "where": readable(f"{source}/{inside}".strip("/"))}
                       for source, inside in places[:limit] if source in trees and inside in trees[source][0].counts]
            photos = self.photo_tiles(ids[:limit], names)
        return {"path": [{"id": "", "name": self.TOP}, {"id": page, "name": f"Search: {text}"}], "folders": folders, "photos": photos,
                "total": total, "totalFolders": len(places), "filtered": shown is not None, "unread": unread}

    def find_named(self, text, default_only, wanted=()):
        """What browse_found shows: (source, path inside it) of all folders by name, the ids of the first photos by
        folder and file name, and how many photos there are. Nothing on disk is read."""
        words = plain(text).split()
        shown = self.filtered(default_only, wanted)
        cached_as = (text, default_only, wanted if shown is not None else ())
        with self.lock:
            stamp = (self.favorites.version, self.changes, tuple(self.types), tuple(self.type_names.values()))
            known = self.found.get(cached_as)
            if known and known[0] == stamp:
                return known[1:]
            names = [x for x in self.visible(default_only) if self.folders_in.get(x)]
            types = {x for x in self.types if words and all(any(part.startswith(word) for part in plain(self.type_names.get(x, "")).split()) for word in words)}
            type_of = {k: x for k, x in self.favorites.types.items() if x in types}
            files = {source: self.sources[source] for source in names}
            folder_ids = {source: self.tree(source).ids for source in names}
            if shown is None:
                places = [(source, inside) for source in names for inside in self.tree(source).counts]
                groups = {(source, inside): ids for source in names for inside, ids in self.folders_in[source].items()}
                of_type = {}
            else:
                places = [(source, inside) for source in names if source in shown for inside in shown[source][0].counts if inside in folder_ids[source]]
                groups = {(source, inside): list(group) for source in names if source in shown for inside, group in shown[source][1].items()}
                # Those in marked folders are of their type too
                of_type = self.group_favorites(default_only, types) if types else {}
        if not words:
            return [], [], 0

        def is_named(name):
            name = plain(name)
            return all(word in name for word in words)
        folders = [(source, inside) for source, inside in places
                   if is_named(inside.rpartition("/")[2] or source) or type_of.get(folder_ids[source][inside]) in types]
        folders.sort(key=lambda x: (natural(x[1].rpartition("/")[2] or x[0]), natural(x[0]), natural(x[1])))
        if shown is None:
            for place in [x for x in list(self.names) if x[0] not in self.sources or x[1] not in self.folders_in.get(x[0], ())]:
                self.names.pop(place, None)  # the folder is gone
        found, total = {}, 0
        marked = {k for k, x in type_of.items() if x in types}
        for place, ids in groups.items():
            typed = marked if shown is None else of_type.get(place, ())
            # Quicker than each name by itself, because most folders have nothing
            together = self.plain_names(place, ids, files[place[0]], shown is None)
            by_name = all(word in together for word in words)
            if not by_name and not typed:
                continue
            group = [key for key, name in zip(ids, together.split("\n"))
                     if key in typed or (by_name and all(word in name for word in words))]
            if group:
                found[place] = group
                total += len(group)
        # Only those that are shown need their files
        listed, count = {}, 0
        for place in sorted(found, key=self.place_order):
            if count >= FOUND_SHOWN:
                break
            listed[place] = {key: path for key in found[place] if (path := files[place[0]].get(key))}
            count += len(listed[place])
        result = (stamp, folders, self.in_order(listed, FOUND_SHOWN), total)
        with self.lock:
            self.found[cached_as] = result
            while len(self.found) > 4:
                self.found.popitem(last=False)
        return result[1:]

    def plain_names(self, place, ids, files, keep):
        """The names of the photos of a folder as `plain` has them, in lines. They are kept for the next search,
        which comes with the next key. The same ids always have the same names."""
        known = self.names.get(place)
        if not known or known[0] is not ids:
            if known and known[0] == ids:
                names = known[1]  # it was only scanned again
            else:
                paths = (files.get(key, "") for key in ids)
                names = plain("\n".join(x[x.rfind(os.sep) + 1:].replace("\n", " ") for x in paths))
            if not keep:
                return names
            known = self.names[place] = (ids, names)
        return known[1]

    @staticmethod
    def place_order(place):
        source, inside = place
        return natural(source), [natural(part) for part in inside.split("/")]

    @classmethod
    def in_order(cls, groups, limit):
        """The ids of the first photos by folder and file name, from groups as in group_favorites"""
        ids = []
        for group in sorted(groups, key=cls.place_order):
            if len(ids) >= limit:
                break
            ids += sorted(groups[group], key=lambda k: natural(os.path.basename(groups[group][k])))
        return ids[:limit]

    def list_favorites(self, default_only, types):
        """The ids of the photos that are marked with these types themselves, by folder and file name, and how many there are."""
        with self.lock:
            stamp = (self.favorites.version, self.changes)
            known = self.favorite_ids.get((default_only, types))
            if known and known[0] == stamp:
                return known[1:]
            groups = self.group_favorites(default_only, types, False)
        result = (stamp, self.in_order(groups, FAVORITES_SHOWN), sum(map(len, groups.values())))
        with self.lock:
            self.keep(self.favorite_ids, (default_only, types), result)
        return result[1:]

    def group_favorites(self, default_only, types, inside_too=True):
        """The photos of these types of favorites in each folder: {(source, path inside it): {id: file}}. Needs the lock.

        With `inside_too`, also those inside of marked folders."""
        groups = {}
        whole = {x: [] for x in self.visible(default_only) if self.folders_in.get(x)}
        type_of = self.favorites.types.get
        for key, address in self.favorites.folders.items() if inside_too else ():
            source, _, inside = address.partition("/")
            if source in whole and type_of(key) in types:
                whole[source].append(inside)
        for source, chosen in whole.items():
            above = tuple(x + "/" for x in chosen)
            for inside, ids in self.folders_in[source].items() if chosen else ():
                if "" in chosen or inside in chosen or inside.startswith(above):
                    groups[source, inside] = {k: self.sources[source][k] for k in ids}
        for key, address in self.favorites.photos.items():
            source, _, inside = address.partition("/")
            if source in whole and key in self.sources[source] and type_of(key) in types:
                groups.setdefault((source, inside.rpartition("/")[0]), {})[key] = self.sources[source][key]
        return groups

    def playable_favorites(self, default_only, types):
        """The ids of all photos that a slideshow of only these types of favorites plays, in no order."""
        with self.lock:
            stamp = (self.favorites.version, self.changes)
            known = self.playable_ids.get((default_only, types))
            if not known or known[0] != stamp:
                groups = self.group_favorites(default_only, types)
                known = (stamp, {k for group in groups.values() for k in group})
                self.keep(self.playable_ids, (default_only, types), known)
            return known[1]

    def types_there(self, default_only):
        """The types of favorites that at least one photo has, also by being inside of a marked folder. During the first scan, all in use."""
        if self.looking():
            return list(self.types)
        found = set()
        with self.lock:
            names = {x for x in self.visible(default_only) if self.folders_in.get(x)}
            type_of = self.favorites.types.get
            for key, address in self.favorites.folders.items():
                source, _, inside = address.partition("/")
                if type_of(key) not in found and source in names and inside in self.tree(source).counts:
                    found.add(type_of(key))
            for key, address in self.favorites.photos.items():
                source = address.partition("/")[0]
                if type_of(key) not in found and source in names and key in self.sources[source]:
                    found.add(type_of(key))
        return [x for x in self.types if x in found]

    def expects_favorites(self, default_only, types):
        """Whether the first scan may still find favorites, before which other photos shouldn't play."""
        if not self.looking() or self.playable_favorites(default_only, types):
            return False
        sources = {x.partition("/")[0] for kind in (self.favorites.folders, self.favorites.photos) for k, x in list(kind.items()) if self.favorites.types.get(k) in types}
        return self.default in sources if default_only else bool(sources - self.off)

    def still_playing(self, photos, default_only, types):
        """Those of the photos that a slideshow of only these types of favorites still plays."""
        favorites = self.playable_favorites(default_only, types)
        if not favorites:  # it plays the others too
            return photos
        return [k for k in photos if k in favorites]

    def still_shown(self, folders, photos, default_only, types):
        """Those of these folders and photos that the gallery still shows with this filter."""
        favorites = self.playable_favorites(default_only, types)
        if not favorites:
            return [], []
        shown = self.filtered(default_only, types) or {}
        return [k for k in folders if any(k in tree.folders for tree, _ in shown.values())], [k for k in photos if k in favorites]

    def mark(self, folders, photos, kind, default_only):
        """Makes folders and photos this type of favorite, or none with an empty text. A whole source can't be one."""
        whole = False
        with self.lock:
            chosen = {"folders": {}, "photos": {}}
            for name in self.visible(default_only):
                tree = self.tree(name) if folders and self.folders_in.get(name) else None
                for key in folders if tree else ():
                    if key == tree.ids[""]:
                        whole = True
                    elif key in tree.folders:
                        chosen["folders"][key] = f"{name}/{tree.folders[key]}"
                for key in photos:
                    if key in self.sources.get(name, ()):
                        inside = self.sources[name][key][len(str(self.roots[name])):].replace(os.sep, "/").strip("/")
                        chosen["photos"][key] = f"{name}/{inside}"
        if not any(chosen.values()):
            raise ValueError("A whole source can't be marked" if whole else "That isn't there anymore")
        self.favorites.change(chosen, kind, self.types)

    def tree(self, name):
        if name not in self.trees:
            self.trees[name] = Tree(name, self.folders_in[name])
        return self.trees[name]

    def folder_tile(self, source, tree, inside, photos):
        """With the tree and the photos in each folder that it is about, which can be those of a filter"""
        cover = inside
        while cover not in photos:  # then it is from the first folder in it that has photos
            cover = min(tree.children[cover])
        return {"id": tree.ids[inside], "name": readable(inside.rpartition("/")[2] or source), "count": tree.counts[inside], "whole": not inside,
                "hidden": self.tree(source).counts.get(inside, 0) - tree.counts[inside],  # by the filter
                "mark": self.mark_of(tree.ids[inside]),
                "cover": min(photos[cover], key=lambda k: self.sources[source].get(k, ""))}

    def note_move(self, source, key, path):
        self.note_moves(source, [(key, path)])

    def note_moves(self, source, moves):
        with self.lock:
            if source in self.sources:
                self.put(self.sources[source], self.folders_in[source], moves, self.roots[source])
            self.moved.update(((source, key), path) for key, path in moves)
            self.trees.pop(source, None)
            self.select()

    def find_chosen(self, folders, photos, default_only, verb="delete", done="deleted", several=False):
        """The source of these folders and photos, by their ids, and [(path inside it, whether it is a folder)].

        ValueError if they are from several sources, or one is read-only. The verb is for its text.
        With `several`, it returns [(source, path, whether it is a folder)] instead, and they can be from any sources.
        """
        chosen = []  # (source, path inside it, whether it is a folder)
        with self.lock:
            names = [self.default] if default_only else [x for x in self.sources if x not in self.off]
            for key in folders:
                source = next((x for x in names if self.folders_in.get(x) and key in self.tree(x).folders), None)
                if source is None:
                    raise ValueError("That folder isn't there anymore")
                inside = self.trees[source].folders[key]
                if not inside:
                    raise ValueError(f"A whole photo source can't be {done}")
                chosen.append((source, inside, True))
            for key in photos:
                source = next((x for x in names if key in self.sources.get(x, ())), None)
                if source is None:
                    raise ValueError("A photo isn't there anymore. Open the folder again.")
                chosen.append((source, os.path.relpath(self.sources[source][key], self.roots[source]), False))
        if not several and len({source for source, *_ in chosen}) != 1:
            raise ValueError(f"These are from more than one photo source. {verb.capitalize()} those of each source separately.")
        for source in sorted({x[0] for x in chosen}):
            if os.statvfs(self.roots[source]).f_flag & os.ST_RDONLY:
                raise ValueError(f"The source {source} is read-only. To {verb} photos in it, set its path to Read/Write in the container's settings.")
        if several:
            return chosen
        return source, [x[1:] for x in chosen]

    def plan_delete(self, folders, photos, default_only):
        """What would be deleted with these folders and photos, by their ids. Nothing is changed yet.

        The folders are read from disk, so that files that the app doesn't show are known before.
        """
        source, chosen = self.find_chosen(folders, photos, default_only)
        root = str(self.roots[source])
        files, inner = {}, 0  # path inside the source: whether the app shows it
        for inside, is_folder in chosen:
            if not is_folder:
                files[inside] = True
                continue
            for folder, dirs, names in os.walk(os.path.join(root, inside), onerror=self.cant_plan):
                at = os.path.relpath(folder, root)
                links = [x for x in dirs if os.path.islink(os.path.join(folder, x))]  # they can't be moved, but have to be told
                dirs[:] = [x for x in dirs if x not in (self.trash.LEFTOVER_FOLDER, self.trash.FOLDER) and x not in links]
                inner += len(dirs)
                visible = not any(is_system_folder(x) for x in at.split(os.sep))
                for name in names + links:
                    if not self.trash.is_leftover_name(name):
                        files[os.path.join(at, name)] = visible and name not in links and self.is_photo(name)
        if not files:
            raise ValueError("There are no files in there anymore")
        first = chosen[0][0]
        plan = {"source": source, "folders": [x for x, is_folder in chosen if is_folder],
                "label": os.path.basename(first) if len(chosen) == 1 else "", "inside": os.path.dirname(first),
                "files": [(path, shown, version_of(os.path.join(root, path))) for path, shown in sorted(files.items())]}
        name = secrets.token_hex(8)
        self.plans[name] = plan
        while len(self.plans) > 5:
            self.plans.popitem(last=False)
        others = [readable(path.replace(os.sep, "/")) for path, shown in sorted(files.items()) if not shown]
        return {"id": name, "photos": len(files) - len(others), "folders": inner, "others": len(others), "names": others[:OTHERS_NAMED]}

    @staticmethod
    def cant_plan(error):
        raise ValueError(f"The folder {readable(os.path.basename(error.filename))} can't be read, so nothing was deleted")

    @property
    def job(self):
        """The last or current deleting or putting back"""
        return self.jobs.get("files", {})

    def start_job(self, kind, total, work, size=0, **more):
        """Runs `work` in the background, because many files take a while. Only one at a time, and one for indexing."""
        with self.lock:
            slot = kind if kind in ("index", "duplicates") else "files"
            if self.jobs.get(slot, {}).get("running"):
                raise ValueError("The cache is being pre-filled. Stop that first, or wait until it is done." if self.jobs[slot].get("prefill") else
                                 "Other folders are still being indexed. Stop that first, or wait until it is done." if kind == "index" else
                                 "Duplicates are already being searched for" if kind == "duplicates" else
                                 "Other files are still being deleted, moved or put back. Try again when that is done.")
            job = self.jobs[slot] = {"id": secrets.token_hex(8), "kind": kind, "total": total, "done": 0, "failed": 0, "reason": "",
                              "running": True, "stop": False, "item": "", "photos": [], "size": size, "copied": 0,
                              "videos": self.WORD == "video", **more}

        def run():
            try:
                work(job)
            except Exception as error:
                print(f"Stopped working on many files: {error!r}")
                job["reason"] = job["reason"] or "Something went wrong; see the server log"
            finally:
                job["ended"] = time.time()
                job["running"] = False
        threading.Thread(target=run, daemon=True).start()
        return job

    def index(self, folders, photos, default_only, workers, make):
        """Calls `make` for all photos in these folders and further inside, a few at once."""
        paths = {}  # each only once
        with self.lock:
            names = [self.default] if default_only else [x for x in self.sources if x not in self.off]
            for key in folders:
                source = next((x for x in names if self.folders_in.get(x) and key in self.tree(x).folders), None)
                if source is None:
                    raise ValueError("That folder isn't there anymore")
                inside, found = self.tree(source).folders[key], self.sources[source]
                for folder, ids in self.folders_in[source].items():
                    if not inside or folder == inside or folder.startswith(inside + "/"):
                        paths.update((k, found[k]) for k in ids)
            for key in photos:
                path = next((self.sources[x][key] for x in names if key in self.sources.get(x, ())), None)
                if path:  # or it was deleted meanwhile
                    paths[key] = path
        return self.start_job("index", len(paths), lambda job: self.index_files(job, paths, workers, make))

    def index_files(self, job, paths, workers, make):
        """The work of such a job, for these files {id: path}."""
        left, taking = iter(sorted(paths.items(), key=lambda x: x[1])), threading.Lock()  # in this order, a disk has less to search

        def worker():
            while not job["stop"]:
                with taking:
                    key, path = next(left, (None, None))
                if path is None:
                    return
                try:
                    if self.dates:
                        self.dates.index(key, path)
                    make(Path(path))
                    good, reason = True, ""
                except NoSpace as error:
                    job["stop"], job["reason"] = True, str(error)
                    return
                except Exception as error:
                    print(f"Could not index {path}: {error}")
                    good, reason = False, f"Some {self.WORD}s can't be read; see the server log"
                with taking:
                    job["done" if good else "failed"] += 1
                    job["reason"] = job["reason"] or reason
        threads = [threading.Thread(target=worker, daemon=True) for _ in range(workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        if self.dates:
            with self.dates.lock:
                self.dates.save()  # the last ones

    def files_to_prefill(self):
        """{id: path} in the sources that the admin page has on, also those that the filter menu hides for now, and in the default one."""
        with self.lock:
            return {key: path for name, found in self.sources.items() if name not in self.turned_off or name == self.default
                    for key, path in found.items()}

    def each(self, job, source, files, action):
        """Does it with one file after the other, and keeps the lists of photos up to date meanwhile."""
        moves, noted, in_a_row = [], time.time(), 0

        def watch(count, done=False):
            job["copied"] += count
            if job["stop"] and not done:
                raise Stopped("Stopped")
        try:
            for file in files:
                if job["stop"]:
                    break
                try:
                    with self.deleting:  # not for all of them, so that other screens don't wait
                        self.trash.watch = watch
                        try:
                            move = action(file)
                        finally:
                            self.trash.watch = None
                    job["done"] += 1
                    in_a_row = 0
                    if move[0]:
                        moves.append(move)
                        job["photos"].append(move[0])
                except Stopped:
                    break  # that file stayed where it was
                except ValueError as error:
                    job["failed"] += 1
                    job["reason"] = self.words(str(error))
                    in_a_row += 1
                    if isinstance(error, NoSpace) or in_a_row >= GIVE_UP_AFTER:
                        break
                if time.time() - noted > 2:  # not each time, because there can be a million photos
                    self.note_moves(source, moves)
                    moves, noted = [], time.time()
        finally:
            self.note_moves(source, moves)
            with self.lock:
                self.neighbors.clear()

    def delete_many(self, name, default_only, ondeleted):
        plan = self.plans.get(name)
        if not plan or (default_only and plan["source"] != self.default):
            raise ValueError("Too much has changed since the question. Please try again.")
        source, root = plan["source"], self.roots[plan["source"]]
        item = {"id": secrets.token_hex(8), "photo": "", "source": source, "inside": plan["inside"], "name": plan["label"],
                "copy": "", "version": "", "count": 0, "folders": plan["folders"], "here": True, "tidy": True, **({"video": True} if self.WORD == "video" else {})}

        def move(file):
            inside, shown, version = file
            path = os.path.join(root, inside)
            key = self.photo_id(f"{source}/{inside.replace(os.sep, '/')}") if shown else ""
            moved = {"photo": key, **self.trash.move(path, source, root, version)}
            self.trash.add_to(item, moved)
            ondeleted(Path(path), version)
            return key, None

        def work(job):
            job["item"] = item["id"]
            try:
                self.each(job, source, plan["files"], move)
            finally:
                if item["count"]:
                    with self.deleting:
                        if not item["name"]:
                            item["name"] = f"{item['count']} files"
                        self.trash.save()
                    timer = threading.Timer(TIDY_MANY_AFTER, self.tidy, [item])
                    timer.daemon = True
                    timer.start()

        job = self.start_job("delete", len(plan["files"]), work, sum(size_in(version) for *_, version in plan["files"]))
        self.plans.pop(name, None)
        return job

    def undelete_many(self, item):
        source, root = item["source"], self.roots[item["source"]]
        files = self.trash.files_of(item)
        item.pop("tidy", None)  # its folders are needed again

        def restore(file):
            self.trash.restore_file(file, root, lambda: self.trash.take_from(item, file))
            return file["photo"], os.path.join(str(root), file["inside"], file["name"])

        def work(job):
            job["item"] = item["id"]
            try:
                self.each(job, source, files, restore)
            finally:
                with self.deleting:
                    self.trash.refresh(item)

        return self.start_job("undelete", len(files), work, sum(size_in(x["version"]) for x in files))

    def tidy(self, item):
        """Removes the folder of a deleted photo, if that is empty now."""
        if item.get("video", False) != (self.WORD == "video"):
            return
        with self.deleting:
            root = self.roots.get(item["source"])
            if item.pop("tidy", False) and root:
                root = os.path.realpath(root)
                folders = [os.path.normpath(os.path.join(root, item["inside"]))]
                # Those that duplicates were in, the innermost first
                folders += [os.path.normpath(os.path.join(root, x)) for x in sorted(item.pop("emptied", ()), key=len, reverse=True)]
                for inside in item.get("folders", ()):  # with the empty ones in them, from the inside out
                    folders = [x for x, *_ in os.walk(os.path.join(root, inside), topdown=False)] + folders
                for folder in folders:
                    if os.path.isdir(folder) and os.path.realpath(folder) == folder:  # not if it became a link meanwhile
                        self.trash.tidy(folder, root)
                self.trash.save()

    def relocate(self, source, files, folders, to):
        """Follows files and folders that were moved from a source to `to`, which can be the same one: {old path inside it: new one}
        and [(old, new)]. Without `to`, they are in no source of this library anymore.

        Returns {old id: (new id, old path, new path)} of the photos, and why their marks could not be saved, or an empty text.
        """
        root, found = str(self.roots[source]), {}
        with self.lock:
            photos, inside_of = self.sources.get(source, {}), self.folders_in.get(source, {})
            renamed = {}  # old path inside: new one
            for old, new in files.items():
                if self.photo_id(f"{source}/{old}") in photos:
                    renamed[old] = new
            for old, new in folders:
                for inside, ids in inside_of.items():
                    if inside == old or inside.startswith(old + "/"):
                        for key in ids:
                            path = photos[key][len(root):].replace(os.sep, "/").strip("/")
                            renamed[path] = new + path[len(old):]
            for old, new in renamed.items():
                key = self.photo_id(f"{source}/{old}")
                found[key] = (self.photo_id(f"{to}/{new}"), photos[key], os.path.join(str(self.roots[to]), new)) if to else ("", photos[key], "")
        problem = ""
        try:
            if to:
                self.favorites.relocate(source, files, folders, to)
        except ValueError as error:
            problem = str(error)
        if self.dates:
            self.dates.relocate({old: new for old, (new, *_) in found.items() if new})
        # In this order, because a photo can get the name that another one just had
        self.note_moves(source, [(old, None) for old in found])
        if to:
            self.note_moves(to, [(new, path) for new, _, path in found.values()])
        with self.lock:
            self.neighbors.clear()
        return found, problem

    def clear_deleted(self):
        """Empties only the list of deleted media. All files stay where they are."""
        if self.job.get("running"):
            raise ValueError("Photos are still being deleted or put back. Try again when that is done.")
        for item in list(self.trash.items):
            self.tidy(item)  # nothing can be undone anymore, so emptied folders don't have to wait
        with self.deleting:
            self.trash.items = []
            self.trash.save()

    def tidy_after_restart(self):
        for item in list(self.trash.items):
            self.tidy(item)

    def listing(self):
        return [{"name": name, "photos": len(found), "on": name not in self.turned_off,
                 "hidden": name in self.off and name not in self.turned_off}
                for name, found in sorted(self.sources.items(), key=lambda item: item[0].lower())]

    def looking(self):
        """Whether the first scan is still running."""
        return not self.scanned

    def has_shield(self):
        """With a single source, the shield has nothing to hide. One that is off or empty counts too."""
        return len(self.roots) != 1

    def problem(self, default_only=False, types=()):
        """What to change if there are no photos because of the setup, or an empty text."""
        if default_only and not self.default:
            return "No default photo source is chosen. Choose one on the admin page, or turn off the shield."
        if self.looking() and (not (self.default_ids if default_only else self.ids)
                               or types and self.expects_favorites(default_only, types)):
            return "Looking for photos. This can take a while if there are many."
        if not self.sources:
            if os.path.isdir(OLD_PHOTOS):
                return ("Photos are no longer read from /photos. In the container's settings, change the "
                        "container path /photos to /sources/Photos.")
            return "No photo sources found. Add a photo folder to the container, for example as /sources/Photos."
        if default_only:
            if self.default_ids:
                return ""
            if self.default in self.sources:
                return f"The default photo source {self.default} has no photos."
            return f"The default photo source {self.default} isn't there. Check the container's settings."
        if all(name in self.off for name in self.sources):
            return "All photo sources are turned off. Turn one on at the admin page."
        return ""

    def batch(self, client, default_only=False, types=()):
        """Shuffled playback: every photo is shown once before any repeats. New ones join in right away.

        With `types`, only these types of favorites play, or everything if there are none. The default source stays the only one then too.
        """
        if not self.refresh_and_check(default_only, types):
            return []
        favorites = self.playable_favorites(default_only, types) if types else None
        with self.lock:
            ids = list(favorites) if favorites else self.default_ids if default_only else self.ids
            place = (client, default_only, types if favorites else ())
            if place[2]:  # only the last filter of each screen is kept
                for old in [x for x in self.shown if x[:2] == place[:2] and x[2] not in ((), place[2])]:
                    del self.shown[old]
            shown = self.shown.setdefault(place, set())
            picked = self.pick(ids, shown)
            if not picked:
                shown.clear()
                picked = self.pick(ids, shown)
            shown.update(picked)
            return [(k, self.file(k)) for k in picked]

    def refresh_and_check(self, default_only, types):
        """Scans again if it is time for that. Returns whether photos can play already."""
        if not (self.default_ids if default_only else self.ids) or time.time() - self.scanned > self.rescan:
            self.scan_soon()
        return not (types and self.expects_favorites(default_only, types))

    def playing(self, default_only, types):
        """The ids of all photos that the slideshow plays, for the Picture Wall."""
        if not self.refresh_and_check(default_only, types):
            return []
        favorites = self.playable_favorites(default_only, types) if types else None
        with self.lock:
            return list(favorites or (self.default_ids if default_only else self.ids))

    @staticmethod
    def pick(ids, shown):
        """Random photos that aren't in `shown`."""
        picked = set()
        for _ in range(BATCH * 40 if len(ids) > BATCH * 40 else 0):  # quick, unless few are left
            key = random.choice(ids)
            if key not in shown:
                picked.add(key)
                if len(picked) == BATCH:
                    return list(picked)
        left = [k for k in ids if k not in shown]
        return random.sample(left, min(BATCH, len(left)))


class Videos(Library):
    """The videos of their own sources. They are only in the gallery. Their folders can't be deleted."""
    WORD, EXTENSIONS, TOP = "video", VIDEO_EXTENSIONS, "Video Folders"
    NEEDS_ONE = False

    def __init__(self, parent, rescan_seconds, off, hidden, default, photos, favorites):
        super().__init__({}, parent, rescan_seconds, off, hidden, default, photos.trash, favorites)
        # Both use the same list of deleted media, so only one of them can change it at a time
        self.lock, self.deleting, self.jobs = photos.lock, photos.deleting, photos.jobs

    def words(self, text):
        """The messages about deleting are the same ones"""
        return re.sub(r"\b([Pp])hoto", lambda x: "Video" if x[1] == "P" else "video", text)

    def plan_delete(self, folders, photos, default_only):
        if folders:
            raise ValueError("Folders of videos can't be deleted")
        return super().plan_delete([], photos, default_only)

    def refresh(self):
        """Nothing plays by itself here, so new videos are looked for when someone opens a folder."""
        if self.scanned and time.time() - self.scanned > self.rescan:
            self.scan_soon()

    def on_wall(self, default_only):
        """The ids of all videos for the Picture Wall"""
        self.refresh()
        with self.lock:
            return list(self.default_ids if default_only else self.ids)

    def has_any(self, default_only):
        """Whether a screen has something to show, or may have it once the first scan has ended"""
        return any(self.sources.get(x) or (self.looking() and x in self.sources) for x in self.visible(default_only))

    def problem(self, default_only=False, types=()):
        if default_only and not self.has_any(True):
            return "There are no videos to show here."  # and no more than that, because the shield is on
        if not self.sources:
            return "" if self.looking() else "No video folders found. Add one to the container, for example as /videos/Videos."
        if all(name in self.off for name in self.sources):
            where = "at the admin page" if self.turned_off.issuperset(self.sources) else "in the filter menu"
            return f"All video sources are turned off. Turn one on {where}."
        if self.looking() and not self.ids:
            return "Looking for videos. This can take a while if there are many."
        return ""


class Tree:
    """The folders of a source that have photos in them or further inside."""

    def __init__(self, source, photos):
        self.counts, self.children = {}, {}  # by the path inside the source, which is empty for the source itself
        for inside, ids in photos.items():
            while True:
                new = inside not in self.counts
                self.counts[inside] = self.counts.get(inside, 0) + len(ids)
                if not inside:
                    break
                above = inside.rpartition("/")[0]
                if new:
                    self.children.setdefault(above, []).append(inside)
                inside = above
        self.ids = {inside: Library.photo_id(f"folder:{source}/{inside}") for inside in self.counts}
        self.folders = {key: inside for inside, key in self.ids.items()}


def log(text):
    """In one piece, so that lines from different threads don't get mixed."""
    print(text + "\n", end="", flush=True)


def number(count, word):
    return f"{count:,} {word}{'' if count == 1 else 's'}"


def seconds_since(began):
    return number(round(time.monotonic() - began), "second")


def log_start(libraries, server, where):
    """Shows in the log how the first scans are going, and at the end whether the web server answers."""
    began = shown = time.monotonic()
    while waiting := [x for x in libraries if not x.started.is_set()]:
        waiting[0].started.wait(max(0, shown + PROGRESS_SECONDS - time.monotonic()))
        if time.monotonic() - shown >= PROGRESS_SECONDS:
            shown = time.monotonic()
            looking = [x.amount(list(x.seen.values())) for x in libraries if not x.started.is_set() and x.seen]
            if looking:
                log(f"Still looking: {' and '.join(looking)} so far ({seconds_since(began)})")
    log(f"Found {' and '.join(number(len(x.ids), x.WORD) for x in libraries if x.sources or x.WORD == 'photo')} "
        f"in {seconds_since(began)}")
    failed = [x for x in libraries if x.failed]
    for x in failed:
        log(f"WARNING: looking for {x.WORD}s stopped early: {x.failed!r}")
    problem = check_server(*server.server_address[:2])
    if problem:
        log(f"WARNING: the web server does not answer on {where}: {problem}")
    elif failed:
        log(f"The web server is active on {where}, but some files may be missing")
    else:
        log(f"READY: the web server is active and answering on {where}")


def check_server(host, port):
    """Asks the server for its settings, as a screen does. Returns what is wrong, or an empty text."""
    problem = ""
    for attempt in range(3):
        if attempt:
            time.sleep(2)
        connection = HTTPConnection("127.0.0.1" if host == "0.0.0.0" else host, port, timeout=10)
        try:
            connection.request("GET", "/api/Config")
            status = connection.getresponse().status
            if status == 200:
                return ""
            problem = f"status {status}"
        except (OSError, HTTPException) as error:
            problem = str(error) or repr(error)
        finally:
            connection.close()
    return problem


def is_system_folder(name):
    """Whether the app never shows this folder or what is in it"""
    name = name.lower()
    return name in SYSTEM_FOLDERS or name.startswith(SYSTEM_STARTS)


def readable(name):
    """Names in an old encoding have bytes that can't be sent as text."""
    return name.encode("utf-8", "replace").decode()


def natural(name):
    """Sorts photo 2 before photo 10, like file managers do."""
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part) for part in re.split(r"(\d+)", name.lower()) if part], name


def plain(text):
    """For searching: capitals and accents make no difference."""
    if text.isascii():
        return text.lower()
    return "".join(x for x in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(x))


def version_of(path):
    """Changes when a file does, or is empty if it can't be read."""
    try:
        info = os.stat(path, follow_symlinks=False)
        return f"{info.st_mtime_ns}-{info.st_size}"
    except OSError:
        return ""


LISTED = 50  # deleted media that can be put back on the screen
MOVE_PATHS = tuple(f"/api/admin/move/{x}" for x in ("folders", "plan", "start", "rename", "undo"))
LONGEST_PART = 5000  # of the list that they are in, in one answer
NEARBY = 30  # photos on each side that a screen gets to go through
TIDY_AFTER = 10  # seconds after a delete, when its undo is over
TIDY_MANY_AFTER = 15  # the same for many files at once, whose undo shows longer
OTHERS_NAMED = 500  # files that the app doesn't show, in the question before they are deleted
GIVE_UP_AFTER = 10  # files in a row that can't be deleted or put back


# In the order that they have until it is changed on the admin page, and how they look until then:
# name, icon in icons.json.gz, and the colors of the splash when a photo gets it
STANDARD_LOOKS = {
    "favorite": ("Favorite", "heart", ("#ff2d46", "#ff7a8a")),
    "architecture": ("Architecture", "bank", ("#b08a5b", "#dcc3a1")),
    "animals": ("Animals", "paw", ("#a8693a", "#d9a67e")),
    "events": ("Events", "calendar-star", ("#4f63f0", "#a5b0fa")),
    "food": ("Food & Drink", "silverware-fork-knife", ("#f2b01e", "#ffdb85")),
    "jewelry": ("Jewelry", "ring", ("#19bfd3", "#93e6ef")),
    "landscape": ("Landscape", "image-filter-hdr", ("#2fb55c", "#8edda8")),
    "macro": ("Macro", "flower", ("#f0559f", "#fab0d2")),
    "party": ("Party", "party", ("#c04df0", "#e2a8fa")),
    "portraits": ("Portraits", "account", ("#e8745a", "#f7b9aa")),
    "travel": ("Travel", "bag-suitcase", ("#12a594", "#83dbd0")),
    "transportation": ("Transportation", "car", ("#2f8dff", "#8cc0ff")),
    "shoes": ("Fashion", "high-heel", ("#f58a1f", "#ffc585")),
}
FAVORITE_TYPES = tuple(STANDARD_LOOKS)  # all that there ever were. The app has MOST_TYPES of them, see keep_types.
OLD_TYPES = {"auto": "transportation"}  # from older versions, and what they are now
MOST_TYPES = 10
DROPPED_FIRST = ("architecture", "events", "macro")
MOST_TOP = 4  # of those that a click goes through
LONGEST_TYPE_NAME = 24  # characters
FAVORITES_SHOWN = 50_000  # more would be too much for a browser
# Stands for the id of a folder, with the text of a search after it
SEARCH = "search:"
FOUND_SHOWN = 5_000  # folders, and as many photos
LONGEST_SEARCH = 200  # characters


class Favorites:
    """The folders and photos that are favorites, each of one type. They are the same ones on all screens.

    They are kept by their source and path, also while they aren't there, because a disk can be
    missing for a while and a deleted photo can be put back.
    """
    KINDS = {"folders": "folder:", "photos": ""}  # and what the address that their id is made of starts with
    LIMIT = 100_000

    def __init__(self, path=None):
        self.path, self.version = path, 0
        self.folders, self.photos = {}, {}  # id: source and path inside it
        self.types = {}  # id: its type
        self.whole = []  # (type, source) of whole sources. Older versions could mark those. They don't count, but stay in the file.
        self.lock = threading.Lock()
        if not path or not path.exists():
            return
        try:
            stored = json.loads(path.read_text())
            # The first type is at the top, where versions with only that one look for it
            for name in (*OLD_TYPES, *FAVORITE_TYPES):
                items = stored if name == FAVORITE_TYPES[0] else stored.get("types", {}).get(name, {})
                for kind, prefix in self.KINDS.items():
                    for address in items.get(kind, ()):
                        if kind == "folders" and not str(address).partition("/")[2]:
                            self.whole.append((OLD_TYPES.get(name, name), str(address)))
                            continue
                        key = Library.photo_id(prefix + str(address))
                        getattr(self, kind)[key] = str(address)
                        self.types[key] = OLD_TYPES.get(name, name)
        except (ValueError, TypeError, AttributeError) as error:
            self.folders, self.photos, self.types, self.whole = {}, {}, {}, []
            backup = path.with_suffix(".bad")
            path.replace(backup)
            print(f"Could not read {path.name} ({error}); moved it to {backup.name}")

    def change(self, chosen, name, in_use):
        """Makes these the type `name`, or none with an empty text. Then those of a type that isn't in use stay what they are."""
        with self.lock:
            new, types = {}, dict(self.types)
            for kind in self.KINDS:
                items = new[kind] = dict(getattr(self, kind))
                for key, address in chosen[kind].items():
                    if name:
                        items[key], types[key] = address, name
                    elif types.get(key) in in_use:
                        del items[key], types[key]
            if name and len(types) > max(self.LIMIT, len(self.types)):
                raise ValueError(f"There can be at most {self.LIMIT:,} favorites. Mark their folder instead.")
            self.save(new, types)

    def relocate_folders(self, old, new, keep):
        """Only the marks of a folder and of those in it, with their addresses. With `keep`, they also stay at the old place."""
        with self.lock:
            prefix, folders, types = self.KINDS["folders"], dict(self.folders), dict(self.types)
            for key, address in self.folders.items():
                if address == old or address.startswith(old + "/"):
                    there = new + address[len(old):]
                    kind = types[key]
                    if not keep:
                        del folders[key], types[key]
                    folders[Library.photo_id(prefix + there)], types[Library.photo_id(prefix + there)] = there, kind
            if folders != self.folders:
                self.save({"folders": folders, "photos": self.photos}, types)

    def relocate(self, source, files, folders, to):
        """The marks go along when something was moved, see Library.relocate. What is at the new place has no other mark."""
        above = tuple((old + "/", new + "/") for old, new in folders)
        new_files, new_folders = set(files.values()), tuple(new for _, new in above)

        def place(inside, is_folder):
            if not is_folder and inside in files:
                return files[inside]
            path = inside + "/"
            return next((new + inside[len(old):] if len(path) > len(old) else new[:-1] for old, new in above if path.startswith(old)), None)
        with self.lock:
            new, types, changed = {}, {}, False
            for kind, prefix in self.KINDS.items():
                moved, items = {}, {}
                for key, address in getattr(self, kind).items():
                    name, _, inside = address.partition("/")
                    there = place(inside, kind == "folders") if name == source else None
                    if there is not None:
                        address = f"{to}/{there}"
                        moved[Library.photo_id(prefix + address)] = address, self.types[key]
                    elif name == to and (kind == "photos" and inside in new_files or (inside + "/").startswith(new_folders)):
                        changed = True  # of something that was there before
                    else:
                        items[key], types[key] = address, self.types[key]
                for key, (address, kind_of) in moved.items():
                    items[key], types[key], changed = address, kind_of, True
                new[kind] = items
            if changed:
                self.save(new, types)

    def clear(self, name):
        """Removes all marks of this type"""
        with self.lock:
            types = {k: x for k, x in self.types.items() if x != name}
            if len(types) < len(self.types):
                self.save({kind: {k: x for k, x in getattr(self, kind).items() if k in types} for kind in self.KINDS}, types)

    def counts(self):
        """How many folders and files have each type"""
        return Counter(self.types.values())

    def save(self, new, types):
        """Needs the lock"""
        if self.path:
            by_type = {x: {kind: [] for kind in self.KINDS} for x in FAVORITE_TYPES}
            for kind, items in new.items():
                for key, address in items.items():
                    by_type[types[key]][kind].append(address)
            for kind, address in self.whole:
                by_type[kind]["folders"].append(address)
            stored = {**by_type.pop(FAVORITE_TYPES[0]), "types": {k: v for k, v in by_type.items() if any(v.values())}}
            try:
                temp = self.path.with_suffix(".tmp")
                temp.write_text(json.dumps(stored, indent=1))
                temp.replace(self.path)
            except OSError as error:
                raise ValueError(f"The favorites can't be saved: {error.strerror}")
        self.folders, self.photos, self.types = new["folders"], new["photos"], types  # replaced as a whole, so others can read them meanwhile
        self.version += 1


class NoSpace(ValueError):
    """The disk is full, so there is no use in trying the next file."""


class Stopped(ValueError):
    """Someone pressed Stop while a file was copied."""


def size_in(version):
    return int(version.rpartition("-")[2] or 0)


class Trash:
    """The hidden folder for deleted media in each source, so that files only have to be renamed.

    Earlier versions copied them to one folder outside of the sources. Those can still be put back from there.
    Nothing in here ever removes a photo that wasn't moved or copied there first.
    """
    FOLDER = ".alpvio-trash"  # sources are never searched in it, see SYSTEM_FOLDERS
    LEFTOVERS = ("thumbs.db", "desktop.ini", ".ds_store")  # and "._" files, which computers make by themselves
    LEFTOVER_FOLDER = "@eaDir"

    def __init__(self, folder, list_path):
        self.folder, self.list_path = folder, list_path  # folder: the one of earlier versions, or None
        self.libraries = {}  # photo or video: its Library
        self.records = list_path.with_name("deleted-together")  # a file for each entry of many files, with a line for each of them
        self.items = []  # the last deleted media, newest first
        self.watch = None  # called with the number of bytes while a file is copied and compared, and can stop that
        try:
            items = json.loads(list_path.read_text())
            texts = ("id", "photo", "source", "inside", "name", "copy", "version")
            self.items = [x for x in items if all(isinstance(x.get(k), str) for k in texts)][:LISTED]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, TypeError) as error:
            print(f"Can't read the list of deleted media: {error}")

    def save(self):
        try:
            temp = self.list_path.with_suffix(".tmp")
            temp.write_text(json.dumps(self.items, indent=2))
            temp.replace(self.list_path)
            listed = {item["id"] for item in self.items}
            for file in self.records.glob("*.jsonl"):
                if re.fullmatch(r"[0-9a-f]{16}", file.stem) and file.stem not in listed:
                    file.unlink()
        except OSError as error:
            print(f"Can't save the list of deleted media: {error}")

    # Many files that were deleted together are one entry. It has a `count`, and its photo and copy are those of
    # the first file. All files are in a file of their own, where a line is added for each one that is moved.

    def record(self, item, line):
        with open(self.records / f"{item['id']}.jsonl", "a") as file:
            file.write(json.dumps(line) + "\n")

    def add_to(self, item, moved):
        try:
            self.records.mkdir(exist_ok=True)
            self.record(item, moved)
        except OSError as error:  # it is safe in the folder, but can only be put back by hand
            print(f"Can't save the list of deleted media: {error}")
            raise NoSpace("The list of deleted media can't be saved, so nothing more was deleted")
        item["count"] += 1
        if not item["photo"]:
            item.update({k: moved[k] for k in ("photo", "copy", "version")})
        if item["count"] == 1:
            self.remember(item)

    def take_from(self, item, file):
        try:
            self.record(item, {"back": file["copy"]})
        except OSError as error:
            print(f"Can't save the list of deleted media: {error}")

    def files_of(self, item):
        files = {}
        try:
            with open(self.records / f"{item['id']}.jsonl") as lines:
                for line in lines:
                    try:
                        file = json.loads(line)
                    except ValueError:
                        continue  # cut off when the server was stopped
                    if "back" in file:
                        files.pop(file["back"], None)
                    else:
                        files[file["copy"]] = file
        except OSError as error:
            print(f"Can't read the list of deleted media: {error}")
        return list(files.values())

    def refresh(self, item):
        """After files of an entry were put back"""
        files = self.files_of(item)
        if files:
            first = next((x for x in files if x["photo"]), files[0])
            item.update({"count": len(files), **{k: first[k] for k in ("photo", "copy", "version")}})
        else:
            self.items = [x for x in self.items if x["id"] != item["id"]]
        self.save()

    def remember(self, item):
        self.items = [item, *self.items][:LISTED]
        self.save()

    def place(self, item, root=None):
        """The trash folder that this deleted photo is in, or None if that isn't known. `root` is its source."""
        if not item.get("here"):
            return os.path.realpath(self.folder) if self.folder else None
        root = root or self.libraries["video" if item.get("video") else "photo"].roots.get(item["source"])
        return os.path.join(os.path.realpath(root), self.FOLDER) if root else None

    def file(self, item):
        """The path of a deleted photo, or None if it was removed or replaced by hand."""
        place = self.place(item)
        if not place:
            return None
        path = os.path.join(place, item["copy"])
        try:
            if os.path.realpath(path) == path and stat.S_ISREG(os.lstat(path).st_mode) and version_of(path) == item["version"]:
                return path
        except OSError:
            pass
        return None

    def listing(self, only=None):
        """Those that can still be put back. A shielded screen only gets the default sources, of photos and of videos."""
        def is_there(item):
            return os.path.isdir(self.place(item) or "") if "count" in item else self.file(item)
        return [item for item in list(self.items)
                if (not only or item["source"] == only[item.get("video", False)]) and is_there(item)]

    def find(self, name, only):
        item = next((x for x in self.listing(only) if x["id"] == name), None)
        if not item:
            raise ValueError("That photo isn't in the trash folder anymore")
        return item

    def problem(self):
        """Why nothing can be deleted, or an empty text."""
        roots = [root for library in self.libraries.values() for root in library.roots.values()]
        if roots and all(self.is_read_only(root) for root in roots):
            return "All sources are read-only. To delete in one, set its path to Read/Write in the container's settings."
        return ""

    @staticmethod
    def is_read_only(folder):
        try:
            return bool(os.statvfs(folder).f_flag & os.ST_RDONLY)
        except OSError:
            return True  # it isn't there

    def clean_up(self):
        """Removes copies that weren't finished when the server was stopped. Their originals are still in place."""
        places = [os.path.join(root, self.FOLDER) for library in self.libraries.values() for root in library.find_folders().values()]
        for place in places + ([os.path.join(self.folder, "Videos")] if self.folder else []):
            for folder, _, names in os.walk(place):
                for name in names:
                    if re.fullmatch(r"\.[0-9a-f]{16}\.partial", name):
                        try:
                            os.unlink(os.path.join(folder, name))
                        except OSError as error:
                            print(f"Can't remove an unfinished copy: {error}")

    def move(self, path, source, root, version):
        """Returns where the photo was and where it is now."""
        folder, name = os.path.split(path)
        real_root = os.path.realpath(root)
        inside = os.path.relpath(folder, root)
        real = os.path.normpath(os.path.join(real_root, inside))
        # Nothing outside the source is touched, also if a folder became a link since the last scan
        if os.path.realpath(folder) != real or os.path.commonpath([real, real_root]) != real_root:
            raise ValueError("That photo is behind a link, so it can't be deleted here")
        try:
            place = os.open(real, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError:
            raise ValueError("The folder of that photo can't be read")
        try:
            if os.fstatvfs(place).f_flag & os.ST_RDONLY:
                raise ValueError(f"The source {source} is read-only. To delete photos in it, set its path to Read/Write in the container's settings.")
            if not os.access(real, os.W_OK | os.X_OK):
                raise ValueError("The app has no permission to remove photos from that folder")
            copy = self.take(place, name, real_root, inside, version)
        finally:
            os.close(place)
        return {"id": secrets.token_hex(8), "source": source, "inside": "" if inside == "." else inside, "name": name,
                "copy": os.path.relpath(copy, os.path.join(real_root, self.FOLDER)), "version": version_of(copy), "here": True, "tidy": True}

    def take(self, place, name, root, inside, version):
        """Moves a photo to the trash folder of its source. `place` is its open folder, so that it can't be swapped meanwhile."""
        try:
            original = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=place)
        except FileNotFoundError:
            raise ValueError("That photo isn't there anymore")
        except OSError as error:
            raise ValueError("That photo is a link, so it can't be deleted here" if error.errno == errno.ELOOP
                             else "The app has no permission to read that photo")
        made, temp, final = [], None, None
        try:
            before = os.fstat(original)
            if not stat.S_ISREG(before.st_mode):
                raise ValueError("That isn't a normal file")
            if version != f"{before.st_mtime_ns}-{before.st_size}":
                raise ValueError("That photo has changed since you opened it, so it was not deleted")
            try:
                target = self.make_folder(root, os.path.join(self.FOLDER, inside), made)
            except PermissionError:
                raise ValueError(f"The app has no permission to make the trash folder {self.FOLDER} in that source")
            moved = self.rename_to_free_name(name, target, place)
            if moved:
                if self.watch:
                    self.watch(before.st_size, done=True)
                return moved
            # A folder in the source can be on another disk or a mount of its own. Then the file has to be copied.
            temp = os.path.join(target, f".{secrets.token_hex(8)}.partial")
            self.copy(original, temp, before)
            final = self.free_name(target, name)
            os.replace(temp, final)
            temp = None
            self.sync_folder(target)
            now = os.stat(name, dir_fd=place, follow_symlinks=False)
            if (now.st_size, now.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
                raise ValueError("That photo has changed since you opened it, so it was not deleted")
            os.unlink(name, dir_fd=place)
            return final
        except (OSError, ValueError) as error:
            if final and not temp and not self.is_there(name, place):
                raise ValueError("The original is gone, so its copy stays in the trash folder")
            self.take_back((temp, final), made)
            if isinstance(error, ValueError):
                raise
            print(f"Could not delete a photo: {error}")
            if error.errno in (errno.ENOSPC, errno.EDQUOT):
                raise NoSpace("There is no space left for the trash folder. The photo was not deleted.")
            raise ValueError(f"The photo was not deleted: {error.strerror}")
        finally:
            os.close(original)

    @classmethod
    def rename_to_free_name(cls, name, folder, place):
        """Returns the new path, or None if it is on another disk."""
        for path in cls.names_for(folder, name):
            try:
                return path if cls.rename(name, path, place) else None
            except FileExistsError:
                pass

    @staticmethod
    def rename(old, new, place=None):
        """Never replaces a file, but raises FileExistsError. Returns False if the new path is on another disk."""
        if os.path.lexists(new):
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), new)
        try:
            # Also not one that was made since then, where the system and the disk can do that
            if RENAME and RENAME(AT_FDCWD if place is None else place, os.fsencode(old), AT_FDCWD, os.fsencode(new), 1) == 0:
                return True
            error = ctypes.get_errno() if RENAME else errno.ENOSYS
            if error not in (errno.ENOSYS, errno.EINVAL, errno.ENOTSUP):
                raise OSError(error, os.strerror(error), new)
            os.rename(old, new, src_dir_fd=place)
            return True
        except OSError as error:
            if error.errno == errno.EXDEV:
                return False
            raise

    @staticmethod
    def is_there(name, place):
        try:
            os.stat(name, dir_fd=place, follow_symlinks=False)
            return True
        except OSError:
            return False  # or unknown, and then the copy has to stay as well

    @staticmethod
    def take_back(files, folders):
        """After a failure, removes what was made."""
        for file in files:
            if file:
                try:
                    os.unlink(file)
                except OSError:
                    pass
        for folder in reversed(folders):
            try:
                os.rmdir(folder)
            except OSError:
                pass

    @staticmethod
    def make_folder(root, inside, made):
        """Makes the folders that are missing below the root, with the permissions of the one above."""
        folder = root
        for part in os.path.normpath(inside).split(os.sep):
            if part == ".":
                continue
            if part == "..":
                raise ValueError("That folder is outside of the source")
            above, folder = folder, os.path.join(folder, part)
            try:
                os.mkdir(folder)
                made.append(folder)
            except FileExistsError:
                if os.path.islink(folder) or not os.path.isdir(folder):
                    raise ValueError(f"Something else has the name of the folder {part}")
                continue
            try:
                os.chmod(folder, stat.S_IMODE(os.stat(above).st_mode) & 0o777)
            except OSError:
                pass  # not possible everywhere
        return folder

    def restore(self, item, root):
        def forget():
            self.items = [x for x in self.items if x["id"] != item["id"]]
            self.save()
        self.restore_file(item, root, forget)

    def restore_file(self, item, root, ondone):
        """Puts a deleted file back. If it has to be copied, the one in the trash is only removed after they were compared."""
        gone = "That photo can't be read in the trash folder"
        root, trash = os.path.realpath(root), self.place(item, root)
        if not trash:
            raise ValueError(gone)
        path = os.path.join(trash, item["copy"])
        try:
            if os.path.realpath(path) != path:
                raise ValueError(gone)
            original = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            raise ValueError(gone)
        made, temp, final = [], None, None
        try:
            info = os.fstat(original)
            if item["version"] != f"{info.st_mtime_ns}-{info.st_size}":
                raise ValueError("That photo has changed in the trash folder, so it was not put back")
            if os.statvfs(root).f_flag & os.ST_RDONLY:
                raise ValueError(f"The source {item['source']} is read-only now, so the photo can't be put back")
            folder = self.make_folder(root, item["inside"] or ".", made)
            wanted = os.path.join(folder, item["name"])
            taken = "Another file has the name of that photo now, so it was not put back"
            if os.path.lexists(wanted):
                raise ValueError(taken)
            try:
                renamed = self.rename(path, wanted)
                if not renamed:
                    temp = os.path.join(folder, f".{secrets.token_hex(8)}.partial")
                    self.copy(original, temp, info)
                    # Takes the name, so that nothing there is ever replaced
                    os.close(os.open(wanted, os.O_WRONLY | os.O_CREAT | os.O_EXCL))
            except FileExistsError:
                raise ValueError(taken)
            if renamed:
                if self.watch:
                    self.watch(info.st_size, done=True)
            else:
                final = wanted
                os.replace(temp, final)
                temp = None
                self.sync_folder(folder)
        except (OSError, ValueError) as error:
            self.take_back((temp, final), made)
            if isinstance(error, ValueError):
                raise
            print(f"Could not put a photo back: {error}")
            if error.errno in (errno.ENOSPC, errno.EDQUOT):
                raise NoSpace("There is no space left in the source, so the photo was not put back")
            raise ValueError("The app has no permission to put the photo back in its folder"
                             if error.errno in (errno.EACCES, errno.EPERM) else
                             f"The photo was not put back: {error.strerror}")
        finally:
            os.close(original)
        ondone()
        try:
            if not renamed:
                os.unlink(path)
            above, last = os.path.dirname(path), root if item.get("here") else trash
            while above != last and above.startswith(last.rstrip(os.sep) + os.sep):
                os.rmdir(above)  # fails if anything is in it
                above = os.path.dirname(above)
        except OSError as error:
            if error.errno != errno.ENOTEMPTY:
                print(f"Put a photo back, but could not clean up: {error}")

    def copy(self, original, temp, info):
        """Copies the file, and reads the copy again to compare it."""
        if shutil.disk_usage(os.path.dirname(temp)).free < info.st_size:
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        watch = self.watch or (lambda count: None)
        digest, again = hashlib.sha256(), hashlib.sha256()
        with open(temp, "xb") as copy:
            while block := os.read(original, 1 << 20):
                digest.update(block)
                copy.write(block)
                watch(len(block) / 2)
            copy.flush()
            os.fsync(copy.fileno())
        with open(temp, "rb") as copy:
            while block := copy.read(1 << 20):
                again.update(block)
                watch(len(block) / 2)
            if again.digest() != digest.digest() or os.path.getsize(temp) != info.st_size:
                raise ValueError("The copy didn't match, so the photo stayed in place")
        try:  # nice to have, but not possible everywhere
            os.utime(temp, ns=(info.st_atime_ns, info.st_mtime_ns))
            os.chmod(temp, stat.S_IMODE(info.st_mode) & 0o777)
        except OSError:
            pass

    @staticmethod
    def names_for(folder, name):
        """Paths with this name, and then with a number, to take the first one that is free."""
        start, end = os.path.splitext(name)
        yield os.path.join(folder, name)
        for number in itertools.count(2):
            yield os.path.join(folder, f"{start} ({number}){end}")

    @classmethod
    def free_name(cls, folder, name):
        """Takes the name by making an empty file, so that nothing there is ever replaced."""
        for path in cls.names_for(folder, name):
            try:
                os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL))
                return path
            except FileExistsError:
                pass

    @staticmethod
    def sync_folder(folder):
        opened = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(opened)
        except OSError:
            pass  # not possible everywhere
        finally:
            os.close(opened)

    def tidy(self, folder, root):
        """Removes the folder if only leftovers of computers are in it, and then those above. Never the source itself."""
        while folder != root and folder.startswith(root.rstrip(os.sep) + os.sep):
            try:
                if os.path.ismount(folder):
                    return
                with os.scandir(folder) as entries:
                    entries = list(entries)
                if not all(self.is_leftover(entry) for entry in entries):
                    return
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        shutil.rmtree(entry.path)
                    else:
                        os.unlink(entry.path)
                os.rmdir(folder)  # fails if anything is left
            except OSError as error:
                return print(f"Kept a folder: {error}")
            folder = os.path.dirname(folder)

    def is_leftover(self, entry):
        if entry.is_dir(follow_symlinks=False):
            return entry.name == self.LEFTOVER_FOLDER
        return entry.is_file(follow_symlinks=False) and self.is_leftover_name(entry.name)

    def is_leftover_name(self, name):
        return name.lower() in self.LEFTOVERS or name.startswith("._")


def date_taken(exif):
    """When the photo was taken, or None if it doesn't say that"""
    taken = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
    try:
        return datetime.strptime(str(taken), "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None


def describe(key, path):
    """Asset JSON in the shape the UI expects, or None if the file is unreadable."""
    try:
        with Image.open(path) as img:
            width, height = img.size
            exif = img.getexif()
            orientation = exif.get(0x0112, 1)
            date = date_taken(exif)
        date = date or datetime.fromtimestamp(path.stat().st_mtime)
    except Exception as error:
        print(f"Skipping {path}: {error}")
        return None
    if orientation in (5, 6, 7, 8):
        width, height = height, width
    stamp = date.isoformat()
    return {"id": key, "type": "image", "originalFileName": path.name, "localDateTime": stamp,
            "exifInfo": {"dateTimeOriginal": stamp, "exifImageWidth": width,
                         "exifImageHeight": height, "orientation": "1",
                         "fileSizeInByte": path.stat().st_size}}


class Slots:
    """Limits memory use when screens ask for many photos at once. The limit can change at any time."""

    def __init__(self, limit):
        self.limit, self.used, self.changed = max(1, limit), 0, threading.Condition()

    def __enter__(self):
        with self.changed:
            self.changed.wait_for(lambda: self.used < self.limit)
            self.used += 1

    def __exit__(self, *error):
        with self.changed:
            self.used -= 1
            self.changed.notify()

    def set_limit(self, limit):
        with self.changed:
            self.limit = limit
            self.changed.notify_all()


GRID_SIZES = (400, 800)  # longest edge of the copies for grids; the largest frames use the Max image size


class Cache:
    """Resized photos on disk. Over the limit, those shown longest ago are deleted first."""
    NAME = re.compile(r"[0-9a-f]{64}\.jpg")  # never touches files the app didn't make
    ROOM = 20e6  # in bytes, for the copies that are made at the same time
    TOUCH = 86400  # the time of last use is written once a day at most, to spare the disk

    def __init__(self, folder, limit):
        self.folder, self.limit = folder, limit
        self.items, self.size = OrderedDict(), 0  # name: (bytes, time of last use on disk)
        self.resizing = 0  # copies being made now, for the message on the screens
        self.tiles = 0  # bytes that the tiny copies for the Picture Wall take of the limit
        self.lock = threading.Lock()
        folder.mkdir(parents=True, exist_ok=True)
        for file in folder.glob("*.tmp"):  # left by an interrupted write
            if self.NAME.fullmatch(file.name.split(".")[0] + ".jpg"):
                file.unlink(missing_ok=True)
        with self.lock:
            self.sync()
            self.trim()

    def sync(self):
        """Matches the list to the folder, which may also be emptied by hand."""
        found = {}
        if self.folder.is_dir():
            with os.scandir(self.folder) as entries:
                for entry in entries:
                    if self.NAME.fullmatch(entry.name):
                        try:
                            stat = entry.stat()
                        except FileNotFoundError:
                            continue
                        found[entry.name] = (stat.st_size, stat.st_mtime)
        added = sorted((k for k in found if k not in self.items), key=lambda k: found[k][1])
        self.items = OrderedDict((k, found[k]) for k in [*(k for k in self.items if k in found), *added])
        self.size = sum(size for size, _ in self.items.values())

    def forget(self, name):
        self.size -= self.items.pop(name, (0, 0))[0]

    def trim(self):
        while self.limit and self.size + self.tiles > self.limit * 1e9 and self.items:
            name = next(iter(self.items))
            try:
                (self.folder / name).unlink(missing_ok=True)
            except OSError as error:
                return print(f"Could not make room in the image cache: {error}")
            self.forget(name)

    def read(self, name):
        with self.lock:
            if name not in self.items:
                return None
            self.items.move_to_end(name)
            size, used = self.items[name]
            stale = time.time() - used > self.TOUCH
            if stale:
                self.items[name] = (size, time.time())
        file = self.folder / name
        try:
            data = file.read_bytes()
            if stale:
                os.utime(file)
            return data
        except FileNotFoundError:  # deleted by hand, or just now to make room
            with self.lock:
                self.forget(name)
            return None

    def has(self, name):
        with self.lock:
            return name in self.items

    def is_full(self):
        """Whether the next copies would push out older ones"""
        with self.lock:
            return bool(self.limit) and self.size + self.tiles + self.ROOM > self.limit * 1e9

    def write(self, name, data):
        self.folder.mkdir(parents=True, exist_ok=True)
        temp = self.folder / f"{name[:-4]}.{threading.get_ident()}.tmp"
        temp.write_bytes(data)
        with self.lock:
            temp.replace(self.folder / name)
            self.forget(name)
            self.items[name] = (len(data), time.time())
            self.size += len(data)
            self.trim()

    @contextmanager
    def resizing_one(self):
        with self.lock:
            self.resizing += 1
        try:
            yield
        finally:
            with self.lock:
                self.resizing -= 1

    def set_limit(self, limit):
        with self.lock:
            self.limit = limit
            self.trim()

    def remove(self, names):
        for name in names:
            with self.lock:
                if name in self.items:
                    (self.folder / name).unlink(missing_ok=True)
                    self.forget(name)

    def rename(self, old, new):
        """For a photo that was moved"""
        with self.lock:
            if old in self.items and new not in self.items:
                try:
                    (self.folder / old).replace(self.folder / new)
                    self.items[new] = self.items.pop(old)
                except OSError:
                    pass  # then it is made again

    def clear(self):
        with self.lock:
            self.sync()
            for name in list(self.items):
                (self.folder / name).unlink(missing_ok=True)
                self.forget(name)

    def usage(self):
        with self.lock:
            self.sync()
            return {"bytes": self.size + self.tiles, "files": len(self.items)}


def copy_name(path, version, max_size):
    """The name of a resized copy in the cache."""
    text = f"{path}|{version.replace('-', '|')}|{max_size}"
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest() + ".jpg"


def render(path, max_size, cache):
    """Returns (bytes, mime type): rotated upright and downscaled, cached on disk."""
    info = path.stat()  # not version_of, because the photo can be a link
    name = copy_name(path, f"{info.st_mtime_ns}-{info.st_size}", max_size)
    cached = cache.read(name)  # before the photo is opened, which can wake up a sleeping disk
    if cached is not None:
        return cached, "image/jpeg"
    with Image.open(path) as img:
        if getattr(img, "is_animated", False):
            return path.read_bytes(), mimetypes.guess_type(path.name)[0] or "image/gif"
        with cache.resizing_one():
            data = as_jpeg(upright(img, max_size))
            cache.write(name, data)
    return data, "image/jpeg"


def upright(img, max_size):
    img.draft("RGB", (max_size, max_size))
    out = ImageOps.exif_transpose(img)
    out.thumbnail((max_size, max_size))
    if out.mode != "RGB":
        rgba = out.convert("RGBA")
        out = Image.new("RGB", rgba.size, "black")
        out.paste(rgba, mask=rgba.getchannel("A"))
    return out


def as_jpeg(image):
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=88)
    return buffer.getvalue()


CACHE_FULL = "The image cache is full. Set a larger Max cache size on the admin page to make more copies"


def make_copies(path, sizes, cache, slots):
    """Makes the copies that are missing, and reads the photo only once for that."""
    info = path.stat()
    names = {size: copy_name(path, f"{info.st_mtime_ns}-{info.st_size}", size) for size in sizes}
    missing = sorted((size for size, name in names.items() if not cache.has(name)), reverse=True)
    if not missing:
        return
    if cache.is_full():
        raise NoSpace(CACHE_FULL)
    with slots, Image.open(path) as img:
        if getattr(img, "is_animated", False):
            return  # shown as it is
        with cache.resizing_one():
            out = upright(img, missing[0])
            for size in missing:  # the largest first, and each smaller one from it
                out.thumbnail((size, size))
                try:
                    cache.write(names[size], as_jpeg(out))
                except OSError as error:
                    raise NoSpace(f"The image cache can't be written: {error.strerror}")


class Tiles:
    """Tiny copies of photos for the Picture Wall, which shows thousands at once. They are all in one file, and a
    screen gets many of them as one image. Those made longest ago are deleted first."""
    SIZE, SMALLEST = 128, 16  # longest edge of the copies that are kept. The others are made from the larger one.
    SIZES = (SMALLEST, 32, 64, SIZE)
    MOST = 256  # in one image
    SHARE = 0.1  # of the Max cache size
    WAIT = 0.5  # seconds that a screen waits for those that are missing, before it gets the others
    FORGET = 30  # seconds after which a photo isn't made that no screen asked for again
    AGAIN = 600  # seconds until one that couldn't be read is tried again
    VIDEOS = 2  # at once. Their pictures take longer, so they wait until all photos are done.
    BROKEN = -1.0  # instead of its width divided by its height. 0 is for one that isn't there yet.

    def __init__(self, cache, slots, previews):
        self.cache, self.slots, self.previews = cache, slots, previews
        self.lock = threading.Lock()  # for the file
        self.changed = threading.Condition()  # for the rest
        self.wanted, self.videos = OrderedDict(), OrderedDict()  # key: [path, when it was last asked for]
        self.making, self.failed = set(), {}  # failed: key: when
        self.workers = self.video_workers = 0
        self.open()

    def open(self):
        file = self.cache.folder / "wall.db"
        for place in (file, file, ":memory:"):
            try:
                self.db = sqlite3.connect(place, check_same_thread=False, isolation_level=None)
                self.db.execute("PRAGMA journal_mode=TRUNCATE")
                self.db.execute("PRAGMA synchronous=OFF")  # it is only a cache
                for table in ("tiles", "smallest"):
                    self.db.execute(f"CREATE TABLE IF NOT EXISTS {table} (key BLOB PRIMARY KEY, ratio REAL, data BLOB)")
                return self.measure()
            except sqlite3.Error as error:
                print(f"Can't use {place}: {error}")
                try:
                    self.db.close()
                    file.unlink(missing_ok=True)
                except (OSError, AttributeError):
                    pass

    def run(self, action):
        """Uses the file, and starts a new one if it is damaged or gone"""
        with self.lock:
            try:
                return action(self.db)
            except sqlite3.Error as error:
                print(f"Starting the tiny copies again: {error}")
                self.db.close()
                self.open()
                return action(self.db)

    def measure(self):
        pages, free, size = (self.db.execute(f"PRAGMA {x}").fetchone()[0] for x in ("page_count", "freelist_count", "page_size"))
        self.cache.tiles = (pages - free) * size

    @staticmethod
    def key(path, version):
        return hashlib.sha256(copy_name(path, version, "wall").encode()).digest()[:16]

    def read(self, keys, smallest):
        """{key: (ratio, data)} for those that are there"""
        marks = ",".join("?" * len(keys))
        query = f"SELECT key, ratio, data FROM {'smallest' if smallest else 'tiles'} WHERE key IN ({marks})"
        return {key: (ratio, data) for key, ratio, data in self.run(lambda db: db.execute(query, keys).fetchall())}

    def write(self, key, ratio, data, smallest):
        def action(db):
            db.execute("BEGIN")
            db.execute("INSERT OR REPLACE INTO tiles VALUES (?, ?, ?)", (key, ratio, data))
            db.execute("INSERT OR REPLACE INTO smallest VALUES (?, ?, ?)", (key, ratio, smallest))
            db.execute("COMMIT")
            self.measure()
            if self.cache.limit and self.cache.tiles > self.SHARE * self.cache.limit * 1e9:
                for table in ("tiles", "smallest"):
                    db.execute(f"DELETE FROM {table} WHERE rowid IN (SELECT rowid FROM {table} ORDER BY rowid LIMIT 500)")
                self.measure()
        self.run(action)

    def remove(self, path, version):
        key = self.key(path, version)
        self.run(lambda db: [db.execute(f"DELETE FROM {table} WHERE key = ?", (key,)) for table in ("tiles", "smallest")])

    def relocate(self, moves):
        """For photos that were moved: [(old path, new path, version)]"""
        keys = [(self.key(new, version), self.key(old, version)) for old, new, version in moves]

        def action(db):
            db.execute("BEGIN")
            for table in ("tiles", "smallest"):
                db.executemany(f"UPDATE OR REPLACE {table} SET key = ? WHERE key = ?", keys)
            db.execute("COMMIT")
        self.run(action)

    def clear(self):
        def action(db):
            for command in ("DELETE FROM tiles", "DELETE FROM smallest", "VACUUM"):
                db.execute(command)
            self.measure()
        self.run(action)

    @classmethod
    def fit(cls, ratio, size):
        """Width and height of a copy. The screens calculate them in the same way."""
        return max(1, int(size * min(1, ratio) + 0.5)), max(1, int(size * min(1, 1 / ratio) + 0.5))

    def make(self, path):
        """Makes the copy of one photo or video, if it is missing."""
        info = path.stat()
        version = f"{info.st_mtime_ns}-{info.st_size}"
        key = self.key(path, version)
        if self.read([key], True):
            return
        is_video = path.suffix.lower() in VIDEO_EXTENSIONS
        picture = self.previews.get(path, False) if is_video else None
        if is_video and not picture:
            raise ValueError("the video can't be read")
        with self.cache.resizing_one():
            copy = picture or self.cache.read(copy_name(path, version, GRID_SIZES[0]))  # much quicker than the photo itself
            with Image.open(io.BytesIO(copy) if copy else path) as img:
                width, height = img.size
                if img.getexif().get(0x0112, 1) in (5, 6, 7, 8):
                    width, height = height, width
                ratio = width / height
                out = upright(img, self.SIZE)
            tile, smallest = (out.resize(self.fit(ratio, x), Image.Resampling.LANCZOS) for x in (self.SIZE, self.SMALLEST))
            buffer = io.BytesIO()
            tile.save(buffer, "JPEG", quality=82)
            self.write(key, ratio, buffer.getvalue(), smallest.tobytes())

    def work(self, on_videos):
        queue = self.videos if on_videos else self.wanted
        while True:
            with self.changed:
                if on_videos:
                    self.changed.wait_for(lambda: not self.wanted and not self.workers)
                now, key = time.monotonic(), None
                while queue and key is None:
                    key, (path, asked) = queue.popitem(last=False)
                    if now - asked > self.FORGET:
                        key = None
                if key is None:
                    if on_videos:
                        self.video_workers -= 1
                    else:
                        self.workers -= 1
                        self.changed.notify_all()
                    return
                self.making.add(key)
            failed = False
            try:
                if on_videos:
                    self.make(path)  # reading videos has a limit of its own
                else:
                    with self.slots:
                        self.make(path)
            except Exception as error:
                failed = True
                print(f"Skipping {path} on the Picture Wall: {error}")
            with self.changed:
                self.making.discard(key)
                if failed:
                    self.failed[key] = time.monotonic()
                self.changed.notify_all()

    def ask(self, paths):
        """Has the copies of these files made in the background, {key: path}. Waits a moment for those of photos."""
        now, photos = time.monotonic(), []
        with self.changed:
            for key, path in paths.items():
                is_video = path.suffix.lower() in VIDEO_EXTENSIONS
                queue = self.videos if is_video else self.wanted
                if key in queue:
                    queue[key][1] = now
                elif key not in self.making:
                    queue[key] = [path, now]
                if not is_video:
                    photos.append(key)
            # One place stays free, so that large photos don't have to wait for all of these
            while self.wanted and self.workers < max(1, self.slots.limit - 1):
                self.workers += 1
                threading.Thread(target=self.work, args=(False,), daemon=True).start()
            while self.videos and self.video_workers < self.VIDEOS:
                self.video_workers += 1
                threading.Thread(target=self.work, args=(True,), daemon=True).start()
            self.changed.wait_for(lambda: not any(key in self.wanted or key in self.making for key in photos), self.WAIT)

    def sheet(self, paths, size, columns):
        """One image with a square place of this size for each photo, and before it the ratio of each. Paths can be None."""
        keys, smallest = [], size == self.SMALLEST
        for path in paths:
            try:
                info = path.stat() if path else None
                keys.append(info and self.key(path, f"{info.st_mtime_ns}-{info.st_size}"))
            except OSError:
                keys.append(None)
        now = time.monotonic()
        broken = {key for key in keys if now - self.failed.get(key, -math.inf) < self.AGAIN}
        found = self.read([x for x in keys if x], smallest)
        missing = {key: path for key, path in zip(keys, paths) if key and key not in found and key not in broken}
        if missing:
            self.ask(missing)
            found.update(self.read(list(missing), smallest))
        ratios = [found[key][0] if key in found else 0 if key in missing and key not in self.failed else self.BROKEN for key in keys]
        about = struct.pack(f"<{len(ratios)}f", *ratios)
        if not found:
            return about
        out = Image.new("RGB", (columns * size, math.ceil(len(keys) / columns) * size))
        for i, key in enumerate(keys):
            if key not in found:
                continue
            ratio, data = found[key]
            fitting = self.fit(ratio, size)
            if smallest:
                tile = Image.frombytes("RGB", fitting, data)
            else:
                tile = Image.open(io.BytesIO(data))
                tile.draft("RGB", fitting)
                if tile.size != fitting:
                    tile = tile.resize(fitting, Image.Resampling.BOX if size < 64 else Image.Resampling.BICUBIC)
            out.paste(tile, (i % columns * size, i // columns * size))
        buffer = io.BytesIO()
        out.save(buffer, "JPEG", quality=85, subsampling=0)  # or the colors of one would get into the one beside it
        return about + buffer.getvalue()


class Dates:
    """When photos were taken, for sorting them, or the date of the file if that isn't known, as for all videos.
    Each file is opened once for it. They are kept in a file beside the image cache, which cleaning the cache spares."""
    WORKERS = 2
    CHECK = 3600  # seconds after which a file is looked at again, because it may have changed
    AGAIN = 60  # the same for one that couldn't be read
    SAVED = 200  # at once
    WAITED = 2000  # with more missing dates than this, nobody waits for them

    def __init__(self, folder):
        self.file = folder / "dates.db"
        self.lock = threading.Lock()  # for the file and the lists
        self.known = {}  # id: (date in seconds, version of the file, when to check it again)
        self.wanted = OrderedDict()  # id: path. The last one is read first.
        self.reading = set()
        self.unsaved = {}
        self.workers = 0
        self.open()

    def open(self):
        for place in (self.file, self.file, ":memory:"):
            try:
                self.db = sqlite3.connect(place, check_same_thread=False, isolation_level=None)
                self.db.execute("PRAGMA journal_mode=TRUNCATE")
                self.db.execute("PRAGMA synchronous=OFF")  # they can be read again
                self.db.execute("CREATE TABLE IF NOT EXISTS dates (id TEXT PRIMARY KEY, date INTEGER, version TEXT) WITHOUT ROWID")
                return
            except sqlite3.Error as error:
                print(f"Can't use {place}: {error}")
                try:
                    self.db.close()
                    self.file.unlink(missing_ok=True)
                except (OSError, AttributeError):
                    pass

    def run(self, action):
        """Uses the file, and starts a new one if it is damaged. Needs the lock."""
        try:
            return action(self.db)
        except sqlite3.Error as error:
            print(f"Starting the dates again: {error}")
            self.db.close()
            self.open()
            return action(self.db)

    def load(self, ids):
        """Those that were read before. Needs the lock."""
        for i in range(0, len(ids), 500):
            some = ids[i:i + 500]
            query = f"SELECT id, date, version FROM dates WHERE id IN ({','.join('?' * len(some))})"
            for key, date, version in self.run(lambda db: db.execute(query, some).fetchall()):
                self.known[key] = (date, version, 0)

    def save(self):
        """Needs the lock."""
        rows, self.unsaved = [(k, *v) for k, v in self.unsaved.items()], {}

        def action(db):
            db.execute("BEGIN")
            db.executemany("INSERT OR REPLACE INTO dates VALUES (?, ?, ?)", rows)
            db.execute("COMMIT")
        if rows:
            self.run(action)

    def relocate(self, ids):
        """For photos that were moved: {old id: new id}"""
        with self.lock:
            self.load([k for k in ids if k not in self.known])
            dates = {new: self.known[old] for old, new in ids.items() if old in self.known}
            for old in ids:
                self.known.pop(old, None)
                self.unsaved.pop(old, None)
                self.wanted.pop(old, None)
            for key, (date, version, _) in dates.items():
                self.known[key] = (date, version, 0)
                self.unsaved[key] = (date, version)
            self.save()

    def get(self, ids, path_of, wait, read):
        """{id: date} of those that are known, and how many aren't. With `read`, these are read in the background, and it waits a moment for them."""
        now = time.monotonic()
        with self.lock:
            self.load([k for k in ids if k not in self.known])
            missing = [k for k in ids if k not in self.known]
            if read:
                old = [k for k in ids if k in self.known and self.known[k][2] <= now and k not in self.wanted and k not in self.reading]
                # The missing ones of this list come first, in the order of their paths, so that a disk has less to search
                paths = [sorted(((path_of(k) or "", k) for k in some), reverse=True) for some in (old, missing)]
                for path, key in paths[0]:
                    self.wanted[key] = path
                    self.wanted.move_to_end(key, last=False)
                for path, key in paths[1]:
                    if key not in self.reading:
                        self.wanted[key] = path
                        self.wanted.move_to_end(key)
                while self.wanted and self.workers < self.WORKERS:
                    self.workers += 1
                    threading.Thread(target=self.work, daemon=True).start()
        if read and len(missing) <= self.WAITED:
            while missing and time.monotonic() - now < wait:
                time.sleep(0.02)
                missing = [k for k in missing if k not in self.known]
        return {k: self.known[k][0] for k in ids} if not missing else {}, len(missing)

    def work(self):
        while True:
            with self.lock:
                if not self.wanted:
                    self.save()
                    self.workers -= 1
                    return
                key, path = self.wanted.popitem()
                self.reading.add(key)
            self.index(key, path)
            with self.lock:
                self.reading.discard(key)

    def index(self, key, path):
        """Reads the date of one file, unless it is known and the file is still the same."""
        known = self.known.get(key)
        version = version_of(path)
        if version and not (known and known[1] == version):
            found = (self.read(path), version)
        else:
            found = known[:2] if known else (0, "")  # it is gone or can't be read now
        again = time.monotonic() + (self.CHECK if version else self.AGAIN)
        with self.lock:
            self.known[key] = (*found, again)
            if version and not (known and known[:2] == found):
                self.unsaved[key] = found
                if len(self.unsaved) >= self.SAVED:
                    self.save()

    @staticmethod
    def read(path):
        """In seconds, as the clock showed it there, without a time zone"""
        date = None
        if os.path.splitext(path)[1].lower() not in VIDEO_EXTENSIONS:
            try:
                with Image.open(path) as img:
                    # Without it, Pillow would read the whole PNG to look for it at the end
                    if img.format != "PNG" or "exif" in img.info or "Raw profile type exif" in img.info:
                        date = date_taken(img.getexif())
            except Exception:
                pass  # the date of the file is good enough
        try:
            date = date or datetime.fromtimestamp(os.stat(path).st_mtime)
        except (OSError, ValueError, OverflowError):
            return 0
        return int(date.replace(tzinfo=timezone.utc).timestamp())


class Duplicates:
    """Finds photos that are exactly the same file, whatever their names are, and deletes those that were chosen.

    Only photos with the same size are read, and only once as long as they don't change. What was found is kept beside
    the image cache. The groups that someone wants to keep as they are go to a file beside the config.
    """
    START = 1 << 16  # bytes that are compared first, because that rules out most photos with the same size by chance
    SHOWN = 10_000  # groups at once. More would be too much for a browser.
    SAVED = 200  # at once
    SETTLED = 2  # seconds until the copies that stay are checked once more

    def __init__(self, folder, kept_path):
        self.file, self.kept_path = folder / "duplicates.db", kept_path
        self.lock = threading.Lock()
        self.found, self.searched = {}, 0  # {digest: {id of a photo: version of its file}}, and when that was
        self.kept = {}  # {digest: ids of the copies} of groups that aren't shown, until there is another copy
        self.open()
        try:
            if kept_path.exists():
                self.kept = {str(k): [str(x) for x in v] for k, v in json.loads(kept_path.read_text()).items()}
        except (OSError, ValueError, TypeError, AttributeError) as error:
            print(f"Ignoring {kept_path.name}: {error}")

    def open(self):
        for place in (self.file, self.file, ":memory:"):
            try:
                self.db = sqlite3.connect(place, check_same_thread=False, isolation_level=None)
                self.db.execute("PRAGMA journal_mode=TRUNCATE")
                self.db.execute("PRAGMA synchronous=OFF")  # everything can be read again
                self.db.execute("CREATE TABLE IF NOT EXISTS files (id TEXT PRIMARY KEY, version TEXT, start BLOB, digest TEXT) WITHOUT ROWID")
                self.db.execute("CREATE TABLE IF NOT EXISTS found (digest TEXT, id TEXT, version TEXT, time REAL)")
                self.found = {}
                for digest, key, version, self.searched in self.db.execute("SELECT digest, id, version, time FROM found"):
                    self.found.setdefault(digest, {})[key] = version
                self.searched = self.searched or (self.db.execute("PRAGMA user_version").fetchone()[0])
                return
            except sqlite3.Error as error:
                print(f"Can't use {place}: {error}")
                try:
                    self.db.close()
                    self.file.unlink(missing_ok=True)
                except (OSError, AttributeError):
                    pass

    def write(self, action):
        """Saves something. Nothing that was found depends on it, only the time that the next search takes."""
        with self.lock:
            try:
                self.db.execute("BEGIN")
                action(self.db)
                self.db.execute("COMMIT")
            except sqlite3.Error as error:
                print(f"Could not save the search for duplicates: {error}")
                try:
                    self.db.execute("ROLLBACK")
                except sqlite3.Error:
                    pass

    def search(self, library):
        """Looks through all sources that are on, in the background."""
        if library.looking():
            raise ValueError("The server is still looking for photos after its start. Try again when that is done.")
        with library.lock:
            paths = {key: path for name in library.visible(False) for key, path in library.sources.get(name, {}).items()}
        return library.start_job("duplicates", len(paths), lambda job: self.work(job, paths))

    def work(self, job, paths):
        job["phase"] = "files"
        first, same = {}, {}  # size: a photo, and for sizes that more photos have, all of them
        for key, path in paths.items():
            if job["stop"]:
                return
            try:
                info = os.lstat(path)
                if stat.S_ISREG(info.st_mode) and info.st_size:
                    if info.st_size in first:
                        same.setdefault(info.st_size, [first[info.st_size]]).append(key)
                    else:
                        first[info.st_size] = key
            except OSError:
                pass  # it was deleted or moved since the last scan
            job["done"] += 1
        del first
        files = []  # (path, id, version, size)
        for keys in same.values():
            seen = set()
            for key in keys:
                try:
                    info = os.lstat(paths[key])
                except OSError:
                    continue
                # A file with two names, or in two sources, isn't there twice
                if (info.st_dev, info.st_ino) not in seen:
                    seen.add((info.st_dev, info.st_ino))
                    files.append((paths[key], key, f"{info.st_mtime_ns}-{info.st_size}", info.st_size))
        del same
        files.sort()  # in this order, a disk has less to search
        known, ids = {}, [x[1] for x in files]
        with self.lock:
            for i in range(0, len(ids), 500):
                some = ids[i:i + 500]
                try:
                    rows = self.db.execute(f"SELECT id, version, start, digest FROM files WHERE id IN ({','.join('?' * len(some))})", some).fetchall()
                except sqlite3.Error:
                    break
                known.update((key, (version, start, digest)) for key, version, start, digest in rows)
        unsaved = []

        def read(file, whole):
            """The digest of the file or of its start, or None if it can't be read or has changed meanwhile"""
            path, key, version, size = file
            old = known.get(key)
            if not (old and old[0] == version):
                old = (version, None, None)
            if not old[1 + whole]:
                try:
                    digest = self.digest(path, version, None if whole else self.START, job)
                except Stopped:
                    return None
                except (OSError, ValueError) as error:
                    print(f"Could not compare {path}: {error}")
                    job["failed"] += 1
                    job["reason"] = "Some photos can't be read; see the server log"
                    return None
                old = (version, old[1], digest.hex()) if whole else (version, digest, digest.hex() if size <= self.START else None)
                known[key] = old
                unsaved.append((key, *old))
                if len(unsaved) >= self.SAVED:
                    save()
            elif whole:
                job["copied"] += size
            return old[1 + whole]

        def save():
            rows = unsaved[:]
            unsaved.clear()
            self.write(lambda db: db.executemany("INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?)", rows))

        try:
            job.update(phase="compare", total=len(files), done=0)
            groups = {}
            for file in files:
                if job["stop"]:
                    return
                start = read(file, False)
                if start:
                    groups.setdefault((file[3], start), []).append(file)
                job["done"] += 1
            files = sorted(file for group in groups.values() if len(group) > 1 for file in group)
            job.update(phase="read", total=len(files), done=0, copied=0, size=sum(x[3] for x in files))
            found = {}
            for file in files:
                digest = read(file, True)
                if job["stop"]:
                    return
                if digest:
                    found.setdefault(digest, {})[file[1]] = file[2]
                job["done"] += 1
        finally:
            save()
        found = {digest: copies for digest, copies in found.items() if len(copies) > 1}
        now = time.time()

        def keep(db):
            db.execute("DELETE FROM found")
            db.executemany("INSERT INTO found VALUES (?, ?, ?, ?)", ((d, key, version, now) for d, x in found.items() for key, version in x.items()))
            db.execute(f"PRAGMA user_version = {int(now)}")  # also if nothing was found
        self.write(keep)
        self.found, self.searched = found, now

    @staticmethod
    def open_file(path, version):
        """Opens it only if it is still the same file"""
        file = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or version != f"{info.st_mtime_ns}-{info.st_size}":
            file.close()
            raise ValueError("it has changed")
        return file

    @classmethod
    def digest(cls, path, version, limit, job):
        digest = hashlib.sha256()
        with cls.open_file(path, version) as file:
            if limit:
                digest.update(file.read(limit))
            else:
                while block := file.read(1 << 20):
                    if job["stop"]:
                        raise Stopped("Stopped")
                    digest.update(block)
                    job["copied"] += len(block)
        if version_of(path) != version:
            raise ValueError("it has changed")
        return digest.digest()

    def relocate(self, ids):
        """For photos that were moved: {old id: new id}"""
        with self.lock:
            found = {digest: {ids.get(k, k): v for k, v in copies.items()} for digest, copies in self.found.items()}
            kept = {digest: [ids.get(k, k) for k in copies] for digest, copies in self.kept.items()}
            if kept != self.kept:
                try:
                    self.save_kept(kept)
                except ValueError as error:
                    print(error)
            self.found = found
        pairs = [(new, old) for old, new in ids.items()]

        def action(db):
            db.executemany("UPDATE OR REPLACE files SET id = ? WHERE id = ?", pairs)
            if found:
                db.execute("DELETE FROM found")
                db.executemany("INSERT INTO found VALUES (?, ?, ?, ?)",
                               ((digest, key, version, self.searched) for digest, x in found.items() for key, version in x.items()))
        self.write(action)

    def save_kept(self, kept):
        """Needs the lock"""
        try:
            temp = self.kept_path.with_suffix(".tmp")
            temp.write_text(json.dumps(kept))
            temp.replace(self.kept_path)
        except OSError as error:
            raise ValueError(f"This can't be saved: {error.strerror}")
        self.kept = kept

    def groups(self, library, default_only):
        """{digest: {id: (source, path, version)}} of the copies that are still there, in the sources that are on"""
        with library.lock:
            sources = [(name, library.sources.get(name, {})) for name in library.visible(default_only)]
            groups = {}
            for digest, copies in self.found.items():
                there = {key: (name, found[key], version) for key, version in copies.items() for name, found in sources if key in found}
                if len(there) > 1:
                    groups[digest] = there
            return groups

    def listing(self, library, default_only):
        """For the page with the duplicates. In each group, the copy that should stay comes first."""
        groups, hidden, locked = [], 0, {}
        for digest, copies in self.groups(library, default_only).items():
            if set(copies) <= set(self.kept.get(digest, ())):
                hidden += 1
                continue
            files = []
            for key, (source, path, version) in copies.items():
                if source not in locked:
                    locked[source] = self.is_read_only(library.roots.get(source))
                root = str(library.roots[source])
                files.append({"id": key, "path": readable(f"{source}/{os.path.relpath(path, root)}".replace(os.sep, "/")),
                              "marked": key in library.favorites.types, "mark": library.type_names.get(library.mark_of(key), ""),
                              "time": int(version.partition("-")[0]) // 10**9, "readOnly": locked[source]})
            files.sort(key=lambda x: (not x["marked"], not x["readOnly"], x["time"], len(x["path"]), x["path"]))
            groups.append({"id": digest, "size": size_in(next(iter(copies.values()))[2]), "files": files})
        groups.sort(key=lambda x: natural(x["files"][0]["path"]))
        return {"searched": self.searched, "total": len(groups), "hidden": hidden, "groups": groups[:self.SHOWN]}

    def summary(self, library):
        """For the admin page"""
        groups = self.groups(library, False)
        return {"searched": self.searched, "groups": sum(not set(x) <= set(self.kept.get(digest, ())) for digest, x in groups.items())}

    @staticmethod
    def is_read_only(root):
        try:
            return bool(os.statvfs(root).f_flag & os.ST_RDONLY)
        except (OSError, TypeError):
            return True

    def keep_all(self, library, chosen, default_only):
        """Doesn't show these groups anymore, or with None shows all of them again."""
        groups = self.groups(library, default_only)
        with self.lock:
            kept = {**self.kept, **{x: list(groups[x]) for x in chosen if x in groups}} if chosen is not None else {}
            self.save_kept(kept)

    def delete(self, library, chosen, default_only, ondeleted):
        """Deletes the chosen copies, {digest: ids}, in the background. At least one copy of each photo always stays.

        That is checked here, and again for each file just before and after it is moved.
        """
        groups, sources = self.groups(library, default_only), {}
        for digest, keys in chosen.items():
            copies = groups.get(digest)
            if not copies or not keys or not set(keys) <= set(copies):
                raise ValueError("Some of these photos aren't there anymore. Reload the page.")
            stay = [(path, version) for key, (_, path, version) in copies.items() if key not in keys]
            if not stay:
                raise ValueError("At least one copy of each photo has to stay")
            for key in set(keys):
                source, path, version = copies[key]
                sources.setdefault(source, []).append((path, key, version, stay))
        if not sources:
            raise ValueError("No photos are chosen")
        for source in sources:
            if self.is_read_only(library.roots.get(source)):
                raise ValueError(f"The source {source} is read-only. To delete photos in it, set its path to Read/Write in the container's settings.")

        def delete_in(job, source, files):
            root, trash = library.roots[source], library.trash
            item = {"id": secrets.token_hex(8), "photo": "", "source": source, "inside": "", "name": "", "copy": "", "version": "",
                    "count": 0, "folders": [], "emptied": [], "here": True, "tidy": True}

            def move(file):
                path, key, version, stay = file
                other = self.check_copy(path, version, stay, job)
                moved = {"photo": key, **trash.move(path, source, root, version)}
                if version_of(other[0]) != other[1]:  # it was the same file, which two sources or mounts can have
                    try:
                        trash.restore_file(moved, root, lambda: None)
                    except ValueError:
                        trash.add_to(item, moved)  # then it can be put back with Undelete
                        raise
                    raise ValueError("Some photos are the same file as the copy that stays, so they were not deleted")
                trash.add_to(item, moved)
                if item["count"] == 1:
                    job["items"].append(item["id"])
                    job["item"] = job["item"] or item["id"]
                if moved["inside"]:
                    emptied.add(moved["inside"])
                done.append((moved, path, other))
                ondeleted(Path(path), version)
                return key, None

            def check_again():
                """Disks in a network and the shares of Unraid can remember a file for a moment after it is gone"""
                time.sleep(self.SETTLED)
                for moved, path, (other, its_version) in done:
                    if version_of(other) != its_version:
                        try:
                            with library.deleting:
                                trash.restore_file(moved, root, lambda: trash.take_from(item, moved))
                        except ValueError as error:
                            print(f"Could not put back {path}: {error}")
                            job["reason"] = "Some copies that should stay are gone. Use Undelete to put the deleted ones back."
                            continue
                        library.note_moves(source, [(moved["photo"], path)])
                        job["photos"].remove(moved["photo"])
                        job["done"] -= 1
                        job["failed"] += 1
                        job["reason"] = "The copy that should stay was gone for some photos, so they were put back"
                        item["count"] -= 1

            emptied, done = set(), []
            try:
                library.each(job, source, sorted(files), move)
                if done:
                    check_again()
            finally:
                if item["count"] < len(done):
                    with library.deleting:
                        trash.refresh(item)
                if item["count"]:
                    with library.deleting:
                        item["name"] = f"{number(item['count'], 'duplicate')}"
                        item["emptied"] = sorted(emptied)
                        trash.save()
                    timer = threading.Timer(TIDY_MANY_AFTER, library.tidy, [item])
                    timer.daemon = True
                    timer.start()

        def work(job):
            for source, files in sorted(sources.items()):
                if not job["stop"]:
                    delete_in(job, source, files)

        return library.start_job("delete", sum(map(len, sources.values())), work,
                                 sum(size_in(x[2]) for files in sources.values() for x in files), items=[])

    @classmethod
    def check_copy(cls, path, version, stay, job):
        """Returns one of the copies that stay, (path, version), after comparing every byte. ValueError if there is none."""
        try:
            file = cls.open_file(path, version)
        except (OSError, ValueError):
            raise ValueError("Some photos have changed or are gone since the search, so they were not deleted")
        same_file = False
        with file:
            for other, its_version in stay:
                try:
                    with cls.open_file(other, its_version) as copy:
                        if os.path.samestat(os.fstat(file.fileno()), os.fstat(copy.fileno())):
                            same_file = True
                            continue
                        file.seek(0)
                        while (block := file.read(1 << 20)) == copy.read(1 << 20):
                            if job["stop"]:
                                raise Stopped("Stopped")
                            if not block:
                                return other, its_version
                except Stopped:
                    raise
                except (OSError, ValueError):
                    pass  # gone, or not the same anymore
        raise ValueError("Some photos are the same file as the copy that stays, so they were not deleted" if same_file else
                         "The copy that should stay has changed or is gone for some photos, so they were not deleted")


class Moves:
    """Moves photos and folders to another folder, also of another source, and renames folders.

    Nothing is ever replaced. Files are renamed where that is possible. Sources are usually mounts of their own, and then each file
    is copied and compared before the original is removed. Marks and resized copies go along. What was done can be undone until
    the server starts again, but only for the last few.

    A place is the name of a source and the path inside it, such as "Family/2019".
    """
    KEPT = 3
    LISTED = 500  # folders at once
    TIDY_AFTER = 20  # seconds until emptied folders are removed, when the undo is over
    ANSWER_AFTER = 0.7  # seconds that a screen waits for the end, because most are quick
    COPIES_FOR = 2  # seconds at most to rename resized copies before the end. The others follow.
    NOT_IN_NAMES = '\\/:*?"<>|'  # Windows can't show names with these on a share
    OTHER_DISK = "That is on another disk or a mount of its own, so it can't be moved here"

    def __init__(self, libraries, duplicates):
        self.libraries, self.duplicates, self.trash = libraries, duplicates, libraries[0].trash
        self.plans, self.done = OrderedDict(), OrderedDict()  # id: what a screen asked about, and what was done

    @staticmethod
    def keep(items, value, most):
        name = secrets.token_hex(8)
        items[name] = value
        while len(items) > most:
            items.popitem(last=False)
        return name

    @classmethod
    def check_name(cls, name):
        name = name.strip()
        if not name:
            raise ValueError("Enter a name for the folder")
        if name.startswith("@"):
            raise ValueError("The app doesn't show folders that start with @")
        if is_system_folder(name):
            raise ValueError("The app doesn't show folders with that name, because computers and other apps use it")
        if name.endswith(".") or any(x in cls.NOT_IN_NAMES or ord(x) < 32 for x in name):
            raise ValueError(f"A name can't have any of these: {' '.join(cls.NOT_IN_NAMES)} or a dot at the end")
        if len(os.fsencode(name)) > 255:
            raise ValueError("That name is too long")
        return name

    @staticmethod
    def split(place):
        """The source and the path inside it"""
        source, _, inside = place.partition("/")
        return source, inside

    @classmethod
    def path_of(cls, roots, place):
        source, inside = cls.split(place)
        if source not in roots:
            raise ValueError("That source isn't there anymore")
        return os.path.join(roots[source], inside) if inside else roots[source]

    @classmethod
    def check_folder(cls, roots, place):
        """The path of a folder, or ValueError. It can't be behind a link, or one that the app doesn't show."""
        folder = cls.path_of(roots, place)
        parts = cls.split(place)[1].split("/")
        if any(is_system_folder(x) or "\0" in x for x in parts if x) or os.path.realpath(folder) != folder or not os.path.isdir(folder):
            raise ValueError("That folder isn't there anymore")
        return folder

    def sources(self, library, default_only):
        """The real paths of the sources that can be moved to, and how many others are read-only"""
        with library.lock:
            roots = {x: library.roots[x] for x in library.sources if (x == library.default if default_only else x not in library.off)}
        roots = {name: os.path.realpath(root) for name, root in roots.items() if os.path.isdir(root)}
        open_ones = {name: root for name, root in roots.items() if not self.trash.is_read_only(root)}
        return open_ones, len(roots) - len(open_ones)

    def find(self, library, folders, photos, default_only, verb="move", done="moved"):
        """The places of what was chosen: [(place, whether it is a folder)]. What is in a chosen folder goes with that."""
        chosen = [(f"{source}/{inside.replace(os.sep, '/')}", is_folder)
                  for source, inside, is_folder in library.find_chosen(folders, photos, default_only, verb, done, True)]
        whole = {place for place, is_folder in chosen if is_folder}

        def is_in_chosen(place):
            while place := place.rpartition("/")[0]:
                if place in whole:
                    return True
        return [x for x in chosen if not is_in_chosen(x[0])]

    def folders(self, library, folders, photos, inside, search, default_only):
        """The folders that these can be moved to: those in this place, or with a search all that have this in their name.

        An empty place has the sources. Without one, it is where these are now.
        """
        chosen = self.find(library, folders, photos, default_only)
        roots, locked = self.sources(library, default_only)
        taken = {x for x, is_folder in chosen if is_folder}
        now = sorted({x.rpartition("/")[0] for x, _ in chosen})
        if inside is None:
            sources = {self.split(x)[0] for x in now}
            inside = now[0] if len(now) == 1 else sources.pop() if len(sources) == 1 else ""
        inside = "/".join(x for x in inside.split("/") if x)
        if search.strip():
            wanted = plain(search.strip())
            with library.lock:
                found = [f"{name}/{x}".rstrip("/") for name in roots if library.folders_in.get(name) for x in library.tree(name).counts]
            found += [x for x in roots if x not in found]  # one without photos
            found = [x for x in found if wanted in plain(x.rpartition("/")[2]) and not any(x == y or x.startswith(y + "/") for y in taken)]
        elif not inside:
            found = list(roots)
        else:
            folder = self.check_folder(roots, inside)
            try:
                with os.scandir(folder) as entries:  # also those without photos, which the app doesn't know
                    names = [x.name for x in entries if x.is_dir(follow_symlinks=False) and not is_system_folder(x.name)]
            except OSError:
                raise ValueError("That folder can't be read")
            found = [x for x in (f"{inside}/{name}" for name in names) if x not in taken]
        found.sort(key=lambda x: [natural(part) for part in x.split("/")])
        return {"inside": inside, "total": len(found), "sources": len(roots), "readOnly": locked, "from": now[:2],
                "folders": [{"path": x, "name": readable(x if search.strip() else x.rpartition("/")[2])} for x in found[:self.LISTED]]}

    def group(self, library, names, chosen):
        """Puts files that belong to a photo with it, such as its edits in an .xmp file: [[photo, others...]] of the chosen ones.

        Those with the name of several photos only go along with all of them. Other photos that the app shows never do.
        """
        shown = [x for x in names if library.is_photo(x)]
        others = [x for x in names if not library.is_photo(x) and not x.startswith(".") and not self.trash.is_leftover_name(x)
                  and os.path.splitext(x)[1].lower() not in EXTENSIONS]
        by_start, by_name = {}, {}  # name without its ending: the photos, and by the whole name
        for name in shown:
            by_start.setdefault(os.path.splitext(name)[0].lower(), []).append(name)
            by_name[name.lower()] = name
        groups = {x: [x] for x in names if x in chosen}
        for name in others:
            start = os.path.splitext(name)[0].lower()
            photos = [by_name[start]] if start in by_name else by_start.get(start, ())
            if name not in chosen and photos and all(x in chosen for x in photos):
                groups[photos[0]].append(name)
        return list(groups.values())

    def plan(self, library, folders, photos, to, new, default_only):
        """What would be moved there. Nothing is changed yet. With `new`, to a folder with this name in there, which may not exist yet."""
        chosen = self.find(library, folders, photos, default_only)
        roots, _ = self.sources(library, default_only)
        target = "/".join(x for x in to.split("/") if x)
        if not target:
            raise ValueError("Choose a source first")
        if self.split(target)[0] not in roots:
            raise ValueError(f"The source {readable(self.split(target)[0])} is read-only or isn't there anymore")
        folder = self.check_folder(roots, target)
        if new:
            target = f"{target}/{self.check_name(new)}"
            if os.path.lexists(self.path_of(roots, target)):
                folder = self.check_folder(roots, target)
        # The same folder can be in two sources
        above, last = [folder], roots[self.split(target)[0]]
        while above[-1] != last:
            above.append(os.path.dirname(above[-1]))
        for place, is_folder in chosen:
            if is_folder and (target == place or target.startswith(place + "/") or any(self.is_same(self.path_of(roots, place), x) for x in above)):
                raise ValueError("A folder can't be moved into itself")
        is_new = not os.path.lexists(self.path_of(roots, target))
        here = {x: x == target or not is_new and self.is_same(self.path_of(roots, x), folder) for x in {x.rpartition("/")[0] for x, _ in chosen}}
        chosen = [x for x in chosen if not here[x[0].rpartition("/")[0]]]
        if not chosen:
            raise ValueError("Everything that you selected is already in that folder")
        mounts = self.mounts()
        mount = self.mount_of(folder, mounts)
        steps, merged, taken, count, others, copies = [], [], set(), 0, 0, False
        in_folder = {}  # folder: the names of the chosen photos in it
        for place, is_folder in chosen:
            above, _, name = place.rpartition("/")
            path = self.path_of(roots, place)
            if not is_folder:
                in_folder.setdefault(above, set()).add(name)
                continue
            there = f"{target}/{name}"
            source, inside = self.split(place)
            with library.lock:
                inner = library.tree(source).counts.get(inside, 0)
            count += inner
            is_taken = there in taken or os.path.lexists(self.path_of(roots, there))
            taken.add(there)
            is_other = self.mount_of(path, mounts) != mount or source != self.split(target)[0] and self.has_mount(path, mounts)
            if not is_taken and not is_other:
                steps.append({"folder": (place, there), "size": max(1, inner), "bytes": 0})
                continue
            if is_taken and os.path.lexists(self.path_of(roots, there)) and (
                    os.path.islink(self.path_of(roots, there)) or not os.path.isdir(self.path_of(roots, there))):
                raise ValueError(f"A file in that folder has the name {readable(name)}")
            files = self.plan_files(library, roots, place, there, is_other)
            copies |= is_other
            if is_taken:
                merged.append(name)
                steps += files
            else:  # its marks are there from the beginning, and only leave the old place at the end
                marks = {"marks": (place, there), "size": 0, "bytes": 0}
                steps += [{**marks, "keep": True}, *files, {**marks, "keep": False}]
        for above, names in sorted(in_folder.items()):
            path = self.check_folder(roots, above)
            try:
                there = os.listdir(path)
            except OSError:
                raise ValueError("The folder of those photos can't be read")
            count += len(names)
            is_other = self.mount_of(path, mounts) != mount
            copies |= is_other
            for group in self.group(library, sorted(there, key=natural), names):
                others += len(group) - 1
                steps.append({"files": (above, group, target), "size": 1, "bytes": self.bytes_of(path, group) if is_other else 0})
        size = sum(x["bytes"] for x in steps)
        if copies and shutil.disk_usage(folder).free < size:
            raise ValueError(f"There isn't enough free space in {readable(self.split(target)[0])}")
        emptied = {x.rpartition("/")[0] for x, _ in chosen} | {x for x, is_folder in chosen if is_folder}
        plan = {"library": library, "roots": roots, "steps": steps, "emptied": emptied, "label": readable(target),
                "sources": {self.split(x)[0] for x in [target, *(x for x, _ in chosen)]}}
        name = self.keep(self.plans, plan, 5)
        return {"id": name, "photos": count, "others": others, "merged": [readable(x) for x in merged], "to": plan["label"],
                "copies": copies, "size": size}

    @staticmethod
    def bytes_of(folder, names):
        total = 0
        for name in names:
            try:
                total += os.lstat(os.path.join(folder, name)).st_size
            except OSError:
                pass  # the step then fails
        return total

    def plan_files(self, library, roots, old, new, copies):
        """Moves the files of a folder one by one, because it is on another disk, or there is another folder with its name."""
        def failed(error):
            raise ValueError(f"The folder {readable(os.path.basename(error.filename))} can't be read, so nothing was moved")
        steps, start = [], self.path_of(roots, old)
        for folder, dirs, names in os.walk(start, onerror=failed):
            inside = folder[len(start):].replace(os.sep, "/")
            names += [x for x in dirs if os.path.islink(os.path.join(folder, x))]  # these can't be moved, which the end then says
            dirs[:] = sorted(x for x in dirs if x != self.trash.LEFTOVER_FOLDER and not os.path.islink(os.path.join(folder, x)))
            names = [x for x in sorted(names, key=natural) if not self.trash.is_leftover_name(x)]
            together = self.group(library, names, {x for x in names if library.is_photo(x)})
            along = {x for group in together for x in group}
            steps += [{"files": (old + inside, group, new + inside), "size": 1, "bytes": self.bytes_of(folder, group) if copies else 0}
                      for group in together + [[x] for x in names if x not in along]]
        return steps

    def start(self, name, default_only, oncopies):
        plan = self.plans.get(name)
        if not plan or (default_only and plan["sources"] != {plan["library"].default}):
            raise ValueError("Too much has changed since the question. Please try again.")
        record = {k: plan[k] for k in ("library", "roots", "sources", "label", "emptied")} | {"done": [], "made": []}
        job = self.run("move", record, plan["steps"], self.move_step, oncopies)
        self.plans.pop(name, None)
        return job

    def rename(self, library, folders, photos, name, default_only, oncopies):
        if photos or len(folders) != 1:
            raise ValueError("Select one folder to rename it")
        [(place, _)] = self.find(library, folders, photos, default_only, "rename", "renamed")
        source, inside = self.split(place)
        roots = {source: os.path.realpath(library.roots[source])}
        above, _, before = place.rpartition("/")
        name = self.check_name(name)
        if name == before:
            raise ValueError("The folder already has that name")
        new = f"{above}/{name}"
        if os.path.lexists(self.path_of(roots, new)) and not self.is_same(self.path_of(roots, place), self.path_of(roots, new)):
            raise ValueError("Something else there already has that name. To put two folders together, move one to where the other is.")
        with library.lock:
            size = max(1, library.tree(source).counts.get(inside, 0))
        record = {"library": library, "roots": roots, "sources": {source}, "label": readable(name), "emptied": set(), "done": [], "made": []}
        return self.run("rename", record, [{"folder": (place, new), "size": size, "bytes": 0}], self.move_step, oncopies)

    def undo(self, name, default_only, oncopies):
        record = self.done.get(name)
        if not record or (default_only and record["sources"] != {record["library"].default}):
            raise ValueError("This can't be undone anymore")
        steps = record["done"][::-1]
        if not steps:
            raise ValueError("This was already undone")
        return self.run("unmove", record, steps, self.undo_step, oncopies)

    # A step is one folder, one photo with the files that belong to it, or the marks of a folder whose files are copied.
    # What was done is {"folder": (old, new)}, {"renamed": [(old, new)]} or {"marks": (old, new)}, with their places.

    def move_step(self, record, step):
        roots, result = record["roots"], {"size": step["size"], "bytes": step["bytes"]}
        if "marks" in step:
            old, new = step["marks"]
            if step["keep"] or self.is_gone(self.path_of(roots, old)):
                self.move_marks(record, old, new, step["keep"])
            return {"marks": (old, new), **result}
        if "folder" in step:
            self.rename_folder(roots, *step["folder"], record["made"])
            return {"folder": step["folder"], **result}
        above, names, target = step["files"]
        folder = self.check_folder(roots, above)
        source, inside = self.split(target)
        made = []
        there = self.trash.make_folder(roots[source], inside or ".", made)
        try:
            names = names[:1] + [x for x in names[1:] if os.path.lexists(os.path.join(folder, x))]
            for name in names:
                self.check_file(os.path.join(folder, name))
            start = len(os.path.splitext(names[0])[0])
            for number in itertools.count(1):  # all of them get the same number if any name is taken
                new = [x if number == 1 else f"{x[:start]} ({number}){x[start:]}" for x in names]
                try:
                    moved = self.transfer([(os.path.join(folder, x), os.path.join(there, y)) for x, y in zip(names, new)], roots[source])
                    break
                except FileExistsError:
                    pass
        except (OSError, ValueError):
            self.trash.take_back((), made)
            raise
        record["made"] += made
        return {"renamed": [(f"{above}/{x}", f"{target}/{y}") for x, y, is_moved in zip(names, new, moved) if is_moved], **result}

    def undo_step(self, record, step):
        roots = record["roots"]
        if "marks" in step:
            old, new = step["marks"]
            self.move_marks(record, new, old, False)
        elif "folder" in step:
            old, new = step["folder"]
            self.rename_folder(roots, new, old, [])
        else:
            pairs, made = step["renamed"], []
            self.check_folder(roots, pairs[0][1].rpartition("/")[0])
            for _, new in pairs:
                self.check_file(self.path_of(roots, new))
            source, inside = self.split(pairs[0][0])
            try:
                self.trash.make_folder(roots[source], inside.rpartition("/")[0] or ".", made)
                moved = self.transfer([(self.path_of(roots, new), self.path_of(roots, old)) for old, new in pairs], roots[source])
            except FileExistsError:
                self.trash.take_back((), made)
                raise ValueError("Something else has the old name now")
            except (OSError, ValueError):
                self.trash.take_back((), made)
                raise
            step = {**step, "renamed": [x for x, is_moved in zip(pairs, moved) if is_moved]}
        # One after it may not have been undone
        at = next(i for i in range(len(record["done"]) - 1, -1, -1) if record["done"][i].keys() == step.keys() and self.is_step(record["done"][i], step))
        del record["done"][at]
        return {k: (v[1], v[0]) if k in ("folder", "marks") else [(new, old) for old, new in v] if k == "renamed" else v for k, v in step.items()}

    @staticmethod
    def is_step(a, b):
        return a["renamed"][0] == b["renamed"][0] if "renamed" in a else all(a[k] == b[k] for k in a)

    def move_marks(self, record, old, new, keep):
        """Of a folder whose files are moved one by one, and of those in it"""
        library = record["library"]
        try:
            library.favorites.relocate_folders(old, new, keep)
        except ValueError as error:
            print(error)
        with library.lock:
            library.changes += 1

    def is_gone(self, folder):
        return not os.path.isdir(folder) or self.is_empty(folder)

    @staticmethod
    def check_file(path):
        try:
            if stat.S_ISREG(os.lstat(path).st_mode):
                return
        except OSError:
            raise ValueError("Some photos aren't there anymore")
        raise ValueError("Links can't be moved")

    @staticmethod
    def is_same(old, new):
        """A disk may not distinguish capital letters"""
        try:
            return os.path.samestat(os.lstat(old), os.lstat(new))
        except OSError:
            return False

    def rename_folder(self, roots, old, new, made):
        path, wanted = self.check_folder(roots, old), self.path_of(roots, new)
        source, inside = self.split(new)
        if self.has_mount(path, self.mounts()):
            raise ValueError(self.OTHER_DISK)
        above = []
        try:
            self.trash.make_folder(roots[source], inside.rpartition("/")[0] or ".", above)
            if self.is_same(path, wanted):
                os.rename(path, wanted)
            elif not self.trash.rename(path, wanted):
                raise ValueError(self.OTHER_DISK)
        except FileExistsError:
            self.trash.take_back((), above)
            raise ValueError("Something else there already has that name")
        except (OSError, ValueError):
            self.trash.take_back((), above)
            raise
        made += above

    def transfer(self, pairs, root):
        """Moves a photo and the files that belong to it, [(old path, new path)]. `root` is the source that they go to.

        Returns whether each one was moved. The photo always is, or an error says why none are. FileExistsError if a name is taken.
        """
        if self.rename_together(pairs):
            return [True] * len(pairs)
        folder = os.path.dirname(pairs[0][0])
        if os.statvfs(folder).f_flag & os.ST_RDONLY or not os.access(folder, os.W_OK | os.X_OK):
            raise ValueError("The app has no permission to remove photos from that folder")
        # Copies go to the trash folder first, where unfinished ones are removed at the next start
        there, made, temps, finals, infos = os.path.dirname(pairs[0][1]), [], [], [], []
        mounts = self.mounts()
        place = self.trash.make_folder(root, self.trash.FOLDER, made) if self.mount_of(root, mounts) == self.mount_of(there, mounts) else there
        try:
            for old, _ in pairs:
                original = os.open(old, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                try:
                    info = os.fstat(original)
                    if not stat.S_ISREG(info.st_mode):
                        raise ValueError("Links can't be moved")
                    temps.append(os.path.join(place, f".{secrets.token_hex(8)}.partial"))
                    self.trash.copy(original, temps[-1], info)
                finally:
                    os.close(original)
                infos.append(info)
            for i, (_, new) in enumerate(pairs):
                if not self.trash.rename(temps[i], new):
                    raise ValueError(self.OTHER_DISK)
                temps[i] = None
                finals.append(new)
            self.trash.sync_folder(there)
            if not all(self.is_unchanged(old, info) for (old, _), info in zip(pairs, infos)):
                raise ValueError("Some photos changed while they were copied, so they stayed in place")
            self.remove_original(pairs[0][0])
        except (OSError, ValueError):
            self.trash.take_back([*temps, *finals], ())
            raise
        finally:
            self.trash.take_back((), made)  # unless something else is in there
        # From here on, the photo is only at its new place
        moved = [True]
        for (old, new), info in zip(pairs[1:], infos[1:]):
            try:
                if not self.is_unchanged(old, info):
                    raise ValueError("it has changed")
                self.remove_original(old)
                moved.append(True)
            except (OSError, ValueError) as error:
                print(f"Kept {old} where it was: {error}")
                self.trash.take_back([new], ())
                moved.append(False)
        return moved

    @staticmethod
    def is_unchanged(path, info):
        try:
            now = os.lstat(path)
        except OSError:
            return False
        return (now.st_dev, now.st_ino, now.st_size, now.st_mtime_ns) == (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)

    @staticmethod
    def remove_original(path):
        """An error only if it is certain that it is still there. Otherwise the copy has to stay."""
        try:
            os.unlink(path)
        except OSError:
            if os.path.lexists(path):
                raise

    def rename_together(self, pairs):
        """All or none. False if they are on another disk. FileExistsError if a name is taken."""
        for _, new in pairs:
            if os.path.lexists(new):
                raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), new)
        done = []
        try:
            for old, new in pairs:
                if not self.trash.rename(old, new):
                    if done:
                        raise ValueError(self.OTHER_DISK)
                    return False
                done.append((old, new))
            return True
        except (OSError, ValueError):
            for old, new in reversed(done):
                try:
                    self.trash.rename(new, old)
                except OSError as error:
                    print(f"Could not move {new} back to {old}: {error}")
            raise

    @staticmethod
    def mounts():
        """Folders with a mount of their own can't be renamed, and neither should those around them"""
        try:
            with open("/proc/self/mounts", "rb") as lines:
                found = [line.split()[1] for line in lines]
            return [os.fsdecode(re.sub(rb"\\([0-7]{3})", lambda x: bytes([int(x[1], 8)]), x)) for x in found]
        except (OSError, IndexError):
            return []

    @staticmethod
    def mount_of(path, mounts):
        return max((x for x in mounts if path == x or path.startswith(x.rstrip(os.sep) + os.sep)), key=len, default="")

    @staticmethod
    def has_mount(path, mounts):
        """Whether the folder is one, or has one in it"""
        return any(x == path or x.startswith(path + os.sep) for x in mounts)

    def run(self, kind, record, steps, action, oncopies):
        """Does one step after the other in the background, and waits a moment for the end."""
        library = record["library"]

        def work(job):
            done, noted, in_a_row, copies, copied = [], time.time(), 0, [], 0

            def watch(count, done=False):
                job["copied"] += count
                if job["stop"] and not done:
                    raise Stopped("Stopped")
            try:
                for step in list(steps):
                    if job["stop"]:
                        break
                    try:
                        with library.deleting:  # not for all of them, so that other screens don't wait
                            self.trash.watch = watch
                            try:
                                result = action(record, step)
                            finally:
                                self.trash.watch = None
                            done.append(result)
                            if kind != "unmove":
                                record["done"].append(result)
                        job["done"] += step["size"]
                        in_a_row = 0
                        copied += step["bytes"]
                    except Stopped:
                        break  # that file stayed where it was
                    except (OSError, ValueError) as error:
                        is_full = isinstance(error, OSError) and error.errno in (errno.ENOSPC, errno.EDQUOT)
                        if isinstance(error, OSError):
                            print(f"Could not move something: {error}")
                            error = ("The app has no permission to change that folder" if error.errno in (errno.EACCES, errno.EPERM, errno.EROFS) else
                                     "There is no space left" if is_full else
                                     f"Something could not be moved: {error.strerror}")
                        job["failed"] += step["size"]
                        job["reason"] = library.words(str(error))
                        in_a_row += 1
                        if is_full or in_a_row >= GIVE_UP_AFTER:
                            break
                    job["copied"] = copied
                    if time.time() - noted > 2:
                        copies += self.note(job, record, done)
                        done, noted = [], time.time()
            finally:
                copies += self.note(job, record, done)
                with library.deleting:
                    if kind == "unmove":
                        if not record["done"]:
                            self.trash.take_back((), record["made"])  # only those that are empty
                            record["made"] = []
                    elif job["done"]:
                        job["item"] = self.keep(self.done, record, self.KEPT)
                        timer = threading.Timer(self.TIDY_AFTER, self.tidy, [record])
                        timer.daemon = True
                        timer.start()
                    else:
                        for step in record["done"][::-1]:  # only marks
                            self.undo_step(record, step)
                        self.trash.take_back((), record["made"])
            self.move_copies(copies, oncopies)

        job = library.start_job(kind, sum(x["size"] for x in steps), work, sum(x["bytes"] for x in steps), label=record["label"], arrived=[])
        until = time.monotonic() + self.ANSWER_AFTER
        while job["running"] and time.monotonic() < until:
            time.sleep(0.01)
        return job

    def note(self, job, record, done):
        """Lets the lists, marks and dates follow. Returns [(old path, new path)] of the photos."""
        between = {}  # (source, new source): what was moved, with the paths inside them
        for step in done:
            for old, new in step.get("renamed", ()):
                (source, inside), (to, there) = self.split(old), self.split(new)
                between.setdefault((source, to), ({}, []))[0][inside] = there
            if "folder" in step:
                (source, inside), (to, there) = map(self.split, step["folder"])
                between.setdefault((source, to), ({}, []))[1].append((inside, there))
        copies, ids = [], {}
        for (source, to), (files, folders) in between.items():
            for library in self.libraries:
                # A folder can be a source of photos and one of videos
                mine = library is record["library"]

                def named(name):
                    others = [x for x, root in list(library.roots.items()) if self.is_same(os.path.realpath(root), record["roots"][name])]
                    return [name, *(x for x in others if x != name)] if mine else others
                places = named(to)
                for name in named(source):
                    found, problem = library.relocate(name, files, folders, name if name in places else places[0] if places else None)
                    if problem:
                        print(problem)
                        job["reason"] = problem
                    ids.update((old, new) for old, (new, *_) in found.items())
                    copies += [(old, new) for _, old, new in found.values() if new]
        if not ids:
            return copies
        self.duplicates.relocate({old: new for old, new in ids.items() if new})
        # Something that came back or got the name of another one isn't gone
        new = {x for x in ids.values() if x}
        job["photos"] = [x for x in {*job["photos"], *ids} if x not in new]
        job["arrived"] += new
        return copies

    def move_copies(self, copies, oncopies):
        """They would only be made again, so this must not fail or take long."""
        until = time.monotonic() + self.COPIES_FOR

        def work(start, end):
            for i in range(start, len(copies), 100):
                if time.monotonic() > end:
                    return i
                try:
                    oncopies(copies[i:i + 100])
                except (OSError, sqlite3.Error) as error:
                    print(f"Could not keep the resized copies of photos that were moved: {error}")
            return len(copies)
        left = work(0, until)
        if left < len(copies):
            threading.Thread(target=work, args=(left, float("inf")), daemon=True).start()

    def tidy(self, record):
        """Removes the folders that are empty now, like after deleting"""
        with record["library"].deleting:
            if not record["done"]:
                return  # it was undone
            for place in sorted(record["emptied"], key=len, reverse=True):
                source, inside = self.split(place)
                folder = self.path_of(record["roots"], place)
                if inside and os.path.isdir(folder) and os.path.realpath(folder) == folder:
                    for inner in [x for x, *_ in os.walk(folder, topdown=False)] if self.is_empty(folder) else ():
                        if os.path.isdir(inner):  # it goes with the one above it
                            self.trash.tidy(inner, record["roots"][source])

    def is_empty(self, folder):
        """Whether no files are in it or further inside, except for those that computers make"""
        for _, dirs, names in os.walk(folder):
            if self.trash.LEFTOVER_FOLDER in dirs:
                dirs.remove(self.trash.LEFTOVER_FOLDER)
            if not all(self.trash.is_leftover_name(x) for x in names):
                return False
        return True


class Previews:
    """A picture of each video for the gallery, in the image cache. What is known about the video is in its comment."""
    LARGE, SMALL = 800, 400
    AT_ONCE = 2
    LONGEST = 30  # seconds to read a video
    AGAIN = 600  # seconds until one that couldn't be read is tried again

    def __init__(self, cache):
        self.cache, self.slots = cache, Slots(self.AT_ONCE)
        self.failed = {}  # name of the copy: when
        self.locks = [threading.Lock() for _ in range(16)]  # so that no video is read twice at the same time

    @classmethod
    def names(cls, path, version):
        return [copy_name(path, version, f"video {size}") for size in (cls.SMALL, cls.LARGE)]

    def get(self, path, large):
        """Returns the picture, or None if the video can't be read."""
        info = path.stat()
        names = self.names(path, f"{info.st_mtime_ns}-{info.st_size}")
        cached = self.cache.read(names[large])
        if cached is not None:
            return cached
        with self.locks[int(names[0][:4], 16) % len(self.locks)]:
            cached = self.cache.read(names[large])
            if cached is not None:
                return cached
            if time.time() - self.failed.get(names[0], 0) < self.AGAIN:
                return None
            with self.slots, self.cache.resizing_one():
                copies = self.make(path)
            if not copies:
                self.failed = {k: v for k, v in self.failed.items() if time.time() - v < self.AGAIN}
                self.failed[names[0]] = time.time()
                return None
            for name, data in zip(names, copies):
                self.cache.write(name, data)
            return copies[large]

    def make(self, path):
        try:
            result = subprocess.run([sys.executable, "-I", str(HERE / "video.py"), str(path), str(self.LARGE)],
                                    stdin=subprocess.DEVNULL, capture_output=True, timeout=self.LONGEST)
        except subprocess.TimeoutExpired:
            return print(f"Can't read the video {path}: it takes too long")
        about, _, data = result.stdout.partition(b"\n")
        if result.returncode or not data:
            reason = result.stderr.decode("utf-8", "replace").strip().splitlines()
            return print(f"Can't read the video {path}: {reason[-1] if reason else result.returncode}")
        copies = []
        with Image.open(io.BytesIO(data)) as image:
            for size in (self.LARGE, self.SMALL):
                image.thumbnail((size, size))
                buffer = io.BytesIO()
                image.save(buffer, "JPEG", quality=88, comment=about)
                copies.insert(0, buffer.getvalue())
        return copies

    @staticmethod
    def about(data):
        """The length and formats of the video, from its picture"""
        try:
            with Image.open(io.BytesIO(data)) as image:
                return json.loads(image.info["comment"])
        except (OSError, KeyError, ValueError):
            return {}


def byte_range(header, size):
    """The first byte and the number of bytes that are asked for, None for everything, or ValueError if they aren't there."""
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip())
    if not match or not any(match.groups()):
        return None
    first, last = match.groups()
    if not first:
        start, end = max(0, size - int(last)), size - 1
    else:
        start, end = int(first), min(int(last or size - 1), size - 1)
        if last and int(last) < start:
            return None
    if start >= size or end < start:
        raise ValueError("That part isn't there")
    return start, end - start + 1


BOOLEANS = ("startChosen", "galleryNames", "favoritesFlat", "groupBySource", "destructive", "defaultOnly", "keepAwake", "gridWideCells", "kenBurns", "imageFill", "keepTop", "wallVideos", "wallMotion", "showAlbumName")
NUMBERS = {"gridSpeed": (1, 500), "photoTime": (1, 3600), "fadeTime": (0, 5), "photosAtOnce": (1, 40),
           "interval": (1, 3600), "transitionDuration": (0, 5), "gridInterval": (0.1, 5), "gridChangeCount": (1, 30),
           "gridColumns": (1, 20), "gridRows": (1, 20), "gridSize": (1, 22), "gallerySize": (2, 24), "wallSize": (10, 1500),
           "borderSize": (0, 40), "accentColor": (0, 35), "cacheLimit": (0, 1000),
           "maxImageSize": (256, 7680), "rescanSeconds": (10, 604800), "photosProcessed": (4, 10)}
INTEGERS = ("gallerySize", "wallSize", "gridSpeed", "photosAtOnce", "gridColumns", "gridRows", "gridSize", "gridChangeCount", "borderSize", "accentColor", "maxImageSize",
            "rescanSeconds", "photosProcessed")
TENTHS = ("photoTime", "fadeTime", "transitionDuration", "gridInterval", "cacheLimit")
AUTOMATIC = {"fadeTime": 1, "photosAtOnce": 1}  # one beta stored None, which now means these
SERVER_ONLY = ("cacheLimit", "maxImageSize", "rescanMode", "rescanSeconds", "rescanAt", "prefillMode", "prefillDay", "prefillAt", "prefillCopies", "photosProcessed", "sourcesOff", "defaultSource", "videoSourcesOff", "defaultVideoSource", "sourcesHidden", "videoSourcesHidden", "destructive", "favoriteOrder", "favoriteKept", "favoriteLooks", "startChosen")  # about the server, so not part of what a screen gets or stores
FRAME_SHAPES = {"9:16": 9 / 16, "2:3": 2 / 3, "3:4": 3 / 4, "4:5": 4 / 5, "1:1": 1,
                "5:4": 5 / 4, "4:3": 4 / 3, "3:2": 3 / 2, "16:9": 16 / 9}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")  # as datetime counts them
CHOICES = {"gridShape": tuple(FRAME_SHAPES), "layout": ("single", "splitview", "tripleview", "quadview", "grid"), "style": ("none", "solid", "transition", "blur"),
           "transition": ("fade", "crossfade", "slide", "flip", "scale", "random"),
           "accent": ("blue", "teal", "green", "yellow", "orange", "red", "pink", "purple", "lightgrey", "darkgrey", "contrast"),
           "theme": ("night", "day", "auto"), "rescanMode": ("every", "daily"),
           "prefillMode": ("off", "daily", "weekly"), "prefillDay": WEEKDAYS, "prefillCopies": ("small", "large"), "openIn": ("slideshow", "gallery", "videos", "wall"), "folderOrder": ("name", "newest", "oldest"),
           "background": ("blur", "black", "offblack", "darkgrey", "grey", "lightgrey", "white")}
PATTERNS = {
    "rescanAt": r"([01][0-9]|2[0-3]):[0-5][0-9]",  # in the time zone of the server
    "prefillAt": r"([01][0-9]|2[0-3]):[0-5][0-9]",
    "language": r"[a-z]{2}([A-Z]{2})?",
    "baseFontSize": r"\d{1,3}(px|%|em|rem)",
}
OPTIONAL = ("baseFontSize",)
RETIRED = ("primaryColor", "secondaryColor",  # replaced by the day and night looks
           "showProgressBar", "showPhotoDate", "photoDateFormat",  # the bar and the date are gone
           "gridZoom", "gridPan",  # one beta had these for the grid
           "gallery",  # every screen has it now
           "fullscreenOnTap")  # only the buttons ask for full screen


def convert_favorites(own):
    """Older versions had one type of favorites, and a switch for a slideshow of only those."""
    only = own.pop("favoritesOnly", None)
    if type(only) is bool and "favoriteFilter" not in own:
        own["favoriteFilter"] = ["favorite"] if only else []
    for key in ("favoriteTypes", "favoriteFilter"):
        if isinstance(own.get(key), list):
            own[key] = [OLD_TYPES.get(x, x) if isinstance(x, str) else x for x in own[key]]


def keep_types(in_use, marks):
    """Older versions had more types. This chooses those that stay: the ones in use, then those with the most marks."""
    last = [x for x in FAVORITE_TYPES if x not in DROPPED_FIRST]
    ranked = sorted(FAVORITE_TYPES, key=lambda x: (x not in in_use, -marks[x], x not in last))
    return [x for x in FAVORITE_TYPES if x in ranked[:MOST_TYPES]]


def arrange_types(settings):
    """Puts the types of favorites in use in the order that was chosen."""
    kept = settings["favoriteKept"]
    order = settings["favoriteOrder"] = [x for x in settings["favoriteOrder"] or kept if x in kept]
    used = settings["favoriteTypes"] = [x for x in order if x in settings["favoriteTypes"]] or order[:1]
    settings["favoriteTop"] = [x for x in used if x in settings["favoriteTop"]] or used[:MOST_TOP]


class Icons:
    """The icons that the types of favorites can have. All of them take much memory, so only those in use are kept."""
    PATH = HERE / "icons.json.gz"

    def __init__(self):
        self.known = {}  # name: (its path, the path of its outline or an empty text)

    def find(self, name):
        """Its paths, or None if there is no such icon"""
        if name not in self.known:
            standard = {icon for _, icon, _ in STANDARD_LOOKS.values()}
            for icon, _, path, outline in json.loads(gzip.decompress(self.PATH.read_bytes())):
                if icon == name or icon in standard:
                    self.known[icon] = path, outline
        return self.known.get(name)


ICONS = Icons()


def check_look(look):
    """Checks the name, icon and color that someone chose for a type of favorites. Raises ValueError."""
    if not isinstance(look, dict) or not all(isinstance(look.get(k), str) for k in ("name", "icon", "color")):
        raise ValueError("Expected a name, an icon and a color")
    name = look["name"].strip()
    if not 0 < len(name) <= LONGEST_TYPE_NAME or not name.isprintable():
        raise ValueError(f"The name must have 1 to {LONGEST_TYPE_NAME} characters")
    if not re.fullmatch("#[0-9a-f]{6}", look["color"]):
        raise ValueError("Choose a color")
    if not ICONS.find(look["icon"]):
        raise ValueError("Choose an icon")
    return {"name": name, "icon": look["icon"], "color": look["color"]}


def look_of(kind, settings):
    """How a type of favorites looks now"""
    name, icon, colors = STANDARD_LOOKS[kind]
    own = settings["favoriteLooks"].get(kind)
    if own:
        name, icon = own["name"], own["icon"]
        if own["color"] != colors[0]:  # the second one is halfway to white
            colors = own["color"], "#" + "".join(f"{(int(own['color'][i:i + 2], 16) + 255) // 2:02x}" for i in (1, 3, 5))
    path, outline = ICONS.find(icon)
    return {"id": kind, "name": name, "icon": path, "outline": outline, "colors": colors, "iconName": icon}


def use_types(settings, *libraries):
    for library in libraries:
        library.types = tuple(settings["favoriteTypes"])
        library.type_names = {x: look_of(x, settings)["name"] for x in library.types}


def is_name_list(value):
    return (isinstance(value, list) and len(value) <= 1000
            and all(isinstance(x, str) and 0 < len(x) <= 255 for x in value))


def validate(changes):
    """Checks settings sent by the admin page. Raises ValueError naming the bad one."""
    if not isinstance(changes, dict):
        raise ValueError("Expected an object")
    clean = {}
    for key, value in changes.items():
        if key in BOOLEANS:
            valid = isinstance(value, bool)
        elif key in AUTOMATIC and value is None:
            value, valid = AUTOMATIC[key], True
        elif key in NUMBERS:
            low, high = NUMBERS[key]
            if key == "gridSpeed" and type(value) is int and high < value <= 600:  # the most in one beta
                value = high
            valid = type(value) in ((int,) if key in INTEGERS else (int, float)) and low <= value <= high
            if valid and key in TENTHS:
                value = round(value, 1)
        elif key in CHOICES:
            valid = value in CHOICES[key]
        elif key in ("sourcesOff", "videoSourcesOff", "sourcesHidden", "videoSourcesHidden"):
            valid = is_name_list(value)
        elif key in ("favoriteTypes", "favoriteFilter"):
            valid = isinstance(value, list) and all(x in FAVORITE_TYPES for x in value)
            if valid:
                value = [x for x in FAVORITE_TYPES if x in value]
                if key == "favoriteTypes" and not 1 <= len(value) <= MOST_TYPES:
                    raise ValueError(f"Choose 1 to {MOST_TYPES} categories")
        elif key == "favoriteTop":
            valid = isinstance(value, list) and all(x in FAVORITE_TYPES for x in value)
            if valid and len(set(value)) > MOST_TOP:
                raise ValueError(f"Choose up to {MOST_TOP} top categories")
        elif key == "favoriteOrder":
            valid = isinstance(value, list) and all(x in FAVORITE_TYPES for x in value)
            if valid:
                value = list(dict.fromkeys((*value, *FAVORITE_TYPES)))  # with those that are missing at the end
        elif key in ("defaultSource", "defaultVideoSource"):
            valid = isinstance(value, str) and len(value) <= 255
        elif key in PATTERNS:
            if key in OPTIONAL and value in ("", None):
                value, valid = None, True
            else:
                valid = isinstance(value, str) and re.fullmatch(PATTERNS[key], value) is not None
        else:
            raise ValueError(f"Unknown setting: {key}")
        if not valid:
            raise ValueError(f"Invalid value for {key}")
        clean[key] = value
    return clean


def rescan_interval(settings):
    """The seconds after which a screen that asks for photos starts a scan. With a daily time, only that time does."""
    return settings["rescanSeconds"] if settings["rescanMode"] == "every" else math.inf


def next_daily(at, after, day=None):
    """The first time the clock shows `at`, such as "03:00", after that moment. With a day, such as "sunday", only on that one."""
    hour, minute = map(int, at.split(":"))
    due = after.replace(hour=hour, minute=minute, second=0, microsecond=0)
    due = due if due > after else due + timedelta(days=1)
    return due if day is None else due + timedelta(days=(WEEKDAYS.index(day) - due.weekday()) % 7)


def run_schedules(settings, libraries, prefill):
    """Scans and fills the cache at the chosen times, also if no screen is open. Looks at the clock often, because it
    can be changed, and so can the settings."""
    before, waiting = datetime.now(), False
    while True:
        time.sleep(10)
        now = datetime.now()
        if settings["rescanMode"] == "daily" and next_daily(settings["rescanAt"], before) <= now:
            for library in libraries:
                library.scan_soon()
        mode = settings["prefillMode"]
        if mode != "off" and next_daily(settings["prefillAt"], before, settings["prefillDay"] if mode == "weekly" else None) <= now:
            waiting = True
        job = libraries[0].jobs.get("index", {})
        if mode == "off" or job.get("running") and job.get("prefill"):
            waiting = False  # one that is still running goes on, and there is no second one after it
        if waiting:
            try:
                prefill(settings["prefillCopies"] == "large")
                waiting = False
            except ValueError:
                pass  # folders are being indexed, so it starts after that
        before = now


OLD_MOTION = {"imageZoom": True, "imagePan": False}  # what they were at first


def convert_motion(own, shared=OLD_MOTION):
    """Zoom and Pan were two settings. Ken Burns is on if either was. Returns whether there was anything to convert."""
    old = {k: own.pop(k) for k in OLD_MOTION if k in own}
    if old and "kenBurns" not in own:
        own["kenBurns"] = any(v is True for v in {**shared, **old}.values())
    return bool(old)


OLD_GRID = ("gridColumns", "gridRows")  # kept in the files for older versions, but no longer used


def convert_grid(own, shared):
    """Adds the grid size and frame shape that match older column and row numbers on a 16:9 screen."""
    if type(own.get("gridShape")) is int:  # one beta stored a slider position
        own["gridShape"] = {-3: "9:16", -2: "2:3", -1: "3:4", 0: "1:1", 2: "3:2", 3: "16:9"}.get(own["gridShape"], "4:3")
    if any(k in own for k in OLD_GRID) and not ("gridSize" in own or "gridShape" in own):
        columns, rows = ({"gridColumns": 4, "gridRows": 3, **shared, **own}[k] for k in OLD_GRID)
        ratio = (16 / columns) / (9 / rows)
        own["gridSize"] = min(20, max(1, round(math.sqrt(columns * rows * 16 / 9))))
        own["gridShape"] = min(FRAME_SHAPES, key=lambda k: abs(math.log(FRAME_SHAPES[k] / ratio)))


OLD_TIMING = {"interval": 20, "transitionDuration": 1, "gridChangeCount": 1, "gridInterval": 2,
              "photosAtOnce": 1}  # also only kept


def grid_photos(settings):
    """About how many photos a grid shows. The same numbers as in web/src/lib/constants/grid.ts, for a 16:9 screen."""
    ratio = FRAME_SHAPES[settings["gridShape"]]
    side = max(1920 / settings["gridSize"], math.sqrt(1920 * 1080 / 288))
    columns = max(1, round(1920 / (side * math.sqrt(ratio))))
    rows = max(1, round(1080 / (side / math.sqrt(ratio))))
    doubles = settings["gridWideCells"] and ((ratio < 1 and columns > 1) or (ratio > 1 and rows > 1))
    return columns * rows / (1.5 if doubles else 1)


def convert_timing(old):
    """The photo time and fade that come closest to the four oldest timing settings."""
    old = {**DEFAULTS, **OLD_TIMING, **old}
    seconds = old["interval"]
    if old["layout"] == "grid":
        photos = grid_photos(old)
        seconds = round(photos * old["gridInterval"] / min(photos, old["gridChangeCount"]))
    return {"photoTime": min(3600, max(1, seconds)),
            "fadeTime": old["transitionDuration"]}


def convert_speed(old):
    """The number of photos every 10 seconds that keeps each photo in the grid as long as before."""
    old = {**DEFAULTS, **old}
    return {"gridSpeed": min(400, max(1, round(grid_photos(old) * 10 / old["photoTime"])))}


def convert_accent(old):
    """The nearest of the fixed accent colors for a position on the older color slider, where 0 was tan."""
    position = old.get("accentColor", 0)
    hue = 39 + position * 10
    hues = {4: "red", 28: "orange", 48: "yellow", 143: "green", 178: "teal", 215: "blue", 275: "purple", 330: "pink"}
    nearest = hues[min(hues, key=lambda k: abs((hue - k + 180) % 360 - 180))]
    return {"accent": nearest if position else "contrast"}


# What each screen has for itself. Everything else is the same on all of them.
OWN_SETTINGS = ("defaultOnly", "favoritesFlat")
# What the menus of a screen may change for all of them. They need only the access token, not the admin password.
QUICK_SETTINGS = ("transition", "gridSpeed", "photoTime", "fadeTime", "gridShape", "kenBurns", "imageFill", "keepTop",
                  "theme", "background", "accent", "borderSize", "gridWideCells", "galleryNames", "wallVideos", "wallMotion",
                  "folderOrder", "groupBySource", "favoriteFilter", "layout", "gridSize", "wallSize")
# Each browser can zoom these for itself, until they are set for all screens again
ZOOMED = ("layout", "gridSize", "wallSize")


class Devices:
    """Screens that have opened the slideshow, each with what is only for itself, as in OWN_SETTINGS.

    Screens of older versions had all kinds of settings of their own. Those stay in the file, for going
    back to an older version and for the admin page, which offers them as a start for the shared ones.
    """
    LIMIT = 200
    SAVE_SEEN = 86400  # "last seen" alone is written once a day, to spare the disk

    def __init__(self, path):
        self.path, self.items, self.saved = path, {}, time.time()
        self.lock = threading.Lock()
        if not path.exists():
            return
        try:
            for key, item in json.loads(path.read_text()).items():
                self.items[key] = {"name": str(item["name"]), "seen": float(item["seen"]),
                                   "settings": self.readable({**item["settings"], **item.get("newer", {})})}
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            self.items = {}
            backup = path.with_suffix(".bad")
            path.replace(backup)
            print(f"Could not read {path.name} ({error}); moved it to {backup.name}")

    @staticmethod
    def readable(settings):
        """Drops settings this version doesn't know, instead of losing every screen over one."""
        clean = {}
        if type(settings.get("gridShape")) is int:
            convert_grid(settings, {})
        convert_favorites(settings)
        for key, value in settings.items():
            if key in RETIRED:
                continue
            if key in OLD_MOTION:  # converted at the start, when the shared settings are known
                clean[key] = value
                continue
            try:
                clean.update(validate({key: value}))
            except ValueError:
                print(f"Ignoring {key} in devices.json")
        return clean

    def save(self):
        stored = {}
        for key, item in self.items.items():
            # The first version with screens rejects the whole file over a setting it doesn't know, so
            # later settings are kept apart. That makes it safe to go back to it.
            known = dict(item["settings"])
            newer = {k: known.pop(k) for k in (
                "theme", "background", "borderSize", "gridWideCells", "gridSize", "gridShape",
                "accentColor", "keepAwake", "photoTime", "fadeTime", "photosAtOnce",
                "gridSpeed", "accent", "transition", "defaultOnly", "openIn", "gallerySize", "galleryNames", "wallSize", "wallVideos", "wallMotion", "favoritesFlat", "favoriteFilter", "kenBurns", "keepTop") if k in known}
            if known.get("layout") == "quadview":
                newer["layout"], known["layout"] = "quadview", "tripleview"
            for number, low, high in (("gridColumns", 1, 16), ("gridRows", 1, 16), ("gridChangeCount", 1, 10),
                                      ("interval", 3, 3600)):
                if number in known and not low <= known[number] <= high:
                    newer[number], known[number] = known[number], min(high, max(low, known[number]))
            stored[key] = {**item, "settings": known, **({"newer": newer} if newer else {})}
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(stored, indent=2))
        temp.replace(self.path)
        self.saved = time.time()

    def register(self, key):
        """Returns the screen, adding it if it is new, or None if it can't be added."""
        if key in self.items:
            return self.items[key]
        if not re.fullmatch(r"[\w. -]{1,64}", key):
            return None
        if len(self.items) >= self.LIMIT:
            # A shield only comes off on purpose. Those with the least to lose go first.
            unused = [k for k, v in self.items.items() if not v["settings"].get("defaultOnly")]
            if not unused:
                return None
            del self.items[min(unused, key=lambda k: (bool(self.items[k]["settings"]), self.items[k]["seen"]))]
        self.items[key] = {"name": self.default_name(key), "seen": time.time(), "settings": {}}
        return self.items[key]

    @staticmethod
    def default_name(key):
        # Browsers make up a UUID; ?client=kitchen gives a readable name
        return f"Screen {key[:4].upper()}" if re.fullmatch(r"[0-9a-f-]{36}", key) else key[:40]

    def touch(self, key):
        with self.lock:
            new = key not in self.items
            device = self.register(key)
            if device:
                device["seen"] = time.time()
                if new or time.time() - self.saved > self.SAVE_SEEN:
                    self.save()

    def settings(self, key):
        with self.lock:
            own = self.items[key]["settings"] if key in self.items else {}
            return {k: own[k] for k in OWN_SETTINGS if k in own}

    def update(self, key, changes):
        with self.lock:
            device = self.register(key)
            if not device:
                raise ValueError("This screen can't be saved, because too many others have the shield on.")
            device["settings"].update(changes)
            self.save()

    def starts(self, settings):
        """The screens with settings of their own from older versions that differ from the shared ones."""
        found = []
        with self.lock:
            for key, item in self.items.items():
                own = {k: v for k, v in item["settings"].items()
                       if k in DEFAULTS and k not in (*OWN_SETTINGS, *SERVER_ONLY, "favoriteFilter") and v != settings[k]}
                if own:
                    found.append({"id": key, "name": item["name"], "seen": item["seen"], "settings": own})
        return sorted(found, key=lambda x: -x["seen"])


class Sessions:
    """Browsers signed in to the admin page, so that they never have to store the password.

    Only a hash of each sign-in is kept. It includes the password, so changing that ends them all.
    """
    LIMIT = 100

    def __init__(self, path, password):
        self.path, self.password, self.items = path, password, {}
        self.lock = threading.Lock()
        try:
            self.items = {str(k): float(v) for k, v in json.loads(path.read_text()).items()}
        except FileNotFoundError:
            pass
        except (ValueError, TypeError, AttributeError) as error:
            print(f"Could not read {path.name} ({error}); admin browsers must sign in again")

    def digest(self, session):
        return hmac.new(self.password.encode(), session.encode(), "sha256").hexdigest()

    def save(self):
        temp = self.path.with_suffix(".tmp")
        temp.unlink(missing_ok=True)
        with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT, 0o600), "w") as file:
            json.dump(self.items, file)
        temp.replace(self.path)

    def create(self, days):
        session = secrets.token_urlsafe(32)
        with self.lock:
            active = sorted((v, k) for k, v in self.items.items() if v > time.time())
            self.items = {k: v for v, k in active[-(self.LIMIT - 1):]}
            self.items[self.digest(session)] = time.time() + days * 86400
            self.save()
        return session

    def valid(self, session):
        with self.lock:
            return bool(self.password) and self.items.get(self.digest(session), 0) > time.time()

    def revoke(self, session, everywhere):
        with self.lock:
            if everywhere:
                self.items = {}
            else:
                self.items.pop(self.digest(session), None)
            self.save()


def make_handler(library, settings, cache, token, admin_password, config_path, devices, sessions, trash, videos, duplicates, moves):
    save_lock = threading.RLock()  # save_shared can be part of a longer change
    slots = Slots(settings["photosProcessed"])
    previews = Previews(cache)
    tiles = Tiles(cache, slots, previews)
    link_key = secrets.token_bytes(32)  # for the links to videos, which end with the server
    LINK_LASTS = 6 * 3600  # seconds

    def copier(large):
        """What makes the copies of a photo that are missing, with or without the large one"""
        largest = settings["maxImageSize"]
        sizes = {min(x, largest) for x in GRID_SIZES} | ({largest} if large else set())

        def make(path):
            if settings["maxImageSize"] != largest:
                raise NoSpace("The Max image size was changed. Please start again")
            make_copies(path, sizes, cache, slots)
            with slots:
                tiles.make(path)
        return make

    def prefill_video(path):
        info = path.stat()
        if cache.is_full() and not all(map(cache.has, Previews.names(path, f"{info.st_mtime_ns}-{info.st_size}"))):
            raise NoSpace(CACHE_FULL)
        try:
            tiles.make(path)  # makes the picture too, unless the tiny copy is already there
            if not previews.get(path, False):
                raise ValueError("the video can't be read")
        except OSError as error:
            if error.errno in (errno.ENOSPC, errno.EDQUOT):
                raise NoSpace(f"The image cache can't be written: {error.strerror}")
            raise

    def prefill(large):
        """Makes the copies of all photos and the pictures of all videos in the background. Looks for new ones first."""
        def work(job):
            log("Pre-filling the cache")
            began, now = time.monotonic(), time.time()
            for shown in (library, videos):
                if not job["stop"]:
                    shown.scan_since(now)
            groups = [(library, library.files_to_prefill(), copier(large)), (videos, videos.files_to_prefill(), prefill_video)]
            job["total"], job["looking"] = sum(len(paths) for _, paths, _ in groups), False
            # At most half, so that the screens don't have to wait
            for shown, paths, make in groups:
                shown.index_files(job, paths, max(1, settings["photosProcessed"] // 2), make)
            left = job["total"] - job["done"] - job["failed"]
            log(f"Pre-filling the cache {'stopped' if left else 'ended'} after {seconds_since(began)}: {job['done']:,} done, "
                f"{job['failed']:,} failed, {left:,} left. {job['reason']}".rstrip())
        # Until the scan has ended, the total is the number of those that are known
        return library.start_job("index", len(library.files_to_prefill()) + len(videos.files_to_prefill()), work, prefill=True, looking=True)

    class Handler(BaseHTTPRequestHandler):
        def send(self, data, mime, status=200, about=None):
            self.send_response(status)
            if about:
                self.send_header("X-Video", about)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def json(self, value):
            self.send(json.dumps(value).encode(), "application/json")

        def authorized(self):
            if not token:
                return True
            sent = self.headers.get("Authorization", "")
            return hmac.compare_digest(sent.encode(), f"Bearer {token}".encode())

        def bearer(self):
            return self.headers.get("Authorization", "").removeprefix("Bearer ")

        def has_password(self):
            # Headers arrive as Latin-1, so the page sends the password in the body instead
            sent = self.read_json().get("password")
            return bool(admin_password) and isinstance(sent, str) and hmac.compare_digest(
                sent.encode(), admin_password.encode())

        def is_admin(self, signing_in=False):
            ok = self.has_password() if signing_in else sessions.valid(self.bearer())
            if not ok:
                time.sleep(1)  # slows down password guessing
                self.send(b"Unauthorized", "text/plain", 401)
            return ok

        def status(self):
            marks = library.favorites.counts() + videos.favorites.counts()
            self.json({"settings": {k: settings[k] for k in DEFAULTS}, "categories": [
                           {**look_of(x, settings), "marks": marks[x], "standard": look_of(x, {"favoriteLooks": {}})} for x in settings["favoriteKept"]],
                       "droppedMarks": {STANDARD_LOOKS[x][0]: marks[x] for x in FAVORITE_TYPES if marks[x] and x not in settings["favoriteKept"]},
                       "photos": len(library.ids),
                       "scanned": library.scanned, "clock": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), "sources": library.listing(),
                       "problem": library.problem(), "looking": library.looking(),
                       "videoSources": videos.listing(), "videosLooking": videos.looking(), "deleteProblem": trash.problem(), "deleted": len(trash.listing()),
                       "duplicates": duplicates.summary(library), "starts": [] if settings["startChosen"] else devices.starts(settings), "cache": cache.usage()})

        def config_for(self, client):
            own = devices.settings(client)
            shown = {k: v for k, v in {**settings, **own}.items() if k not in (*SERVER_ONLY, *OLD_GRID, *OLD_TIMING, "accentColor")}
            # Tells screens when the default source changes. Not its name, because this needs no token.
            name = settings["defaultSource"] if library.has_shield() else ""
            video_name = settings["defaultVideoSource"]
            wanted, shielded = self.wanted(), self.default_only(client)
            return {**shown, "favoriteDetails": [look_of(x, settings) for x in library.types] if self.authorized() else [],  # their names can be private
                    "favoriteFilter": list(wanted), "defaultOnly": shielded, "sharedSettings": True,  # a page of an older version loads again because of it
                    "tokenMissing": not token,
                    "defaultSource": self.hint(name), "defaultVideoSource": self.hint(video_name),
                    # These change with the sources that are on. The shield has only the default ones.
                    "photoSources": "" if shielded else self.hint(json.dumps(sorted(library.off))),
                    "videoSources": "" if shielded else self.hint(json.dumps(sorted(videos.off))),
                    "hasVideos": videos.has_any(shielded),
                    # For screens with a filter: when to check the photos they have loaded, and whether there are none
                    "favoritesVersion": library.favorites.version + videos.favorites.version * bool(shown["wallVideos"]) if wanted else 0,
                    "noFavorites": bool(wanted) and not library.looking() and not library.playable_favorites(shielded, wanted)}

        @staticmethod
        def hint(name):
            return name and hmac.new(token.encode(), name.encode("utf-8", "surrogateescape"), "sha256").hexdigest()[:8]

        def wanted(self):
            """The types of favorites that all screens show only, or none for all photos. Those not in use don't count."""
            return tuple(x for x in library.types if x in settings["favoriteFilter"])

        def hidden_in(self, source, folders, client, page):
            """How many photos in these folders don't show, on the kind of page of the gallery that `among` names, or elsewhere."""
            if page == "folder":  # it shows everything
                return 0
            return source.hidden_in(folders, self.default_only(client), self.wanted(), page in ("marked", "all"))

        @staticmethod
        def search_in(page):
            """The text of a page with search results, or None for any other page."""
            return page[len(SEARCH):].strip()[:LONGEST_SEARCH] if page.startswith(SEARCH) else None

        def on_wall(self, client):
            """The photos and videos of the Picture Wall. The filter goes for both, unless it matches nothing at all."""
            shielded, wanted = self.default_only(client), self.wanted()
            photos = library.playing(shielded, wanted)
            if not settings["wallVideos"]:
                return photos, []
            if not wanted:
                return photos, videos.on_wall(shielded)
            clips = list(videos.playable_favorites(shielded, wanted))
            if library.playable_favorites(shielded, wanted):
                return photos, clips
            if clips:
                return [], clips
            return photos, videos.on_wall(shielded) if photos else []  # nothing yet, while favorites are looked for

        def show_wall(self, client, known):
            """The ids of all photos for the Picture Wall, and then of the videos, 16 bytes each. Before them are 4 bytes
            that tell whether they are the same, and the number of videos."""
            photos, clips = self.on_wall(client)
            data = struct.pack("<I", len(clips)) + bytes.fromhex("".join(photos + clips).replace("-", ""))
            version = struct.pack("<I", zlib.crc32(data))
            self.send(version + (b"" if known == version.hex() else data), "application/octet-stream")

        def show_tiles(self, body, client):
            photos, size, columns = (body.get(k) for k in ("photos", "size", "columns"))
            if not (isinstance(photos, list) and 0 < len(photos) <= tiles.MOST and all(isinstance(x, str) for x in photos)):
                raise ValueError("Expected photos")
            if size not in tiles.SIZES or type(columns) is not int or not 0 < columns <= 16:
                raise ValueError("Expected a size and columns")
            shielded = self.default_only(client)
            self.send(tiles.sheet([library.file(x, shielded) or videos.file(x, shielded) for x in photos], size, columns), "application/octet-stream")

        def default_only(self, client):
            return library.has_shield() and devices.settings(client).get("defaultOnly", False)

        def read_json(self, limit=10000):
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= limit:
                raise ValueError("Bad request size")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Expected an object")
            return body

        def from_screen(self, path, client):
            if not self.authorized():
                return self.send(b"Unauthorized", "text/plain", 401)
            # Other websites can't send this type, which matters when no access token is set
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Expected JSON")
            if path == "/api/Sources":
                return self.turn_source(self.read_json(), client)
            if path == "/api/Wall":
                return self.show_tiles(self.read_json(50_000), client)
            if path == "/api/Favorites":
                return self.mark(self.read_json(5_000_000), client)
            if path == "/api/Playing":
                body = self.read_json(1_000_000)
                photos, folders = body.get("photos"), body.get("folders")
                if not isinstance(photos, list) or not all(isinstance(x, str) for x in photos):
                    raise ValueError("Expected photos")
                if isinstance(folders, list) and all(isinstance(x, str) for x in folders):  # for the gallery
                    source = videos if body.get("kind") == "videos" else library
                    folders, photos = source.still_shown(folders, photos, self.default_only(client), self.wanted())
                    return self.json({"folders": folders, "photos": photos})
                return self.json({"photos": library.still_playing(photos, self.default_only(client), self.wanted())})
            changes = validate(self.read_json())
            blocked = [key for key in changes if key not in (*OWN_SETTINGS, *QUICK_SETTINGS)]
            if blocked:
                raise ValueError(f"Only the admin page can change {blocked[0]}")
            if not library.has_shield():
                changes.pop("defaultOnly", None)
            shared = {key: changes.pop(key) for key in QUICK_SETTINGS if key in changes}
            if shared:
                self.save_shared(shared)
            if changes or not shared:
                devices.update(client, changes)
            self.json(self.config_for(client))

        @staticmethod
        def save_shared(changes):
            """Saves settings for all screens, and applies them. They were checked before."""
            with save_lock:
                if any(k in changes for k in ("favoriteTypes", "favoriteOrder", "favoriteTop")):
                    arranged = {**settings, **changes}
                    arrange_types(arranged)
                    changes = {**changes, "favoriteTop": arranged["favoriteTop"]}
                zoomed = [k for k in ZOOMED if k in changes]
                if zoomed:
                    changes = {**changes, "zoomSet": {**settings["zoomSet"], **{k: settings["zoomSet"].get(k, 0) + 1 for k in zoomed}}}
                saved = json.loads(config_path.read_text()) if config_path.exists() else {}
                saved.update(changes)
                temp = config_path.with_suffix(".tmp")
                temp.write_text(json.dumps(saved, indent=2))
                temp.replace(config_path)
                resized = changes.get("maxImageSize", settings["maxImageSize"]) != settings["maxImageSize"]
                settings.update(changes)
                arrange_types(settings)
                use_types(settings, library, videos)
                library.order = videos.order = settings["folderOrder"]
                if "cacheLimit" in changes:
                    cache.set_limit(changes["cacheLimit"])
                library.rescan = videos.rescan = rescan_interval(settings)
                if any(k in changes for k in ("sourcesOff", "sourcesHidden", "defaultSource")):
                    library.choose(settings["sourcesOff"], settings["sourcesHidden"], settings["defaultSource"])
                if any(k in changes for k in ("videoSourcesOff", "videoSourcesHidden", "defaultVideoSource")):
                    videos.choose(settings["videoSourcesOff"], settings["videoSourcesHidden"], settings["defaultVideoSource"])
                slots.set_limit(settings["photosProcessed"])
                if resized:
                    cache.clear()  # copies of the old size would never be used again

        def change_category(self, body, clear):
            """Gives a type of favorites another look, or removes its marks."""
            kind = body.get("id")
            if kind not in settings["favoriteKept"]:
                raise ValueError("That category isn't there. Reload the page.")
            if clear:
                for source in (library, videos):
                    source.favorites.clear(kind)
                return
            look = check_look(body)
            with save_lock:
                if any(look_of(x, settings)["name"].casefold() == look["name"].casefold() for x in settings["favoriteKept"] if x != kind):
                    raise ValueError("Another category has this name")
                looks = {k: v for k, v in settings["favoriteLooks"].items() if k != kind}
                name, icon, colors = STANDARD_LOOKS[kind]
                if look != {"name": name, "icon": icon, "color": colors[0]}:
                    looks[kind] = look
                self.save_shared({"favoriteLooks": looks, "favoriteKept": settings["favoriteKept"]})

        def turn_source(self, body, client):
            """Turns a source on or off for all screens, among those that are on at the admin page."""
            name, on, is_video = body.get("name"), body.get("on"), body.get("kind") == "videos"
            if not isinstance(name, str) or not isinstance(on, bool):
                raise ValueError("Expected a source, and whether it is on")
            if self.default_only(client):  # it doesn't tell which others there are
                raise ValueError("Turn off the shield first")
            with save_lock:
                key, source = ("videoSourcesHidden", videos) if is_video else ("sourcesHidden", library)
                self.save_shared({key: source.hide(name, on)})
            self.json(self.config_for(client))

        def mark(self, body, client):
            chosen = [body.get(k) for k in ("folders", "photos")]
            if not all(isinstance(x, list) and all(isinstance(y, str) for y in x) for x in chosen) or not any(chosen):
                raise ValueError("Expected folders and photos")
            if body.get("mark") not in ("", *library.types):
                raise ValueError("That category isn't in use anymore. Reload the page.")
            (videos if body.get("kind") == "videos" else library).mark(*chosen, body["mark"], self.default_only(client))
            self.json({})

        def delete_photo(self, body):
            if not settings["destructive"]:
                raise ValueError("Destructive mode is off. Turn it on at the admin page.")
            key, version, client = (body.get(k) for k in ("id", "version", "client"))
            if not all(isinstance(x, str) and x for x in (key, version, client)):
                raise ValueError("Expected a photo, its version and a screen")
            shielded = self.default_only(client)
            path = Path(library.find(key, shielded)[1])
            item = library.delete(key, version, shielded)
            self.after_delete(path, version)
            self.json({"id": item["id"], "count": len(self.deleted(client))})

        def after_delete(self, path, version):
            print(f"Moved to the deleted media: {path}")
            cache.remove([copy_name(path, version, size) for size in {*GRID_SIZES, settings["maxImageSize"]}] + Previews.names(path, version))
            tiles.remove(path, version)

        def delete_many(self, path, body):
            """First what would be deleted, for the question, and with its id then the work itself."""
            if not settings["destructive"]:
                raise ValueError("Destructive mode is off. Turn it on at the admin page.")
            if not isinstance(body.get("client"), str):
                raise ValueError("Expected a screen")
            shielded = self.default_only(body["client"])
            source = videos if body.get("kind") == "videos" else library
            if path.endswith("/plan"):
                chosen = [body.get(k) for k in ("folders", "photos")]
                if not all(isinstance(x, list) and all(isinstance(y, str) for y in x) for x in chosen) or not any(chosen):
                    raise ValueError("Expected folders and photos")
                try:
                    plan = source.plan_delete(*chosen, shielded)
                    return self.json({**plan, "hidden": self.hidden_in(source, chosen[0], body["client"], body.get("page"))})
                except ValueError as error:
                    raise ValueError(source.words(str(error)))
            source.delete_many(body.get("plan"), shielded, self.after_delete)
            self.show_job(body["client"])

        def move(self, path, body):
            """Moves files and folders inside of their source, or renames a folder. First comes a question about what would be moved."""
            if not settings["destructive"]:
                raise ValueError("Destructive mode is off. Turn it on at the admin page.")
            if not isinstance(body.get("client"), str):
                raise ValueError("Expected a screen")
            shielded, source = self.default_only(body["client"]), videos if body.get("kind") == "videos" else library

            def text(name):
                if not isinstance(body.get(name, ""), str):
                    raise ValueError("Expected a text")
                return body.get(name, "")
            try:
                if path.endswith("/undo"):
                    moves.undo(text("id"), shielded, self.keep_copies)
                elif path.endswith("/start"):
                    moves.start(text("plan"), shielded, self.keep_copies)
                else:
                    chosen = [body.get(k) for k in ("folders", "photos")]
                    if not all(isinstance(x, list) and all(isinstance(y, str) for y in x) for x in chosen) or not any(chosen):
                        raise ValueError("Expected folders and photos")
                    if path.endswith("/folders"):
                        return self.json(moves.folders(source, *chosen, text("inside") if "inside" in body else None, text("search"), shielded))
                    if path.endswith("/plan"):
                        plan = moves.plan(source, *chosen, text("to"), text("new"), shielded)
                        return self.json({**plan, "hidden": self.hidden_in(source, chosen[0], body["client"], body.get("page"))})
                    moves.rename(source, *chosen, text("name"), shielded, self.keep_copies)
            except ValueError as error:
                raise ValueError(source.words(str(error)))
            self.show_job(body["client"])

        def keep_copies(self, moved):
            """The resized copies of photos that were moved, [(old path, new path)], stay in use"""
            known = []
            for old, new in moved:
                version = version_of(new)
                if version:
                    known.append((old, new, version))
                    names = [[copy_name(path, version, size) for size in {*GRID_SIZES, settings["maxImageSize"]}] + Previews.names(path, version)
                             for path in (old, new)]
                    for pair in zip(*names):
                        cache.rename(*pair)
            tiles.relocate(known)

        def change_duplicates(self, path, body):
            if not isinstance(body.get("client"), str):
                raise ValueError("Expected a screen")
            shielded = self.default_only(body["client"])
            if path.endswith("/search"):
                duplicates.search(library)
                return self.show_job(body["client"], "duplicates")
            if path.endswith("/keep"):
                chosen = body.get("groups")
                if chosen is not None and not (isinstance(chosen, list) and all(isinstance(x, str) for x in chosen)):
                    raise ValueError("Expected groups")
                duplicates.keep_all(library, chosen, shielded)
                return self.json({})
            if not settings["destructive"]:
                raise ValueError("Destructive mode is off. Turn it on at the admin page.")
            chosen = body.get("delete")
            if not isinstance(chosen, dict) or not all(isinstance(x, list) and all(isinstance(y, str) for y in x) for x in chosen.values()):
                raise ValueError("Expected the photos to delete")
            duplicates.delete(library, chosen, shielded, self.after_delete)
            self.show_job(body["client"])

        def show_duplicates(self, key, client):
            """All groups, or with an id a small copy of that photo"""
            shielded = self.default_only(client)
            if not key:
                return self.json({**duplicates.listing(library, shielded), "destructive": settings["destructive"]})
            path = library.file(key, shielded)
            if not path:
                return self.send(b"Not found", "text/plain", 404)
            with slots:
                data, mime = render(path, min(GRID_SIZES[0], settings["maxImageSize"]), cache)
            self.send(data, mime)

        def index(self, body):
            chosen = [body.get(k) for k in ("folders", "photos")]
            if not all(isinstance(x, list) and all(isinstance(y, str) for y in x) for x in chosen) or not any(chosen):
                raise ValueError("Expected folders and photos")
            if not isinstance(body.get("client"), str):
                raise ValueError("Expected a screen")
            # At most half, so that the screens don't have to wait
            library.index(*chosen, self.default_only(body["client"]), max(1, settings["photosProcessed"] // 2), copier(body.get("large") is True))
            self.show_job(body["client"], "index")

        def show_job(self, client, slot="files"):
            job = library.jobs.get(slot, {})
            # Only at the end, because there can be many
            self.json({**{k: v for k, v in job.items() if k not in ("photos", "arrived", "stop")},
                       "photos": [] if job.get("running") else job.get("photos", []),
                       "arrived": [] if job.get("running") else job.get("arrived", []), "count": len(self.deleted(client))})

        def deleted(self, client):
            return trash.listing(self.only(client))

        def only(self, client):
            """The names of the default sources, if a screen shows only those"""
            return (settings["defaultSource"], settings["defaultVideoSource"]) if self.default_only(client) else None

        def undelete_photo(self, body):
            if not settings["destructive"]:
                raise ValueError("Destructive mode is off. Turn it on at the admin page.")
            name, client = body.get("id"), body.get("client")
            if not all(isinstance(x, str) for x in (name, client)):  # the admin page has no screen
                raise ValueError("Expected a photo and a screen")
            item = trash.find(name, self.only(client))
            item = (videos if item.get("video") else library).undelete(item)
            if "kind" in item:  # many files, which are put back in the background
                return self.show_job(client)
            print(f"Put back: {item['source']}/{item['inside']}/{item['name']}")
            file = Path(trash.place(item), item["copy"])
            cache.remove([copy_name(file, item["version"], size) for size in GRID_SIZES])
            tiles.remove(file, item["version"])
            self.json({"photo": item["photo"], "count": len(self.deleted(client))})

        def show_deleted(self, name, client):
            """The list of deleted media, or with a name the preview of one."""
            if not settings["destructive"]:
                return self.send(b"Destructive mode is off", "text/plain", 403)
            items = self.deleted(client)
            if not name:
                return self.json([{"id": x["id"], "photo": x["photo"], "name": readable(x["name"]), "files": x.get("count", 1),
                                   "folder": f"{'Videos/' if x.get('video') else ''}{x['source']}/{x['inside']}".strip("/").encode("utf-8", "replace").decode()} for x in items])
            item = next((x for x in items if x["id"] == name), None)
            path = item and trash.file(item)
            if not path:
                return self.send(b"Not found", "text/plain", 404)
            with slots:
                data, mime = (previews.get(Path(path), False), "image/jpeg") if item.get("video") else render(
                    Path(path), min(GRID_SIZES[0], settings["maxImageSize"]), cache)
            if not data:
                return self.send(b"This video can't be read", "text/plain", 415)
            self.send(data, mime)

        def link(self, key):
            """An address of a video that needs no token, because a browser can't send that when it plays one."""
            until = str(int(time.time()) + LINK_LASTS)
            return f"/api/Video/{key}/File?until={until}&key={self.sign(key, until)}"

        @staticmethod
        def sign(key, until):
            return hmac.new(link_key, f"{key}|{until}".encode(), "sha256").hexdigest()

        def send_video(self, key, query):
            until, sent = (query.get(k, [""])[0] for k in ("until", "key"))
            if not hmac.compare_digest(sent.encode(), self.sign(key, until).encode()) or int(until) < time.time():
                return self.send(b"This link has ended", "text/plain", 403)
            path = videos.file(key)
            try:
                file = open(path, "rb") if path else None
            except OSError as error:
                print(f"Can't read {path}: {error.strerror}")
                file = None
            if not file:
                return self.send(b"Not found", "text/plain", 404)
            with file:
                info = os.fstat(file.fileno())
                tag = f'"{info.st_mtime_ns}-{info.st_size}"'
                self.protocol_version = "HTTP/1.1"  # parts of a file aren't in the older one
                try:
                    part = byte_range(self.headers.get("Range"), info.st_size)
                except ValueError:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{info.st_size}")
                    self.send_header("Content-Length", "0")
                    self.send_header("Connection", "close")
                    return self.end_headers()
                if self.headers.get("If-Range", tag) != tag:
                    part = None
                start, count = part or (0, info.st_size)
                self.send_response(206 if part else 200)
                # Browsers play most .mov files, but not under their own type
                self.send_header("Content-Type", "video/webm" if path.suffix.lower() == ".webm" else "video/mp4")
                self.send_header("Content-Length", str(count))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cache-Control", "private")
                self.send_header("ETag", tag)
                self.send_header("Connection", "close")
                if part:
                    self.send_header("Content-Range", f"bytes {start}-{start + count - 1}/{info.st_size}")
                self.end_headers()
                try:
                    if count:
                        self.connection.sendfile(file, start, count)
                except OSError:
                    pass  # the browser has enough, or the disk is gone. It is too late for another answer.

        def show_video(self, key, what, query, client):
            path = videos.file(key, self.default_only(client))
            if not path or what not in ("Preview", "Info"):
                return self.send(b"Not found", "text/plain", 404)
            try:
                data = previews.get(path, what == "Info" or query.get("size", [""])[0] == str(Previews.LARGE))
            except FileNotFoundError:
                return self.send(b"Not found", "text/plain", 404)
            about = Previews.about(data) if data else {}
            if what == "Info":
                return self.json({**about, "url": self.link(key)})
            if not data:
                return self.send(b"This video can't be read", "text/plain", 415)
            self.send(data, "image/jpeg", about=json.dumps(about))

        def do_POST(self):
            url = urlsplit(self.path)
            path = url.path
            try:
                if path in ("/api/Device", "/api/Favorites", "/api/Playing", "/api/Wall", "/api/Sources"):
                    return self.from_screen(path, parse_qs(url.query).get("clientIdentifier", [""])[0])
                if path == "/api/admin/login":
                    if self.is_admin(signing_in=True):
                        # The page keeps the longer one only if asked to stay signed in
                        remember = parse_qs(url.query).get("remember") == ["1"]
                        self.json({"session": sessions.create(365 if remember else 1)})
                    return
                if not self.is_admin():
                    return
                if path in ("/api/admin/logout", "/api/admin/logout-all"):
                    sessions.revoke(self.bearer(), path.endswith("-all"))
                    return self.json({})
                if path == "/api/admin/settings":
                    changes = validate(self.read_json())
                    if "defaultOnly" in changes:
                        raise ValueError("The shield is set on each screen")
                    if changes.get("destructive") and not settings["destructive"] and trash.problem():
                        raise ValueError(trash.problem())
                    if "sourcesOff" in changes and library.sources and set(library.sources) <= set(changes["sourcesOff"]):
                        raise ValueError("At least one photo source must stay on")
                    self.save_shared(changes)
                elif path == "/api/admin/delete":
                    return self.delete_photo(self.read_json())
                elif path in ("/api/admin/delete-many", "/api/admin/delete-many/plan"):
                    return self.delete_many(path, self.read_json(5_000_000))
                elif path == "/api/admin/job/stop":
                    name = self.read_json().get("id")
                    for job in list(library.jobs.values()):
                        if job["id"] == name:
                            job["stop"] = True
                    return self.json({})
                elif path == "/api/admin/index":
                    return self.index(self.read_json(5_000_000))
                elif path == "/api/admin/prefill":
                    large = self.read_json().get("large")
                    if not isinstance(large, bool):
                        raise ValueError("Expected which copies to make")
                    prefill(large)
                    return self.show_job("", "index")
                elif path in ("/api/admin/duplicates/search", "/api/admin/duplicates/keep", "/api/admin/duplicates/delete"):
                    return self.change_duplicates(path, self.read_json(5_000_000))
                elif path in MOVE_PATHS:
                    return self.move(path, self.read_json(5_000_000))
                elif path == "/api/admin/undelete":
                    return self.undelete_photo(self.read_json())
                elif path == "/api/admin/clear-deleted":
                    if not settings["destructive"]:
                        raise ValueError("Destructive mode is off. Turn it on at the admin page.")
                    if not library.job.get("running"):
                        videos.tidy_after_restart()  # their emptied folders don't have to wait either
                    library.clear_deleted()
                    return self.json({"count": len(trash.listing())})
                elif path in ("/api/admin/category", "/api/admin/category/clear"):
                    self.change_category(self.read_json(), path.endswith("/clear"))
                elif path == "/api/admin/rescan":
                    library.scan()
                    videos.scan()
                elif path == "/api/admin/clear-cache":
                    cache.clear()
                    tiles.clear()
                else:
                    return self.send(b"Not found", "text/plain", 404)
                self.status()
            except ValueError as error:
                self.send(str(error).encode("utf-8", "replace"), "text/plain", 400)
            except Exception as error:
                print(f"Error on {path}: {error}")
                self.send(b"Could not complete the request; see the server log", "text/plain", 500)

        def do_GET(self):
            url = urlsplit(self.path)
            parts = unquote(url.path).strip("/").split("/")
            query = parse_qs(url.query)
            client = query.get("clientIdentifier", [""])[0]
            shown = videos if query.get("kind") == ["videos"] else library
            try:
                if parts == ["api", "Config"]:
                    if not videos.ids:  # with some, not each minute, so that their disk can sleep
                        videos.refresh()
                    if client and self.authorized():
                        devices.touch(client)
                    return self.json(self.config_for(client))  # display settings only, so left public
                if parts == ["admin"]:
                    return self.send((HERE / "admin.html").read_bytes(), "text/html; charset=utf-8")
                if parts == ["api", "admin", "settings"]:
                    return self.status() if self.is_admin() else None
                if parts == ["api", "admin", "destructive"]:
                    if self.is_admin():
                        self.json({"on": settings["destructive"], "problem": trash.problem()})
                    return
                if parts == ["api", "admin", "icons"]:
                    if self.is_admin():
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Encoding", "gzip")
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        self.wfile.write(Icons.PATH.read_bytes())
                    return
                if parts == ["api", "admin", "job"]:
                    if self.is_admin():
                        self.show_job(client, next((x for x in ("index", "duplicates") if x in query.get("kind", [])), "files"))
                    return
                if parts[:3] == ["api", "admin", "deleted"] and len(parts) in (3, 4):
                    if self.is_admin():
                        self.show_deleted(parts[3] if len(parts) == 4 else "", client)
                    return
                if parts[:3] == ["api", "admin", "duplicates"] and len(parts) in (3, 4):
                    if self.is_admin():
                        self.show_duplicates(parts[3] if len(parts) == 4 else "", client)
                    return
                is_video = len(parts) == 4 and parts[:2] == ["api", "Video"]
                if is_video and parts[3] == "File":
                    return self.send_video(parts[2], query)
                if parts[0] == "api" and not self.authorized():
                    return self.send(b"Unauthorized", "text/plain", 401)
                if parts == ["api", "Cache"]:
                    return self.json({"resizing": cache.resizing})
                if parts == ["api", "Wall"]:
                    return self.show_wall(client, query.get("known", [""])[0])
                if parts == ["api", "Sources"]:
                    shielded = self.default_only(client)
                    if "file" in query:  # one that is open, after other sources were chosen
                        return self.json({"shown": shown.shows(query["file"][0], shielded)})
                    return self.json({"photos": [], "videos": []} if shielded else
                                     {"photos": library.choices(), "videos": videos.choices()})
                if parts == ["api", "Types"]:
                    return self.json({"types": shown.types_there(self.default_only(client))})
                if parts == ["api", "Problem"]:
                    return self.json({"problem": shown.problem(self.default_only(client), self.wanted()), "looking": shown.looking()})
                if is_video:
                    return self.show_video(parts[2], parts[3], query, client)
                if parts == ["api", "Gallery"]:
                    folder, shielded = query.get("folder", [""])[0], self.default_only(client)
                    if shown is videos:
                        videos.refresh()
                    try:
                        wanted, text = self.wanted(), self.search_in(folder)
                        if text is not None:
                            limit = query.get("limit", [""])[0]  # the list in the filter menu only shows a few
                            limit = min(int(limit), FOUND_SHOWN) if limit.isdecimal() else None
                            return self.json(shown.browse_found(folder, text, shielded, wanted, limit))
                        flat = not folder and self.config_for(client)["favoritesFlat"] and shown.browse_marked(shielded, wanted)
                        return self.json(flat or shown.browse(folder, shielded, wanted, query.get("whole", [""])[0]))
                    except ValueError as error:
                        return self.send(str(error).encode(), "text/plain", 404)
                if parts == ["api", "Asset"]:
                    if client:
                        devices.touch(client)
                    assets = (describe(k, p) for k, p in library.batch(client, self.default_only(client), self.wanted()))
                    return self.json([a for a in assets if a])
                if len(parts) == 4 and parts[:2] == ["api", "Asset"]:
                    if parts[3] in ("Beside", "List"):
                        try:
                            query = parse_qs(url.query)
                            among = query.get("among", [""])[0]
                            shielded, wanted = self.default_only(client), self.wanted()
                            which = (shielded, () if among == "folder" else wanted, self.search_in(among), among == "all", among == "marked")
                            if parts[3] == "List":
                                start, size = (int(x) if x.isdecimal() else None for x in (query.get(k, [""])[0] for k in ("from", "count")))
                                return self.json(shown.part(parts[2], start, min(size or LONGEST_PART, LONGEST_PART), *which))
                            beside = shown.beside(parts[2], *which)
                            beside["folderHidden"] = self.hidden_in(shown, [beside["folderId"]], client, query.get("page", [""])[0]) if among == "folder" else 0
                        except ValueError as error:
                            return self.send(str(error).encode(), "text/plain", 404)
                        return self.json({**beside, "destructive": settings["destructive"]})
                    path = library.file(parts[2], self.default_only(client))
                    if path and parts[3] == "Asset":
                        size = max_size = settings["maxImageSize"]
                        wanted = parse_qs(url.query).get("size", [""])[0]
                        if wanted.isdigit():
                            # Few sizes, so that a copy can be used again in another grid
                            size = min(max_size, next((x for x in GRID_SIZES if int(wanted) <= x), max_size))
                        with slots:
                            data, mime = render(path, size, cache)
                        return self.send(data, mime)
                    if path and parts[3] == "Original":  # to zoom into; browsers turn it upright themselves
                        return self.send(path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream")
                    if path and parts[3] == "AlbumInfo":
                        return self.json([{"id": parts[2], "albumName": path.parent.name}])
                    if path and parts[3] == "AssetFaces":
                        return self.json([])
                    return self.send(b"Not found", "text/plain", 404)
                if parts == ["static", "custom.css"]:
                    return self.send(b"", "text/css")
                file = (WEB / unquote(url.path).lstrip("/")).resolve()
                if not (file.is_relative_to(WEB) and file.is_file()):
                    file = WEB / "index.html"
                self.send(file.read_bytes(), mimetypes.guess_type(file.name)[0] or "application/octet-stream")
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as error:
                print(f"Error on {url.path}: {error}")
                self.send(b"Error", "text/plain", 500)

        def log_message(self, *args):
            pass

    Handler.prefill = staticmethod(prefill)  # for the schedule
    return Handler


def main():
    ap = argparse.ArgumentParser(description="Photo frame slideshow from a folder tree")
    ap.add_argument("photos", type=Path, nargs="*",
                    help="folders to read, including subfolders; each is a source on the admin page")
    ap.add_argument("--sources", type=Path, help="folder in which every folder is a source")
    ap.add_argument("--videos", type=Path, help="folder in which every folder is a source of videos")
    ap.add_argument("--deleted", type=Path, help="folder where earlier versions put deleted photos, to put them back from there")
    ap.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to allow other devices")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--config", type=Path, default=HERE / "config.json")
    ap.add_argument("--max-size", type=int, default=os.environ.get("MAX_SIZE") or None,
                    help="longest image edge in pixels, until it is saved in the config (the admin page changes it)")
    ap.add_argument("--rescan", type=int, default=os.environ.get("RESCAN") or None,
                    help="seconds between folder rescans, until it is saved in the config like --max-size")
    ap.add_argument("--cache", type=Path, default=HERE / ".cache")
    args = ap.parse_args()
    sys.stdout.reconfigure(errors="backslashreplace")  # file names can have bytes that aren't valid text
    log("Alpvio is starting")
    if not (args.photos or args.sources):
        ap.error("no photo folder given")
    folders = {}
    for folder in args.photos:
        if not folder.is_dir():
            ap.error(f"not a folder: {folder}")
        folder = folder.resolve()
        if folder.name in folders:
            ap.error(f"two folders are named {folder.name}")
        folders[folder.name] = folder
    user = json.loads(args.config.read_text()) if args.config.exists() else {}
    if "transitionDuration" in user:  # older versions allowed up to 10
        user["transitionDuration"] = min(5, user["transitionDuration"])
    if type(user.get("gridSpeed")) in (int, float):  # up to 600 in one beta
        user["gridSpeed"] = min(NUMBERS["gridSpeed"][1], user["gridSpeed"])
    for key in RETIRED:
        user.pop(key, None)
    convert_favorites(user)
    for key in ("favoriteTypes", "favoriteOrder", "favoriteTop", "favoriteFilter"):
        try:
            user.update(validate({key: user[key]}) if key in user else {})
        except (ValueError, TypeError):
            print(f"Ignoring {key} in the config")
            del user[key]
    # These were Docker settings before. They are saved once, and the admin page decides from then on.
    moved = {"maxImageSize": args.max_size, "rescanSeconds": args.rescan}
    moved = {k: v for k, v in moved.items() if v is not None and k not in user}
    for key, value in moved.items():
        low, high = NUMBERS[key]
        user[key] = min(high, max(low, value))
    devices = Devices(args.config.with_name("devices.json"))
    # A screen may have changed only one of them
    motion = {k: user.get(k, user.get("kenBurns", v)) for k, v in OLD_MOTION.items()}
    if convert_motion(user):
        moved["kenBurns"] = user["kenBurns"]
    converted = [x["settings"] for x in devices.items.values() if convert_motion(x["settings"], motion)]
    for own in converted:
        if own["kenBurns"] == user.get("kenBurns", DEFAULTS["kenBurns"]):
            del own["kenBurns"]  # only what differs is stored
    if converted:
        devices.save()
    for item in devices.items.values():
        convert_grid(item["settings"], user)
    convert_grid(user, {})
    # Only once each: afterwards the new setting counts, and the older ones may be out of date
    for new, convert in (("photoTime", convert_timing), ("gridSpeed", convert_speed), ("accent", convert_accent)):
        if user and new not in user:
            shared = convert(user)
            for item in devices.items.values():
                own = convert({**user, **item["settings"]})
                item["settings"].update({k: v for k, v in own.items() if v != shared[k] and k not in item["settings"]})
            devices.save()
            user.update(shared)
            moved[new] = user[new]
    favorites, favorite_videos = (Favorites(args.config.with_name(x)) for x in ("favorites.json", "favorite-videos.json"))
    kept = user.get("favoriteKept")
    if not isinstance(kept, list) or len(set(map(str, kept))) != MOST_TYPES or not all(x in FAVORITE_TYPES for x in kept):
        kept = keep_types(user.get("favoriteTypes", DEFAULTS["favoriteTypes"]), favorites.counts() + favorite_videos.counts())
        if user:  # a new one has nothing to remember yet
            moved["favoriteKept"] = kept
    user["favoriteKept"] = kept
    if moved:
        temp = args.config.with_suffix(".tmp")
        temp.write_text(json.dumps(user, indent=2))
        temp.replace(args.config)
    user.update({k: v for k, v in AUTOMATIC.items() if k in user and user[k] is None})
    for key in ("sourcesOff", "videoSourcesOff", "sourcesHidden", "videoSourcesHidden"):
        if not is_name_list(user.get(key, [])):
            print(f"Ignoring {key} in the config, which must be a list of names")
            del user[key]
    for key in ("defaultSource", "defaultVideoSource"):
        if not isinstance(user.get(key, ""), str):
            print(f"Ignoring {key} in the config, which must be a name")
            del user[key]
    counts = user.get("zoomSet", {})
    if not isinstance(counts, dict) or not all(type(x) is int for x in counts.values()):
        del user["zoomSet"]
    looks, user["favoriteLooks"] = user.get("favoriteLooks"), {}
    for kind, look in looks.items() if isinstance(looks, dict) else ():
        try:
            if kind in kept:
                user["favoriteLooks"][kind] = check_look(look)
        except ValueError as error:
            print(f"Ignoring the look of {kind} in the config: {error}")
    settings = {**DEFAULTS, **user, **FIXED}
    arrange_types(settings)
    cache = Cache(args.cache, settings["cacheLimit"])
    trash = Trash(args.deleted, args.config.with_name("deleted.json"))
    library = Library(folders, args.sources, rescan_interval(settings), settings["sourcesOff"],
                      settings["sourcesHidden"], settings["defaultSource"], trash,
                      favorites)
    videos = Videos(args.videos, rescan_interval(settings), settings["videoSourcesOff"],
                    settings["videoSourcesHidden"], settings["defaultVideoSource"], library,
                    favorite_videos)
    use_types(settings, library, videos)
    library.dates = videos.dates = Dates(args.cache)
    library.order = videos.order = settings["folderOrder"]
    token = os.environ.get("AUTH_TOKEN", "").strip()
    if token:
        print("Token required: add ?authsecret=YOUR_TOKEN to the address")
    else:
        print("WARNING: AUTH_TOKEN is not set, so anyone who can reach this server can view the photos")
    admin_password = os.environ.get("ADMIN_PASSWORD", "")
    print("Admin page: /admin" if admin_password else "Admin page is off: set ADMIN_PASSWORD to enable it")
    duplicates = Duplicates(args.cache, args.config.with_name("not-duplicates.json"))
    handler = make_handler(library, settings, cache, token,
                           admin_password, args.config, devices,
                           Sessions(args.config.with_name("sessions.json"), admin_password), trash, videos,
                           duplicates, Moves([library, videos], duplicates))
    ThreadingHTTPServer.request_queue_size = 128
    server = ThreadingHTTPServer((args.host, args.port), handler)
    # In a container only its own port is known. The one on the host can be different.
    where = f"container port {args.port}" if args.host == "0.0.0.0" else f"http://{args.host}:{args.port}"
    log(f"Web server is active on {where}. Still looking for files.")
    library.scan_soon()  # after the pages can be opened, because many photos take a while
    videos.scan_soon()
    threading.Thread(target=log_start, args=([library, videos], server, where), daemon=True).start()
    threading.Thread(target=run_schedules, args=(settings, [library, videos], handler.prefill), daemon=True).start()
    def clean_up():
        with library.deleting:
            trash.clean_up()
    threading.Thread(target=clean_up, daemon=True).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
