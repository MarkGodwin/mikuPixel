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
import glob
import csv
import re
import math
from pathlib import Path
import plotly.graph_objects as go
from scipy.interpolate import interp1d

# ---------------------------
# Parameters you can tweak
# ---------------------------
VIDEO_W = 1080        # video width in pixels (portrait)
VIDEO_H = 1920        # video height in pixels
EQUIV_F_MM = 58.0     # 24 mm equivalent (iPhone main 1x) - SET TO 60 FOR NOW, NEEDS CALIBRATION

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
            except (ValueError, IndexError):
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
        # offset led index by strand*100
        pts = {i + 100*strand: p for i,p in pts.items()}
        if view_id not in views:
            views[view_id] = {}
        # merge
        for k, v in pts.items():
            # If collision, later strand overwrites (shouldn't happen if indices are absolute)
            views[view_id][k] = v
    
    # Return list of dicts, one per camera, ordered by camera ID
    if not views:
        raise FileNotFoundError("No valid camera data found in CSV files.")
    
    cam_ids = sorted(views.keys())
    cams = [views[i] for i in cam_ids]
    print(f"Loaded {len(cams)} cameras (IDs: {cam_ids})")
    return cams, cam_ids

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
        # if good.sum() >= 2:
        #     f_x = interp1d(idx[good], xs[good], kind='linear', bounds_error=False, fill_value='extrapolate')
        #     f_y = interp1d(idx[good], ys[good], kind='linear', bounds_error=False, fill_value='extrapolate')
        #     f_z = interp1d(idx[good], zs[good], kind='linear', bounds_error=False, fill_value='extrapolate')
        #     for i in range(start,end):
        #         if np.isnan(pts[i,0]):
        #             pts[i,0] = float(f_x(i))
        #             pts[i,1] = float(f_y(i))
        #             pts[i,2] = float(f_z(i))
        # else:
        #     # not enough knowns: leave as NaN
        #     pass
    # return dict
    out = {}
    for i in range(total_leds):
        if np.any(np.isnan(pts[i])):
            out[i] = None
        else:
            out[i] = pts[i]
    return out

# ---------------------------
# Main pipeline
# ---------------------------
def main():
    print("Loading CSV views...")
    cams, cam_ids = collect_views_from_files("tree-*-*.csv")
    
    # Diagnostic: check coordinate ranges
    print("\nCoordinate ranges in CSV files:")
    for cam_idx, cam in enumerate(cams):
        if not cam:
            print(f"  Camera {cam_ids[cam_idx]}: empty")
            continue
        pts = np.array([p for p in cam.values() if p is not None])
        if len(pts) > 0:
            print(f"  Camera {cam_ids[cam_idx]}:")
            print(f"    X range: [{pts[:,0].min():.1f}, {pts[:,0].max():.1f}]")
            print(f"    Y range: [{pts[:,1].min():.1f}, {pts[:,1].max():.1f}]")
            print(f"    Expected range: [0, {VIDEO_W}] x [0, {VIDEO_H}]")
    print()

    # Build K from 24mm equivalent
    K = build_K_from_equiv_fov(EQUIV_F_MM, VIDEO_W, VIDEO_H)

    print("K:\n", K)
    print(f"Intrinsic parameters from {EQUIV_F_MM}mm equivalent:")
    fx, fy = K[0,0], K[1,1]
    hfov_deg = 2 * np.degrees(np.arctan(VIDEO_W / (2 * fx)))
    vfov_deg = 2 * np.degrees(np.arctan(VIDEO_H / (2 * fy)))
    print(f"  Horizontal FOV: {hfov_deg:.1f}°")
    print(f"  Vertical FOV: {vfov_deg:.1f}°")
    print()

    # Estimate poses for all camera pairs relative to camera 0
    print("Estimating poses relative to camera 0...")
    poses = {}  # poses[i] = (R0i, t0i)
    poses[cam_ids[0]] = (np.eye(3), np.zeros((3, 1)))  # Camera 0 at origin
    
    for i in range(1, len(cams)):
        cam_id = cam_ids[i]
        try:
            R, t, mask, pts_a, pts_b, mask_f = estimate_pose_between_views(cams[0], cams[i], K)
            poses[cam_id] = (R, t)
            print(f"  Estimated pose cam0->cam{cam_id}. Inliers: {int(mask.sum())}")
        except Exception as e:
            print(f"  Warning: Could not estimate pose cam0->cam{cam_id}: {e}")

    # Analyze and print camera positions
    print("\n" + "="*60)
    print("CAMERA POSITION ANALYSIS")
    print("="*60)
    
    # Store camera positions for later visualization
    cam_positions_dict = {}
    cam_z_dict = {}
    
    for cam_id in cam_ids:
        if cam_id == cam_ids[0]:
            # Reference camera at origin
            pos = np.array([0.0, 0.0, 0.0])
            z_dir = np.array([0.0, 0.0, 1.0])
            print(f"\nCamera {cam_id} (reference frame):")
        else:
            R, t = poses[cam_id]
            # Position in world coords: -R.T @ t
            pos = -R.T @ t
            # Looking direction (transform cam local Z to world): R.T @ [0,0,1]
            z_dir = R.T @ np.array([[0.0], [0.0], [1.0]])
            print(f"\nCamera {cam_id}:")
        
        cam_positions_dict[cam_id] = pos
        cam_z_dict[cam_id] = z_dir
        
        print(f"  Position: {pos.flatten() if isinstance(pos, np.ndarray) else pos}")
        print(f"  Looking direction (Z-axis): {z_dir.flatten() if isinstance(z_dir, np.ndarray) else z_dir}")
    
    print("="*60 + "\n")

    # Initialize per-pair reconstruction dictionary
    recon_by_pair = {}  # {(cam_i_id, cam_j_id): {led_id: 3d_point}}
    
    # Validate cam1-cam2 pose consistency
    if len(cam_ids) >= 3:
        print("POSE VALIDATION:")
        print("-" * 60)
        
        R01, t01 = poses[cam_ids[1]]
        R02, t02 = poses[cam_ids[2]]
        
        # Expected pose from chaining: cam1 -> cam0 -> cam2
        # R12 (cam1 to cam2) = R02 @ R01.T
        # t12 (cam1 to cam2) = t02 - R02 @ R01.T @ t01
        R12_expected = R02 @ R01.T
        t12_expected = t02 - R02 @ R01.T @ t01
        
        print(f"\nExpected R12 (from chain):")
        print(R12_expected)
        print(f"Expected t12 (from chain):")
        print(t12_expected.flatten())
        
        # Direct pose from cam1-cam2
        if (cam_ids[1], cam_ids[2]) in recon_by_pair:
            print(f"\nDirect cam{cam_ids[1]}-cam{cam_ids[2]} triangulation exists")
            print(f"Num points: {len(recon_by_pair[(cam_ids[1], cam_ids[2])])}")
        
        print("-" * 60 + "\n")

    # Build projection matrices for all cameras
    proj_matrices = {}
    proj_matrices[cam_ids[0]] = K @ np.hstack((np.eye(3), np.zeros((3,1))))
    
    for i in range(1, len(cams)):
        cam_id = cam_ids[i]
        R, t = poses[cam_id]
        proj_matrices[cam_id] = K @ np.hstack((R, t))

    # Triangulate points that exist in pairs
    # Build map led->measurement lists
    led_ids = sorted(set().union(*[set(cam.keys()) for cam in cams]))
    num_pairs = 0
    
    for i in range(len(cams)):
        for j in range(i + 1, len(cams)):
            cam_i_id = cam_ids[i]
            cam_j_id = cam_ids[j]
            
            # Find common points between cameras i and j
            common_ij = [k for k in led_ids if (cams[i].get(k) is not None and cams[j].get(k) is not None)]
            
            if len(common_ij) >= 2:
                pts_i_arr = np.array([cams[i][k] for k in common_ij], dtype=float)
                pts_j_arr = np.array([cams[j][k] for k in common_ij], dtype=float)
                
                # Get poses relative to cam0
                R_i, t_i = poses[cam_i_id]
                R_j, t_j = poses[cam_j_id]
                
                # For triangulation, we need cam_i at origin
                # Transform: R_j_in_i = R_j @ R_i.T, t_j_in_i = t_j - R_j @ R_i.T @ t_i
                R_j_in_i = R_j @ R_i.T
                t_j_in_i = t_j - R_j @ R_i.T @ t_i
                
                # Triangulate in cam_i's local frame
                Xij_in_i = triangulate_pair(K, np.eye(3), np.zeros((3, 1)), pts_i_arr, R_j_in_i, t_j_in_i, pts_j_arr)
                
                # Transform back to world frame (where cam0 is at origin)
                # World point = R_i.T @ (X_in_i) + (-R_i.T @ t_i)
                cam_i_world_pos = -R_i.T @ t_i
                Xij_world = (R_i.T @ Xij_in_i.T).T + cam_i_world_pos.flatten()
                
                # Store per-pair reconstruction
                pair_key = (cam_i_id, cam_j_id)
                recon_by_pair[pair_key] = {}
                for idx_k, led_id in enumerate(common_ij):
                    recon_by_pair[pair_key][led_id] = Xij_world[idx_k]
                
                num_pairs += 1
    
    # Count total unique points across all pairs
    all_led_ids = set()
    for pair_recon in recon_by_pair.values():
        all_led_ids.update(pair_recon.keys())
    
    print(f"Triangulated {num_pairs} camera pairs, {len(all_led_ids)} unique 3D points\n")

    if len(all_led_ids) == 0:
        print("No reconstructed points available.")
        return

    # Visualize - show each camera pair reconstruction in different color
    traces = []
    
    # Define colors for each pair
    pair_colors = ['red', 'green', 'blue', 'magenta', 'cyan', 'yellow', 'orange', 'purple', 'brown', 'pink']
    
    for pair_idx, (pair_key, recon_pair) in enumerate(sorted(recon_by_pair.items())):
        cam_i_id, cam_j_id = pair_key
        color = pair_colors[pair_idx % len(pair_colors)]
        
        xs_pair, ys_pair, zs_pair, labels_pair = [], [], [], []
        
        for led_id in sorted(recon_pair.keys()):
            p = recon_pair[led_id]
            xs_pair.append(float(p[0]))
            ys_pair.append(float(p[1]))
            zs_pair.append(float(p[2]))
            labels_pair.append(str(led_id))
        
        traces.append(go.Scatter3d(
            x=xs_pair, y=ys_pair, z=zs_pair, 
            mode='markers+text',
            marker=dict(size=4, color=color),
            text=labels_pair, 
            textposition='top center',
            name=f'Cam{cam_i_id}-Cam{cam_j_id}',
            showlegend=True
        ))
    
    # Create figure with per-pair LED points

    # Add camera positions and viewing directions
    # Generate distinct colors for cameras
    colors_list = ['red', 'green', 'blue', 'magenta', 'cyan', 'yellow', 'orange', 'purple']
    
    cam_positions_list = []
    cam_labels_list = []
    cam_colors_list = []
    
    for idx, cam_id in enumerate(cam_ids):
        pos = cam_positions_dict[cam_id]
        pos_flat = pos.flatten() if isinstance(pos, np.ndarray) else pos
        color = colors_list[idx % len(colors_list)]
        
        cam_positions_list.append(pos_flat)
        cam_labels_list.append(f"Cam{cam_id}")
        cam_colors_list.append(color)
    
    # Camera position markers
    cam_pos_x = [p[0] for p in cam_positions_list]
    cam_pos_y = [p[1] for p in cam_positions_list]
    cam_pos_z = [p[2] for p in cam_positions_list]
    
    traces.append(go.Scatter3d(x=cam_pos_x, y=cam_pos_y, z=cam_pos_z, mode='markers+text',
                              marker=dict(size=10, color=cam_colors_list, symbol='diamond'),
                              text=cam_labels_list, textposition='top center', 
                              name='Camera positions'))
    
    # Add viewing direction vectors (arrows from camera along Z-axis)
    arrow_scale = 0.25  # scale factor for visibility
    
    for idx, cam_id in enumerate(cam_ids):
        pos = cam_positions_dict[cam_id]
        pos_flat = pos.flatten() if isinstance(pos, np.ndarray) else pos
        z_dir = cam_z_dict[cam_id]
        z_flat = z_dir.flatten() if isinstance(z_dir, np.ndarray) else z_dir
        
        z_norm = z_flat / np.linalg.norm(z_flat)
        end_point = pos_flat + z_norm * arrow_scale
        color = cam_colors_list[idx]
        
        traces.append(go.Scatter3d(x=[pos_flat[0], end_point[0]], 
                                  y=[pos_flat[1], end_point[1]], 
                                  z=[pos_flat[2], end_point[2]],
                                  mode='lines',
                                  line=dict(color=color, width=4),
                                  name=f'Cam{cam_id} view dir',
                                  showlegend=True))

    fig = go.Figure(data=traces)
    fig.update_layout(title="Reconstructed LEDs with Camera Positions and Viewing Directions",
                      scene=dict(aspectmode='data'), width=1280, height=1280)
    fig.show()

if __name__ == "__main__":
    main()
