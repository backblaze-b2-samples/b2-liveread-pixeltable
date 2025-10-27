"""Configuration management for the webcam activity feed application."""
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()


class Config:
    """Application configuration."""

    # Backblaze B2 Settings
    B2_APPLICATION_KEY_ID = os.getenv('B2_APPLICATION_KEY_ID')
    B2_APPLICATION_KEY = os.getenv('B2_APPLICATION_KEY')
    B2_BUCKET_NAME = os.getenv('B2_BUCKET_NAME')
    B2_REGION = os.getenv('B2_REGION', 'us-west-004')  # Default region

    # Application Settings
    CAPTURE_INTERVAL = int(os.getenv('CAPTURE_INTERVAL', 2))
    FRAME_WIDTH = int(os.getenv('FRAME_WIDTH', 640))
    FRAME_HEIGHT = int(os.getenv('FRAME_HEIGHT', 480))
    SNAPSHOT_INTERVAL = int(os.getenv('SNAPSHOT_INTERVAL', 30))

    # Pixeltable Settings
    PIXELTABLE_DB_PATH = os.getenv('PIXELTABLE_DB_PATH', './pixeltable_data')

    # OpenAI API Key
    OPENAI_API_KEY = os.getenv('OPENAI_API_KEY')

    # Live Read Settings
    LIVE_OBJECT_NAME = 'webcam_feed/live_stream.bin'
    SNAPSHOT_PREFIX = 'webcam_feed/snapshots/'

    @classmethod
    def validate(cls):
        """Validate that required configuration is present."""
        required = [
            'B2_APPLICATION_KEY_ID',
            'B2_APPLICATION_KEY',
            'B2_BUCKET_NAME',
            'OPENAI_API_KEY'
        ]
        missing = [key for key in required if not getattr(cls, key)]
        if missing:
            raise ValueError(f"Missing required configuration: {', '.join(missing)}")
