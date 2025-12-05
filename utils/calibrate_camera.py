import numpy as np
import cv2 as cv
import sys
import os
 
# termination criteria
criteria = (cv.TERM_CRITERIA_EPS + cv.TERM_CRITERIA_MAX_ITER, 30, 0.001)
 
# prepare object points, like (0,0,0), (1,0,0), (2,0,0) ....,(6,5,0)
objp = np.zeros((4*6,3), np.float32)
objp[:,:2] = np.mgrid[0:6,0:4].T.reshape(-1,2)
 
# Arrays to store object points and image points from all the images.
objpoints = [] # 3d point in real world space
imgpoints = [] # 2d points in image plane.

# Get video file from command line argument
if len(sys.argv) < 2:
    print("Usage: python calibrate_camera.py <video_file.mov>")
    print("Example: python calibrate_camera.py calibration.mov")
    sys.exit(1)

video_file = sys.argv[1]

if not os.path.exists(video_file):
    print(f"Error: Video file '{video_file}' not found")
    sys.exit(1)

print(f"Opening video file: {video_file}")

# Open video file
cap = cv.VideoCapture(video_file)

if not cap.isOpened():
    print(f"Error: Could not open video file '{video_file}'")
    sys.exit(1)

total_frames = int(cap.get(cv.CAP_PROP_FRAME_COUNT))
print(f"Total frames in video: {total_frames}")

frame_count = 0
detected_count = 0

while True:
    ret, frame = cap.read()
    
    if not ret:
        break  # End of video
    
    frame_count += 1
    gray = cv.cvtColor(frame, cv.COLOR_BGR2GRAY)
    
    # Find the chess board corners
    ret, corners = cv.findChessboardCorners(gray, (6,4), None)
    
    # If found, add object points, image points (after refining them)
    if ret == True:
        objpoints.append(objp)
        detected_count += 1
        
        corners2 = cv.cornerSubPix(gray, corners, (11,11), (-1,-1), criteria)
        imgpoints.append(corners2)
        
        # Draw and display the corners
        cv.drawChessboardCorners(frame, (6,4), corners2, ret)
        
        # Display frame with detected corners
        status_text = f"Frame {frame_count}/{total_frames} - Detected {detected_count}"
        cv.putText(frame, status_text, (10, 30), cv.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        cv.imshow('Chessboard Detection', frame)
        cv.waitKey(100)  # Brief pause to see detection
    
    # Print progress every 30 frames
    if frame_count % 30 == 0:
        print(f"Processed {frame_count}/{total_frames} frames, detected {detected_count} chessboards")

cap.release()
cv.destroyAllWindows()

ret, mtx, dist, rvecs, tvecs = cv.calibrateCamera(objpoints, imgpoints, gray.shape[::-1], None, None)

# Print out the calibration results
print("Camera matrix:")
print(mtx)
print("\nDistortion coefficients:")
print(dist)
print("Rotation vectors:")
print(rvecs)
print("Translation vectors:")
print(tvecs)

print(f"\nProcessing complete!")
print(f"Total frames processed: {frame_count}")
print(f"Chessboards detected: {detected_count}")
print(f"Object points: {len(objpoints)}")
print(f"Image points: {len(imgpoints)}")
