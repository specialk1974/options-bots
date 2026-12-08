# Run the bots on a cloud server (24/7)

Your PC can sleep, restart or lose Wi-Fi. A small cloud server can't, so the bots never
miss a session. This costs about **US$6 a month** and takes about 15 minutes.

What you get:

- The bots run around the clock and come back on their own after a crash or server reboot.
- The dashboard is at an `https://` address with a username and password. Nobody else can
  see it or change anything.
- Every night at 11:30 PM UTC (10:30 AM Sydney in summer), after the US market closes, the
  server checks GitHub for a new version and updates itself. Settings and trade history are kept.

## 1. Make the server (DigitalOcean)

1. Sign up at https://www.digitalocean.com (needs a card).
2. Click **Create → Droplets** and pick:
   - **Region:** New York (closest to the US market and Alpaca)
   - **Image:** Ubuntu 24.04 (LTS)
   - **Size:** Basic → Regular → **$6/mo** (1 GB memory)
   - **Authentication:** Password. Make a long one and save it in your password manager.
3. Click **Create Droplet** and wait a minute until it shows an IP address.

Any other provider works the same way (Vultr, Linode, Hetzner, AWS Lightsail) as long as
it's Ubuntu 24.04 with at least 1 GB of memory and ports 80 and 443 open.

## 2. Install the bots (copy and paste)

On the Droplet's page click **Console** (top right). A black terminal opens in your browser,
already logged in. Paste these two lines and press Enter:

```
git clone https://github.com/specialk1974/options-bots /opt/options-bots
bash /opt/options-bots/deploy/setup.sh
```

After a few minutes it prints something like:

```
    https://203-0-113-10.sslip.io
    username: admin
    password: X7k2...
```

Save that password in your password manager.

## 3. Open the dashboard

Open the `https://` address on your PC or phone and log in. Then:

1. Open **Settings**, paste your Alpaca paper keys, set Market data to **Live**, and click
   Save & restart.
2. Close the app on your PC, so you don't have two copies trading at once.

That's it. The bots trade during US market hours (about 1:30 AM to 8 AM Sydney time).

## Everyday things

All of these are typed in the Droplet's **Console**.

| To... | Type |
|---|---|
| See your password again | `cat /opt/options-bots/.env` |
| Update right now | `bash /opt/options-bots/deploy/update.sh --force` |
| See what the bots are doing | `cd /opt/options-bots && docker compose logs -f bots` (Ctrl+C to stop watching) |
| Restart the bots | `cd /opt/options-bots && docker compose restart bots` |
| Stop the bots | `cd /opt/options-bots && docker compose stop bots` |
| Change the password | edit `/opt/options-bots/.env` with `nano`, then `cd /opt/options-bots && docker compose up -d` |

Your settings, keys, trade history and session reports are in `/opt/options-bots/data-server/`.
Session reports can also be downloaded from the dashboard (Session reports → Download all reports).

## Using your own web address (optional)

The free `sslip.io` address works fine. If you own a domain, point an `A` record (for
example `bots.yourdomain.com`) at the server's IP, change `DOMAIN=` in
`/opt/options-bots/.env`, then run `cd /opt/options-bots && docker compose up -d`.

## How it's protected

- Only SSH (22) and the web (80, 443) are open in the firewall. The bots' own port is not
  reachable from the internet; everything goes through Caddy, which handles HTTPS.
- Every page and API call needs the username and password. The app refuses to start on a
  server without a password.
- Your Alpaca keys stay on the server and are never shown in full in the dashboard.
