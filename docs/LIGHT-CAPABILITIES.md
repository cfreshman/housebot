# Local lighting capability

The Housebot owner receiver keeps one light registry, with a Tapo/Kasa adapter and a paired camera torch capability. Discover returns typed light/switch endpoints and observed state; set accepts only supported properties and returns actual readback. No new app UI, account, network listener or separate Matter stack is needed.

For installations with Tapo/Kasa devices, create an isolated Python environment and install `modules/control/requirements-tapo.txt` from the normal Python package index. Set `tapoPython` to that interpreter in the private existing Housebot sensing configuration or set the owner receiver environment `HOUSEBOT_TAPO_PYTHON`. For login-requiring Tapo bulbs, configure `KASA_USERNAME` and `KASA_PASSWORD` in the ordinary private receiver environment, never in source or command-line tool arguments. The provider stays unloaded until an owner discovers devices.

Use the existing Housebot owner tools `housebot_lights_discover`, `housebot_lights_list`, `housebot_light_get`, and `housebot_light_set`. A color state is `{color:{hue:0,saturation:100}}`; white is `{temperatureK:2700}` when the endpoint supports that range. Socket endpoints have power only. Torch discovery uses the already active paired camera and never opens a separate camera stream. No hardware action is taken by listing or discovering.
