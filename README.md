# Kodik Video Extractor

Extract direct HLS video URLs from Kodik player iframes. Supports both movies and TV series.

## Quick Start

```bash
# Install dependencies
pip install requests

# Run from command line
python kodik_extractor.py "<iframe src=\"//kodikplayer.com/video/119660/ca17f884bc1bfdc90530507a8a007078/720p\">"

# Or use interactively
python kodik_extractor.py
```

## As a Library

```python
from kodik_extractor import extract_video_url_from_string

# Extract from iframe HTML
result = extract_video_url_from_string('''
    <iframe src="//kodikplayer.com/video/119660/ca17f884bc1bfdc90530507a8a007078/720p"
            width="610" height="370" frameborder="0" allowfullscreen>
    </iframe>
''')

if result:
    for quality, url in result['videos'].items():
        print(f"{quality}p: {url}")
```

## Supported Formats

### Movies
```html
<iframe src="//kodikplayer.com/video/{id}/{hash}/{quality}">
```

### TV Series
```html
<iframe src="//kodikplayer.com/serial/{id}/{hash}/{quality}">
```

## Output

Returns a dictionary with video URLs by quality:

```python
{
    'type': 'video',           # or 'serial'
    'id': '119660',
    'hash': 'ca17f884bc1bfdc90530507a8a007078',
    'quality': '720p',
    'videos': {
        '240': 'https://p14.solodcdn.com/.../240.mp4:hls:manifest.m3u8',
        '360': 'https://p14.solodcdn.com/.../360.mp4:hls:manifest.m3u8',
        '480': 'https://p14.solodcdn.com/.../480.mp4:hls:manifest.m3u8',
        '720': 'https://p12.solodcdn.com/.../720.mp4:hls:manifest.m3u8'
    }
}
```

---

## Technical Documentation

### How It Works

Kodik uses a multi-layer system to protect video URLs:

```
┌─────────────────────────────────────────────────────────────┐
│ 1. User sees iframe with:                                   │
│    /video/{id}/{hash}/{quality}                             │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│ 2. Player page loads and contains:                          │
│    - d_sign, pd_sign (signed domain tokens)                 │
│    - urlParams with signatures                              │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│ 3. JavaScript makes POST to /ftor with:                     │
│    { d, d_sign, pd, pd_sign, ref, ref_sign, type, hash, id }│
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│ 4. API returns JSON with encoded video URLs:                │
│    { links: { "720": "encoded_string", ... } }              │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│ 5. URLs are decoded (shift +18, then base64)                │
│    Result: https://pXX.solodcdn.com/.../manifest.m3u8       │
└─────────────────────────────────────────────────────────────┘
```

### URL Decoding

The video URLs are encoded with a two-step process:

1. **Character shift**: Each letter is shifted by +18 (wrapping A-Z, a-z)
2. **Base64 encoding**: The shifted string is base64 encoded

**Decoding in Python:**
```python
import base64

def decode_kodik_url(encoded: str) -> str:
    # Step 1: Shift letters by +18
    shifted = ''
    for char in encoded:
        if char.isalpha():
            base = ord('A') if char.isupper() else ord('a')
            shifted_char = chr((ord(char) - base + 18) % 26 + base)
            shifted += shifted_char
        else:
            shifted += char
    
    # Step 2: Base64 decode
    padded = shifted + '=' * (4 - len(shifted) % 4) if len(shifted) % 4 else shifted
    return base64.b64decode(padded).decode('utf-8')
```

### TV Series vs Movies

TV series require an extra step because the URL contains **serial-level** IDs, but the API needs **episode-level** IDs.

**Movie URL:**
```
/video/119660/ca17f884bc1bfdc90530507a8a007078/720p
         │    └─ hash used directly in API
         └─ id used directly in API
```

**TV Series URL:**
```
/serial/80012/112f346693e928953cbc8fac477ae5d1/720p
         │    └─ serial hash (NOT used in API)
         └─ serial id (NOT used in API)
```

The serial page contains hidden episode data:
```javascript
vInfo.type = 'seria';      // Note: 'seria' not 'serial'
vInfo.hash = 'bbea73a1...'; // Episode hash (different!)
vInfo.id = '1699858';       // Episode ID (different!)
```

**Process for serials:**
1. Fetch the serial page HTML
2. Extract `vInfo.id`, `vInfo.hash`, `vInfo.type` from JavaScript
3. Use these episode-level values in the API call

### API Request

**Endpoint:** `POST https://kodikplayer.com/ftor`

**Body:**
```
d=kodikplayer.com
d_sign={sha256}:{timestamp}
pd=kodikplayer.com
pd_sign={sha256}:{timestamp}
ref=
ref_sign={sha256}:{timestamp}
bad_user=0
cdn_is_working=true
type=video       // or 'seria' for TV shows
hash={video_hash}
id={video_id}
```

**Response:**
```json
{
    "link": "encoded_hls_url",
    "links": {
        "240": [{ "src": "encoded_url" }],
        "360": [{ "src": "encoded_url" }],
        "480": [{ "src": "encoded_url" }],
        "720": [{ "src": "encoded_url" }]
    }
}
```

### Signatures

The `d_sign`, `pd_sign`, and `ref_sign` values are SHA256 hashes with timestamps:

```
{sha256_hash}:{timestamp}
```

- **Timestamp**: Unix-like timestamp (e.g., `2612040833`)
- **Hash**: Generated server-side based on domain, IP, and other factors

The script fetches fresh signatures from the player page before each API call.

---

## Integration Guide

### For Websites

#### Option 1: Client-side (JavaScript)

```javascript
// Fetch video URL via your backend
async function getKodikVideo(iframeSrc) {
    const response = await fetch('/api/kodik-extract', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: iframeSrc })
    });
    const data = await response.json();
    return data.videos['720']; // Return 720p URL
}

// Use with video player
const videoUrl = await getKodikVideo(iframeSrc);
hls.loadSource(videoUrl);
```

#### Option 2: Server-side (Python/Flask)

```python
from flask import Flask, request, jsonify
from kodik_extractor import extract_video_url_from_string

app = Flask(__name__)

@app.route('/api/kodik-extract', methods=['POST'])
def extract():
    data = request.json
    url = data.get('url')
    
    result = extract_video_url_from_string(url)
    
    if result:
        return jsonify({
            'success': True,
            'videos': result['videos']
        })
    else:
        return jsonify({
            'success': False,
            'error': 'Could not extract video'
        }), 400

if __name__ == '__main__':
    app.run(debug=True)
```

#### Option 3: Server-side (Node.js/Express)

```javascript
const express = require('express');
const { spawn } = require('child_process');
const app = express();

app.use(express.json());

app.post('/api/kodik-extract', async (req, res) => {
    const { url } = req.body;
    
    const python = spawn('python', ['kodik_extractor.py', `"${url}"`]);
    
    let output = '';
    python.stdout.on('data', (data) => { output += data.toString(); });
    
    python.on('close', (code) => {
        // Parse output and return JSON
        res.json({ success: true, output });
    });
});
```

### For Video Players

The extracted URLs are HLS manifests (`.m3u8`). Use with:

**Video.js:**
```javascript
player.src({
    src: 'https://p14.solodcdn.com/.../720.mp4:hls:manifest.m3u8',
    type: 'application/x-mpegURL'
});
```

**HLS.js:**
```javascript
const hls = new Hls();
hls.loadSource('https://p14.solodcdn.com/.../720.mp4:hls:manifest.m3u8');
hls.attachMedia(video);
```

**VLC:**
```
vlc https://p14.solodcdn.com/.../720.mp4:hls:manifest.m3u8
```

**FFmpeg (download):**
```bash
ffmpeg -i "https://p14.solodcdn.com/.../720.mp4:hls:manifest.m3u8" -c copy output.mp4
```

---

## Limitations

1. **Signature expiration**: Signatures are time-limited. The script fetches fresh ones automatically.
2. **Rate limiting**: Excessive requests may be blocked. Add delays between requests.
3. **Geographic restrictions**: Some content may be region-locked.
4. **Serial episodes**: Each episode has a unique ID. For multi-episode series, you need to extract each episode separately.
5. **CDN availability**: Video URLs may become invalid if the CDN changes.

## Error Handling

```python
result = extract_video_url_from_string(url)

if result is None:
    print("Failed to extract - signatures may be expired or content unavailable")
elif 'videos' not in result:
    print("No video URLs found")
else:
    # Use result['videos']
    pass
```

Common errors:
- `404`: Invalid content ID or signature mismatch
- `403`: Access denied (region lock or rate limit)
- `500`: Server error (content may not exist)
- `ConnectionReset`: Network issue or server overload

---

## License

MIT License - Use at your own risk. This tool is for educational purposes.

## Disclaimer

This tool extracts video URLs from Kodik player. Respect copyright laws and terms of service. The maintainers are not responsible for how this tool is used.
