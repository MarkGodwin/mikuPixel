import numpy as np
import csv
import glob
import re
import plotly.graph_objects as go

# ============================================================
#  Camera geometry setup
# ============================================================

# Camera angles in degrees
CAMERA_ANGLES = {
    0: 0,
    1: 120,
    2: 240
}

# Camera positions on a unit circle
def camera_position(angle_deg):
    a = np.radians(angle_deg)
    return np.array([np.cos(a), np.sin(a), 0.0])

# Convert pixel (x,y) into a 3D *direction vector*
# We treat the image center as (cx, cy)
def pixel_to_direction(x, y, img_w, img_h):
    cx = img_w / 2
    cy = img_h / 2

    dx = (x - cx) / img_w
    dy = (y - cy) / img_h

    # Camera looks toward -Z
    v = np.array([dx, dy, -1.0])
    return v / np.linalg.norm(v)

# ============================================================
#  Load all CSV observations
# ============================================================

def load_observations():
    # dict: led_index -> list of (cam_index, x, y)
    obs = {}

    files = sorted(glob.glob("tree-*-*.csv"))
    pattern = re.compile(r"tree-(\d+)-(\d+)\.csv")

    for fname in files:
        m = pattern.search(fname)
        cam = int(m.group(1))
        string = int(m.group(2))

        with open(fname) as f:
            r = csv.DictReader(f)
            for row in r:
                led = int(row["led_index"]) + 100 * string
                x = int(row["x"])
                y = int(row["y"])

                if led not in obs:
                    obs[led] = []

                # Skip invisible points
                if x < 0 or y < 0:
                    continue

                obs[led].append((cam, x, y))

    return obs

# ============================================================
#  Triangulation using least-squares line intersection
# ============================================================

def triangulate(rays):
    """
    rays = list of (cam_pos, ray_dir)
    returns 3D point or None if too few rays
    """
    if len(rays) < 2:
        return None

    A = []
    b = []

    for cam_pos, v in rays:
        I = np.eye(3)
        A.append(I - np.outer(v, v))
        b.append((I - np.outer(v, v)) @ cam_pos)

    A = np.sum(A, axis=0)
    b = np.sum(b, axis=0)

    try:
        p = np.linalg.solve(A, b)
        return p
    except np.linalg.LinAlgError:
        return None

# ============================================================
#  Smooth interpolation along each string
# ============================================================

def interpolate_missing(points, num_leds=300):
    leds = np.array(points, dtype=float)

    # Fix gaps in each 100-LED string separately
    for s in range(3):
        start = s * 100
        end = start + 100

        segment = leds[start:end]

        # indices that are missing
        missing = np.where(np.isnan(segment[:,0]))[0]

        if len(missing) == 0:
            continue

        # nearest-neighbor + linear interpolation
        known_idx = np.where(~np.isnan(segment[:,0]))[0]
        if len(known_idx) == 0:
            # whole string missing: fill linearly
            for i in range(100):
                segment[i] = np.array([0,0,i])
            continue

        for k in missing:
            # find nearest known
            nearest = known_idx[np.argmin(np.abs(known_idx - k))]
            segment[k] = segment[nearest]

        # write back
        leds[start:end] = segment

    return leds

# ============================================================
#  MAIN
# ============================================================

def main():
    obs = load_observations()
    print(f"Loaded observations for {len(obs)} LEDs")

    # Estimate image size
    # (Assume max observed x,y indicate frame size)
    max_x = 0
    max_y = 0
    for led, arr in obs.items():
        for (_, x, y) in arr:
            max_x = max(max_x, x)
            max_y = max(max_y, y)
    img_w = 1080 # max_x * 1.1
    img_h = 1920 # max_y * 1.1

    # Triangulate each LED
    points = [np.array([np.nan, np.nan, np.nan]) for _ in range(300)]

    for led, measurements in obs.items():
        rays = []
        for (cam, x, y) in measurements:
            cpos = camera_position(CAMERA_ANGLES[cam])
            d = pixel_to_direction(x, y, img_w, img_h)
            rays.append((cpos, d))

        p = triangulate(rays)
        if p is not None:
            points[led] = p

    # Interpolate missing LEDs
    points = interpolate_missing(points)

    # Convert to arrays for plotting
    pts = np.array(points)
    X = pts[:,0]
    Y = pts[:,1]
    Z = pts[:,2]

    # Visualization
    fig = go.Figure(data=[go.Scatter3d(
        x=X, y=Y, z=Z,
        mode='markers',
        marker=dict(size=4, color=np.arange(300), colorscale='Viridis'),
        text=[f"LED {i}" for i in range(300)]
    )])

    fig.update_layout(
        title="Reconstructed 3D LED Positions",
        scene=dict(aspectmode='data'),
        width=900,
        height=900
    )

    fig.show()


if __name__ == "__main__":
    main()
