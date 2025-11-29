#!/usr/bin/env python3
"""
reconstruct_pose.py

Usage:
    python reconstruct_pose.py

Expects CSV files named exactly: tree-<cam>-<strand>.csv
where cam in {0,1,2} (angles 0°,120°,240°) and strand in {0,1,2} (three strings).
Each CSV must have header or rows: led_index, x, y
Use negative x/y (or missing lines) for invisible points.

Outputs:
 - prints reprojection diagnostics
 - shows interactive Plotly 3D scatter of reconstructed LEDs
"""

import numpy as np
import cv2
import glob, csv, re, math
from pathlib import Path
import plotly.graph_objects as go
from scipy.interpolate import interp1d

# ---------------------------
# Parameters you can tweak
# ---------------------------
VIDEO_W = 1080        # video width in pixels (portrait)
VIDEO_H = 1920        # video height in pixels
EQUIV_F_MM = 58.0     # 24 mm equivalent (iPhone main 1x) - SET TO 60 FOR NOW, NEEDS CALIBRATION
APPLY_PITCH_DEGREES = 5.0  # set to 0.0 to not apply, or e.g. 5.0 to apply a downward tilt

# RANSAC params for essential matrix
RANSAC_THRESH = 1.0   # pixels
RANSAC_CONF = 0.999

# NOTE: If you're getting good validation (R12 angle < 10°) but wrong camera separation angles,
# the issue is likely that the coordinate system of the CSV files doesn't match VIDEO_W x VIDEO_H.
# This could happen if:
#   - The CSV was generated from a different resolution and scaled
#   - The CSV uses normalized coordinates (0-1 range)
#   - The CSV was extracted from a cropped region of the frame

# ---------------------------
# Utilities
# ---------------------------
def build_K_from_equiv_fov(equiv_f_mm, img_w, img_h):
    """
    Build a camera intrinsic matrix K from an equivalent focal length.
    
    The equivalent focal length is defined relative to a 36mm-wide full-frame sensor.
    We assume the actual camera sensor maintains the same aspect ratio and focal length
    behavior as a full-frame camera at the given equivalent focal length.
    
    For a portrait image (W < H), we compute focal length as:
      f_pixels = (f_mm / sensor_width_mm) * img_w
    This maintains the relationship: tan(hfov/2) = sensor_width / (2 * f_mm)
    """
    # Full-frame reference: 36mm width
    full_frame_width_mm = 36.0
    
    # Compute focal length in pixels using the horizontal FOV relationship
    # hfov = 2 * atan(sensor_width / (2 * f))
    # Therefore: f = sensor_width / (2 * tan(hfov/2))
    # Where hfov is determined by equiv_f_mm on full-frame:
    #   hfov = 2 * atan(full_frame_width / (2 * equiv_f_mm))
    
    # This simplifies to: f_pixels = (equiv_f_mm / full_frame_width_mm) * img_w
    f_pixels = (equiv_f_mm / full_frame_width_mm) * img_w
    
    # For a well-calibrated sensor with square pixels, use the same focal length
    # for both axes (this is the standard assumption)
    fx = f_pixels
    fy = f_pixels
    
    cx = img_w / 2.0
    cy = img_h / 2.0
    K = np.array([[fx, 0.0, cx],
                  [0.0, fy, cy],
                  [0.0, 0.0, 1.0]], dtype=float)
    return K

def load_csv_file(path):
    """
    Load a CSV file containing rows: led_index, x, y
    returns dict led->(x,y) or None if missing
    """
    pts = {}
    with open(path, newline='') as f:
        r = csv.reader(f)
        for row in r:
            if len(row) < 3:
                continue
            try:
                idx = int(row[0])
                x = float(row[1])
                y = float(row[2])
            except:
                continue
            if x < 0 or y < 0:
                pts[idx] = None
            else:
                pts[idx] = np.array([x, y], dtype=float)
    return pts

def collect_views_from_files(pattern="tree-*-*.csv"):
    files = sorted(glob.glob(pattern))
    if not files:
        raise FileNotFoundError("No CSV files found matching pattern.")
    views = {}
    pat = re.compile(r"tree-(\d+)-(\d+)\.csv")
    for fn in files:
        m = pat.search(Path(fn).name)
        if not m:
            continue
        cam = int(m.group(1))
        strand = int(m.group(2))
        view_id = cam  # we will merge strands into same camera index
        pts = load_csv_file(fn)
        # offset led index by strand*100? your earlier convention already included that
        # assume led_index already absolute in the CSVs. If not, uncomment below:
        pts = {i + 100*strand: p for i,p in pts.items()}
        if view_id not in views:
            views[view_id] = {}
        # merge
        for k, v in pts.items():
            # If collision, later strand overwrites (shouldn't happen if indices are absolute)
            views[view_id][k] = v
    # Ensure we have exactly cams 0,1,2
    cams = [views.get(i, {}) for i in sorted(views.keys())]
    if len(cams) < 3:
        # If user had three files per cam (three strands) merged into cams dict keys 0..2,
        # ensure we return a list of 3 dicts (may be empty)
        cams_full = []
        for i in [0,1,2]:
            cams_full.append(views.get(i, {}))
        cams = cams_full
    return cams

# ---------------------------
# Core: estimate pose between cam0 and camX using essential matrix
# ---------------------------
def estimate_pose_between_views(ptsA_dict, ptsB_dict, K):
    # collect correspondences for same LED indices
    ids = sorted(set(ptsA_dict.keys()) & set(ptsB_dict.keys()))
    ptsA = []
    ptsB = []
    for i in ids:
        a = ptsA_dict[i]
        b = ptsB_dict[i]
        if a is None or b is None:
            continue
        ptsA.append(a)
        ptsB.append(b)
    ptsA = np.array(ptsA, dtype=float)
    ptsB = np.array(ptsB, dtype=float)
    if len(ptsA) < 8:
        raise RuntimeError("Not enough correspondences between views for pose estimation: need >=8, got {}".format(len(ptsA)))

    # Normalize by K (cv2.findEssentialMat expects pixel coords but requires K used later)
    E, mask = cv2.findEssentialMat(ptsA, ptsB, K, method=cv2.RANSAC,
                                   prob=RANSAC_CONF, threshold=RANSAC_THRESH)
    if E is None:
        raise RuntimeError("Essential matrix computation failed")

    # Recover pose
    _, R, t, mask_pose = cv2.recoverPose(E, ptsA, ptsB, K)
    # recoverPose returns t up to scale; R is 3x3, t is 3x1
    return R, t, mask_pose, ptsA, ptsB, mask

# ---------------------------
# Triangulate with two views and return Nx3 points in world coords
# ---------------------------
def triangulate_pair(K, R1, t1, pts1, R2, t2, pts2):
    # Build projection matrices P = K * [R|t]
    P1 = K @ np.hstack((np.eye(3), np.zeros((3,1))))
    P2 = K @ np.hstack((R2, t2))

    # cv2.triangulatePoints expects 2xN arrays of homogeneous pixel coords
    pts1_t = pts1.T
    pts2_t = pts2.T
    Xh = cv2.triangulatePoints(P1, P2, pts1_t, pts2_t)  # 4xN
    Xh /= Xh[3]
    X = Xh[:3].T
    return X

# ---------------------------
# Reprojection error utility
# ---------------------------
def reprojection_error(K, R, t, X3d, pts2d):
    # project X3d (Nx3) into camera defined by K,R,t
    P = K @ np.hstack((R, t))
    Xh = np.hstack((X3d, np.ones((X3d.shape[0],1)))).T
    proj = (P @ Xh).T
    proj /= proj[:,2:3]
    reproj = proj[:, :2]
    err = np.linalg.norm(reproj - pts2d, axis=1)
    return err

# ---------------------------
# Interpolate missing along each string (0..99,100..199,200..299)
# ---------------------------
def interpolate_along_strings(points_dict, total_leds=300):
    # points_dict: led -> (x,y,z) or None
    pts = np.array([points_dict.get(i, None) if points_dict.get(i, None) is not None else np.array([np.nan,np.nan,np.nan]) for i in range(total_leds)])
    for s in range(3):
        start = s*100
        end = start+100
        seg = pts[start:end]
        xs = seg[:,0]
        ys = seg[:,1]
        zs = seg[:,2]
        idx = np.arange(start,end)
        good = ~np.isnan(xs)
        if good.sum() >= 2:
            f_x = interp1d(idx[good], xs[good], kind='linear', bounds_error=False, fill_value='extrapolate')
            f_y = interp1d(idx[good], ys[good], kind='linear', bounds_error=False, fill_value='extrapolate')
            f_z = interp1d(idx[good], zs[good], kind='linear', bounds_error=False, fill_value='extrapolate')
            for i in range(start,end):
                if np.isnan(pts[i,0]):
                    pts[i,0] = float(f_x(i))
                    pts[i,1] = float(f_y(i))
                    pts[i,2] = float(f_z(i))
        else:
            # not enough knowns: leave as NaN
            pass
    # return dict
    out = {}
    for i in range(total_leds):
        if np.any(np.isnan(pts[i])):
            out[i] = None
        else:
            out[i] = pts[i]
    return out

# ---------------------------
# Small function to apply pitch (downwards) in camera-local frame
# ---------------------------
def apply_pitch_to_R(R_cam_to_world, pitch_deg):
    # pitch is rotation about camera's local X axis
    th = math.radians(pitch_deg)
    c = math.cos(th); s = math.sin(th)
    R_x = np.array([[1,0,0],[0,c,-s],[0,s,c]])
    # Apply in camera-local coords: new_R = R_cam_to_world @ R_x
    return R_cam_to_world @ R_x

# ---------------------------
# Main pipeline
# ---------------------------
def main():
    print("Loading CSV views...")
    cams = collect_views_from_files("tree-*-*.csv")  # returns list of 3 dicts (cam0,cam1,cam2)
    cam0, cam1, cam2 = cams

    # Diagnostic: check coordinate ranges
    print("\nCoordinate ranges in CSV files:")
    for cam_idx, cam in enumerate([cam0, cam1, cam2]):
        if not cam:
            print(f"  Camera {cam_idx}: empty")
            continue
        pts = np.array([p for p in cam.values() if p is not None])
        if len(pts) > 0:
            print(f"  Camera {cam_idx}:")
            print(f"    X range: [{pts[:,0].min():.1f}, {pts[:,0].max():.1f}]")
            print(f"    Y range: [{pts[:,1].min():.1f}, {pts[:,1].max():.1f}]")
            print(f"    Expected range: [0, {VIDEO_W}] x [0, {VIDEO_H}]")
    print()

    # Build K from 24mm equivalent
    K = build_K_from_equiv_fov(EQUIV_F_MM, VIDEO_W, VIDEO_H)
    dist_coeffs = np.zeros(5)  # assume no distortion for now

    print("K:\n", K)
    print(f"Intrinsic parameters from {EQUIV_F_MM}mm equivalent:")
    fx, fy = K[0,0], K[1,1]
    hfov_deg = 2 * np.degrees(np.arctan(VIDEO_W / (2 * fx)))
    vfov_deg = 2 * np.degrees(np.arctan(VIDEO_H / (2 * fy)))
    print(f"  Horizontal FOV: {hfov_deg:.1f}°")
    print(f"  Vertical FOV: {vfov_deg:.1f}°")
    print()

    # Estimate poses
    print("Estimating pose between cam0 and cam1 (essential)...")
    R01, t01, mask01, pts0_01, pts1_01, maskF01 = estimate_pose_between_views(cam0, cam1, K)
    print("Estimated R01, t01 (t up to scale). Inliers:", int(mask01.sum()))

    print("Estimating pose between cam0 and cam2 (essential)...")
    R02, t02, mask02, pts0_02, pts2_02, maskF02 = estimate_pose_between_views(cam0, cam2, K)
    print("Estimated R02, t02 (t up to scale). Inliers:", int(mask02.sum()))

    # Validate by estimating pose between cam1 and cam2
    print("Estimating pose between cam1 and cam2 (validation)...")
    try:
        R12, t12, mask12, pts1_12, pts2_12, maskF12 = estimate_pose_between_views(cam1, cam2, K)
        print("Estimated R12, t12 (t up to scale). Inliers:", int(mask12.sum()))
        validation_available = True
    except Exception as e:
        print(f"Warning: Could not estimate cam1-cam2 pose: {e}")
        validation_available = False

    # Analyze and print camera positions
    print("\n" + "="*60)
    print("CAMERA POSITION ANALYSIS")
    print("="*60)
    
    # Camera 0 is at origin
    cam0_pos = np.array([0.0, 0.0, 0.0])
    cam0_z = np.array([0.0, 0.0, 1.0])  # looking down Z axis
    print(f"\nCamera 0 (reference frame):")
    print(f"  Position: {cam0_pos}")
    print(f"  Looking direction (Z-axis): {cam0_z}")
    
    # Camera 1 position is -R01.T @ t01 (world coords)
    cam1_pos = -R01.T @ t01
    cam1_z = R01.T @ np.array([[0.0], [0.0], [1.0]])  # transform cam local Z to world
    print(f"\nCamera 1:")
    print(f"  Position: {cam1_pos.flatten()}")
    print(f"  Looking direction (Z-axis): {cam1_z.flatten()}")
    
    # Camera 2 position is -R02.T @ t02 (world coords)
    cam2_pos = -R02.T @ t02
    cam2_z = R02.T @ np.array([[0.0], [0.0], [1.0]])  # transform cam local Z to world
    print(f"\nCamera 2:")
    print(f"  Position: {cam2_pos.flatten()}")
    print(f"  Looking direction (Z-axis): {cam2_z.flatten()}")
    
    # Check angular separation between camera positions
    # Project onto XY plane (looking down from above) to see azimuthal angle
    # Note: if Y-axis is flipped in visualization, flip it here too for correct angle
    cam1_xy = np.array([cam1_pos[0, 0], -cam1_pos[1, 0]])
    cam2_xy = np.array([cam2_pos[0, 0], -cam2_pos[1, 0]])
    
    # Compute azimuthal angles (angle around Z-axis)
    angle1_az = np.degrees(np.arctan2(cam1_xy[1], cam1_xy[0]))
    angle2_az = np.degrees(np.arctan2(cam2_xy[1], cam2_xy[0]))
    azimuth_sep = float(np.abs(angle2_az - angle1_az))
    # Normalize to [0, 180]
    if azimuth_sep > 180:
        azimuth_sep = 360 - azimuth_sep
    
    # Also check the direct 3D angle (for reference)
    vec01 = cam1_pos.flatten() / np.linalg.norm(cam1_pos.flatten())
    vec02 = cam2_pos.flatten() / np.linalg.norm(cam2_pos.flatten())
    angle_3d = np.degrees(np.arccos(np.clip(np.dot(vec01, vec02), -1, 1)))
    
    print(f"\nAngular separation between cam1 and cam2:")
    print(f"  Azimuthal (around Z-axis, looking down): {azimuth_sep:.1f}°")
    print(f"  3D angle (direct): {angle_3d:.1f}°")
    
    # Estimate pitch (tilt) correction based on camera heights
    # Since cameras only rotated around the subject (not tilted), they should be at same height
    # Use the height difference and azimuthal separation to estimate pitch error
    cam1_height = cam1_pos[2, 0]
    cam2_height = cam2_pos[2, 0]
    height_diff = cam1_height - cam2_height
    
    # Estimate the distance from origin in XY plane
    cam1_xy_dist = np.sqrt(cam1_pos[0, 0]**2 + cam1_pos[1, 0]**2)
    cam2_xy_dist = np.sqrt(cam2_pos[0, 0]**2 + cam2_pos[1, 0]**2)
    avg_xy_dist = (cam1_xy_dist + cam2_xy_dist) / 2
    
    # Estimate pitch angle from height difference
    pitch_correction_rad = np.arctan2(height_diff, avg_xy_dist * 2)  # rough estimate
    pitch_correction_deg = np.degrees(pitch_correction_rad)
    
    print(f"\nPitch estimation from camera heights:")
    print(f"  Cam1 height: {cam1_height:.4f}, Cam2 height: {cam2_height:.4f}")
    print(f"  Height difference: {height_diff:.4f}")
    print(f"  Estimated pitch error (correction needed): {pitch_correction_deg:.1f}°")
    
    # Check angular separation of viewing directions
    z01_norm = cam1_z.flatten() / np.linalg.norm(cam1_z.flatten())
    z02_norm = cam2_z.flatten() / np.linalg.norm(cam2_z.flatten())
    angle_z_12 = np.degrees(np.arccos(np.clip(np.dot(z01_norm, z02_norm), -1, 1)))
    print(f"Angular separation between viewing directions: {angle_z_12:.1f}°")
    
    # Validate by checking consistency with direct cam1-cam2 pose estimation
    if validation_available:
        print("\nVALIDATION: Comparing direct cam1-cam2 pose with poses derived from cam0-cam1 and cam0-cam2")
        
        # IMPORTANT: Essential matrix gives poses up to unknown scale. 
        # Normalize t vectors to unit length for fair comparison
        t01_norm = t01 / np.linalg.norm(t01)
        t02_norm = t02 / np.linalg.norm(t02)
        t12_norm = t12 / np.linalg.norm(t12)
        
        # Compute expected R12 and t12 from cam0-centered poses
        R12_expected = R02 @ R01.T
        t12_expected_norm = (t02_norm - R02 @ R01.T @ t01_norm)
        t12_expected_norm = t12_expected_norm / np.linalg.norm(t12_expected_norm)
        
        # Compute angle difference between rotation matrices
        trace_val = np.clip((np.trace(R12.T @ R12_expected) - 1) / 2, -1, 1)
        angle_R12 = np.degrees(np.arccos(trace_val))
        print(f"  Angle between direct and derived R12: {angle_R12:.1f}°")
        
        # Check translation direction consistency (not magnitude, since scale is arbitrary)
        t12_dot = np.dot(t12_norm.flatten(), t12_expected_norm.flatten())
        angle_t12 = np.degrees(np.arccos(np.clip(t12_dot, -1, 1)))
        print(f"  Angle between direct and derived t12 directions: {angle_t12:.1f}°")
        
        if angle_R12 > 10 or angle_t12 > 10:
            print("  WARNING: Large inconsistency detected. Poses may not be reliable.")
    
    print("="*60 + "\n")

    # Build projection matrices
    P0 = K @ np.hstack((np.eye(3), np.zeros((3,1))))
    P1 = K @ np.hstack((R01, t01))
    P2 = K @ np.hstack((R02, t02))

    # Triangulate points that exist in pairs 0-1 and 0-2
    # Build map led->measurement lists
    led_ids = sorted(set(cam0.keys()) | set(cam1.keys()) | set(cam2.keys()))
    reconstructed = {}

    # Prebuild mapping from index->pixel for pairs using the same order arrays as used by recoverPose
    # We'll do triangulation only for observed pairs
    # 0-1 pair
    common01 = [i for i in led_ids if (cam0.get(i) is not None and cam1.get(i) is not None)]
    if len(common01) >= 2:
        pts0_01_arr = np.array([cam0[i] for i in common01], dtype=float)
        pts1_01_arr = np.array([cam1[i] for i in common01], dtype=float)
        X01 = triangulate_pair(K, np.eye(3), np.zeros((3,1)), pts0_01_arr, R01, t01, pts1_01_arr)
    else:
        X01 = np.empty((0,3))

    # 0-2 pair
    common02 = [i for i in led_ids if (cam0.get(i) is not None and cam2.get(i) is not None)]
    if len(common02) >= 2:
        pts0_02_arr = np.array([cam0[i] for i in common02], dtype=float)
        pts2_02_arr = np.array([cam2[i] for i in common02], dtype=float)
        X02 = triangulate_pair(K, np.eye(3), np.zeros((3,1)), pts0_02_arr, R02, t02, pts2_02_arr)
    else:
        X02 = np.empty((0,3))

    # 1-2 pair
    common12 = [i for i in led_ids if (cam1.get(i) is not None and cam2.get(i) is not None)]
    if len(common12) >= 2:
        pts1_12_arr = np.array([cam1[i] for i in common12], dtype=float)
        pts2_12_arr = np.array([cam2[i] for i in common12], dtype=float)
        X12 = triangulate_pair(K, R01, t01, pts1_12_arr, R02, t02, pts2_12_arr)
    else:
        X12 = np.empty((0,3))

    # Build a dictionary of reconstructions
    recon = {}
    # fill from pair 0-1
    for idx_i, lid in enumerate(common01):
        recon[lid] = X01[idx_i]
    # add/average from 0-2
    for idx_i, lid in enumerate(common02):
        if lid in recon:
            recon[lid] = 0.5 * (recon[lid] + X02[idx_i])
        else:
            recon[lid] = X02[idx_i]
    # add/average from 1-2
    for idx_i, lid in enumerate(common12):
        if lid in recon:
            recon[lid] = 0.5 * (recon[lid] + X12[idx_i])
        else:
            recon[lid] = X12[idx_i]

    # Points with only single-view observations cannot be triangulated; leave as None
    # Interpolate along each string if missing
    recon_interp = interpolate_along_strings(recon, total_leds=300)

    # Compute reprojection errors
    pts3 = np.array([recon_interp[i] if (recon_interp[i] is not None) else np.array([np.nan,np.nan,np.nan]) for i in range(300)])
    valid_idx = [i for i in range(300) if recon_interp[i] is not None]

    if len(valid_idx) == 0:
        print("No reconstructed points available.")
        return

    X_valid = np.array([recon_interp[i] for i in valid_idx], dtype=float)

    # Reprojection into cam0 (P0), cam1 (P1), cam2 (P2) where measurements exist
    def project_points(P, X):
        Xh = np.hstack((X, np.ones((X.shape[0],1)))).T
        p = (P @ Xh).T
        p = p / p[:,2:3]
        return p[:,:2]

    reproj0 = project_points(P0, X_valid)
    meas0 = np.array([cam0[i] if cam0.get(i) is not None else [np.nan,np.nan] for i in valid_idx], dtype=float)
    err0 = np.linalg.norm(reproj0 - meas0, axis=1)
    valid_err0 = err0[~np.isnan(meas0).any(axis=1)] if reproj0.size else np.array([])

    reproj1 = project_points(P1, X_valid)
    meas1 = np.array([cam1[i] if cam1.get(i) is not None else [np.nan,np.nan] for i in valid_idx], dtype=float)
    err1 = np.linalg.norm(reproj1 - meas1, axis=1)
    valid_err1 = err1[~np.isnan(meas1).any(axis=1)] if reproj1.size else np.array([])

    reproj2 = project_points(P2, X_valid)
    meas2 = np.array([cam2[i] if cam2.get(i) is not None else [np.nan,np.nan] for i in valid_idx], dtype=float)
    err2 = np.linalg.norm(reproj2 - meas2, axis=1)
    valid_err2 = err2[~np.isnan(meas2).any(axis=1)] if reproj2.size else np.array([])

    # Print stats
    def stats(arr):
        if len(arr)==0:
            return "N/A"
        return f"mean={np.mean(arr):.3f}px median={np.median(arr):.3f}px max={np.max(arr):.3f}px"
    print("Reprojection errors (pixels):")
    print(" Cam0:", stats(valid_err0))
    print(" Cam1:", stats(valid_err1))
    print(" Cam2:", stats(valid_err2))

    # Visualize
    xs, ys, zs, labels = [], [], [], []
    for i in range(300):
        p = recon_interp.get(i, None)
        if p is None:
            continue
        xs.append(float(p[0])); ys.append(float(p[1])); zs.append(float(p[2]))
        labels.append(str(i))

    # Create figure with LED points
    traces = [go.Scatter3d(x=xs, y=ys, z=zs, mode='markers+text',
                          marker=dict(size=3, color=list(range(len(xs))), colorscale='Viridis'),
                          text=labels, textposition='top center', name='LEDs')]

    # Add camera positions and viewing directions
    # Camera 0 (reference at origin)
    cam_positions = [
        (cam0_pos.flatten(), "Cam0", 'red'),
        (cam1_pos.flatten(), "Cam1", 'green'),
        (cam2_pos.flatten(), "Cam2", 'blue')
    ]
    
    # Camera position markers
    cam_pos_x = [p[0][0] for p in cam_positions]
    cam_pos_y = [p[0][1] for p in cam_positions]
    cam_pos_z = [p[0][2] for p in cam_positions]
    cam_labels = [p[1] for p in cam_positions]
    cam_colors = [p[2] for p in cam_positions]
    
    traces.append(go.Scatter3d(x=cam_pos_x, y=cam_pos_y, z=cam_pos_z, mode='markers+text',
                              marker=dict(size=10, color=cam_colors, symbol='diamond'),
                              text=cam_labels, textposition='top center', 
                              name='Camera positions'))
    
    # Add viewing direction vectors (arrows from camera along Z-axis)
    arrow_scale = 0.25  # scale factor for visibility
    cam_z_vectors = [
        (cam0_z.flatten(), cam0_pos.flatten()),
        (cam1_z.flatten(), cam1_pos.flatten()),
        (cam2_z.flatten(), cam2_pos.flatten())
    ]
    
    for i, (z_dir, pos) in enumerate(cam_z_vectors):
        z_norm = z_dir / np.linalg.norm(z_dir)
        end_point = pos + z_norm * arrow_scale
        traces.append(go.Scatter3d(x=[pos[0], end_point[0]], 
                                  y=[pos[1], end_point[1]], 
                                  z=[pos[2], end_point[2]],
                                  mode='lines',
                                  line=dict(color=cam_colors[i], width=4),
                                  name=f'Cam{i} view dir',
                                  showlegend=True))

    fig = go.Figure(data=traces)
    fig.update_layout(title="Reconstructed LEDs with Camera Positions and Viewing Directions",
                      scene=dict(aspectmode='data'), width=900, height=900)
    fig.show()

if __name__ == "__main__":
    main()
