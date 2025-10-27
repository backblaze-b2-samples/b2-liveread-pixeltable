"""Live reader that monitors B2 for new snapshots and processes them through Pixeltable."""
import time
import logging
import os
import tempfile
import boto3
from botocore.client import Config as BotoConfig
from botocore.exceptions import ClientError
from b2sdk.v2 import InMemoryAccountInfo, B2Api
from config import Config
from pixeltable_analyzer import PixeltableAnalyzer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def add_live_read_headers(params, **_kwargs):
    """Add Live Read custom headers to B2 API requests."""
    if 'headers' not in params:
        params['headers'] = {}
    params['headers']['x-backblaze-live-read-enabled'] = 'true'


class LiveReader:
    """Monitors B2 for new snapshots and processes them with Pixeltable."""

    def __init__(self):
        """Initialize B2 connection and Pixeltable analyzer."""
        Config.validate()

        # Initialize B2 SDK for listing
        info = InMemoryAccountInfo()
        self.b2_api = B2Api(info)
        self.b2_api.authorize_account(
            "production",
            Config.B2_APPLICATION_KEY_ID,
            Config.B2_APPLICATION_KEY
        )
        self.bucket = self.b2_api.get_bucket_by_name(Config.B2_BUCKET_NAME)

        # Initialize S3-compatible client for regular downloads (snapshots)
        # This client does NOT have Live Read headers
        self.s3_client = boto3.client(
            's3',
            endpoint_url=f'https://s3.{Config.B2_REGION}.backblazeb2.com',
            aws_access_key_id=Config.B2_APPLICATION_KEY_ID,
            aws_secret_access_key=Config.B2_APPLICATION_KEY,
            config=BotoConfig(signature_version='s3v4')
        )

        # Initialize separate S3 client for Live Read operations
        # This client HAS Live Read headers for reading the live stream
        self.s3_live_client = boto3.client(
            's3',
            endpoint_url=f'https://s3.{Config.B2_REGION}.backblazeb2.com',
            aws_access_key_id=Config.B2_APPLICATION_KEY_ID,
            aws_secret_access_key=Config.B2_APPLICATION_KEY,
            config=BotoConfig(signature_version='s3v4')
        )

        # Register Live Read headers ONLY for the live stream client
        self.s3_live_client.meta.events.register(
            'before-call.s3.GetObject',
            add_live_read_headers
        )

        # Initialize Pixeltable
        self.analyzer = PixeltableAnalyzer()

        # Track processed files
        self.processed_files = set()
        self.load_processed_files()

        # Live Read stream tracking
        self.live_stream_offset = 0
        self.live_stream_part_size = 5 * 1024 * 1024  # 5MB parts

    def load_processed_files(self):
        """Load the set of already processed files."""
        try:
            # Get existing frames from Pixeltable
            recent = self.analyzer.get_recent_frames(limit=1000)
            if recent is not None and not recent.empty:
                self.processed_files = set(recent['b2_file_name'].tolist())
                logger.info(f"Loaded {len(self.processed_files)} processed files from Pixeltable")
        except Exception as e:
            logger.error(f"Failed to load processed files: {e}")

    def list_new_snapshots(self):
        """List all snapshots in B2 that haven't been processed yet."""
        try:
            new_snapshots = []

            # List files with the snapshot prefix
            for file_version, _ in self.bucket.ls(
                folder_to_list=Config.SNAPSHOT_PREFIX,
                recursive=True
            ):
                file_name = file_version.file_name

                # Skip if already processed
                if file_name in self.processed_files:
                    continue

                # Skip directories and non-JPEG files
                if file_name.endswith('/') or not file_name.endswith('.jpg'):
                    continue

                new_snapshots.append(file_version)

            return new_snapshots

        except Exception as e:
            logger.error(f"Failed to list snapshots: {e}")
            return []

    def read_live_stream_part(self, part_number=1):
        """
        Read a specific part from the Live Read stream.
        Uses s3_live_client which has Live Read headers enabled.
        Returns data if successful, None if part doesn't exist yet.
        """
        try:
            # Calculate byte range for this part
            start_byte = (part_number - 1) * self.live_stream_part_size
            end_byte = start_byte + self.live_stream_part_size - 1

            # Request with Range header (required for Live Read)
            # Uses s3_live_client which has x-backblaze-live-read-enabled header
            response = self.s3_live_client.get_object(
                Bucket=Config.B2_BUCKET_NAME,
                Key=Config.LIVE_OBJECT_NAME,
                Range=f'bytes={start_byte}-{end_byte}'
            )

            data = response['Body'].read()
            logger.info(f"Read Live Read part {part_number}: {len(data)} bytes")
            return data

        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code', '')

            if error_code == '416' or error_code == 'InvalidRange':
                # Part not yet uploaded - this is expected for Live Read
                logger.debug(f"Part {part_number} not yet available (416 error)")
                return None
            elif error_code == 'NoSuchKey':
                # Live stream hasn't been created yet
                logger.debug("Live stream not yet created")
                return None
            else:
                logger.error(f"Error reading Live Read stream: {e}")
                return None

        except Exception as e:
            logger.error(f"Unexpected error reading Live Read stream: {e}")
            return None

    def download_and_process(self, file_version):
        """Download a snapshot and process it through Pixeltable."""
        file_name = file_version.file_name

        try:
            # Create permanent local directory for images
            images_dir = os.path.join(os.path.dirname(__file__), 'images')
            os.makedirs(images_dir, exist_ok=True)

            # Create a safe filename from the B2 path
            safe_filename = file_name.replace('/', '_')
            local_path = os.path.join(images_dir, safe_filename)

            # Download file using regular S3 client (without Live Read headers)
            # Snapshots are regular completed files, not live streams
            response = self.s3_client.get_object(
                Bucket=Config.B2_BUCKET_NAME,
                Key=file_name
            )

            # Save to permanent location
            with open(local_path, 'wb') as f:
                f.write(response['Body'].read())

            logger.info(f"Downloaded: {file_name}")

            # Generate B2 URL
            b2_url = f"https://f005.backblazeb2.com/file/{Config.B2_BUCKET_NAME}/{file_name}"

            # Add to Pixeltable
            success = self.analyzer.add_frame(
                image_path=local_path,
                b2_file_name=file_name,
                b2_url=b2_url
            )

            if success:
                self.processed_files.add(file_name)
                logger.info(f"Processed: {file_name}")
            else:
                logger.warning(f"Failed to process: {file_name}")

            return success

        except Exception as e:
            logger.error(f"Failed to download and process {file_name}: {e}")
            return False

    def run(self, poll_interval=5):
        """Main processing loop."""
        logger.info("Starting live reader...")
        logger.info(f"Monitoring B2 bucket: {Config.B2_BUCKET_NAME}")
        logger.info(f"Snapshot prefix: {Config.SNAPSHOT_PREFIX}")

        try:
            while True:
                # Check for new snapshots
                new_snapshots = self.list_new_snapshots()

                if new_snapshots:
                    logger.info(f"Found {len(new_snapshots)} new snapshots")

                    # Process each new snapshot
                    for file_version in new_snapshots:
                        self.download_and_process(file_version)

                else:
                    logger.debug("No new snapshots found")

                # Wait before next check
                time.sleep(poll_interval)

        except KeyboardInterrupt:
            logger.info("Stopping live reader...")


if __name__ == '__main__':
    reader = LiveReader()
    reader.run()
