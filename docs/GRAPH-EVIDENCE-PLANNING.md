# Constraint-aware relationship evidence query

The ordinary `get_knowledge` relationship path and scheduled `trigraph_state` use NetworkX directed shortest path over the existing current scoped graph. For a constrained advisory query, use the same path object with an ordered list of existing node names or IDs in `via`, and optionally `legPredicates`, one predicate or null per leg through the waypoints and final endpoint. The optional global `predicate` filter still applies to all legs. No native solver is run for an ordinary unconstrained path.

Example with neutral names:

```json
{"kind":"relation-path","path":{"from":"sample object","via":["sample surface"],"to":"sample room","legPredicates":["rests on","present-in"]}}
```

Native Fast Downward is called through the released AIPlan4EU Unified Planning integration. The only modeled state is an in-memory virtual read cursor and ordered waypoint phase. Edges are exactly the already-stored directed relationship records permitted by the existing scoped snapshot. The independent Unified Planning validator checks every symbolic step against the complete admitted graph projection. The result returns original relationship records, assertion references and status for every edge, waypoint boundaries, runtime versions and snapshot identity. A proposed relationship remains proposed. It is neither a path through physical space nor an instruction to move, actuate, infer presence, change permissions or commit graph data. No action executor, listener, separate world model, or persistent plan is introduced. Solver success is a satisfiable chain, not necessarily the shortest constrained chain. A proven unsatisfiable query does not substitute an unconstrained answer.

To enable in an existing authorized installation use a dedicated environment with released versions `unified-planning==1.3.0` and `up-fast-downward==1.0.0` (includes Fast Downward translator 26.6.0). Set the existing private local decision configuration `planningPython` to that environment's executable, or supply `HOUSEBOT_PLANNING_PYTHON` as a local operator environment variable. Ordinary paths continue using the existing `python` environment. The graph plan uses no cloud API. Missing optional dependency reports unavailable and does not substitute a path that violates requested constraints.

Run `node tests/graph-plan.cjs <python-with-networkx> <python-with-released-fast-downward>` to exercise neutral query data and all original provenance. This is a query-adapter test, not a physical planning benchmark. An earlier native Taskography SCRUB/Seek public benchmark validated these released solver/validator components; its action domain and reducer are deliberately not asserted for Housebot. The current graph has explicit relationship read operations, not typed physical action preconditions/effects. Real Taskography robotic action planning still needs that separate factual capability model.
