"""Webcam capture module that streams frames to Backblaze B2 using Live Read."""
import cv2
import io
import time
import logging
from datetime import datetime
import boto3
from botocore.client import Config as BotoConfig
from config import Config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def add_live_read_headers(params, **_kwargs):
    """Add Live Read custom headers to B2 API requests."""
    if 'headers' not in params:
        params['headers'] = {}
    params['headers']['x-backblaze-live-read-enabled'] = 'true'
    # Set part size to 5MB (minimum allowed)
    params['headers']['x-backblaze-live-read-part-size'] = '5000000'


class WebcamCapture:
    """Captures webcam frames and uploads them to B2 with Live Read support."""

    def __init__(self):
        """Initialize webcam and B2 connection."""
        Config.validate()

        # Initialize B2 with S3-compatible API (required for Live Read)
        self.s3_client = boto3.client(
            's3',
            endpoint_url=f'https://s3.{Config.B2_REGION}.backblazeb2.com',
            aws_access_key_id=Config.B2_APPLICATION_KEY_ID,
            aws_secret_access_key=Config.B2_APPLICATION_KEY,
            config=BotoConfig(signature_version='s3v4')
        )

        # Register event handler to inject Live Read headers
        self.s3_client.meta.events.register(
            'before-call.s3.CreateMultipartUpload',
            add_live_read_headers
        )
        self.s3_client.meta.events.register(
            'before-call.s3.UploadPart',
            add_live_read_headers
        )

        self.bucket_name = Config.B2_BUCKET_NAME

        # Initialize webcam
        logger.info("Initializing webcam...")
        self.cap = cv2.VideoCapture(0)

        if not self.cap.isOpened():
            raise RuntimeError(
                "Failed to open webcam at index 0. "
                "Please check:\n"
                "  1. Camera is not in use by another app (Zoom, Teams, etc.)\n"
                "  2. Terminal has camera permissions (System Preferences → Security & Privacy → Camera)\n"
                "  3. Camera is connected and working (run: python test_camera.py)"
            )

        # Set camera properties
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, Config.FRAME_WIDTH)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, Config.FRAME_HEIGHT)

        # Warm up the camera with a test capture
        logger.info("Warming up camera...")
        for i in range(5):
            ret, _ = self.cap.read()
            if ret:
                logger.info(f"Camera ready! (test capture {i+1}/5 successful)")
                break
            time.sleep(0.5)
        else:
            self.cap.release()
            raise RuntimeError(
                "Camera opened but cannot capture frames. "
                "Please close any apps using the camera and try again."
            )

        # Live stream state
        self.stream_buffer = io.BytesIO()
        self.frame_count = 0
        self.last_snapshot_time = time.time()
        self.multipart_upload = None
        self.part_number = 1
        self.uploaded_parts = []
        self.min_part_size = 5 * 1024 * 1024  # 5MB minimum for B2 Live Read

    def capture_frame(self, retries=3):
        """Capture a single frame from the webcam with retry logic."""
        for attempt in range(retries):
            ret, frame = self.cap.read()
            if ret:
                # Encode frame as JPEG
                ret, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if ret:
                    return buffer.tobytes()
                else:
                    logger.error("Failed to encode frame")
                    return None

            # Retry after short delay
            if attempt < retries - 1:
                logger.warning(f"Failed to capture frame, retrying ({attempt + 1}/{retries})...")
                time.sleep(0.1)

        logger.error(
            "Failed to capture frame after retries. "
            "Camera may have been disconnected or taken by another app."
        )
        return None

    def upload_snapshot(self, frame_data):
        """Upload a snapshot to B2 as a finalized object (regular upload, not Live Read)."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        file_name = f"{Config.SNAPSHOT_PREFIX}snapshot_{timestamp}.jpg"

        try:
            self.s3_client.put_object(
                Bucket=self.bucket_name,
                Key=file_name,
                Body=frame_data,
                ContentType='image/jpeg'
            )
            logger.info(f"Uploaded snapshot: {file_name}")
            return file_name
        except Exception as e:
            logger.error(f"Failed to upload snapshot: {e}")
            return None

    def append_to_live_stream(self, frame_data):
        """Append frame data to the live stream buffer."""
        self.stream_buffer.write(frame_data)
        self.frame_count += 1

    def init_live_stream(self):
        """Initialize multipart upload for Live Read stream."""
        try:
            response = self.s3_client.create_multipart_upload(
                Bucket=self.bucket_name,
                Key=Config.LIVE_OBJECT_NAME,
                ContentType='application/octet-stream',
                Metadata={'frame_count': '0'}
            )
            self.multipart_upload = response['UploadId']
            logger.info(f"Initialized Live Read multipart upload: {self.multipart_upload}")
        except Exception as e:
            logger.error(f"Failed to initialize Live Read upload: {e}")
            raise

    def upload_live_part(self, data, is_final=False):
        """Upload a part to the Live Read stream."""
        if not self.multipart_upload:
            self.init_live_stream()

        try:
            # Upload this part
            response = self.s3_client.upload_part(
                Bucket=self.bucket_name,
                Key=Config.LIVE_OBJECT_NAME,
                PartNumber=self.part_number,
                UploadId=self.multipart_upload,
                Body=data
            )

            # Track the uploaded part
            self.uploaded_parts.append({
                'PartNumber': self.part_number,
                'ETag': response['ETag']
            })

            logger.info(
                f"Uploaded Live Read part {self.part_number}: "
                f"{len(data)} bytes ({self.frame_count} frames total)"
            )

            self.part_number += 1

            if is_final:
                self.complete_live_stream()

        except Exception as e:
            logger.error(f"Failed to upload Live Read part: {e}")

    def flush_live_stream(self):
        """Flush buffer to B2 if it meets minimum part size."""
        buffer_size = self.stream_buffer.tell()

        # Only upload if we have at least the minimum part size
        if buffer_size >= self.min_part_size:
            data = self.stream_buffer.getvalue()
            self.upload_live_part(data, is_final=False)

            # Reset buffer
            self.stream_buffer = io.BytesIO()

    def complete_live_stream(self):
        """Complete the multipart upload."""
        if not self.multipart_upload:
            return

        try:
            self.s3_client.complete_multipart_upload(
                Bucket=self.bucket_name,
                Key=Config.LIVE_OBJECT_NAME,
                UploadId=self.multipart_upload,
                MultipartUpload={'Parts': self.uploaded_parts}
            )
            logger.info(f"Completed Live Read stream with {len(self.uploaded_parts)} parts")
            self.multipart_upload = None
            self.uploaded_parts = []
            self.part_number = 1
        except Exception as e:
            logger.error(f"Failed to complete Live Read stream: {e}")

    def run(self):
        """Main capture loop."""
        logger.info("Starting webcam capture...")

        try:
            while True:
                # Capture frame
                frame_data = self.capture_frame()
                if frame_data is None:
                    continue

                # Append to live stream
                self.append_to_live_stream(frame_data)

                # Check if we should save a snapshot
                current_time = time.time()
                if current_time - self.last_snapshot_time >= Config.SNAPSHOT_INTERVAL:
                    self.upload_snapshot(frame_data)
                    self.last_snapshot_time = current_time

                    # Also flush the live stream periodically
                    self.flush_live_stream()

                # Wait for next capture
                time.sleep(Config.CAPTURE_INTERVAL)

        except KeyboardInterrupt:
            logger.info("Stopping webcam capture...")
        finally:
            self.cleanup()

    def cleanup(self):
        """Clean up resources."""
        # Upload any remaining data as the final part
        buffer_size = self.stream_buffer.tell()
        if buffer_size > 0 and self.multipart_upload:
            data = self.stream_buffer.getvalue()
            self.upload_live_part(data, is_final=True)
        elif self.multipart_upload:
            # Complete without additional data
            self.complete_live_stream()

        # Release webcam
        if self.cap:
            self.cap.release()

        logger.info("Cleanup complete")


if __name__ == '__main__':
    capture = WebcamCapture()
    capture.run()
