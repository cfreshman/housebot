"""Native Fast Downward advisory graph-evidence read cursor, no device actions."""
import json,sys

def query(request):
    import importlib.metadata as md
    import time
    from unified_planning.shortcuts import (BoolType,Fluent,InstantaneousAction,Object,
        Problem,UserType,OneshotPlanner,PlanValidator,get_environment)
    from unified_planning.engines import ValidationResultStatus
    get_environment().credits_stream=None
    nodes=request['nodes']; edges=request['edges']; start=request['from']; end=request['to']
    goals=[*request.get('via',[]),end]; predicates=request.get('legPredicates',[None]*len(goals))
    assert len(predicates)==len(goals) and len(nodes)==len(set(nodes)) and all(n in nodes for n in [start,*goals])
    nt=UserType('evidence_node'); lt=UserType('query_leg');p=Problem('directed_evidence_waypoint_query')
    objects={n:Object(f'n{i}',nt) for i,n in enumerate(nodes)}; legs=[Object(f'l{i}',lt) for i in range(len(goals)+1)]
    p.add_objects(list(objects.values())+legs); reverse={o.name:n for n,o in objects.items()}; leg_index={o.name:i for i,o in enumerate(legs)}
    cursor=Fluent('cursor_at',BoolType(),node=nt);phase=Fluent('phase',BoolType(),leg=lt)
    eligible=Fluent('recorded_relation',BoolType(),leg=lt,source=nt,target=nt)
    waypoint=Fluent('waypoint',BoolType(),leg=lt,node=nt);following=Fluent('following',BoolType(),leg=lt,next_leg=lt)
    for f in (cursor,phase,eligible,waypoint,following):p.add_fluent(f,default_initial_value=False)
    read=InstantaneousAction('review_recorded_relation',leg=lt,source=nt,target=nt);l=read.parameter('leg');a=read.parameter('source');b=read.parameter('target')
    read.add_precondition(phase(l));read.add_precondition(cursor(a));read.add_precondition(eligible(l,a,b));read.add_effect(cursor(a),False);read.add_effect(cursor(b),True);p.add_action(read)
    advance=InstantaneousAction('satisfy_waypoint',leg=lt,next_leg=lt,node=nt);l=advance.parameter('leg');q=advance.parameter('next_leg');n=advance.parameter('node')
    for cond in (phase(l),cursor(n),waypoint(l,n),following(l,q)):advance.add_precondition(cond)
    advance.add_effect(phase(l),False);advance.add_effect(phase(q),True);p.add_action(advance)
    p.set_initial_value(cursor(objects[start]),True);p.set_initial_value(phase(legs[0]),True)
    searchable={}
    for i,(goal,predicate) in enumerate(zip(goals,predicates)):
        p.set_initial_value(waypoint(legs[i],objects[goal]),True);p.set_initial_value(following(legs[i],legs[i+1]),True)
        for j,e in enumerate(edges):
            if e['from']==e['to'] or e['from'] not in objects or e['to'] not in objects or (predicate is not None and e['predicate']!=predicate):continue
            key=(i,e['from'],e['to']);searchable.setdefault(key,[]).append(j);p.set_initial_value(eligible(legs[i],objects[e['from']],objects[e['to']]),True)
    p.add_goal(phase(legs[-1]));p.add_goal(cursor(objects[end]))
    t=time.perf_counter()
    with OneshotPlanner(name='fast-downward') as planner:r=planner.solve(p)
    solve_ms=(time.perf_counter()-t)*1000
    receipt={'status':'no-recorded-constrained-path','algorithm':'Fast Downward','version':md.version('up-fast-downward'),'translatorVersion':md.version('fast-downward.translate'),'validatorVersion':md.version('unified-planning'),'plannerStatus':str(r.status),'fullValidation':'NOT_RUN','solveMs':solve_ms,'virtualReadCursor':True,'nodes':[],'hops':[],'legBoundaries':[]}
    if r.plan is None:
        if str(r.status)!='PlanGenerationResultStatus.UNSOLVABLE_PROVEN':receipt['status']='native-plan-not-proven-unsolvable'
        return receipt
    with PlanValidator(problem_kind=p.kind,plan_kind=r.plan.kind) as validator:validation=validator.validate(p,r.plan)
    receipt['fullValidation']=str(validation.status)
    if validation.status!=ValidationResultStatus.VALID:receipt['status']='native-plan-validation-failed';return receipt
    path=[start];hops=[];bounds=[];i=0
    for a in r.plan.actions:
        params=[q.object().name for q in a.actual_parameters]
        if a.action.name=='review_recorded_relation':
            leg,s,t=leg_index[params[0]],reverse[params[1]],reverse[params[2]];assert leg==i and path[-1]==s;hops.append(searchable[(leg,s,t)]);path.append(t)
        elif a.action.name=='satisfy_waypoint':
            leg,next_leg,n=leg_index[params[0]],leg_index[params[1]],reverse[params[2]];assert leg==i and next_leg==i+1 and n==goals[i] and path[-1]==n;bounds.append(len(hops));i=next_leg
        else:raise ValueError('unknown advisory graph read operation')
    assert i==len(goals) and path[-1]==end
    receipt.update(status='ok',nodes=path,hops=hops,legBoundaries=bounds);return receipt



if __name__=='__main__':print(json.dumps(query(json.load(sys.stdin)),separators=(',',':')))
