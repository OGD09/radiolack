"""Native desktop window that shows the Radiolack interface.

On Linux the window is GTK 3 with the system's WebKitGTK, through PyGObject
(docs/design/scoping.md, spike 1). It loads the interface from the local
server, stays on that server, writes no browser data to disk, and returns
when it is closed or when the process receives SIGINT or SIGTERM. It saves
what the interface downloads, such as a recording, in the user's Downloads
folder without asking, under a name not taken there, then tells the page
where it went with a ``radiolack-download`` event. When WebKit's web
process, which draws the page, ends on its own, after a crash in WebKitGTK
for instance, it loads the page again, at most once a minute: a page that
ends again sooner gives way to a message with a button that reloads it.
WebKit paints the page on the CPU, unless WEBKIT_SKIA_ENABLE_CPU_RENDERING
is set already: see CPU_PAINTING. Radiolack's pages on GitHub
(PROJECT_URL), such as the page for a new issue with a problem report
(report.py), open in the user's web browser; no other page does.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import PROJECT_URL, report, transmit
from .store import shown_path

log = logging.getLogger(__name__)

TITLE = "Radiolack"
# The program's name for the desktop: the window's class and application id,
# which match its menu entry (radiolack.desktop) and name its icon.
PROGRAM = "radiolack"
DEFAULT_SIZE = (1280, 800)
# Shown until the page paints; matches --bg in the interface.
BACKGROUND = "#0a0c0f"
_WEBKIT_API_VERSIONS = ("4.1", "4.0")
DOWNLOAD_EVENT = "radiolack-download"   # tells the page where a download went
_MAX_COPIES = 999                       # "name (2).wav" to "name (999).wav"
# After the web process ends, the page loads again unless it ended less than
# this long before already: the engine serves the page as it was meanwhile.
RELOAD_SPACING_S = 60
# WebKitGTK paints with Skia, on the GPU by default since 2.46. That painting
# crashed WebKitGTK 2.50's web process, in Skia's GPU resource cache on its
# compositing thread. On the CPU, Skia leaves its GPU code out, and costs no
# more here: the spectrum and the waterfall draw with WebGL2 either way. A
# value the user set, such as 0 for the GPU, stays.
CPU_PAINTING = ("WEBKIT_SKIA_ENABLE_CPU_RENDERING", "1")


class WindowUnavailable(Exception):
    """The native window cannot open here; the message says why."""


def unavailable_reason() -> str | None:
    """Return why the native window cannot open, or None if it can."""
    try:
        _load_toolkit()
    except WindowUnavailable as reason:
        return str(reason)
    return None


def show(url: str) -> None:
    """Show the interface at ``url`` until the window is closed.

    Raises WindowUnavailable when the window cannot open.
    """
    Gdk, GLib, Gtk, WebKit2 = _load_toolkit()
    os.environ.setdefault(*CPU_PAINTING)    # before the web process starts, which reads it

    # A desktop program plays sound without a click first. WebKitGTK allows
    # that only through a policy given when the view is created. The context
    # is ephemeral: WebKit keeps its cache and storage in memory instead of
    # folders named after the program, as the engine saves what the
    # interface needs.
    context = WebKit2.WebContext.new_ephemeral()
    view = WebKit2.WebView(
        web_context=context,
        website_policies=WebKit2.WebsitePolicies(autoplay=WebKit2.AutoplayPolicy.ALLOW))
    context.connect("download-started", _save_download, view, GLib)
    background = Gdk.RGBA()
    background.parse(BACKGROUND)
    view.set_background_color(background)
    view.connect("decide-policy", _stay_on_origin, _origin(url), WebKit2)
    view.connect("permission-request", _permission, _origin(url), WebKit2)

    # The interface, or the message that it stopped: the first page shown
    # is the first one visible when added.
    pages = Gtk.Stack()
    view.show()
    pages.add_named(view, "interface")

    def reload_page() -> None:
        pages.set_visible_child(view)
        view.load_uri(url)

    stopped = _stopped_page(Gtk, reload_page)
    stopped.show_all()
    pages.add_named(stopped, "stopped")
    view.connect("web-process-terminated", _web_process_terminated,
                 _WebProcessEnds(RELOAD_SPACING_S), url, lambda: pages.set_visible_child(stopped))

    Gtk.Window.set_default_icon_name(PROGRAM)   # once installed with its icon; otherwise none
    window = Gtk.Window(title=TITLE)
    window.set_default_size(*DEFAULT_SIZE)
    window.add(pages)
    window.connect("destroy", Gtk.main_quit)

    def request_close(_signum, _frame):
        GLib.idle_add(window.close)

    report.set_window(f"GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}, "
                      f"WebKitGTK {WebKit2.get_major_version()}.{WebKit2.get_minor_version()}."
                      f"{WebKit2.get_micro_version()}")
    stop_signals = (signal.SIGINT, signal.SIGTERM)
    previous = {signum: signal.signal(signum, request_close) for signum in stop_signals}
    try:
        view.load_uri(url)
        window.show_all()
        Gtk.main()
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def _load_toolkit():
    """Import GTK 3 and WebKitGTK and check for a display."""
    try:
        import gi
    except ImportError:
        raise WindowUnavailable("PyGObject is not installed") from None
    try:
        # Gdk too: unversioned, it would load GDK 4, which GTK 3 cannot use.
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
    except ValueError:
        raise WindowUnavailable("GTK 3 is not installed") from None
    for version in _WEBKIT_API_VERSIONS:
        try:
            gi.require_version("WebKit2", version)
            break
        except ValueError:
            continue
    else:
        raise WindowUnavailable("WebKitGTK is not installed")
    try:
        from gi.repository import GLib
        GLib.set_prgname(PROGRAM)   # before GTK starts, which otherwise names it after the script
        from gi.repository import Gdk, Gtk, WebKit2
    except ImportError as error:
        raise WindowUnavailable(f"GTK or WebKitGTK failed to load: {error}") from None
    if not hasattr(WebKit2, "WebsitePolicies"):
        raise WindowUnavailable("WebKitGTK 2.30 or later is required")
    if Gdk.Display.get_default() is None:
        raise WindowUnavailable("no graphical display")
    return Gdk, GLib, Gtk, WebKit2


def _origin(uri: str) -> tuple[str, str, int | None]:
    """Return the scheme, host and port that identify the origin of ``uri``."""
    parts = urlsplit(uri)
    try:
        port = parts.port
    except ValueError:  # Malformed port: matches no origin.
        port = -1
    return parts.scheme.lower(), (parts.hostname or "").lower(), port


def _stay_on_origin(_view, decision, decision_type, origin, WebKit2) -> bool:
    """Refuse new windows and navigation away from the interface: Radiolack's
    pages on GitHub open in the user's web browser instead.

    Without an address bar there is no way back, for example after a file is
    dropped on the window.
    """
    if decision_type == WebKit2.PolicyDecisionType.RESPONSE:
        return False
    uri = decision.get_navigation_action().get_request().get_uri()
    if decision_type == WebKit2.PolicyDecisionType.NAVIGATION_ACTION and _origin(uri) == origin:
        return False
    if _is_project_page(uri):
        _open_outside(uri)
    decision.ignore()
    return True


def _permission(view, request, origin, WebKit2) -> bool:
    """A page asks for a permission, such as the microphone's for the
    voice (docs/design/outputs-and-transmit.md, Part 3, The voice's path,
    step 2): every one refused while Radiolack does not transmit; once
    enabled, the microphone alone, audio without video, to Radiolack's own
    page alone."""
    if not transmit.ENABLED:
        request.deny()
        return True
    # Past the gate, reached only once the owner enables transmission.
    if (isinstance(request, WebKit2.UserMediaPermissionRequest)
            and WebKit2.user_media_permission_is_for_audio_device(request)
            and not WebKit2.user_media_permission_is_for_video_device(request)
            and _origin(view.get_uri() or "") == origin):
        request.allow()
    else:
        request.deny()
    return True


def _is_project_page(uri: str) -> bool:
    """Whether ``uri`` is one of Radiolack's pages on GitHub, under
    PROJECT_URL: its page, its licence or the page for a new issue, with or
    without a description. GitHub's own address over HTTPS only, and no dot
    segment, which a web browser would resolve to a page elsewhere."""
    # Web browsers drop tabs and line breaks from an address, which could join dots.
    if any(character.isspace() or not character.isprintable() for character in uri):
        return False
    parts, project = urlsplit(uri), urlsplit(PROJECT_URL)
    if (parts.scheme, parts.netloc) != (project.scheme, project.netloc):
        return False
    if parts.path != project.path and not parts.path.startswith(f"{project.path}/"):
        return False
    segments = unquote(parts.path).replace("\\", "/").split("/")
    return not any(segment in (".", "..") for segment in segments)


def _open_outside(uri: str) -> None:
    """Open ``uri`` in the user's web browser, or say on the error output
    why it did not open."""
    from gi.repository import Gio, GLib     # loaded with GTK
    try:
        Gio.AppInfo.launch_default_for_uri(uri, None)
    except GLib.Error as error:
        log.warning("no web browser opened %s: %s", urlsplit(uri)._replace(query="").geturl(), error.message)


class _WebProcessEnds:
    """The ends of the interface's web process: the page loads again after
    one, unless the previous one came less than ``spacing_s`` before."""

    def __init__(self, spacing_s: float, clock=time.monotonic) -> None:
        self._spacing_s = spacing_s
        self._clock = clock
        self._last: float | None = None

    def reload(self) -> bool:
        """Note an end now and return whether the page loads again."""
        now = self._clock()
        again_soon = self._last is not None and now - self._last < self._spacing_s
        self._last = now
        return not again_soon


def _web_process_terminated(view, reason, ends: _WebProcessEnds, url: str, show_stopped) -> None:
    """Load the page again after WebKit's web process ended, unless it ended
    a moment ago already: the window then says that the interface stopped.

    Without this, the window would keep showing the page's last image.
    """
    why = getattr(reason, "value_nick", reason)
    if ends.reload():
        log.warning("the interface's web process ended (%s): loading the page again", why)
        view.load_uri(url)
    else:
        log.warning("the interface's web process ended again (%s) within %d s: "
                    "the window says that the interface stopped", why, RELOAD_SPACING_S)
        show_stopped()


def _stopped_page(Gtk, reload_page):
    """The message shown in place of the interface once its web process
    ended twice within RELOAD_SPACING_S, with a button that reloads it."""
    label = Gtk.Label(label="The interface stopped: WebKit, which draws it, ended twice within a minute.")
    label.set_line_wrap(True)
    label.set_justify(Gtk.Justification.CENTER)
    button = Gtk.Button(label="Reload")
    button.set_halign(Gtk.Align.CENTER)
    button.connect("clicked", lambda _button: reload_page())
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    box.set_halign(Gtk.Align.CENTER)
    box.set_valign(Gtk.Align.CENTER)
    box.pack_start(label, False, False, 0)
    box.pack_start(button, False, False, 0)
    return box


def _save_download(_context, download, view, GLib) -> None:
    """Save a download of the interface in the user's Downloads folder."""
    _Download(download, view, GLib)


class _Download:
    """A download of the interface, saved without asking in the user's
    Downloads folder, or the home folder without one, under the name the
    server suggests, made unique there as browsers do: the page then learns
    where it went, or why it failed."""

    def __init__(self, download, view, GLib) -> None:
        self._view = view
        self._GLib = GLib
        self._name = ""
        self._path: Path | None = None
        self._error: str | None = None
        download.connect("decide-destination", self._decide)
        download.connect("failed", self._failed)
        download.connect("finished", self._finished)

    def _decide(self, download, suggested: str) -> bool:
        self._name = Path(suggested.replace("\\", "/")).name or "download"
        self._path = unique_path(downloads_folder(self._GLib), self._name)
        download.set_destination(self._GLib.filename_to_uri(str(self._path), None))     # a URI in WebKit2 4.x
        return True

    def _failed(self, _download, error) -> None:
        self._error = getattr(error, "message", None) or str(error)

    def _finished(self, _download) -> None:
        """Tell the page: WebKit emits this after "failed" too."""
        detail = {"name": self._name, "path": None if self._path is None else shown_path(self._path),
                  "error": self._error}
        script = (f"window.dispatchEvent(new CustomEvent({json.dumps(DOWNLOAD_EVENT)}, "
                  f"{{detail: {json.dumps(detail)}}}));")
        if hasattr(self._view, "evaluate_javascript"):     # WebKitGTK 2.40 and later
            self._view.evaluate_javascript(script, -1, None, None, None, None, None)
        else:
            self._view.run_javascript(script, None, None, None)


def downloads_folder(GLib) -> Path:
    """The user's Downloads folder, ~/Downloads or the folder that
    xdg-user-dirs names in the system's language, or the home folder when
    there is none."""
    folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
    if folder and os.path.isdir(folder):
        return Path(folder)
    return Path(GLib.get_home_dir())


def unique_path(folder: Path, name: str) -> Path:
    """``name`` in ``folder``, or the first of "name (2).ext", "name (3).ext"
    and so on not taken there."""
    path = folder / name
    stem, suffix = path.stem, path.suffix
    count = 1
    while path.exists() or path.is_symlink():
        count += 1
        if count > _MAX_COPIES:
            break
        path = folder / f"{stem} ({count}){suffix}"
    return path
