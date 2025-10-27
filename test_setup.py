"""Test script to verify configuration and dependencies."""
import sys


def test_imports():
    """Test that all required packages can be imported."""
    print("Testing package imports...")
    packages = {
        'cv2': 'opencv-python',
        'b2sdk': 'b2sdk',
        'pixeltable': 'pixeltable',
        'streamlit': 'streamlit',
        'dotenv': 'python-dotenv',
        'pandas': 'pandas',
        'PIL': 'Pillow',
        'openai': 'openai'
    }

    failed = []
    for module, package in packages.items():
        try:
            __import__(module)
            print(f"  ✓ {package}")
        except ImportError:
            print(f"  ✗ {package} - MISSING")
            failed.append(package)

    if failed:
        print(f"\n❌ Missing packages: {', '.join(failed)}")
        print("Run: pip install -r requirements.txt")
        return False
    else:
        print("\n✓ All packages installed")
        return True


def test_config():
    """Test configuration file."""
    print("\nTesting configuration...")
    try:
        from config import Config
        Config.validate()
        print("  ✓ Configuration valid")
        print(f"  - B2 Bucket: {Config.B2_BUCKET_NAME}")
        print(f"  - Capture interval: {Config.CAPTURE_INTERVAL}s")
        print(f"  - Snapshot interval: {Config.SNAPSHOT_INTERVAL}s")
        return True
    except Exception as e:
        print(f"  ✗ Configuration error: {e}")
        print("\nMake sure you:")
        print("  1. Copy .env.example to .env")
        print("  2. Fill in your B2 credentials")
        print("  3. Fill in your OpenAI API key")
        return False


def test_webcam():
    """Test webcam access."""
    print("\nTesting webcam...")
    try:
        import cv2
        cap = cv2.VideoCapture(0)
        if cap.isOpened():
            ret, frame = cap.read()
            cap.release()
            if ret:
                print(f"  ✓ Webcam accessible (frame shape: {frame.shape})")
                return True
            else:
                print("  ✗ Webcam opened but couldn't read frame")
                return False
        else:
            print("  ✗ Webcam not accessible")
            print("  Make sure:")
            print("    - Webcam is connected")
            print("    - No other application is using it")
            print("    - You have camera permissions")
            return False
    except Exception as e:
        print(f"  ✗ Webcam test failed: {e}")
        return False


def test_b2_connection():
    """Test B2 connection."""
    print("\nTesting B2 connection...")
    try:
        from b2sdk.v2 import InMemoryAccountInfo, B2Api
        from config import Config

        info = InMemoryAccountInfo()
        b2_api = B2Api(info)
        b2_api.authorize_account(
            "production",
            Config.B2_APPLICATION_KEY_ID,
            Config.B2_APPLICATION_KEY
        )
        bucket = b2_api.get_bucket_by_name(Config.B2_BUCKET_NAME)
        print(f"  ✓ Connected to B2 bucket: {bucket.name}")
        return True
    except Exception as e:
        print(f"  ✗ B2 connection failed: {e}")
        print("  Check your B2 credentials in .env")
        return False


def test_pixeltable():
    """Test Pixeltable initialization."""
    print("\nTesting Pixeltable...")
    try:
        from pixeltable_analyzer import PixeltableAnalyzer
        analyzer = PixeltableAnalyzer()
        print("  ✓ Pixeltable initialized")
        print(f"  - Database path: {analyzer.table.name if hasattr(analyzer, 'table') else 'unknown'}")
        return True
    except Exception as e:
        print(f"  ✗ Pixeltable initialization failed: {e}")
        print("  Check your OpenAI API key in .env")
        return False


def main():
    """Run all tests."""
    print("=" * 60)
    print("Webcam Activity Feed - Setup Test")
    print("=" * 60)

    tests = [
        ("Package Imports", test_imports),
        ("Configuration", test_config),
        ("Webcam Access", test_webcam),
        ("B2 Connection", test_b2_connection),
        ("Pixeltable", test_pixeltable),
    ]

    results = []
    for name, test_func in tests:
        try:
            results.append(test_func())
        except Exception as e:
            print(f"\n❌ {name} test crashed: {e}")
            results.append(False)

    print("\n" + "=" * 60)
    print("Test Summary")
    print("=" * 60)

    passed = sum(results)
    total = len(results)

    for i, (name, _) in enumerate(tests):
        status = "✓" if results[i] else "✗"
        print(f"{status} {name}")

    print(f"\nPassed: {passed}/{total}")

    if passed == total:
        print("\n✓ All tests passed! You're ready to run the application.")
        print("\nNext steps:")
        print("  1. python webcam_capture.py")
        print("  2. python live_reader.py")
        print("  3. streamlit run app.py")
        return 0
    else:
        print(f"\n✗ {total - passed} test(s) failed. Please fix the issues above.")
        return 1


if __name__ == '__main__':
    sys.exit(main())
