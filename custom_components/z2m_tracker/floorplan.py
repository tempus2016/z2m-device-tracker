"""The floor plan card's image: a signed-in user's browser asks Home Assistant, which asks the app.

The app's address and its API token stay on this side. The browser gets the image bytes only, with
an ETag made from the floor's id and the image's revision, so it asks the app again only after the
image was replaced.
"""

from __future__ import annotations

from aiohttp import web
from homeassistant.components.http import KEY_HASS, HomeAssistantView

from .const import DOMAIN, FLOOR_ID_RE, FLOORPLAN_URL, etag_matches, floorplan_revision, image_content_type
from .tracker import TrackerAppError

# A day: the card adds the revision to the address, so a replaced image has a new address anyway.
CACHE_CONTROL = "private, max-age=86400"


class Z2MTrackerFloorplanView(HomeAssistantView):
    """GET /api/z2m_tracker/floorplan/<floor id>: the floor's image, for signed-in users."""

    url = FLOORPLAN_URL
    name = "api:z2m_tracker:floorplan"
    requires_auth = True

    async def get(self, request: web.Request, floor_id: str) -> web.Response:
        tracker = request.app[KEY_HASS].data.get(DOMAIN)
        if tracker is None:
            return web.Response(status=503, text="Shepherd is not loaded")
        if not FLOOR_ID_RE.match(floor_id):
            return web.Response(status=404, text="No such floor image")
        revision = floorplan_revision(tracker.data.get("floorplan"), floor_id)
        if revision is None:
            return web.Response(status=404, text="No such floor image")
        etag = f'"{floor_id}-{revision}"'
        headers = {"ETag": etag, "Cache-Control": CACHE_CONTROL}
        if etag_matches(request.headers.get("If-None-Match"), etag):
            return web.Response(status=304, headers=headers)
        try:
            data = await tracker.async_floorplan_image(floor_id)
        except TrackerAppError:
            return web.Response(status=502, text="The Shepherd app is not reachable")
        content_type = image_content_type(data)
        if content_type is None:
            return web.Response(status=502, text="The Shepherd app sent no image")
        return web.Response(
            body=data,
            content_type=content_type,
            headers={
                **headers,
                "X-Content-Type-Options": "nosniff",
                # An image only: nothing in it may run, whatever a browser makes of the bytes.
                "Content-Security-Policy": "default-src 'none'; sandbox",
            },
        )
