"""Pixeltable integration for AI-powered image analysis."""
import os
import pixeltable as pxt
from datetime import datetime
import logging
from config import Config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class PixeltableAnalyzer:
    """Manages Pixeltable database for image analysis and storage."""

    def __init__(self):
        """Initialize Pixeltable connection and schema."""
        Config.validate()

        # Set OpenAI API key
        os.environ['OPENAI_API_KEY'] = Config.OPENAI_API_KEY

        # Initialize Pixeltable
        pxt.init()

        # Set up schema
        self.setup_schema()

    def setup_schema(self):
        """Create or get the activity feed table."""
        # Create directory if it doesn't exist (ignore if it already exists)
        try:
            pxt.create_dir('webcam_activity', if_exists='ignore')
            logger.info("Created or using existing Pixeltable directory: webcam_activity")
        except Exception as e:
            logger.warning(f"Directory operation failed: {e}")

        try:
            # Try to get existing table
            self.table = pxt.get_table('webcam_activity.frames')
            logger.info("Using existing Pixeltable table: webcam_activity.frames")
        except Exception:
            # Create new table if it doesn't exist
            self.table = pxt.create_table(
                'webcam_activity.frames',
                {
                    'image': pxt.Image,
                    'timestamp': pxt.Timestamp,
                    'b2_file_name': pxt.String,
                    'b2_url': pxt.String,
                    'caption': pxt.String  # Regular column, captions generated on insert
                }
            )

            logger.info("Created Pixeltable table: webcam_activity.frames")

    def generate_caption(self, image_path):
        """Generate a caption for an image using OpenAI."""
        try:
            import openai
            from PIL import Image
            import base64
            import io

            # Read and encode the image
            with Image.open(image_path) as img:
                # Convert to RGB if needed
                if img.mode != 'RGB':
                    img = img.convert('RGB')

                # Resize if too large (to save API costs)
                max_size = 1024
                if max(img.size) > max_size:
                    img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)

                # Convert to base64
                buffer = io.BytesIO()
                img.save(buffer, format='JPEG', quality=85)
                img_base64 = base64.b64encode(buffer.getvalue()).decode()

            # Call OpenAI Vision API
            client = openai.OpenAI(api_key=os.environ['OPENAI_API_KEY'])
            response = client.chat.completions.create(
                model='gpt-4o-mini',
                messages=[{
                    'role': 'user',
                    'content': [
                        {
                            'type': 'text',
                            'text': 'Describe what you see in this image in one concise sentence. '
                                   'Focus on: people, movement, objects, and activities. '
                                   'Examples: "baby sleeping peacefully", "person entering frame from left", '
                                   '"object moved on table", "room is empty".'
                        },
                        {
                            'type': 'image_url',
                            'image_url': {'url': f'data:image/jpeg;base64,{img_base64}'}
                        }
                    ]
                }],
                max_tokens=100
            )

            return response.choices[0].message.content.strip()

        except Exception as e:
            logger.error(f"Failed to generate caption: {e}")
            return "Error generating caption"

    def add_frame(self, image_path, b2_file_name, b2_url):
        """Add a new frame to the analysis table with AI-generated caption."""
        try:
            # Generate caption using OpenAI
            caption = self.generate_caption(image_path)

            # Insert frame with caption
            self.table.insert([{
                'image': image_path,
                'timestamp': datetime.now(),
                'b2_file_name': b2_file_name,
                'b2_url': b2_url,
                'caption': caption
            }])
            logger.info(f"Added frame to Pixeltable: {b2_file_name} - '{caption}'")
            return True
        except Exception as e:
            logger.error(f"Failed to add frame to Pixeltable: {e}")
            return False

    def get_recent_frames(self, limit=20):
        """Get the most recent frames with their captions."""
        try:
            # Reinitialize Pixeltable to avoid async issues across processes
            pxt.init()

            # Get fresh table reference
            try:
                table = pxt.get_table('webcam_activity.frames')
            except Exception as e:
                # Table doesn't exist yet - this is normal on first run
                logger.info(f"Table 'webcam_activity.frames' doesn't exist yet: {e}")
                # Return empty DataFrame with correct schema
                import pandas as pd
                return pd.DataFrame(columns=['timestamp', 'b2_file_name', 'b2_url', 'caption'])

            # Query the table - select only the columns we need
            result = table.select(
                table.timestamp,
                table.b2_file_name,
                table.b2_url,
                table.caption
            ).order_by(table.timestamp, asc=False).limit(limit).collect()

            df = result.to_pandas()
            logger.debug(f"Retrieved {len(df)} frames from Pixeltable")
            return df
        except Exception as e:
            logger.error(f"Failed to query recent frames: {e}")
            import traceback
            traceback.print_exc()
            # Return empty DataFrame instead of None
            import pandas as pd
            return pd.DataFrame(columns=['timestamp', 'b2_file_name', 'b2_url', 'caption'])

    def search_activity(self, query, limit=10):
        """Search for frames based on caption content."""
        try:
            # Reinitialize Pixeltable to avoid async issues across processes
            pxt.init()

            # Get fresh table reference
            try:
                table = pxt.get_table('webcam_activity.frames')
            except Exception as e:
                # Table doesn't exist yet - this is normal on first run
                logger.info(f"Table 'webcam_activity.frames' doesn't exist yet: {e}")
                # Return empty DataFrame with correct schema
                import pandas as pd
                return pd.DataFrame(columns=['timestamp', 'b2_file_name', 'b2_url', 'caption'])

            result = table.select(
                table.timestamp,
                table.b2_file_name,
                table.b2_url,
                table.caption
            ).where(
                table.caption.contains(query)
            ).order_by(table.timestamp, asc=False).limit(limit).collect()

            df = result.to_pandas()
            logger.debug(f"Search for '{query}' returned {len(df)} frames")
            return df
        except Exception as e:
            logger.error(f"Failed to search activity: {e}")
            import traceback
            traceback.print_exc()
            # Return empty DataFrame instead of None
            import pandas as pd
            return pd.DataFrame(columns=['timestamp', 'b2_file_name', 'b2_url', 'caption'])

    def get_statistics(self):
        """Get Pixeltable database statistics."""
        try:
            # Reinitialize Pixeltable to avoid async issues
            pxt.init()

            # Get fresh table reference
            try:
                table = pxt.get_table('webcam_activity.frames')
            except Exception as e:
                # Table doesn't exist yet - this is normal on first run
                logger.info(f"Table 'webcam_activity.frames' doesn't exist yet for statistics: {e}")
                return {
                    'total_frames': 0,
                    'with_captions': 0,
                    'oldest_frame': None,
                    'newest_frame': None
                }

            # Get all frames to compute stats
            all_frames = table.select(
                table.timestamp,
                table.caption
            ).collect().to_pandas()

            stats = {
                'total_frames': len(all_frames),
                'with_captions': all_frames['caption'].notna().sum() if not all_frames.empty else 0,
                'oldest_frame': all_frames['timestamp'].min() if not all_frames.empty else None,
                'newest_frame': all_frames['timestamp'].max() if not all_frames.empty else None,
            }

            return stats
        except Exception as e:
            logger.error(f"Failed to get statistics: {e}")
            import traceback
            traceback.print_exc()
            return {
                'total_frames': 0,
                'with_captions': 0,
                'oldest_frame': None,
                'newest_frame': None
            }


if __name__ == '__main__':
    # Test the analyzer
    analyzer = PixeltableAnalyzer()
    print("Pixeltable analyzer initialized successfully!")

    # Show recent frames if any exist
    recent = analyzer.get_recent_frames(5)
    if recent is not None and not recent.empty:
        print(f"\nFound {len(recent)} recent frames:")
        for idx, row in recent.iterrows():
            print(f"  {row['timestamp']}: {row.get('caption', 'processing...')}")
    else:
        print("\nNo frames in database yet.")
