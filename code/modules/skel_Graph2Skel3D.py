import numpy as np

def graph2skel3d(nodes, links, y, x, z):
    """
    Reconstruct a skeleton from its graph.

    Optimizations:
    - Process each active link only once.
    - Avoid repeated Python list extensions.
    - Use direct NumPy array indexing.
    - Preserve the original output shape and dtype.
    """
    skel = np.zeros((y, x, z))
    flat = skel.ravel()

    active_links = set()

    # Reconstruct node pixels
    for node in nodes:

        if node.links:  # if node has links

            flat[node.nodes_idx] = True

            # Collect unique active links
            active_links.update(li for li in node.links if li >= 0)

    # Reconstruct vessel paths
    for li in active_links:

        path = links[li].path

        if len(path) > 0:

            flat[np.asarray(path, dtype=np.intp)] = True

    return skel 
