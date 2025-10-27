# B2 Live Read + Pixeltable Demo

Real-time AI-powered webcam activity monitoring using **Backblaze B2 Live Read**, **Pixeltable**, and **Streamlit**.

## What This Does

Captures webcam frames, streams them to Backblaze B2 with Live Read enabled, analyzes images with AI, and displays activity in a live dashboard.

**Key Technologies**:
- **B2 Live Read**: Multipart uploads readable before completion
- **Pixeltable**: AI-native data infrastructure with OpenAI Vision
- **Streamlit**: Auto-refreshing live dashboard

## Quick Start

### 1. Install Dependencies

```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure Credentials

```bash
cp .env.example .env
```

Edit `.env`:

```bash
# Get from Backblaze B2 Console
B2_APPLICATION_KEY_ID=your_key_id
B2_APPLICATION_KEY=your_key
B2_BUCKET_NAME=your_bucket_name
B2_REGION=us-west-004  # Find in B2 console: bucket settings → region

# Get from OpenAI Platform
OPENAI_API_KEY=sk-your_openai_key
```

**Finding B2 Region**: B2 Console → Your Bucket → Settings → Region (e.g., `us-west-004`, `us-east-005`, `eu-central-003`)

**B2 Bucket Permissions**:
- **Recommended**: Public bucket for easy image access in dashboard
- **Alternative**: Private bucket with authentication (requires additional config)
- Set in B2 Console → Bucket → Bucket Settings → Files in Bucket are

### 3. Test Setup

```bash
python test_setup.py  # Verifies camera, credentials, and dependencies
```

### 4. Run the Application

Open **three terminal tabs**. In **each tab**, activate the environment first:

```bash
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

Then run in separate tabs:

```bash
# Tab 1: Webcam capture
python webcam_capture.py

# Tab 2: AI processor
python live_reader.py

# Tab 3: Dashboard
streamlit run app.py
```

### 5. View Dashboard

Open browser to: **http://localhost:8501**

Wait 30-60 seconds for first frames to appear.

## Architecture

### Data Flow

```
┌─────────────────────────────────────────────────────────────┐
│                    WEBCAM CAPTURE                           │
│                 (webcam_capture.py)                         │
│  - Captures frames every 2 seconds                          │
│  - Buffers frames in memory                                 │
└─────────────────────────────────────────────────────────────┘
                           |
                           ├─────────────────────┐
                           |                     |
                           ▼                     ▼
             ┌──────────────────────┐  ┌──────────────────────┐
             │   LIVE READ STREAM   │  │  REGULAR SNAPSHOTS   │
             │  (live_stream.bin)   │  │  (snapshots/*.jpg)   │
             │                      │  │                      │
             │ WITH Live Read       │  │ WITHOUT Live Read    │
             │ Multipart Upload     │  │ Single PUT           │
             │ 5MB parts            │  │ Every 30s            │
             └──────────────────────┘  └──────────────────────┘
                     | (Demo only)             | PROCESSED
                     ▼                         ▼
             ┌──────────────────────┐  ┌──────────────────────┐
             │  LIVE READER         │  │  LIVE READER         │
             │  (read before done)  │  │  (live_reader.py)    │
             │  Capability exists   │  │  Downloads snapshots │
             └──────────────────────┘  └──────────────────────┘
                                                |
                                                | Process locally
                                                ▼
                                       ┌──────────────────────┐
                                       │    PIXELTABLE DB     │
                                       │ (pixeltable_analyzer)│
                                       │                      │
                                       │ Stores:              │
                                       │ - Image metadata     │
                                       │ - Timestamp          │
                                       │ - B2 references      │
                                       │ - AI Captions        │
                                       └──────────────────────┘
                                                |
                                                | Query & display
                                                ▼
                                       ┌──────────────────────┐
                                       │   STREAMLIT APP      │
                                       │     (app.py)         │
                                       │  - Real-time feed    │
                                       │  - Search captions   │
                                       │  - Statistics        │
                                       └──────────────────────┘
```

### B2 Live Read Implementation

This project demonstrates proper B2 Live Read implementation:

**Upload Side** (`webcam_capture.py`):
```python
def add_live_read_headers(params, **_kwargs):
    """Add Live Read custom headers to B2 API requests."""
    if 'headers' not in params:
        params['headers'] = {}
    params['headers']['x-backblaze-live-read-enabled'] = 'true'
    params['headers']['x-backblaze-live-read-part-size'] = '5000000'

# Register with boto3
s3_client.meta.events.register(
    'before-call.s3.CreateMultipartUpload',
    add_live_read_headers
)
```

**Key Points**:
- Uses boto3 S3-compatible API
- Injects headers via boto3 event system
- 5MB minimum part size required
- Each part readable immediately after upload
- Object: `webcam_feed/live_stream.bin`

**Download Side** (`live_reader.py`):
```python
# Uses Range requests (required for Live Read)
response = s3_live_client.get_object(
    Bucket=bucket,
    Key='live_stream.bin',
    Range=f'bytes={start_byte}-{end_byte}'
)
# Handles 416 errors (part not yet uploaded)
```

**Current Usage**: Live Read stream is created to demonstrate the feature. The main workflow processes regular snapshots for simplicity.

### Pixeltable Integration

**Database Schema** (`pixeltable_analyzer.py`):
```python
table = pxt.create_table('webcam_activity.frames', {
    'image': pxt.Image,           # Local image path
    'timestamp': pxt.Timestamp,   # Capture time
    'b2_file_name': pxt.String,   # B2 object key
    'b2_url': pxt.String,         # Public URL
    'caption': pxt.String         # AI-generated description
})
```

**AI Caption Generation**:
- Uses OpenAI GPT-4o-mini Vision API
- Processes each frame automatically on insert
- Describes: people, movement, objects, activities
- Example captions: "person entering room", "baby sleeping", "empty room"

**Storage**:
- PostgreSQL backend (managed by Pixeltable)
- Located at `~/.pixeltable/pgdata`
- Full-text search on captions
- Persistent across restarts

**Workflow**:
1. `live_reader.py` downloads snapshot from B2
2. Saves to local `images/` directory
3. Calls `analyzer.add_frame()` with local path
4. Pixeltable stores metadata + generates AI caption
5. `app.py` queries database and displays results

## Project Structure

```
├── config.py              # Configuration management
├── webcam_capture.py      # Webcam → B2 Live Read upload
├── live_reader.py         # B2 → Pixeltable processor
├── pixeltable_analyzer.py # AI analysis with OpenAI Vision
├── app.py                 # Streamlit dashboard
├── test_setup.py          # Verify setup
├── test_camera.py         # Camera diagnostic
├── requirements.txt       # Dependencies
└── .env                   # Credentials (create from .env.example)
```

## Configuration Options

Edit `.env` to customize behavior:

```bash
# Capture settings
CAPTURE_INTERVAL=2          # Seconds between frame captures
SNAPSHOT_INTERVAL=30        # Seconds between B2 snapshots
FRAME_WIDTH=640             # Camera resolution width
FRAME_HEIGHT=480            # Camera resolution height

# B2 settings
LIVE_OBJECT_NAME=webcam_feed/live_stream.bin
SNAPSHOT_PREFIX=webcam_feed/snapshots/
```

## Troubleshooting

### Camera Issues

**"Failed to capture frame" errors**

1. Close apps using camera (Zoom, Teams, FaceTime, browser tabs)
2. Test camera: `python test_camera.py`
3. Check permissions:
   - **macOS**: System Preferences → Security & Privacy → Privacy → Camera → Enable Terminal/iTerm
   - **Linux**: Ensure user in `video` group
   - **Windows**: Settings → Privacy → Camera → Allow desktop apps

### B2 Connection Failed

- Verify credentials in `.env`
- Check `B2_REGION` matches your bucket's region (find in B2 console)
- Ensure application key has read/write permissions
- Test with: `python test_setup.py`

### OpenAI API Errors

- Verify API key in `.env`
- Check credits: https://platform.openai.com/usage
- Ensure API key has access to GPT-4o-mini model

### No Frames in Dashboard

1. Wait 30-60 seconds for first snapshot
2. Check all three processes are running (webcam_capture, live_reader, app)
3. Look for errors in terminal output
4. Verify snapshots in B2: should see `webcam_feed/snapshots/*.jpg`

### Live Read 416 Errors

**This is normal!** HTTP 416 (Range Not Satisfiable) means the requested part hasn't been uploaded yet. The code handles this with automatic retries. This is expected behavior for Live Read.

### Faster Testing

Parts upload when buffer reaches 5MB. To speed up for testing:

```bash
# Edit .env:
CAPTURE_INTERVAL=0.5  # Capture faster
FRAME_WIDTH=1920      # Larger frames fill buffer quicker
FRAME_HEIGHT=1080
```

### Multiple Terminal Tabs

**Important**: In each new tab, activate the environment:
```bash
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

## Use Cases

- Baby/pet monitoring with activity alerts
- Office/workspace activity tracking
- Security monitoring with AI analysis
- Time-lapse creation with captions
- Live event streaming and archival
- Product demonstration recording

## Requirements

- Python 3.9+
- Webcam (built-in or USB)
- Backblaze B2 account ([free tier available](https://www.backblaze.com/b2/sign-up.html))
- OpenAI API key ([get here](https://platform.openai.com/api-keys))

## Cost Estimates

**Backblaze B2**:
- First 10GB storage: Free
- ~100MB/day continuous monitoring
- Beyond free tier: ~$0.005/GB storage + $0.01/GB download

**OpenAI GPT-4o-mini Vision**:
- ~$0.00015 per image (640x480)
- Default (30s intervals): ~2,880 images/day = ~$0.43/day
- Adjust `SNAPSHOT_INTERVAL` to control costs
- 60s intervals: ~$0.22/day

## Key Features

- **B2 Live Read**: Proper implementation with required headers and multipart upload
- **AI Captions**: GPT-4o-mini Vision describes each frame automatically
- **Real-time Dashboard**: Auto-refreshing Streamlit UI with statistics
- **Search**: Find specific activities by description (e.g., "person", "movement")
- **Persistent Storage**: B2 cloud storage + Pixeltable database
- **Easy Setup**: Automated testing and validation scripts

## Development & Testing

Test individual components:

```bash
# Test camera
python test_camera.py

# Test Pixeltable connection
python pixeltable_analyzer.py

# Verify all dependencies and credentials
python test_setup.py
```

## Technical Details

### B2 Live Read
- **Enabled on**: `webcam_feed/live_stream.bin` only
- **Headers**: `x-backblaze-live-read-enabled: true`
- **Part size**: 5MB minimum (5,000,000 bytes)
- **API**: S3-compatible multipart upload
- **Status**: Demonstrated but not actively processed

### Snapshots (Regular Upload)
- **Files**: `webcam_feed/snapshots/*.jpg`
- **Upload**: Standard S3 PUT (no Live Read)
- **Frequency**: Every 30 seconds (configurable)
- **Status**: Actively processed through Pixeltable

### Why Both?

The project includes both to demonstrate:
1. How to properly implement B2 Live Read
2. A practical workflow using regular snapshots

You can extend the code to fully utilize Live Read by processing the live stream in real-time.

## References

- [B2 Live Read Documentation](https://www.backblaze.com/docs/cloud-storage-enable-live-read-with-the-s3-compatible-api)
- [B2 Live Read Demo](https://github.com/backblaze-b2-samples/live-read-demo)
- [Pixeltable Documentation](https://pixeltable.com)
- [Streamlit Documentation](https://streamlit.io)

## Contributing

Feel free to submit issues and pull requests!

## License

MIT License - see LICENSE file for details.
