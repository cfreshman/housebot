"""Native directed relationship evidence path; no graph mutation or physical route."""
import json,sys
import networkx as nx

def query(value):
    g=nx.MultiDiGraph();g.add_nodes_from(value['nodes'])
    for i,edge in enumerate(value['edges']):
        if edge['from'] in g and edge['to'] in g:
            g.add_edge(edge['from'],edge['to'],key=i)
    try: nodes=nx.shortest_path(g,value['from'],value['to'])
    except nx.NetworkXNoPath:return {'status':'no-recorded-directed-path','algorithm':'networkx.shortest_path','version':nx.__version__,'nodes':[],'hops':[]}
    return {'status':'ok','algorithm':'networkx.shortest_path','version':nx.__version__,'nodes':nodes,'hops':[list(g[a][b]) for a,b in zip(nodes,nodes[1:])]}

if __name__=='__main__':print(json.dumps(query(json.load(sys.stdin)),separators=(',',':')))
