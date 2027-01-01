/* Local owner interactive context, not a fabricated Codex assignment.
 * The existing bridge verifies current pairing and all canonical scopes.
 */
process.env.TH_LOCAL_OWNER_CLI='1'
process.env.TH_HOUSEBOT_SENSING='1'
for(const key of ['CODEX_THREAD_ID','TURTLE_HARES_AGENT_ID','TURTLE_HARES_AUTOMATION_RUN_ID'])delete process.env[key]
require('../mcp.cjs')
