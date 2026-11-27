import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
from nio.responses import RoomCreateResponse, RoomSendResponse

from bot import FMatrixBot
from bot_commands import CommandHandler
from bot_commands.lastfm import LastfmCommandsMixin
from bot_commands.router import CommandRouterMixin
from database import Database
from lastfm_client import LastfmClient, LastfmError
from main import health_check_loop
from spotify_client import SpotifyClient
import test_lastfm_access


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_heartbeat_uses_configured_data_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory) / 'custom' / 'data'
            with patch('main.asyncio.sleep', new_callable=AsyncMock, side_effect=asyncio.CancelledError):
                with self.assertRaises(asyncio.CancelledError):
                    await health_check_loop(data_dir)
            self.assertGreater(float((data_dir / 'health').read_text()), 0)

    async def test_artist_leaderboard_escapes_external_text(self):
        db = SimpleNamespace(
            get_all_users_in_room=AsyncMock(return_value={'@listener:example.org': 'listener'}),
            get_cached_playcount=AsyncMock(return_value=10),
        )
        lastfm = SimpleNamespace(
            search_artist=AsyncMock(return_value=[{'name': '<Artist>'}]),
            get_artist_info=AsyncMock(return_value={'tags': {'tag': [{'name': '<Genre>'}]}}),
            get_artist_top_albums=AsyncMock(return_value=[]),
        )
        handler = CommandHandler(db, lastfm, None, None, None, SimpleNamespace(command_prefix='!'))
        client = SimpleNamespace(room_send=AsyncMock())
        room = SimpleNamespace(room_id='room', users={'@listener:example.org': object()})
        await handler.who_knows(room, '@listener:example.org', ['<Artist>'], client)
        body = client.room_send.await_args.kwargs['content']['formatted_body']
        self.assertIn('&lt;Artist&gt;', body)
        self.assertIn('&lt;Genre&gt;', body)
        self.assertNotIn('<Artist>', body)

    async def test_spotify_search_uses_worker_thread(self):
        client = SpotifyClient('id', 'secret')
        loop_thread = threading.get_ident()
        worker_threads = []

        def search(**kwargs):
            worker_threads.append(threading.get_ident())
            return {'tracks': {'items': [{'name': 'Song'}]}}

        client.client = MagicMock()
        client.client.search.side_effect = search
        self.assertEqual(await client.search_track('query'), [{'name': 'Song'}])
        self.assertNotEqual(worker_threads[0], loop_thread)
        client._session = MagicMock()
        session = client._session
        await client.close()
        session.close.assert_called_once()
        self.assertIsNone(client.client)

    async def test_shutdown_cancels_cleanup_and_closes_all_resources(self):
        bot = object.__new__(FMatrixBot)
        task = asyncio.create_task(asyncio.sleep(3600))
        bot._cleanup_task = task
        resources = [SimpleNamespace(close=AsyncMock()) for _ in range(6)]
        bot.lastfm, bot.discogs, bot.spotify, bot.lyrics, bot.db, bot.client = resources
        resources[0].close.side_effect = RuntimeError('failure')
        with self.assertLogs('bot', level='ERROR'):
            await bot.close()
        self.assertTrue(task.cancelled())
        for resource in resources:
            resource.close.assert_awaited_once()

    async def test_startup_failure_releases_resources(self):
        bot = object.__new__(FMatrixBot)
        bot.setup_client = AsyncMock(side_effect=RuntimeError('startup failed'))
        bot.close = AsyncMock()
        with self.assertRaises(RuntimeError):
            await bot.run()
        bot.close.assert_awaited_once()

    async def test_login_failure_releases_resources(self):
        bot = object.__new__(FMatrixBot)
        bot.setup_client = AsyncMock()
        bot.check_homeserver = AsyncMock()
        bot.login = AsyncMock(return_value=False)
        bot.close = AsyncMock()
        bot.db, bot.lastfm, bot.discogs, bot.spotify, bot.lyrics, bot.config = [None] * 6
        with patch('bot.CommandHandler'), self.assertLogs('bot', level='ERROR'):
            self.assertFalse(await bot.run())
        bot.close.assert_awaited_once()

    async def test_expired_auth_token_is_not_returned(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Database(str(Path(directory) / 'test.db'))
            try:
                await db.init()
                await db.store_auth_token('@listener:example.org', 'token')
                self.assertEqual(await db.get_auth_token('@listener:example.org'), 'token')
                await db.db.execute("UPDATE auth_tokens SET created_at = datetime('now', '-11 minutes')")
                await db.db.commit()
                self.assertIsNone(await db.get_auth_token('@listener:example.org'))
            finally:
                await db.close()

    async def test_failed_dm_never_posts_authorization_link_to_room(self):
        handler = LastfmCommandsMixin()
        handler.db = SimpleNamespace(delete_auth_token=AsyncMock())
        handler.send_message = AsyncMock()
        client = SimpleNamespace(room_create=AsyncMock(return_value=object()))
        await handler._send_auth_message('room', '@listener:example.org', 'secret-token-url', client)
        handler.db.delete_auth_token.assert_awaited_once_with('@listener:example.org')
        self.assertNotIn('secret-token-url', str(handler.send_message.await_args_list))

    async def test_successful_dm_contains_authorization_link_only_in_dm(self):
        handler = LastfmCommandsMixin()
        handler.db = SimpleNamespace(delete_auth_token=AsyncMock())
        handler.send_message = AsyncMock()
        client = SimpleNamespace(
            room_create=AsyncMock(return_value=RoomCreateResponse('private-room')),
            room_send=AsyncMock(return_value=RoomSendResponse('event', 'private-room')),
        )
        await handler._send_auth_message('shared-room', '@listener:example.org', 'secret-token-url', client)
        self.assertEqual(client.room_send.await_args.args[0], 'private-room')
        self.assertNotIn('secret-token-url', str(handler.send_message.await_args_list))
        handler.db.delete_auth_token.assert_not_awaited()

    async def test_session_key_command_is_not_logged(self):
        router = CommandRouterMixin()
        router.config = SimpleNamespace(command_prefix='!')
        router.normalize_command = lambda command: command
        router.set_session_key = AsyncMock()
        with self.assertLogs('bot_commands.router', level='DEBUG') as logs:
            await router.handle_command(object(), '@listener:example.org', '!lastfm sessionkey sensitive-key', object())
        self.assertNotIn('sensitive-key', '\n'.join(logs.output))

    async def test_closed_http_session_is_recreated(self):
        client = LastfmClient('key', 'secret')
        first = await client.get_session()
        await client.close()
        second = await client.get_session()
        try:
            self.assertIsNot(first, second)
            self.assertFalse(second.closed)
        finally:
            await client.close()


class RenderingTests(unittest.TestCase):
    def test_html_and_attributes_are_escaped(self):
        render = LastfmCommandsMixin._markdown_to_html
        result = render('<img src=x onerror=alert(1)> [link](https://example.org/"test)')
        self.assertNotIn('<img', result)
        self.assertIn('&lt;img', result)
        self.assertIn('&quot;test', result)

    def test_unsafe_links_are_not_rendered(self):
        self.assertNotIn('href=', LastfmCommandsMixin._markdown_to_html('[link](javascript:alert(1))'))

    def test_code_is_escaped_once(self):
        self.assertEqual(LastfmCommandsMixin._markdown_to_html('`<username>`'), '<code>&lt;username&gt;</code>')


class RetryTests(unittest.IsolatedAsyncioTestCase):
    def make_client(self, status, payload):
        return test_lastfm_access.LastfmAccessTests.make_client(self, status, payload)

    async def test_json_rate_limit_is_retried_and_honors_retry_after(self):
        client = self.make_client(200, {'error': 29})
        response = client.session.get.return_value.__aenter__.return_value
        response.headers = {'Retry-After': '5'}
        response.json.side_effect = [{'error': 29}, {'recenttracks': {'track': []}}]
        with patch('lastfm_client.asyncio.sleep', new_callable=AsyncMock) as sleep:
            self.assertEqual(await client.get_recent_tracks('listener'), [])
        self.assertEqual(client.session.get.call_count, 2)
        sleep.assert_awaited_once_with(5)

    async def test_persistent_service_failure_reports_error(self):
        client = self.make_client(503, {})
        with patch('lastfm_client.asyncio.sleep', new_callable=AsyncMock):
            with self.assertRaisesRegex(LastfmError, 'temporarily unavailable'):
                await client.get_recent_tracks('listener')
        self.assertEqual(client.session.get.call_count, 3)

    async def test_transport_error_does_not_leak_url_or_key(self):
        client = self.make_client(200, {})
        client.session.get.side_effect = aiohttp.ClientError('https://example.org/?api_key=secret')
        with patch('lastfm_client.asyncio.sleep', new_callable=AsyncMock), self.assertLogs('lastfm_client') as logs:
            with self.assertRaises(LastfmError) as error:
                await client.get_recent_tracks('listener')
        self.assertNotIn('secret', str(error.exception))
        self.assertNotIn('secret', '\n'.join(logs.output))
