"""Quick camera diagnostic script."""
import cv2
import sys

print("Testing camera access...")
print(f"OpenCV version: {cv2.__version__}")
print()

# Try different camera indices
for idx in range(5):
    print(f"Trying camera index {idx}...")
    cap = cv2.VideoCapture(idx)

    if cap.isOpened():
        print(f"  ✓ Camera {idx} opened successfully")

        # Try to read a frame
        ret, frame = cap.read()
        if ret:
            print(f"  ✓ Successfully captured frame: {frame.shape}")
            print(f"  ✓ Camera {idx} is WORKING!")
            cap.release()
            print(f"\n*** Use camera index {idx} in your application ***\n")
            sys.exit(0)
        else:
            print(f"  ✗ Could not read frame from camera {idx}")

        cap.release()
    else:
        print(f"  ✗ Camera {idx} not available")

print("\n❌ No working cameras found!")
print("\nPossible issues:")
print("1. Camera is being used by another application (Zoom, Teams, etc.)")
print("2. Camera permissions not granted to Terminal")
print("3. No camera connected")
print("\nFor macOS camera permissions:")
print("  System Preferences → Security & Privacy → Privacy → Camera")
print("  Make sure Terminal.app is checked")
