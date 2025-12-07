#!/usr/bin/env python3
"""
guess_camera_intrinsics.py

Performs binary search to find the optimal EQUIV_F_MM by comparing pose consistency.

The idea: for a given focal length, compute:
  1. Pose from cam0->cam1 and cam0->cam2 (chain: cam0 -> cam1 -> cam2)
  2. Pose directly from cam0->cam2

Transform both poses to a common frame and compare them. The best focal length
minimizes the difference between these two estimates of the cam0->cam2 pose.
"""

import numpy as np
import cv2
import glob
import csv
import re
from pathlib import Path

# RANSAC params for essential matrix
RANSAC_THRESH = 1.0
RANSAC_CONF = 0.999

VIDEO_W = 1080
VIDEO_H = 1920

def build_K_from_equiv_fov(equiv_f_mm, img_w, img_h):
    """Build camera intrinsic matrix from equivalent focal length."""
    full_frame_width_mm = 36.0
    f_pixels = (equiv_f_mm / full_frame_width_mm) * img_w
    
    fx = f_pixels
    fy = f_pixels
    cx = img_w / 2.0
    cy = img_h / 2.0
    
    K = np.array([[fx, 0.0, cx],
                  [0.0, fy, cy],
                  [0.0, 0.0, 1.0]], dtype=float)
    return K

def load_csv_file(path):
    """Load a CSV file containing rows: led_index, x, y"""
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
    """Load camera views from CSV files."""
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
        view_id = cam
        pts = load_csv_file(fn)
        # offset led index by strand*100
        pts = {i + 100*strand: p for i, p in pts.items()}
        if view_id not in views:
            views[view_id] = {}
        # merge
        for k, v in pts.items():
            views[view_id][k] = v
    
    if not views:
        raise FileNotFoundError("No valid camera data found in CSV files.")
    
    cam_ids = sorted(views.keys())
    cams = [views[i] for i in cam_ids]
    print(f"Loaded {len(cams)} cameras (IDs: {cam_ids})")
    return cams, cam_ids

def estimate_pose_between_views(ptsA_dict, ptsB_dict, K):
    """Estimate pose between two camera views using essential matrix."""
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
        raise RuntimeError(f"Not enough correspondences: need >=8, got {len(ptsA)}")
    
    E, mask = cv2.findEssentialMat(ptsA, ptsB, K, method=cv2.RANSAC,
                                   prob=RANSAC_CONF, threshold=RANSAC_THRESH)
    if E is None:
        raise RuntimeError("Essential matrix computation failed")
    
    _, R, t, mask_pose = cv2.recoverPose(E, ptsA, ptsB, K)
    return R, t

def pose_consistency_error(R_chain, t_chain, R_direct, t_direct):
    """
    Compute error between two pose estimates.
    
    Args:
        R_chain, t_chain: pose from chained estimation (cam0->cam1->cam2)
        R_direct, t_direct: pose from direct estimation (cam0->cam2)
    
    Returns:
        error: combined rotation and translation error
    """
    # Rotation error: angle between the two rotation matrices
    # Using: angle = arccos((trace(R1.T @ R2) - 1) / 2)
    R_rel = R_direct @ R_chain.T
    trace = np.trace(R_rel)
    cos_angle = np.clip((trace - 1) / 2, -1, 1)
    rot_angle_rad = np.arccos(cos_angle)
    rot_error_deg = np.degrees(rot_angle_rad)
    
    # Translation error: normalized difference
    t_chain_norm = t_chain / (np.linalg.norm(t_chain) + 1e-8)
    t_direct_norm = t_direct / (np.linalg.norm(t_direct) + 1e-8)
    trans_error = np.linalg.norm(t_direct_norm - t_chain_norm)
    
    # Combined error (weighted equally for now)
    total_error = rot_error_deg + trans_error * 100  # Scale translation error
    
    return total_error, rot_error_deg, trans_error

def evaluate_focal_length(equiv_f_mm, cams, cam_ids):
    """
    Evaluate how good a focal length is by checking pose consistency.
    
    Returns:
        error: lower is better
    """
    K = build_K_from_equiv_fov(equiv_f_mm, VIDEO_W, VIDEO_H)
    
    try:
        # Estimate poses: cam0 -> cam1, cam0 -> cam2, cam1 -> cam2
        R01, t01 = estimate_pose_between_views(cams[0], cams[1], K)
        R02_direct, t02_direct = estimate_pose_between_views(cams[0], cams[2], K)
        R12, t12 = estimate_pose_between_views(cams[1], cams[2], K)
        
        # Chain: cam0 -> cam2 via cam1
        # R02_chain = R02 @ R01.T... wait, that's wrong
        # Actually: if R01 is cam0->cam1 transform, and R12 is cam1->cam2 transform,
        # then R02 = R12 @ R01 (compose the transforms)
        # Translation: t02 = t12 + R12 @ t01
        R02_chain = R12 @ R01
        t02_chain = t12 + R12 @ t01
        
        # Compare R02_chain vs R02_direct
        error, rot_err, trans_err = pose_consistency_error(R02_chain, t02_chain, 
                                                           R02_direct, t02_direct)
        
        return error, rot_err, trans_err
    
    except Exception as e:
        print(f"  Error with f={equiv_f_mm:.2f}: {e}")
        return float('inf'), float('inf'), float('inf')

def binary_search_focal_length(cams, cam_ids, initial_f=60.0, 
                               f_min=20.0, f_max=150.0, max_iterations=20):
    """
    Binary search for the optimal focal length.
    
    Args:
        cams: list of camera view dicts
        cam_ids: list of camera IDs
        initial_f: starting focal length guess
        f_min, f_max: search bounds
        max_iterations: max iterations of binary search
    
    Returns:
        best_f, best_error, history
    """
    history = []
    
    print(f"\nBinary search for optimal EQUIV_F_MM (range: {f_min:.1f} - {f_max:.1f})\n")
    print(f"{'Iteration':<10} {'f_mm':<10} {'Error':<12} {'Rot Err (°)':<15} {'Trans Err':<12}")
    print("-" * 60)
    
    for iteration in range(max_iterations):
        f_mid = (f_min + f_max) / 2.0
        error, rot_err, trans_err = evaluate_focal_length(f_mid, cams, cam_ids)
        
        history.append({
            'f': f_mid,
            'error': error,
            'rot_err': rot_err,
            'trans_err': trans_err
        })
        
        print(f"{iteration:<10} {f_mid:<10.2f} {error:<12.6f} {rot_err:<15.2f} {trans_err:<12.6f}")
        
        if error == float('inf'):
            print("  Search failed, cannot evaluate focal length")
            break
        
        # Try slightly different values to determine search direction
        error_lower, _, _ = evaluate_focal_length(f_mid - 0.5, cams, cam_ids)
        error_higher, _, _ = evaluate_focal_length(f_mid + 0.5, cams, cam_ids)
        
        # If lower error is at lower f, search lower half; otherwise search upper half
        if error_lower < error_higher:
            f_max = f_mid
        else:
            f_min = f_mid
        
        # Check convergence
        if f_max - f_min < 0.1:
            print(f"\nConverged after {iteration + 1} iterations")
            break
    
    # Find best result
    best_idx = np.argmin([h['error'] for h in history])
    best_f = history[best_idx]['f']
    best_error = history[best_idx]['error']
    
    print(f"\n{'='*60}")
    print(f"Best focal length: {best_f:.2f} mm (equiv)")
    print(f"Best error: {best_error:.6f}")
    print(f"Rotation error: {history[best_idx]['rot_err']:.2f}°")
    print(f"Translation error: {history[best_idx]['trans_err']:.6f}")
    print(f"{'='*60}\n")
    
    return best_f, best_error, history

if __name__ == "__main__":
    print("Loading camera views...")
    cams, cam_ids = collect_views_from_files("tree-*-*.csv")
    
    if len(cams) < 3:
        print(f"Error: Need at least 3 cameras, got {len(cams)}")
        exit(1)
    
    # Binary search for optimal focal length
    best_f, best_error, history = binary_search_focal_length(cams, cam_ids, 
                                                             initial_f=60.0,
                                                             f_min=20.0, 
                                                             f_max=150.0)
    
    print(f"\nRecommendation: Set EQUIV_F_MM = {best_f:.2f} in reconstruct_pose.py")
