# FMatrix

A Matrix bot that shows your Last.fm stats and Discogs collection directly in your rooms. Check your top artists, see what you've been listening to, browse your vinyl collection, and compete with friends on leaderboards.

## Requirements

Python 3.11 or newer is required for local installs. The Docker image uses Python 3.14.

Here's what you need:

**1. Last.fm API credentials**
   - Go to https://www.last.fm/api/account/create
   - Make an app and copy your API Key and Secret

> [!CAUTION]
> Starting December 1, 2026, the account that owns FMatrix's Last.fm API key must have an active Last.fm Pro subscription for the bot's stats, search, now-playing display, and love/unlove features. People using the bot do not need their own Pro subscription.
>
> Last.fm's revised policy allows existing keys to keep using `track.scrobble`, `track.updateNowPlaying`, `track.removeNowPlaying`, `auth.getSession`, and `auth.getToken` without Pro. All other API methods and creating a new API key require Pro; once created, a key can continue scrobbling after its owner's subscription ends. FMatrix reads now-playing data through `user.getRecentTracks`, which is not exempt. See the [Last.fm announcement](https://support.last.fm/t/api-keys-will-require-pro-from-1st-december/121030).

**2. Discogs User Token (Optional)**
   - Go to https://www.discogs.com/settings/developers
   - Generate a new token for personal use
   - Copy the token for your `.env` file

**3. Spotify API credentials (Optional)**
   - Go to https://developer.spotify.com/dashboard
   - Create an app and copy your Client ID and Client Secret
   - Copy them for your `.env` file

**4. Matrix bot account**
   - Register a bot account on your homeserver (matrix.org works)
   - You'll need the full user ID like `@fmatrix:matrix.org` and password

**5. Setup**

Either use a config file (same format as `.env.example`) or set environment variables.

**Option A – config file**
```bash
git clone https://github.com/zerw0/fmatrix
cd fmatrix
cp .env.example .env
nano .env  # add your credentials
```

Your `.env` should look like:
```
MATRIX_HOMESERVER=https://matrix.org
MATRIX_USER_ID=@yourbot:matrix.org
MATRIX_PASSWORD=your_password
LASTFM_API_KEY=get_this_from_lastfm
LASTFM_API_SECRET=get_this_too
DISCOGS_USER_TOKEN=optional_discogs_token
SPOTIFY_CLIENT_ID=optional_spotify_clientid
SPOTIFY_CLIENT_SECRET=optional_spotify_secret
```
**Option B – environment variables**
Export `MATRIX_*`, `LASTFM_*`, etc. (see Config section below).

**4. Run it**

With Docker:
```bash
docker compose up -d
```
(Uses `.env` via `env_file`; see docker-compose section.)

The container runs as UID/GID `10001:10001`. Before starting or upgrading a
Docker installation with `./data` mounted, make that directory writable by this user:

```bash
sudo mkdir -p data
sudo chown -R 10001:10001 data
```

The database, rotating logs, and health heartbeat all use `DATA_DIR`. Build contexts
exclude local credentials and data; the image copies only application source.

Or with Python using a config file:
```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
python main.py --config .env
# Optional console command: python -m pip install --no-deps -e .
```

Or with Python using only environment variables:
```bash
export MATRIX_PASSWORD=… LASTFM_API_KEY=…  # etc.
fmatrix
```

**5. Use it**
   - Invite the bot to a room
   - Link your Last.fm: `!fm link your_username`
   - Try it out: `!fm s`

## Commands

All commands start with `!fm` (or use shortcuts). Here's what works:

**Your stats:**
- `!fm stats` or `!s` - Your listening overview (scrobbles, artists, tracks, albums)
- `!fm recent` or `!r` - Last 7 tracks you listened to
- `!fm tar [period]` - Top artists
- `!fm ta [period]` - Top albums
- `!fm tt [period]` - Top tracks

**Who knows:**
- `!fm wk Arctic Monkeys` - Who in this room knows Arctic Monkeys?
- `!fm wkt Song Name` - Who in this room knows this track?
- `!fm wka Album Name` - Who in this room knows this album?

**Room stuff:**
- `!fm lb` - Leaderboard by scrobbles
- `!fm lb artistcount` - Who has the most unique artists
- `!fm lb trackcount` - Who has the most unique tracks

**Setup:**
- `!fm link username` or `!l username` - Connect your Last.fm
- `!fm help` or `!?` - Show all commands

**Discogs (if configured):**
- `!dg link username` - Connect your Discogs account
- `!dg stats` - Show your collection and wantlist stats
- `!dg collection [page]` - Browse your collection (10 items per page)
- `!dg wantlist [page]` - Browse your wantlist (10 items per page)
- `!dg search query` - Search Discogs database
- `!dg artist name` - Get artist info
- `!dg release name` - Get release info
- `!dg help` - Show Discogs help

**Spotify (if configured):**
- `!spotify` or `!sp` - Get Spotify link for your now playing track
- `!spotify Artist - Track` - Search for a track and get Spotify link

**Time periods:** (add to any stat command)
```
7d, 7day, 7days     → Last week
1m, 1month          → Last month
3m, 3month          → Last 3 months
6m, 6month          → Last 6 months
12m, 12month        → Last year
overall, 1y, all    → All time (default)
```

**Examples:**
```
!ta 7d              Top albums from this week
!tt 1m              Top tracks from this month
!s                  Your stats
!wk Beyoncé         Who in this room knows Beyoncé? (shows image if available)
!lb                 Who in this room has the most scrobbles?
```

## What's Inside

```
main.py              Starts everything
bot.py              Matrix client stuff
bot_commands/       Split command logic (router/base/lastfm/discogs)
lastfm_client.py    Talks to Last.fm's API
discogs_client.py   Talks to Discogs API
spotify_client.py   Talks to Spotify's API
database.py         SQLite for caching and user links
config.py           Reads env vars and optional .env-format config file
```

The bot stores two things in SQLite:
- Which Matrix users are linked to which Last.fm accounts
- Which Matrix users are linked to which Discogs accounts (if configured)
- Cached stats so we don't hammer Last.fm's API

## Config

Configuration is read from **environment variables**. You can optionally use an **.env-format config file** (see `.env.example`); values in the file override the same options set in the environment.

**Ways to supply config:**
- **Config file:** `fmatrix --config /path/to/config.env` or set `CONFIG_FILE=/path/to/config.env`
- **Environment:** export the variables (e.g. in your shell or via Docker `env_file` / `environment`)

**Options** (same keys in env or in the config file):

```bash
MATRIX_HOMESERVER=https://matrix.org        # Your Matrix server
MATRIX_USER_ID=@bot:matrix.org              # Bot account
MATRIX_PASSWORD=hunter2                      # Bot password
LASTFM_API_KEY=abc123                        # From Last.fm
LASTFM_API_SECRET=def456                     # Also from Last.fm
DISCOGS_USER_TOKEN=xyz789                    # Optional: From Discogs
SPOTIFY_CLIENT_ID=abc123                     # Optional: From Spotify Developer Dashboard
SPOTIFY_CLIENT_SECRET=def456                 # Optional: From Spotify Developer Dashboard
COMMAND_PREFIX=!                             # Change if you want
LOG_LEVEL=INFO                               # DEBUG for more logs
DATA_DIR=/data                               # Where to save the database
AUTO_JOIN_ROOMS=                             # Comma-separated room IDs/aliases to auto-join
```

## Notes

- The bot caches stats to reduce API traffic and retries temporary Last.fm failures with bounded backoff and Retry-After handling.
- Artist search tries to show images when available (falls back to album art)
- Leaderboards only work with people in the same room
- API secrets, session keys, and pending authorization tokens are private. Keep the config file and data directory restricted to the bot operator.
- Discogs integration is optional - the bot works fine without it
- Discogs commands require a user token (free from Discogs settings)
- Spotify integration is optional - get Spotify links for tracks (requires Spotify API credentials)

## Credits

Inspired by [fmbot.xyz](https://fmbot.xyz/) (the Discord one). Built this because Matrix needed one too.

## Development checks and dependency updates

`pyproject.toml` declares direct dependencies. `requirements.txt` locks the full
runtime dependency tree, with hashes, for Python 3.11+ on supported platforms.
Nix uses its separately pinned `nixpkgs` input and runs the same regression tests.

```bash
python -m unittest discover -s tests -v
python -m pip check
uvx ruff check --select E9,F63,F7,F82 .
# Install maintenance tools in a separate virtual environment or use uvx.
uv pip compile pyproject.toml --universal --generate-hashes --upgrade --output-file requirements.txt
uvx pip-audit --no-deps --disable-pip -r requirements.txt
nix flake update nixpkgs
```

GitHub checks Python 3.11 and 3.14 before publishing. Forgejo builds the Docker
`test` stage and audits the locked dependencies before publishing. Authorization
links are sent privately; failed DM delivery cancels the pending token instead
of exposing its link in the room.
