Session keep-alive (CMS)
========================

Studio pages are mostly served through the authoring MFE, authenticated with a JWT cookie that
the MFE refreshes on its own. Saving (``xblock_handler``) and a few other views, however, are
authenticated with the plain Django session instead, which is never touched by JWT-only
requests. If a session goes untouched for ``SESSION_COOKIE_AGE`` (14 days by default) it expires
server-side while the user keeps browsing normally through the MFE, and the next save then fails:
it gets redirected into the CMS-LMS OAuth2 re-authentication dance, which a browser blocks on its
final, cross-origin step (CORS), so the save never succeeds and the automatic retry/re-login
prompt cannot complete it either (fccn/nau-technical#1036).

What it does
------------

``TouchSessionMiddleware``, in Studio only, keeps a session with its own logged-in user alive:
at most once per ``NAU_SESSION_TOUCH_INTERVAL_SECONDS``, it marks the session modified so
``SessionMiddleware``/``SafeSessionMiddleware`` resave and re-sign it on the way out. This is a
security-relevant behaviour change: a Studio session now ends ``SESSION_COOKIE_AGE`` after the
user's last activity (sliding expiration) rather than after their last login.

A session is only touched when it already has its own logged-in user (``SESSION_KEY`` in the
session) -- an authenticated ``request.user`` from a JWT-authenticated request over an otherwise
anonymous session (for instance mid SSO dance) does not count, to avoid writing to a session that
is not actually logged in. The check is debounced through an atomic cache key per session, so
several requests arriving at the same time only touch the session once, not once each.

This does not heal a session that has already expired, or a user who never had one; that is
what the session gate below is for.

The touch re-saves the session as it was loaded at the start of the request, so a key written by
a concurrent request can still be overwritten -- at most once per interval per session, since the
debounce gate limits touches, not regular session-modifying requests. This is a design limit of
cache-backed sessions (no merge, last writer wins) and is not closed by this middleware. Accepted
because only a few CMS paths write to the session (import status, ``VIDEOS_PER_PAGE``, messages,
login/SSO, XBlock preview state).

Configuration
-------------

``NAU_SESSION_TOUCH_ENABLED``
    Default: ``True``. Set it to ``False``, for instance in the env tokens, to disable it.

``NAU_SESSION_TOUCH_INTERVAL_SECONDS``
    Default: ``600``. Clamped to ``SESSION_COOKIE_AGE // 4``, so a shorter ``SESSION_COOKIE_AGE``
    (for instance while testing) does not let a session go stale between touches. Read once at
    startup, so changing it needs a restart. Values below 1 are raised to 1. A non-numeric value
    stops the CMS from starting. ``NAU_SESSION_TOUCH_ENABLED=False`` is checked first and always
    works.

Session gate
------------

A user who is logged in to the LMS but has no Studio session -- a new user, an expired session, a
new browser -- and opens the authoring MFE directly (``/authoring/...``) sees it work, because the
MFE authenticates with the JWT cookie. The first save is then redirected into the OAuth2 dance
described above, which fails on the CORS step; the login it completes in the background rotates
the CSRF token, so the next saves fail with ``Forbidden (CSRF token ...)`` and, if the browser
retries the dance, the second use of the OAuth2 code makes ``/complete/edx-oauth2/`` return a 500
(fccn/nau-technical#1226). The MFE is served by the ``mfe`` service and not by Studio, so no
middleware of Studio sees the page being opened.

``studio.session_gate.session_gate``, served at ``/nau-openedx-extensions/session-gate/`` of the
CMS, is the target of a Traefik ``forwardAuth`` middleware placed in front of the page
navigations to ``/authoring`` (see ``nau-kubernetes-manifests``). With a Studio session it answers
``200`` and Traefik serves the page. Without one it answers ``302`` to ``/login/?next=<the page>``
on the Studio host, which Traefik hands to the browser: the browser logs in through the usual
top-level OAuth2 redirects and comes back to the same page with a session, which is what opening
Studio first does by hand.

* Only ``GET`` page navigations are checked (``Sec-Fetch-Mode: navigate``). The Traefik route
  only calls the gate when that header is present, so browsers that send no fetch metadata (old
  Safari, or plain HTTP) are not gated and behave as before. The ``Accept: text/html`` fallback of
  the view only applies if the gate is called by another route. Scripts, styles and API calls are
  not checked.
* The page to come back to must be ``/authoring`` or below, whatever ``X-Forwarded-Uri`` says.
* The redirect sets a 20 seconds ``nau_studio_gate`` cookie. A browser that comes back with the
  cookie and still no session (for instance because it drops cookies) is let through, so there is
  no redirect loop. Nothing clears the cookie earlier, so for those 20 seconds a navigation
  without a session is not gated, for instance a second tab opened while the first one is still
  going through the login. A real loop takes a few seconds, so the cookie is short.
* It fails open: any error in the check answers ``200``. The ``Location`` is absolute, built from
  ``CMS_ROOT_URL``, because Traefik turns a relative one into one on the address of the service.

``NAU_STUDIO_SESSION_GATE_ENABLED``
    Default: ``True``. Set it to ``False``, for instance in the env tokens, to make the endpoint
    always answer ``200``. Without the ``forwardAuth`` middleware in front of the MFE it does
    nothing.

The service address that Traefik calls is not a Studio host, so it must be in ``ALLOWED_HOSTS``.
