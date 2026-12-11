import numpy as np

def graph2skel3d(nodes, links, y, x, z):
    """
    Create a 3D binary skeleton from node and link structures. Similar to the original
    skeletonized image, but now network is clean

    Inputs
        node [list[dict[Any, Any]]]: list of node structures containing 'idx' and 'links'.
        link [list[dict[Any, Any]]]: list of link structures containing 'point'.
        w, l, h [int]: dimensions of the 3D skeletonized image

    Return [np.ndarray]: 3D boolean array representing the reconstructed skeleton.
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
