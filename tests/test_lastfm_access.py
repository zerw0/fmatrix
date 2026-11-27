import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from lastfm_client import LastfmAccessError, LastfmClient
from bot_commands.router import CommandRouterMixin


class LastfmAccessTests(unittest.IsolatedAsyncioTestCase):
    def make_client(self, status, payload):
        response = MagicMock(status=status, headers={})
        response.json = AsyncMock(return_value=payload)
        context = MagicMock()
        context.__aenter__ = AsyncMock(return_value=response)
        context.__aexit__ = AsyncMock(return_value=False)
        client = LastfmClient('test-key', 'test-secret')
        client.session = MagicMock(closed=False)
        client.session.get.return_value = context
        client.session.post.return_value = context
        return client

    async def test_access_errors_are_not_empty_stats_or_retried(self):
        for status in (200, 403):
            for code in (10, 12, 26, '26'):
                with self.subTest(status=status, code=code):
                    client = self.make_client(status, {'error': code})
                    with self.assertRaises(LastfmAccessError):
                        await client.get_user_stats('listener')
                    self.assertEqual(client.session.get.call_count, 1)

    async def test_new_subscription_error_message(self):
        client = self.make_client(400, {
            'error': 99, 'message': 'An active Pro subscription is required',
        })
        with self.assertRaisesRegex(LastfmAccessError, 'owns this bot'):
            await client.get_recent_tracks('listener')

    async def test_plain_http_denial(self):
        client = self.make_client(403, None)
        client.session.get.return_value.__aenter__.return_value.json.side_effect = ValueError
        with self.assertRaisesRegex(LastfmAccessError, 'denied access'):
            await client.get_recent_tracks('listener')

    async def test_missing_user_keeps_existing_behavior(self):
        client = self.make_client(200, {'error': 6, 'message': 'User not found'})
        self.assertIsNone(await client.get_user_stats('missing'))

    async def test_successful_read(self):
        client = self.make_client(200, {'recenttracks': {'track': [{'name': 'Song'}]}})
        self.assertEqual(await client.get_recent_tracks('listener'), [{'name': 'Song'}])

    async def test_authentication_is_not_blocked(self):
        client = self.make_client(200, {'token': 'token'})
        self.assertEqual(await client.get_auth_token(), 'token')
        client = self.make_client(200, {'session': {'key': 'session'}})
        self.assertEqual(await client.get_session_from_token('token'), 'session')

    async def test_write_access_errors_propagate(self):
        for method in ('love_track', 'unlove_track'):
            for status, payload in ((200, {'lfm': {'error': 12}}), (403, {'error': 26})):
                with self.subTest(method=method, status=status):
                    client = self.make_client(status, payload)
                    with self.assertRaises(LastfmAccessError):
                        await getattr(client, method)('Artist', 'Song', 'session')
                    self.assertEqual(client.session.post.call_count, 1)

    async def test_successful_writes(self):
        for method in ('love_track', 'unlove_track'):
            client = self.make_client(200, {'status': 'ok'})
            self.assertTrue(await getattr(client, method)('Artist', 'Song', 'session'))

    async def test_suspended_key_is_not_claimed_to_be_a_pro_error(self):
        client = self.make_client(200, {'error': 26})
        with self.assertRaises(LastfmAccessError) as error:
            await client.get_recent_tracks('listener')
        self.assertIn("check the key's status", str(error.exception))
        self.assertNotIn('requires an active Pro', str(error.exception))

    async def test_command_reports_access_error_once(self):
        router = CommandRouterMixin()
        router.config = SimpleNamespace(command_prefix='!')
        router.normalize_command = lambda command: command
        router.show_stats = AsyncMock(side_effect=LastfmAccessError('Contact the bot operator'))
        router.send_message = AsyncMock()
        room, matrix_client = object(), object()
        await router.handle_command(room, '@listener:example.org', '!lastfm stats', matrix_client)
        router.send_message.assert_awaited_once_with(
            room, '❌ Contact the bot operator', matrix_client,
        )
