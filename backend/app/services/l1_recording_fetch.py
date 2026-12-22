"""Fetch a meeting recording from a URL so HR can paste a link instead of uploading the file.

This supports "Path A" of the Teams-link feature: the server downloads whatever the link
points at and hands the bytes to the same L1 screening pipeline used for file uploads.

It works for any direct media URL and for OneDrive / SharePoint / Teams share links that are
shared as "Anyone with the link" (we append download=1 to force the raw file). It deliberately
does NOT authenticate: a link locked to "people in your organization" will return Microsoft's
sign-in HTML instead of the video, and we surface a clear message telling HR to download the
file or change the share setting (the robust fix for locked tenants is a Microsoft Graph
integration — a separate, admin-consented build).

Safety guards here:
  * only http/https links,
  * the host (and every redirect hop's host) must not resolve to a private/loopback/link-local/
    reserved address — a basic SSRF guard. Note: this resolves-then-connects, so it is advisory
    against a determined DNS-rebinding attacker; it blocks the common accidental/obvious cases.
  * a hard size cap, streamed, so a huge recording can't exhaust memory,
  * HTML responses are treated as a sign-in/error page, never as a recording.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

# Teams/Zoom recordings can be large; cap what we'll pull into memory. Past this we tell HR to
# download and upload the file instead. Matches the "read it all into memory" shape of the
# existing file-upload path, just bounded.
MAX_BYTES = 500 * 1024 * 1024  # 500 MB
_MAX_REDIRECTS = 6
_ALLOWED_SCHEMES = {"http", "https"}
_USER_AGENT = "TyHire-L1-RecordingFetch/1.0"
# A browser-ish Accept nudges SharePoint/OneDrive toward the file rather than its viewer page.
_HEADERS = {"User-Agent": _USER_AGENT, "Accept": "*/*"}


class RecordingFetchError(Exception):
    """A user-facing problem fetching the recording — message is safe to show HR verbatim."""


def _block_if_internal(host: str | None) -> None:
    """Raise if the host resolves to any address we must not reach from the server."""
    if not host:
        raise RecordingFetchError("That doesn't look like a valid link.")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise RecordingFetchError(f"Couldn't find the link's host ({host}). Check the URL.")
    for info in infos:
        ip_str = info[4][0]
        try:
            addr = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if (
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_reserved
            or addr.is_multicast
            or addr.is_unspecified
        ):
            raise RecordingFetchError(
                "That link points to a private or internal address, which isn't allowed."
            )


def _to_direct_download(url: str) -> str:
    """Turn a OneDrive/SharePoint/Teams share link into a direct download by adding download=1.

    Harmless for other hosts (we only touch Microsoft file-sharing domains)."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    is_ms_share = (
        host.endswith("sharepoint.com")  # covers tenant and *-my.sharepoint.com
        or host.endswith("onedrive.live.com")
        or host.endswith("1drv.ms")
    )
    if not is_ms_share:
        return url
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["download"] = "1"
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def _looks_like_html(content_type: str, head: bytes) -> bool:
    if content_type.split(";")[0].strip() in ("text/html", "application/xhtml+xml"):
        return True
    sniff = head[:1024].lstrip().lower()
    return sniff.startswith(b"<!doctype html") or sniff.startswith(b"<html") or b"<title>sign in" in sniff


def _filename_from(resp: httpx.Response, url: str) -> str:
    disposition = resp.headers.get("content-disposition", "")
    # crude but sufficient: filename="x.mp4" or filename*=UTF-8''x.mp4
    for token in disposition.replace("filename*=", "filename=").split("filename=")[1:]:
        name = token.strip().strip('"').split(";")[0].strip()
        if "''" in name:  # RFC 5987 form: UTF-8''actual-name
            name = name.split("''")[-1]
        if name:
            return name.split("/")[-1]
    path_name = urlsplit(url).path.rsplit("/", 1)[-1]
    if path_name and "." in path_name:
        return path_name
    return "recording.mp4"


def fetch_recording(url: str) -> tuple[str, bytes]:
    """Download the recording at `url`. Returns (filename, content_bytes).

    Raises RecordingFetchError (message safe for the user) on any problem."""
    url = (url or "").strip()
    parsed = urlsplit(url)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        raise RecordingFetchError("Only http(s) links are supported.")
    if not parsed.hostname:
        raise RecordingFetchError("That doesn't look like a valid link.")

    current = _to_direct_download(url)
    timeout = httpx.Timeout(connect=15.0, read=180.0, write=15.0, pool=15.0)

    with httpx.Client(follow_redirects=False, timeout=timeout) as client:
        for _ in range(_MAX_REDIRECTS + 1):
            _block_if_internal(urlsplit(current).hostname)
            with client.stream("GET", current, headers=_HEADERS) as resp:
                if resp.is_redirect:
                    location = resp.headers.get("location")
                    if not location:
                        raise RecordingFetchError("The link redirected without a destination.")
                    current = str(resp.url.join(location))
                    continue

                if resp.status_code == 401 or resp.status_code == 403:
                    raise RecordingFetchError(
                        "This link needs a sign-in (HTTP {code}). It's likely shared only with "
                        "people in your organization. Either download the recording and upload the "
                        'file, or set its sharing to "Anyone with the link".'.format(code=resp.status_code)
                    )
                if resp.status_code != 200:
                    raise RecordingFetchError(
                        f"The link returned HTTP {resp.status_code}. Check that it's a valid, "
                        "current recording link."
                    )

                content_type = resp.headers.get("content-type", "").lower()
                buf = bytearray()
                for chunk in resp.iter_bytes():
                    buf.extend(chunk)
                    if len(buf) > MAX_BYTES:
                        raise RecordingFetchError(
                            "The recording is larger than the 500 MB limit for link fetching. "
                            "Please download it and upload the file instead."
                        )

                if _looks_like_html(content_type, bytes(buf)):
                    raise RecordingFetchError(
                        "This link opened a sign-in or web page instead of the recording file — it "
                        "likely needs a Microsoft login. Either download the recording and upload the "
                        'file, or set the recording\'s sharing to "Anyone with the link".'
                    )
                if not buf:
                    raise RecordingFetchError("The link returned an empty file.")

                return _filename_from(resp, current), bytes(buf)

    raise RecordingFetchError("The link redirected too many times — it may not be a direct file link.")
