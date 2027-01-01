# Working on the active installation

Use this checkout as the editable source for housebot and housebot harness. The running installation is an external private assembly. The former two source directories remain rollback inputs. Keep hardware state, account data, models and deployment profiles separate from source.

Find the original path, the canonical file and the active build receipt together. The `--installed` path is the installation root containing `assembly.json`. To find multiple implementations by name use a basename first, then narrow to the exact H or T key. A template ending in `.in` is source. Leave its machine bindings as placeholders.

```sh
python -B tools/component.py history_sensor.py --installed ../housebot-local/current
python -B tools/component.py T/HousebotConversation/sensory-tools.cjs --installed ../housebot-local/current
python -B tools/component.py camera_transform.py --installed ../housebot-local/current
```

| Area | Primary files or folders |
|---|---|
| Source timing | src/housebot/runtime/observation.py, native/windows/windows_clock_witness.py |
| Perception, world and transforms | modules/home/perception, modules/home/world, modules/perception |
| Mapping and pose | modules/mapping/room-capture-index, services/scan/native_absolute_pose.py |
| Native fusion and change detection | modules/adapters/vx-native, modules/adapters/octo-native, modules/adapters/khronos-native-provider |
| History, retained speech and object tracks | modules/world/question-loop |
| Agent operations and knowledge paths | modules/intelligence |
| Existing controller and bridge | modules/harness, modules/desktop, modules/control |
| Owner and sensor connections | modules/owner/housebot-app, modules/sensors/ipad-sensor |
| Shared app interface | packages/ui, tools/deployed-ui.mjs |

Run scoped tests first. For production use the operator’s installation bindings and retain existing paths to private resources. Check the actual receipt before and after each change. The Windows controller and publishers use managed restart procedures. Never run another publisher, writer or model on the same device. Use the existing named supervisor for a scheduled service. Coordinate only changes which touch the same service.

The production app overlays and Windows providers are separate releases. A change to the mobile interface does not require a new model run, receiver signature or desktop restart. Keep the existing Station display, speaker and kiosk applications available to their users.
See [scoped release and controller access](SCOPED-RELEASE.md) for individual Python updates, worker ownership, rollback and the paired CLI.
