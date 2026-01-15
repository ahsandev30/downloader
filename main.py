from flask import Flask, render_template, request, jsonify, send_file
import yt_dlp
import os
import tempfile
import imageio_ffmpeg as iio_ffmpeg
import uuid
import logging
import sys

# Configure logging to reduce yt-dlp spam
logging.getLogger('yt_dlp').setLevel(logging.ERROR)
logging.getLogger('urllib3').setLevel(logging.ERROR)
logging.getLogger('requests').setLevel(logging.ERROR)

# Suppress yt-dlp warnings and info messages
class QuietLogger:
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): 
        # Only log actual critical errors, not expected failures
        msg_lower = str(msg).lower()
        if not any(x in msg_lower for x in [
            'unable to extract', 'video not available', 'requested format is not available', 
            'cannot parse data', 'unsupported url', 'failed to extract any player response',
            'status code 0', 'invalid data found when processing input', 'error opening input files'
        ]):
            print(f"ERROR: {msg}")
    def critical(self, msg): print(f"CRITICAL: {msg}")

app = Flask(__name__)

SYSTEM_FFMPEG_PATH = "/usr/bin/ffmpeg"
USE_IMAGEIO_FFMPEG = True


def get_ffmpeg_path():
    ffmpeg_location = SYSTEM_FFMPEG_PATH
    if USE_IMAGEIO_FFMPEG:
        try:
            if not os.path.exists(SYSTEM_FFMPEG_PATH):
                ffmpeg_location = iio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ffmpeg_location = iio_ffmpeg.get_ffmpeg_exe()
    return ffmpeg_location


@app.route("/")
def home():
    return render_template("index.html")

@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/disclaimer")
def disclaimer():
    return render_template("disclaimer.html")

@app.route("/proxy-thumbnail")
def proxy_thumbnail():
    """Proxy thumbnail images to avoid CORS issues"""
    thumbnail_url = request.args.get("url")
    if not thumbnail_url:
        return jsonify({"error": "No thumbnail URL provided"}), 400
    
    try:
        import requests
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "image/webp,image/apng,image/*,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.instagram.com/",
        }
        
        response = requests.get(thumbnail_url, headers=headers, timeout=10)
        if response.status_code == 200:
            return response.content, 200, {
                'Content-Type': response.headers.get('Content-Type', 'image/jpeg'),
                'Cache-Control': 'public, max-age=3600'
            }
        else:
            return jsonify({"error": "Failed to fetch thumbnail"}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/supported-sites", methods=["GET"])
def supported_sites():
    """Return information about supported video platforms"""
    # List of popular platforms that work well with yt-dlp
    supported_platforms = [
        "YouTube (may be restricted)",
        "Vimeo (recommended)",
        "Dailymotion (recommended)", 
        "Facebook",
        "Instagram",
        "TikTok",
        "Twitter/X",
        "Reddit",
        "Twitch",
        "Rumble",
        "Bitchute",
        "Odysee",
        "Archive.org"
    ]
    
    return jsonify({
        "supported_platforms": supported_platforms,
        "note": "YouTube downloads are often blocked due to anti-bot measures. For best results, try Vimeo, Dailymotion, or other platforms.",
        "tip": "If YouTube fails, the app will try multiple strategies including iOS, Android TV, and embedded player clients."
    })

@app.route("/preview", methods=["POST"])
def preview():
    try:
        data = request.get_json()
        if not data or not data.get("url"):
            return jsonify({"error": "No URL provided"}), 400
        video_url = data.get("url")
    except Exception as e:
        return jsonify({"error": "Invalid request format"}), 400

    # Platform-specific preview approach
    is_instagram = "instagram.com" in video_url.lower()
    
    try:
        if is_instagram:
            # Instagram clean preview options (no cookies to avoid warnings)
            ydl_opts = {
                "quiet": True,
                "skip_download": True,
                "no_warnings": True,
                "no_check_certificate": True,
                "ignoreerrors": True,
                "extract_flat": False,
                "socket_timeout": 30,
                "age_limit": 999,
                "logger": QuietLogger(),
                "extractor_args": {
                    "generic": {
                        "force_generic_extractor": True,
                    }
                },
                "http_headers": {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                    "Accept": "*/*",
                    "Accept-Language": "en-US,en;q=0.9",
                    "Referer": "https://www.instagram.com/",
                }
            }
        else:
            # Universal preview options
            ydl_opts = {
                "quiet": True,
                "skip_download": True,
                "no_warnings": True,
                "no_check_certificate": True,
                "ignoreerrors": True,
                "extract_flat": False,
                "socket_timeout": 30,
                "logger": QuietLogger(),
                "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            }
        
        # Try yt-dlp first
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(video_url, download=False)
                
            if info:
                # Extract available quality options
                formats = info.get("formats", [])
                available_qualities = set()
                
                for fmt in formats:
                    height = fmt.get("height")
                    if height:
                        if height >= 2160:
                            available_qualities.add("4K")
                        elif height >= 1440:
                            available_qualities.add("1440p")
                        elif height >= 1080:
                            available_qualities.add("1080p")
                        elif height >= 720:
                            available_qualities.add("720p")
                        elif height >= 480:
                            available_qualities.add("480p")

                thumbnail_url = info.get("thumbnail", "")
                # Thumbnail extracted silently

                return jsonify({
                    "title": info.get("title", "Instagram Video"),
                    "thumbnail": thumbnail_url,
                    "source": info.get("extractor", "Instagram"),
                    "duration": info.get("duration", 0),
                    "available_qualities": sorted(list(available_qualities), key=lambda x: {"4K": 4, "1440p": 3, "1080p": 2, "720p": 1, "480p": 0}.get(x, 0), reverse=True) if available_qualities else ["best"]
                })
        except:
            pass
            
        # If yt-dlp fails for Instagram, try direct page scraping for thumbnail
        if is_instagram:
            try:
                import requests
                import re
                
                headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                    "Referer": "https://www.instagram.com/",
                }
                
                response = requests.get(video_url, headers=headers, timeout=15)
                if response.status_code == 200:
                    # Extract thumbnail and title from Instagram page
                    thumbnail_patterns = [
                        r'property="og:image" content="([^"]+)"',
                        r'"display_url":"([^"]+)"',
                        r'"thumbnail_src":"([^"]+)"',
                        r'"display_resources":\[{"src":"([^"]+)"',
                        r'"preview":"([^"]+)"',
                        r'"thumbnail_url":"([^"]+)"',
                        r'"video_url":"[^"]*","thumbnail_url":"([^"]+)"',
                        r'"poster":"([^"]+)"',
                        r'<meta property="og:image" content="([^"]+)"',
                        r'"image_versions2":{"candidates":\[{"width":\d+,"height":\d+,"url":"([^"]+)"',
                    ]
                    
                    title_patterns = [
                        r'property="og:title" content="([^"]+)"',
                        r'"title":"([^"]+)"',
                        r'"caption":{"text":"([^"]+)"',
                        r'"accessibility_caption":"([^"]+)"',
                        r'"alt":"([^"]+)"',
                        r'<title>([^<]+)</title>',
                    ]
                    
                    thumbnail_url = ""
                    title = "Instagram Video"
                    
                    # Find thumbnail
                    for pattern in thumbnail_patterns:
                        matches = re.findall(pattern, response.text)
                        if matches:
                            thumbnail_url = matches[0].replace('\\u0026', '&').replace('\\/', '/').replace('\\', '').replace('\\u003d', '=')
                            # Clean up the URL and validate
                            if thumbnail_url.startswith('http') and ('instagram' in thumbnail_url or 'fbcdn' in thumbnail_url or 'cdninstagram' in thumbnail_url):
                                # Test if thumbnail is accessible
                                try:
                                    test_response = requests.head(thumbnail_url, headers=headers, timeout=5)
                                    if test_response.status_code == 200:
                                        # Instagram thumbnail extracted silently
                                        break
                                    else:
                                        thumbnail_url = ""
                                except Exception as e:
                                    thumbnail_url = ""
                            else:
                                thumbnail_url = ""
                    
                    # Find title
                    for pattern in title_patterns:
                        matches = re.findall(pattern, response.text)
                        if matches:
                            title = matches[0].replace('\\u0026', '&').replace('\\/', '/').replace('\\', '')[:100]
                            break
                    
                    # If no thumbnail found, try alternative extraction
                    if not thumbnail_url:
                        # Try to find any image URL that might be a thumbnail
                        img_patterns = [
                            r'<img[^>]+src="([^"]*instagram[^"]*\.jpg[^"]*)"',
                            r'<img[^>]+src="([^"]*fbcdn[^"]*\.jpg[^"]*)"',
                            r'src="([^"]*scontent[^"]*\.jpg[^"]*)"',
                        ]
                        
                        for pattern in img_patterns:
                            matches = re.findall(pattern, response.text, re.IGNORECASE)
                            if matches:
                                for match in matches:
                                    test_url = match.replace('\\/', '/').replace('\\', '')
                                    if test_url.startswith('http'):
                                        try:
                                            test_response = requests.head(test_url, headers=headers, timeout=3)
                                            if test_response.status_code == 200:
                                                thumbnail_url = test_url
                                                # Alternative Instagram thumbnail found silently
                                                break
                                        except:
                                            continue
                                if thumbnail_url:
                                    break

                    return jsonify({
                        "title": title,
                        "thumbnail": thumbnail_url,
                        "source": "Instagram",
                        "duration": 0,
                        "available_qualities": ["best", "720p", "480p"]
                    })
            except:
                pass
        
        # If everything fails
        raise Exception("No video information found")

    except Exception as e:
        error_msg = str(e).lower()
        # Only log actual critical errors, not expected failures
        if not any(x in error_msg for x in [
            'inappropriate', 'unavailable for certain audiences', 'unable to extract', 
            'video not available', 'requested format is not available', 'cannot parse data', 
            'unsupported url', 'status code 0', 'failed to extract any player response'
        ]):
            print(f"Preview failed: {str(e)}")
        
        # Return specific error based on platform and error type
        if "instagram" in video_url.lower():
            return jsonify({
                "error": "Instagram access failed",
                "details": "Unable to access this Instagram content. Trying all available methods.",
                "suggestion": "This might be a temporary issue. The download function will try multiple bypass methods."
            }), 400
        elif "tiktok" in video_url.lower():
            return jsonify({
                "error": "TikTok video unavailable",
                "details": "This TikTok video cannot be previewed. It may be private, deleted, or region-blocked.",
                "suggestion": "Try a different TikTok video or use YouTube/Instagram instead."
            }), 400
        elif "not available" in error_msg or "status code 0" in error_msg:
            return jsonify({
                "error": "Video not available",
                "details": "This video is not accessible. It may be private, deleted, or restricted.",
                "suggestion": "Please check the URL and try a different video."
            }), 400
        elif "timeout" in error_msg:
            return jsonify({
                "error": "Connection timeout",
                "details": "Unable to connect to the video platform.",
                "suggestion": "Please try again or check your internet connection."
            }), 400
        else:
            return jsonify({
                "error": "Preview failed",
                "details": "Unable to preview this video. Please check the URL.",
                "suggestion": "Make sure the video URL is correct and the video is public."
            }), 400

    # If all strategies failed
    error_msg = "Unable to preview video. This could be due to:"
    if "instagram" in video_url.lower():
        error_msg += " Instagram privacy settings, login requirements, or content restrictions."
    elif "tiktok" in video_url.lower():
        error_msg += " TikTok privacy settings, region restrictions, or updated security measures."
    elif "youtube" in video_url.lower():
        error_msg += " YouTube anti-bot measures or video restrictions."
    else:
        error_msg += " Platform restrictions or invalid URL."
    
    return jsonify({"error": error_msg}), 500

@app.route("/formats", methods=["POST"])
def get_formats():
    """Get detailed format information for a video"""
    video_url = request.json.get("url")
    if not video_url:
        return jsonify({"error": "No URL provided"}), 400

    # Try multiple strategies for format listing
    format_strategies = [
        {
            "extractor_args": {
                "youtube": {
                    "player_client": ["ios"],
                }
            },
        },
        {
            "extractor_args": {
                "youtube": {
                    "player_client": ["android_tv"],
                }
            },
        },
        {},  # Minimal options
    ]

    for strategy in format_strategies:
        try:
            ydl_opts = {
                "quiet": True,
                "skip_download": True,
                "no_warnings": True,
                "logger": QuietLogger(),
                "ignoreerrors": True,
                **strategy
            }
            
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(video_url, download=False)

            formats = []
            for fmt in info.get("formats", []):
                if fmt.get("vcodec") != "none":  # Video formats only
                    formats.append({
                        "format_id": fmt.get("format_id"),
                        "quality": f"{fmt.get('height', 'Unknown')}p" if fmt.get('height') else "Audio only",
                        "ext": fmt.get("ext"),
                        "filesize": fmt.get("filesize"),
                        "fps": fmt.get("fps"),
                        "vcodec": fmt.get("vcodec"),
                        "acodec": fmt.get("acodec")
                    })

            return jsonify({
                "title": info.get("title"),
                "formats": formats[:20]  # Limit to first 20 formats
            })

        except Exception as e:
            continue  # Try next strategy

    return jsonify({"error": "Unable to get format information. All strategies failed."}), 500


@app.route("/download", methods=["GET"])
def download():
    try:
        video_url = request.args.get("url")
        if not video_url:
            return jsonify({"error": "No URL provided"}), 400
    except Exception as e:
        return jsonify({"error": "Invalid request format"}), 400

    # Get quality preference from request
    quality = request.args.get("quality", "best")  # best, 4k, 1080p, 720p, 480p
    
    # Optimized format strings for faster downloads (prefer progressive/single file formats)
    format_options = {
        "4k": "best[height<=2160][acodec!=none][vcodec!=none]/bestvideo[height<=2160]+bestaudio/best[height<=2160]",
        "1080p": "best[height<=1080][acodec!=none][vcodec!=none]/bestvideo[height<=1080]+bestaudio/best[height<=1080]",
        "720p": "best[height<=720][acodec!=none][vcodec!=none]/bestvideo[height<=720]+bestaudio/best[height<=720]", 
        "480p": "best[height<=480][acodec!=none][vcodec!=none]/bestvideo[height<=480]+bestaudio/best[height<=480]",
        "best": "best[acodec!=none][vcodec!=none]/bestvideo+bestaudio/best"
    }
    
    selected_format = format_options.get(quality, format_options["best"])

    # Detect platform for optimized strategies
    is_instagram = "instagram.com" in video_url.lower()
    is_youtube = "youtube.com" in video_url.lower() or "youtu.be" in video_url.lower()
    is_tiktok = "tiktok.com" in video_url.lower()
    
    # Platform detection (silent)
    
    # URL preprocessing for better access
    if is_instagram:
        # Add embed parameter to bypass some restrictions
        if "?" in video_url:
            video_url += "&utm_source=ig_embed"
        else:
            video_url += "?utm_source=ig_embed"
    elif is_youtube:
        # Normalize YouTube URLs for better compatibility
        import re
        # Convert youtu.be to youtube.com format
        if "youtu.be" in video_url:
            video_id = video_url.split("youtu.be/")[-1].split("?")[0].split("&")[0]
            video_url = f"https://www.youtube.com/watch?v={video_id}"
        
        # Extract clean video ID and rebuild URL
        youtube_id_match = re.search(r'(?:v=|/)([a-zA-Z0-9_-]{11})', video_url)
        if youtube_id_match:
            video_id = youtube_id_match.group(1)
            video_url = f"https://www.youtube.com/watch?v={video_id}"
            # URL normalized silently
    
    if is_instagram:
        # Instagram alternative extraction methods
        strategies = [
            # Strategy 1: Try generic extractor (bypasses Instagram restrictions)
            {
                "format": "best[ext=mp4]/best",
                "age_limit": 999,
                "no_check_certificate": True,
                "ignoreerrors": True,
                "logger": QuietLogger(),
                "extractor_args": {
                    "generic": {
                        "force_generic_extractor": True,
                    }
                },
                "http_headers": {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                    "Accept": "*/*",
                    "Referer": "https://www.instagram.com/",
                }
            },
            # Strategy 2: Instagram mobile without cookies
            {
                "format": "best[ext=mp4]/best",
                "age_limit": 999,
                "no_check_certificate": True,
                "ignoreerrors": True,
                "logger": QuietLogger(),
                "http_headers": {
                    "User-Agent": "Instagram 219.0.0.12.117 Android (28/9; 420dpi; 1080x2220; samsung; SM-G975F; beyond2; exynos9820; en_US; 334448595)",
                    "Accept": "*/*",
                    "Accept-Language": "en-US,en;q=0.9",
                    "Accept-Encoding": "gzip, deflate",
                    "Referer": "https://www.instagram.com/",
                }
            },
            # Strategy 3: Instagram web clean
            {
                "format": "best[ext=mp4]/best",
                "age_limit": 999,
                "no_check_certificate": True,
                "ignoreerrors": True,
                "logger": QuietLogger(),
                "http_headers": {
                    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.5",
                    "Referer": "https://www.instagram.com/",
                }
            },
            # Strategy 4: Try with different URL format
            {
                "format": "best[ext=mp4]/best",
                "age_limit": 999,
                "no_check_certificate": True,
                "ignoreerrors": True,
                "logger": QuietLogger(),
                "http_headers": {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Accept": "*/*",
                }
            },
            # Strategy 5: Instagram alternative method
            {
                "use_instagram_alt": True,  # Custom flag for alternative method
            },
        ]
    else:
        # Advanced YouTube and Universal strategies
        strategies = []
        
        if is_youtube:
            # YouTube-specific advanced strategies with latest working methods
            strategies = [
                # Strategy 1: Latest iOS client (Most reliable for 2026)
                {
                    "format": selected_format,
                    "merge_output_format": "mp4",
                    "logger": QuietLogger(),
                    "extractor_args": {
                        "youtube": {
                            "player_client": ["ios"],
                            "skip": ["hls", "dash"],
                        }
                    },
                    "http_headers": {
                        "User-Agent": "com.google.ios.youtube/19.45.4 (iPhone16,2; U; CPU iOS 17_6_1 like Mac OS X;)",
                        "X-YouTube-Client-Name": "5",
                        "X-YouTube-Client-Version": "19.45.4",
                    }
                },
                # Strategy 2: Android client with po_token bypass
                {
                    "format": selected_format,
                    "merge_output_format": "mp4",
                    "logger": QuietLogger(),
                    "extractor_args": {
                        "youtube": {
                            "player_client": ["android"],
                            "skip": ["hls", "dash"],
                        }
                    },
                    "http_headers": {
                        "User-Agent": "com.google.android.youtube/19.45.38 (Linux; U; Android 13; en_US) gzip",
                        "X-YouTube-Client-Name": "3",
                        "X-YouTube-Client-Version": "19.45.38",
                    }
                },
                # Strategy 3: TV embedded client
                {
                    "format": selected_format,
                    "merge_output_format": "mp4",
                    "logger": QuietLogger(),
                    "extractor_args": {
                        "youtube": {
                            "player_client": ["tv_embedded"],
                            "skip": ["hls"],
                        }
                    },
                },
                # Strategy 4: Web with age bypass
                {
                    "format": selected_format,
                    "merge_output_format": "mp4",
                    "logger": QuietLogger(),
                    "age_limit": 999,
                    "extractor_args": {
                        "youtube": {
                            "player_client": ["web"],
                            "skip": ["hls", "dash"],
                        }
                    },
                    "http_headers": {
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                        "Accept-Language": "en-US,en;q=0.9",
                    }
                },
                # Strategy 5: Media connect client
                {
                    "format": selected_format,
                    "merge_output_format": "mp4",
                    "logger": QuietLogger(),
                    "extractor_args": {
                        "youtube": {
                            "player_client": ["mediaconnect"],
                        }
                    },
                },
            ]       "format": selected_format,
                    "merge_output_format": "mp4",
                    "logger": QuietLogger(),
                    "extractor_args": {
                        "youtube": {
                            "player_client": ["ios_embedded"],
                            "skip": ["hls", "dash"] if quality in ["480p", "720p"] else ["hls"],
                        }
                    },
                    "http_headers": {
                        "User-Agent": "com.google.ios.youtube/18.49.3 (iPhone15,2; U; CPU iOS 16_7_2 like Mac OS X;)",
                        "X-YouTube-Client-Name": "5",
                        "X-YouTube-Client-Version": "18.49.3",
                    }
                },
                # Strategy 6: Desktop with specific bypass
                {
                    "format": "best[height<=720][acodec!=none][vcodec!=none]/18/best" if quality in ["480p", "720p"] else selected_format,
                    "merge_output_format": "mp4",
                    "logger": QuietLogger(),
                    "extractor_args": {
                        "youtube": {
                            "player_client": ["web"],
                            "skip": ["hls", "dash"] if quality in ["480p", "720p"] else [],
                        }
                    },
                    "http_headers": {
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
                        "Accept-Language": "en-US,en;q=0.5",
                        "Cache-Control": "no-cache",
                    }
                },
                # Strategy 7: Use pytube as YouTube fallback
                {
                    "use_pytube": True,
                },
            ]
        else:
            # Universal strategies for other platforms
            strategies = [
                # Strategy 1: Fast progressive download
                {
                    "format": selected_format,
                    "merge_output_format": "mp4",
                    "logger": QuietLogger(),
                    "http_headers": {
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                        "Accept": "*/*",
                        "Accept-Language": "en-US,en;q=0.9",
                        "Accept-Encoding": "gzip, deflate, br",
                        "Connection": "keep-alive",
                    }
                },
                # Strategy 2: Mobile user agent
                {
                    "format": selected_format,
                    "merge_output_format": "mp4",
                    "logger": QuietLogger(),
                    "http_headers": {
                        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1",
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    }
                },
                # Strategy 3: Generic fallback
                {
                    "format": "best[ext=mp4]/best",
                    "merge_output_format": "mp4",
                    "logger": QuietLogger(),
                }
            ]

    for i, strategy in enumerate(strategies):
        try:
            temp_dir = tempfile.mkdtemp()
            
            # Special handling for Instagram alternative method
            if strategy.get("use_instagram_alt"):
                try:
                    import requests
                    import re
                    
                    # Try to extract video URL directly from Instagram page
                    headers = {
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
                        "Accept-Language": "en-US,en;q=0.9",
                        "Referer": "https://www.instagram.com/",
                    }
                    
                    response = requests.get(video_url, headers=headers, timeout=30)
                    if response.status_code == 200:
                        # Look for video URLs in the page source
                        video_patterns = [
                            r'"video_url":"([^"]+)"',
                            r'"src":"([^"]+\.mp4[^"]*)"',
                            r'videoUrl":"([^"]+)"',
                            r'"video_versions":\[{"url":"([^"]+)"',
                        ]
                        
                        for pattern in video_patterns:
                            matches = re.findall(pattern, response.text)
                            if matches:
                                video_direct_url = matches[0].replace('\\u0026', '&').replace('\\/', '/')
                                
                                # Download the video directly
                                video_response = requests.get(video_direct_url, headers=headers, timeout=60)
                                if video_response.status_code == 200:
                                    filename = f"{uuid.uuid4()}.mp4"
                                    output_path = os.path.join(temp_dir, filename)
                                    
                                    with open(output_path, 'wb') as f:
                                        f.write(video_response.content)
                                    
                                    return send_file(
                                        output_path,
                                        as_attachment=True,
                                        download_name=f"instagram_video.mp4"
                                    )
                                break
                except Exception:
                    pass  # Instagram alternative failed, try next strategy
            
            # Special handling for pytube fallback
            elif strategy.get("use_pytube"):
                try:
                    from pytube import YouTube
                    # Trying pytube fallback silently
                    
                    # Configure pytube with better settings
                    yt = YouTube(
                        video_url,
                        use_oauth=False,
                        allow_oauth_cache=False
                    )
                    
                    # Try to get the best quality based on user selection
                    if quality == "4k":
                        stream = yt.streams.filter(res="2160p", file_extension='mp4').first()
                    elif quality == "1080p":
                        stream = yt.streams.filter(res="1080p", file_extension='mp4').first()
                    elif quality == "720p":
                        stream = yt.streams.filter(res="720p", file_extension='mp4').first()
                    elif quality == "480p":
                        stream = yt.streams.filter(res="480p", file_extension='mp4').first()
                    else:
                        stream = None
                    
                    # Fallback to progressive streams
                    if not stream:
                        stream = yt.streams.filter(progressive=True, file_extension='mp4').order_by('resolution').desc().first()
                    
                    # Fallback to any mp4 stream
                    if not stream:
                        stream = yt.streams.filter(file_extension='mp4').order_by('resolution').desc().first()
                    
                    # Last resort - any stream
                    if not stream:
                        stream = yt.streams.first()
                    
                    if stream:
                        # Stream found silently
                        filename = f"{uuid.uuid4()}.{stream.mime_type.split('/')[-1]}"
                        output_path = os.path.join(temp_dir, filename)
                        stream.download(output_path=temp_dir, filename=filename)
                        
                        return send_file(
                            output_path,
                            as_attachment=True,
                            download_name=f"{yt.title}.{stream.mime_type.split('/')[-1]}"
                        )
                except ImportError:
                    pass  # pytube not available, skip this strategy
                except Exception as e:
                    pass  # pytube failed, try next strategy
            else:
                # Regular yt-dlp strategy
                output_path = os.path.join(temp_dir, f"{uuid.uuid4()}.%(ext)s")
                
                ydl_opts = {
                    "outtmpl": output_path,
                    "ffmpeg_location": get_ffmpeg_path(),
                    "no_warnings": True,
                    "quiet": True,
                    "logger": QuietLogger(),
                    "extract_flat": False,
                    "socket_timeout": 60,  # Increased timeout
                    "retries": 3,  # More retries
                    "fragment_retries": 10,  # Retry fragments
                    "ignoreerrors": True,
                    "no_check_certificate": True,
                    "age_limit": 999,  # Allow any age content
                    "force_json": False,
                    "skip_unavailable_fragments": True,
                    "concurrent_fragment_downloads": 4,  # Parallel downloads
                    "http_chunk_size": 10485760,  # 10MB chunks for faster download
                    "buffersize": 16384,  # 16KB buffer
                    "postprocessors": [{
                        "key": "FFmpegVideoConvertor",
                        "preferedformat": "mp4",
                    }],
                    "postprocessor_args": {
                        "ffmpeg": ["-loglevel", "error"]
                    },
                    "prefer_ffmpeg": True,
                    "keepvideo": False,
                    **{k: v for k, v in strategy.items() if k != "use_pytube"}
                }

                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(video_url, download=True)
                    
                    # Find the downloaded file
                    downloaded_file = None
                    for file in os.listdir(temp_dir):
                        if file.startswith(os.path.basename(output_path).split('.')[0]):
                            downloaded_file = os.path.join(temp_dir, file)
                            break
                    
                    if downloaded_file and os.path.exists(downloaded_file):
                        return send_file(
                            downloaded_file,
                            as_attachment=True,
                            download_name=f"{info.get('title','video')}.{downloaded_file.split('.')[-1]}"
                        )

        except Exception as e:
            # Only log actual critical errors, not expected failures
            error_msg = str(e).lower()
            if not any(x in error_msg for x in [
                'inappropriate', 'unavailable for certain audiences', 'unable to extract', 
                'video not available', 'requested format is not available', 'cannot parse data', 
                'unsupported url', 'status code 0', 'failed to extract any player response'
            ]):
                print(f"Download strategy {i+1} failed: {str(e)}")
            if i == len(strategies) - 1:  # Last strategy failed
                error_msg = str(e)
                if "instagram" in video_url.lower():
                    return jsonify({
                        "error": "Instagram download failed",
                        "details": "All Instagram bypass methods failed. This content may be completely inaccessible.",
                        "suggestion": "Try a different Instagram post or check if the URL is correct."
                    }), 400
                elif "tiktok" in video_url.lower():
                    return jsonify({
                        "error": "TikTok video unavailable",
                        "details": "This TikTok video cannot be downloaded. It may be private, deleted, or region-blocked.",
                        "suggestion": "Try a different TikTok video or use YouTube/Instagram instead."
                    }), 400
                elif "403" in error_msg or "Forbidden" in error_msg:
                    return jsonify({
                        "error": "Video access blocked",
                        "details": "This video is protected or restricted by the platform.",
                        "suggestion": "Try a different video or platform."
                    }), 400
                else:
                    return jsonify({
                        "error": "Download failed",
                        "details": "Unable to download this video. Please check the URL and try again.",
                        "suggestion": "Make sure the video is public and accessible."
                    }), 400
            continue  # Try next strategy

    return jsonify({"error": "Download failed with all strategies"}), 500

    


if __name__ == "__main__":
    app.run(debug=False, host="0.0.0.0", port=5000)

