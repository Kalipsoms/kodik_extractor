#!/usr/bin/env python3
"""
Kodik Video Extractor - Extracts actual video URLs from Kodik player iframes

Usage:
    python kodik_extractor.py                    # Run interactive mode
    python kodik_extractor.py <iframe_or_url>    # Extract from argument
    
Example:
    from kodik_extractor import extract_video_url_from_string
    
    result = extract_video_url_from_string('<iframe src="//kodikplayer.com/video/119660/...">')
    if result:
        for quality, url in result['videos'].items():
            print(f"{quality}: {url}")
"""

import re
import json
import requests
import base64
import sys
from urllib.parse import urlparse, unquote


def decode_kodik_url(encoded: str) -> str:
    """
    Decode Kodik video URLs.
    Based on the player JS:
    1. First shift letters by +18 (wrapping around A-Z, a-z)
    2. Then base64 decode
    
    The result is the actual video URL (HLS manifest).
    """
    if not encoded:
        return ''
    
    # Check if it looks like encoded (long base64-like string without http)
    if len(encoded) > 50 and '://' not in encoded:
        try:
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
            import base64
            padded = shifted + '=' * (4 - len(shifted) % 4) if len(shifted) % 4 else shifted
            decoded = base64.b64decode(padded).decode('utf-8')
            
            return decoded
        except Exception as e:
            pass
    
    return encoded


def parse_kodik_url(url: str) -> dict | None:
    """Parse Kodik iframe URL and extract components"""
    url = url.strip()
    
    # Remove iframe tags if present
    url = re.sub(r'<iframe[^>]*src=["\']?([^"\'>]+)["\']?[^>]*>', r'\1', url)
    
    # Clean up URL
    url = url.replace('&quot;', '"')
    
    # Handle relative URLs
    if url.startswith('//'):
        url = 'https:' + url
    elif url.startswith('/'):
        url = 'https://kodikplayer.com' + url
    
    # Pattern for video: /video/{id}/{hash}/{quality}
    video_pattern = r'kodikplayer\.com/(video|serial)/(\d+)/([a-f0-9]+)(?:/(\w+))?'
    
    match = re.search(video_pattern, url)
    if match:
        return {
            'type': match.group(1),  # 'video' or 'serial'
            'id': match.group(2),
            'hash': match.group(3),
            'quality': match.group(4) or '720p',
            'url': url
        }
    
    return None


def get_serial_episode_info(serial_id: str, serial_hash: str) -> dict | None:
    """
    For serials, fetch the actual episode ID and hash from the page.
    Serials have nested structure: serial -> season -> episode
    The API needs episode-level IDs, not serial-level.
    """
    player_url = f"https://kodikplayer.com/serial/{serial_id}/{serial_hash}/720p"
    
    try:
        response = requests.get(player_url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }, timeout=10)
        response.raise_for_status()
        
        # Extract episode ID and hash from vInfo
        # vInfo.type = 'seria'; vInfo.hash = '...'; vInfo.id = '...';
        type_match = re.search(r"vInfo\.type\s*=\s*'(\w+)'", response.text)
        hash_match = re.search(r"vInfo\.hash\s*=\s*'([a-f0-9]+)'", response.text)
        id_match = re.search(r"vInfo\.id\s*=\s*'(\d+)'", response.text)
        
        if type_match and hash_match and id_match:
            # Also get signatures
            d_sign_match = re.search(r'var\s+d_sign\s*=\s*"([^"]+)"', response.text)
            pd_sign_match = re.search(r'var\s+pd_sign\s*=\s*"([^"]+)"', response.text)
            
            return {
                'type': type_match.group(1),  # 'seria'
                'id': id_match.group(1),
                'hash': hash_match.group(1),
                'd_sign': d_sign_match.group(1) if d_sign_match else None,
                'pd_sign': pd_sign_match.group(1) if pd_sign_match else None
            }
    except Exception as e:
        print(f"Warning: Could not fetch serial episode info: {e}")
    
    return None


def get_signatures(video_id: str, video_hash: str, video_type: str = 'video') -> dict:
    """
    Generate or fetch required signatures for the API call.
    Note: These signatures are server-side generated and expire.
    This function attempts to fetch fresh signatures from the player page.
    """
    # Fetch the player page to get current signatures
    player_url = f"https://kodikplayer.com/{video_type}/{video_id}/{video_hash}/720p"
    
    try:
        response = requests.get(player_url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }, timeout=10)
        response.raise_for_status()
        
        # Extract signatures from the page
        d_sign_match = re.search(r'var\s+d_sign\s*=\s*"([^"]+)"', response.text)
        pd_sign_match = re.search(r'var\s+pd_sign\s*=\s*"([^"]+)"', response.text)
        domain_match = re.search(r'var\s+domain\s*=\s*"([^"]+)"', response.text)
        pd_match = re.search(r'var\s+pd\s*=\s*"([^"]+)"', response.text)
        ref_sign_match = re.search(r'var\s+ref_sign\s*=\s*"([^"]+)"', response.text)
        
        if d_sign_match and pd_sign_match:
            timestamp = d_sign_match.group(1).split(':')[-1]
            return {
                'd_sign': d_sign_match.group(1),
                'pd_sign': pd_sign_match.group(1),
                'domain': domain_match.group(1) if domain_match else 'kodikplayer.com',
                'pd': pd_match.group(1) if pd_match else 'kodikplayer.com',
                'ref_sign': ref_sign_match.group(1) if ref_sign_match else f"2c34ddbba3a3790ca152a6d623bbcd17c4610f2338957199cd6471f3044cbae1:{timestamp}",
                'timestamp': timestamp
            }
    except Exception as e:
        print(f"Warning: Could not fetch fresh signatures: {e}")
    
    # Fallback signatures (may be expired)
    return {
        'd_sign': 'f513084c0c7a815ec4e88cbced1baa1374a20ffae9736ded526c25cb1d73d39c:2612040833',
        'pd_sign': 'f513084c0c7a815ec4e88cbced1baa1374a20ffae9736ded526c25cb1d73d39c:2612040833',
        'domain': 'kodikplayer.com',
        'pd': 'kodikplayer.com',
        'ref_sign': '2c34ddbba3a3790ca152a6d623bbcd17c4610f2338957199cd6471f3044cbae1:2612040833',
        'timestamp': '2612040833'
    }


def extract_video_url(video_info: dict) -> dict | None:
    """
    Extract actual video URL from Kodik API
    Returns dict with video URLs by quality
    """
    # For serials, we need to get episode-level IDs first
    if video_info['type'] == 'serial':
        episode_info = get_serial_episode_info(video_info['id'], video_info['hash'])
        if episode_info:
            video_info = {
                **video_info,
                'type': episode_info['type'],
                'id': episode_info['id'],
                'hash': episode_info['hash']
            }
            print(f"  Episode info: type={episode_info['type']}, id={episode_info['id']}, hash={episode_info['hash'][:16]}...")
        else:
            print("  Warning: Could not get episode info for serial")
            return None
    
    signatures = get_signatures(video_info['id'], video_info['hash'], video_info['type'])
    
    # Prepare POST data
    data = {
        'd': signatures['domain'],
        'd_sign': signatures['d_sign'],
        'pd': signatures['pd'],
        'pd_sign': signatures['pd_sign'],
        'ref': '',
        'ref_sign': signatures['ref_sign'],
        'bad_user': '0',
        'cdn_is_working': 'true',
        'type': video_info['type'],
        'hash': video_info['hash'],
        'id': video_info['id']
    }
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Content-Type': 'application/x-www-form-urlencoded',
        'Referer': f"https://kodikplayer.com/{video_info['type']}/{video_info['id']}/{video_info['hash']}/{video_info['quality']}"
    }
    
    try:
        response = requests.post(
            'https://kodikplayer.com/ftor',
            data=data,
            headers=headers,
            timeout=15
        )
        response.raise_for_status()
        
        result = response.json()
        
        # Parse the response
        video_urls = {}
        
        if 'link' in result and result['link']:
            video_urls['main'] = decode_kodik_url(result['link'])
        
        if 'links' in result and result['links']:
            for quality, links in result['links'].items():
                if isinstance(links, list) and links:
                    url = links[0].get('src', links[0]) if isinstance(links[0], dict) else links[0]
                    video_urls[quality] = decode_kodik_url(url)
        
        if video_urls:
            return {
                'type': video_info['type'],
                'id': video_info['id'],
                'hash': video_info['hash'],
                'quality': video_info['quality'],
                'videos': video_urls
            }
        
    except requests.exceptions.RequestException as e:
        print(f"API Request Error: {e}")
    except json.JSONDecodeError as e:
        print(f"JSON Decode Error: {e}")
        # Response might be HTML error page
        print(f"Response preview: {response.text[:200] if 'response' in locals() else 'No response'}")
    
    return None


def extract_from_iframe_html(iframe_html: str) -> dict | None:
    """Extract video URL from full iframe HTML code"""
    # Extract src from iframe
    src_match = re.search(r'src=["\']([^"\']+)["\']', iframe_html)
    if src_match:
        return extract_video_url_from_string(src_match.group(1))
    return None


def extract_video_url_from_string(url: str) -> dict | None:
    """Main entry point - extract video from URL string"""
    video_info = parse_kodik_url(url)
    
    if not video_info:
        print(f"Could not parse Kodik URL: {url}")
        return None
    
    print(f"Parsed: type={video_info['type']}, id={video_info['id']}, hash={video_info['hash']}, quality={video_info['quality']}")
    
    return extract_video_url(video_info)


def main():
    """Main function with examples"""
    print("=" * 60)
    print("Kodik Video Extractor")
    print("=" * 60)
    
    # Test URLs
    test_urls = [
        '<iframe src="//kodikplayer.com/video/119660/ca17f884bc1bfdc90530507a8a007078/720p" width="610" height="370" frameborder="0" allowfullscreen allow="autoplay *; fullscreen *"></iframe>',
        '<iframe src="//kodikplayer.com/serial/80012/112f346693e928953cbc8fac477ae5d1/720p" width="610" height="370" frameborder="0" allowfullscreen allow="autoplay *; fullscreen *"></iframe>',
        '<iframe src="//kodikplayer.com/serial/80009/0d6eb4c7714c11ef78013a8afa8f6bb3/720p" width="610" height="370" frameborder="0" allowfullscreen allow="autoplay *; fullscreen *"></iframe>',
    ]
    
    for url in test_urls:
        print(f"\n{'-' * 60}")
        print(f"Processing: {url[:80]}...")
        print('-' * 60)
        
        result = extract_from_iframe_html(url)
        
        if result:
            print(f"\n[SUCCESS] Found video URLs:")
            for quality, video_url in result['videos'].items():
                print(f"  {quality}: {video_url}")
        else:
            print("\n[FAILED] Could not extract video URL")
            print("Note: Signatures may have expired. Try again in a moment.")
    
    # Interactive mode
    print(f"\n{'=' * 60}")
    print("Interactive Mode - Enter URLs (empty line to quit)")
    print("=" * 60)
    
    while True:
        try:
            user_url = input("\nEnter Kodik iframe or URL: ").strip()
            if not user_url:
                break
            
            result = extract_video_url_from_string(user_url)
            
            if result:
                print(f"\n[SUCCESS] Found video URLs:")
                for quality, video_url in result['videos'].items():
                    print(f"  {quality}: {video_url}")
            else:
                print("\n[FAILED] Could not extract video URL")
                
        except KeyboardInterrupt:
            break
        except EOFError:
            break
    
    print("\nDone!")


if __name__ == "__main__":
    # Check for command line argument
    if len(sys.argv) > 1:
        # Single URL mode
        url = ' '.join(sys.argv[1:])
        result = extract_video_url_from_string(url)
        
        if result:
            print(f"\nFound video URLs for {result['type']} #{result['id']}:")
            for quality, video_url in result['videos'].items():
                print(f"  {quality}: {video_url}")
        else:
            print("Failed to extract video URL")
            sys.exit(1)
    else:
        main()
