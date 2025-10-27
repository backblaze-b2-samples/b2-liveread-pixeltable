"""Streamlit dashboard for webcam activity feed."""
import streamlit as st
import pandas as pd
from datetime import datetime
import time
import os
from pixeltable_analyzer import PixeltableAnalyzer
from PIL import Image
import boto3
from botocore.client import Config as BotoConfig
from config import Config

# Page configuration
st.set_page_config(
    page_title="B2 Live Read + Pixeltable Demo",
    page_icon="🚀",
    layout="wide",
    initial_sidebar_state="expanded"
)


@st.cache_resource
def get_analyzer():
    """Get or create Pixeltable analyzer instance."""
    return PixeltableAnalyzer()


@st.cache_resource
def get_s3_client():
    """Get or create S3 client for B2."""
    try:
        Config.validate()
        return boto3.client(
            's3',
            endpoint_url=f'https://s3.{Config.B2_REGION}.backblazeb2.com',
            aws_access_key_id=Config.B2_APPLICATION_KEY_ID,
            aws_secret_access_key=Config.B2_APPLICATION_KEY,
            config=BotoConfig(signature_version='s3v4')
        )
    except Exception as e:
        st.error(f"Failed to initialize B2 client: {e}")
        return None


def format_timestamp(ts):
    """Format timestamp for display."""
    if pd.isna(ts):
        return "Unknown"
    return ts.strftime("%Y-%m-%d %H:%M:%S")


def format_bytes(bytes_val):
    """Format bytes to human-readable size."""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes_val < 1024.0:
            return f"{bytes_val:.2f} {unit}"
        bytes_val /= 1024.0
    return f"{bytes_val:.2f} TB"


def get_b2_live_read_stats(s3_client):
    """Get statistics about the B2 Live Read stream."""
    stats = {
        'live_stream_exists': False,
        'live_stream_size': 0,
        'live_stream_parts': 0,
        'snapshot_count': 0
    }

    if not s3_client:
        return stats

    try:
        # Check if live stream object exists
        try:
            response = s3_client.head_object(
                Bucket=Config.B2_BUCKET_NAME,
                Key=Config.LIVE_OBJECT_NAME
            )
            stats['live_stream_exists'] = True
            stats['live_stream_size'] = response.get('ContentLength', 0)
            # Parse parts count from metadata if available
            parts_count = response.get('Metadata', {}).get('parts_count', 0)
            if parts_count:
                stats['live_stream_parts'] = int(parts_count)
        except:
            pass

        # Count snapshots
        try:
            response = s3_client.list_objects_v2(
                Bucket=Config.B2_BUCKET_NAME,
                Prefix=Config.SNAPSHOT_PREFIX
            )
            stats['snapshot_count'] = response.get('KeyCount', 0)
        except:
            pass

    except Exception as e:
        st.sidebar.warning(f"Could not fetch B2 stats: {e}")

    return stats


def main():
    """Main Streamlit application."""
    st.title("🚀 B2 Live Read + Pixeltable Activity Feed")
    st.markdown("""
    Real-time AI-powered activity monitoring featuring:
    - **Backblaze B2 Live Read** - Stream data readable before upload completes
    - **Pixeltable** - AI-native data infrastructure with OpenAI Vision
    - **Streamlit** - Live dashboard with auto-refresh
    """)

    # Sidebar
    st.sidebar.header("Settings")
    auto_refresh = st.sidebar.checkbox("Auto-refresh", value=True)
    refresh_interval = st.sidebar.slider("Refresh interval (seconds)", 1, 30, 5)
    num_frames = st.sidebar.slider("Number of frames to display", 5, 50, 20)

    # Search functionality
    st.sidebar.header("Search")
    search_query = st.sidebar.text_input("Search activity", placeholder="e.g., person, movement, sleeping")

    st.sidebar.divider()

    # B2 Live Read Statistics
    st.sidebar.header("📊 B2 Live Read Stats")
    s3_client = get_s3_client()
    if s3_client:
        b2_stats = get_b2_live_read_stats(s3_client)

        if b2_stats['live_stream_exists']:
            st.sidebar.success("✅ Live Stream Active")
            st.sidebar.metric("Stream Size", format_bytes(b2_stats['live_stream_size']))
        else:
            st.sidebar.info("⏳ Live Stream Starting...")

        st.sidebar.metric("B2 Snapshots", b2_stats['snapshot_count'])

        with st.sidebar.expander("B2 Live Read Details"):
            st.markdown("""
            **How it works:**
            - Webcam frames buffered in 5MB chunks
            - Each chunk uploaded as a "part"
            - Parts readable BEFORE upload completes
            - Headers: `x-backblaze-live-read-enabled: true`
            - Uses S3-compatible multipart upload API
            """)
    else:
        st.sidebar.warning("B2 client not available")

    st.sidebar.divider()

    # Pixeltable Statistics
    st.sidebar.header("🧠 Pixeltable Stats")
    try:
        analyzer = get_analyzer()
        pxt_stats = analyzer.get_statistics()

        st.sidebar.metric("Total Frames in DB", pxt_stats['total_frames'])
        st.sidebar.metric("AI Captions", pxt_stats['with_captions'])

        if pxt_stats['oldest_frame'] and pxt_stats['newest_frame']:
            duration = pxt_stats['newest_frame'] - pxt_stats['oldest_frame']
            st.sidebar.metric("Recording Duration", f"{duration.total_seconds() / 60:.1f} min")

        with st.sidebar.expander("Pixeltable Details"):
            st.markdown("""
            **How it works:**
            - PostgreSQL backend for metadata
            - Direct OpenAI GPT-4o-mini Vision API
            - Persistent storage at `~/.pixeltable/`
            - Full-text search on AI captions
            - Automatic image analysis on insert
            """)
    except Exception as e:
        st.sidebar.error(f"Pixeltable stats unavailable: {e}")

    # Main content
    try:
        analyzer = get_analyzer()

        # Get frames
        if search_query:
            st.subheader(f"Search Results: '{search_query}'")
            df = analyzer.search_activity(search_query, limit=num_frames)
        else:
            st.subheader("Recent Activity")
            df = analyzer.get_recent_frames(limit=num_frames)

        if df is None or df.empty:
            st.info("No frames available yet. Make sure the webcam capture and live reader are running.")
            st.markdown("""
            **To get started:**
            1. Start the webcam capture: `python webcam_capture.py`
            2. Start the live reader: `python live_reader.py`
            3. This dashboard will automatically update as new frames are captured
            """)

            # Show technical details when no data yet
            st.divider()
            st.subheader("🛠️ Technical Implementation")

            col1, col2 = st.columns(2)

            with col1:
                with st.expander("B2 Live Read Code Example", expanded=True):
                    st.markdown("**Adding Live Read headers via boto3:**")
                    st.code("""
def add_live_read_headers(params, **_kwargs):
    params['headers']['x-backblaze-live-read-enabled'] = 'true'
    params['headers']['x-backblaze-live-read-part-size'] = '5000000'

s3_client.meta.events.register(
    'before-call.s3.CreateMultipartUpload',
    add_live_read_headers
)

# Upload parts - each readable before completion
s3_client.upload_part(
    Bucket=bucket,
    Key='live_stream.bin',
    PartNumber=1,
    UploadId=upload_id,
    Body=data  # 5MB minimum
)
                    """, language="python")

            with col2:
                with st.expander("Pixeltable Code Example", expanded=True):
                    st.markdown("**AI-powered image analysis:**")
                    st.code("""
import pixeltable as pxt

# Initialize and create table
pxt.init()
table = pxt.create_table('webcam.frames', {
    'image': pxt.Image,
    'timestamp': pxt.Timestamp,
    'caption': pxt.String
})

# Add frame with OpenAI Vision caption
table.insert([{
    'image': 'frame.jpg',
    'timestamp': datetime.now(),
    'caption': openai_caption(image)
}])

# Search captions
results = table.select(...).where(
    table.caption.contains('person')
).collect()
                    """, language="python")

            st.markdown("**See README.md for complete setup and implementation details.**")
        else:
            # Display statistics
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("Total Frames", len(df))
            with col2:
                if not df.empty:
                    latest = df.iloc[0]['timestamp']
                    st.metric("Latest Frame", format_timestamp(latest))
            with col3:
                if not df.empty and 'caption' in df.columns:
                    with_captions = df['caption'].notna().sum()
                    st.metric("AI Captions Generated", with_captions)

            st.divider()

            # Display frames in a grid
            for idx, row in df.iterrows():
                with st.container():
                    col1, col2 = st.columns([1, 2])

                    with col1:
                        # Display image from local storage
                        try:
                            if pd.notna(row.get('b2_file_name')):
                                # Convert B2 path to local path
                                safe_filename = row['b2_file_name'].replace('/', '_')
                                local_path = os.path.join(os.path.dirname(__file__), 'images', safe_filename)

                                if os.path.exists(local_path):
                                    img = Image.open(local_path)
                                    st.image(img, use_container_width=True)
                                else:
                                    st.warning("Image not downloaded yet")
                            else:
                                st.warning("Image not available")
                        except Exception as e:
                            st.error(f"Error loading image: {e}")

                    with col2:
                        # Display metadata
                        st.markdown(f"**Timestamp:** {format_timestamp(row['timestamp'])}")

                        # Display caption with AI badge
                        if pd.notna(row.get('caption')):
                            st.markdown(f"**AI Activity:** {row['caption']}")
                            st.caption("Generated by Pixeltable + OpenAI GPT-4o-mini Vision")
                        else:
                            st.info("Processing...")

                        # Display B2 info with Live Read badge
                        if pd.notna(row.get('b2_file_name')):
                            st.markdown(f"**B2 Storage:** `{row['b2_file_name']}`")
                            st.caption("Uploaded via B2 Live Read multipart upload")

                        # Link to B2
                        if pd.notna(row.get('b2_url')):
                            st.markdown(f"[View in B2 →]({row['b2_url']})")

                    st.divider()

    except Exception as e:
        st.error(f"Error loading activity feed: {e}")
        st.exception(e)

    # Auto-refresh
    if auto_refresh:
        time.sleep(refresh_interval)
        st.rerun()

    # Footer
    st.sidebar.divider()
    st.sidebar.markdown("""
    ### About This Demo
    Real-time AI monitoring combining:
    - **B2 Live Read** - Multipart uploads readable before completion
    - **Pixeltable** - AI-native data layer with OpenAI Vision
    - **Streamlit** - Auto-refreshing live dashboard

    ### Key Features
    - ⚡ Live stream with 5MB parts
    - 🧠 AI captions via GPT-4o-mini Vision
    - 🔍 Full-text search on activity
    - 📊 Real-time statistics
    - 🛠️ Code examples & technical details

    ### Components Running
    1. `webcam_capture.py` - Captures & uploads
    2. `live_reader.py` - Processes & analyzes
    3. `app.py` - This dashboard

    See **README.md** for complete setup and implementation details.
    """)


if __name__ == '__main__':
    main()
