import cv2
import numpy as np
import csv
import sys

def find_brightest_point(gray, threshold=40):
    min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(gray)
    if max_val < threshold:
        return None
    return (max_loc[0], max_loc[1], max_val)



def find_brightest_centroid(frame, threshold=200, min_blob_area=10):

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    _, thresh = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY)
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    max_area = 0
    best_centroid = None
    best_contour = None

    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area >= min_blob_area and area > max_area:
            M = cv2.moments(cnt)
            if M["m00"] != 0:
                cx = int(M["m10"] / M["m00"])
                cy = int(M["m01"] / M["m00"])
                best_centroid = (cx, cy)
                best_contour = cnt
                max_area = area

    return (best_centroid, best_contour, max_area)  # None if no valid blob found


# ===================================================================
# PHASE 1 — INTERACTIVE START-FRAME PICKER WITH SLIDER
# ===================================================================
def choose_start_frame(video_path):
    cap = cv2.VideoCapture(video_path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    window = "Select Start Frame"
    cv2.namedWindow(window)

    frame_index = 0

    # Trackbar callback updates frame_index
    def on_trackbar(pos):
        nonlocal frame_index
        frame_index = pos

    cv2.createTrackbar("Frame", window, 0, total - 1, on_trackbar)

    print("\n=== START FRAME SELECTION ===")
    print("Scrub slider = move around")
    print("Left/Right arrows = fine adjust")
    print("Enter = confirm")
    print("Q = quit\n")

    while True:
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
        ret, frame = cap.read()
        if not ret:
            continue

        disp = frame.copy()
        cv2.putText(disp, f"Frame {frame_index}/{total-1}", (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)

        cv2.imshow(window, disp)

        key = cv2.waitKey(20)

        if key == ord('q'):
            sys.exit(0)

        if key == 13:  # ENTER
            cv2.destroyWindow(window)
            cap.release()
            return frame_index

        # Manual fine control
        if key == 81:  # left arrow
            frame_index = max(0, frame_index - 1)
            cv2.setTrackbarPos("Frame", window, frame_index)
        elif key == 83:  # right arrow
            frame_index = min(total - 1, frame_index + 1)
            cv2.setTrackbarPos("Frame", window, frame_index)


# ===================================================================
# PHASE 2 — PERSISTENT WINDOW FOR LED EDITING
# ===================================================================
class LEDWindow:
    def __init__(self):
        self.window = "Edit LED"
        self.point = None
        self.new_click = False

        cv2.namedWindow(self.window)

        def on_mouse(event, x, y, flags, param):
            if event == cv2.EVENT_LBUTTONDOWN:
                self.point = (x, y)
                self.new_click = True

        cv2.setMouseCallback(self.window, on_mouse)

    def edit(self, frame, suggested_point, contour, led_index, frame_index):
        """Keep same window; just update point and frame each time."""
        self.point = (suggested_point[0], suggested_point[1]) if suggested_point else None
        self.new_click = False

        print(f"\nLED {led_index} — editing:")
        print("  Click to set manual point")
        print("  A = accept")
        print("  R = reset to auto")
        print("  B = go back one LED")
        print("  N = invisible")

        while True:
            disp = frame.copy()

            # Draw current point
            if contour is not None:
                cv2.drawContours(disp, [contour], -1, (0, 255, 0), 1)
            if self.point is not None:
                cv2.circle(disp, self.point, 6, (255, 0, 255), 2)

            cv2.putText(disp, f"LED {led_index}", (20, 40),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 0), 2)
            cv2.putText(disp, f"Frame {frame_index}", (20, 60),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)

            cv2.imshow(self.window, disp)

            key = cv2.waitKey(10)

            if key == ord('a'):  # accept
                return self.point
            
            if key == ord('r'):  # reset to auto
                if suggested_point is not None:
                    self.point = (suggested_point[0], suggested_point[1])
                else:
                    self.point = None
            if key == ord('n'):  # invisible
                return None
            
            if key == ord('b'):  # go back one LED
                return (-1000, -1000)

            if key == 27:  # ESC
                return self.point


# ===================================================================
# MAIN LED PROCESSING LOOP
# ===================================================================
def process_video(video_path, output_csv, num_leds, led_on_ms=240, threshold=245):

    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS)
    print("FPS:", fps)
    ms_per_frame = 1000.0 / fps
    frames_per_led = (led_on_ms / ms_per_frame)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    start_index = choose_start_frame(video_path)
    print("Start frame:", start_index)
    print("Frames per LED:", frames_per_led)

    editor = LEDWindow()
    results = []

    led = 0
    while led < num_leds:
        fstart = int(start_index + ((led * frames_per_led ))) + 2
        fend = min(int(fstart + frames_per_led) - 4, total_frames)

        best_area = None
        best_point = None
        best_contour = None
        best_frame = None
        best_frame_index = -1

        # Scan relevant frames for LED peak
        for fi in range(fstart, fend):
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ret, frame = cap.read()
            if not ret:
                continue

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            #p = find_brightest_point(gray, threshold)
            p, contour, area = find_brightest_centroid(frame, threshold=threshold, min_blob_area=8)

            if p and (best_area is None or area > best_area):
                best_point = p
                best_contour = contour
                best_area = area
                best_frame = frame.copy()
                best_frame_index = fi

        # If nothing detected — show first frame for manual placement
        if best_point is None:
            cap.set(cv2.CAP_PROP_POS_FRAMES, fstart + 2)
            _, frame0 = cap.read()
            final = editor.edit(frame0, None, None, led, fstart)
        else:
            final = editor.edit(best_frame, (best_point[0], best_point[1]), best_contour, led, best_frame_index)

        if final == (-1000, -1000):
            # Go back one LED
            if len(results) > 0:
                results.pop()
                led -= 1
            continue

        if final is None:
            results.append([led, -1, -1])
        else:
            results.append([led, final[0], final[1]])

        led += 1

    cap.release()

    # Save CSV
    with open(output_csv, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["led_index", "x", "y"])
        writer.writerows(results)

    print("\nDone. Saved:", output_csv)


# ===================================================================
# ENTRY
# ===================================================================
if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("Usage: python map_leds.py video.mp4 output.csv num_leds")
        sys.exit(1)

    process_video(sys.argv[1], sys.argv[2], int(sys.argv[3]))
