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
EQUIV_F_MM = 56.56    # 24 mm equivalent (iPhone main 1x) - SET TO 60 FOR NOW, NEEDS CALIBRATION

# RANSAC params for essential matrix
RANSAC_THRESH = 1.0   # pixels
RANSAC_CONF = 0.999

# Tilt correction: rotation around X-axis in degrees to make tree vertical
# Set to 0 if no tilt correction needed (for future images with no camera tilt)
TILT_CORRECTION_DEG = 90.0

# Camera distortion coefficients (from calibrate_camera.py)
# Format: [k1, k2, p1, p2, k3] where k* are radial distortion and p* are tangential
DISTORTION_COEFFS = np.array([0.0, 0.0, 0.0, 0.0, 0.0], dtype=float)  # Replace with actual values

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
    

    K = np.array([[1.66426938e+03, 0.00000000e+00, 5.48494196e+02],
                [0.00000000e+00, 1.66938568e+03, 9.58265889e+02],
                [0.00000000e+00, 0.00000000e+00, 1.00000000e+00]])

    return K

# def apply_tilt_correction(points_dict, tilt_deg):
#     """
#     Rotate points around X-axis to correct for camera tilt.
    
#     Args:
#         points_dict: dict of led_id -> (x, y, z)
#         tilt_deg: rotation angle in degrees (positive rotates around +X axis)
    
#     Returns:
#         dict of led_id -> rotated (x, y, z)
#     """
#     if tilt_deg == 0:
#         return points_dict
    
#     # Create rotation matrix around X-axis
#     angle_rad = np.radians(tilt_deg)
#     cos_a = np.cos(angle_rad)
#     sin_a = np.sin(angle_rad)
    
#     R_x = np.array([[1.0, 0.0, 0.0],
#                     [0.0, cos_a, -sin_a],
#                     [0.0, sin_a, cos_a]], dtype=float)
    
#     # Apply rotation to all points
#     rotated = {}
#     for led_id, pt in points_dict.items():
#         if pt is not None:
#             rotated[led_id] = (R_x @ pt).astype(float)
#         else:
#             rotated[led_id] = pt
    
#     return rotated

def undistort_points(points_dict, K, distortion_coeffs):
    """
    Undistort image points using camera distortion coefficients.
    
    Args:
        points_dict: dict of led_id -> (x, y) or None
        K: camera intrinsic matrix (3x3)
        distortion_coeffs: distortion coefficients [k1, k2, p1, p2, k3]
    
    Returns:
        dict of led_id -> undistorted (x, y) or None
    """
    undistorted = {}
    
    for led_id, pt in points_dict.items():
        if pt is None:
            undistorted[led_id] = None
        else:
            # Reshape for undistortPoints (needs Nx1x2 format)
            pt_reshaped = pt.reshape(1, 1, 2).astype(np.float32)
            # Undistort the point
            pt_undist = cv2.undistortPoints(pt_reshaped, K, distortion_coeffs, P=K)
            undistorted[led_id] = pt_undist[0, 0].astype(np.float32)
    
    return undistorted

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

def collect_views_from_files(pattern="tree-*-*.csv", K=None, distortion_coeffs=None):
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
        
        # Apply undistortion if coefficients are provided
        if K is not None and distortion_coeffs is not None:
            pts = undistort_points(pts, K, distortion_coeffs)
        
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

def convert_pose_to_world(R_prev, C_prev, R_rel, t_rel):
    R_new = R_rel @ R_prev
    C_new = C_prev - R_new.T @ t_rel
    return R_new, C_new

# ---------------------------
# Triangulate with two views and return Nx3 points in world coords
# ---------------------------
def triangulate_pair(K, R1, t1, pts1, R2, t2, pts2):
    # Build projection matrices P = K * [R|t]
    P1 = K @ np.hstack((R1, t1))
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
# Select best points from multiple triangulations with interpolation
# ---------------------------
def select_best_points_with_interpolation(recon_by_pair, all_led_ids, total_leds=300):
    """
    For each LED, select the best triangulation from available pairs.
    For missing LEDs, interpolate and extrapolate within each string (0-99, 100-199, 200-299).
    
    Strategy: Use median of available triangulations (robust to outliers).
    Uses scipy.interpolate.interp1d with extrapolation for smooth reconstruction.
    """
    
    # Collect all triangulations for each LED
    led_triangulations = {}
    for led_id in all_led_ids:
        led_triangulations[led_id] = []
        for pair_recon in recon_by_pair.values():
            if led_id in pair_recon:
                led_triangulations[led_id].append(pair_recon[led_id])
    
    # Select best point for each LED (median of available triangulations)
    best_points_raw = {}
    for led_id in sorted(all_led_ids):
        candidates = led_triangulations[led_id]
        if len(candidates) > 0:
            # Use median of all triangulations as robust estimate
            candidates_arr = np.array(candidates)
            best_points_raw[led_id] = np.median(candidates_arr, axis=0)
    
    # Interpolate and extrapolate for each string
    best_points = {}
    for string_idx in range(3):
        start_id = string_idx * 100
        end_id = start_id + 100
        
        # Build array with NaN for missing points
        pts = np.full((end_id - start_id, 3), np.nan)
        available_indices = []
        available_pts = []
        
        for local_idx in range(end_id - start_id):
            global_id = start_id + local_idx
            if global_id in best_points_raw:
                pts[local_idx] = best_points_raw[global_id]
                available_indices.append(local_idx)
                available_pts.append(best_points_raw[global_id])
        
        # If we have at least 2 points, interpolate/extrapolate for all
        if len(available_indices) >= 2:
            available_indices = np.array(available_indices)
            available_pts = np.array(available_pts)
            
            # Interpolate and extrapolate for x, y, z separately
            idx_all = np.arange(end_id - start_id)
            
            for dim in range(3):  # x, y, z
                f_interp = interp1d(available_indices, available_pts[:, dim], 
                                   kind='linear', bounds_error=False, fill_value='extrapolate')
                pts[:, dim] = f_interp(idx_all)
        
        # Store interpolated points
        for local_idx in range(end_id - start_id):
            global_id = start_id + local_idx
            if not np.any(np.isnan(pts[local_idx])):
                best_points[global_id] = pts[local_idx]
    
    return best_points

# ---------------------------
# Main pipeline
# ---------------------------
def main():
    print("Loading CSV views...")
    
    # Build K matrix
    K = build_K_from_equiv_fov(EQUIV_F_MM, VIDEO_W, VIDEO_H)
    
    # Load and undistort points
    cams, cam_ids = collect_views_from_files("tree-*-*.csv", K=K, distortion_coeffs=DISTORTION_COEFFS)
    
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

    # # Apply tilt correction to all camera poses if needed
    # if TILT_CORRECTION_DEG != 0:
    #     print(f"\nApplying tilt correction: {TILT_CORRECTION_DEG}° rotation around X-axis at world origin")
    #     angle_rad = np.radians(TILT_CORRECTION_DEG)
    #     cos_a = np.cos(angle_rad)
    #     sin_a = np.sin(angle_rad)
    #     R_x = np.array([[1.0, 0.0, 0.0],
    #                     [0.0, cos_a, -sin_a],
    #                     [0.0, sin_a, cos_a]], dtype=float)
        
    # #     for cam_id in poses.keys():
    #     R, t = poses[0]
            
    #     R_corrected = R @ R_x.T
    #     t_corrected = R_x @ t
            
    #     poses[0] = (R_corrected, t_corrected)

    #validate_poses(poses)

    # Analyze and print camera positions
    print("\n" + "="*60)
    print("CAMERA POSITION ANALYSIS")
    print("="*60)
    
    # Store camera positions for later visualization
    cam_positions_dict = {}
    cam_z_dict = {}
    
    for cam_id in cam_ids:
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

    # Triangulate points that exist in pairs
    # Build map led->measurement lists
    led_ids = sorted(set().union(*[set(cam.keys()) for cam in cams]))
    num_pairs = 0
    
    # Initialize per-pair reconstruction dictionary
    recon_by_pair = {}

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
               
                # Triangulate in cam_i's local frame
                Xij_world = triangulate_pair(K, R_i, t_i, pts_i_arr, R_j, t_j, pts_j_arr)
                
               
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

    # Select best points from multiple triangulations and interpolate missing
    best_points = select_best_points_with_interpolation(recon_by_pair, all_led_ids)
    print(f"Selected best points: {len(best_points)} total points (including interpolated)")
    
    # Visualize - show best points and individual camera pair reconstructions
    traces = []
    
    # Add per-pair reconstructions (semi-transparent for comparison)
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
            mode='markers',
            marker=dict(size=3, color=color, opacity=0.5),
            name=f'Cam{cam_i_id}-Cam{cam_j_id}',
            showlegend=True
        ))
    
    # Add best selected points (larger, opaque, white)
    xs, ys, zs, labels = [], [], [], []
    for led_id in sorted(best_points.keys()):
        p = best_points[led_id]
        xs.append(float(p[0]))
        ys.append(float(p[1]))
        zs.append(float(p[2]))
        labels.append(str(led_id))
    
    traces.append(go.Scatter3d(
        x=xs, y=ys, z=zs, 
        mode='markers+text',
        marker=dict(size=6, color='white', opacity=1.0),
        text=labels, 
        textposition='top center',
        name='Best Points (Median)',
        showlegend=True
    ))

    
    # Create figure with best LED points and per-pair source data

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
    arrow_scale = 0.2  # scale factor for visibility
    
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
    
    # Output best points to CSV
    output_csv = "reconstructed_leds.csv"
    with open(output_csv, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['led_id', 'x', 'y', 'z'])
        for led_id in sorted(best_points.keys()):
            p = best_points[led_id]
            writer.writerow([led_id, f"{p[0]:.6f}", f"{p[1]:.6f}", f"{p[2]:.6f}"])
    print(f"Wrote {len(best_points)} best points to {output_csv}")

if __name__ == "__main__":
    main()
