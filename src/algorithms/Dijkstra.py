from src.data.graph import load_graph

G = load_graph()


first_node = next(iter(G.nodes))
print(first_node, G.nodes[first_node])
