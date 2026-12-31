# Aerial Watch for Home Assistant

**Live aircraft around your home on a map: planes, helicopters and more, with a slider for how far to look.** No account and no API key.

## What you get

- **A live map.** Everything points the way it flies and keeps moving between updates. Helicopters, gliders, balloons and drones have their own icons. It follows your light or dark theme.
- **A radius slider,** from 5 to 100 miles. The circle grows as you drag, and the aircraft update when you let go.
- **Details with a tap:** photo, type, airline, owner, route, height, speed and distance.
- **Tracking.** Track up to 5 aircraft. They get a star and a trail, and stay on the map outside your circle for as long as someone's receiver hears them.
- **Follow** keeps the map centered on one aircraft. Drag the map to stop.
- **Update when closed:** off, or every 1, 5, 15 or 30 minutes while nobody has the card open.
- **Saved lookups.** Details and routes are kept in Home Assistant, so they aren't asked for again.

## Set it up

You need Home Assistant 2026.10 or newer.

1. In HACS, open the menu (⋮) > **Custom repositories** and add `https://github.com/parvez/aerial_watch` as an **Integration**.
2. Download **Aerial Watch** and restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration**, search for **Aerial Watch**, and submit. There's nothing to fill in.
4. Edit a dashboard, choose **Add card**, and search for **Aerial Watch**.

Without HACS, copy `custom_components/aerial_watch` into the `custom_components` folder of your configuration and restart.

## The card

```yaml
type: custom:aerial-watch-card
```

| Option | What it does | Default |
| --- | --- | --- |
| `height` | Height of the map in pixels | `420` |
| `show_list` | Shows the list of aircraft below the map | `true` |

The radius, the tracked aircraft and **Update when closed** are shared by everyone who uses your Home Assistant. Parked aircraft aren't shown, unless you track them.

## The entities

| Entity | What it is |
| --- | --- |
| Radius | The same setting as the slider, for automations |
| Update when closed | How often aircraft are read while no card is open |
| Aircraft in range | How many are in the air inside the circle |
| Closest aircraft | The closest one, with its type, height, speed and distance |

The **Aircraft in range** sensor also has a list of the closest 20 in its `aircraft` attribute, closest first. For example, the closest flight and where it's going:

```jinja
{% set list = state_attr('sensor.aerial_watch_aircraft_in_range', 'aircraft') or [] %}
{% if list %}{{ list[0].name }} to {{ list[0].to or 'somewhere' }}, {{ list[0].distance }} miles away{% endif %}
```

Each one has `name`, `registration`, `kind`, `type`, `type_code`, `operator` (the airline, or else the owner), `from`, `to`, `height` (feet), `climb` (feet a minute), `speed` (mph), `distance` (miles), `tracked` and `emergency`. A value that isn't known is `null` or empty.

With **Update when closed** set to **Off**, nothing is asked while no card is open. The two sensors are then unavailable, tracked aircraft get no trail, and automations can't react to aircraft. A browser tab in the background counts as closed.

## What's saved, and for how long

| What | Asked again after |
| --- | --- |
| Type, owner and the link to the photo | 30 days |
| Route of a flight | 7 days |
| Name of an airline | 90 days |
| An aircraft or flight the service doesn't know | 1 day |
| Your settings and tracked aircraft | Never |
| Positions | 15 seconds while the card is open. Otherwise what you choose under **Update when closed** (1 minute at first) |

Up to 5,000 aircraft and 5,000 flights are kept; the ones not used for longest go first. If a service is down, the saved answer is used even when it's old. Removing the integration deletes all of it.

## Where the data comes from

| What | Source |
| --- | --- |
| Live aircraft | [adsb.fi](https://adsb.fi), with [adsb.lol](https://adsb.lol) as the backup |
| Routes | adsb.lol's list of routes, with [adsbdb.com](https://www.adsbdb.com) as the backup |
| Airline, owner, type and photo link | adsbdb.com. The photos are on airport-data.com |
| Map | [OpenStreetMap](https://www.openstreetmap.org/copyright), drawn with [Leaflet](https://leafletjs.com) |

These are free community services. adsb.fi is for personal, non-commercial use. Check each one's terms before using the data for anything else. Routes are looked up by flight number and can be wrong; ones that don't fit where the aircraft is are hidden.

**Not for navigation or safety.** Only aircraft that broadcast their position can be shown, and not everywhere. Most hobby drones don't.

## Privacy

Your home location is rounded to within about half a mile before it's sent to adsb.fi or adsb.lol. Your browser loads the map and photos directly, so OpenStreetMap can see roughly which area you look at.

## If something's wrong

| What you see | What to do |
| --- | --- |
| "No live data right now" | Both services are unreachable. It tries again by itself |
| No aircraft | Choose a larger radius, and check the home location in Home Assistant's settings |
| The card isn't found | Restart Home Assistant, then refresh the browser |
