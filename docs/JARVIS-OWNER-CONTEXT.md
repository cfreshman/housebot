# Jarvis owner location and time

The existing interactive local-owner Housebot MCP exposes `home_location` and the existing `timestamp_to_date` read tool. The extra location tool is not exposed in ordinary/scheduled agent or guest catalogs; the bridge rechecks the current paired owner. The existing time tool uses the installation local IANA timezone when called without arguments.

## Home locality and approximate postal area

Jarvis reads the existing installation `state/station-weather.json` configured by its owner. The browser globe's existing geolocation is not persisted or sent to a new service. Only locality/region/postal area and the installation clock's IANA timezone are returned, not exact coordinates. A local optional US Census parcel-free ZCTA lookup can produce an approximate postal area and state code. It is not a USPS delivery-address guarantee; missing or changed configuration yields unavailable rather than a guessed ZIP.

Download the official [2020 Census cartographic ZCTA and state shapefiles](https://www.census.gov/geographies/mapping-files/2020/geo/carto-boundary-file.html) (`cb_2020_us_zcta520_500k.zip`, `cb_2020_us_state_500k.zip`). Use an isolated Python environment with `pyshp==2.3.1` and `shapely==2.1.2`, using the installed NumPy dependency if applicable. Run `python -B tools/jarvis-postal-area.py --weather-config <state>/station-weather.json --dataset <public ZCTA zip> --state-dataset <public state zip> --dependencies <isolated package root> --output <state>/station-postal-area.json`. The lookup uses offline exact polygon containment and binds its receipt to the current configured weather file digest. Repeat only when the owner changes location. No coordinate is transmitted to the dataset provider.

Tests: `node tests/jarvis-owner-context.mjs` and `python -B tests/jarvis-owner-context-component.py` use generated locality and normal scope fixtures. No external data access.

Optional offline polygon regression (using the same isolated dependencies, generated polygons only): `python -B tests/jarvis-postal-area.py --dependencies <isolated package root>`.
