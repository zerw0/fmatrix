"""
Last.fm API client
"""

import asyncio
import logging
import random
import time
from email.utils import parsedate_to_datetime
import aiohttp
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

BASE_URL = "https://ws.audioscrobbler.com/2.0"


class LastfmError(Exception):
    """A safe, actionable Last.fm failure for display to bot users."""


class LastfmAccessError(LastfmError):
    """An API access failure that should be shown to the bot's user."""


class LastfmClient:
    """Client for interacting with Last.fm API."""

    def __init__(self, api_key: str, api_secret: str):
        self.api_key = api_key
        self.api_secret = api_secret
        self.session: Optional[aiohttp.ClientSession] = None

    async def get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                headers={"User-Agent": "FMatrix/0.1.0"},
                timeout=aiohttp.ClientTimeout(total=10),
            )
        return self.session

    async def close(self):
        """Close the session."""
        if self.session and not self.session.closed:
            await self.session.close()

    @staticmethod
    async def _check_access(resp) -> Optional[Dict]:
        """Check JSON errors even when Last.fm returns a non-200 status."""
        try:
            data = await resp.json()
        except (ValueError, aiohttp.ContentTypeError):
            data = None

        error = data.get('lfm', data) if isinstance(data, dict) else {}
        error = error if isinstance(error, dict) else {}
        code = str(error.get('error', ''))
        message = str(error.get('message', '')).lower()
        if code == '12' or (error.get('error') and ('pro' in message.split() or 'subscription' in message)):
            raise LastfmAccessError(
                "Last.fm requires an active Pro subscription on the account that owns "
                "this bot's API key for this feature. Please contact the bot operator; "
                "you do not need your own Pro subscription. Scrobbling and token/session "
                "authentication remain exempt."
            )
        if code == '10':
            raise LastfmAccessError(
                "Last.fm rejected the bot's API key as invalid. "
                "Please ask the bot operator to check LASTFM_API_KEY."
            )
        if code == '26' or resp.status in {401, 403}:
            raise LastfmAccessError(
                "Last.fm denied access to this bot's API key. Please ask the bot operator "
                "to check the key's status and its owner's Pro subscription. Stats, search, "
                "now-playing reads, and love/unlove require Pro on the key owner's account; "
                "bot users do not need their own subscription."
            )
        return data

    async def _request(self, params: Dict) -> Optional[Dict]:
        """Make a request to Last.fm API."""
        params = {**params, 'api_key': self.api_key, 'format': 'json'}

        session = await self.get_session()
        timeout = aiohttp.ClientTimeout(total=10)
        max_attempts = 3

        for attempt in range(max_attempts):
            try:
                async with session.get(BASE_URL, params=params, timeout=timeout) as resp:
                    data = await self._check_access(resp)
                    code = str(data.get('error', '')) if isinstance(data, dict) else ''
                    retryable = resp.status in {429, 500, 502, 503, 504} or code in {'8', '11', '16', '29'}
                    if resp.status == 200 and not retryable:
                        return data

                    if retryable:
                        if attempt < max_attempts - 1:
                            backoff = (0.5 * (2 ** attempt)) + random.uniform(0, 0.2)
                            retry_after = resp.headers.get('Retry-After')
                            if retry_after:
                                try:
                                    delay = float(retry_after)
                                except ValueError:
                                    try:
                                        delay = parsedate_to_datetime(retry_after).timestamp() - time.time()
                                    except (ValueError, TypeError, OverflowError):
                                        delay = backoff
                                backoff = min(60, max(backoff, delay))
                            logger.warning(
                                "Last.fm API retryable error %s, retrying in %.2fs",
                                resp.status,
                                backoff,
                            )
                            await asyncio.sleep(backoff)
                            continue
                        raise LastfmError("Last.fm is temporarily unavailable or rate limiting this bot. Please try again later.")

                    logger.error(f"Last.fm API error: {resp.status}")
                    return None
            except LastfmError:
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
                if attempt < max_attempts - 1:
                    backoff = (0.5 * (2 ** attempt)) + random.uniform(0, 0.2)
                    logger.warning("Last.fm transport failure, retrying in %.2fs (%s)", backoff, type(e).__name__)
                    await asyncio.sleep(backoff)
                    continue
                logger.error("Last.fm transport failure (%s)", type(e).__name__)
                raise LastfmError("Could not reach Last.fm. Please try again later.") from None

        return None

    async def get_user_info(self, username: str) -> Optional[Dict]:
        """Get user info from Last.fm."""
        data = await self._request({
            'method': 'user.getinfo',
            'user': username
        })

        if data and 'user' in data:
            return data['user']
        return None

    async def get_top_artists(self, username: str, period: str = 'overall', limit: int = 10) -> List[Dict]:
        """Get user's top artists."""
        # Normalize period: 7days -> 7day (Last.fm API compatibility)
        period = period.replace('7days', '7day')
        data = await self._request({
            'method': 'user.gettopartists',
            'user': username,
            'period': period,
            'limit': limit
        })

        if data and 'topartists' in data:
            artists = data['topartists'].get('artist', [])
            if isinstance(artists, dict):
                return [artists]
            return artists
        return []

    async def get_top_tracks(self, username: str, period: str = 'overall', limit: int = 10) -> List[Dict]:
        """Get user's top tracks."""
        # Normalize period: 7days -> 7day (Last.fm API compatibility)
        period = period.replace('7days', '7day')
        data = await self._request({
            'method': 'user.gettoptracks',
            'user': username,
            'period': period,
            'limit': limit
        })

        if data and 'toptracks' in data:
            tracks = data['toptracks'].get('track', [])
            if isinstance(tracks, dict):
                return [tracks]
            return tracks
        return []

    async def get_top_albums(self, username: str, period: str = 'overall', limit: int = 10) -> List[Dict]:
        """Get user's top albums."""
        # Normalize period: 7days -> 7day (Last.fm API compatibility)
        period = period.replace('7days', '7day')
        data = await self._request({
            'method': 'user.gettopalbums',
            'user': username,
            'period': period,
            'limit': limit
        })

        if data and 'topalbums' in data:
            albums = data['topalbums'].get('album', [])
            if isinstance(albums, dict):
                return [albums]
            return albums
        return []

    async def get_recent_tracks(self, username: str, limit: int = 10) -> List[Dict]:
        """Get user's recent tracks."""
        data = await self._request({
            'method': 'user.getrecenttracks',
            'user': username,
            'limit': limit
        })

        if data and 'recenttracks' in data:
            tracks = data['recenttracks'].get('track', [])
            if isinstance(tracks, dict):
                return [tracks]
            return tracks
        return []

    async def get_user_stats(self, username: str) -> Optional[Dict]:
        """Get user's overall stats."""
        user_info = await self.get_user_info(username)
        if not user_info:
            return None

        stats = {
            'username': user_info.get('name'),
            'real_name': user_info.get('realname', 'N/A'),
            'play_count': int(user_info.get('playcount', 0)),
            'artist_count': int(user_info.get('artist_count', 0)),
            'track_count': int(user_info.get('track_count', 0)),
            'album_count': int(user_info.get('album_count', 0)),
        }

        return stats

    async def search_artist(self, artist_name: str, limit: int = 10) -> List[Dict]:
        """Search for an artist."""
        data = await self._request({
            'method': 'artist.search',
            'artist': artist_name,
            'limit': limit
        })

        if data and 'results' in data and 'artistmatches' in data['results']:
            artists = data['results']['artistmatches'].get('artist', [])
            if isinstance(artists, dict):
                return [artists]
            return artists
        return []

    async def search_track(self, track_name: str, limit: int = 10) -> List[Dict]:
        """Search for a track."""
        data = await self._request({
            'method': 'track.search',
            'track': track_name,
            'limit': limit
        })

        if data and 'results' in data and 'trackmatches' in data['results']:
            tracks = data['results']['trackmatches'].get('track', [])
            if isinstance(tracks, dict):
                return [tracks]
            return tracks
        return []

    async def search_album(self, album_name: str, limit: int = 10) -> List[Dict]:
        """Search for an album."""
        data = await self._request({
            'method': 'album.search',
            'album': album_name,
            'limit': limit
        })

        if data and 'results' in data and 'albummatches' in data['results']:
            albums = data['results']['albummatches'].get('album', [])
            if isinstance(albums, dict):
                return [albums]
            return albums
        return []

    async def get_artist_info(self, artist_name: str, username: str = None) -> Optional[Dict]:
        """Get detailed info about an artist including image and genre.

        If username is provided, includes that user's playcount for the artist.
        """
        params = {
            'method': 'artist.getinfo',
            'artist': artist_name
        }
        if username:
            params['username'] = username

        data = await self._request(params)

        if data and 'artist' in data:
            return data['artist']
        return None

    async def get_artist_top_albums(self, artist_name: str, limit: int = 10) -> List[Dict]:
        """Get an artist's top albums."""
        data = await self._request({
            'method': 'artist.gettopalbums',
            'artist': artist_name,
            'limit': limit
        })

        if data and 'topalbums' in data and 'album' in data['topalbums']:
            albums = data['topalbums']['album']
            if isinstance(albums, dict):
                return [albums]
            return albums
        return []

    async def get_album_info(self, artist_name: str, album_name: str, username: str = None) -> Optional[Dict]:
        """Get detailed info about an album.

        If username is provided, includes that user's playcount for the album.
        """
        params = {
            'method': 'album.getinfo',
            'artist': artist_name,
            'album': album_name
        }
        if username:
            params['username'] = username

        data = await self._request(params)

        if data and 'album' in data:
            return data['album']
        return None

    async def get_now_playing(self, username: str) -> Optional[Dict]:
        """Get user's currently playing track, or None if nothing is scrobbling right now."""
        tracks = await self.get_recent_tracks(username, limit=1)
        if tracks:
            track = tracks[0]
            attr = track.get('@attr', {})
            if attr.get('nowplaying') == 'true':
                return track
        return None

    async def get_track_info(self, artist_name: str, track_name: str, username: str = None) -> Optional[Dict]:
        """Get detailed info about a track."""
        params = {
            'method': 'track.getinfo',
            'artist': artist_name,
            'track': track_name
        }
        if username:
            params['username'] = username

        data = await self._request(params)

        if data and 'track' in data:
            return data['track']
        return None

    async def get_user_loved_tracks(self, username: str, limit: int = 10) -> List[Dict]:
        """Get user's loved tracks."""
        data = await self._request({
            'method': 'user.getlovedtracks',
            'user': username,
            'limit': limit
        })

        if data and 'lovedtracks' in data:
            tracks = data['lovedtracks'].get('track', [])
            if isinstance(tracks, dict):
                return [tracks]
            return tracks
        return []

    async def love_track(self, artist_name: str, track_name: str, session_key: str) -> bool:
        """Love a track (requires authenticated session)."""
        logger.info(f"Loving track: {track_name} by {artist_name}")

        sig_params = {
            'method': 'track.love',
            'artist': artist_name,
            'track': track_name,
            'sk': session_key,
            'api_key': self.api_key
        }

        params = {
            'method': 'track.love',
            'artist': artist_name,
            'track': track_name,
            'sk': session_key,
            'api_key': self.api_key,
            'api_sig': self._get_api_signature(sig_params),
            'format': 'json'
        }

        logger.info(f"Sending love_track: method={params['method']}, artist={params['artist']}, track={params['track']}")

        session = await self.get_session()
        try:
            async with session.post(BASE_URL, data=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                data = await self._check_access(resp)
                logger.info(f"Last.fm love track response status: {resp.status}")
                if resp.status == 200:

                    # Check if response is wrapped in 'lfm' key
                    if isinstance(data, dict):
                        # Try to extract from lfm wrapper
                        if 'lfm' in data:
                            lfm_data = data['lfm']
                        else:
                            lfm_data = data

                        # Check for status
                        if lfm_data.get('status') == 'ok':
                            logger.info(f"Successfully loved {track_name} by {artist_name}")
                            return True
                        # Empty response {} often means success with no data
                        elif not data and resp.status == 200:
                            logger.info(f"Empty response from love_track - treating as success")
                            return True
                        else:
                            logger.warning("Unexpected response from track.love")
                            # Check if error key exists
                            if 'error' in data or 'error' in lfm_data:
                                logger.error(f"Last.fm error: {data.get('error') or lfm_data.get('error')}")
                            return False
                else:
                    logger.error(f"Last.fm love track error: {resp.status}")
        except LastfmAccessError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            logger.error("track.love transport failure (%s)", type(e).__name__)

        return False

    async def unlove_track(self, artist_name: str, track_name: str, session_key: str) -> bool:
        """Unlove a track (requires authenticated session)."""
        logger.info(f"Unloving track: {track_name} by {artist_name}")

        sig_params = {
            'method': 'track.unlove',
            'artist': artist_name,
            'track': track_name,
            'sk': session_key,
            'api_key': self.api_key
        }

        params = {
            'method': 'track.unlove',
            'artist': artist_name,
            'track': track_name,
            'sk': session_key,
            'api_key': self.api_key,
            'api_sig': self._get_api_signature(sig_params),
            'format': 'json'
        }

        session = await self.get_session()
        try:
            async with session.post(BASE_URL, data=params, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                data = await self._check_access(resp)
                logger.info(f"Last.fm unlove track response status: {resp.status}")
                if resp.status == 200:
                    # Check if response contains status: ok
                    if isinstance(data, dict) and data.get('status') == 'ok':
                        logger.info(f"Successfully unloved {track_name} by {artist_name}")
                        return True
                    else:
                        logger.warning("Unexpected response from track.unlove")
                        return False
                else:
                    logger.error(f"Last.fm unlove track error: {resp.status}")
        except LastfmAccessError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            logger.error("track.unlove transport failure (%s)", type(e).__name__)

        return False

    def _get_api_signature(self, params: Dict) -> str:
        """Generate API signature for authenticated requests."""
        import hashlib
        # Sort params and create signature string
        items = sorted(params.items())
        sig_string = ''.join([f"{k}{v}" for k, v in items]) + self.api_secret
        return hashlib.md5(sig_string.encode()).hexdigest()

    async def get_auth_token(self) -> Optional[str]:
        """Get an authorization token for the auth flow."""
        sig_params = {
            'method': 'auth.gettoken',
            'api_key': self.api_key
        }

        params = {
            'method': 'auth.gettoken',
            'api_key': self.api_key,
            'api_sig': self._get_api_signature(sig_params),
            'format': 'json'
        }

        data = await self._request(params)

        if data and 'token' in data:
            return data['token']

        logger.error("Failed to get auth token")
        return None

    async def get_session_from_token(self, token: str) -> Optional[str]:
        """Exchange an authorized token for a session key."""
        sig_params = {
            'method': 'auth.getsession',
            'token': token,
            'api_key': self.api_key
        }

        params = {
            'method': 'auth.getsession',
            'token': token,
            'api_key': self.api_key,
            'api_sig': self._get_api_signature(sig_params),
            'format': 'json'
        }

        data = await self._request(params)

        if data and 'session' in data:
            session = data['session']
            if 'key' in session:
                return session['key']

        logger.error("Failed to exchange auth token for a session")
        return None

    def get_auth_url(self, token: str) -> str:
        """Get the Last.fm authorization URL for a token."""
        return f"https://www.last.fm/api/auth/?api_key={self.api_key}&token={token}"
