"""Constants for Aerial Watch."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "aerial_watch"

# The radius in miles.
MIN_RADIUS = 5
MAX_RADIUS = 100
DEFAULT_RADIUS = 25

MILES_PER_NM = 1.15078

# How often planes are read while a card is open somewhere.
WATCHED_INTERVAL = timedelta(seconds=15)
# The choices for when no card is open, in minutes. 0 is off.
BACKGROUND_CHOICES = (0, 1, 5, 15, 30)
DEFAULT_BACKGROUND = 1

# Each tracked plane outside the circle takes a request of its own.
MAX_TRACKED = 5
# How often to ask again about a tracked plane that isn't heard.
LOST_RETRY = 60
# A position older than this many seconds isn't shown.
MAX_POSITION_AGE = 60
# Points in the trail of a tracked plane (an hour, while a card is open).
MAX_TRAIL = 240

# How long saved answers are used before asking again, in seconds.
DAY = 86400
PLANE_MAX_AGE = 30 * DAY
ROUTE_MAX_AGE = 7 * DAY
AIRLINE_MAX_AGE = 90 * DAY
# For planes and flights the service doesn't know.
UNKNOWN_MAX_AGE = DAY
# How many of each are kept. The ones not used for longest go first.
MAX_SAVED = 5000
# How many are in the list for automations.
MAX_LISTED = 20
# How many of the closest planes get their route looked up without a tap.
ROUTES_AHEAD = 10
