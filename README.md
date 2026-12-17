# FindMyDeal

Run `npm install` and `npm start`, then open http://localhost:3000. MariaDB must be installed on the machine; the project starts its own local database and keeps its data in `.data/`.

Instant search provides optional additional settings for price, distance, results per marketplace, sorting, listing filters, and AI deal-review instructions. These settings apply to both Quick and AI search; explicit settings override AI-inferred values. Marketplace distance restrictions still apply, and larger result limits can take longer.

Monitors search their selected sources while the app is running, using each marketplace's default location. Each source checks up to the monitor's item limit (maximum 30) per run and saves found listings under Deals. Due background checks queue, with one marketplace check running at a time by default. Each marketplace searches one monitor at a time and follows the adjustable delay between its search starts. Stopping all monitors resets the normal delay; marketplace blocks still apply. Low, normal, and high priorities receive search turns in a 1:2:4 ratio within each marketplace when they are all eligible. Background Facebook and Kijiji checks load at most two listing pages at a time by default. Instant Search pauses background checks and searches its selected marketplaces in parallel. If a source needs sign-in or a filter is unsupported, the monitor card shows the error. For a distance filter, eBay needs a default postal code saved in its source browser and a supported distance.

eBay monitors use eBay.ca, with search price limits and distances in Canadian dollars and kilometres. Prices explicitly shown in US dollars are converted using the Bank of Canada's daily exchange rate. eBay search results are used to reuse recently fetched details for unchanged listings; full details are refreshed after 24 hours or when the result card changes. Listing pages are fetched one at a time.

Monitor keyword, condition, price-presence, and photo filters apply to saved and newly found listings. Keywords are comma-separated phrases and can be matched against titles or titles and descriptions. Selecting a condition hides listings where the marketplace does not report one; older listings acquire a condition when found again.

Items contains every listing found for each monitor. Deals contains listings that pass the monitor filters and an AI review. Configure the free OpenRouter model and general instructions in AI, add monitor-specific instructions while editing a monitor, or add a prompt to an individual item in Items. The API key is stored in the project-local `.data/` directory. Listing details and prompts are sent to OpenRouter; reviews can be wrong and free models have request limits. Items remain visible while reviews are pending or unavailable.

Sources opens a private project-local Firefox profile for each marketplace through VNC. Sign in yourself and choose Done; the profile is reused the next time you open that source. The app cannot verify whether a marketplace keeps you signed in. The browser runtime is downloaded into `.data/` on first start on Arch-based systems.

Chats can automatically send a saved initial message or an AI-generated message for each monitored search, using one message mode selected for all monitors, when AI selects a new Kijiji or Facebook Marketplace deal. For AI messages, set a fixed first offer or a range and optional global and monitor-specific instructions. The app uses the configured OpenRouter model and batches queued listings for two minutes; invalid or failed generations are skipped. The first monitor to queue a listing supplies its messaging settings. Leave a fixed message blank to disable messaging for that monitor. Sign in to the matching source browser first. The app sends at most one automatic message per listing, and reports uncertain deliveries for you to check on the marketplace; existing deals are not messaged retroactively. The app must be running. Set separate hourly limits for Kijiji and Facebook in Chats; queued messages wait until the next hour when a limit is reached. Attempts with uncertain outcomes count toward the limit.

Alerts can send newly AI-approved deals to Discord or Telegram while the app is running. In Alerts, connect a Discord channel webhook or a Telegram bot token and chat ID; a test message confirms the connection. For Telegram, create a bot with BotFather and start a chat with it (or add it to a group) before connecting. Credentials are stored in the project-local `.data/` directory. Alerts are sent once when a listing becomes a deal; failed deliveries are not retried.

## Memory settings

Set these environment variables before `npm start` or add them to the Docker Compose `.env` file.

| Setting | Default | Purpose |
| --- | --- | --- |
| `FMD_MONITOR_CONCURRENCY` | `1` | Maximum simultaneous background marketplace checks. Accepts 1–3. |
| `FMD_MONITOR_DETAIL_TABS` | `2` | Maximum simultaneous detail tabs per background Facebook or Kijiji check. Accepts 1–3. |
| `FMD_DB_BUFFER_POOL_SIZE` | `64M` | InnoDB buffer pool for the bundled or native project-local MariaDB. |

## Updates

The Updates page checks the `main` branch of the public [FindMyDeal repository](https://github.com/0PigPizza/FindMyDeal). Checks run shortly after startup and every six hours while the app is running; you can also check immediately from the page. Automatic installation is enabled by default and can be turned off there. The setting is kept in `.data/`.

When an update is available, the app only fast-forwards a clean `main` checkout whose `origin` points to the project repository. It installs the locked Node dependencies and restarts the app when launched with `npm start`. Local modifications, untracked files, a different branch or divergent history prevent automatic installation. Commit or move local changes, or update manually. If dependency installation fails, the app reports the error and retries on a later check; inspect the console and run `npm ci` if necessary. Project-local data in `.data/` is not part of the update.

## Docker release

Download `findmydeal-images-linux-amd64.tar.gz`, `compose.yaml`, and `env.example` from the [latest release](https://github.com/0PigPizza/FindMyDeal/releases/latest). These images are for Linux x86-64 hosts. In the download directory:

```sh
docker load -i findmydeal-images-linux-amd64.tar.gz
cp env.example .env
# Edit .env and set two different, long random passwords.
docker compose up -d
```

Open http://localhost:3000. The bundled MariaDB has no published port; the app is published only on localhost. Named Docker volumes hold the database and the app's profiles and credentials across restarts. The application initializes its own schema on startup, so no separate SQL import is required. This Docker database is independent of a pre-existing `.data/mariadb` installation. Back up both volumes before changing releases; do not use `docker compose down -v` unless you intend to delete the data. Stop and back up the database consistently before copying its volume.

For a new container release, download and load its images, then run `docker compose up -d --force-recreate`. Keep the existing `.env` and volumes. In a container, Updates checks for releases but does not replace its own running image. GitHub automatically includes source archive links on releases in addition to the supplied container files.

The **Update now** button installs an available update even when automatic updates are disabled. Container installations can enable this button by running the host-side `scripts/container-updater.js` helper as a service, with arguments pointing to the Compose directory and a shared update-control directory mounted at `/app/.data/update-control` in the app container. Configure the app image as `findmydeal:latest`. The helper downloads the latest release, checks its published SHA-256 checksum, loads the images, and recreates only the app service. It requires Docker access; protect the helper and its service configuration from modification by untrusted users. Without the helper, install container updates through Compose as described above.

Container releases are built from a draft: create a draft release and run the **Build release containers** GitHub Actions workflow with its tag. The workflow attaches the verified images before publishing the release.

### Dataset storage

In Items, choose whether monitored listings save images, descriptions, and locations. All are enabled by default. Turning a setting off leaves existing data in place; use the delete buttons to remove that field from all monitored listings. Image deletion includes referenced files on the configured SMB share. If saving stays enabled, a later search can add the data again. Listing locations are shown when available and are collected on future searches for existing listings. Descriptions are used by description filters and AI reviews, so disabling or deleting them can change results. Instant searches are not saved to the monitored dataset.

### SMB image storage

In Updates, enter an SMB share (`//server/share`), username and password (or leave them blank for a public share), then connect storage. Install `smbclient` on native installations; it is included in the container image. FindMyDeal moves existing listing images to the share after verifying each uploaded image, and stores new images there too. If the share is unavailable, images remain local until it returns; images already moved are unavailable until it reconnects. Listing details, messages, settings, and MariaDB remain local. A share containing active images cannot be switched until the images are migrated separately. SMB storage is not a backup; protect the share independently.
