import numpy as np
import cv2
import csv
from pathlib import Path
from collections import defaultdict

########################################
# 1. LOAD CSV MEASUREMENTS
########################################

# CSV format expected:
# led_index, x, y
# Missing points stored as empty or -1

def load_csv(path, base_index):
    pts = {}
    with open(path, newline='') as f:
        r = csv.DictReader(f)
        for row in r:
            if len(row) < 3:
                continue
            i = int(row["led_index"])
            x = float(row["x"])
            y = float(row["y"])
            if x < 0 or y < 0:
                pts[i + base_index] = None
            else:
                pts[i + base_index] = np.array([x , y ], dtype=float)
    return pts

# load your nine files: tree-x-y.csv
def load_all(base_dir):
    views = []   # each entry is dict index→2D point or None
    for cam in [0,1,2]:
        for strand in [0,1,2]:
            path = Path(base_dir) / f"tree-{cam}-{strand}.csv"
            views.append(load_csv(path, strand * 100))
    return views


########################################
# 2. MATCH POINTS BETWEEN VIEWS
########################################

# We assume LED index corresponds across all CSVs
def extract_correspondences(viewA, viewB):
    ptsA = []
    ptsB = []
    for i in viewA.keys():
        if viewA[i] is not None and viewB.get(i) is not None:
            ptsA.append(viewA[i])
            ptsB.append(viewB[i])
    if len(ptsA) < 8:
        return None, None
    return np.array(ptsA, dtype=float), np.array(ptsB, dtype=float)


########################################
# 3. COMPUTE FUNDAMENTAL MATRIX
########################################

def compute_F(ptsA, ptsB):
    F, mask = cv2.findFundamentalMat(
        ptsA, ptsB,
        method=cv2.FM_RANSAC,
        ransacReprojThreshold=1.0,
        confidence=0.999
    )
    return F, mask


########################################
# 4. COMPUTE P1, P2 USING SVD OF F
########################################
# With no intrinsics known, we rebuild a projective camera pair.
# Fix P1 = [I | 0]   (canonical)
# Compute P2 from F = [e']_x P2

def fundamental_to_camera_matrices(F):
    # Compute epipole e' from F
    U, S, Vt = np.linalg.svd(F)
    e = Vt[-1]
    e = e / e[2]

    # Build the cross-product matrix [e']_x
    ex = np.array([
        [0, -e[2], e[1]],
        [e[2], 0, -e[0]],
        [-e[1], e[0], 0]
    ])

    # P1 = [I|0]
    P1 = np.hstack([np.eye(3), np.zeros((3,1))])

    # P2 = [ [e']_x F  |  e' ]
    P2 = np.hstack([ex @ F, e.reshape(3,1)])
    return P1, P2


########################################
# 5. TRIANGULATION
########################################

def triangulate_points(P1, P2, ptsA, ptsB):
    ptsA_t = ptsA.T
    ptsB_t = ptsB.T
    X = cv2.triangulatePoints(P1, P2, ptsA_t[:2], ptsB_t[:2])
    X /= X[3]
    return X[:3].T  # Nx3

########################################
# 6. FULL PIPELINE FOR 3 CAMERAS
########################################

def reconstruct_3views(all_views):
    # all_views: list of 9 dicts; group into 3 camera angles
    cam0 = {**all_views[0], **all_views[1], **all_views[2]}
    cam1 = {**all_views[3], **all_views[4], **all_views[5]}
    cam2 = {**all_views[6], **all_views[7], **all_views[8]}

    cameras = [cam0, cam1, cam2]

    # compute F and P between camera 0 and others
    P_world = []
    P_world.append(np.hstack([np.eye(3), np.zeros((3,1))]))  # canonical P0

    all_3d = {}
    next_P = []

    for cam_idx in [1,2]:
        ptsA, ptsB = extract_correspondences(cameras[0], cameras[cam_idx])
        if ptsA is None:
            raise ValueError("Not enough correspondences between views.")

        F, mask = compute_F(ptsA, ptsB)
        P1, P2 = fundamental_to_camera_matrices(F)

        next_P.append(P2)

    # Now triangulate LED points visible in at least 2 cameras.
    # We'll use camera0-camera1 pair primarily
    P1 = P_world[0]
    P2 = next_P[0]

    for i in cam0.keys():
        if cam0[i] is not None and cam1.get(i) is not None:
            X = triangulate_points(
                P1, P2,
                cam0[i].reshape(1,2),
                cam1[i].reshape(1,2)
            )
            all_3d[i] = X[0]
        else:
            all_3d[i] = None

    return all_3d


########################################
# 7. 3D VISUALISATION USING PLOTLY
########################################

def plot_3d(points_dict):
    import plotly.graph_objects as go

    xs, ys, zs = [], [], []
    for i, p in points_dict.items():
        if p is not None:
            xs.append(p[0]); ys.append(p[1]); zs.append(p[2])

    fig = go.Figure(data=[go.Scatter3d(
        x=xs, y=ys, z=zs,
        mode='markers',
        marker=dict(size=3)
    )])

    fig.update_layout(scene=dict(
        aspectmode='data',
        xaxis_title="X",
        yaxis_title="Y",
        zaxis_title="Z"
    ))

    fig.show()


########################################
# MAIN EXAMPLE
########################################

if __name__ == "__main__":
    base_dir = "./"   # folder containing tree-x-y.csv
    all_views = load_all(base_dir)
    pts3d = reconstruct_3views(all_views)
    plot_3d(pts3d)
