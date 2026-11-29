# Instagram Reels integration

This app only displays public Instagram Reels returned by Meta's approved
hashtag APIs. It does not scrape Instagram, download videos, or create a
personalized/global Instagram feed. A media item is accepted only when Meta
returns a video permalink in the official `/reel/` URL format. The app keeps
minimal discovery metadata for 24 hours and requests oEmbed HTML only when a
viewer opens a Reel.

## Meta prerequisites

Before configuring live access, obtain Meta App Review approval for Instagram
Public Content Access and `instagram_basic`, plus Meta oEmbed Read for embeds.
The connected query account must be an Instagram Business or Creator account
with the permissions required by the selected Meta login flow. Meta's hashtag
limit is 30 unique hashtags per account per rolling seven-day period.

Meta documents broader inclusion of Reels in `top_media` beginning February
16, 2027. Before that date, the API may return no Reel permalinks even when
sources are configured. Approval for a general-purpose random entertainment
feed is not guaranteed.

## Server environment

Set these variables in the server environment or secret manager; do not commit
tokens or secrets:

- `META_INSTAGRAM_USER_ID`: numeric Business/Creator account ID.
- `META_INSTAGRAM_ACCESS_TOKEN`: approved user access token for hashtag calls.
- `META_APP_ID` and `META_APP_SECRET`: used server-side to form the app access
  token for oEmbed.
- `META_GRAPH_API_VERSION`: optional; defaults to `v27.0`.
- `DJANGO_SECRET_KEY`: set a private production secret for signed feed cursors.

The app remains loadable without Meta credentials. Live discovery and embeds
return an explicit setup/unavailable response until configuration and access
are ready.
oEmbed calls are reserved in the shared database with a local cap of 900 per
rolling hour, leaving headroom below Meta's 1,000/hour limit.

## Setup and refresh

1. Apply the new app migration after reviewing it: `python manage.py migrate reels`.
2. In Django Admin, add only approved hashtags under **Reel sources**.
3. Run `python manage.py refresh_reels` manually or schedule it with the host's
   task scheduler. The command refreshes due sources at most once per 24 hours.
4. Open `/reels/`. The public feed paginates from the short-lived metadata cache
   and renders each available post using Meta's official oEmbed HTML.

The feed uses `/api/reels/feed/`; embed HTML is returned on demand through
`/api/reels/<id>/embed/`. These endpoints never expose Meta credentials.

## Official documentation

- [Hashtag Search](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/hashtag-search)
- [Recent Media](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-hashtag/recent-media)
- [Instagram oEmbed](https://developers.facebook.com/documentation/instagram-platform/oembed)
