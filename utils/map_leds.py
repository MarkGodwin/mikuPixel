import cv2
import numpy as np
import csv
import sys


# -------------------------------------------------------------
# Utility: find brightest pixel
# -------------------------------------------------------------
def find_brightest_point(gray, threshold=40):
    min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(gray)
    if max_val < threshold:
        return None
    return (max_loc[0], max_loc[1], max_val)


# -------------------------------------------------------------
# Phase 1: interactive start-frame selector
# -------------------------------------------------------------
def choose_start_frame(video_path):
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print("Error opening video")
        sys.exit(1)

    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    idx = 0

    print("\n=== START FRAME SELECTION ===")
    print("Left/Right arrows = move 1 frame")
    print("Shift+Left/Right = move 10 frames")
    print("Enter = confirm")
    print("Q = quit\n")

    while True:
        # Seek
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ret, frame = cap.read()
        if not ret:
            continue

        display = frame.copy()
        cv2.putText(display, f"Frame {idx}/{total-1}", (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)

        cv2.imshow("Select Start Frame", display)
        key = cv2.waitKey(0)

        if key == ord('q'):
            sys.exit(0)

        if key == 13:  # Enter
            cv2.destroyWindow("Select Start Frame")
            cap.release()
            return idx

        # Arrow keys
        if key == 81:      # ←
            idx = max(0, idx - 1)
        elif key == 83:    # →
            idx = min(total - 1, idx + 1)

        # Shift+arrow keys (OpenCV sends 224 prefix sometimes)
        elif key == 224:
            key2 = cv2.waitKey(0)
            if key2 == 75:      # shift-left
                idx = max(0, idx - 10)
            elif key2 == 77:    # shift-right
                idx = min(total - 1, idx + 10)


# -------------------------------------------------------------
# Phase 2: interactive LED-point editing UI
# -------------------------------------------------------------
def edit_led_point(frame, suggested_point, led_index):
    window = "Edit LED Position"
    point = suggested_point
    invisible = False

    def on_mouse(event, x, y, flags, param):
        nonlocal point
        if event == cv2.EVENT_LBUTTONDOWN:
            point = (x, y, 255)

    cv2.namedWindow(window)
    cv2.setMouseCallback(window, on_mouse)

    print(f"\nLED {led_index} — editing:")
    print("  Click = set manual location")
    print("  A = accept auto")
    print("  S = accept manual")
    print("  N = mark invisible")
    print("  ESC = accept auto\n")

    while True:
        disp = frame.copy()
        if point is not None:
            cv2.circle(disp, (point[0], point[1]), 6, (0, 255, 255), 2)

        cv2.putText(disp, f"LED {led_index}", (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 0), 2)

        cv2.imshow(window, disp)
        key = cv2.waitKey(10)

        if key == ord('a'):     # accept automatic
            cv2.destroyWindow(window)
            return point[:2]

        if key == ord('s'):     # accept manual
            cv2.destroyWindow(window)
            return point[:2]

        if key == ord('n'):     # invisible
            cv2.destroyWindow(window)
            return None

        if key == 27:           # ESC → accept auto
            cv2.destroyWindow(window)
            return point[:2]


# -------------------------------------------------------------
# Phase 3: streaming LED processing with seeking
# -------------------------------------------------------------
def process_video(video_path, output_csv, num_leds, led_on_ms=240, threshold=40):
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print("Could not open video")
        sys.exit(1)

    fps = cap.get(cv2.CAP_PROP_FPS)
    ms_per_frame = 1000.0 / fps
    frames_per_led = int(round(led_on_ms / ms_per_frame))

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    print("FPS:", fps)
    print("Frames per LED:", frames_per_led)
    print("Total frames:", total_frames)

    # ---------------------------------------------------------
    # Step 1: choose starting frame interactively
    # ---------------------------------------------------------
    start_index = choose_start_frame(video_path)
    print("Start frame:", start_index)

    results = []

    # ---------------------------------------------------------
    # Step 2: process LED-by-LED
    # ---------------------------------------------------------
    for led in range(num_leds):
        fstart = start_index + led * frames_per_led
        fend = fstart + frames_per_led

        if fstart >= total_frames:
            break

        brightest = None
        best_frame_num = None

        # -----------------------------------------------------
        # Scan frames for brightest pixel
        # -----------------------------------------------------
        for fi in range(fstart, min(fend, total_frames)):
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ret, frame = cap.read()
            if not ret:
                continue

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            p = find_brightest_point(gray, threshold)

            if p and (brightest is None or p[2] > brightest[2]):
                brightest = p
                best_frame_num = fi

        # If nothing detected
        if brightest is None:
            print(f"LED {led}: auto detection failed → manual mode")
            # Show first frame of interval
            cap.set(cv2.CAP_PROP_POS_FRAMES, fstart)
            _, frame0 = cap.read()
            final = edit_led_point(frame0, None, led)
            if final is None:
                results.append([led, -1, -1])
            else:
                results.append([led, final[0], final[1]])
            continue

        # -----------------------------------------------------
        # Human confirmation & correction
        # -----------------------------------------------------
        cap.set(cv2.CAP_PROP_POS_FRAMES, best_frame_num)
        _, frame_best = cap.read()

        sugg = (brightest[0], brightest[1], brightest[2])
        final = edit_led_point(frame_best, sugg, led)

        if final is None:
            results.append([led, -1, -1])
        else:
            results.append([led, final[0], final[1]])

    cap.release()

    # ---------------------------------------------------------
    # Save results
    # ---------------------------------------------------------
    with open(output_csv, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["led_index", "x", "y"])
        writer.writerows(results)

    print("\nDone. Saved:", output_csv)


# -------------------------------------------------------------
# Entry point
# -------------------------------------------------------------
if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("Usage: python map_leds.py video.mp4 output.csv num_leds")
        sys.exit(1)

    process_video(sys.argv[1], sys.argv[2], int(sys.argv[3]))
