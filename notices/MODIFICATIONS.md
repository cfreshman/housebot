# Source adaptations

The migration manifest in ../tools/sources.json identifies the original checkout, file, content hash and target of each imported component. Exact entries retain source bytes. Adapted entries isolate reusable behavior and remove references to installation-specific hosts, state or unavailable dependencies.

The board module retains its upstream Kulo attribution. The adapted workspace extracts the existing row and goal logic, note and claim routes, local SQLite adapter, project baseline operations, table storage and scheduler. Deployment-specific profile bindings were removed. Only the local content routes are available to this workspace. Account grants, remote execution and external jobs were left with their existing providers.

The original license and upstream notices appear alongside this document. No public release or license change is implied.
